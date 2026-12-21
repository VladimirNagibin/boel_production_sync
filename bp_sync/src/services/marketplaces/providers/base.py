"""Базовые абстракции для провайдеров маркетплейсов."""

from abc import ABC, abstractmethod
from typing import Any

from models.enums import MarketplaceEnum
from models.marketplace_models import MarketplaceAccount


class MarketplaceOrdersPage:
    """Страница заказов и курсор для следующей выборки."""

    def __init__(
        self,
        # orders: list[MarketplaceOrderCreate],
        next_cursor: str | None,
    ) -> None:
        # self.orders = orders
        self.next_cursor = next_cursor


class AbstractMarketplaceProvider(ABC):
    """Базовый интерфейс провайдера маркетплейса."""

    marketplace: MarketplaceEnum

    @abstractmethod
    async def get_category_tree(
        self,
        account: MarketplaceAccount,
        language: str = "RU",
    ) -> list[dict[str, Any]]:
        """Возвращает дерево категорий маркетплейса."""
        raise NotImplementedError

    @abstractmethod
    async def fetch_products(
        self,
        account: MarketplaceAccount,
        *,
        max_items: int | None = None,
    ) -> list[dict[str, Any]]:
        """Возвращает нормализованные карточки товаров кабинета.

        Каждый элемент должен соответствовать схеме
        ``MarketplaceProductIn`` (общие поля + ``variants``).
        """
        raise NotImplementedError

    # @abstractmethod
    # async def list_orders(
    #     self,
    #     account: MarketplaceAccount,
    #     since: datetime,
    #     cursor: str | None = None,
    # ) -> MarketplaceOrdersPage:
    #     """Возвращает страницу заказов и курсор следующей страницы."""

    # @abstractmethod
    # async def get_order(
    #     self,
    #     account: MarketplaceAccount,
    #     external_order_id: str,
    # ) -> MarketplaceOrderCreate:
    #     """Возвращает один заказ по его внешнему ID."""

    # @abstractmethod
    # async def verify_webhook(
    #     self,
    #     request: Request,
    # ) -> MarketplaceOrderCreate | None:
    #     """Проверяет подпись вебхука и возвращает заказ (или None)."""
