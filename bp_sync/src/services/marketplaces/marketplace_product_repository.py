"""Репозиторий карточек товаров маркетплейсов."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.enums import (
    MarketplaceEnum,
    MarketProductStatusEnum,
    MarketProductSubstatusEnum,
)
from models.marketplace_models import MarketProduct, MarketProductVariant


class MarketplaceProductRepository:
    """Запросы и запись товаров и их вариантов."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, product_id: uuid.UUID) -> MarketProduct | None:
        """Возвращает товар по внутреннему ID с вариантами."""
        stmt = (
            select(MarketProduct)
            .where(MarketProduct.id == product_id)
            .options(selectinload(MarketProduct.variants))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_offer_id(
        self, account_id: uuid.UUID, offer_id: str
    ) -> MarketProduct | None:
        """Возвращает товар кабинета по артикулу продавца."""
        stmt = (
            select(MarketProduct)
            .where(
                MarketProduct.account_id == account_id,
                MarketProduct.offer_id == offer_id,
            )
            .options(selectinload(MarketProduct.variants))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_marketplace_product_id(
        self, account_id: uuid.UUID, marketplace_product_id: str
    ) -> MarketProduct | None:
        """Возвращает товар кабинета по ID карточки площадки."""
        stmt = (
            select(MarketProduct)
            .where(
                MarketProduct.account_id == account_id,
                MarketProduct.marketplace_product_id == marketplace_product_id,
            )
            .options(selectinload(MarketProduct.variants))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_account_with_variants(
        self, account_id: uuid.UUID
    ) -> Sequence[MarketProduct]:
        """Возвращает все товары кабинета с вариантами."""
        stmt = (
            select(MarketProduct)
            .where(MarketProduct.account_id == account_id)
            .options(selectinload(MarketProduct.variants))
            .order_by(
                MarketProduct.offer_id.asc(),
                MarketProduct.id.asc(),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    def _apply_list_filters(
        self,
        stmt: Any,
        *,
        marketplace: MarketplaceEnum | None = None,
        account_id: uuid.UUID | None = None,
        offer_id: str | None = None,
        market_category_id: uuid.UUID | None = None,
        market_type_id: uuid.UUID | None = None,
        is_archived: bool | None = None,
        is_autoarchived: bool | None = None,
        is_active: bool | None = None,
        status_group: MarketProductStatusEnum | None = None,
        status_substatus: MarketProductSubstatusEnum | None = None,
        search: str | None = None,
    ) -> Any:
        """Применяет фильтры списка товаров к запросу."""
        if marketplace is not None:
            stmt = stmt.where(MarketProduct.marketplace == marketplace)
        if account_id is not None:
            stmt = stmt.where(MarketProduct.account_id == account_id)
        if offer_id:
            stmt = stmt.where(MarketProduct.offer_id == offer_id)
        if market_category_id is not None:
            stmt = stmt.where(
                MarketProduct.market_category_id == market_category_id
            )
        if market_type_id is not None:
            stmt = stmt.where(MarketProduct.market_type_id == market_type_id)
        if is_archived is not None:
            stmt = stmt.where(MarketProduct.is_archived == is_archived)
        if is_autoarchived is not None:
            stmt = stmt.where(MarketProduct.is_autoarchived == is_autoarchived)
        if is_active is not None:
            stmt = stmt.where(MarketProduct.is_active == is_active)
        if status_group is not None:
            stmt = stmt.where(MarketProduct.status_group == status_group)
        if status_substatus is not None:
            stmt = stmt.where(
                MarketProduct.status_substatus == status_substatus
            )
        if search:
            pattern = f"%{search.strip().lower()}%"
            variant_match = (
                select(MarketProductVariant.id)
                .where(
                    MarketProductVariant.product_id == MarketProduct.id,
                    or_(
                        func.lower(
                            func.coalesce(
                                MarketProductVariant.external_variant_id,
                                "",
                            )
                        ).like(pattern),
                        func.lower(
                            func.coalesce(
                                MarketProductVariant.marketplace_sku,
                                "",
                            )
                        ).like(pattern),
                        func.lower(
                            func.coalesce(MarketProductVariant.seller_sku, "")
                        ).like(pattern),
                        func.lower(
                            cast(MarketProductVariant.barcodes, String)
                        ).like(pattern),
                    ),
                )
                .exists()
            )
            stmt = stmt.where(
                or_(
                    func.lower(MarketProduct.name).like(pattern),
                    func.lower(MarketProduct.offer_id).like(pattern),
                    func.lower(
                        func.coalesce(MarketProduct.marketplace_product_id, "")
                    ).like(pattern),
                    func.lower(
                        func.coalesce(MarketProduct.marketplace_sku, "")
                    ).like(pattern),
                    func.lower(func.coalesce(MarketProduct.brand, "")).like(
                        pattern
                    ),
                    variant_match,
                )
            )
        return stmt

    async def list_products(
        self,
        *,
        marketplace: MarketplaceEnum | None = None,
        account_id: uuid.UUID | None = None,
        offer_id: str | None = None,
        market_category_id: uuid.UUID | None = None,
        market_type_id: uuid.UUID | None = None,
        is_archived: bool | None = None,
        is_autoarchived: bool | None = None,
        is_active: bool | None = None,
        status_group: MarketProductStatusEnum | None = None,
        status_substatus: MarketProductSubstatusEnum | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[MarketProduct]:
        """Возвращает товары с фильтрами и пагинацией."""
        stmt = select(MarketProduct).options(
            selectinload(MarketProduct.variants)
        )
        stmt = self._apply_list_filters(
            stmt,
            marketplace=marketplace,
            account_id=account_id,
            offer_id=offer_id,
            market_category_id=market_category_id,
            market_type_id=market_type_id,
            is_archived=is_archived,
            is_autoarchived=is_autoarchived,
            is_active=is_active,
            status_group=status_group,
            status_substatus=status_substatus,
            search=search,
        )
        stmt = (
            stmt.order_by(
                MarketProduct.name.asc(),
                MarketProduct.offer_id.asc(),
                MarketProduct.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def count_products(
        self,
        *,
        marketplace: MarketplaceEnum | None = None,
        account_id: uuid.UUID | None = None,
        offer_id: str | None = None,
        market_category_id: uuid.UUID | None = None,
        market_type_id: uuid.UUID | None = None,
        is_archived: bool | None = None,
        is_autoarchived: bool | None = None,
        is_active: bool | None = None,
        status_group: MarketProductStatusEnum | None = None,
        status_substatus: MarketProductSubstatusEnum | None = None,
        search: str | None = None,
    ) -> int:
        """Возвращает количество товаров по тем же фильтрам."""
        stmt = select(func.count(MarketProduct.id))
        stmt = self._apply_list_filters(
            stmt,
            marketplace=marketplace,
            account_id=account_id,
            offer_id=offer_id,
            market_category_id=market_category_id,
            market_type_id=market_type_id,
            is_archived=is_archived,
            is_autoarchived=is_autoarchived,
            is_active=is_active,
            status_group=status_group,
            status_substatus=status_substatus,
            search=search,
        )
        result = await self.session.execute(stmt)
        return int(result.scalar_one() or 0)

    def create_product(
        self,
        *,
        product_id: uuid.UUID,
        values: dict[str, Any],
    ) -> MarketProduct:
        """Создаёт ORM-объект товара."""
        product = MarketProduct(id=product_id, **values)
        self.session.add(product)
        return product

    def update_product(
        self,
        product: MarketProduct,
        values: dict[str, Any],
    ) -> MarketProduct:
        """Обновляет поля товара."""
        for field, value in values.items():
            setattr(product, field, value)
        return product

    def create_variant(
        self,
        product: MarketProduct,
        *,
        variant_id: uuid.UUID,
        values: dict[str, Any],
    ) -> MarketProductVariant:
        """Создаёт вариант и привязывает его к товару."""
        variant = MarketProductVariant(
            id=variant_id,
            product_id=product.id,
            **values,
        )
        product.variants.append(variant)
        return variant

    def update_variant(
        self,
        variant: MarketProductVariant,
        values: dict[str, Any],
    ) -> MarketProductVariant:
        """Обновляет поля варианта."""
        for field, value in values.items():
            setattr(variant, field, value)
        return variant

    async def flush(self) -> None:
        """Сбрасывает изменения в БД в рамках транзакции."""
        await self.session.flush()

    async def refresh(self, product: MarketProduct) -> None:
        """Перечитывает товар из БД после flush."""
        await self.session.refresh(product)
