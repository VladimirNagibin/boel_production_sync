"""Схемы для интеграции с маркетплейсами."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from typing_extensions import Self

from models.enums import (
    MarketplaceCategoryNodeTypeEnum,
    MarketplaceEnum,
    MarketProductStatusEnum,
    MarketProductSubstatusEnum,
)


def _normalize_language(value: str) -> str:
    """Приводит код языка к верхнему регистру."""
    return value.strip().upper()


class MarketplaceCategoryTreeNode(BaseModel):
    """Узел дерева категорий в формате ответа Ozon.

    Ответ ``POST /v1/description-category/tree`` содержит рекурсивные
    узлы двух видов:

    * категория — ``description_category_id`` + ``category_name``;
    * тип товара — ``type_id`` + ``type_name``.

    У обоих видов есть ``disabled`` и ``children``. Схема повторяет
    поля ответа Ozon, а сервис приводит узел к ``MarketplaceCategory``
    (``node_type`` + ``external_id`` + ``name``).
    """

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    description_category_id: int | None = Field(
        default=None,
        gt=0,
        description="ID категории Ozon (description_category_id)",
    )
    category_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        description="Название категории Ozon (category_name)",
    )
    type_id: int | None = Field(
        default=None,
        gt=0,
        description="ID типа товара Ozon (type_id)",
    )
    type_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        description="Название типа товара Ozon (type_name)",
    )
    disabled: bool = Field(
        default=False,
        description="Создавать товары в узле нельзя",
    )
    children: list["MarketplaceCategoryTreeNode"] = Field(
        default_factory=list,
        description="Дочерние узлы дерева",
    )

    @model_validator(mode="after")
    def validate_node_kind(self) -> Self:
        """Проверяет, что узел является категорией или типом товара."""
        if self.type_id is not None:
            if not self.type_name:
                raise ValueError(
                    "Для узла type_id необходимо указать type_name"
                )
            return self
        if self.description_category_id is not None:
            if not self.category_name:
                raise ValueError(
                    "Для узла description_category_id необходимо указать "
                    "category_name"
                )
            return self
        raise ValueError(
            "Узел дерева категорий должен содержать type_id/type_name "
            "или description_category_id/category_name"
        )


MarketplaceCategoryTreeNode.model_rebuild()


class MarketplaceCategoryUpsert(BaseModel):
    """Создание или обновление одного значения категории."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    marketplace: MarketplaceEnum = Field(
        default=MarketplaceEnum.OZON,
        description="Маркетплейс",
    )
    language: str = Field(
        default="RU",
        min_length=2,
        max_length=8,
        description="Код языка названия",
    )
    node_type: MarketplaceCategoryNodeTypeEnum = Field(
        description="Тип узла: category или type",
    )
    external_id: int = Field(
        gt=0,
        description=(
            "ID узла на стороне маркетплейса: Ozon "
            "description_category_id или type_id"
        ),
    )
    parent_id: uuid.UUID | None = Field(
        default=None,
        description="ID родительского узла MarketplaceCategory",
    )
    name: str = Field(
        min_length=1,
        max_length=512,
        description="Название узла",
    )
    disabled: bool = Field(
        default=False,
        description="Узел отключён на маркетплейсе",
    )
    sort_order: int = Field(
        default=0,
        description="Порядок узла среди соседних узлов",
    )
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Исходные данные узла от маркетплейса",
    )

    @field_validator("language")
    @classmethod
    def normalize_language(cls, value: str) -> str:
        """Нормализует язык к верхнему регистру."""
        return _normalize_language(value)

    @model_validator(mode="after")
    def validate_parent(self) -> Self:
        """Тип товара должен находиться внутри категории."""
        if (
            self.node_type == MarketplaceCategoryNodeTypeEnum.TYPE
            and self.parent_id is None
        ):
            raise ValueError("Для узла type необходимо указать parent_id")
        return self


class MarketplaceCategoryRead(BaseModel):
    """Значение категории маркетплейса в ответе API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    marketplace: MarketplaceEnum
    language: str
    node_type: MarketplaceCategoryNodeTypeEnum
    external_id: int
    parent_id: uuid.UUID | None
    name: str
    disabled: bool
    sort_order: int
    payload: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MarketplaceCategoryTreeImportRequest(BaseModel):
    """Запрос на массовое создание/обновление дерева категорий."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    marketplace: MarketplaceEnum = Field(
        default=MarketplaceEnum.OZON,
        description="Маркетплейс",
    )
    language: str = Field(
        default="RU",
        min_length=2,
        max_length=8,
        description="Код языка названий",
    )
    tree: list[MarketplaceCategoryTreeNode] = Field(
        min_length=1,
        description=(
            "Дерево категорий в формате ответа /categories/tree Ozon"
        ),
    )

    @field_validator("language")
    @classmethod
    def normalize_language(cls, value: str) -> str:
        """Нормализует язык к верхнему регистру."""
        return _normalize_language(value)


class MarketplaceCategoryTreeSyncRequest(BaseModel):
    """Запрос на загрузку дерева категорий из API в БД."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    marketplace: MarketplaceEnum = Field(
        default=MarketplaceEnum.OZON,
        description="Маркетплейс",
    )
    account_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "ID кабинета MarketplaceAccount; если не указан — первый "
            "активный кабинет маркетплейса"
        ),
    )
    language: str = Field(
        default="RU",
        min_length=2,
        max_length=8,
        description="Код языка названий",
    )

    @field_validator("language")
    @classmethod
    def normalize_language(cls, value: str) -> str:
        """Нормализует язык к верхнему регистру."""
        return _normalize_language(value)


class MarketplaceProductVariantIn(BaseModel):
    """Нормализованные данные варианта/SKU товара от провайдера."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    external_variant_id: str | None = Field(
        default=None,
        max_length=128,
        description="ID варианта на площадке: WB chrtID, Ozon SKU и т.п.",
    )
    marketplace_sku: str | None = Field(
        default=None,
        max_length=128,
        description="SKU варианта на площадке",
    )
    seller_sku: str | None = Field(
        default=None,
        max_length=255,
        description="Артикул продавца для варианта",
    )
    tech_size: str | None = Field(
        default=None,
        max_length=64,
        description="Технический размер (WB techSize)",
    )
    size_name: str | None = Field(
        default=None,
        max_length=64,
        description="Отображаемый размер (WB wbSize)",
    )
    barcodes: list[str] = Field(
        default_factory=list,
        description="Штрихкоды/SKU варианта",
    )
    sort_order: int = Field(
        default=0,
        description="Порядок варианта в карточке",
    )
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Исходные данные варианта",
    )

    @field_validator("external_variant_id", "marketplace_sku")
    @classmethod
    def normalize_optional_str(cls, value: str | None) -> str | None:
        """Очищает строку и превращает пустую строку в None."""
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("barcodes")
    @classmethod
    def normalize_barcodes(cls, value: list[str]) -> list[str]:
        """Оставляет непустые штрихкоды без дублей."""
        result: list[str] = []
        for barcode in value:
            normalized = str(barcode).strip()
            if normalized and normalized not in result:
                result.append(normalized)
        return result


class MarketplaceProductIn(BaseModel):
    """Нормализованные данные карточки товара от провайдера."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    offer_id: str = Field(
        min_length=1,
        max_length=255,
        description=(
            "Артикул продавца: Ozon offer_id, WB vendorCode, " "YM offerId"
        ),
    )
    marketplace_product_id: str | None = Field(
        default=None,
        max_length=128,
        description="ID карточки/листинга на площадке",
    )
    marketplace_sku: str | None = Field(
        default=None,
        max_length=128,
        description="Основной SKU площадки",
    )
    group_id: str | None = Field(
        default=None,
        max_length=128,
        description="Группа вариантов",
    )
    vendor_code: str | None = Field(
        default=None,
        max_length=255,
        description="Артикул производителя",
    )
    name: str = Field(
        min_length=1,
        max_length=512,
        description="Название карточки",
    )
    description: str | None = Field(
        default=None,
        description="Описание товара",
    )
    brand: str | None = Field(
        default=None,
        max_length=255,
        description="Бренд/производитель",
    )
    category_external_id: int | None = Field(
        default=None,
        description="Внешний ID категории из дерева маркетплейса",
    )
    type_external_id: int | None = Field(
        default=None,
        description="Внешний ID типа товара из дерева (Ozon type_id)",
    )
    primary_image_url: str | None = Field(
        default=None,
        max_length=1024,
        description="URL главного изображения",
    )
    images: list[str] = Field(
        default_factory=list,
        description="URL изображений",
    )
    videos: list[str] = Field(
        default_factory=list,
        description="URL видео",
    )
    attributes: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Характеристики товара",
    )
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Сырой ответ площадки",
    )
    length_cm: float | None = Field(
        default=None,
        ge=0,
        description="Длина упаковки, см",
    )
    width_cm: float | None = Field(
        default=None,
        ge=0,
        description="Ширина упаковки, см",
    )
    height_cm: float | None = Field(
        default=None,
        ge=0,
        description="Высота упаковки, см",
    )
    weight_kg: float | None = Field(
        default=None,
        ge=0,
        description="Вес с упаковкой, кг",
    )
    box_count: int | None = Field(
        default=None,
        ge=0,
        description="Количество коробок",
    )
    is_archived: bool = Field(
        default=False,
        description="Товар в архиве",
    )
    status: str | None = Field(
        default=None,
        max_length=64,
        description="Технический статус карточки на площадке",
    )
    status_group: MarketProductStatusEnum = Field(
        default=MarketProductStatusEnum.READY_FOR_SALE,
        description="Основной статус товара в кабинете",
    )
    status_substatus: MarketProductSubstatusEnum | None = Field(
        default=None,
        description="Подстатус товара: ошибки или на доработку",
    )
    status_name: str | None = Field(
        default=None,
        max_length=255,
        description="Название статуса от площадки",
    )
    status_description: str | None = Field(
        default=None,
        description="Описание статуса от площадки",
    )
    status_tooltip: str | None = Field(
        default=None,
        description="Подсказка к статусу",
    )
    status_failed: str | None = Field(
        default=None,
        max_length=128,
        description="Статус, в котором возникла ошибка",
    )
    moderate_status: str | None = Field(
        default=None,
        max_length=64,
        description="Статус модерации",
    )
    validation_status: str | None = Field(
        default=None,
        max_length=64,
        description="Статус валидации",
    )
    status_is_created: bool | None = Field(
        default=None,
        description="Карточка создана корректно",
    )
    status_updated_at: datetime | None = Field(
        default=None,
        description="Время изменения статуса на площадке",
    )
    is_autoarchived: bool = Field(
        default=False,
        description="Товар архивирован автоматически",
    )
    errors: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Ошибки и замечания карточки от площадки",
    )
    availabilities: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Доступность товара по SKU и схемам работы",
    )
    availability_reasons: list[str] = Field(
        default_factory=list,
        description="Причины скрытия/недоступности товара",
    )
    has_price: bool | None = Field(
        default=None,
        description="У товара установлена цена",
    )
    has_stock: bool | None = Field(
        default=None,
        description="У товара есть остаток",
    )
    requires_marking: bool | None = Field(
        default=None,
        description="Требуется маркировка",
    )
    is_adult: bool = Field(
        default=False,
        description="Товар 18+",
    )
    source_updated_at: datetime | None = Field(
        default=None,
        description="Дата изменения на площадке",
    )
    variants: list[MarketplaceProductVariantIn] = Field(
        default_factory=list,
        description="Варианты/SKU карточки",
    )

    @field_validator("offer_id", "name")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        """Убирает пробелы по краям обязательных строк."""
        return value.strip()

    @field_validator("marketplace_product_id", "marketplace_sku")
    @classmethod
    def normalize_optional_id(cls, value: str | None) -> str | None:
        """Превращает пустой идентификатор в None."""
        if value is None:
            return None
        stripped = str(value).strip()
        return stripped or None


class MarketplaceProductVariantRead(BaseModel):
    """Вариант/SKU товара в ответе API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    external_variant_id: str | None
    marketplace_sku: str | None
    seller_sku: str | None
    tech_size: str | None
    size_name: str | None
    barcodes: list[str]
    sort_order: int
    payload: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MarketplaceProductRead(BaseModel):
    """Карточка товара маркетплейса в ответе API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    marketplace: MarketplaceEnum
    account_id: uuid.UUID
    market_category_id: uuid.UUID | None
    market_type_id: uuid.UUID | None
    offer_id: str
    marketplace_product_id: str | None
    marketplace_sku: str | None
    group_id: str | None
    vendor_code: str | None
    name: str
    description: str | None
    brand: str | None
    primary_image_url: str | None
    images: list[str]
    videos: list[str]
    attributes: list[dict[str, Any]]
    payload: dict[str, Any]
    length_cm: float | None
    width_cm: float | None
    height_cm: float | None
    weight_kg: float | None
    box_count: int | None
    is_archived: bool
    is_active: bool
    status: str | None
    status_group: MarketProductStatusEnum | None
    status_substatus: MarketProductSubstatusEnum | None
    status_name: str | None
    status_description: str | None
    status_tooltip: str | None
    status_failed: str | None
    moderate_status: str | None
    validation_status: str | None
    status_is_created: bool | None
    status_updated_at: datetime | None
    is_autoarchived: bool
    errors: list[dict[str, Any]]
    availabilities: list[dict[str, Any]]
    availability_reasons: list[str]
    has_price: bool | None
    has_stock: bool | None
    requires_marking: bool | None
    is_adult: bool
    source_updated_at: datetime | None
    last_synced_at: datetime | None
    last_sync_error: str | None
    created_at: datetime
    updated_at: datetime
    variants: list[MarketplaceProductVariantRead] = Field(default_factory=list)


class MarketplaceProductSyncRequest(BaseModel):
    """Запрос на синхронизацию товаров из API маркетплейса."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    marketplace: MarketplaceEnum = Field(
        default=MarketplaceEnum.OZON,
        description="Маркетплейс",
    )
    account_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "ID кабинета MarketplaceAccount; если не указан — первый "
            "активный кабинет маркетплейса"
        ),
    )
    language: str = Field(
        default="RU",
        min_length=2,
        max_length=8,
        description="Язык дерева категорий для привязки категорий товара",
    )
    max_items: int | None = Field(
        default=None,
        ge=1,
        le=100000,
        description="Ограничение количества товаров (для отладки)",
    )

    @field_validator("language")
    @classmethod
    def normalize_language(cls, value: str) -> str:
        """Нормализует язык к верхнему регистру."""
        return _normalize_language(value)
