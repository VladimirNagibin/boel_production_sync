"""Админ-страница загрузки товаров маркетплейсов."""

import uuid
from typing import Any

from fastapi import Request
from sqladmin import BaseView, expose
from sqlalchemy import func, select

from core.logger import logger
from db.postgres import async_session
from models.enums import (
    MarketplaceEnum,
    MarketplacePurposeEnum,
    MarketProductStatusEnum,
    MarketProductSubstatusEnum,
)
from models.marketplace_models import (
    MarketplaceAccount,
    MarketplaceCategory,
    MarketProduct,
)
from services.exceptions import MarketplaceApiError
from services.marketplaces.marketplace_category_repository import (
    MarketplaceCategoryRepository,
)
from services.marketplaces.marketplace_product_repository import (
    MarketplaceProductRepository,
)
from services.marketplaces.marketplace_product_services import (
    MarketplaceProductService,
)
from services.marketplaces.marketplace_repository import MarketplaceRepository


class MarketProductSyncAdmin(BaseView):  # type: ignore[misc]
    """Страница загрузки/обновления товаров из API."""

    name = "Загрузка товаров"
    icon = "fa-solid fa-cloud-arrow-down"
    category = "Маркетплейсы"

    CATEGORY_LANGUAGES: tuple[tuple[str, str], ...] = (
        ("RU", "Русский (RU)"),
        ("EN", "English (EN)"),
        ("TR", "Türkçe (TR)"),
        ("ZH_HANS", "简体中文 (ZH_HANS)"),
        ("DEFAULT", "По умолчанию (DEFAULT)"),
    )

    async def _get_language_options(self) -> list[dict[str, str]]:
        """Возвращает список языков дерева категорий."""
        options = [
            {"value": value, "display": display}
            for value, display in self.CATEGORY_LANGUAGES
        ]
        known = {value for value, _ in self.CATEGORY_LANGUAGES}
        try:
            async with async_session() as session:
                rows = await session.execute(
                    select(MarketplaceCategory.language)
                    .where(MarketplaceCategory.language.is_not(None))
                    .distinct()
                    .order_by(MarketplaceCategory.language)
                )
                for language in rows.scalars().all():
                    normalized = str(language or "").strip().upper()
                    if normalized and normalized not in known:
                        known.add(normalized)
                        options.append(
                            {"value": normalized, "display": normalized}
                        )
        except Exception:
            logger.exception("Ошибка получения языков категорий")
        return options

    async def _get_stored_stats(self) -> list[dict[str, Any]]:
        """Возвращает сводку сохранённых товаров по статусам."""
        stats: list[dict[str, Any]] = []
        try:
            async with async_session() as session:
                rows = await session.execute(
                    select(
                        MarketProduct.marketplace,
                        MarketProduct.status_group,
                        MarketProduct.status_substatus,
                        func.count(MarketProduct.id),
                        func.count(MarketProduct.id).filter(
                            MarketProduct.is_active.is_(True)
                        ),
                    )
                    .group_by(
                        MarketProduct.marketplace,
                        MarketProduct.status_group,
                        MarketProduct.status_substatus,
                    )
                    .order_by(MarketProduct.marketplace)
                )
                grouped: dict[str, dict[str, Any]] = {}
                for (
                    marketplace,
                    status_group,
                    status_substatus,
                    count,
                    active,
                ) in rows.all():
                    marketplace_enum = MarketplaceEnum(marketplace)
                    key = marketplace_enum.value
                    if key not in grouped:
                        grouped[key] = {
                            "marketplace": key,
                            "marketplace_display": (
                                MarketplaceEnum.get_display_name(key)
                            ),
                            "total": 0,
                            "active": 0,
                            "status_counts": {
                                status.value: 0
                                for status in MarketProductStatusEnum
                            },
                            "substatus_counts": {
                                substatus.value: 0
                                for substatus in MarketProductSubstatusEnum
                            },
                        }
                    item = grouped[key]
                    item["total"] += count
                    item["active"] += active
                    group_value = (
                        status_group.value
                        if isinstance(status_group, MarketProductStatusEnum)
                        else str(status_group or "unknown")
                    )
                    item["status_counts"][group_value] = (
                        item["status_counts"].get(group_value, 0) + count
                    )
                    if status_substatus is not None:
                        substatus_value = (
                            status_substatus.value
                            if isinstance(
                                status_substatus,
                                MarketProductSubstatusEnum,
                            )
                            else str(status_substatus)
                        )
                        item["substatus_counts"][substatus_value] = (
                            item["substatus_counts"].get(substatus_value, 0)
                            + count
                        )
                stats = list(grouped.values())
        except Exception:
            logger.exception("Ошибка получения статистики товаров")
        return stats

    async def _get_accounts(self) -> list[dict[str, Any]]:
        """Возвращает доступы маркетплейсов для выбора кабинета."""
        accounts: list[dict[str, Any]] = []
        try:
            async with async_session() as session:
                rows = await session.execute(
                    select(MarketplaceAccount).order_by(
                        MarketplaceAccount.is_active.desc(),
                        MarketplaceAccount.marketplace,
                        MarketplaceAccount.name,
                    )
                )
                for account in rows.scalars().all():
                    marketplace_value = (
                        account.marketplace.value
                        if isinstance(account.marketplace, MarketplaceEnum)
                        else str(account.marketplace)
                    )
                    purpose_value = (
                        account.purpose.value
                        if isinstance(account.purpose, MarketplacePurposeEnum)
                        else str(account.purpose)
                    )
                    accounts.append(
                        {
                            "id": str(account.id),
                            "name": account.name,
                            "marketplace": marketplace_value,
                            "marketplace_display": (
                                MarketplaceEnum.get_display_name(
                                    marketplace_value
                                )
                            ),
                            "purpose_display": (
                                MarketplacePurposeEnum.get_display_name(
                                    purpose_value
                                )
                            ),
                            "is_active": account.is_active,
                        }
                    )
        except Exception:
            logger.exception("Ошибка получения кабинетов маркетплейсов")
        return accounts

    @expose(  # type: ignore[misc]
        "/marketplace-products/sync",
        methods=["GET", "POST"],
    )
    async def sync_products_page(self, request: Request) -> Any:
        """Загружает товары из API и обновляет БД."""
        error: str | None = None
        success: str | None = None
        result: dict[str, Any] | None = None
        marketplace_value = MarketplaceEnum.OZON.value
        account_id_value = ""
        language_value = "RU"
        max_items_value = ""

        if request.method == "POST":
            form_data = await request.form()
            marketplace_value = str(
                form_data.get("marketplace", MarketplaceEnum.OZON.value)
            ).strip()
            account_id_value = str(form_data.get("account_id", "")).strip()
            language_value = (
                str(form_data.get("language", "RU")).strip().upper()
            )
            max_items_value = str(form_data.get("max_items", "")).strip()

            try:
                marketplace = MarketplaceEnum(marketplace_value)
                account_id = (
                    uuid.UUID(account_id_value) if account_id_value else None
                )
                max_items = int(max_items_value) if max_items_value else None
                if max_items is not None and max_items < 1:
                    raise ValueError("Лимит товаров должен быть больше 0")
                if not 2 <= len(language_value) <= 8:
                    raise ValueError(
                        "Код языка должен содержать от 2 до 8 символов"
                    )

                async with async_session() as session:
                    try:
                        product_service = MarketplaceProductService(
                            repository=MarketplaceProductRepository(session),
                            category_repository=(
                                MarketplaceCategoryRepository(session)
                            ),
                            marketplace_repository=MarketplaceRepository(
                                session
                            ),
                        )
                        result = await product_service.sync_products(
                            marketplace=marketplace,
                            account_id=account_id,
                            language=language_value,
                            max_items=max_items,
                        )
                        await session.commit()
                    except Exception:
                        await session.rollback()
                        raise

                success = (
                    f"Товары {marketplace.value} загружены: создано "
                    f"{result['created']}, обновлено {result['updated']}, "
                    f"пропущено {result['skipped']}, "
                    f"всего {result['total']}."
                )
            except (ValueError, LookupError, MarketplaceApiError) as exc:
                error = str(exc)
            except Exception as exc:
                logger.exception("Ошибка загрузки товаров")
                error = f"Ошибка загрузки товаров: {exc}"

        context: dict[str, Any] = {
            "request": request,
            "error": error,
            "success": success,
            "result": result,
            "marketplaces": [
                {
                    "value": marketplace.value,
                    "display": MarketplaceEnum.get_display_name(
                        marketplace.value
                    ),
                }
                for marketplace in MarketplaceEnum
            ],
            "marketplace_value": marketplace_value,
            "account_id_value": account_id_value,
            "accounts": await self._get_accounts(),
            "languages": await self._get_language_options(),
            "language_value": language_value,
            "max_items_value": max_items_value,
            "stats": await self._get_stored_stats(),
            "status_columns": [
                {
                    "value": status.value,
                    "display": MarketProductStatusEnum.get_display_name(
                        status.value
                    ),
                }
                for status in MarketProductStatusEnum
            ],
            "substatus_columns": [
                {
                    "value": substatus.value,
                    "display": MarketProductSubstatusEnum.get_display_name(
                        substatus.value
                    ),
                }
                for substatus in MarketProductSubstatusEnum
            ],
        }
        return await self.templates.TemplateResponse(
            request,
            "marketplace_product_sync.html",
            context,
        )
