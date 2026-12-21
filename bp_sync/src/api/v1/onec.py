"""Роуты загрузки справочников 1С и связей с маркетплейсами."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse

from models.enums import MarketplaceEnum
from schemas.onec_schemas import (
    OneCGroupsUploadRequest,
    OneCGroupUpsert,
    OneCProductLinksUploadRequest,
    OneCProductLinkUpsert,
    OneCProductsUploadRequest,
    OneCProductUpsert,
)
from services.dependencies import get_onec_service_dep, request_context
from services.onec.onec_services import OneCService

from .deps import verify_api_key

onec_router = APIRouter(
    dependencies=[Depends(request_context), Depends(verify_api_key)]
)


def _http_error(exc: Exception) -> HTTPException:
    """Преобразует доменную ошибку сервиса в HTTP-ошибку."""
    if isinstance(exc, LookupError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=str(exc),
    )


@onec_router.post(  # type: ignore[misc]
    "/groups/upload",
    summary="Загрузить группы 1С",
    description=(
        "Массовый upsert групп 1С по коду 1С. Родитель задаётся "
        "parent_code (код 1С) или parent_id; null/не указан — корневая "
        "группа. Дополнительные неизвестные поля сохраняются в payload."
    ),
)
async def upload_onec_groups(
    payload: OneCGroupsUploadRequest | list[OneCGroupUpsert],
    onec_service: OneCService = Depends(get_onec_service_dep),
) -> JSONResponse:
    """Создаёт или обновляет группы 1С."""
    groups = (
        payload.groups
        if isinstance(payload, OneCGroupsUploadRequest)
        else payload
    )
    try:
        result = await onec_service.upload_groups(groups)
    except (LookupError, ValueError) as exc:
        raise _http_error(exc) from exc
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@onec_router.post(  # type: ignore[misc]
    "/products/upload",
    summary="Загрузить товары 1С",
    description=(
        "Массовый upsert товаров 1С по коду 1С. Группа задаётся "
        "group_code (код 1С) или group_id; дополнительные неизвестные "
        "поля сохраняются в payload."
    ),
)
async def upload_onec_products(
    payload: OneCProductsUploadRequest | list[OneCProductUpsert],
    onec_service: OneCService = Depends(get_onec_service_dep),
) -> JSONResponse:
    """Создаёт или обновляет товары 1С."""
    products = (
        payload.products
        if isinstance(payload, OneCProductsUploadRequest)
        else payload
    )
    try:
        result = await onec_service.upload_products(products)
    except (LookupError, ValueError) as exc:
        raise _http_error(exc) from exc
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@onec_router.post(  # type: ignore[misc]
    "/links/upload",
    summary="Загрузить связи товаров 1С с маркетплейсами",
    description=(
        "Массовый upsert связей по ключу marketplace + offer_id "
        "(артикул продавца в market_products.offer_id). Товар 1С "
        "задаётся product_code или one_c_product_id."
    ),
)
async def upload_onec_links(
    payload: OneCProductLinksUploadRequest | list[OneCProductLinkUpsert],
    onec_service: OneCService = Depends(get_onec_service_dep),
) -> JSONResponse:
    """Создаёт или обновляет связи 1С ↔ маркетплейс."""
    links = (
        payload.links
        if isinstance(payload, OneCProductLinksUploadRequest)
        else payload
    )
    try:
        result = await onec_service.upload_links(links)
    except (LookupError, ValueError) as exc:
        raise _http_error(exc) from exc
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@onec_router.get(  # type: ignore[misc]
    "/groups",
    summary="Список групп 1С",
    description="Возвращает сохранённые группы 1С с поиском и пагинацией.",
)
async def list_onec_groups(
    search: str | None = Query(
        default=None,
        description="Поиск по наименованию или коду 1С",
    ),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    onec_service: OneCService = Depends(get_onec_service_dep),
) -> JSONResponse:
    """Возвращает сохранённые группы 1С."""
    result = await onec_service.list_groups(
        search=search,
        limit=limit,
        offset=offset,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@onec_router.get(  # type: ignore[misc]
    "/products",
    summary="Список товаров 1С",
    description="Возвращает сохранённые товары 1С с фильтрами и пагинацией.",
)
async def list_onec_products(
    search: str | None = Query(
        default=None,
        description="Поиск по наименованию или коду 1С",
    ),
    group_code: str | None = Query(
        default=None,
        description="Код группы 1С",
    ),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    onec_service: OneCService = Depends(get_onec_service_dep),
) -> JSONResponse:
    """Возвращает сохранённые товары 1С."""
    try:
        result = await onec_service.list_products(
            search=search,
            group_code=group_code,
            limit=limit,
            offset=offset,
        )
    except LookupError as exc:
        raise _http_error(exc) from exc
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )


@onec_router.get(  # type: ignore[misc]
    "/links",
    summary="Список связей 1С с маркетплейсами",
    description=(
        "Возвращает сохранённые связи товаров 1С с артикулами продавца "
        "маркетплейсов."
    ),
)
async def list_onec_links(
    marketplace: MarketplaceEnum | None = Query(
        default=None,
        description="Фильтр по маркетплейсу",
    ),
    product_code: str | None = Query(
        default=None,
        description="Код товара 1С",
    ),
    offer_id: str | None = Query(
        default=None,
        description="Артикул продавца",
    ),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    onec_service: OneCService = Depends(get_onec_service_dep),
) -> JSONResponse:
    """Возвращает сохранённые связи 1С ↔ маркетплейс."""
    try:
        result = await onec_service.list_links(
            marketplace=marketplace,
            product_code=product_code,
            offer_id=offer_id,
            limit=limit,
            offset=offset,
        )
    except LookupError as exc:
        raise _http_error(exc) from exc
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=result,
    )
