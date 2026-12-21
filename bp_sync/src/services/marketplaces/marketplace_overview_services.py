"""Сервис агрегатов для обзора маркетплейсов."""

from datetime import datetime, timezone
from typing import Any

from models.enums import (
    MarketplaceEnum,
    MarketplacePurposeEnum,
    MarketProductStatusEnum,
    MarketProductSubstatusEnum,
)
from models.marketplace_models import MarketProduct

from .marketplace_overview_repository import MarketplaceOverviewRepository


class MarketplaceOverviewService:
    """Формирует данные для дашборда и списка кабинетов."""

    def __init__(self, repository: MarketplaceOverviewRepository) -> None:
        self.repository = repository

    @staticmethod
    def _iso(value: datetime | None) -> str | None:
        """Сериализует дату в ISO-строку UTC."""
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()

    @staticmethod
    def _enum_value(value: Any) -> str:
        """Возвращает строковое значение enum или строки."""
        return value.value if hasattr(value, "value") else str(value)

    def _serialize_recent_product(
        self, product: MarketProduct
    ) -> dict[str, Any]:
        """Краткая карточка товара для обзора."""
        status_group = self._enum_value(product.status_group)
        status_substatus = (
            self._enum_value(product.status_substatus)
            if product.status_substatus is not None
            else None
        )
        return {
            "id": str(product.id),
            "marketplace": self._enum_value(product.marketplace),
            "offer_id": product.offer_id,
            "name": product.name,
            "brand": product.brand,
            "marketplace_sku": product.marketplace_sku,
            "primary_image_url": product.primary_image_url,
            "status_group": status_group,
            "status_label": MarketProductStatusEnum.get_display_name(
                status_group
            ),
            "status_substatus": status_substatus,
            "substatus_label": (
                MarketProductSubstatusEnum.get_display_name(status_substatus)
                if status_substatus
                else None
            ),
            "status_name": product.status_name,
            "status_description": product.status_description,
            "is_archived": product.is_archived,
            "is_autoarchived": product.is_autoarchived,
            "has_errors": bool(product.errors),
            "source_updated_at": self._iso(product.source_updated_at),
            "last_synced_at": self._iso(product.last_synced_at),
        }

    async def _build_accounts(
        self,
        *,
        marketplace: MarketplaceEnum | None = None,
    ) -> list[dict[str, Any]]:
        """Формирует список кабинетов с показателями."""
        accounts = await self.repository.list_accounts()
        counts = await self.repository.get_product_counts_by_account()
        items: list[dict[str, Any]] = []
        for account in accounts:
            account_marketplace = MarketplaceEnum(
                self._enum_value(account.marketplace)
            )
            if marketplace is not None and account_marketplace != marketplace:
                continue
            purpose = MarketplacePurposeEnum(self._enum_value(account.purpose))
            account_counts = counts.get(account.id, {})
            last_synced_at = (
                account_counts.get("last_synced_at")
                or account.last_sync_at
                or account_counts.get("last_source_updated_at")
            )
            items.append(
                {
                    "id": str(account.id),
                    "name": account.name,
                    "marketplace": account_marketplace.value,
                    "marketplace_label": (
                        MarketplaceEnum.get_display_name(
                            account_marketplace.value
                        )
                    ),
                    "purpose": purpose.value,
                    "purpose_label": MarketplacePurposeEnum.get_display_name(
                        purpose.value
                    ),
                    "environment": self._enum_value(account.environment),
                    "is_active": account.is_active,
                    "products_count": int(
                        account_counts.get("products", 0) or 0
                    ),
                    "active_products_count": int(
                        account_counts.get("active_products", 0) or 0
                    ),
                    "last_sync_at": self._iso(last_synced_at),
                    "last_success_at": self._iso(account.last_success_at),
                    "last_error": account.last_error,
                    "last_error_at": self._iso(account.last_error_at),
                }
            )
        return items

    async def list_accounts(
        self,
        *,
        marketplace: MarketplaceEnum | None = None,
    ) -> list[dict[str, Any]]:
        """Возвращает список кабинетов маркетплейсов."""
        return await self._build_accounts(marketplace=marketplace)

    async def get_overview(self) -> dict[str, Any]:
        """Возвращает полную сводку для главной страницы."""
        totals = await self.repository.get_product_totals()
        status_rows = await self.repository.get_status_counts()
        substatus_rows = await self.repository.get_substatus_counts()
        categories = await self.repository.get_categories_totals()
        warehouses_count = await self.repository.get_warehouses_count()
        accounts = await self._build_accounts()
        recent_products = await self.repository.get_recent_products(limit=6)

        total_products = int(totals["total"] or 0)

        status_counts: dict[str, int] = {}
        for value, count in status_rows:
            status_counts[self.repository.status_value(value)] = int(count)
        statuses: list[dict[str, Any]] = []
        for status in MarketProductStatusEnum:
            count = status_counts.get(status.value, 0)
            percent = (
                round(count * 100 / total_products, 1)
                if total_products
                else 0.0
            )
            statuses.append(
                {
                    "value": status.value,
                    "label": MarketProductStatusEnum.get_display_name(
                        status.value
                    ),
                    "count": count,
                    "percent": percent,
                }
            )

        substatus_counts: dict[str, int] = {}
        for value, count in substatus_rows:
            substatus_counts[self.repository.status_value(value)] = int(count)
        substatuses: list[dict[str, Any]] = []
        for substatus in MarketProductSubstatusEnum:
            count = substatus_counts.get(substatus.value, 0)
            substatuses.append(
                {
                    "value": substatus.value,
                    "label": MarketProductSubstatusEnum.get_display_name(
                        substatus.value
                    ),
                    "count": count,
                }
            )

        active_accounts = sum(1 for item in accounts if item["is_active"])
        last_synced_values = [
            item["last_sync_at"]
            for item in accounts
            if item.get("last_sync_at")
        ]
        last_synced_at = (
            max(last_synced_values) if last_synced_values else None
        ) or self._iso(totals["last_synced_at"])

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "products": {
                "total": total_products,
                "active": int(totals["active"] or 0),
                "archived": int(totals["archived"] or 0),
                "autoarchived": int(totals["autoarchived"] or 0),
                "with_brand": int(totals["with_brand"] or 0),
                "last_synced_at": self._iso(totals["last_synced_at"]),
                "last_source_updated_at": self._iso(
                    totals["last_source_updated_at"]
                ),
                "statuses": statuses,
                "substatuses": substatuses,
            },
            "accounts": {
                "total": len(accounts),
                "active": active_accounts,
                "items": accounts,
                "last_synced_at": last_synced_at,
            },
            "categories": categories,
            "warehouses_count": warehouses_count,
            "recent_products": [
                self._serialize_recent_product(product)
                for product in recent_products
            ],
            "sales": {
                "has_data": False,
                "orders": 0,
                "revenue": 0,
                "currency": "RUB",
                "period_label": "Последние 30 дней",
                "series": [],
                "message": (
                    "Модуль заказов ещё не подключён. После первой "
                    "синхронизации заказов здесь появится динамика "
                    "продаж и выручки."
                ),
            },
        }
