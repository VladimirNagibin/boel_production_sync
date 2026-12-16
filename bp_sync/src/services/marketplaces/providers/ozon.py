"""Провайдер Ozon Seller API.

Запросы выполняются через общий транспортный клиент маркетплейсов
(``services.marketplaces.transport``): он учитывает лимит 50 запросов
в секунду на Client-Id, лимиты отдельных методов, заголовки
``Ratelimit-Remaining``/``Retry-After``, временную блокировку
«Circle is open» и повторы с экспоненциальной задержкой.
"""

from typing import Any, cast

from models.enums import MarketplaceEnum
from models.marketplace_models import MarketplaceAccount
from services.exceptions import MarketplaceApiError

from ..transport import OZON_PROFILE, MarketplaceApiClient
from .base import AbstractMarketplaceProvider

PAGE_SIZE = 100
CATEGORY_TREE_PATH = "/v1/description-category/tree"
CATEGORY_TREE_LANGUAGES = frozenset({"DEFAULT", "RU", "EN", "TR", "ZH_HANS"})


class OzonProvider(AbstractMarketplaceProvider):
    """Провайдер Ozon Seller API."""

    marketplace = MarketplaceEnum.OZON

    async def get_category_tree(
        self,
        account: MarketplaceAccount,
        language: str = "RU",
    ) -> list[dict[str, Any]]:
        """Возвращает дерево категорий и типов товаров Ozon.

        Метод Ozon Seller API: ``POST /v1/description-category/tree``.
        """
        normalized_language = language.upper()
        if normalized_language not in CATEGORY_TREE_LANGUAGES:
            raise ValueError(
                "Неподдерживаемый язык дерева категорий Ozon: " f"{language}"
            )
        data = await self._post(
            account,
            CATEGORY_TREE_PATH,
            {"language": normalized_language},
        )
        result = data.get("result")
        if result is None:
            raise MarketplaceApiError(
                "Ozon API не вернул дерево категорий",
                detail=data,
            )
        if not isinstance(result, list):
            raise MarketplaceApiError(
                "Некорректный формат дерева категорий Ozon API",
                detail=data,
            )
        return cast(list[dict[str, Any]], result)

    def _headers(self, account: MarketplaceAccount) -> dict[str, str]:
        """Формирует заголовки авторизации Ozon Seller API."""
        client_id = account.client_id or account.external_account_id
        api_key = account.api_key
        if not client_id or not api_key:
            raise MarketplaceApiError("Не заданы Client-Id/Api-Key для Ozon")
        return {
            "Client-Id": str(client_id),
            "Api-Key": str(api_key),
            "Content-Type": "application/json",
        }

    def _api_base(self, account: MarketplaceAccount) -> str:
        """Возвращает базовый URL API Ozon."""
        return account.api_base or OZON_PROFILE.default_base_url

    @staticmethod
    def _account_key(account: MarketplaceAccount) -> str:
        """Ключ аккаунта для общих лимитов Ozon.

        Лимит Ozon считается на Client-Id, а не на запись
        MarketplaceAccount: разные назначения (orders, content, prices)
        одного кабинета должны делить один token bucket.
        """
        return str(
            account.external_account_id or account.client_id or account.id
        )

    async def request(
        self,
        account: MarketplaceAccount,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        idempotent: bool | None = None,
    ) -> dict[str, Any]:
        """Выполняет запрос к Ozon Seller API."""
        client = MarketplaceApiClient(
            profile=OZON_PROFILE,
            account_key=self._account_key(account),
            base_url=self._api_base(account),
            headers=self._headers(account),
        )
        data = await client.request_json(
            method,
            path,
            json=payload,
            params=params,
            idempotent=idempotent,
        )
        if not isinstance(data, dict):
            raise MarketplaceApiError("Некорректный формат ответа Ozon API")
        return data

    async def _post(
        self,
        account: MarketplaceAccount,
        path: str,
        payload: dict[str, Any],
        *,
        idempotent: bool = True,
    ) -> dict[str, Any]:
        """Выполняет POST-запрос к Ozon Seller API.

        Большинство методов Ozon — POST-запросы на чтение, поэтому
        по умолчанию запрос считается идемпотентным. Для операций
        изменения передавайте ``idempotent=False``.
        """
        return await self.request(
            account,
            "POST",
            path,
            payload=payload,
            idempotent=idempotent,
        )

    # async def list_orders(
    #     self,
    #     account: MarketplaceAccount,
    #     since: datetime,
    #     cursor: str | None = None,
    # ) -> MarketplaceOrdersPage:
    #     """Загружает страницу заказов Ozon."""
    #     offset = int(cursor) if cursor and cursor.isdigit() else 0
    #     until = since + timedelta(
    #         days=settings.MARKETPLACE_ORDER_SYNC_DAYS
    #     )
    #     payload: dict[str, Any] = {
    #         "dir": "ASC",
    #         "filter": {
    #             "since": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
    #             "until": until.strftime("%Y-%m-%dT%H:%M:%SZ"),
    #             "status": "",
    #         },
    #         "limit": PAGE_SIZE,
    #         "offset": offset,
    #     }
    #     data = await self._post(account, "/v3/orders/list", payload)
    #     result = data.get("result") or []
    #     total = int(data.get("total") or 0)
    #     orders = [self._map_order(item) for item in result]

    #     next_offset = offset + len(result)
    #     next_cursor = str(next_offset) if next_offset < total else None
    #     return MarketplaceOrdersPage(orders=orders, next_cursor=next_cursor)

    # async def get_order(
    #     self,
    #     account: MarketplaceAccount,
    #     external_order_id: str,
    # ) -> MarketplaceOrderCreate:
    #     """Возвращает один заказ Ozon по его posting_number."""
    #     data = await self._post(
    #         account,
    #         "/v3/posting/fbs/get",
    #         {"posting_number": external_order_id},
    #     )
    #     result = data.get("result") or {}
    #     if not result:
    #         raise MarketplaceApiError(
    #             f"Заказ Ozon {external_order_id} не найден"
    #         )
    #     return self._map_order(result)
