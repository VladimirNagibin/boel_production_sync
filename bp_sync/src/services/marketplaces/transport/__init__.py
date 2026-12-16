"""Транспортный слой интеграций с API маркетплейсов.

Единый HTTP-клиент с ограничением частоты запросов, повторами с
экспоненциальной задержкой и профилями маркетплейсов. Провайдеры
(Ozon, Wildberries, Яндекс Маркет) отвечают только за авторизацию,
методы и маппинг данных, а лимиты/ретраи/обработка 429 живут здесь.
"""

from .client import (
    MarketplaceApiClient,
    close_shared_http_client,
    get_shared_http_client,
)
from .limiter import (
    AsyncTokenBucket,
    RateLimiterRegistry,
    RateLimitTimeoutError,
    default_limiter_registry,
)
from .profiles import (
    OZON_PROFILE,
    WILDBERRIES_PROFILE,
    YANDEX_MARKET_PROFILE,
    MarketplaceApiProfile,
    RouteLimit,
)

__all__ = [
    "AsyncTokenBucket",
    "MarketplaceApiClient",
    "MarketplaceApiProfile",
    "OZON_PROFILE",
    "RateLimitTimeoutError",
    "RateLimiterRegistry",
    "RouteLimit",
    "WILDBERRIES_PROFILE",
    "YANDEX_MARKET_PROFILE",
    "close_shared_http_client",
    "default_limiter_registry",
    "get_shared_http_client",
]
