"""Роуты для работы с маркетплейсами."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse

from core.logger import logger
from models.enums import MarketplaceCategoryNodeTypeEnum, MarketplaceEnum
from schemas.marketplace_schemas import (
    MarketplaceCategoryTreeImportRequest,
    MarketplaceCategoryTreeSyncRequest,
    MarketplaceCategoryUpsert,
)
from services.dependencies import (
    get_marketplace_category_service_dep,
    get_marketplace_tree_service_dep,
    request_context,
)
from services.exceptions import MarketplaceApiError
from services.marketplaces.marketplace_category_services import (
    MarketplaceCategoryService,
)
from services.marketplaces.marketplace_services import MarketplaceService

from .deps import verify_api_key

marketplaces_router = APIRouter(
    dependencies=[Depends(request_context), Depends(verify_api_key)]
)


def _upstream_error_response(
    marketplace: MarketplaceEnum,
    exc: MarketplaceApiError,
) -> HTTPException:
    logger.error(
        "Ошибка API маркетплейса %s: %s",
        marketplace.value,
        exc,
    )
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail={
            "message": str(exc),
            "upstream_status": exc.status_code,
        },
    )


@marketplaces_router.get(  # type: ignore[misc]
    "/categories/tree",
    summary="Дерево категорий маркетплейса",
    description=(
        "Возвращает дерево категорий и типов товаров из API "
        "маркетплейса. Для Ozon используется метод "
        "POST /v1/description-category/tree."
    ),
)
async def get_category_tree(
    account_id: uuid.UUID | None = Query(
        default=None,
        description=(
            "ID кабинета MarketplaceAccount. Если не указан — берётся "
            "первый активный кабинет выбранного маркетплейса."
        ),
    ),
    marketplace: MarketplaceEnum = Query(
        default=MarketplaceEnum.OZON,
        description="Маркетплейс",
    ),
    language: str = Query(
        default="RU",
        pattern="^(DEFAULT|RU|EN|TR|ZH_HANS)$",
        description="Язык ответа (Ozon)",
    ),
    marketplace_service: MarketplaceService = Depends(
        get_marketplace_tree_service_dep
    ),
) -> JSONResponse:
    """Возвращает дерево категорий выбранного маркетплейса."""
    try:
        result = await marketplace_service.get_category_tree(
            marketplace=marketplace,
            account_id=account_id,
            language=language,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except MarketplaceApiError as exc:
        raise _upstream_error_response(marketplace, exc) from exc

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@marketplaces_router.post(
    "/categories",
    summary="Создать или обновить значение категории",
    description=(
        "Upsert одного узла дерева категорий по ключу "
        "marketplace + language + node_type + external_id."
    ),
)
async def upsert_category(
    payload: MarketplaceCategoryUpsert,
    category_service: MarketplaceCategoryService = Depends(
        get_marketplace_category_service_dep
    ),
) -> JSONResponse:
    """Создаёт или обновляет значение категории."""
    try:
        result = await category_service.upsert_category(payload)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return JSONResponse(
        status_code=(
            status.HTTP_201_CREATED
            if result["created"]
            else status.HTTP_200_OK
        ),
        content=result,
    )


@marketplaces_router.post(
    "/categories/tree",
    summary="Создать или обновить дерево категорий",
    description=(
        "Upsert дерева категорий в формате ответа /categories/tree "
        "Ozon: категории и типы товаров с вложенными children."
    ),
)
async def import_category_tree(
    payload: MarketplaceCategoryTreeImportRequest,
    category_service: MarketplaceCategoryService = Depends(
        get_marketplace_category_service_dep
    ),
) -> JSONResponse:
    """Создаёт или обновляет дерево категорий из переданного JSON."""
    try:
        result = await category_service.upsert_tree(
            marketplace=payload.marketplace,
            language=payload.language,
            tree=payload.tree,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@marketplaces_router.get(
    "/categories/tree/stored",
    summary="Сохранённое дерево категорий",
    description=(
        "Возвращает дерево категорий из БД в формате ответа "
        "/categories/tree Ozon: description_category_id/category_name, "
        "type_id/type_name, disabled и children."
    ),
)
async def get_stored_category_tree(
    marketplace: MarketplaceEnum = Query(
        default=MarketplaceEnum.OZON,
        description="Маркетплейс",
    ),
    language: str = Query(
        default="RU",
        min_length=2,
        max_length=8,
        description="Язык названий",
    ),
    category_service: MarketplaceCategoryService = Depends(
        get_marketplace_category_service_dep
    ),
) -> JSONResponse:
    """Возвращает сохранённое дерево категорий в формате Ozon."""
    result = await category_service.get_stored_tree(
        marketplace=marketplace,
        language=language,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@marketplaces_router.post(
    "/categories/tree/sync",
    summary="Загрузить дерево категорий из API в БД",
    description=(
        "Получает дерево категорий через API маркетплейса "
        "(Ozon /v1/description-category/tree) и сохраняет/обновляет "
        "его в таблице marketplace_categories."
    ),
)
async def sync_category_tree(
    payload: MarketplaceCategoryTreeSyncRequest | None = None,
    category_service: MarketplaceCategoryService = Depends(
        get_marketplace_category_service_dep
    ),
) -> JSONResponse:
    """Загружает дерево категорий из API и сохраняет его в БД."""
    request_data = payload or MarketplaceCategoryTreeSyncRequest()
    try:
        result = await category_service.sync_from_api(
            marketplace=request_data.marketplace,
            account_id=request_data.account_id,
            language=request_data.language,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except MarketplaceApiError as exc:
        raise _upstream_error_response(request_data.marketplace, exc) from exc

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@marketplaces_router.get(
    "/categories",
    summary="Список сохранённых категорий",
    description="Возвращает узлы дерева категорий из БД с фильтрами.",
)
async def list_categories(
    marketplace: MarketplaceEnum = Query(
        default=MarketplaceEnum.OZON,
        description="Маркетплейс",
    ),
    language: str = Query(
        default="RU",
        min_length=2,
        max_length=8,
        description="Язык названий",
    ),
    node_type: MarketplaceCategoryNodeTypeEnum | None = Query(
        default=None,
        description="Тип узла: category или type",
    ),
    parent_id: uuid.UUID | None = Query(
        default=None,
        description="ID родительского узла",
    ),
    root_only: bool = Query(
        default=False,
        description="Вернуть только корневые узлы",
    ),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    category_service: MarketplaceCategoryService = Depends(
        get_marketplace_category_service_dep
    ),
) -> JSONResponse:
    """Возвращает сохранённые значения категорий."""
    result = await category_service.list_categories(
        marketplace=marketplace,
        language=language,
        node_type=node_type,
        parent_id=parent_id,
        root_only=root_only,
        limit=limit,
        offset=offset,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )
