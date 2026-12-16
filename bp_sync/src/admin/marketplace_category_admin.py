"""Админ-страница загрузки дерева категорий маркетплейсов."""

import uuid
from typing import Any

from fastapi import Request
from sqladmin import BaseView, expose
from sqlalchemy import func, select

from core.logger import logger
from db.postgres import async_session
from models.enums import MarketplaceCategoryNodeTypeEnum, MarketplaceEnum
from models.marketplace_models import MarketplaceCategory
from services.exceptions import MarketplaceApiError
from services.marketplaces.marketplace_category_repository import (
    MarketplaceCategoryRepository,
)
from services.marketplaces.marketplace_category_services import (
    MarketplaceCategoryService,
)
from services.marketplaces.marketplace_repository import MarketplaceRepository
from services.marketplaces.marketplace_services import MarketplaceService


class MarketplaceCategorySyncAdmin(BaseView):  # type: ignore[misc]
    """Страница загрузки/обновления всего дерева категорий."""

    name = "Загрузка категорий"
    icon = "fa-solid fa-cloud-arrow-down"
    category = "Маркетплейсы"

    async def _get_stored_stats(self) -> list[dict[str, Any]]:
        """Возвращает сводку сохранённых категорий для страницы."""
        stats: list[dict[str, Any]] = []
        try:
            async with async_session() as session:
                rows = await session.execute(
                    select(
                        MarketplaceCategory.marketplace,
                        MarketplaceCategory.language,
                        MarketplaceCategory.node_type,
                        func.count(MarketplaceCategory.id),
                    )
                    .group_by(
                        MarketplaceCategory.marketplace,
                        MarketplaceCategory.language,
                        MarketplaceCategory.node_type,
                    )
                    .order_by(
                        MarketplaceCategory.marketplace,
                        MarketplaceCategory.language,
                        MarketplaceCategory.node_type,
                    )
                )
                for (
                    marketplace,
                    language,
                    node_type,
                    count,
                ) in rows.all():
                    marketplace_enum = MarketplaceEnum(marketplace)
                    node_type_enum = MarketplaceCategoryNodeTypeEnum(node_type)
                    marketplace_display = MarketplaceEnum.get_display_name(
                        marketplace_enum.value
                    )
                    node_type_display = (
                        MarketplaceCategoryNodeTypeEnum.get_display_name(
                            node_type_enum.value
                        )
                    )
                    stats.append(
                        {
                            "marketplace": marketplace_enum.value,
                            "marketplace_display": marketplace_display,
                            "language": language,
                            "node_type": node_type_enum.value,
                            "node_type_display": node_type_display,
                            "count": count,
                        }
                    )
        except Exception:
            logger.exception("Ошибка получения статистики категорий")
        return stats

    @expose(  # type: ignore[misc]
        "/marketplace-categories/sync",
        methods=["GET", "POST"],
    )
    async def sync_categories_page(self, request: Request) -> Any:
        """Загружает полное дерево категорий из API и обновляет БД."""
        error: str | None = None
        success: str | None = None
        result: dict[str, Any] | None = None
        marketplace_value = MarketplaceEnum.OZON.value
        language_value = "RU"
        account_id_value = ""

        if request.method == "POST":
            form_data = await request.form()
            marketplace_value = str(
                form_data.get("marketplace", MarketplaceEnum.OZON.value)
            ).strip()
            language_value = (
                str(form_data.get("language", "RU")).strip().upper()
            )
            account_id_value = str(form_data.get("account_id", "")).strip()

            try:
                marketplace = MarketplaceEnum(marketplace_value)
                if not 2 <= len(language_value) <= 8:
                    raise ValueError(
                        "Код языка должен содержать от 2 до 8 символов"
                    )
                account_id = (
                    uuid.UUID(account_id_value) if account_id_value else None
                )

                async with async_session() as session:
                    try:
                        category_service = MarketplaceCategoryService(
                            repository=MarketplaceCategoryRepository(session),
                            marketplace_service=MarketplaceService(
                                repository=MarketplaceRepository(session),
                                deal_client=None,
                            ),
                        )
                        result = await category_service.sync_from_api(
                            marketplace=marketplace,
                            account_id=account_id,
                            language=language_value,
                        )
                        await session.commit()
                    except Exception:
                        await session.rollback()
                        raise

                success = (
                    f"Дерево категорий {marketplace.value} "
                    f"({language_value}) загружено: создано "
                    f"{result['created']}, обновлено {result['updated']}, "
                    f"всего {result['total']}."
                )
            except (ValueError, LookupError, MarketplaceApiError) as exc:
                error = str(exc)
            except Exception as exc:
                logger.exception("Ошибка загрузки дерева категорий")
                error = f"Ошибка загрузки дерева категорий: {exc}"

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
            "language_value": language_value,
            "account_id_value": account_id_value,
            "stats": await self._get_stored_stats(),
        }
        return await self.templates.TemplateResponse(
            request,
            "marketplace_category_sync.html",
            context,
        )
