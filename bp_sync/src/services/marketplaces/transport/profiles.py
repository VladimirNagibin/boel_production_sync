"""Профили ограничений и обработки ответов API маркетплейсов.

Профиль описывает всё, что различается у маркетплейсов на уровне
транспорта: общий лимит, лимиты отдельных методов, коды ответов
«слишком часто», заголовки с ``Retry-After``/остатком лимита,
признаки временной блокировки и лимит параллельных запросов.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Iterable, Mapping


@dataclass(frozen=True)
class RouteLimit:
    """Лимит запросов для методов, подходящих под regex пути."""

    path_regex: str
    limit: int
    period: float
    burst: int | None = None
    methods: tuple[str, ...] | None = None
    scope: str | None = None
    _compiled: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_compiled", re.compile(self.path_regex))

    def matches(self, method: str, path: str) -> bool:
        if self.methods and method.upper() not in self.methods:
            return False
        return self._compiled.match(path) is not None

    @property
    def key(self) -> str:
        return self.scope or self.path_regex


def _iter_header_values(
    headers: Mapping[str, str], name: str
) -> Iterable[str]:
    """Регистронезависимо возвращает значения заголовка."""
    lowered = name.lower()
    for key, value in headers.items():
        if key.lower() == lowered:
            yield str(value)


def _parse_retry_value(value: str) -> float | None:
    """Парсит секунды, HTTP-date или RFC822 дату в секунды ожидания."""
    raw = value.strip()
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, dt.timestamp() - time.time())


@dataclass(frozen=True)
class MarketplaceApiProfile:
    """Транспортный профиль маркетплейса."""

    name: str
    default_base_url: str
    global_limit: RouteLimit | None = None
    route_limits: tuple[RouteLimit, ...] = ()
    rate_limited_statuses: frozenset[int] = frozenset({429})
    retry_statuses: frozenset[int] = frozenset({408, 425, 500, 502, 503, 504})
    retry_after_headers: tuple[str, ...] = ("Retry-After",)
    remaining_headers: tuple[str, ...] = ("Ratelimit-Remaining",)
    circle_open_markers: tuple[str, ...] = ()
    circle_open_cooldown: float = 120.0
    max_concurrent: int | None = None

    def matching_route_limits(
        self, method: str, path: str
    ) -> tuple[RouteLimit, ...]:
        """Возвращает дополнительные лимиты для конкретного запроса."""
        return tuple(
            item for item in self.route_limits if item.matches(method, path)
        )

    def parse_retry_after(self, headers: Mapping[str, str]) -> float | None:
        """Возвращает максимальный запрошенный сервером Retry-After."""
        delays: list[float] = []
        for header in self.retry_after_headers:
            for value in _iter_header_values(headers, header):
                parsed = _parse_retry_value(value)
                if parsed is not None:
                    delays.append(parsed)
        return max(delays) if delays else None

    def parse_remaining(self, headers: Mapping[str, str]) -> float | None:
        """Возвращает остаток лимита из заголовка ответа."""
        for header in self.remaining_headers:
            for value in _iter_header_values(headers, header):
                try:
                    return max(0.0, float(str(value).strip()))
                except ValueError:
                    continue
        return None

    def is_circle_open(self, status_code: int, body: str) -> bool:
        """Определяет временную блокировку метода/доступа."""
        if not self.circle_open_markers or status_code < 400:
            return False
        lowered = body.lower()
        return any(marker in lowered for marker in self.circle_open_markers)


# Ozon Seller API:
# - общий лимит 50 запросов/сек на Client-Id (суммарно все методы и
#   все API-ключи кабинета), поэтому небольшой burst и равномерный
#   темп снижают риск временной блокировки «Circle is open»;
# - /v2/products/stocks — 80 запросов/мин на аккаунт;
# - /v1/analytics/data — 1 запрос/мин;
# - 429 + Retry-After, Ratelimit-Remaining; товарные квоты
#   (Item-Retry-After) учитываются на уровне бизнес-логики.
OZON_PROFILE = MarketplaceApiProfile(
    name="ozon",
    default_base_url="https://api-seller.ozon.ru",
    global_limit=RouteLimit(
        path_regex=r".*",
        limit=50,
        period=1.0,
        burst=10,
        scope="global",
    ),
    route_limits=(
        RouteLimit(
            path_regex=r"^/v2/products/stocks$",
            limit=80,
            period=60.0,
            burst=5,
            methods=("POST",),
            scope="stocks",
        ),
        RouteLimit(
            path_regex=r"^/v1/analytics/data$",
            limit=1,
            period=60.0,
            burst=1,
            methods=("POST",),
            scope="analytics",
        ),
    ),
    rate_limited_statuses=frozenset({429}),
    retry_after_headers=("Retry-After",),
    remaining_headers=("Ratelimit-Remaining",),
    circle_open_markers=("circle is open",),
    circle_open_cooldown=120.0,
    max_concurrent=10,
)


# Wildberries: лимит задаётся отдельно для каждого хоста и категории
# методов (token bucket: Period / Limit / Interval / Burst), например
# Marketplace — 300 запросов/мин, burst 20. Заголовки ответа:
# X-Ratelimit-Remaining, X-Ratelimit-Retry (секунды), X-Ratelimit-Reset,
# X-Ratelimit-Limit; 429. Для конкретного хоста/провайдера достаточно
# создать профиль с RouteLimit и своим default_base_url.
WILDBERRIES_PROFILE = MarketplaceApiProfile(
    name="wb",
    default_base_url="https://marketplace-api.wildberries.ru",
    retry_after_headers=("X-Ratelimit-Retry", "Retry-After"),
    remaining_headers=("X-Ratelimit-Remaining",),
    rate_limited_statuses=frozenset({429}),
)


# Яндекс Маркет: лимит на сущность (campaignId/businessId), не более
# 4 параллельных запросов; превышение — HTTP 420 Enhance Your Calm;
# заголовки X-RateLimit-Resource-Limit/Remaining/Until (RFC822).
YANDEX_MARKET_PROFILE = MarketplaceApiProfile(
    name="ym",
    default_base_url="https://api.partner.market.yandex.ru",
    rate_limited_statuses=frozenset({420}),
    retry_after_headers=("Retry-After", "X-RateLimit-Resource-Until"),
    remaining_headers=("X-RateLimit-Resource-Remaining",),
    max_concurrent=4,
)
