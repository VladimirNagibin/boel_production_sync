"""Провайдер Ozon Seller API.

Запросы выполняются через общий транспортный клиент маркетплейсов
(``services.marketplaces.transport``): он учитывает лимит 50 запросов
в секунду на Client-Id, лимиты отдельных методов, заголовки
``Ratelimit-Remaining``/``Retry-After``, временную блокировку
«Circle is open» и повторы с экспоненциальной задержкой.
"""

from datetime import datetime, timezone
from typing import Any, cast

from models.enums import (
    MarketplaceEnum,
    MarketProductStatusEnum,
    MarketProductSubstatusEnum,
)
from models.marketplace_models import MarketplaceAccount
from services.exceptions import MarketplaceApiError

from ..transport import OZON_PROFILE, MarketplaceApiClient
from .base import AbstractMarketplaceProvider

PAGE_SIZE = 100
CATEGORY_TREE_PATH = "/v1/description-category/tree"
CATEGORY_TREE_LANGUAGES = frozenset({"DEFAULT", "RU", "EN", "TR", "ZH_HANS"})
PRODUCT_LIST_PATH = "/v3/product/list"
PRODUCT_INFO_PATH = "/v3/product/info/list"
PRODUCT_ATTRIBUTES_PATH = "/v4/product/info/attributes"
CATEGORY_ATTRIBUTE_PATH = "/v1/description-category/attribute"
PRODUCT_LIST_PAGE_SIZE = 1000
PRODUCT_INFO_BATCH_SIZE = 1000
PRODUCT_ATTRIBUTES_BATCH_SIZE = 1000
BRAND_ATTRIBUTE_ID = 85
DESCRIPTION_ATTRIBUTE_ID = 4191
DIMENSION_TO_CM = {
    "mm": 0.1,
    "cm": 1.0,
    "in": 2.54,
}
WEIGHT_TO_KG = {
    "g": 0.001,
    "kg": 1.0,
    "lb": 0.45359237,
    "oz": 0.0283495231,
}
CRITICAL_ERROR_LEVELS = frozenset(
    {
        "ERROR_LEVEL_ERROR",
        "ERROR_LEVEL_INTERNAL",
        "ERROR_LEVEL_UNSPECIFIED",
        "",
    }
)
WARNING_ERROR_LEVELS = frozenset({"ERROR_LEVEL_WARNING"})
VISIBILITY_BUCKET_RULES: dict[
    str,
    tuple[MarketProductStatusEnum | None, MarketProductSubstatusEnum | None],
] = {
    "IN_SALE": (MarketProductStatusEnum.IN_SALE, None),
    "TO_SUPPLY": (MarketProductStatusEnum.READY_FOR_SALE, None),
    "REMOVED_FROM_SALE": (MarketProductStatusEnum.REMOVED_FROM_SALE, None),
    "PARTIAL_APPROVED": (
        None,
        MarketProductSubstatusEnum.NEEDS_REVISION,
    ),
    "STATE_FAILED": (None, MarketProductSubstatusEnum.ERRORS),
    "VALIDATION_STATE_FAIL": (None, MarketProductSubstatusEnum.ERRORS),
    "VALIDATION_STATE_PENDING": (None, MarketProductSubstatusEnum.ERRORS),
    "NOT_MODERATED": (None, MarketProductSubstatusEnum.ERRORS),
}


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

    async def fetch_products(
        self,
        account: MarketplaceAccount,
        *,
        max_items: int | None = None,
    ) -> list[dict[str, Any]]:
        """Загружает и нормализует товары Ozon.

        Сначала обходит ``POST /v3/product/list``, затем пакетами
        запрашивает детали через ``POST /v3/product/info/list``.
        """
        product_ids: list[str] = []
        seen_product_ids: set[str] = set()
        archived_ids: set[str] = set()
        for visibility in ("ALL", "ARCHIVED"):
            remaining: int | None = None
            if max_items is not None:
                remaining = max_items - len(product_ids)
                if remaining <= 0:
                    break
            visibility_ids = await self._collect_product_ids(
                account,
                visibility=visibility,
                max_items=remaining,
            )
            if visibility == "ARCHIVED":
                archived_ids.update(visibility_ids)
            for normalized_id in visibility_ids:
                if normalized_id not in seen_product_ids:
                    seen_product_ids.add(normalized_id)
                    product_ids.append(normalized_id)
            if max_items is not None and len(product_ids) >= max_items:
                product_ids = product_ids[:max_items]
                break

        if not product_ids:
            return []

        visibility_status_by_product_id: dict[str, MarketProductStatusEnum] = (
            {}
        )
        visibility_substatus_by_product_id: dict[
            str, MarketProductSubstatusEnum
        ] = {}
        for visibility, (
            status_group,
            visibility_substatus,
        ) in VISIBILITY_BUCKET_RULES.items():
            visibility_ids = await self._collect_product_ids(
                account,
                visibility=visibility,
                max_items=max_items,
            )
            for visibility_id in visibility_ids:
                if status_group is not None:
                    visibility_status_by_product_id[visibility_id] = (
                        status_group
                    )
                if visibility_substatus is not None:
                    visibility_substatus_by_product_id[visibility_id] = (
                        visibility_substatus
                    )

        raw_products: list[dict[str, Any]] = []
        for start in range(0, len(product_ids), PRODUCT_INFO_BATCH_SIZE):
            end = start + PRODUCT_INFO_BATCH_SIZE
            batch = product_ids[start:end]
            raw_products.extend(
                await self.get_products_info(
                    account,
                    product_ids=batch,
                )
            )

        attributes_by_product_id: dict[str, dict[str, Any]] = {}
        attributes_by_offer_id: dict[str, dict[str, Any]] = {}
        for start in range(0, len(product_ids), PRODUCT_ATTRIBUTES_BATCH_SIZE):
            end = start + PRODUCT_ATTRIBUTES_BATCH_SIZE
            batch = product_ids[start:end]
            attribute_items = await self.get_products_attributes(
                account,
                product_ids=batch,
            )
            for attribute_item in attribute_items:
                product_key = str(
                    attribute_item.get("id")
                    or attribute_item.get("product_id")
                    or ""
                ).strip()
                if product_key:
                    attributes_by_product_id[product_key] = attribute_item
                offer_key = str(attribute_item.get("offer_id") or "").strip()
                if offer_key:
                    attributes_by_offer_id[offer_key] = attribute_item

        normalized: list[dict[str, Any]] = []
        for raw in raw_products:
            product_key = str(
                raw.get("id") or raw.get("product_id") or ""
            ).strip()
            offer_key = str(raw.get("offer_id") or "").strip()
            attributes_item = attributes_by_product_id.get(
                product_key
            ) or attributes_by_offer_id.get(offer_key)
            visibility_substatus_value = (
                visibility_substatus_by_product_id.get(product_key)
            )
            normalized.append(
                self._normalize_product(
                    raw,
                    force_archived=product_key in archived_ids,
                    attributes_item=attributes_item,
                    visibility_status=visibility_status_by_product_id.get(
                        product_key
                    ),
                    visibility_substatus=visibility_substatus_value,
                )
            )
        await self._enrich_attribute_names(account, normalized)
        return normalized

    async def _enrich_attribute_names(
        self,
        account: MarketplaceAccount,
        products: list[dict[str, Any]],
    ) -> None:
        """Добавляет человекочитаемые названия характеристик товаров."""
        pairs: set[tuple[int, int]] = set()
        for product in products:
            category_id = product.get("category_external_id")
            type_id = product.get("type_external_id")
            if isinstance(category_id, int) and isinstance(type_id, int):
                pairs.add((category_id, type_id))
        if not pairs:
            return

        names_by_pair: dict[tuple[int, int], dict[int, str]] = {}
        for category_id, type_id in sorted(pairs):
            try:
                attribute_items = await self.get_category_attributes(
                    account,
                    description_category_id=category_id,
                    type_id=type_id,
                )
            except MarketplaceApiError:
                continue
            pair_names: dict[int, str] = {}
            for item in attribute_items:
                raw_id = item.get("id")
                name = str(item.get("name") or "").strip()
                if raw_id is None or not name:
                    continue
                try:
                    pair_names[int(raw_id)] = name
                except (TypeError, ValueError):
                    continue
            if pair_names:
                names_by_pair[(category_id, type_id)] = pair_names

        for product in products:
            category_id = product.get("category_external_id")
            type_id = product.get("type_external_id")
            if not isinstance(category_id, int) or not isinstance(
                type_id, int
            ):
                continue
            names_for_pair = names_by_pair.get((category_id, type_id))
            if not names_for_pair:
                continue
            attributes = product.get("attributes")
            if not isinstance(attributes, list):
                continue
            for attribute in attributes:
                if not isinstance(attribute, dict):
                    continue
                try:
                    attribute_id = int(attribute.get("id"))
                except (TypeError, ValueError):
                    continue
                name = names_for_pair.get(attribute_id)
                if name:
                    attribute["name"] = name

    async def get_category_attributes(
        self,
        account: MarketplaceAccount,
        *,
        description_category_id: int,
        type_id: int,
        language: str = "DEFAULT",
    ) -> list[dict[str, Any]]:
        """Возвращает метаданные характеристик категории и типа Ozon."""
        data = await self._post(
            account,
            CATEGORY_ATTRIBUTE_PATH,
            {
                "description_category_id": description_category_id,
                "type_id": type_id,
                "language": language,
            },
        )
        result = data.get("result")
        if not isinstance(result, list):
            return []
        return [item for item in result if isinstance(item, dict)]

    async def get_products_attributes(
        self,
        account: MarketplaceAccount,
        *,
        product_ids: list[str] | None = None,
        offer_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Возвращает характеристики товаров Ozon.

        В ``/v3/product/info/list`` нет бренда, описания и характеристик;
        они приходят отдельным методом ``POST /v4/product/info/attributes``.
        """
        if not product_ids and not offer_ids:
            return []
        results: list[dict[str, Any]] = []
        last_id: str | None = None
        seen_cursors: set[str] = set()
        while True:
            filter_payload: dict[str, Any] = {"visibility": "ALL"}
            if product_ids:
                filter_payload["product_id"] = [
                    str(item) for item in product_ids
                ]
            if offer_ids:
                filter_payload["offer_id"] = [str(item) for item in offer_ids]
            payload: dict[str, Any] = {
                "filter": filter_payload,
                "limit": PRODUCT_ATTRIBUTES_BATCH_SIZE,
            }
            if last_id:
                payload["last_id"] = last_id
            data = await self._post(account, PRODUCT_ATTRIBUTES_PATH, payload)
            items = data.get("result")
            if items is None:
                items = data.get("items")
            if items is None:
                raise MarketplaceApiError(
                    "Ozon API не вернул характеристики товаров",
                    detail=data,
                )
            if not isinstance(items, list):
                raise MarketplaceApiError(
                    "Некорректный формат характеристик товаров Ozon API",
                    detail=data,
                )
            results.extend(item for item in items if isinstance(item, dict))
            next_last_id = data.get("last_id") or None
            if next_last_id is not None:
                next_last_id = str(next_last_id)
            if not next_last_id or next_last_id in seen_cursors:
                break
            seen_cursors.add(next_last_id)
            last_id = next_last_id
        return results

    async def _collect_product_ids(
        self,
        account: MarketplaceAccount,
        *,
        visibility: str = "ALL",
        max_items: int | None = None,
    ) -> list[str]:
        """Собирает ID товаров по страницам для заданной видимости."""
        product_ids: list[str] = []
        seen_product_ids: set[str] = set()
        last_id: str | None = None
        seen_cursors: set[str] = set()
        while True:
            items, next_last_id = await self._list_products_page(
                account,
                last_id=last_id,
                limit=PRODUCT_LIST_PAGE_SIZE,
                visibility=visibility,
            )
            for item in items:
                product_id = item.get("product_id")
                if product_id is not None:
                    normalized_id = str(product_id)
                    if normalized_id not in seen_product_ids:
                        seen_product_ids.add(normalized_id)
                        product_ids.append(normalized_id)
                if max_items is not None and len(product_ids) >= max_items:
                    return product_ids[:max_items]
            if not next_last_id or next_last_id in seen_cursors:
                break
            seen_cursors.add(next_last_id)
            last_id = next_last_id
        return product_ids

    async def _list_products_page(
        self,
        account: MarketplaceAccount,
        *,
        last_id: str | None = None,
        limit: int = PRODUCT_LIST_PAGE_SIZE,
        visibility: str = "ALL",
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Возвращает страницу списка товаров Ozon."""
        data = await self._post(
            account,
            PRODUCT_LIST_PATH,
            {
                "filter": {"visibility": visibility},
                "last_id": last_id or "",
                "limit": limit,
            },
        )
        result = data.get("result")
        if not isinstance(result, dict):
            raise MarketplaceApiError(
                "Ozon API не вернул список товаров",
                detail=data,
            )
        items = result.get("items") or []
        if not isinstance(items, list):
            raise MarketplaceApiError(
                "Некорректный формат списка товаров Ozon API",
                detail=data,
            )
        next_last_id = result.get("last_id") or None
        if next_last_id is not None:
            next_last_id = str(next_last_id)
        return cast(list[dict[str, Any]], items), next_last_id

    async def get_products_info(
        self,
        account: MarketplaceAccount,
        *,
        product_ids: list[str] | None = None,
        offer_ids: list[str] | None = None,
        skus: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Возвращает детальные карточки товаров Ozon по ID."""
        payload: dict[str, Any] = {}
        if product_ids:
            payload["product_id"] = [str(item) for item in product_ids]
        if offer_ids:
            payload["offer_id"] = [str(item) for item in offer_ids]
        if skus:
            payload["sku"] = [str(item) for item in skus]
        if not payload:
            return []
        data = await self._post(account, PRODUCT_INFO_PATH, payload)
        items = data.get("items")
        if items is None:
            result = data.get("result")
            if isinstance(result, dict):
                items = result.get("items")
        if items is None:
            raise MarketplaceApiError(
                "Ozon API не вернул карточки товаров",
                detail=data,
            )
        if not isinstance(items, list):
            raise MarketplaceApiError(
                "Некорректный формат карточек товаров Ozon API",
                detail=data,
            )
        return cast(list[dict[str, Any]], items)

    @staticmethod
    def _extract_image_url(value: Any) -> str | None:
        """Извлекает URL изображения из строки, объекта или списка."""
        if isinstance(value, str):
            return value.strip() or None
        if isinstance(value, dict):
            url = value.get("url") or value.get("file")
            if isinstance(url, str):
                return url.strip() or None
        if isinstance(value, (list, tuple)):
            for item in value:
                url = OzonProvider._extract_image_url(item)
                if url:
                    return url
        return None

    @staticmethod
    def _parse_datetime(value: Any) -> datetime | None:
        """Разбирает ISO-дату ответа Ozon."""
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(
                value.strip().replace("Z", "+00:00")
            )
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed

    @staticmethod
    def _clean_str(value: Any) -> str | None:
        """Возвращает строку без пробелов по краям или None."""
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @staticmethod
    def _extract_availability_reasons(
        availabilities: list[dict[str, Any]],
    ) -> list[str]:
        """Извлекает уникальные причины скрытия товара по SKU."""
        reasons: list[str] = []
        for availability in availabilities:
            if str(availability.get("availability") or "") == "AVAILABLE":
                continue
            raw_reasons = availability.get("reasons")
            if not isinstance(raw_reasons, list):
                continue
            for reason in raw_reasons:
                if not isinstance(reason, dict):
                    continue
                human_text = reason.get("human_text")
                text = None
                if isinstance(human_text, dict):
                    text = human_text.get("text")
                elif isinstance(human_text, str):
                    text = human_text
                if not text:
                    text = reason.get("text")
                normalized = str(text or "").strip()
                if normalized and normalized not in reasons:
                    reasons.append(normalized)
        return reasons

    @staticmethod
    def _resolve_product_status(
        *,
        is_archived: bool,
        status: str | None,
        status_name: str | None,
        status_description: str | None,
        moderate_status: str | None,
        validation_status: str | None,
        status_failed: str | None,
        errors: list[dict[str, Any]],
        has_price: bool | None,
        has_stock: bool | None,
    ) -> tuple[MarketProductStatusEnum, MarketProductSubstatusEnum | None]:
        """Определяет основной статус и подстатус карточки Ozon.

        Основной статус соответствует вкладкам кабинета Ozon: «В продаже»,
        «Готовы к продаже», «Сняты с продажи», «Архив»; подстатус —
        «Ошибки» (критичные ошибки) или «На доработку» (предупреждения).
        """
        name = (status_name or "").lower()
        description = (status_description or "").lower()
        moderate = (moderate_status or "").lower()
        validation = (validation_status or "").lower()
        failed = (status_failed or "").lower()
        raw_status = (status or "").lower()

        levels = {
            str(error.get("level") or "").strip().upper()
            for error in errors
            if isinstance(error, dict)
        }
        has_errors = bool(errors)
        has_critical = has_errors and bool(levels & CRITICAL_ERROR_LEVELS)
        if failed and failed != "none":
            has_critical = True
        if moderate in {"declined", "failed", "rejected", "not_moderated"}:
            has_critical = True
        if validation in {"fail", "failed", "error", "invalid"}:
            has_critical = True
        if any(
            marker in name or marker in description
            for marker in (
                "не прошёл модерацию",
                "не прошел модерацию",
                "не создан",
                "ошибк",
                "не обновлён",
                "не обновлен",
                "обновление отклонено",
            )
        ):
            has_critical = True
        has_warning = bool(levels & WARNING_ERROR_LEVELS) or (
            "на доработку" in description
            or "на доработке" in description
            or "на доработку" in name
        )
        moderation_pending = (
            any(
                marker in name or marker in description
                for marker in (
                    "на модерации",
                    "создаётся",
                    "создается",
                    "обновляется",
                    "на проверке",
                )
            )
            or moderate in {"pending", "moderation", "in_progress"}
            or validation == "pending"
        )

        substatus: MarketProductSubstatusEnum | None = None
        if has_critical or moderation_pending:
            substatus = MarketProductSubstatusEnum.ERRORS
        elif has_warning:
            substatus = MarketProductSubstatusEnum.NEEDS_REVISION

        if is_archived:
            return MarketProductStatusEnum.ARCHIVED, substatus
        if (
            "убран из продажи" in description
            or "снят с продажи" in description
            or "заблокирован" in description
            or "заблокирован" in name
            or "снят с продажи" in name
        ):
            return MarketProductStatusEnum.REMOVED_FROM_SALE, substatus
        if "не продаётся" in name or "не продается" in name:
            if has_price is True and has_stock is True:
                return MarketProductStatusEnum.IN_SALE, substatus
            return MarketProductStatusEnum.READY_FOR_SALE, substatus
        if (
            "продаётся" in name
            or "продается" in name
            or "в продаже" in name
            or raw_status in {"active", "in_sale"}
        ):
            return MarketProductStatusEnum.IN_SALE, substatus
        if "готов" in name and "продаж" in name:
            return MarketProductStatusEnum.READY_FOR_SALE, substatus
        if "нет на складе" in description:
            return MarketProductStatusEnum.READY_FOR_SALE, substatus
        if raw_status in {"ready_to_sale", "to_supply"}:
            return MarketProductStatusEnum.READY_FOR_SALE, substatus
        if raw_status in {"removed_from_sale", "blocked"}:
            return MarketProductStatusEnum.REMOVED_FROM_SALE, substatus
        if has_price is True and has_stock is True:
            return MarketProductStatusEnum.IN_SALE, substatus
        if has_price is True:
            return MarketProductStatusEnum.READY_FOR_SALE, substatus
        return MarketProductStatusEnum.READY_FOR_SALE, substatus

    @staticmethod
    def _find_attribute_text(
        attributes_item: dict[str, Any] | None,
        attribute_id: int,
    ) -> str | None:
        """Возвращает текстовое значение характеристики по её ID."""
        if not isinstance(attributes_item, dict):
            return None

        def _search(attributes: Any) -> str | None:
            if not isinstance(attributes, list):
                return None
            for attribute in attributes:
                if not isinstance(attribute, dict):
                    continue
                try:
                    current_id = int(attribute.get("id") or 0)
                except (TypeError, ValueError):
                    current_id = 0
                if current_id == attribute_id:
                    values = attribute.get("values")
                    if isinstance(values, list):
                        for value in values:
                            if isinstance(value, dict):
                                text = value.get("value")
                            else:
                                text = value
                            if isinstance(text, str) and text.strip():
                                return text.strip()
                nested = attribute.get("complex_attributes")
                if nested:
                    found = _search(nested)
                    if found:
                        return found
            return None

        found = _search(attributes_item.get("attributes"))
        if found:
            return found
        return _search(attributes_item.get("complex_attributes"))

    def _normalize_product(
        self,
        raw: dict[str, Any],
        *,
        force_archived: bool = False,
        attributes_item: dict[str, Any] | None = None,
        visibility_status: MarketProductStatusEnum | None = None,
        visibility_substatus: MarketProductSubstatusEnum | None = None,
    ) -> dict[str, Any]:
        """Приводит карточку Ozon к схеме MarketplaceProductIn."""
        raw_product_id = raw.get("id") or raw.get("product_id")
        product_id = (
            str(raw_product_id).strip() if raw_product_id is not None else None
        ) or None
        offer_id = str(raw.get("offer_id") or product_id or "").strip()
        name = str(raw.get("name") or offer_id).strip()
        description = raw.get("description")
        if description is not None:
            description = str(description).strip() or None
        if not description:
            description = self._find_attribute_text(
                attributes_item, DESCRIPTION_ATTRIBUTE_ID
            )

        brand: str | None = None
        brand_raw = raw.get("brand")
        if isinstance(brand_raw, dict):
            brand = brand_raw.get("name")
        elif brand_raw is not None:
            brand = str(brand_raw).strip() or None
        if not brand:
            brand = self._find_attribute_text(
                attributes_item, BRAND_ATTRIBUTE_ID
            )
        if not brand:
            brand = self._clean_str(
                raw.get("brand_name") or raw.get("brandName")
            )

        raw_images = raw.get("images")
        if (
            (not isinstance(raw_images, list) or not raw_images)
            and isinstance(attributes_item, dict)
            and isinstance(attributes_item.get("images"), list)
        ):
            raw_images = attributes_item.get("images")
        images: list[str] = []
        if isinstance(raw_images, list):
            for image in raw_images:
                url = self._extract_image_url(image)
                if url and url not in images:
                    images.append(url)
        primary_image = self._extract_image_url(raw.get("primary_image"))
        if (
            primary_image is None
            and isinstance(attributes_item, dict)
            and attributes_item.get("primary_image")
        ):
            primary_image = self._extract_image_url(
                attributes_item.get("primary_image")
            )
        if primary_image is None and images:
            primary_image = images[0]
        if primary_image and primary_image not in images:
            images.insert(0, primary_image)

        videos: list[str] = []
        raw_videos = raw.get("videos")
        if isinstance(raw_videos, list):
            for video in raw_videos:
                url = self._extract_image_url(video)
                if url and url not in videos:
                    videos.append(url)

        attributes_raw = raw.get("attributes")
        if isinstance(attributes_raw, list) and attributes_raw:
            attributes = attributes_raw
        elif isinstance(attributes_item, dict) and isinstance(
            attributes_item.get("attributes"), list
        ):
            attributes = attributes_item["attributes"]
        else:
            attributes = []

        dimensions = raw.get("dimensions")
        if not isinstance(dimensions, dict) or not any(
            dimensions.get(key) not in (None, "")
            for key in ("depth", "length", "width", "height")
        ):
            if isinstance(attributes_item, dict) and any(
                attributes_item.get(key) not in (None, "")
                for key in ("depth", "length", "width", "height")
            ):
                dimensions = attributes_item
            elif not isinstance(dimensions, dict):
                dimensions = raw
        dimension_unit = str(
            dimensions.get("dimension_unit")
            or raw.get("dimension_unit")
            or (
                attributes_item.get("dimension_unit")
                if isinstance(attributes_item, dict)
                else None
            )
            or "mm"
        ).lower()
        dimension_factor = DIMENSION_TO_CM.get(dimension_unit, 0.1)

        def _to_cm(value: Any) -> float | None:
            if value is None:
                return None
            try:
                return round(float(value) * dimension_factor, 2)
            except (TypeError, ValueError):
                return None

        length_raw = dimensions.get("depth")
        if length_raw is None:
            length_raw = dimensions.get("length")
        length_cm = _to_cm(length_raw)
        width_cm = _to_cm(dimensions.get("width"))
        height_cm = _to_cm(dimensions.get("height"))

        weight_raw = raw.get("weight")
        if weight_raw is None and isinstance(attributes_item, dict):
            weight_raw = attributes_item.get("weight")
        weight_kg: float | None = None
        if weight_raw is not None:
            weight_unit = str(
                raw.get("weight_unit")
                or (
                    attributes_item.get("weight_unit")
                    if isinstance(attributes_item, dict)
                    else None
                )
                or "g"
            ).lower()
            weight_factor = WEIGHT_TO_KG.get(weight_unit, 0.001)
            try:
                weight_kg = round(float(weight_raw) * weight_factor, 3)
            except (TypeError, ValueError):
                weight_kg = None

        category_raw = raw.get("description_category_id")
        type_raw = raw.get("type_id")

        def _to_int(value: Any) -> int | None:
            if value is None:
                return None
            try:
                return int(value)
            except (TypeError, ValueError):
                return None

        barcodes: list[str] = []
        for key in ("barcode", "barcodes"):
            value = raw.get(key)
            if isinstance(value, list):
                for barcode in value:
                    text = str(barcode).strip()
                    if text and text not in barcodes:
                        barcodes.append(text)
            elif value is not None:
                text = str(value).strip()
                if text and text not in barcodes:
                    barcodes.append(text)

        skus: list[str] = []
        for key in ("sku", "fbo_sku", "fbs_sku"):
            value = raw.get(key)
            if value is not None:
                text = str(value).strip()
                if text and text not in skus:
                    skus.append(text)
        sku_raw = raw.get("skus")
        if isinstance(sku_raw, list):
            for value in sku_raw:
                if isinstance(value, dict):
                    value = value.get("sku")
                if value is not None:
                    text = str(value).strip()
                    if text and text not in skus:
                        skus.append(text)

        model_info = raw.get("model_info")
        group_id: str | None = None
        if isinstance(model_info, dict):
            model_id = model_info.get("model_id")
            if model_id is not None:
                group_id = str(model_id)

        marketplace_sku = skus[0] if skus else None
        variants: list[dict[str, Any]] = []
        if skus or barcodes:
            external_variant_id = marketplace_sku or (
                barcodes[0] if barcodes else None
            )
            variants.append(
                {
                    "external_variant_id": external_variant_id,
                    "marketplace_sku": marketplace_sku,
                    "seller_sku": offer_id or None,
                    "barcodes": barcodes,
                    "sort_order": 0,
                    "payload": {
                        "skus": {
                            key: raw.get(key)
                            for key in ("sku", "fbo_sku", "fbs_sku")
                            if raw.get(key) is not None
                        }
                    },
                }
            )

        is_autoarchived = bool(raw.get("is_autoarchived"))
        is_archived = bool(
            raw.get("archived")
            or raw.get("is_archived")
            or is_autoarchived
            or force_archived
        )

        statuses_raw = raw.get("statuses")
        statuses = statuses_raw if isinstance(statuses_raw, dict) else {}
        status = self._clean_str(statuses.get("status") or raw.get("status"))
        status_name = self._clean_str(statuses.get("status_name"))
        status_description = self._clean_str(
            statuses.get("status_description")
        )
        status_tooltip = self._clean_str(statuses.get("status_tooltip"))
        status_failed = self._clean_str(statuses.get("status_failed"))
        moderate_status = self._clean_str(statuses.get("moderate_status"))
        validation_status = self._clean_str(statuses.get("validation_status"))
        raw_is_created = statuses.get("is_created")
        status_is_created = (
            raw_is_created if isinstance(raw_is_created, bool) else None
        )
        status_updated_at = self._parse_datetime(
            statuses.get("status_updated_at")
        )

        errors_raw = raw.get("errors")
        errors = (
            [item for item in errors_raw if isinstance(item, dict)]
            if isinstance(errors_raw, list)
            else []
        )
        availabilities_raw = raw.get("availabilities")
        availabilities = (
            [item for item in availabilities_raw if isinstance(item, dict)]
            if isinstance(availabilities_raw, list)
            else []
        )
        availability_reasons = self._extract_availability_reasons(
            availabilities
        )

        visibility_details = raw.get("visibility_details")
        if not isinstance(visibility_details, dict):
            visibility_details = {}
        raw_has_price = visibility_details.get("has_price")
        has_price = raw_has_price if isinstance(raw_has_price, bool) else None
        raw_has_stock = visibility_details.get("has_stock")
        has_stock = raw_has_stock if isinstance(raw_has_stock, bool) else None
        if has_stock is None:
            stocks_raw = raw.get("stocks")
            if isinstance(stocks_raw, dict):
                stock_flag = stocks_raw.get("has_stock")
                if isinstance(stock_flag, bool):
                    has_stock = stock_flag

        status_group, status_substatus = self._resolve_product_status(
            is_archived=is_archived,
            status=status,
            status_name=status_name,
            status_description=status_description,
            moderate_status=moderate_status,
            validation_status=validation_status,
            status_failed=status_failed,
            errors=errors,
            has_price=has_price,
            has_stock=has_stock,
        )
        if visibility_status is not None and not is_archived:
            status_group = visibility_status
        if visibility_substatus == MarketProductSubstatusEnum.ERRORS:
            status_substatus = MarketProductSubstatusEnum.ERRORS
        elif visibility_substatus is not None and status_substatus is None:
            status_substatus = visibility_substatus

        return {
            "offer_id": offer_id,
            "marketplace_product_id": product_id,
            "marketplace_sku": marketplace_sku,
            "group_id": group_id,
            "vendor_code": None,
            "name": name,
            "description": description,
            "brand": brand,
            "category_external_id": _to_int(category_raw),
            "type_external_id": _to_int(type_raw),
            "primary_image_url": primary_image,
            "images": images,
            "videos": videos,
            "attributes": attributes,
            "payload": raw,
            "length_cm": length_cm,
            "width_cm": width_cm,
            "height_cm": height_cm,
            "weight_kg": weight_kg,
            "box_count": None,
            "is_archived": is_archived,
            "status": status[:64] if status else None,
            "status_group": status_group,
            "status_substatus": status_substatus,
            "status_name": status_name[:255] if status_name else None,
            "status_description": status_description,
            "status_tooltip": status_tooltip,
            "status_failed": (status_failed[:128] if status_failed else None),
            "moderate_status": (
                moderate_status[:64] if moderate_status else None
            ),
            "validation_status": (
                validation_status[:64] if validation_status else None
            ),
            "status_is_created": status_is_created,
            "status_updated_at": status_updated_at,
            "is_autoarchived": is_autoarchived,
            "errors": errors,
            "availabilities": availabilities,
            "availability_reasons": availability_reasons,
            "has_price": has_price,
            "has_stock": has_stock,
            "requires_marking": (
                raw.get("requires_marking")
                if isinstance(raw.get("requires_marking"), bool)
                else None
            ),
            "is_adult": bool(raw.get("is_adult")),
            "source_updated_at": self._parse_datetime(
                raw.get("updated_at") or raw.get("source_updated_at")
            ),
            "variants": variants,
        }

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
