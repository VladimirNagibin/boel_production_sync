"""Репозиторий справочников 1С и связей с маркетплейсами."""

import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.enums import MarketplaceEnum
from models.marketplace_models import MarketProduct
from models.onec_models import (
    OneCGroup,
    OneCProduct,
    OneCProductMarketplaceLink,
)


class OneCRepository:
    """Запросы и запись групп, товаров 1С и их связей."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ----- Группы 1С -----
    async def list_all_groups(self) -> Sequence[OneCGroup]:
        """Возвращает все группы 1С (для проверки иерархии)."""
        result = await self.session.execute(select(OneCGroup))
        return result.scalars().all()

    async def get_groups_by_codes(
        self, codes: Iterable[str]
    ) -> Sequence[OneCGroup]:
        """Возвращает группы по кодам 1С."""
        code_list = list(codes)
        if not code_list:
            return []
        result = await self.session.execute(
            select(OneCGroup).where(OneCGroup.code.in_(code_list))
        )
        return result.scalars().all()

    async def get_groups_by_ids(
        self, ids: Iterable[uuid.UUID]
    ) -> Sequence[OneCGroup]:
        """Возвращает группы по внутренним ID."""
        id_list = list(ids)
        if not id_list:
            return []
        result = await self.session.execute(
            select(OneCGroup).where(OneCGroup.id.in_(id_list))
        )
        return result.scalars().all()

    async def list_groups(
        self,
        *,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[Sequence[OneCGroup], int]:
        """Возвращает группы с поиском и пагинацией."""
        conditions = []
        if search:
            pattern = f"%{search.strip().lower()}%"
            conditions.append(
                or_(
                    func.lower(OneCGroup.name).like(pattern),
                    func.lower(OneCGroup.code).like(pattern),
                )
            )
        total_stmt = select(func.count()).select_from(OneCGroup)
        stmt = select(OneCGroup)
        if conditions:
            total_stmt = total_stmt.where(*conditions)
            stmt = stmt.where(*conditions)
        total = int((await self.session.execute(total_stmt)).scalar_one() or 0)
        stmt = (
            stmt.order_by(OneCGroup.name.asc(), OneCGroup.code.asc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all(), total

    def create_group(
        self,
        *,
        group_id: uuid.UUID,
        name: str,
        code: str,
        parent_id: uuid.UUID | None,
        payload: dict[str, Any],
    ) -> OneCGroup:
        """Создаёт ORM-объект группы 1С."""
        group = OneCGroup(
            id=group_id,
            name=name,
            code=code,
            parent_id=parent_id,
            payload=payload,
        )
        self.session.add(group)
        return group

    def update_group(
        self,
        group: OneCGroup,
        *,
        name: str,
        payload: dict[str, Any],
    ) -> OneCGroup:
        """Обновляет поля группы 1С (родитель задаётся отдельно)."""
        group.name = name
        group.payload = payload
        return group

    # ----- Товары 1С -----
    async def list_products_by_codes(
        self, codes: Iterable[str]
    ) -> Sequence[OneCProduct]:
        """Возвращает товары 1С по кодам."""
        code_list = list(codes)
        if not code_list:
            return []
        result = await self.session.execute(
            select(OneCProduct).where(OneCProduct.code.in_(code_list))
        )
        return result.scalars().all()

    async def list_products_by_ids(
        self, ids: Iterable[uuid.UUID]
    ) -> Sequence[OneCProduct]:
        """Возвращает товары 1С по внутренним ID."""
        id_list = list(ids)
        if not id_list:
            return []
        result = await self.session.execute(
            select(OneCProduct).where(OneCProduct.id.in_(id_list))
        )
        return result.scalars().all()

    async def list_products(
        self,
        *,
        search: str | None = None,
        group_id: uuid.UUID | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[Sequence[OneCProduct], int]:
        """Возвращает товары 1С с фильтрами и пагинацией."""
        conditions = []
        if search:
            pattern = f"%{search.strip().lower()}%"
            conditions.append(
                or_(
                    func.lower(OneCProduct.name).like(pattern),
                    func.lower(OneCProduct.code).like(pattern),
                )
            )
        if group_id is not None:
            conditions.append(OneCProduct.group_id == group_id)
        total_stmt = select(func.count()).select_from(OneCProduct)
        stmt = select(OneCProduct)
        if conditions:
            total_stmt = total_stmt.where(*conditions)
            stmt = stmt.where(*conditions)
        total = int((await self.session.execute(total_stmt)).scalar_one() or 0)
        stmt = (
            stmt.order_by(OneCProduct.name.asc(), OneCProduct.code.asc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all(), total

    def create_product(
        self,
        *,
        product_id: uuid.UUID,
        name: str,
        code: str,
        group_id: uuid.UUID | None,
        payload: dict[str, Any],
    ) -> OneCProduct:
        """Создаёт ORM-объект товара 1С."""
        product = OneCProduct(
            id=product_id,
            name=name,
            code=code,
            group_id=group_id,
            payload=payload,
        )
        self.session.add(product)
        return product

    def update_product(
        self,
        product: OneCProduct,
        *,
        name: str,
        group_id: uuid.UUID | None,
        payload: dict[str, Any],
    ) -> OneCProduct:
        """Обновляет поля товара 1С."""
        product.name = name
        product.group_id = group_id
        product.payload = payload
        return product

    # ----- Связи 1С ↔ маркетплейс -----
    async def get_existing_marketplace_offers(
        self,
        pairs: Iterable[tuple[MarketplaceEnum, str]],
    ) -> set[tuple[MarketplaceEnum, str]]:
        """Возвращает существующие пары (маркетплейс, offer_id)."""
        pair_list = list(pairs)
        if not pair_list:
            return set()
        marketplaces = {marketplace for marketplace, _ in pair_list}
        offer_ids = {offer_id for _, offer_id in pair_list}
        result = await self.session.execute(
            select(MarketProduct.marketplace, MarketProduct.offer_id)
            .where(
                MarketProduct.marketplace.in_(marketplaces),
                MarketProduct.offer_id.in_(offer_ids),
            )
            .distinct()
        )
        existing: set[tuple[MarketplaceEnum, str]] = set()
        for marketplace, offer_id in result.all():
            existing.add((MarketplaceEnum(marketplace), str(offer_id)))
        return existing

    async def list_links_by_offer_ids(
        self,
        offer_ids: Iterable[str],
        marketplaces: Iterable[MarketplaceEnum] | None = None,
    ) -> Sequence[OneCProductMarketplaceLink]:
        """Возвращает связи по артикулам продавца (и фильтру площадок)."""
        offer_list = list(offer_ids)
        if not offer_list:
            return []
        stmt = select(OneCProductMarketplaceLink).where(
            OneCProductMarketplaceLink.offer_id.in_(offer_list)
        )
        if marketplaces is not None:
            marketplace_list = list(marketplaces)
            if not marketplace_list:
                return []
            stmt = stmt.where(
                OneCProductMarketplaceLink.marketplace.in_(marketplace_list)
            )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_links_by_product_ids(
        self, product_ids: Iterable[uuid.UUID]
    ) -> Sequence[OneCProductMarketplaceLink]:
        """Возвращает связи для набора товаров 1С."""
        id_list = list(product_ids)
        if not id_list:
            return []
        result = await self.session.execute(
            select(OneCProductMarketplaceLink)
            .where(OneCProductMarketplaceLink.one_c_product_id.in_(id_list))
            .order_by(
                OneCProductMarketplaceLink.marketplace.asc(),
                OneCProductMarketplaceLink.offer_id.asc(),
            )
        )
        return result.scalars().all()

    async def list_links(
        self,
        *,
        marketplace: MarketplaceEnum | None = None,
        one_c_product_id: uuid.UUID | None = None,
        offer_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[Sequence[OneCProductMarketplaceLink], int]:
        """Возвращает связи с фильтрами и пагинацией."""
        conditions = []
        if marketplace is not None:
            conditions.append(
                OneCProductMarketplaceLink.marketplace == marketplace
            )
        if one_c_product_id is not None:
            conditions.append(
                OneCProductMarketplaceLink.one_c_product_id == one_c_product_id
            )
        if offer_id:
            conditions.append(
                OneCProductMarketplaceLink.offer_id == offer_id.strip()
            )
        total_stmt = select(func.count()).select_from(
            OneCProductMarketplaceLink
        )
        stmt = select(OneCProductMarketplaceLink)
        if conditions:
            total_stmt = total_stmt.where(*conditions)
            stmt = stmt.where(*conditions)
        total = int((await self.session.execute(total_stmt)).scalar_one() or 0)
        stmt = (
            stmt.order_by(
                OneCProductMarketplaceLink.marketplace.asc(),
                OneCProductMarketplaceLink.offer_id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all(), total

    def create_link(
        self,
        *,
        link_id: uuid.UUID,
        one_c_product_id: uuid.UUID,
        marketplace: MarketplaceEnum,
        offer_id: str,
        payload: dict[str, Any],
    ) -> OneCProductMarketplaceLink:
        """Создаёт ORM-объект связи с маркетплейсом."""
        link = OneCProductMarketplaceLink(
            id=link_id,
            one_c_product_id=one_c_product_id,
            marketplace=marketplace,
            offer_id=offer_id,
            payload=payload,
        )
        self.session.add(link)
        return link

    def update_link(
        self,
        link: OneCProductMarketplaceLink,
        *,
        one_c_product_id: uuid.UUID,
        payload: dict[str, Any],
    ) -> OneCProductMarketplaceLink:
        """Обновляет связь с маркетплейсом (ключ неизменен)."""
        link.one_c_product_id = one_c_product_id
        link.payload = payload
        return link

    async def flush(self) -> None:
        """Сбрасывает изменения сессии в БД."""
        await self.session.flush()
