"""Репозиторий агрегатов для обзора маркетплейсов."""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.enums import MarketProductStatusEnum, MarketProductSubstatusEnum
from models.marketplace_models import (
    MarketplaceAccount,
    MarketplaceCategory,
    MarketplaceWarehouse,
    MarketProduct,
)


class MarketplaceOverviewRepository:
    """Запросы статистики для главной страницы маркетплейсов."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_product_totals(self) -> dict[str, Any]:
        """Возвращает общие счётчики товаров."""
        stmt = select(
            func.count(MarketProduct.id),
            func.count(MarketProduct.id).filter(
                MarketProduct.is_active.is_(True)
            ),
            func.count(MarketProduct.id).filter(
                MarketProduct.is_archived.is_(True)
            ),
            func.count(MarketProduct.id).filter(
                MarketProduct.is_autoarchived.is_(True)
            ),
            func.count(MarketProduct.id).filter(
                MarketProduct.brand.is_not(None)
            ),
            func.max(MarketProduct.last_synced_at),
            func.max(MarketProduct.source_updated_at),
        )
        row = (await self.session.execute(stmt)).one()
        return {
            "total": int(row[0] or 0),
            "active": int(row[1] or 0),
            "archived": int(row[2] or 0),
            "autoarchived": int(row[3] or 0),
            "with_brand": int(row[4] or 0),
            "last_synced_at": row[5],
            "last_source_updated_at": row[6],
        }

    async def get_status_counts(
        self,
    ) -> Sequence[tuple[Any, int]]:
        """Возвращает распределение товаров по основным статусам."""
        stmt = (
            select(
                MarketProduct.status_group,
                func.count(MarketProduct.id),
            )
            .group_by(MarketProduct.status_group)
            .order_by(MarketProduct.status_group)
        )
        return (await self.session.execute(stmt)).all()

    async def get_substatus_counts(
        self,
    ) -> Sequence[tuple[Any, int]]:
        """Возвращает распределение товаров по подстатусам."""
        stmt = (
            select(
                MarketProduct.status_substatus,
                func.count(MarketProduct.id),
            )
            .where(MarketProduct.status_substatus.is_not(None))
            .group_by(MarketProduct.status_substatus)
            .order_by(MarketProduct.status_substatus)
        )
        return (await self.session.execute(stmt)).all()

    async def list_accounts(self) -> Sequence[MarketplaceAccount]:
        """Возвращает кабинеты маркетплейсов."""
        stmt = select(MarketplaceAccount).order_by(
            MarketplaceAccount.is_active.desc(),
            MarketplaceAccount.marketplace.asc(),
            MarketplaceAccount.name.asc(),
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def get_product_counts_by_account(
        self,
    ) -> dict[uuid.UUID, dict[str, Any]]:
        """Возвращает счётчики и время синхронизации по кабинетам."""
        stmt = select(
            MarketProduct.account_id,
            func.count(MarketProduct.id),
            func.count(MarketProduct.id).filter(
                MarketProduct.is_active.is_(True)
            ),
            func.max(MarketProduct.last_synced_at),
            func.max(MarketProduct.source_updated_at),
        ).group_by(MarketProduct.account_id)
        rows = (await self.session.execute(stmt)).all()
        return {
            row[0]: {
                "products": int(row[1] or 0),
                "active_products": int(row[2] or 0),
                "last_synced_at": row[3],
                "last_source_updated_at": row[4],
            }
            for row in rows
        }

    async def get_recent_products(
        self, limit: int = 6
    ) -> Sequence[MarketProduct]:
        """Возвращает недавно обновлённые товары."""
        order_dt = func.coalesce(
            MarketProduct.source_updated_at,
            MarketProduct.last_synced_at,
            MarketProduct.created_at,
        )
        stmt = (
            select(MarketProduct)
            .order_by(order_dt.desc(), MarketProduct.name.asc())
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def get_categories_totals(self) -> dict[str, Any]:
        """Возвращает количество категорий и список языков."""
        total = (
            await self.session.execute(
                select(func.count(MarketplaceCategory.id))
            )
        ).scalar_one()
        languages = (
            (
                await self.session.execute(
                    select(MarketplaceCategory.language)
                    .where(MarketplaceCategory.language.is_not(None))
                    .distinct()
                    .order_by(MarketplaceCategory.language)
                )
            )
            .scalars()
            .all()
        )
        return {
            "total": int(total or 0),
            "languages": [str(language) for language in languages],
        }

    async def get_warehouses_count(self) -> int:
        """Возвращает количество складов маркетплейсов."""
        value = (
            await self.session.execute(
                select(func.count(MarketplaceWarehouse.id))
            )
        ).scalar_one()
        return int(value or 0)

    @staticmethod
    def status_value(value: Any) -> str:
        """Приводит значение enum статуса к строке."""
        if isinstance(value, MarketProductStatusEnum):
            return value.value
        if isinstance(value, MarketProductSubstatusEnum):
            return value.value
        return str(value) if value is not None else "unknown"

    @staticmethod
    def iso(value: datetime | None) -> str | None:
        """Сериализует datetime в ISO-строку."""
        return value.isoformat() if value is not None else None
