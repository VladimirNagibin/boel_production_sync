"""Модели справочников 1С и связи с товарами маркетплейсов.

Группы и товары 1С загружаются из учётной системы по коду 1С.
Поля ``payload`` зарезервированы для будущих реквизитов обмена без
изменения структуры таблиц: туда складываются дополнительные поля,
присланные 1С, а также исходные данные записи.
"""

import uuid
from typing import Any

from sqlalchemy import (
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.postgres import Base
from models.enums import MarketplaceEnum


class OneCGroup(Base):
    """Группа номенклатуры в учётной системе 1С.

    ``parent_id`` ссылается на родительскую группу той же таблицы;
    ``None`` означает корневую (родительскую) группу.
    """

    __tablename__ = "one_c_groups"
    __table_args__ = (
        UniqueConstraint("code", name="uq_one_c_groups_code"),
        Index("ix_one_c_groups_parent_id", "parent_id"),
    )

    name: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        comment="Наименование группы 1С",
    )
    code: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        comment="Код группы в 1С",
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("one_c_groups.id", ondelete="SET NULL"),
        comment=("Родительская группа; NULL — корневая (родительская) группа"),
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="Дополнительные/исходные поля группы 1С",
    )

    parent: Mapped["OneCGroup | None"] = relationship(
        "OneCGroup",
        remote_side="OneCGroup.id",
        back_populates="children",
    )
    children: Mapped[list["OneCGroup"]] = relationship(
        "OneCGroup",
        back_populates="parent",
    )
    products: Mapped[list["OneCProduct"]] = relationship(
        "OneCProduct",
        back_populates="group",
    )

    def __repr__(self) -> str:
        """Строковое представление группы 1С."""
        return (
            f"<OneCGroup(code={self.code!r}, name={self.name!r}, "
            f"parent_id={self.parent_id})>"
        )


class OneCProduct(Base):
    """Товар (номенклатура) учётной системы 1С."""

    __tablename__ = "one_c_products"
    __table_args__ = (
        UniqueConstraint("code", name="uq_one_c_products_code"),
        Index("ix_one_c_products_group_id", "group_id"),
        Index("ix_one_c_products_name", "name"),
    )

    name: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        comment="Наименование товара 1С",
    )
    code: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        comment="Код товара в 1С",
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("one_c_groups.id", ondelete="SET NULL"),
        comment="Группа 1С, к которой относится товар",
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="Дополнительные/исходные поля товара 1С",
    )

    group: Mapped["OneCGroup | None"] = relationship(
        "OneCGroup",
        back_populates="products",
    )
    marketplace_links: Mapped[list["OneCProductMarketplaceLink"]] = (
        relationship(
            "OneCProductMarketplaceLink",
            back_populates="product",
            cascade="all, delete-orphan",
        )
    )

    def __repr__(self) -> str:
        """Строковое представление товара 1С."""
        return (
            f"<OneCProduct(code={self.code!r}, name={self.name!r}, "
            f"group_id={self.group_id})>"
        )


class OneCProductMarketplaceLink(Base):
    """Связь товара 1С с артикулом продавца маркетплейса.

    Ключ связи — ``marketplace`` + ``offer_id`` (артикул продавца из
    ``market_products.offer_id``). Один товар 1С может быть сопоставлен
    с несколькими артикулами разных маркетплейсов; один артикул
    маркетплейса в рамках площадки ссылается на один товар 1С.
    """

    __tablename__ = "one_c_product_marketplace_links"
    __table_args__ = (
        UniqueConstraint(
            "marketplace",
            "offer_id",
            name="uq_one_c_product_links_marketplace_offer",
        ),
        Index(
            "ix_one_c_product_links_one_c_product_id",
            "one_c_product_id",
        ),
    )

    one_c_product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("one_c_products.id", ondelete="CASCADE"),
        nullable=False,
        comment="Товар 1С",
    )
    marketplace: Mapped[MarketplaceEnum] = mapped_column(
        postgresql.ENUM(
            MarketplaceEnum,
            name="marketplace_enum",
            values_callable=lambda enum: [member.value for member in enum],
            create_type=False,
        ),
        nullable=False,
        comment="Маркетплейс: ozon / wb / ym",
    )
    offer_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment=(
            "Артикул продавца в товаре маркетплейса "
            "(market_products.offer_id)"
        ),
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="Дополнительные/исходные поля связи",
    )

    product: Mapped["OneCProduct"] = relationship(
        "OneCProduct",
        back_populates="marketplace_links",
    )

    def __repr__(self) -> str:
        """Строковое представление связи с маркетплейсом."""
        return (
            "<OneCProductMarketplaceLink("
            f"one_c_product_id={self.one_c_product_id}, "
            f"marketplace={self.marketplace}, offer_id={self.offer_id!r})>"
        )
