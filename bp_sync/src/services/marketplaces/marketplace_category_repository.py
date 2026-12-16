"""Репозиторий дерева категорий маркетплейсов."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.enums import MarketplaceCategoryNodeTypeEnum, MarketplaceEnum
from models.marketplace_models import MarketplaceCategory


class MarketplaceCategoryRepository:
    """Запросы и запись узлов категорий маркетплейсов."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(
        self, category_id: uuid.UUID
    ) -> MarketplaceCategory | None:
        """Возвращает узел категории по внутреннему ID."""
        stmt = select(MarketplaceCategory).where(
            MarketplaceCategory.id == category_id
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_key(
        self,
        marketplace: MarketplaceEnum,
        language: str,
        node_type: MarketplaceCategoryNodeTypeEnum,
        external_id: int,
        *,
        parent_id: uuid.UUID | None = None,
    ) -> MarketplaceCategory | None:
        """Возвращает узел по уникальному ключу маркетплейса.

        Для типа товара ключ включает ``parent_id``: один и тот же
        ``type_id`` может принадлежать нескольким категориям.
        """
        stmt = select(MarketplaceCategory).where(
            MarketplaceCategory.marketplace == marketplace,
            MarketplaceCategory.language == language,
            MarketplaceCategory.node_type == node_type,
            MarketplaceCategory.external_id == external_id,
        )
        if node_type == MarketplaceCategoryNodeTypeEnum.TYPE:
            stmt = stmt.where(MarketplaceCategory.parent_id == parent_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_marketplace_language(
        self,
        marketplace: MarketplaceEnum,
        language: str,
    ) -> Sequence[MarketplaceCategory]:
        """Возвращает все узлы дерева маркетплейса на языке."""
        stmt = (
            select(MarketplaceCategory)
            .where(
                MarketplaceCategory.marketplace == marketplace,
                MarketplaceCategory.language == language,
            )
            .order_by(
                MarketplaceCategory.sort_order.asc(),
                MarketplaceCategory.name.asc(),
                MarketplaceCategory.external_id.asc(),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_categories(
        self,
        *,
        marketplace: MarketplaceEnum,
        language: str,
        node_type: MarketplaceCategoryNodeTypeEnum | None = None,
        parent_id: uuid.UUID | None = None,
        root_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[MarketplaceCategory]:
        """Возвращает узлы категорий с фильтрами и пагинацией."""
        stmt = select(MarketplaceCategory).where(
            MarketplaceCategory.marketplace == marketplace,
            MarketplaceCategory.language == language,
        )
        if node_type is not None:
            stmt = stmt.where(MarketplaceCategory.node_type == node_type)
        if root_only:
            stmt = stmt.where(MarketplaceCategory.parent_id.is_(None))
        elif parent_id is not None:
            stmt = stmt.where(MarketplaceCategory.parent_id == parent_id)
        stmt = (
            stmt.order_by(
                MarketplaceCategory.sort_order.asc(),
                MarketplaceCategory.name.asc(),
                MarketplaceCategory.external_id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    def create_category(
        self,
        *,
        category_id: uuid.UUID,
        marketplace: MarketplaceEnum,
        language: str,
        node_type: MarketplaceCategoryNodeTypeEnum,
        external_id: int,
        parent_id: uuid.UUID | None,
        name: str,
        disabled: bool,
        sort_order: int,
        payload: dict[str, Any],
    ) -> MarketplaceCategory:
        """Создаёт ORM-объект узла категории."""
        category = MarketplaceCategory(
            id=category_id,
            marketplace=marketplace,
            language=language,
            node_type=node_type,
            external_id=external_id,
            parent_id=parent_id,
            name=name,
            disabled=disabled,
            sort_order=sort_order,
            payload=payload,
        )
        self.session.add(category)
        return category

    def update_category(
        self,
        category: MarketplaceCategory,
        *,
        parent_id: uuid.UUID | None,
        name: str,
        disabled: bool,
        sort_order: int,
        payload: dict[str, Any],
    ) -> MarketplaceCategory:
        """Обновляет изменяемые поля узла категории."""
        category.parent_id = parent_id
        category.name = name
        category.disabled = disabled
        category.sort_order = sort_order
        category.payload = payload
        return category

    async def flush(self) -> None:
        """Сбрасывает изменения в БД в рамках текущей транзакции."""
        await self.session.flush()

    async def refresh(self, category: MarketplaceCategory) -> None:
        """Перечитывает узел из БД после flush."""
        await self.session.refresh(category)
