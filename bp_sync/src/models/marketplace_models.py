"""Модели кабинетов, складов, заказов и запусков синхронизации маркетплейсов.
``MarketplaceAccount — один набор доступов к API маркетплейса: кабинет
продавца плюс назначение (заказы, карточки, аналитика, реклама). Один
кабинет продавца может требовать несколько наборов доступов:
* Wildberries выдаёт отдельные токены на категории методов и держит
  сервисы на разных хостах;
* Ozon разделяет Seller API (Client-Id + Api-Key) и Performance API
  (OAuth client_credentials на отдельном хосте);
* Яндекс Маркет ограничивает методы уровнем кампании или бизнеса.
Секреты хранятся только в шифрованных колонках (``EncryptedString).
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.encrypted_types import EncryptedString
from db.postgres import Base
from models.enums import (
    MarketplaceAuthTypeEnum,
    MarketplaceCategoryNodeTypeEnum,
    MarketplaceEnum,
    MarketplaceEnvironmentEnum,
    MarketplacePurposeEnum,
    MarketProductStatusEnum,
    MarketProductSubstatusEnum,
)

if TYPE_CHECKING:
    from models.references import ShippingCompany, Source, Warehouse
    from models.user_models import User


class MarketplaceAccount(Base):
    """Набор доступов к API маркетплейса.
    Уникальность набора определяется тройкой «маркетплейс + кабинет на
    стороне маркетплейса + назначение»: так у одного кабинета
    Wildberries живут отдельные токены на заказы, контент и аналитику,
    а у Ozon — Seller API и Performance API.
    Поля привязки к Битрикс24 (``shipping_company_id``, ``source_id``)
    задают реквизиты сделки, которая создаётся по заказу маркетплейса.
    Склады отгрузки кабинета хранятся в ``MarketplaceWarehouse`` — у
    одного доступа их может быть несколько.
    """

    __tablename__ = "marketplace_accounts"
    __table_args__ = (
        UniqueConstraint(
            "marketplace",
            "external_account_id",
            "purpose",
            name="uq_marketplace_accounts_mp_account_purpose",
        ),
        CheckConstraint(
            "(auth_type = 'oauth_client_credentials' "
            "AND client_id IS NOT NULL AND client_secret IS NOT NULL) "
            "OR (auth_type <> 'oauth_client_credentials' "
            "AND api_key IS NOT NULL)",
            name="ck_marketplace_accounts_credentials",
        ),
        Index(
            "ix_marketplace_accounts_active",
            "marketplace",
            "purpose",
            postgresql_where=text("is_active AND NOT is_deleted_in_bitrix"),
        ),
        Index(
            "ix_marketplace_accounts_token_expires_at",
            "token_expires_at",
            postgresql_where=text("token_expires_at IS NOT NULL"),
        ),
    )
    # ----- Идентификация кабинета -----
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
    purpose: Mapped[MarketplacePurposeEnum] = mapped_column(
        postgresql.ENUM(
            MarketplacePurposeEnum,
            name="marketplace_purpose_enum",
            values_callable=lambda enum: [member.value for member in enum],
            create_type=False,
        ),
        nullable=False,
        server_default=text("'orders'"),
        comment="Назначение набора доступов",
    )
    name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="Название кабинета для людей"
    )
    external_account_id: Mapped[str | None] = mapped_column(
        String(128),
        comment=(
            "ID кабинета на стороне маркетплейса: Ozon Client-Id, "
            "Wildberries sid, Яндекс Маркет campaignId"
        ),
    )
    environment: Mapped[MarketplaceEnvironmentEnum] = mapped_column(
        postgresql.ENUM(
            MarketplaceEnvironmentEnum,
            name="marketplace_environment_enum",
            values_callable=lambda enum: [member.value for member in enum],
            create_type=False,
        ),
        nullable=False,
        server_default=text("'production'"),
        comment="Контур: production / sandbox",
    )
    # ----- Доступы -----
    auth_type: Mapped[MarketplaceAuthTypeEnum] = mapped_column(
        postgresql.ENUM(
            MarketplaceAuthTypeEnum,
            name="marketplace_auth_type_enum",
            values_callable=lambda enum: [member.value for member in enum],
            create_type=False,
        ),
        nullable=False,
        server_default=text("'api_key'"),
        comment="Способ авторизации в API",
    )
    client_id: Mapped[str | None] = mapped_column(
        String(128),
        comment=("Client-Id кабинета (Ozon) или client_id OAuth-приложения"),
    )
    api_key: Mapped[str | None] = mapped_column(
        EncryptedString(),
        comment="Api-Key / Bearer-токен доступа (хранится зашифрованным)",
    )
    client_secret: Mapped[str | None] = mapped_column(
        EncryptedString(),
        comment="client_secret для OAuth (хранится зашифрованным)",
    )
    refresh_token: Mapped[str | None] = mapped_column(
        EncryptedString(),
        comment="refresh_token OAuth-токена (хранится зашифрованным)",
    )
    token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment=(
            "Срок действия токена: Ozon Seller API ~3 месяца, "
            "Wildberries 180 дней, Ozon Performance 30 минут"
        ),
    )
    scopes: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(64)),
        comment=(
            "Категории доступа токена: Wildberries (marketplace, "
            "content, analytics и т.д.), Яндекс Маркет (группы методов)"
        ),
    )
    # ----- Параметры API -----
    api_base: Mapped[str | None] = mapped_column(
        String(255),
        comment="Базовый URL API; пусто — значение по умолчанию",
    )
    endpoints: Mapped[dict[str, str]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment=(
            "Хосты сервисов, когда их несколько: у Wildberries "
            "{'marketplace': ..., 'content': ...}"
        ),
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment=(
            "Настройки обмена кабинета: stage_id, closed_days, "
            "auto_create_deal и прочие флаги"
        ),
    )
    # ----- Привязка к Битрикс24 -----
    shipping_company_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipping_companies.external_id"),
        comment="ID фирмы отгрузки (Bitrix)",
    )
    source_id: Mapped[str | None] = mapped_column(
        ForeignKey("sources.external_id"),
        comment="Источник сделки (Bitrix): 16 — Ozon, 17 — Wildberries",
    )
    # ----- Состояние обмена -----
    is_active: Mapped[bool] = mapped_column(
        nullable=False,
        default=True,
        server_default=true(),
        comment="Обмен включён",
    )
    sync_cursors: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="Курсоры по потокам: {'orders': ..., 'stocks': ...}",
    )
    last_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Последняя попытка синхронизации"
    )
    last_success_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Последняя успешная синхронизация"
    )
    last_error: Mapped[str | None] = mapped_column(
        String(1024), comment="Текст последней ошибки обмена"
    )
    last_error_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Когда произошла последняя ошибка"
    )
    # ----- Вебхуки -----
    webhook_enabled: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="Принимать push-уведомления маркетплейса",
    )
    webhook_secret: Mapped[str | None] = mapped_column(
        EncryptedString(),
        comment="Секрет для проверки входящих уведомлений",
    )
    # ----- Связи -----
    shipping_company: Mapped["ShippingCompany | None"] = relationship(
        "ShippingCompany"
    )
    source: Mapped["Source | None"] = relationship("Source")
    warehouses: Mapped[list["MarketplaceWarehouse"]] = relationship(
        "MarketplaceWarehouse",
        back_populates="account",
        cascade="all, delete-orphan",
    )
    products: Mapped[list["MarketProduct"]] = relationship(
        "MarketProduct",
        back_populates="account",
        cascade="all, delete-orphan",
    )

    # ----- Публичные методы -----
    @property
    def sync_cursor(self) -> str | None:
        """Курсор потока заказов (совместимость с репозиторием)."""
        if not self.sync_cursors:
            return None
        cursor = self.sync_cursors.get("orders")
        return str(cursor) if cursor is not None else None

    @sync_cursor.setter
    def sync_cursor(self, value: str | None) -> None:
        """Обновляет курсор потока заказов."""
        if self.sync_cursors is None:
            self.sync_cursors = {}
        if value is None:
            self.sync_cursors.pop("orders", None)
        else:
            self.sync_cursors["orders"] = value

    def is_token_expiring(self, threshold_days: int = 14) -> bool:
        """Проверяет, истекает ли токен в ближайшие дни.
        Args:
            threshold_days: Горизонт проверки в днях.
        Returns:
            True, если срок действия токена уже наступил или наступит в
            пределах горизонта. Токен без срока действия не считается
            истекающим.
        """
        if self.token_expires_at is None:
            return False
        expires_at = self.token_expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return expires_at - datetime.now(timezone.utc) <= timedelta(
            days=threshold_days
        )

    def __repr__(self) -> str:
        """Строковое представление без секретов."""
        return (
            f"<MarketplaceAccount(marketplace={self.marketplace}, "
            f"purpose={self.purpose}, name={self.name!r}, "
            f"external_account_id={self.external_account_id!r}, "
            f"is_active={self.is_active})>"
        )


class MarketplaceWarehouse(Base):
    """Склад отгрузки маркетплейса.

    Описывает склад продавца на стороне маркетплейса и его привязку к
    складу Битрикс24. У одного ``MarketplaceAccount`` (точки доступа)
    может быть несколько таких складов: FBS/rFBS у Ozon, склады и
    пункты отгрузки у Wildberries, склады FBS/DBS/Экспресс у Яндекс
    Маркета. ``external_warehouse_id`` — идентификатор склада в API
    маркетплейса (Ozon ``warehouse_id``, WB ``id``, Яндекс Маркет
    ``warehouseId``).
    """

    __tablename__ = "marketplace_warehouses"
    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "external_warehouse_id",
            name="uq_marketplace_warehouses_account_external",
        ),
        Index(
            "ix_marketplace_warehouses_active",
            "account_id",
            postgresql_where=text("is_active AND NOT is_deleted_in_bitrix"),
        ),
    )
    # ----- Привязка к точке доступа -----
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("marketplace_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Точка доступа (набор доступов к маркетплейсу)",
    )
    # ----- Идентификация склада -----
    external_warehouse_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        comment=(
            "ID склада на стороне маркетплейса: Ozon warehouse_id, "
            "Wildberries id, Яндекс Маркет warehouseId"
        ),
    )
    name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="Название склада на маркетплейсе"
    )
    warehouse_type: Mapped[str | None] = mapped_column(
        String(32),
        comment=(
            "Тип/схема работы склада маркетплейса: FBS, rFBS, DBS, "
            "FBY, Express и т.п."
        ),
    )
    status: Mapped[str | None] = mapped_column(
        String(64), comment="Статус склада на маркетплейсе"
    )
    address: Mapped[str | None] = mapped_column(
        String(512), comment="Адрес склада на маркетплейсе"
    )
    # ----- Привязка к Битрикс24 -----
    warehouse_id: Mapped[int | None] = mapped_column(
        ForeignKey("warehouses.external_id"),
        comment="Склад отгрузки в Битрикс24",
    )
    assigned_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.external_id"),
        comment="Ответственный по умолчанию для склада (Bitrix)",
    )
    # ----- Состояние обмена -----
    is_active: Mapped[bool] = mapped_column(
        nullable=False,
        default=True,
        server_default=true(),
        comment="Склад участвует в обмене",
    )
    sync_cursors: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="Курсоры по потокам склада: {'stocks': ..., 'prices': ...}",
    )
    last_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Последняя попытка синхронизации"
    )
    last_success_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Последняя успешная синхронизация"
    )
    last_error: Mapped[str | None] = mapped_column(
        String(1024), comment="Текст последней ошибки обмена"
    )
    last_error_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Когда произошла последняя ошибка"
    )
    # ----- Связи -----
    account: Mapped["MarketplaceAccount"] = relationship(
        "MarketplaceAccount", back_populates="warehouses"
    )
    warehouse: Mapped["Warehouse | None"] = relationship("Warehouse")
    assigned_user: Mapped["User | None"] = relationship(
        "User", foreign_keys=[assigned_by_id]
    )

    # ----- Публичные методы -----
    @property
    def sync_cursor(self) -> str | None:
        """Курсор потока остатков склада."""
        if not self.sync_cursors:
            return None
        cursor = self.sync_cursors.get("stocks")
        return str(cursor) if cursor is not None else None

    @sync_cursor.setter
    def sync_cursor(self, value: str | None) -> None:
        """Обновляет курсор потока остатков склада."""
        if self.sync_cursors is None:
            self.sync_cursors = {}
        if value is None:
            self.sync_cursors.pop("stocks", None)
        else:
            self.sync_cursors["stocks"] = value

    def __repr__(self) -> str:
        """Строковое представление склада маркетплейса."""
        return (
            f"<MarketplaceWarehouse(name={self.name!r}, "
            f"external_warehouse_id={self.external_warehouse_id!r}, "
            f"warehouse_id={self.warehouse_id!r}, "
            f"is_active={self.is_active})>"
        )


class MarketplaceCategory(Base):
    """Узел дерева категорий маркетплейса.

    Модель хранит дерево в нормализованном виде, чтобы одна структура
    подходила всем маркетплейсам:

    * ``marketplace`` — ozon / wb / ym;
    * ``node_type`` + ``external_id`` — идентификатор узла на стороне
      маркетплейса. Для Ozon: ``CATEGORY`` — это
      ``description_category_id`` из ответа
      ``POST /v1/description-category/tree``, ``TYPE`` — ``type_id``;
    * ``name`` — ``category_name`` / ``type_name`` Ozon;
    * ``parent_id`` — вложенность дерева (``children`` у Ozon);
    * ``disabled`` — признак запрета создания товара в узле;
    * ``payload`` — исходные поля узла для провайдер-специфичных данных,
      которые появятся у Wildberries и Яндекс Маркета.

    Уникальность:

    * категория — ``маркетплейс + язык + внешний ID`` (узел
      ``description_category_id`` уникален в дереве);
    * тип товара — ``маркетплейс + язык + родитель + внешний ID``:
      один и тот же ``type_id`` Ozon может встречаться в нескольких
      категориях, поэтому тип идентифицируется парой
      «категория + тип».
    """

    __tablename__ = "marketplace_categories"
    __table_args__ = (
        Index(
            "uq_marketplace_categories_mp_lang_category_ext",
            "marketplace",
            "language",
            "external_id",
            unique=True,
            postgresql_where=text("node_type = 'category'"),
        ),
        Index(
            "uq_marketplace_categories_mp_lang_type_parent_ext",
            "marketplace",
            "language",
            "parent_id",
            "external_id",
            unique=True,
            postgresql_where=text("node_type = 'type'"),
        ),
        Index(
            "ix_marketplace_categories_mp_lang_parent",
            "marketplace",
            "language",
            "parent_id",
        ),
        Index(
            "ix_marketplace_categories_mp_lang_name",
            "marketplace",
            "language",
            "name",
        ),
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
    language: Mapped[str] = mapped_column(
        String(8),
        nullable=False,
        default="RU",
        server_default=text("'RU'"),
        comment="Язык названия узла: Ozon RU / EN / TR / ZH_HANS и т.д.",
    )
    node_type: Mapped[MarketplaceCategoryNodeTypeEnum] = mapped_column(
        postgresql.ENUM(
            MarketplaceCategoryNodeTypeEnum,
            name="marketplace_category_node_type_enum",
            values_callable=lambda enum: [member.value for member in enum],
            create_type=False,
        ),
        nullable=False,
        comment="Тип узла: category (категория) или type (тип товара)",
    )
    external_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        comment=(
            "ID узла на стороне маркетплейса: Ozon "
            "description_category_id для category или type_id для type"
        ),
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("marketplace_categories.id", ondelete="CASCADE"),
        comment="Родительский узел дерева",
    )
    name: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        comment="Название узла: category_name / type_name",
    )
    disabled: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
        server_default=false(),
        comment="Узел отключён: создавать товары в нём нельзя",
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="Порядок узла среди siblings из ответа маркетплейса",
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="Исходный узел ответа маркетплейса без children",
    )
    parent: Mapped["MarketplaceCategory | None"] = relationship(
        "MarketplaceCategory",
        remote_side="MarketplaceCategory.id",
        back_populates="children",
    )
    children: Mapped[list["MarketplaceCategory"]] = relationship(
        "MarketplaceCategory",
        back_populates="parent",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        """Строковое представление узла категории."""
        return (
            f"<MarketplaceCategory(marketplace={self.marketplace}, "
            f"language={self.language}, node_type={self.node_type}, "
            f"external_id={self.external_id}, name={self.name!r}, "
            f"disabled={self.disabled})>"
        )


class MarketProduct(Base):
    """Карточка товара маркетплейса в разрезе кабинета.

    Одна запись — товар (листинг/оффер) конкретного маркетплейса в
    конкретном кабинете ``MarketplaceAccount``. Общие поля сведены к
    единой структуре для Ozon, Wildberries и Яндекс Маркета:

    * ``offer_id`` — артикул продавца: Ozon ``offer_id``,
      Wildberries ``vendorCode``, Яндекс Маркет ``offerId``;
    * ``marketplace_product_id`` — ID карточки/листинга площадки:
      Ozon ``product_id``, Wildberries ``nmID``, Яндекс Маркет
      ``mapping.marketSku``;
    * ``marketplace_sku`` — основной SKU площадки;
    * ``group_id`` — группа вариантов: WB ``imtID``, Ozon
      ``model_info.model_id``, Яндекс Маркет ``groupId``;
    * ``market_category_id`` / ``market_type_id`` — ссылки на узлы
      дерева ``MarketplaceCategory`` (категория и тип товара);
    * ``attributes`` / ``images`` / ``videos`` / ``payload`` — JSONB:
      характеристики и медиа в нормализованном виде плюс исходный
      ответ площадки для провайдер-специфичных полей;
    * габариты и вес приведены к каноническим единицам (см, кг).

    Цены и остатки в карточке не хранятся — для них предназначены
    отдельные модели (частые изменения и история).
    """

    __tablename__ = "market_products"
    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "offer_id",
            name="uq_market_products_account_offer",
        ),
        Index(
            "uq_market_products_account_mp_id",
            "account_id",
            "marketplace_product_id",
            unique=True,
            postgresql_where=text("marketplace_product_id IS NOT NULL"),
        ),
        Index(
            "ix_market_products_mp_account",
            "marketplace",
            "account_id",
        ),
        Index(
            "ix_market_products_mp_category",
            "marketplace",
            "market_category_id",
        ),
        Index(
            "ix_market_products_mp_type",
            "marketplace",
            "market_type_id",
        ),
        Index(
            "ix_market_products_mp_archived",
            "marketplace",
            "is_archived",
        ),
        Index(
            "ix_market_products_mp_status_group",
            "marketplace",
            "status_group",
        ),
    )
    # ----- Принадлежность -----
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
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("marketplace_accounts.id", ondelete="CASCADE"),
        nullable=False,
        comment="Кабинет (набор доступов) маркетплейса",
    )
    market_category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("marketplace_categories.id", ondelete="SET NULL"),
        comment="Категория товара в дереве маркетплейса",
    )
    market_type_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("marketplace_categories.id", ondelete="SET NULL"),
        comment="Тип товара в дереве маркетплейса (для Ozon — type)",
    )
    # ----- Идентификаторы -----
    offer_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment=(
            "Артикул продавца: Ozon offer_id, WB vendorCode, "
            "Яндекс Маркет offerId"
        ),
    )
    marketplace_product_id: Mapped[str | None] = mapped_column(
        String(128),
        comment=(
            "ID карточки/листинга на площадке: Ozon product_id, "
            "WB nmID, Яндекс Маркет mapping.marketSku"
        ),
    )
    marketplace_sku: Mapped[str | None] = mapped_column(
        String(128),
        comment="Основной SKU площадки: Ozon sku, Яндекс Маркет shopSku",
    )
    group_id: Mapped[str | None] = mapped_column(
        String(128),
        comment=(
            "Группа вариантов: WB imtID, Ozon model_info.model_id, "
            "Яндекс Маркет groupId"
        ),
    )
    vendor_code: Mapped[str | None] = mapped_column(
        String(255),
        comment="Артикул производителя (Яндекс Маркет vendorCode)",
    )
    # ----- Контент -----
    name: Mapped[str] = mapped_column(
        String(512), nullable=False, comment="Название карточки товара"
    )
    description: Mapped[str | None] = mapped_column(
        Text, comment="Описание товара"
    )
    brand: Mapped[str | None] = mapped_column(
        String(255), comment="Бренд/производитель"
    )
    primary_image_url: Mapped[str | None] = mapped_column(
        String(1024), comment="URL главного изображения"
    )
    images: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
        comment="Список URL изображений в порядке площадки",
    )
    videos: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
        comment="Список URL видео",
    )
    attributes: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
        comment="Характеристики товара (нормализованный список)",
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="Сырой ответ площадки по товару",
    )
    # ----- Габариты и вес в канонических единицах (см / кг) -----
    length_cm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), comment="Длина упаковки, см"
    )
    width_cm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), comment="Ширина упаковки, см"
    )
    height_cm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), comment="Высота упаковки, см"
    )
    weight_kg: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 3), comment="Вес с упаковкой, кг"
    )
    box_count: Mapped[int | None] = mapped_column(
        Integer, comment="Количество коробок (Яндекс Маркет boxCount)"
    )
    # ----- Флаги и статусы -----
    is_archived: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
        server_default=false(),
        comment="Товар в архиве на площадке",
    )
    is_active: Mapped[bool] = mapped_column(
        nullable=False,
        default=True,
        server_default=true(),
        comment="Товар присутствует в последней синхронизации",
    )
    status: Mapped[str | None] = mapped_column(
        String(64),
        comment=(
            "Технический статус карточки на площадке " "(Ozon statuses.status)"
        ),
    )
    status_group: Mapped[MarketProductStatusEnum] = mapped_column(
        postgresql.ENUM(
            MarketProductStatusEnum,
            name="market_product_status_enum",
            values_callable=lambda enum: [member.value for member in enum],
            create_type=False,
        ),
        nullable=False,
        default=MarketProductStatusEnum.READY_FOR_SALE,
        server_default=text("'ready_for_sale'::market_product_status_enum"),
        comment=(
            "Основной статус в кабинете: в продаже, готовы к продаже, "
            "сняты с продажи, архив"
        ),
    )
    status_substatus: Mapped[MarketProductSubstatusEnum | None] = (
        mapped_column(
            postgresql.ENUM(
                MarketProductSubstatusEnum,
                name="market_product_substatus_enum",
                values_callable=lambda enum: [member.value for member in enum],
                create_type=False,
            ),
            comment=(
                "Подстатус карточки: ошибки или на доработку "
                "(по ошибкам валидации Ozon)"
            ),
        )
    )
    status_name: Mapped[str | None] = mapped_column(
        String(255),
        comment="Название статуса от площадки (Ozon statuses.status_name)",
    )
    status_description: Mapped[str | None] = mapped_column(
        Text,
        comment=(
            "Описание статуса от площадки "
            "(Ozon statuses.status_description)"
        ),
    )
    status_tooltip: Mapped[str | None] = mapped_column(
        Text,
        comment="Подсказка к статусу (Ozon statuses.status_tooltip)",
    )
    status_failed: Mapped[str | None] = mapped_column(
        String(128),
        comment="Статус, в котором возникла ошибка (Ozon status_failed)",
    )
    moderate_status: Mapped[str | None] = mapped_column(
        String(64),
        comment="Статус модерации (Ozon statuses.moderate_status)",
    )
    validation_status: Mapped[str | None] = mapped_column(
        String(64),
        comment="Статус валидации (Ozon statuses.validation_status)",
    )
    status_is_created: Mapped[bool | None] = mapped_column(
        Boolean,
        comment="Карточка создана корректно (Ozon statuses.is_created)",
    )
    status_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Время изменения статуса на площадке",
    )
    is_autoarchived: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
        comment="Товар архивирован автоматически",
    )
    errors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
        comment="Ошибки и замечания карточки от площадки",
    )
    availabilities: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
        comment="Доступность товара по SKU и схемам работы",
    )
    availability_reasons: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
        comment="Причины скрытия/недоступности товара (тексты)",
    )
    has_price: Mapped[bool | None] = mapped_column(
        Boolean,
        comment="У товара установлена цена (visibility_details)",
    )
    has_stock: Mapped[bool | None] = mapped_column(
        Boolean,
        comment="У товара есть остаток (visibility_details)",
    )
    requires_marking: Mapped[bool | None] = mapped_column(
        comment="Требуется маркировка (WB needKiz, YM markingDeclared)"
    )
    is_adult: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
        server_default=false(),
        comment="Товар 18+",
    )
    # ----- Синхронизация -----
    source_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Дата изменения карточки на площадке",
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Когда карточка последний раз синхронизирована",
    )
    last_sync_error: Mapped[str | None] = mapped_column(
        String(1024), comment="Ошибка последней синхронизации карточки"
    )
    # ----- Связи -----
    account: Mapped["MarketplaceAccount"] = relationship(
        "MarketplaceAccount", back_populates="products"
    )
    category: Mapped["MarketplaceCategory | None"] = relationship(
        "MarketplaceCategory",
        foreign_keys=[market_category_id],
    )
    product_type: Mapped["MarketplaceCategory | None"] = relationship(
        "MarketplaceCategory",
        foreign_keys=[market_type_id],
    )
    variants: Mapped[list["MarketProductVariant"]] = relationship(
        "MarketProductVariant",
        back_populates="product",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    @property
    def status_display(self) -> str:
        """Человекочитаемый основной статус товара."""
        value = self.status_group
        if isinstance(value, MarketProductStatusEnum):
            value = value.value
        return MarketProductStatusEnum.get_display_name(
            str(value or "ready_for_sale")
        )

    @property
    def substatus_display(self) -> str:
        """Человекочитаемый подстатус товара."""
        value = self.status_substatus
        if value is None:
            return ""
        if isinstance(value, MarketProductSubstatusEnum):
            value = value.value
        return MarketProductSubstatusEnum.get_display_name(str(value))

    @property
    def errors_summary(self) -> str:
        """Краткий текст ошибок и замечаний карточки."""
        messages: list[str] = []
        for error in self.errors or []:
            if not isinstance(error, dict):
                continue
            texts = error.get("texts")
            message = ""
            if isinstance(texts, dict):
                message = str(
                    texts.get("description")
                    or texts.get("short_description")
                    or texts.get("message")
                    or ""
                ).strip()
                attribute_name = str(texts.get("attribute_name") or "").strip()
                if (
                    attribute_name
                    and message
                    and attribute_name not in message
                ):
                    message = f"{attribute_name}: {message}"
            if not message:
                message = str(error.get("message") or "").strip()
            if message and message not in messages:
                messages.append(message)
        return "; ".join(messages)

    @property
    def availability_summary(self) -> str:
        """Краткий текст причин скрытия/недоступности товара."""
        return "; ".join(
            str(reason).strip()
            for reason in self.availability_reasons or []
            if str(reason).strip()
        )

    def __repr__(self) -> str:
        """Строковое представление карточки товара."""
        return (
            f"<MarketProduct(marketplace={self.marketplace}, "
            f"offer_id={self.offer_id!r}, "
            f"marketplace_product_id={self.marketplace_product_id!r}, "
            f"name={self.name!r}, is_archived={self.is_archived})>"
        )


class MarketProductVariant(Base):
    """Вариант/SKU карточки товара маркетплейса.

    Нужен в первую очередь для Wildberries, где одна карточка ``nmID``
    содержит несколько размеров ``chrtID`` со своими штрихкодами
    ``skus[]``; для Ozon хранит SKU/штрихкоды товара, для Яндекс
    Маркета — shopSku/офферы вариантов.
    """

    __tablename__ = "market_product_variants"
    __table_args__ = (
        Index("ix_market_product_variants_product", "product_id"),
        Index(
            "uq_market_product_variants_product_ext",
            "product_id",
            "external_variant_id",
            unique=True,
            postgresql_where=text("external_variant_id IS NOT NULL"),
        ),
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("market_products.id", ondelete="CASCADE"),
        nullable=False,
        comment="Карточка товара",
    )
    external_variant_id: Mapped[str | None] = mapped_column(
        String(128),
        comment=(
            "ID варианта на площадке: WB chrtID, Ozon SKU, "
            "Яндекс Маркет shopSku"
        ),
    )
    marketplace_sku: Mapped[str | None] = mapped_column(
        String(128), comment="SKU варианта на площадке"
    )
    seller_sku: Mapped[str | None] = mapped_column(
        String(255),
        comment="Артикул продавца для варианта, если отличается",
    )
    tech_size: Mapped[str | None] = mapped_column(
        String(64), comment="Технический размер (WB techSize)"
    )
    size_name: Mapped[str | None] = mapped_column(
        String(64), comment="Отображаемый размер (WB wbSize)"
    )
    barcodes: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
        comment=(
            "Штрихкоды/SKU варианта: WB skus[], Ozon barcodes, " "YM barcodes"
        ),
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="Порядок варианта в карточке",
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
        comment="Исходные данные варианта от площадки",
    )
    product: Mapped["MarketProduct"] = relationship(
        "MarketProduct", back_populates="variants"
    )

    def __repr__(self) -> str:
        """Строковое представление варианта."""
        return (
            f"<MarketProductVariant(external_variant_id="
            f"{self.external_variant_id!r}, "
            f"marketplace_sku={self.marketplace_sku!r}, "
            f"tech_size={self.tech_size!r})>"
        )


# class MarketplaceOrder(Base):
#     """Заказ, выгруженный из маркетплейса."""

#     __tablename__ = "marketplace_orders"
#     __table_args__ = (
#         UniqueConstraint(
#             "account_id",
#             "external_order_id",
#             name="uq_marketplace_order_account_external",
#         ),
#     )

#     marketplace: Mapped[str] = mapped_column(String(32))
#     account_id: Mapped[uuid.UUID] = mapped_column(
#         ForeignKey("marketplace_accounts.id"), index=True
#     )
#     external_order_id: Mapped[str] = mapped_column(String(255))
#     status: Mapped[str] = mapped_column(String(64))
#     total: Mapped[float] = mapped_column(default=0.0)
#     buyer_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
#     raw_payload: Mapped[dict[str, Any]] = mapped_column(
#         JSONB, default=dict
#     )
#     sync_status: Mapped[str] = mapped_column(
#         String(32), default=MarketplaceSyncStatusEnum.NEW.value
#     )
#     deal_id: Mapped[int | None] = mapped_column(
#         ForeignKey("deals.external_id"), index=True
#     )
#     last_error: Mapped[str | None] = mapped_column(String(1024))
#     synced_at: Mapped[datetime | None] = mapped_column()

#     account: Mapped["MarketplaceAccount"] = relationship(
#         "MarketplaceAccount", back_populates="orders"
#     )
#     items: Mapped[list["MarketplaceOrderItem"]] = relationship(
#         "MarketplaceOrderItem",
#         back_populates="order",
#         cascade="all, delete-orphan",
#         lazy="selectin",
#     )


# class MarketplaceOrderItem(Base):
#     """Товарная позиция заказа маркетплейса."""

#     __tablename__ = "marketplace_order_items"

#     order_id: Mapped[uuid.UUID] = mapped_column(
#         ForeignKey("marketplace_orders.id"), index=True
#     )
#     sku: Mapped[str] = mapped_column(String(255))
#     title: Mapped[str | None] = mapped_column(String(512))
#     quantity: Mapped[float] = mapped_column(default=1.0)
#     price: Mapped[float] = mapped_column(default=0.0)
#     product_id: Mapped[int | None] = mapped_column()

#     order: Mapped["MarketplaceOrder"] = relationship(
#         "MarketplaceOrder", back_populates="items"
#     )


# class MarketplaceSyncRun(Base):
#     """Запуск синхронизации заказов маркетплейса."""

#     __tablename__ = "marketplace_sync_runs"

#     marketplace: Mapped[str | None] = mapped_column(String(32))
#     account_id: Mapped[uuid.UUID | None] = mapped_column(
#         ForeignKey("marketplace_accounts.id")
#     )
#     status: Mapped[str] = mapped_column(String(32), default="running")
#     started_at: Mapped[datetime] = mapped_column()
#     finished_at: Mapped[datetime | None] = mapped_column()
#     orders_processed: Mapped[int] = mapped_column(default=0)
#     orders_created: Mapped[int] = mapped_column(default=0)
#     orders_updated: Mapped[int] = mapped_column(default=0)
#     orders_with_error: Mapped[int] = mapped_column(default=0)
#     error: Mapped[str | None] = mapped_column(String(2048))
