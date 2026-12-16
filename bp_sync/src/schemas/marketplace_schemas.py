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
