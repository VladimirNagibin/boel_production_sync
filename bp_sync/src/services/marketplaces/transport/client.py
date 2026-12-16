"""Единый асинхронный HTTP-клиент для API маркетплейсов.

Клиент объединяет:
* общий пул соединений ``httpx.AsyncClient``;
* ограничение частоты запросов (глобальный лимит + лимиты методов);
* ограничение параллельных запросов;
* повторы на 429/420 с учётом ``Retry-After``/``X-Ratelimit-Retry``
  и экспоненциальный backoff с jitter для идемпотентных запросов;
* обработку временной блокировки Ozon «Circle is open»;
* логирование без раскрытия секретов (заголовки и тело запроса не
  пишутся в лог).
"""

from __future__ import annotations

import asyncio
import random
from typing import Any, Awaitable, Callable, Mapping

import httpx

from core.logger import logger
from core.settings import settings
from services.exceptions import MarketplaceApiError

from .limiter import (
    AsyncTokenBucket,
    RateLimiterRegistry,
    RateLimitTimeoutError,
    default_limiter_registry,
)
from .profiles import MarketplaceApiProfile, RouteLimit

SleepFn = Callable[[float], Awaitable[None]]

_shared_http_client: httpx.AsyncClient | None = None
_shared_http_client_loop: int | None = None


def get_shared_http_client() -> httpx.AsyncClient:
    """Возвращает общий на процесс пул HTTP-соединений."""
    global _shared_http_client, _shared_http_client_loop
    loop_id = id(asyncio.get_running_loop())
    if (
        _shared_http_client is None
        or _shared_http_client_loop != loop_id
        or _shared_http_client.is_closed
    ):
        _shared_http_client = httpx.AsyncClient(
            limits=httpx.Limits(
                max_connections=100,
                max_keepalive_connections=20,
            ),
            timeout=httpx.Timeout(
                settings.MARKETPLACE_HTTP_TIMEOUT,
                connect=min(10.0, settings.MARKETPLACE_HTTP_TIMEOUT),
            ),
            follow_redirects=False,
        )
        _shared_http_client_loop = loop_id
    return _shared_http_client


async def close_shared_http_client() -> None:
    """Закрывает общий HTTP-клиент (вызывать при остановке приложения)."""
    global _shared_http_client, _shared_http_client_loop
    if _shared_http_client is not None and not _shared_http_client.is_closed:
        await _shared_http_client.aclose()
    _shared_http_client = None
    _shared_http_client_loop = None


class MarketplaceApiClient:
    """HTTP-клиент маркетплейса с лимитами и ретраями."""

    def __init__(
        self,
        *,
        profile: MarketplaceApiProfile,
        account_key: str,
        base_url: str | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        backoff_base: float | None = None,
        backoff_max: float | None = None,
        max_concurrent: int | None = None,
        http_client: httpx.AsyncClient | None = None,
        registry: RateLimiterRegistry | None = None,
        sleep: SleepFn | None = None,
    ) -> None:
        self.profile = profile
        self.account_key = str(account_key)
        self.base_url = (base_url or profile.default_base_url).rstrip("/")
        self.headers = dict(headers or {})
        self.timeout = (
            settings.MARKETPLACE_HTTP_TIMEOUT if timeout is None else timeout
        )
        self.max_retries = (
            settings.MARKETPLACE_HTTP_MAX_RETRIES
            if max_retries is None
            else max_retries
        )
        self.backoff_base = (
            settings.MARKETPLACE_HTTP_BACKOFF_BASE
            if backoff_base is None
            else backoff_base
        )
        self.backoff_max = (
            settings.MARKETPLACE_HTTP_BACKOFF_MAX
            if backoff_max is None
            else backoff_max
        )
        self.max_concurrent = (
            max_concurrent
            if max_concurrent is not None
            else (
                profile.max_concurrent
                if profile.max_concurrent is not None
                else settings.MARKETPLACE_HTTP_MAX_CONCURRENT
            )
        )
        self._http_client = http_client
        self._registry = registry or default_limiter_registry
        self._sleep: SleepFn = sleep or asyncio.sleep
        self._loop_id = id(asyncio.get_running_loop())

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, Any] | None = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
        idempotent: bool | None = None,
        max_retries: int | None = None,
    ) -> httpx.Response:
        """Выполняет запрос с лимитами и ретраями.

        Args:
            method: HTTP-метод.
            path: Путь относительно ``base_url`` (или полный URL).
            json: JSON-тело запроса.
            params: Query-параметры.
            data: Тело запроса (форма/байты).
            headers: Дополнительные заголовки.
            idempotent: Можно ли повторять запрос при сетевых ошибках
                и 5xx. По умолчанию True для GET/HEAD/OPTIONS и False
                для POST/PUT/PATCH/DELETE. Ответы 429/420 повторяются
                всегда: сервер гарантированно не обработал запрос.
            max_retries: Переопределить число повторов для вызова.

        Returns:
            Успешный ``httpx.Response`` (2xx/3xx).
        """
        method = method.upper()
        if idempotent is None:
            idempotent = method in {"GET", "HEAD", "OPTIONS"}
        retries = self.max_retries if max_retries is None else max_retries
        url = self._build_url(path)
        merged_headers = {
            "Accept": "application/json",
            "User-Agent": "boel-bp-sync/1.0",
            **self.headers,
            **(dict(headers) if headers else {}),
        }
        route_limits = self.profile.matching_route_limits(method, path)
        limiters = self._get_limiters(route_limits)
        semaphore = self._get_semaphore()
        http_client = self._http_client or get_shared_http_client()

        for attempt in range(retries + 1):
            await self._acquire_limiters(limiters)
            try:
                if semaphore is not None:
                    async with semaphore:
                        response = await http_client.request(
                            method,
                            url,
                            json=json,
                            params=params,
                            data=data,
                            headers=merged_headers,
                            timeout=self.timeout,
                        )
                else:
                    response = await http_client.request(
                        method,
                        url,
                        json=json,
                        params=params,
                        data=data,
                        headers=merged_headers,
                        timeout=self.timeout,
                    )
            except httpx.TimeoutException as exc:
                if idempotent and attempt < retries:
                    delay = self._backoff_delay(attempt)
                    logger.warning(
                        "Таймаут %s %s %s, повтор через %.2fс (%d/%d)",
                        self.profile.name,
                        method,
                        path,
                        delay,
                        attempt + 2,
                        retries + 1,
                    )
                    await self._sleep(delay)
                    continue
                logger.error(
                    "Таймаут %s %s %s: %s",
                    self.profile.name,
                    method,
                    path,
                    exc,
                )
                raise MarketplaceApiError(
                    f"Таймаут запроса к API {self.profile.name}",
                    detail=str(exc),
                ) from exc
            except httpx.RequestError as exc:
                safe_to_retry = idempotent or isinstance(
                    exc, (httpx.ConnectError, httpx.ConnectTimeout)
                )
                if safe_to_retry and attempt < retries:
                    delay = self._backoff_delay(attempt)
                    logger.warning(
                        "Сетевая ошибка %s %s %s: %s, повтор через %.2fс",
                        self.profile.name,
                        method,
                        path,
                        exc,
                        delay,
                    )
                    await self._sleep(delay)
                    continue
                logger.error(
                    "Сетевая ошибка %s %s %s: %s",
                    self.profile.name,
                    method,
                    path,
                    exc,
                )
                raise MarketplaceApiError(
                    f"Сетевая ошибка при запросе к API "
                    f"{self.profile.name}",
                    detail=str(exc),
                ) from exc

            await self._observe_remaining(response, limiters)
            circle_open = self.profile.is_circle_open(
                response.status_code, response.text
            )
            is_rate_limited = (
                response.status_code in self.profile.rate_limited_statuses
                or circle_open
            )
            if is_rate_limited:
                retry_after = self.profile.parse_retry_after(response.headers)
                if circle_open:
                    delay = max(
                        retry_after or 0.0,
                        self.profile.circle_open_cooldown,
                    )
                elif retry_after is not None:
                    delay = retry_after
                else:
                    delay = self._backoff_delay(attempt)
                delay = self._additive_jitter(delay)
                if attempt < retries:
                    logger.warning(
                        "%s %s %s: лимит HTTP %s%s, повтор через %.2fс "
                        "(%d/%d)",
                        self.profile.name,
                        method,
                        path,
                        response.status_code,
                        " (circle is open)" if circle_open else "",
                        delay,
                        attempt + 2,
                        retries + 1,
                    )
                    await self._pause_limiters(limiters, delay)
                    await self._sleep(delay)
                    continue
                logger.error(
                    "%s %s %s: лимит исчерпан, HTTP %s",
                    self.profile.name,
                    method,
                    path,
                    response.status_code,
                )
                raise MarketplaceApiError(
                    f"Превышен лимит запросов к API {self.profile.name}",
                    status_code=response.status_code,
                    detail=response.text[:2048],
                )

            if response.status_code >= 400:
                retryable = response.status_code in self.profile.retry_statuses
                if retryable and idempotent and attempt < retries:
                    delay = self._backoff_delay(attempt)
                    logger.warning(
                        "%s %s %s: HTTP %s, повтор через %.2fс (%d/%d)",
                        self.profile.name,
                        method,
                        path,
                        response.status_code,
                        delay,
                        attempt + 2,
                        retries + 1,
                    )
                    await self._sleep(delay)
                    continue
                logger.error(
                    "%s %s %s: HTTP %s: %s",
                    self.profile.name,
                    method,
                    path,
                    response.status_code,
                    response.text[:500],
                )
                raise MarketplaceApiError(
                    f"Ошибка API {self.profile.name}: "
                    f"HTTP {response.status_code}",
                    status_code=response.status_code,
                    detail=response.text[:2048],
                )

            return response

        raise MarketplaceApiError(
            f"Не удалось выполнить запрос к API {self.profile.name}"
        )

    async def request_json(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> Any:
        """Выполняет запрос и возвращает разобранный JSON."""
        response = await self.request(method, path, **kwargs)
        try:
            return response.json()
        except ValueError as exc:
            raise MarketplaceApiError(
                f"Некорректный JSON в ответе API {self.profile.name}",
                status_code=response.status_code,
                detail=response.text[:500],
            ) from exc

    async def post_json(
        self,
        path: str,
        payload: Any,
        **kwargs: Any,
    ) -> Any:
        """POST-запрос с JSON-телом и JSON-ответом."""
        return await self.request_json("POST", path, json=payload, **kwargs)

    def _build_url(self, path: str) -> str:
        if path.startswith(("http://", "https://")):
            return path
        if not path.startswith("/"):
            path = f"/{path}"
        return f"{self.base_url}{path}"

    def _get_limiters(
        self, route_limits: tuple[RouteLimit, ...]
    ) -> list[AsyncTokenBucket]:
        limiters: list[AsyncTokenBucket] = []
        for route_limit in route_limits:
            limiters.append(self._get_bucket(route_limit))
        if self.profile.global_limit is not None:
            # Глобальный лимитер всегда последний: его токен тратится
            # непосредственно перед отправкой, а не во время ожидания
            # более строгого лимита метода.
            limiters.append(self._get_bucket(self.profile.global_limit))
        return limiters

    def _get_bucket(self, route_limit: RouteLimit) -> AsyncTokenBucket:
        return self._registry.get_bucket(
            loop_id=self._loop_id,
            profile=self.profile.name,
            account_key=self.account_key,
            scope=route_limit.key,
            limit=route_limit.limit,
            period=route_limit.period,
            burst=route_limit.burst,
            max_wait=settings.MARKETPLACE_RATE_LIMIT_MAX_WAIT,
        )

    def _get_semaphore(self) -> asyncio.Semaphore | None:
        if not self.max_concurrent or self.max_concurrent <= 0:
            return None
        return self._registry.get_semaphore(
            loop_id=self._loop_id,
            profile=self.profile.name,
            account_key=self.account_key,
            limit=self.max_concurrent,
        )

    async def _acquire_limiters(
        self, limiters: list[AsyncTokenBucket]
    ) -> None:
        for limiter in limiters:
            try:
                await limiter.acquire()
            except RateLimitTimeoutError as exc:
                raise MarketplaceApiError(
                    f"Очередь запросов к API {self.profile.name} "
                    f"переполнена: {exc}"
                ) from exc

    async def _pause_limiters(
        self, limiters: list[AsyncTokenBucket], seconds: float
    ) -> None:
        for limiter in limiters:
            await limiter.pause(seconds)

    async def _observe_remaining(
        self,
        response: httpx.Response,
        limiters: list[AsyncTokenBucket],
    ) -> None:
        remaining = self.profile.parse_remaining(response.headers)
        if remaining is None:
            return
        for limiter in limiters:
            await limiter.observe_remaining(remaining)

    def _backoff_delay(self, attempt: int) -> float:
        """Экспоненциальная задержка с equal jitter."""
        raw = min(
            self.backoff_max,
            self.backoff_base * (2**attempt),
        )
        return raw / 2 + random.uniform(0, raw / 2)

    @staticmethod
    def _additive_jitter(delay: float, ratio: float = 0.25) -> float:
        """Небольшая добавка к серверному Retry-After.

        Не уменьшает задержку, указанную сервером, но разводит
        одновременные повторы разных воркеров.
        """
        if delay <= 0:
            return 0.0
        return delay + random.uniform(0, delay * ratio)
