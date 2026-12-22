"""Сервис синхронизации и чтения товаров маркетплейсов."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from core.logger import logger
from models.enums import (
    MarketplaceCategoryNodeTypeEnum,
    MarketplaceEnum,
    MarketProductStatusEnum,
    MarketProductSubstatusEnum,
)
from models.marketplace_models import (
    MarketplaceAccount,
    MarketplaceCategory,
    MarketProduct,
    MarketProductVariant,
)
from schemas.marketplace_schemas import (
    MarketplaceProductIn,
    MarketplaceProductRead,
    MarketplaceProductVariantIn,
)

from .marketplace_category_repository import MarketplaceCategoryRepository
from .marketplace_product_repository import MarketplaceProductRepository
from .marketplace_repository import MarketplaceRepository
from .providers import get_provider


class MarketplaceProductService:
    """Загрузка, создание и обновление товаров маркетплейсов."""

    def __init__(
        self,
        repository: MarketplaceProductRepository,
        category_repository: MarketplaceCategoryRepository,
        marketplace_repository: MarketplaceRepository,
    ) -> None:
        self.repository = repository
        self.category_repository = category_repository
        self.marketplace_repository = marketplace_repository

    @staticmethod
    def _to_decimal(value: float | None) -> Decimal | None:
        """Преобразует число в Decimal для Numeric-колонок."""
        if value is None:
            return None
        return Decimal(str(value))

    @staticmethod
    def _variant_key_values(
        *,
        external_variant_id: str | None,
        marketplace_sku: str | None,
        seller_sku: str | None,
        barcodes: list[str],
    ) -> str | None:
        """Строит стабильный ключ варианта для сопоставления."""
        if external_variant_id:
            return external_variant_id
        if marketplace_sku:
            return marketplace_sku
        if seller_sku:
            return seller_sku
        if barcodes:
            return barcodes[0]
        return None

    @classmethod
    def _variant_key_model(cls, variant: MarketProductVariant) -> str | None:
        return cls._variant_key_values(
            external_variant_id=variant.external_variant_id,
            marketplace_sku=variant.marketplace_sku,
            seller_sku=variant.seller_sku,
            barcodes=list(variant.barcodes or []),
        )

    @classmethod
    def _variant_key_input(
        cls, variant: MarketplaceProductVariantIn
    ) -> str | None:
        return cls._variant_key_values(
            external_variant_id=variant.external_variant_id,
            marketplace_sku=variant.marketplace_sku,
            seller_sku=variant.seller_sku,
            barcodes=list(variant.barcodes),
        )

    @staticmethod
    def _serialize_product(product: MarketProduct) -> dict[str, Any]:
        """Преобразует ORM-товар в JSON-совместимый словарь."""
        return MarketplaceProductRead.model_validate(product).model_dump(
            mode="json"
        )

    async def _resolve_account(
        self,
        marketplace: MarketplaceEnum,
        account_id: uuid.UUID | None,
    ) -> MarketplaceAccount:
        """Находит кабинет для синхронизации товаров."""
        if account_id is not None:
            account = await self.marketplace_repository.get_account(account_id)
            if account is None:
                raise LookupError(f"Кабинет {account_id} не найден")
            account_marketplace = MarketplaceEnum(account.marketplace)
            if account_marketplace != marketplace:
                raise ValueError(
                    f"Кабинет {account_id} относится к "
                    f"{account_marketplace.value}, а запрошен "
                    f"{marketplace.value}"
                )
        else:
            account_repository = self.marketplace_repository
            account = (
                await account_repository.get_active_account_for_marketplace(
                    marketplace
                )
            )
            if account is None:
                raise LookupError(
                    f"Нет активного кабинета для {marketplace.value}"
                )
        if not account.is_active or account.is_deleted_in_bitrix:
            raise ValueError(f"Кабинет {account.id} отключён")
        return account

    async def sync_products(
        self,
        *,
        marketplace: MarketplaceEnum = MarketplaceEnum.OZON,
        account_id: uuid.UUID | None = None,
        language: str = "RU",
        max_items: int | None = None,
    ) -> dict[str, Any]:
        """Загружает товары из API и создаёт/обновляет их в БД."""
        account = await self._resolve_account(marketplace, account_id)
        provider = get_provider(marketplace)
        raw_items = await provider.fetch_products(account, max_items=max_items)

        parsed_products: list[MarketplaceProductIn] = []
        skipped = 0
        for raw in raw_items:
            try:
                parsed_products.append(
                    MarketplaceProductIn.model_validate(raw)
                )
            except ValidationError as exc:
                skipped += 1
                logger.warning(
                    "Пропущена некорректная карточка товара %s: %s",
                    marketplace.value,
                    exc.errors()[:3],
                )

        normalized_language = language.strip().upper()
        categories = (
            await self.category_repository.list_by_marketplace_language(
                marketplace,
                normalized_language,
            )
        )
        category_nodes: dict[int, MarketplaceCategory] = {}
        type_nodes: dict[tuple[uuid.UUID | None, int], MarketplaceCategory] = (
            {}
        )
        for category in categories:
            node_type = MarketplaceCategoryNodeTypeEnum(category.node_type)
            if node_type == MarketplaceCategoryNodeTypeEnum.CATEGORY:
                category_nodes[category.external_id] = category
            elif node_type == MarketplaceCategoryNodeTypeEnum.TYPE:
                type_nodes[(category.parent_id, category.external_id)] = (
                    category
                )

        existing_products = (
            await self.repository.list_by_account_with_variants(account.id)
        )
        by_offer: dict[str, MarketProduct] = {}
        by_mp_id: dict[str, MarketProduct] = {}
        for product in existing_products:
            by_offer[product.offer_id] = product
            if product.marketplace_product_id:
                by_mp_id[product.marketplace_product_id] = product

        now = datetime.now(timezone.utc)
        created = 0
        updated = 0
        variants_created = 0
        variants_updated = 0
        variants_removed = 0
        seen_offer_ids: set[str] = set()

        for item in parsed_products:
            if item.offer_id in seen_offer_ids:
                skipped += 1
                logger.warning(
                    "Дублирующийся offer_id %s в ответе %s пропущен",
                    item.offer_id,
                    marketplace.value,
                )
                continue
            seen_offer_ids.add(item.offer_id)

            product: MarketProduct | None = None
            if item.marketplace_product_id:
                product = by_mp_id.get(item.marketplace_product_id)
            if product is None:
                product = by_offer.get(item.offer_id)

            category = (
                category_nodes.get(item.category_external_id)
                if item.category_external_id is not None
                else None
            )
            product_type = (
                type_nodes.get((category.id, item.type_external_id))
                if category is not None and item.type_external_id is not None
                else None
            )

            values: dict[str, Any] = {
                "marketplace": marketplace,
                "account_id": account.id,
                "market_category_id": (
                    category.id if category is not None else None
                ),
                "market_type_id": (
                    product_type.id if product_type is not None else None
                ),
                "offer_id": item.offer_id,
                "marketplace_product_id": item.marketplace_product_id,
                "marketplace_sku": item.marketplace_sku,
                "group_id": item.group_id,
                "vendor_code": item.vendor_code,
                "name": item.name,
                "description": item.description,
                "brand": item.brand,
                "primary_image_url": item.primary_image_url,
                "images": list(item.images),
                "videos": list(item.videos),
                "attributes": [dict(a) for a in item.attributes],
                "payload": dict(item.payload),
                "length_cm": self._to_decimal(item.length_cm),
                "width_cm": self._to_decimal(item.width_cm),
                "height_cm": self._to_decimal(item.height_cm),
                "weight_kg": self._to_decimal(item.weight_kg),
                "box_count": item.box_count,
                "is_archived": item.is_archived,
                "is_active": True,
                "status": item.status,
                "status_group": item.status_group,
                "status_substatus": item.status_substatus,
                "status_name": item.status_name,
                "status_description": item.status_description,
                "status_tooltip": item.status_tooltip,
                "status_failed": item.status_failed,
                "moderate_status": item.moderate_status,
                "validation_status": item.validation_status,
                "status_is_created": item.status_is_created,
                "status_updated_at": item.status_updated_at,
                "is_autoarchived": item.is_autoarchived,
                "errors": [dict(error) for error in item.errors],
                "availabilities": [
                    dict(availability) for availability in item.availabilities
                ],
                "availability_reasons": list(item.availability_reasons),
                "has_price": item.has_price,
                "has_stock": item.has_stock,
                "requires_marking": item.requires_marking,
                "is_adult": item.is_adult,
                "source_updated_at": item.source_updated_at,
                "last_synced_at": now,
                "last_sync_error": None,
            }

            if product is None:
                product = self.repository.create_product(
                    product_id=uuid.uuid4(),
                    values=values,
                )
                created += 1
            else:
                old_offer_id = product.offer_id
                old_mp_id = product.marketplace_product_id
                self.repository.update_product(product, values)
                if old_offer_id != item.offer_id:
                    if by_offer.get(old_offer_id) is product:
                        by_offer.pop(old_offer_id, None)
                if old_mp_id and old_mp_id != item.marketplace_product_id:
                    if by_mp_id.get(old_mp_id) is product:
                        by_mp_id.pop(old_mp_id, None)
                updated += 1

            by_offer[item.offer_id] = product
            if item.marketplace_product_id:
                by_mp_id[item.marketplace_product_id] = product

            (
                item_created,
                item_updated,
                item_removed,
            ) = self._sync_variants(product, item.variants)
            variants_created += item_created
            variants_updated += item_updated
            variants_removed += item_removed

        deactivated = 0
        if max_items is None:
            for product in existing_products:
                if (
                    product.offer_id not in seen_offer_ids
                    and product.is_active
                ):
                    product.is_active = False
                    deactivated += 1

        await self.repository.flush()
        return {
            "marketplace": marketplace.value,
            "account_id": str(account.id),
            "account_name": account.name,
            "received": len(raw_items),
            "created": created,
            "updated": updated,
            "skipped": skipped,
            "deactivated": deactivated,
            "variants_created": variants_created,
            "variants_updated": variants_updated,
            "variants_removed": variants_removed,
            "total": created + updated,
        }

    def _sync_variants(
        self,
        product: MarketProduct,
        incoming: list[MarketplaceProductVariantIn],
    ) -> tuple[int, int, int]:
        """Синхронизирует варианты товара, возвращает счётчики."""
        existing_by_key: dict[str, MarketProductVariant] = {}
        for variant in list(product.variants):
            key = self._variant_key_model(variant)
            if key is not None:
                existing_by_key[key] = variant
        seen_keys: set[str] = set()
        created = 0
        updated = 0
        removed = 0

        for sort_order, variant_in in enumerate(incoming):
            raw_key = self._variant_key_input(variant_in)
            if raw_key is None:
                logger.warning(
                    "Вариант товара %s без идентификатора пропущен",
                    product.offer_id,
                )
                continue
            key = raw_key
            variant_values: dict[str, Any] = {
                "external_variant_id": (variant_in.external_variant_id or key),
                "marketplace_sku": variant_in.marketplace_sku,
                "seller_sku": variant_in.seller_sku,
                "tech_size": variant_in.tech_size,
                "size_name": variant_in.size_name,
                "barcodes": list(variant_in.barcodes),
                "sort_order": (
                    variant_in.sort_order
                    if variant_in.sort_order
                    else sort_order
                ),
                "payload": dict(variant_in.payload),
            }
            existing = existing_by_key.get(key)
            if existing is None:
                created_variant = self.repository.create_variant(
                    product,
                    variant_id=uuid.uuid4(),
                    values=variant_values,
                )
                existing_by_key[key] = created_variant
                created += 1
            else:
                self.repository.update_variant(existing, variant_values)
                updated += 1
            seen_keys.add(key)

        for key, variant in existing_by_key.items():
            if key not in seen_keys and variant in product.variants:
                product.variants.remove(variant)
                removed += 1
        return created, updated, removed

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
    ) -> dict[str, Any]:
        """Возвращает сохранённые товары с фильтрами."""
        total = await self.repository.count_products(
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
        products = await self.repository.list_products(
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
            limit=limit,
            offset=offset,
        )
        return {
            "marketplace": marketplace.value if marketplace else None,
            "count": len(products),
            "total": total,
            "limit": limit,
            "offset": offset,
            "products": [
                self._serialize_product(product) for product in products
            ],
        }

    async def get_product(self, product_id: uuid.UUID) -> dict[str, Any]:
        """Возвращает один товар по внутреннему ID."""
        product = await self.repository.get_by_id(product_id)
        if product is None:
            raise LookupError(f"Товар {product_id} не найден")
        return self._serialize_product(product)
