from enum import Enum, IntEnum, StrEnum
from typing import Any

from sqlalchemy import Integer, TypeDecorator
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.types import TypeEngine


class StageSemanticEnum(StrEnum):
    """
    Статусы стадии сделки:
    P - В работе(processing)
    S - Успешная(success)
    F - Провал(failed)
    """

    PROSPECTIVE = "P"
    SUCCESS = "S"
    FAIL = "F"

    @classmethod
    def get_display_name(cls, value: str) -> str:
        """Get display name by value"""
        display_name_map: dict[str, str] = {
            "P": "В работе",
            "S": "Успех",
            "F": "Провал",
        }
        return display_name_map.get(value, "Неизвестно")


# class TypePaymentEnum(IntEnum):
#    """
#    Типы оплат:
#    377 - Предоплата
#    379 - Отсрочка
#    381 - Частичная
#    0 - Не определено
#    """

#    PREPAYMENT = 377
#    POSTPONEMENT = 379
#    PARTPAYMENT = 381
#    NOT_DEFINE = 0


class DualTypePaymentEnum(Enum):
    """
    Типы оплат:
    deal: invoice:
    377: 493 - Предоплата
    379: 495 - Отсрочка
    381: 497 - Частичная
    0 - Не определено
    """

    PREPAYMENT = (377, 493)
    POSTPONEMENT = (379, 495)
    PARTPAYMENT = (381, 497)
    NOT_DEFINE = (0, 0)

    @property
    def deal_value(self) -> int:
        return self.value[0]

    @property
    def invoice_value(self) -> int:
        return self.value[1]

    @classmethod
    def _missing_(cls, value: object) -> "DualTypePaymentEnum":
        if isinstance(value, int):
            for item in cls:
                if value == item.deal_value or value == item.invoice_value:
                    return item
        return cls.NOT_DEFINE

    @classmethod
    def get_display_name(cls, value: "DualTypePaymentEnum") -> str:
        """Get display name by value"""
        display_name_map: dict[DualTypePaymentEnum, str] = {
            DualTypePaymentEnum.PREPAYMENT: "Предоплата",
            DualTypePaymentEnum.POSTPONEMENT: "Отсрочка",
            DualTypePaymentEnum.PARTPAYMENT: "Частичная",
            DualTypePaymentEnum.NOT_DEFINE: "Не определено",
        }
        return display_name_map.get(value, "Неизвестно")


class DualTypePayment(
    TypeDecorator[DualTypePaymentEnum | None]  # type: ignore[misc]
):
    """Кастомный тип для сохранения разных значений перечисления"""

    impl = Integer  # Базовый тип в базе данных
    cache_ok = True

    def __init__(self, value_type: str, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.value_type = value_type  # 'deals' или 'invoices'

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        """Определяем физический тип данных для разных СУБД"""
        return dialect.type_descriptor(Integer())

    def process_bind_param(
        self, value: DualTypePaymentEnum | None, dialect: Dialect
    ) -> int | None:
        """Преобразует значение Python в значение базы данных"""
        if value is None:
            return None
        if self.value_type == "deals":
            return value.deal_value
        return value.invoice_value

    def process_result_value(
        self, value: int | None, dialect: Dialect
    ) -> DualTypePaymentEnum | None:
        """Преобразует значение базы данных в значение Python"""
        if value is None:
            return None

        # Ищем подходящий элемент перечисления
        for item in DualTypePaymentEnum:
            if self.value_type == "deals" and item.deal_value == value:
                return item
            if self.value_type == "invoices" and item.invoice_value == value:
                return item
        return DualTypePaymentEnum.NOT_DEFINE


# class TypeShipmentEnum(IntEnum):
#    """
#    Типы отгрузки:
#    515 - Самовывоз
#    517 - Доставка курьером
#    519 - Отправка ТК
#    0 - Не определено
#    """

#    PICKUP = 515
#    DELIVERY_COURIER = 517
#    TRANSPORT_COMPANY = 519
#    NOT_DEFINE = 0


class DualTypeShipmentEnum(Enum):
    """
    Типы отгрузки:
    deal: invoice:
    515: 543 - Самовывоз
    517: 545 - Доставка курьером
    519: 547 - Отправка ТК
    0 - Не определено
    """

    PICKUP = (515, 543)
    DELIVERY_COURIER = (517, 545)
    TRANSPORT_COMPANY = (519, 547)
    NOT_DEFINE = (0, 0)

    @property
    def deal_value(self) -> int:
        return self.value[0]

    @property
    def invoice_value(self) -> int:
        return self.value[1]

    @classmethod
    def _missing_(cls, value: object) -> "DualTypeShipmentEnum":
        if isinstance(value, int):
            for item in cls:
                if value == item.deal_value or value == item.invoice_value:
                    return item
        return cls.NOT_DEFINE

    @classmethod
    def get_display_name(cls, value: "DualTypeShipmentEnum") -> str:
        """Get display name by value"""
        display_name_map: dict[DualTypeShipmentEnum, str] = {
            DualTypeShipmentEnum.PICKUP: "Самовывоз",
            DualTypeShipmentEnum.DELIVERY_COURIER: "Доставка курьером",
            DualTypeShipmentEnum.TRANSPORT_COMPANY: "Отправка ТК",
            DualTypeShipmentEnum.NOT_DEFINE: "Не определено",
        }
        return display_name_map.get(value, "Неизвестно")


class DualTypeShipment(
    TypeDecorator[DualTypeShipmentEnum | None]  # type: ignore[misc]
):
    """Кастомный тип для сохранения разных значений перечисления"""

    impl = Integer  # Базовый тип в базе данных
    cache_ok = True

    def __init__(self, value_type: str, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.value_type = value_type  # 'deals' или 'invoices'

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        """Определяем физический тип данных для разных СУБД"""
        return dialect.type_descriptor(Integer())

    def process_bind_param(
        self, value: DualTypeShipmentEnum | None, dialect: Dialect
    ) -> int | None:
        """Преобразует значение Python в значение базы данных"""
        if value is None:
            return None
        if self.value_type == "deals":
            return value.deal_value
        return value.invoice_value

    def process_result_value(
        self, value: int | None, dialect: Dialect
    ) -> DualTypeShipmentEnum | None:
        """Преобразует значение базы данных в значение Python"""
        if value is None:
            return None

        # Ищем подходящий элемент перечисления
        for item in DualTypeShipmentEnum:
            if self.value_type == "deals" and item.deal_value == value:
                return item
            if self.value_type == "invoices" and item.invoice_value == value:
                return item
        return DualTypeShipmentEnum.NOT_DEFINE


class ProcessingStatusEnum(IntEnum):
    """
    Статусы обработки:
    781 - ОК
    783 - Риск просрочки
    785 - Просрочен
    0 - Не определено
    """

    OK = 781
    AT_RISK = 783
    OVERDUE = 785
    NOT_DEFINE = 0

    @classmethod
    def get_display_name(cls, value: int) -> str:
        """Get display name by value"""
        display_name_map: dict[int, str] = {
            781: "ОК",
            783: "Риск просрочки",
            785: "Просрочен",
            0: "Не определено",
        }
        return display_name_map.get(value, "Неизвестно")


class MethodPaymentEnum(IntEnum):
    """
    форма оплаты:
    489 - Безнал
    491 - Наличные
    493 - Зачёт
    0 - Не определено
    """

    CASH = 489
    CASHLESS = 491
    SETTLEMENT = 493
    NOT_DEFINE = 0


class PaymentTermEnum(IntEnum):
    """
    тип оплаты:
    493 - Предоплата
    495 - Отсрочка
    497 - Частичная
    0 - Не определено
    """

    ADVANCE = 493
    DEFERRED = 495
    PARTIAL = 497
    NOT_DEFINE = 0


# class ShippingMethodEnum(IntEnum):
#    """
#    Способ физической передачи товара покупателю
#    543 - Самовывоз
#    545 - Доставка курьером
#    547 - Отправка ТК
#    """
#    PICKUP = 543
#    COURIER = 545
#    TRANSPORT_COMPANY = 547
#    NOT_DEFINE = 0


class MarketplaceEnum(StrEnum):
    """Маркетплейсы, из которых загружаются заказы."""

    OZON = "ozon"
    WILDBERRIES = "wb"
    YANDEX_MARKET = "ym"

    @classmethod
    def get_display_name(cls, value: str) -> str:
        """Возвращает человекочитаемое название маркетплейса."""
        display_name_map: dict[str, str] = {
            "ozon": "Ozon",
            "wb": "Wildberries",
            "ym": "Яндекс Маркет",
        }
        return display_name_map.get(value, "Неизвестно")


class MarketplaceCategoryNodeTypeEnum(StrEnum):
    """Тип узла дерева категорий маркетплейса.

    ``CATEGORY`` — категория или подкатегория (у Ozon
    ``description_category_id`` / ``category_name``);
    ``TYPE`` — тип товара / лист дерева (у Ozon ``type_id`` /
    ``type_name``).
    """

    CATEGORY = "category"
    TYPE = "type"

    @classmethod
    def get_display_name(cls, value: str) -> str:
        """Возвращает человекочитаемое название типа узла."""
        display_name_map: dict[str, str] = {
            "category": "Категория",
            "type": "Тип товара",
        }
        return display_name_map.get(value, "Неизвестно")


class MarketProductStatusEnum(StrEnum):
    """Основной статус карточки товара в кабинете маркетплейса.

    Соответствует четырём вкладкам кабинета Ozon: «В продаже»,
    «Готовы к продаже», «Сняты с продажи», «Архив». Ошибки и замечания
    выносятся в отдельный подстатус MarketProductSubstatusEnum.
    """

    IN_SALE = "in_sale"
    READY_FOR_SALE = "ready_for_sale"
    REMOVED_FROM_SALE = "removed_from_sale"
    ARCHIVED = "archived"

    @classmethod
    def get_display_name(cls, value: str) -> str:
        """Возвращает человекочитаемый основной статус товара."""
        display_name_map: dict[str, str] = {
            "in_sale": "В продаже",
            "ready_for_sale": "Готовы к продаже",
            "removed_from_sale": "Сняты с продажи",
            "archived": "Архив",
        }
        return display_name_map.get(value, "Неизвестно")


class MarketProductSubstatusEnum(StrEnum):
    """Подстатус карточки товара (ошибки и замечания площадки)."""

    ERRORS = "errors"
    NEEDS_REVISION = "needs_revision"

    @classmethod
    def get_display_name(cls, value: str) -> str:
        """Возвращает человекочитаемый подстатус товара."""
        display_name_map: dict[str, str] = {
            "errors": "Ошибки",
            "needs_revision": "На доработку",
        }
        return display_name_map.get(value, "Неизвестно")


class MarketplaceSyncStatusEnum(StrEnum):
    """Статусы синхронизации заказа маркетплейса со сделкой."""

    NEW = "new"
    DEAL_CREATED = "deal_created"
    DEAL_UPDATED = "deal_updated"
    ERROR = "error"
    IGNORED = "ignored"


class MarketplacePurposeEnum(StrEnum):
    """Назначение набора доступов к маркетплейсу.
    Один кабинет продавца может требовать несколько наборов доступов,
    поэтому кабинет в БД — это пара «кабинет + назначение»:
    * Wildberries выдаёт отдельные токены на категории методов
      (Маркетплейс, Контент, Аналитика, Финансы и т.д.);
    * Ozon держит Seller API и Performance API на разных хостах с разной
      авторизацией;
    * Яндекс Маркет ограничивает методы уровнем кампании или бизнеса.
    """

    ORDERS = "orders"  # Заказы и сделки (основной поток)
    CONTENT = "content"  # Карточки товаров
    PRICES = "prices"  # Цены и остатки
    ANALYTICS = "analytics"  # Отчёты и аналитика
    FINANCE = "finance"  # Финансовые отчёты и баланс
    ADVERTISING = "advertising"  # Реклама (Ozon Performance, WB)

    @classmethod
    def get_display_name(cls, value: str) -> str:
        """Возвращает человекочитаемое название назначения."""
        display_name_map: dict[str, str] = {
            "orders": "Заказы",
            "content": "Карточки товаров",
            "prices": "Цены и остатки",
            "analytics": "Аналитика",
            "finance": "Финансы",
            "advertising": "Реклама",
        }
        return display_name_map.get(value, "Неизвестно")


class MarketplaceAuthTypeEnum(StrEnum):
    """Способ авторизации в API маркетплейса.
    Определяет, какие секреты обязательны для набора доступов:
    * ``API_KEY — статический ключ: Ozon (Client-Id + Api-Key),
      Яндекс Маркет (заголовок Api-Key), Wildberries (JWT в заголовке
      Authorization);
    * ``OAUTH_TOKEN — готовый Bearer-токен приложения (Ozon OAuth,
      устаревший OAuth Яндекса), требует обновления по refresh_token;
    * ``OAUTH_CLIENT_CREDENTIALS — Ozon Performance API: client_id +
      client_secret, access_token живёт 30 минут и получается заново.
    """

    API_KEY = "api_key"
    OAUTH_TOKEN = "oauth_token"
    OAUTH_CLIENT_CREDENTIALS = "oauth_client_credentials"

    @classmethod
    def get_display_name(cls, value: str) -> str:
        """Возвращает человекочитаемое название способа авторизации."""
        display_name_map: dict[str, str] = {
            "api_key": "API-ключ",
            "oauth_token": "OAuth-токен",
            "oauth_client_credentials": "OAuth client_credentials",
        }
        return display_name_map.get(value, "Неизвестно")


class MarketplaceEnvironmentEnum(StrEnum):
    """Контур маркетплейса, к которому относится набор доступов.
    У Wildberries есть песочница с отдельными токенами и хостами, у Ozon
    песочницы нет. Контур нужен, чтобы тестовые токены никогда не попали
    в продовый обмен заказами.
    """

    PRODUCTION = "production"
    SANDBOX = "sandbox"

    @classmethod
    def get_display_name(cls, value: str) -> str:
        """Возвращает человекочитаемое название контура."""
        display_name_map: dict[str, str] = {
            "production": "Продуктивный",
            "sandbox": "Песочница",
        }
        return display_name_map.get(value, "Неизвестно")
