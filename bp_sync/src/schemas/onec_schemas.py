"""Схемы загрузки справочников 1С и связей с маркетплейсами."""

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

from models.enums import MarketplaceEnum


def _strip_required(value: str, field_name: str) -> str:
    """Очищает обязательную строку и запрещает пустое значение."""
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"Поле {field_name} не может быть пустым")
    return stripped


def _strip_optional(value: str | None) -> str | None:
    """Очищает необязательную строку, превращая пустую в None."""
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class OneCUpsertBase(BaseModel):
    """Общие настройки схем загрузки из 1С.

    Неизвестные поля не отклоняются, а сохраняются в ``payload``
    соответствующей модели — это позволяет расширять обмен без
    немедленного изменения контракта API.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Дополнительные/исходные поля записи",
    )


class OneCGroupUpsert(OneCUpsertBase):
    """Группа 1С для загрузки (upsert по коду)."""

    name: str = Field(
        min_length=1,
        max_length=512,
        description="Наименование группы 1С",
    )
    code: str = Field(
        min_length=1,
        max_length=128,
        description="Код группы в 1С (уникальный)",
    )
    parent_code: str | None = Field(
        default=None,
        max_length=128,
        description=(
            "Код родительской группы в 1С; null/не указан — корневая группа"
        ),
    )
    parent_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "Внутренний ID родительской группы OneCGroup; альтернатива "
            "parent_code для прямых вызовов API"
        ),
    )

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        """Очищает наименование."""
        return _strip_required(value, "name")

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        """Очищает код группы."""
        return _strip_required(value, "code")

    @field_validator("parent_code")
    @classmethod
    def normalize_parent_code(cls, value: str | None) -> str | None:
        """Очищает код родительской группы."""
        return _strip_optional(value)


class OneCGroupsUploadRequest(BaseModel):
    """Запрос на массовую загрузку групп 1С."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    groups: list[OneCGroupUpsert] = Field(
        min_length=1,
        max_length=10000,
        description="Группы 1С для создания/обновления",
    )


class OneCGroupRead(BaseModel):
    """Группа 1С в ответе API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    parent_id: uuid.UUID | None
    payload: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class OneCProductUpsert(OneCUpsertBase):
    """Товар 1С для загрузки (upsert по коду)."""

    name: str = Field(
        min_length=1,
        max_length=512,
        description="Наименование товара 1С",
    )
    code: str = Field(
        min_length=1,
        max_length=128,
        description="Код товара в 1С (уникальный)",
    )
    group_code: str | None = Field(
        default=None,
        max_length=128,
        description="Код группы 1С, к которой относится товар",
    )
    group_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "Внутренний ID группы OneCGroup; альтернатива group_code "
            "для прямых вызовов API"
        ),
    )

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        """Очищает наименование."""
        return _strip_required(value, "name")

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        """Очищает код товара."""
        return _strip_required(value, "code")

    @field_validator("group_code")
    @classmethod
    def normalize_group_code(cls, value: str | None) -> str | None:
        """Очищает код группы товара."""
        return _strip_optional(value)


class OneCProductsUploadRequest(BaseModel):
    """Запрос на массовую загрузку товаров 1С."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    products: list[OneCProductUpsert] = Field(
        min_length=1,
        max_length=50000,
        description="Товары 1С для создания/обновления",
    )


class OneCProductLinkUpsert(OneCUpsertBase):
    """Связь товара 1С с артикулом продавца маркетплейса."""

    product_code: str | None = Field(
        default=None,
        max_length=128,
        description="Код товара в 1С",
    )
    one_c_product_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "Внутренний ID товара 1С OneCProduct; альтернатива product_code"
        ),
    )
    marketplace: MarketplaceEnum = Field(
        description="Тип маркетплейса",
    )
    offer_id: str = Field(
        min_length=1,
        max_length=255,
        description="Артикул продавца в товаре маркетплейса",
    )

    @field_validator("product_code")
    @classmethod
    def normalize_product_code(cls, value: str | None) -> str | None:
        """Очищает код товара 1С."""
        return _strip_optional(value)

    @field_validator("offer_id")
    @classmethod
    def normalize_offer_id(cls, value: str) -> str:
        """Очищает артикул продавца."""
        return _strip_required(value, "offer_id")

    @model_validator(mode="after")
    def validate_product_reference(self) -> Self:
        """Нужна хотя бы одна ссылка на товар 1С."""
        if self.product_code is None and self.one_c_product_id is None:
            raise ValueError("Нужно указать product_code или one_c_product_id")
        return self


class OneCProductLinksUploadRequest(BaseModel):
    """Запрос на массовую загрузку связей 1С ↔ маркетплейс."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    links: list[OneCProductLinkUpsert] = Field(
        min_length=1,
        max_length=50000,
        description="Связи товаров 1С с артикулами маркетплейса",
    )


class OneCProductLinkRead(BaseModel):
    """Связь товара 1С с артикулом маркетплейса в ответе API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    one_c_product_id: uuid.UUID
    marketplace: MarketplaceEnum
    offer_id: str
    payload: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class OneCProductRead(BaseModel):
    """Товар 1С в ответе API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    group_id: uuid.UUID | None
    group_code: str | None = None
    group_name: str | None = None
    payload: dict[str, Any]
    links: list[OneCProductLinkRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class OneCUploadResponse(BaseModel):
    """Итог массовой загрузки справочника 1С."""

    created: int
    updated: int
    total: int


class OneCGroupsListResponse(BaseModel):
    """Список групп 1С с пагинацией."""

    count: int
    total: int
    groups: list[OneCGroupRead]


class OneCProductsListResponse(BaseModel):
    """Список товаров 1С с пагинацией."""

    count: int
    total: int
    products: list[OneCProductRead]


class OneCProductLinksListResponse(BaseModel):
    """Список связей 1С ↔ маркетплейс с пагинацией."""

    count: int
    total: int
    links: list[OneCProductLinkRead]
