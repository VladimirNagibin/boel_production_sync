"""Асинхронные ограничители частоты запросов к API маркетплейсов.

Используется token bucket с резервированием токенов: ожидание
рассчитывается под коротким lock и происходит вне него, поэтому
ожидающие корутины не блокируют друг друга и процесс. Несколько
клиентов/провайдеров в одном процессе делят лимиты через общий
реестр ``RateLimiterRegistry`` (лимиты Ozon считаются на Client-Id,
а не на отдельный экземпляр клиента или API-ключ).
"""

from __future__ import annotations

import asyncio
import time


class RateLimitTimeoutError(Exception):
    """Ожидание токена превысило допустимое время."""


class AsyncTokenBucket:
    """Асинхронный token bucket с очередью ожидания.

    Токены пополняются равномерно со скоростью ``limit / period``.
    ``burst`` задаёт максимальный запас токенов, который можно
    потратить без паузы. При нехватке токенов вызывающая корутина
    резервирует будущий токен и получает расчётную задержку; сам
    ``sleep`` выполняется уже без удержания lock.
    """

    def __init__(
        self,
        limit: int,
        period: float,
        *,
        burst: int | None = None,
        max_wait: float = 60.0,
        name: str = "",
    ) -> None:
        if limit <= 0:
            raise ValueError("limit must be positive")
        if period <= 0:
            raise ValueError("period must be positive")
        self.limit = limit
        self.period = float(period)
        self.rate = limit / self.period
        self.capacity = float(
            burst if burst is not None and burst > 0 else limit
        )
        self.max_wait = float(max_wait)
        self.name = name
        self._tokens = self.capacity
        self._updated = time.monotonic()
        self._blocked_until = 0.0
        self._lock = asyncio.Lock()

    def _refill(self, now: float) -> None:
        """Пополняет корзину по прошедшему времени."""
        elapsed = max(0.0, now - self._updated)
        if elapsed:
            self._tokens = min(
                self.capacity, self._tokens + elapsed * self.rate
            )
            self._updated = now

    async def acquire(self, tokens: float = 1.0) -> float:
        """Резервирует токены и при необходимости ждёт.

        Returns:
            Фактическая задержка в секундах (0, если токен был готов).

        Raises:
            RateLimitTimeoutError: если ждать пришлось бы дольше
                ``max_wait``.
        """
        async with self._lock:
            now = time.monotonic()
            self._refill(now)
            self._tokens -= tokens
            wait = 0.0
            if self._tokens < 0:
                wait = -self._tokens / self.rate
            blocked = self._blocked_until - now
            if blocked > wait:
                wait = blocked
            if wait > self.max_wait:
                # Откатываем резервирование, чтобы не копить долг
                # в корзине после отказа.
                self._tokens += tokens
                raise RateLimitTimeoutError(
                    f"Лимит {self.name or 'api'} исчерпан: "
                    f"ожидание {wait:.1f}s > {self.max_wait:.1f}s"
                )
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    async def pause(self, seconds: float) -> None:
        """Блокирует выдачу токенов на указанное время.

        Применяется после 429/420 и при ответе ``Retry-After``, чтобы
        все запросы процесса к этому аккаунту выдержали паузу,
        требуемую сервером.
        """
        if seconds <= 0:
            return
        async with self._lock:
            until = time.monotonic() + float(seconds)
            if until > self._blocked_until:
                self._blocked_until = until

    async def observe_remaining(self, remaining: float) -> None:
        """Корректирует запас токенов по заголовку остатка лимита."""
        async with self._lock:
            now = time.monotonic()
            self._refill(now)
            clamped = max(0.0, float(remaining))
            if self._tokens > clamped:
                self._tokens = clamped


class RateLimiterRegistry:
    """Хранилище лимитеров и семафоров в пределах процесса и loop."""

    def __init__(self) -> None:
        self._buckets: dict[tuple[object, ...], AsyncTokenBucket] = {}
        self._semaphores: dict[tuple[object, ...], asyncio.Semaphore] = {}

    def get_bucket(
        self,
        *,
        loop_id: int,
        profile: str,
        account_key: str,
        scope: str,
        limit: int,
        period: float,
        burst: int | None,
        max_wait: float,
    ) -> AsyncTokenBucket:
        """Возвращает общий лимитер для профиля/аккаунта/скоупа."""
        key = (loop_id, profile, account_key, scope)
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = AsyncTokenBucket(
                limit=limit,
                period=period,
                burst=burst,
                max_wait=max_wait,
                name=f"{profile}:{scope}",
            )
            self._buckets[key] = bucket
        return bucket

    def get_semaphore(
        self,
        *,
        loop_id: int,
        profile: str,
        account_key: str,
        limit: int,
    ) -> asyncio.Semaphore:
        """Возвращает общий семафор параллельных запросов."""
        key = (loop_id, profile, account_key, limit)
        semaphore = self._semaphores.get(key)
        if semaphore is None:
            semaphore = asyncio.Semaphore(limit)
            self._semaphores[key] = semaphore
        return semaphore


default_limiter_registry = RateLimiterRegistry()
