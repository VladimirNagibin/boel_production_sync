"""Сервис дерева категорий маркетплейсов."""

import uuid
from typing import Any

from pydantic import ValidationError

from core.logger import logger
from models.enums import MarketplaceCategoryNodeTypeEnum, MarketplaceEnum
from models.marketplace_models import MarketplaceCategory
from schemas.marketplace_schemas import (
    MarketplaceCategoryRead,
    MarketplaceCategoryTreeNode,
    MarketplaceCategoryUpsert,
)
from services.exceptions import MarketplaceApiError

from .marketplace_category_repository import MarketplaceCategoryRepository
from .marketplace_services import MarketplaceService


class MarketplaceCategoryService:
    """Создание, обновление и загрузка дерева категорий."""

    def __init__(
        self,
        repository: MarketplaceCategoryRepository,
        marketplace_service: MarketplaceService | None = None,
    ) -> None:
        self.repository = repository
        self.marketplace_service = marketplace_service

    @staticmethod
    def _serialize_category(
        category: MarketplaceCategory,
    ) -> dict[str, Any]:
        """Преобразует ORM-узел в JSON-совместимый словарь."""
        return MarketplaceCategoryRead.model_validate(category).model_dump(
            mode="json"
        )

    @staticmethod
    def _extract_node(
        node: MarketplaceCategoryTreeNode,
    ) -> tuple[MarketplaceCategoryNodeTypeEnum, int, str]:
        """Возвращает тип узла, внешний ID и название."""
        if node.type_id is not None:
            if node.type_name is None:
                raise ValueError(
                    f"У типа товара {node.type_id} отсутствует type_name"
                )
            return (
                MarketplaceCategoryNodeTypeEnum.TYPE,
                node.type_id,
                node.type_name,
            )
        if node.description_category_id is None or node.category_name is None:
            raise ValueError(
                "Узел категории должен содержать description_category_id "
                "и category_name"
            )
        return (
            MarketplaceCategoryNodeTypeEnum.CATEGORY,
            node.description_category_id,
            node.category_name,
        )

    @staticmethod
    def _normalize_language(language: str) -> str:
        return language.strip().upper()

    async def upsert_category(
        self,
        data: MarketplaceCategoryUpsert,
    ) -> dict[str, Any]:
        """Создаёт или обновляет одно значение категории."""
        language = self._normalize_language(data.language)
        parent: MarketplaceCategory | None = None
        if data.parent_id is not None:
            parent = await self.repository.get_by_id(data.parent_id)
            if parent is None:
                raise LookupError(
                    f"Родительский узел {data.parent_id} не найден"
                )
            if (
                MarketplaceEnum(parent.marketplace) != data.marketplace
                or parent.language != language
            ):
                raise ValueError(
                    "Родительский узел относится к другому маркетплейсу "
                    "или языку"
                )
            if parent.node_type != MarketplaceCategoryNodeTypeEnum.CATEGORY:
                raise ValueError(
                    "Родительским узлом может быть только category"
                )
        if (
            data.node_type == MarketplaceCategoryNodeTypeEnum.TYPE
            and parent is None
        ):
            raise ValueError("Для узла type необходимо указать parent_id")

        existing = await self.repository.get_by_key(
            data.marketplace,
            language,
            data.node_type,
            data.external_id,
            parent_id=data.parent_id,
        )
        payload = dict(data.payload)
        if existing is None:
            category = self.repository.create_category(
                category_id=uuid.uuid4(),
                marketplace=data.marketplace,
                language=language,
                node_type=data.node_type,
                external_id=data.external_id,
                parent_id=data.parent_id,
                name=data.name,
                disabled=data.disabled,
                sort_order=data.sort_order,
                payload=payload,
            )
            created = True
        else:
            if data.parent_id == existing.id:
                raise ValueError("Узел не может быть родителем самому себе")
            if parent is not None:
                await self._ensure_no_cycle(existing.id, parent)
            category = self.repository.update_category(
                existing,
                parent_id=data.parent_id,
                name=data.name,
                disabled=data.disabled,
                sort_order=data.sort_order,
                payload=payload,
            )
            created = False

        await self.repository.flush()
        await self.repository.refresh(category)
        return {
            "created": created,
            "category": self._serialize_category(category),
        }

    async def _ensure_no_cycle(
        self,
        node_id: uuid.UUID,
        parent: MarketplaceCategory,
    ) -> None:
        """Проверяет, что новый родитель не является потомком узла."""
        seen: set[uuid.UUID] = set()
        current: MarketplaceCategory | None = parent
        while current is not None:
            if current.id == node_id:
                raise ValueError(
                    "Нельзя сделать потомка родителем узла: цикл в дереве"
                )
            if current.id in seen:
                break
            seen.add(current.id)
            if current.parent_id is None:
                break
            current = await self.repository.get_by_id(current.parent_id)

    async def upsert_tree(
        self,
        *,
        marketplace: MarketplaceEnum,
        language: str,
        tree: list[MarketplaceCategoryTreeNode],
    ) -> dict[str, Any]:
        """Создаёт/обновляет дерево категорий в БД.

        Категории сопоставляются по ``marketplace + language +
        external_id``; типы товаров — ещё и по родителю, потому что
        один ``type_id`` Ozon может встречаться в нескольких
        категориях. Существующие записи обновляются, новые создаются.
        Родительские связи восстанавливаются по вложенности
        ``children``.
        """
        normalized_language = self._normalize_language(language)
        existing_categories = (
            await self.repository.list_by_marketplace_language(
                marketplace,
                normalized_language,
            )
        )
        existing_map: dict[
            tuple[MarketplaceCategoryNodeTypeEnum, int, uuid.UUID | None],
            MarketplaceCategory,
        ] = {}
        for category in existing_categories:
            node_type = MarketplaceCategoryNodeTypeEnum(category.node_type)
            parent_key = (
                category.parent_id
                if node_type == MarketplaceCategoryNodeTypeEnum.TYPE
                else None
            )
            existing_map[(node_type, category.external_id, parent_key)] = (
                category
            )
        seen_keys: set[
            tuple[MarketplaceCategoryNodeTypeEnum, int, uuid.UUID | None]
        ] = set()
        created = 0
        updated = 0

        def visit(
            nodes: list[MarketplaceCategoryTreeNode],
            parent: MarketplaceCategory | None,
        ) -> None:
            nonlocal created, updated
            for sort_order, node in enumerate(nodes):
                node_type, external_id, name = self._extract_node(node)
                if (
                    node_type == MarketplaceCategoryNodeTypeEnum.TYPE
                    and parent is None
                ):
                    raise ValueError(
                        f"Узел type {external_id} должен быть дочерним "
                        "у категории"
                    )
                if (
                    parent is not None
                    and parent.node_type
                    != MarketplaceCategoryNodeTypeEnum.CATEGORY
                ):
                    raise ValueError(
                        f"Узел {parent.node_type.value} "
                        f"{parent.external_id} не может иметь дочерних"
                    )
                if (
                    node_type == MarketplaceCategoryNodeTypeEnum.TYPE
                    and node.children
                ):
                    raise ValueError(
                        f"Узел type {external_id} не может иметь дочерних"
                    )

                key_parent_id = (
                    parent.id
                    if node_type == MarketplaceCategoryNodeTypeEnum.TYPE
                    and parent is not None
                    else None
                )
                key = (node_type, external_id, key_parent_id)
                if key in seen_keys:
                    logger.warning(
                        "Дублирующийся узел дерева категорий пропущен: "
                        "%s %s (parent_id=%s)",
                        node_type.value,
                        external_id,
                        key_parent_id,
                    )
                    existing_duplicate = existing_map.get(key)
                    if node.children and existing_duplicate is not None:
                        visit(node.children, existing_duplicate)
                    continue
                seen_keys.add(key)

                parent_id = parent.id if parent is not None else None
                payload = node.model_dump(
                    exclude={"children"},
                    exclude_none=True,
                    mode="json",
                )
                existing = existing_map.get(key)
                if existing is None:
                    category = self.repository.create_category(
                        category_id=uuid.uuid4(),
                        marketplace=marketplace,
                        language=normalized_language,
                        node_type=node_type,
                        external_id=external_id,
                        parent_id=parent_id,
                        name=name,
                        disabled=node.disabled,
                        sort_order=sort_order,
                        payload=payload,
                    )
                    existing_map[key] = category
                    created += 1
                else:
                    category = self.repository.update_category(
                        existing,
                        parent_id=parent_id,
                        name=name,
                        disabled=node.disabled,
                        sort_order=sort_order,
                        payload=payload,
                    )
                    updated += 1
                if node.children:
                    visit(node.children, category)

        visit(tree, None)
        await self.repository.flush()
        return {
            "marketplace": marketplace.value,
            "language": normalized_language,
            "total": created + updated,
            "created": created,
            "updated": updated,
        }

    async def sync_from_api(
        self,
        *,
        marketplace: MarketplaceEnum = MarketplaceEnum.OZON,
        account_id: uuid.UUID | None = None,
        language: str = "RU",
    ) -> dict[str, Any]:
        """Загружает дерево из API маркетплейса и сохраняет в БД."""
        if self.marketplace_service is None:
            raise RuntimeError(
                "MarketplaceService не передан в MarketplaceCategoryService"
            )
        normalized_language = self._normalize_language(language)
        tree_data = await self.marketplace_service.get_category_tree(
            marketplace=marketplace,
            account_id=account_id,
            language=normalized_language,
        )
        try:
            nodes = [
                MarketplaceCategoryTreeNode.model_validate(node)
                for node in tree_data.get("tree", [])
            ]
        except ValidationError as exc:
            raise MarketplaceApiError(
                "Некорректный формат дерева категорий маркетплейса",
                detail=exc.errors(),
            ) from exc
        summary = await self.upsert_tree(
            marketplace=marketplace,
            language=normalized_language,
            tree=nodes,
        )
        summary["account_id"] = tree_data.get("account_id")
        summary["account_name"] = tree_data.get("account_name")
        return summary

    async def get_stored_tree(
        self,
        *,
        marketplace: MarketplaceEnum = MarketplaceEnum.OZON,
        language: str = "RU",
    ) -> dict[str, Any]:
        """Возвращает сохранённое дерево в формате /categories/tree.

        Узлы ``CATEGORY`` отдаются с полями Ozon
        ``description_category_id`` / ``category_name``, узлы ``TYPE`` —
        ``type_id`` / ``type_name``; вложенность собирается из
        ``parent_id`` в ``children``.
        """
        normalized_language = self._normalize_language(language)
        categories = await self.repository.list_by_marketplace_language(
            marketplace,
            normalized_language,
        )
        by_parent: dict[uuid.UUID | None, list[MarketplaceCategory]] = {}
        for category in categories:
            by_parent.setdefault(category.parent_id, []).append(category)
        for siblings in by_parent.values():
            siblings.sort(
                key=lambda item: (
                    item.sort_order,
                    item.name,
                    item.external_id,
                )
            )

        def build_node(category: MarketplaceCategory) -> dict[str, Any]:
            children = [
                build_node(child) for child in by_parent.get(category.id, [])
            ]
            node_type = MarketplaceCategoryNodeTypeEnum(category.node_type)
            if node_type == MarketplaceCategoryNodeTypeEnum.TYPE:
                return {
                    "type_id": category.external_id,
                    "type_name": category.name,
                    "disabled": category.disabled,
                    "children": children,
                }
            return {
                "description_category_id": category.external_id,
                "category_name": category.name,
                "disabled": category.disabled,
                "children": children,
            }

        roots = by_parent.get(None, [])
        return {
            "marketplace": marketplace.value,
            "language": normalized_language,
            "count": len(roots),
            "total": len(categories),
            "tree": [build_node(root) for root in roots],
        }

    async def list_categories(
        self,
        *,
        marketplace: MarketplaceEnum = MarketplaceEnum.OZON,
        language: str = "RU",
        node_type: MarketplaceCategoryNodeTypeEnum | None = None,
        parent_id: uuid.UUID | None = None,
        root_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Возвращает сохранённые значения категорий."""
        normalized_language = self._normalize_language(language)
        categories = await self.repository.list_categories(
            marketplace=marketplace,
            language=normalized_language,
            node_type=node_type,
            parent_id=parent_id,
            root_only=root_only,
            limit=limit,
            offset=offset,
        )
        return {
            "marketplace": marketplace.value,
            "language": normalized_language,
            "count": len(categories),
            "limit": limit,
            "offset": offset,
            "categories": [
                self._serialize_category(category) for category in categories
            ],
        }
