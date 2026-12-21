"""Сервис загрузки справочников 1С и связей с маркетплейсами."""

import uuid
from typing import Any

from pydantic import BaseModel

from models.enums import MarketplaceEnum
from models.onec_models import (
    OneCGroup,
    OneCProduct,
    OneCProductMarketplaceLink,
)
from schemas.onec_schemas import (
    OneCGroupRead,
    OneCGroupUpsert,
    OneCProductLinkRead,
    OneCProductLinkUpsert,
    OneCProductRead,
    OneCProductUpsert,
)

from .onec_repository import OneCRepository


class OneCService:
    """Upsert-загрузка групп/товаров 1С и связей с маркетплейсом."""

    def __init__(self, repository: OneCRepository) -> None:
        self.repository = repository

    @staticmethod
    def _build_payload(item: BaseModel) -> dict[str, Any]:
        """Собирает payload: дополнительные поля запроса + payload."""
        extra = dict(getattr(item, "model_extra", None) or {})
        payload_field = getattr(item, "payload", None)
        if isinstance(payload_field, dict):
            extra.update(payload_field)
        return extra

    @staticmethod
    def _check_unique_codes(codes: list[str], entity_name: str) -> None:
        """Проверяет отсутствие дублей кодов в одном запросе."""
        seen: set[str] = set()
        duplicates: list[str] = []
        for code in codes:
            if code in seen and code not in duplicates:
                duplicates.append(code)
            seen.add(code)
        if duplicates:
            raise ValueError(
                f"Дублирующиеся коды в загрузке {entity_name}: "
                f"{', '.join(duplicates[:10])}"
            )

    async def upload_groups(
        self, groups: list[OneCGroupUpsert]
    ) -> dict[str, Any]:
        """Создаёт/обновляет группы 1С и восстанавливает иерархию.

        Родитель может быть указан кодом 1С (``parent_code``) или
        внутренним ID (``parent_id``); группы из одного запроса можно
        передавать в любом порядке. Циклы и отсутствующие родители
        отклоняются с откатом всей загрузки.
        """
        if not groups:
            raise ValueError("Список групп пуст")
        self._check_unique_codes([group.code for group in groups], "групп 1С")

        existing_groups = list(await self.repository.list_all_groups())
        groups_by_code: dict[str, OneCGroup] = {
            group.code: group for group in existing_groups
        }
        groups_by_id: dict[uuid.UUID, OneCGroup] = {
            group.id: group for group in existing_groups
        }
        created = 0
        updated = 0
        uploaded: list[tuple[OneCGroupUpsert, OneCGroup]] = []

        for item in groups:
            payload = self._build_payload(item)
            existing = groups_by_code.get(item.code)
            if existing is None:
                group = self.repository.create_group(
                    group_id=uuid.uuid4(),
                    name=item.name,
                    code=item.code,
                    parent_id=None,
                    payload=payload,
                )
                groups_by_code[group.code] = group
                groups_by_id[group.id] = group
                created += 1
            else:
                group = self.repository.update_group(
                    existing,
                    name=item.name,
                    payload=payload,
                )
                updated += 1
            uploaded.append((item, group))

        # Сначала сохраняем новые группы с parent_id=None: так дочерняя
        # группа из того же батча не вставится раньше родительской и не
        # нарушит self-FK. Иерархия проставляется после резолва ссылок.
        await self.repository.flush()

        desired_parent_ids: dict[uuid.UUID, uuid.UUID | None] = {}
        for item, group in uploaded:
            parent_by_code: OneCGroup | None = None
            parent_by_id: OneCGroup | None = None
            if item.parent_code is not None:
                parent_by_code = groups_by_code.get(item.parent_code)
                if parent_by_code is None:
                    raise LookupError(
                        "Родительская группа с кодом "
                        f"{item.parent_code!r} не найдена"
                    )
            if item.parent_id is not None:
                parent_by_id = groups_by_id.get(item.parent_id)
                if parent_by_id is None:
                    raise LookupError(
                        f"Родительская группа {item.parent_id} не найдена"
                    )
            if (
                parent_by_code is not None
                and parent_by_id is not None
                and parent_by_code.id != parent_by_id.id
            ):
                raise ValueError(
                    "parent_code и parent_id указывают на разные группы"
                )
            parent = parent_by_code or parent_by_id
            if parent is not None and parent.id == group.id:
                raise ValueError("Группа не может быть родителем самой себе")
            desired_parent_ids[group.id] = (
                parent.id if parent is not None else None
            )

        parent_map: dict[uuid.UUID, uuid.UUID | None] = {
            group.id: group.parent_id for group in groups_by_id.values()
        }
        parent_map.update(desired_parent_ids)
        for group_id in desired_parent_ids:
            current = parent_map.get(group_id)
            visited: set[uuid.UUID] = {group_id}
            while current is not None:
                if current == group_id or current in visited:
                    raise ValueError("Обнаружен цикл в дереве групп 1С")
                visited.add(current)
                if current not in parent_map:
                    raise LookupError(
                        f"Родительская группа {current} не найдена"
                    )
                current = parent_map[current]

        for _, group in uploaded:
            group.parent_id = desired_parent_ids[group.id]

        await self.repository.flush()
        return {
            "created": created,
            "updated": updated,
            "total": created + updated,
        }

    async def upload_products(
        self, products: list[OneCProductUpsert]
    ) -> dict[str, Any]:
        """Создаёт/обновляет товары 1С (upsert по коду)."""
        if not products:
            raise ValueError("Список товаров пуст")
        self._check_unique_codes(
            [product.code for product in products], "товаров 1С"
        )

        existing_products = list(
            await self.repository.list_products_by_codes(
                [product.code for product in products]
            )
        )
        products_by_code: dict[str, OneCProduct] = {
            product.code: product for product in existing_products
        }

        group_codes = {
            item.group_code for item in products if item.group_code is not None
        }
        group_ids = {
            item.group_id for item in products if item.group_id is not None
        }
        groups_by_code: dict[str, OneCGroup] = {
            group.code: group
            for group in await self.repository.get_groups_by_codes(group_codes)
        }
        groups_by_id: dict[uuid.UUID, OneCGroup] = {
            group.id: group
            for group in await self.repository.get_groups_by_ids(group_ids)
        }

        created = 0
        updated = 0
        for item in products:
            group_by_code: OneCGroup | None = None
            group_by_id: OneCGroup | None = None
            if item.group_code is not None:
                group_by_code = groups_by_code.get(item.group_code)
                if group_by_code is None:
                    raise LookupError(
                        f"Группа 1С с кодом {item.group_code!r} не найдена"
                    )
            if item.group_id is not None:
                group_by_id = groups_by_id.get(item.group_id)
                if group_by_id is None:
                    raise LookupError(f"Группа 1С {item.group_id} не найдена")
            if (
                group_by_code is not None
                and group_by_id is not None
                and group_by_code.id != group_by_id.id
            ):
                raise ValueError(
                    "group_code и group_id указывают на разные группы"
                )
            group = group_by_code or group_by_id
            group_id = group.id if group is not None else None
            payload = self._build_payload(item)
            existing = products_by_code.get(item.code)
            if existing is None:
                product = self.repository.create_product(
                    product_id=uuid.uuid4(),
                    name=item.name,
                    code=item.code,
                    group_id=group_id,
                    payload=payload,
                )
                products_by_code[product.code] = product
                created += 1
            else:
                self.repository.update_product(
                    existing,
                    name=item.name,
                    group_id=group_id,
                    payload=payload,
                )
                updated += 1

        await self.repository.flush()
        return {
            "created": created,
            "updated": updated,
            "total": created + updated,
        }

    async def upload_links(
        self, links: list[OneCProductLinkUpsert]
    ) -> dict[str, Any]:
        """Создаёт/обновляет связи 1С ↔ маркетплейс.

        Ключ upsert — ``marketplace`` + ``offer_id``. Товар 1С
        резолвится по ``product_code`` или ``one_c_product_id``;
        артикул продавца должен существовать среди загруженных
        карточек соответствующего маркетплейса.
        """
        if not links:
            raise ValueError("Список связей пуст")
        keys_seen: set[tuple[MarketplaceEnum, str]] = set()
        duplicate_keys: list[str] = []
        for item in links:
            key = (item.marketplace, item.offer_id)
            if key in keys_seen:
                duplicate_keys.append(
                    f"{item.marketplace.value}:{item.offer_id}"
                )
            keys_seen.add(key)
        if duplicate_keys:
            raise ValueError(
                "Дублирующиеся связи в загрузке: "
                f"{', '.join(duplicate_keys[:10])}"
            )

        product_codes = {
            item.product_code
            for item in links
            if item.product_code is not None
        }
        product_ids = {
            item.one_c_product_id
            for item in links
            if item.one_c_product_id is not None
        }
        products_by_code: dict[str, OneCProduct] = {
            product.code: product
            for product in await self.repository.list_products_by_codes(
                product_codes
            )
        }
        products_by_id: dict[uuid.UUID, OneCProduct] = {
            product.id: product
            for product in await self.repository.list_products_by_ids(
                product_ids
            )
        }

        resolved_products: list[tuple[OneCProductLinkUpsert, OneCProduct]] = []
        for item in links:
            product_by_code: OneCProduct | None = None
            product_by_id: OneCProduct | None = None
            if item.product_code is not None:
                product_by_code = products_by_code.get(item.product_code)
                if product_by_code is None:
                    raise LookupError(
                        "Товар 1С с кодом " f"{item.product_code!r} не найден"
                    )
            if item.one_c_product_id is not None:
                product_by_id = products_by_id.get(item.one_c_product_id)
                if product_by_id is None:
                    raise LookupError(
                        f"Товар 1С {item.one_c_product_id} не найден"
                    )
            if (
                product_by_code is not None
                and product_by_id is not None
                and product_by_code.id != product_by_id.id
            ):
                raise ValueError(
                    "product_code и one_c_product_id указывают на разные "
                    "товары 1С"
                )
            product = product_by_code or product_by_id
            if product is None:
                raise ValueError(
                    "Для связи нужен product_code или one_c_product_id"
                )
            resolved_products.append((item, product))

        pairs = {(item.marketplace, item.offer_id) for item in links}
        existing_offers = (
            await self.repository.get_existing_marketplace_offers(pairs)
        )
        missing_offers = sorted(
            f"{marketplace.value}:{offer_id}"
            for marketplace, offer_id in pairs - existing_offers
        )
        if missing_offers:
            raise LookupError(
                "Артикул продавца не найден среди товаров маркетплейса: "
                f"{', '.join(missing_offers[:10])}"
            )

        existing_links = await self.repository.list_links_by_offer_ids(
            offer_ids={item.offer_id for item in links},
            marketplaces={item.marketplace for item in links},
        )
        links_by_key: dict[
            tuple[MarketplaceEnum, str], OneCProductMarketplaceLink
        ] = {}
        for link in existing_links:
            key = (MarketplaceEnum(link.marketplace), link.offer_id)
            links_by_key[key] = link

        created = 0
        updated = 0
        for item, product in resolved_products:
            key = (item.marketplace, item.offer_id)
            payload = self._build_payload(item)
            existing = links_by_key.get(key)
            if existing is None:
                link = self.repository.create_link(
                    link_id=uuid.uuid4(),
                    one_c_product_id=product.id,
                    marketplace=item.marketplace,
                    offer_id=item.offer_id,
                    payload=payload,
                )
                links_by_key[key] = link
                created += 1
            else:
                self.repository.update_link(
                    existing,
                    one_c_product_id=product.id,
                    payload=payload,
                )
                updated += 1

        await self.repository.flush()
        return {
            "created": created,
            "updated": updated,
            "total": created + updated,
        }

    async def list_groups(
        self,
        *,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Возвращает сохранённые группы 1С."""
        groups, total = await self.repository.list_groups(
            search=search,
            limit=limit,
            offset=offset,
        )
        items = [
            OneCGroupRead.model_validate(group).model_dump(mode="json")
            for group in groups
        ]
        return {"count": len(items), "total": total, "groups": items}

    async def list_products(
        self,
        *,
        search: str | None = None,
        group_code: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Возвращает сохранённые товары 1С."""
        group_id: uuid.UUID | None = None
        if group_code:
            groups = await self.repository.get_groups_by_codes([group_code])
            if not groups:
                raise LookupError(
                    f"Группа 1С с кодом {group_code!r} не найдена"
                )
            group_id = groups[0].id
        products, total = await self.repository.list_products(
            search=search,
            group_id=group_id,
            limit=limit,
            offset=offset,
        )
        product_ids = [product.id for product in products]
        group_ids = {
            product.group_id
            for product in products
            if product.group_id is not None
        }
        groups = {
            group.id: group
            for group in await self.repository.get_groups_by_ids(group_ids)
        }
        links_by_product_id: dict[
            uuid.UUID, list[OneCProductMarketplaceLink]
        ] = {}
        for link in await self.repository.list_links_by_product_ids(
            product_ids
        ):
            links_by_product_id.setdefault(link.one_c_product_id, []).append(
                link
            )
        items: list[dict[str, Any]] = []
        for product in products:
            item = OneCProductRead.model_validate(product).model_dump(
                mode="json"
            )
            group = groups.get(product.group_id)
            item["group_code"] = group.code if group is not None else None
            item["group_name"] = group.name if group is not None else None
            item["links"] = [
                OneCProductLinkRead.model_validate(link).model_dump(
                    mode="json"
                )
                for link in links_by_product_id.get(product.id, [])
            ]
            items.append(item)
        return {"count": len(items), "total": total, "products": items}

    async def list_links(
        self,
        *,
        marketplace: MarketplaceEnum | None = None,
        product_code: str | None = None,
        offer_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Возвращает сохранённые связи 1С ↔ маркетплейс."""
        one_c_product_id: uuid.UUID | None = None
        if product_code:
            products = await self.repository.list_products_by_codes(
                [product_code]
            )
            if not products:
                raise LookupError(
                    f"Товар 1С с кодом {product_code!r} не найден"
                )
            one_c_product_id = products[0].id
        links, total = await self.repository.list_links(
            marketplace=marketplace,
            one_c_product_id=one_c_product_id,
            offer_id=offer_id,
            limit=limit,
            offset=offset,
        )
        items = [
            OneCProductLinkRead.model_validate(link).model_dump(mode="json")
            for link in links
        ]
        return {"count": len(items), "total": total, "links": items}
