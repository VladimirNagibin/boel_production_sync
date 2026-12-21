from typing import Type

from sqladmin import Admin
from sqlalchemy import String, cast, or_, select
from wtforms import Form

# from .mixins import AdminListAndDetailMixin
from models.communications import (  # noqa: F401
    CommunicationChannel,
    CommunicationChannelType,
)
from models.contact_models import Contact  # noqa: F401
from models.deal_documents import Billing, Contract  # noqa: F401
from models.deal_models import AdditionalInfo  # noqa: F401
from models.delivery_note_models import DeliveryNote  # noqa: F401
from models.invoice_models import Invoice  # noqa: F401
from models.lead_models import Lead  # noqa: F401
from models.marketplace_models import (  # noqa: F401
    MarketplaceAccount,
    MarketplaceCategory,
    MarketplaceWarehouse,
    MarketProduct,
    MarketProductVariant,
)
from models.numbering import NumberingRule  # noqa: F401
from models.onec_models import (  # noqa: F401
    OneCGroup,
    OneCProduct,
    OneCProductMarketplaceLink,
)
from models.price_permission_models import (  # noqa: F401
    InvoiceBusy,
    PricePermission,
)
from models.references import (  # noqa: F401
    AdditionalResponsible,
    Category,
    ContactType,
    CreationSource,
    Currency,
    DealFailureReason,
    DealStage,
    DealType,
    DefectType,
    Department,
    Emploees,
    Industry,
    InvoiceStage,
    LeadStatus,
    MainActivity,
    ShippingCompany,
    Source,
    Warehouse,
)
from models.timeline_comment_models import TimelineComment
from models.user_models import Manager, User  # noqa: F401

from .base_admin import BaseAdmin
from .company_admin_model import CompanyAdmin
from .contact_admin_model import ContactAdmin
from .deal_admin_model import DealAdmin
from .deal_export_admin import DealExportAdmin
from .invoice_admin_model import InvoiceAdmin
from .marketplace_category_admin import MarketplaceCategorySyncAdmin
from .marketplace_product_admin import MarketProductSyncAdmin

# from wtforms import Form, StringField
# from wtforms.validators import Optional
# from sqlalchemy.ext.asyncio import AsyncSession
# from db.postgres import get_session


# Справочники
class DepartmentAdmin(BaseAdmin, model=Department):  # type: ignore[call-arg]
    name = "Отдел"
    name_plural = "Отделы"
    category = "Справочники"
    column_list = [  # Поля в списке
        "external_id",
        "name",
    ]
    column_labels = {  # Надписи полей в списке
        "external_id": "Внешний код",
        "name": "Название",
    }
    column_default_sort = [("external_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "external_id",
        "name",
    ]
    column_details_list = ["name", "id", "created_at"]  #
    icon = "fa-solid fa-tags"


class SourceAdmin(BaseAdmin, model=Source):  # type: ignore[call-arg]
    name = "Источник"
    name_plural = "Источники"
    category = "Источники"
    column_list = [  # Поля в списке
        "external_id",
        "name",
    ]
    column_labels = {  # Надписи полей в списке
        "external_id": "Внешний код",
        "name": "Название",
    }
    column_default_sort = [("external_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "external_id",
        "name",
    ]
    column_details_list = ["name", "id", "created_at"]  #
    icon = "fa-solid fa-chart-line"


class CreationSourceAdmin(
    BaseAdmin, model=CreationSource
):  # type: ignore[call-arg]
    name = "Сводные источники"
    name_plural = "Сводные источники"
    category = "Источники"
    column_list = [  # Поля в списке
        "external_id",
        "name",
        "ext_alt_id",
    ]
    column_labels = {  # Надписи полей в списке
        "external_id": "Внешний код",
        "name": "Название",
        "ext_alt_id": "id для связи со счётом",
    }
    column_default_sort = [("external_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "external_id",
        "name",
        "ext_alt_id",
    ]
    column_details_list = ["name", "id", "created_at"]  #
    icon = "fa-solid fa-arrow-right-arrow-left"


class DealTypeAdmin(BaseAdmin, model=DealType):  # type: ignore[call-arg]
    name = "Тип сделки"
    name_plural = "Типы сделок"
    category = "Источники"
    column_list = [  # Поля в списке
        "external_id",
        "name",
    ]
    column_labels = {  # Надписи полей в списке
        "external_id": "Внешний код",
        "name": "Название",
    }
    column_default_sort = [("external_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "external_id",
        "name",
    ]
    column_details_list = ["name", "id", "created_at"]  #
    icon = "fa-solid fa-tags"


class CategoryAdmin(BaseAdmin, model=Category):  # type: ignore[call-arg]
    name = "Воронка"
    name_plural = "Воронки"
    category = "Справочники"

    column_list = [  # Поля в списке
        "external_id",
        "name",
        # "ext_alt_id",
    ]
    column_labels = {  # Надписи полей в списке # type: ignore
        "external_id": "Внешний код",
        "name": "Название",
        # "ext_alt_id": "Дополнительный код",
    }
    column_default_sort = [  # Сортировка по умолчанию # type: ignore
        ("external_id", True)
    ]
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "external_id",
        "name",
        # "ext_alt_id",
    ]
    column_details_list = [
        "id",
        "name",
        "external_id",
        # "ext_alt_id",
        "created_at",
    ]
    icon = "fa-solid fa-box"
    # _is_base_class = False


class PricePermissionAdmin(
    BaseAdmin, model=PricePermission
):  # type: ignore[call-arg]
    name = "Разрешение цен"
    name_plural = "Разрешения цен"
    category = "Справочники"
    column_list = [  # Поля в списке
        "id_company",
        "id_product",
        "price",
        "id_deal",
        "id_firm",
        "payment_type",
        "payment_term",
    ]
    column_labels = {  # Надписи полей в списке
        "id_company": "Компания",
        "id_product": "Товар",
        "price": "Цена",
        "id_deal": "Сделка",
        "id_firm": "Фирма отгрузки",
        "payment_type": "Тип оплаты",
        "payment_term": "Срок оплаты",
    }
    column_default_sort = [("id_company", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "id_company",
        "id_product",
        "price",
        "id_deal",
        "id_firm",
        "payment_type",
        "payment_term",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "id_company",
        "id_product",
        "id_deal",
        "id_firm",
        "payment_type",
    ]
    form_columns = [  # Поля на форме
        "id_company",
        "id_product",
        "price",
        "id_deal",
        "id_firm",
        "payment_type",
        "payment_term",
    ]
    column_details_list = [  # Поля на детальной странице
        "id_company",
        "id_product",
        "price",
        "id_deal",
        "id_firm",
        "payment_type",
        "payment_term",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-circle-check"


class InvoiceBusyAdmin(BaseAdmin, model=InvoiceBusy):  # type: ignore[call-arg]
    name = "Занятость счёта"
    name_plural = "Занятость счетов"
    category = "Справочники"
    column_list = [  # Поля в списке
        "id_invoice",
        "busy",
        "created_at",
        "updated_at",
    ]
    column_labels = {  # Надписи полей в списке
        "id_invoice": "ID счёта",
        "busy": "Занят",
        "created_at": "Создано",
        "updated_at": "Обновлено",
    }
    column_default_sort = [("id_invoice", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "id_invoice",
        "busy",
        "created_at",
        "updated_at",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "id_invoice",
    ]
    form_columns = [  # Поля на форме
        "id_invoice",
        "busy",
    ]
    column_details_list = [  # Поля на детальной странице
        "id",
        "id_invoice",
        "busy",
        "created_at",
        "updated_at",
        "is_deleted_in_bitrix",
    ]
    icon = "fa-solid fa-lock"


class NumberingRuleAdmin(
    BaseAdmin, model=NumberingRule
):  # type: ignore[call-arg]
    name = "Нумерация документов"
    name_plural = "Нумерация документов"
    category = "Справочники"
    column_list = [  # Поля в списке
        "id_firm",
        "doc_type",
        "prefix",
        "length",
        "current_number",
        "created_at",
        "updated_at",
    ]
    column_labels = {  # Надписи полей в списке
        "id_firm": "Фирма отгрузки",
        "doc_type": "Тип документа",
        "prefix": "Префикс",
        "length": "Длина номера",
        "current_number": "Текущий номер",
        "created_at": "Создано",
        "updated_at": "Обновлено",
    }
    column_default_sort = [("id_firm", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "id_firm",
        "doc_type",
        "prefix",
        "length",
        "current_number",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "id_firm",
        "prefix",
    ]
    form_columns = [  # Поля на форме
        "id_firm",
        "doc_type",
        "prefix",
        "length",
        "current_number",
    ]
    column_details_list = [  # Поля на детальной странице
        "id",
        "id_firm",
        "doc_type",
        "prefix",
        "length",
        "current_number",
        "created_at",
        "updated_at",
        "is_deleted_in_bitrix",
    ]
    icon = "fa-solid fa-list-ol"


class ShippingCompanyAdmin(
    BaseAdmin, model=ShippingCompany
):  # type: ignore[call-arg]
    name = "Фирма отгрузки"
    name_plural = "Фирмы отгрузки"
    category = "Справочники"

    column_list = [  # Поля в списке
        "external_id",
        "name",
        "ext_alt_id",
    ]
    column_labels = {  # Надписи полей в списке # type: ignore
        "external_id": "Внешний код",
        "name": "Название",
        "ext_alt_id": "Дополнительный код",
    }
    column_default_sort = [  # Сортировка по умолчанию # type: ignore
        ("external_id", True)
    ]
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "external_id",
        "name",
        "ext_alt_id",
    ]
    column_details_list = [
        "id",
        "name",
        "external_id",
        "ext_alt_id",
        "created_at",
    ]
    icon = "fa-solid fa-box"
    _is_base_class = False


class BillingAdmin(BaseAdmin, model=Billing):  # type: ignore[call-arg]
    name = "Платежка"
    name_plural = "Платёжки"
    category = "Бух документы"
    column_list = [  # Поля в списке
        "external_id",
        "name",
    ]
    column_labels = {  # Надписи полей в списке
        "external_id": "Внешний код",
        "name": "Название",
    }
    column_default_sort = [("external_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "external_id",
        "name",
    ]
    column_details_list = [
        "name",
        "id",
        "created_at",
        "payment_method",
        "amount",
        "date_payment",
        "number",
        "document_type",
        "invoice",
    ]  #
    icon = "fa-solid fa-money-check"


class DeliveryNoteAdmin(
    BaseAdmin, model=DeliveryNote
):  # type: ignore[call-arg]
    name = "Накладная"
    name_plural = "Накладные"
    category = "Бух документы"
    column_list = [  # Поля в списке
        "external_id",
        "name",
    ]
    column_labels = {  # Надписи полей в списке
        "external_id": "Внешний код",
        "name": "Название",
    }
    column_default_sort = [("external_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "external_id",
        "name",
    ]
    column_details_list = ["name", "id", "created_at"]  #
    icon = "fa-solid fa-file-invoice"


class ManagerAdmin(BaseAdmin, model=Manager):  # type: ignore[call-arg]

    name = "Менеджер"
    name_plural = "Менеджеры"
    category = "Сотрудники"
    icon = "fa-solid fa-id-card"

    column_list = [  # Поля в списке
        "user_id",
        "user",
        "is_active",
        "default_company_id",
        "default_company",
        "disk_id",
        "chat_id",
    ]
    column_labels = {  # Надписи полей в списке
        "user_id": "Код пользователя",
        "user": "Пользователь",
        "is_active": "Менеджер активный",
        "default_company_id": "Код компании по умолчанию",
        "default_company": "Компания по умолчанию",
        "disk_id": "Код диска",
        "chat_id": "ИД служебного чата",
    }
    column_default_sort = [("user_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "user_id",
        "is_active",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "user_id",
        "is_active",
        "default_company_id",
    ]
    form_columns = [
        "user_id",
        "is_active",
        "default_company_id",
        "disk_id",
        "chat_id",
    ]

    # Переопределяем форму
    form_include_pk = True

    async def get_form(self) -> Type[Form]:
        Form_class = await super().get_form()

        # Получаем список компаний для выпадающего списка
        # async with self.session_maker(expire_on_commit=False) as session:
        #    result = await session.execute(select(Company))
        #    companies = result.scalars().all()
        #    choices = [(c.external_id, str(c)) for c in companies]

        # Динамически добавляем choices к полю default_company_id
        Form_class.default_company_id.kwargs["choices"] = []  # choices
        Form_class.default_company_id.kwargs["coerce"] = int
        Form_class.user_id.kwargs["choices"] = []  # choices
        Form_class.user_id.kwargs["coerce"] = int
        return Form_class  # type: ignore

    # form_ajax_refs = {
    #    "user": {
    #        "fields": ("name",),
    #        "order_by": "name",
    #    },
    #    "default_company": {
    #        "fields": ("title","external_id"),
    #        "order_by": "title",
    #    },
    # }

    column_details_list = [
        "user_id",
        "user",
        "is_active",
        "default_company_id",
        "default_company",
        "disk_id",
        "chat_id",
    ]

    """
    async def insert_model(
        self, request: Request, data: dict[str, Any]
    ) -> Any:
        # Обработка данных перед сохранением
        session: AsyncSession = get_session()
        if 'user_id' in data:
            # Преобразование external_id в id
            user = await session.get(User, data['user_id'])
            if user:
                data['user_id'] = user.id

        return await super().insert_model(request, data)
    """


class UserAdmin(BaseAdmin, model=User):  # type: ignore[call-arg]
    name = "Пользователь"
    name_plural = "Пользователи"
    category = "Сотрудники"
    column_list = [  # Поля в списке
        "external_id",
        "full_name",
        "active",
    ]
    column_labels = {  # Надписи полей в списке
        "external_id": "Код пользователя",
        "full_name": "Имя",
        "active": "Активный",
    }
    column_default_sort = [("external_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "full_name",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "name",
        "full_name",
    ]
    form_columns = [
        "external_id",
        "active",
    ]
    # form_ajax_refs = {
    #    "user": {
    #        "fields": ("full_name",),
    #        "order_by": "username",
    #    },
    #    "default_company": {
    #        "fields": ("title",),
    #        "order_by": "title",
    #    }
    # }
    column_details_list = [
        "external_id",
        "full_name",
        "active",
    ]  #
    icon = "fa-solid fa-user"


class TimelineCommentAdmin(
    BaseAdmin, model=TimelineComment
):  # type: ignore[call-arg]
    name = "Комментарий в ленте"
    name_plural = "Комментарии в ленте"
    category = "Доп справочники"
    column_list = [  # Поля в списке
        "external_id",
        "entity_id",
    ]
    column_labels = {  # Надписи полей в списке
        "external_id": "Внешний код",
        "entity_id": "Название",
    }
    column_default_sort = [("external_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "external_id",
        "entity_id",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "entity_id",
        "external_id",
    ]
    form_columns = [  # Поля на форме
        "created",
        "entity_id",
        "entity_type",
        "author",
        "deal",
        "comment_entity",
    ]
    column_details_list = [
        "created",
        "entity_id",
        "entity_type",
        "author",
        "deal",
        "comment_entity",
    ]  #
    icon = "fa-solid fa-comment"


class AddInfoAdmin(BaseAdmin, model=AdditionalInfo):  # type: ignore[call-arg]
    name = "Доп информация сделки"
    name_plural = "Доп информации сделок"
    category = "Доп справочники"
    column_list = [  # Поля в списке
        "deal_id",
        "comment",
    ]
    column_labels = {  # Надписи полей в списке
        "deal_id": "ID сделки",
        "comment": "Дополнительная информация",
    }
    column_default_sort = [("deal_id", True)]  # Сортировка по умолчанию
    column_sortable_list = [  # Список полей по которым возможна сортировка
        "deal_id",
        "comment",
    ]
    column_searchable_list = [  # Список полей по которым возможен поиск
        "deal_id",
        "comment",
    ]
    form_columns = [  # Поля на форме
        # "external_id",
        "comment",
        "deal",
    ]
    column_details_list = ["deal_id", "comment", "created_at"]  #
    icon = "fa-solid fa-note-sticky"


class ContractAdmin(BaseAdmin, model=Contract):  # type: ignore[call-arg]
    name = "Договор"
    name_plural = "Договора"
    category = "Бух документы"
    column_list = [
        "shipping_company",
        "company",
        "number_contract",
        "date_contract",
        "type_contract",
        "is_deleted_in_bitrix",
        "period_contract",
    ]
    form_columns = [
        "type_contract",
        "number_contract",
        "date_contract",
        "company",
    ]
    icon = "fa-solid fa-file-contract"


"""
class ContactAdmin(BaseAdmin):
    column_list = ["name", "last_name", "post", "company", "created_at"]
    form_columns = ["name", "last_name", "post", "company", "type"]
    column_searchable_list = ["name", "last_name"]
    icon = "fa-solid fa-user"


class LeadAdmin(BaseAdmin):
    column_list = ["title", "external_id", "status", "source", "created_at"]
    form_columns = ["title", "status", "source", "company", "contact"]
    icon = "fa-solid fa-funnel-dollar"


class InvoiceAdmin(BaseAdmin):
    column_list = [
        "title", "account_number", "opportunity", "invoice_stage", "created_at"
    ]
    form_columns = [
        "title", "account_number", "opportunity", "invoice_stage", "deal"
    ]
    icon = "fa-solid fa-file-invoice-dollar"


# Справочники
class CurrencyAdmin(NameIdAdmin):
    column_list = ["name", "external_id", "rate", "nominal"]
    form_columns = ["name", "external_id", "rate", "nominal"]
    icon = "fa-solid fa-money-bill-wave"


class CategoryAdmin(NameIdAdmin):
    icon = "fa-solid fa-tags"


class DealTypeAdmin(NameIdAdmin):
    icon = "fa-solid fa-diagram-project"


class SourceAdmin(NameIdAdmin):
    icon = "fa-solid fa-location-arrow"


# Пользователи
class UserAdmin(BaseAdmin):
    column_list = ["name", "last_name", "email", "work_position", "department"]
    form_columns = [
        "name", "last_name", "email", "work_position", "department"
    ]
    column_searchable_list = ["name", "last_name", "email"]
    icon = "fa-solid fa-users"


# Документы


class DeliveryNoteAdmin(BaseAdmin):
    column_list = ["opportunity", "company", "invoice", "paid_status"]
    column_formatters = {
        "paid_status": lambda m, a: m.paid_status
    }
    icon = "fa-solid fa-truck-loading"
"""


class MarketplaceAccountAdmin(
    BaseAdmin, model=MarketplaceAccount
):  # type: ignore[call-arg]
    name = "Кабинет маркетплейса"
    name_plural = "Кабинеты маркетплейсов"
    category = "Маркетплейсы"
    form_include_pk = True
    column_list = [
        "marketplace",
        "purpose",
        "name",
        "external_account_id",
        "environment",
        "auth_type",
        "is_active",
        "last_sync_at",
    ]
    column_labels = {
        "marketplace": "Маркетплейс",
        "purpose": "Назначение",
        "name": "Название",
        "external_account_id": "ID кабинета",
        "environment": "Контур",
        "auth_type": "Авторизация",
        "client_id": "Client-Id",
        "api_key": "Api-Key / токен",
        "client_secret": "Client secret",
        "refresh_token": "Refresh token",
        "token_expires_at": "Токен действует до",
        "api_base": "Базовый URL API",
        "shipping_company_id": "Фирма отгрузки (ID)",
        "shipping_company": "Фирма отгрузки",
        "source_id": "Источник сделки (ID)",
        "source": "Источник сделки",
        "is_active": "Обмен включён",
        "last_sync_at": "Последняя синхронизация",
        "last_success_at": "Последняя успешная",
        "last_error": "Последняя ошибка",
        "webhook_enabled": "Вебхуки включены",
        "webhook_secret": "Секрет вебхука",
    }
    column_searchable_list = ["name", "external_account_id"]
    column_default_sort = [("marketplace", False), ("name", False)]
    column_sortable_list = [
        "marketplace",
        "purpose",
        "name",
        "environment",
        "auth_type",
        "is_active",
        "last_sync_at",
    ]
    form_columns = [
        "marketplace",
        "purpose",
        "name",
        "external_account_id",
        "environment",
        "auth_type",
        "client_id",
        "api_key",
        "client_secret",
        "refresh_token",
        "token_expires_at",
        "api_base",
        "shipping_company_id",
        "source_id",
        "is_active",
        "webhook_enabled",
        "webhook_secret",
    ]
    column_details_list = [
        "id",
        "marketplace",
        "purpose",
        "name",
        "external_account_id",
        "environment",
        "auth_type",
        "client_id",
        "token_expires_at",
        "scopes",
        "api_base",
        "endpoints",
        "settings",
        "shipping_company",
        "source",
        "is_active",
        "sync_cursors",
        "last_sync_at",
        "last_success_at",
        "last_error",
        "last_error_at",
        "webhook_enabled",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-store"


class MarketplaceWarehouseAdmin(
    BaseAdmin, model=MarketplaceWarehouse
):  # type: ignore[call-arg]
    name = "Склад маркетплейса"
    name_plural = "Склады маркетплейсов"
    category = "Маркетплейсы"
    form_include_pk = True
    column_list = [
        "account",
        "external_warehouse_id",
        "name",
        "warehouse",
        "warehouse_type",
        "status",
        "is_active",
        "last_sync_at",
    ]
    column_labels = {
        "account_id": "Точка доступа (ID)",
        "account": "Точка доступа",
        "external_warehouse_id": "ID склада на маркетплейсе",
        "name": "Название",
        "warehouse_id": "Склад Битрикс24 (ID)",
        "warehouse": "Склад Битрикс24",
        "warehouse_type": "Тип склада",
        "status": "Статус",
        "address": "Адрес",
        "assigned_by_id": "Ответственный (ID)",
        "assigned_user": "Ответственный",
        "is_active": "Обмен включён",
        "last_sync_at": "Последняя синхронизация",
        "last_success_at": "Последняя успешная",
        "last_error": "Последняя ошибка",
    }
    column_searchable_list = ["name", "external_warehouse_id", "address"]
    column_default_sort = [("name", False)]
    column_sortable_list = [
        "name",
        "external_warehouse_id",
        "warehouse_type",
        "status",
        "is_active",
        "last_sync_at",
    ]
    form_columns = [
        "account_id",
        "external_warehouse_id",
        "name",
        "warehouse_type",
        "status",
        "address",
        "warehouse_id",
        "assigned_by_id",
        "is_active",
    ]
    column_details_list = [
        "id",
        "account",
        "external_warehouse_id",
        "name",
        "warehouse_type",
        "status",
        "address",
        "warehouse",
        "assigned_user",
        "is_active",
        "sync_cursors",
        "last_sync_at",
        "last_success_at",
        "last_error",
        "last_error_at",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-warehouse"


# class MarketplaceOrderAdmin(
#     BaseAdmin, model=MarketplaceOrder
# ):  # type: ignore[call-arg]
#     name = "Заказ маркетплейса"
#     name_plural = "Заказы маркетплейсов"
#     category = "Маркетплейсы"
#     column_list = [
#         "marketplace",
#         "external_order_id",
#         "status",
#         "total",
#         "sync_status",
#         "deal_id",
#         "last_error",
#     ]
#     column_searchable_list = ["external_order_id", "status", "sync_status"]
#     form_columns = [
#         "marketplace",
#         "account_id",
#         "external_order_id",
#         "status",
#         "total",
#         "sync_status",
#         "deal_id",
#         "last_error",
#     ]
#     icon = "fa-solid fa-cart-shopping"


# class MarketplaceOrderItemAdmin(
#     BaseAdmin, model=MarketplaceOrderItem
# ):  # type: ignore[call-arg]
#     name = "Позиция заказа"
#     name_plural = "Позиции заказов"
#     category = "Маркетплейсы"
#     column_list = ["order_id", "sku", "title", "quantity", "price"]
#     column_searchable_list = ["sku", "title"]
#     form_columns = ["order_id", "sku", "title", "quantity", "price"]
#     icon = "fa-solid fa-box-open"


# class MarketplaceSyncRunAdmin(
#     BaseAdmin, model=MarketplaceSyncRun
# ):  # type: ignore[call-arg]
#     name = "Запуск синхронизации"
#     name_plural = "Запуски синхронизации"
#     category = "Маркетплейсы"
#     column_list = [
#         "marketplace",
#         "account_id",
#         "status",
#         "started_at",
#         "finished_at",
#         "orders_processed",
#         "orders_created",
#         "orders_updated",
#         "orders_with_error",
#     ]
#     form_columns = [
#         "marketplace",
#         "account_id",
#         "status",
#         "started_at",
#         "finished_at",
#         "orders_processed",
#         "orders_created",
#         "orders_updated",
#         "orders_with_error",
#         "error",
#     ]
#     icon = "fa-solid fa-arrows-rotate"


class MarketProductAdmin(
    BaseAdmin, model=MarketProduct
):  # type: ignore[call-arg]
    name = "Товар маркетплейса"
    name_plural = "Товары маркетплейсов"
    category = "Маркетплейсы"
    column_list = [
        "marketplace",
        "account_id",
        "offer_id",
        "marketplace_product_id",
        "name",
        "status_group",
        "status_substatus",
        "status_name",
        "status_description",
        "errors",
        "availability_reasons",
        "is_archived",
        "is_autoarchived",
        "is_active",
    ]
    column_formatters = {
        "status_group": lambda m, a: m.status_display,
        "status_substatus": lambda m, a: m.substatus_display or "—",
        "errors": lambda m, a: m.errors_summary or "—",
        "availability_reasons": lambda m, a: m.availability_summary or "—",
    }
    column_formatters_detail = {
        "status_group": lambda m, a: m.status_display,
        "status_substatus": lambda m, a: m.substatus_display or "—",
        "errors": lambda m, a: m.errors_summary or "—",
        "availability_reasons": lambda m, a: m.availability_summary or "—",
    }
    column_labels = {
        "marketplace": "Маркетплейс",
        "account_id": "Кабинет (ID)",
        "account": "Кабинет",
        "market_category_id": "Категория (ID)",
        "category": "Категория",
        "market_type_id": "Тип товара (ID)",
        "product_type": "Тип товара",
        "offer_id": "Артикул продавца",
        "marketplace_product_id": "ID на площадке",
        "marketplace_sku": "SKU площадки",
        "group_id": "Группа вариантов",
        "vendor_code": "Артикул производителя",
        "name": "Название",
        "description": "Описание",
        "brand": "Бренд",
        "primary_image_url": "Главное изображение",
        "images": "Изображения",
        "videos": "Видео",
        "attributes": "Характеристики",
        "payload": "Исходные данные",
        "length_cm": "Длина, см",
        "width_cm": "Ширина, см",
        "height_cm": "Высота, см",
        "weight_kg": "Вес, кг",
        "box_count": "Коробок",
        "is_archived": "В архиве",
        "is_autoarchived": "Автоархив",
        "is_active": "Активен",
        "status": "Технический статус",
        "status_group": "Статус",
        "status_substatus": "Подстатус",
        "status_name": "Статус площадки",
        "status_description": "Описание статуса",
        "status_tooltip": "Подсказка статуса",
        "status_failed": "Ошибка статуса",
        "moderate_status": "Модерация",
        "validation_status": "Валидация",
        "status_is_created": "Карточка создана",
        "status_updated_at": "Обновлён статус",
        "errors": "Ошибки",
        "availabilities": "Доступность",
        "availability_reasons": "Причины скрытия",
        "has_price": "Есть цена",
        "has_stock": "Есть остаток",
        "requires_marking": "Нужна маркировка",
        "is_adult": "18+",
        "source_updated_at": "Изменён на площадке",
        "last_synced_at": "Синхронизирован",
        "last_sync_error": "Ошибка синхронизации",
    }
    column_searchable_list = [
        "offer_id",
        "name",
        "marketplace_product_id",
        "marketplace_sku",
        "brand",
    ]

    def search_query(self, stmt, term: str):
        """Поиск товара по артикулу, SKU карточки/вариантов и штрихкоду."""
        pattern = f"%{term.strip()}%"
        variant_match = (
            select(MarketProductVariant.id)
            .where(
                MarketProductVariant.product_id == MarketProduct.id,
                or_(
                    cast(
                        MarketProductVariant.external_variant_id, String
                    ).ilike(pattern),
                    cast(MarketProductVariant.marketplace_sku, String).ilike(
                        pattern
                    ),
                    cast(MarketProductVariant.seller_sku, String).ilike(
                        pattern
                    ),
                    cast(MarketProductVariant.barcodes, String).ilike(pattern),
                ),
            )
            .exists()
        )
        return stmt.where(
            or_(
                cast(MarketProduct.offer_id, String).ilike(pattern),
                cast(MarketProduct.name, String).ilike(pattern),
                cast(MarketProduct.marketplace_product_id, String).ilike(
                    pattern
                ),
                cast(MarketProduct.marketplace_sku, String).ilike(pattern),
                cast(MarketProduct.brand, String).ilike(pattern),
                variant_match,
            )
        )

    column_default_sort = [
        ("marketplace", False),
        ("name", False),
    ]
    column_sortable_list = [
        "marketplace",
        "offer_id",
        "marketplace_product_id",
        "name",
        "brand",
        "status_group",
        "status_name",
        "is_archived",
        "is_autoarchived",
        "is_active",
        "last_synced_at",
    ]
    form_columns = [
        "marketplace",
        "account_id",
        "market_category_id",
        "market_type_id",
        "offer_id",
        "marketplace_product_id",
        "marketplace_sku",
        "group_id",
        "vendor_code",
        "name",
        "description",
        "brand",
        "primary_image_url",
        "images",
        "videos",
        "attributes",
        "payload",
        "length_cm",
        "width_cm",
        "height_cm",
        "weight_kg",
        "box_count",
        "is_archived",
        "is_autoarchived",
        "is_active",
        "status",
        "status_group",
        "status_substatus",
        "status_name",
        "status_description",
        "status_tooltip",
        "status_failed",
        "moderate_status",
        "validation_status",
        "status_is_created",
        "status_updated_at",
        "errors",
        "availabilities",
        "availability_reasons",
        "has_price",
        "has_stock",
        "requires_marking",
        "is_adult",
        "source_updated_at",
    ]
    column_details_list = [
        "id",
        "marketplace",
        "account_id",
        "account",
        "market_category_id",
        "category",
        "market_type_id",
        "product_type",
        "offer_id",
        "marketplace_product_id",
        "marketplace_sku",
        "group_id",
        "vendor_code",
        "name",
        "description",
        "brand",
        "primary_image_url",
        "images",
        "videos",
        "attributes",
        "payload",
        "length_cm",
        "width_cm",
        "height_cm",
        "weight_kg",
        "box_count",
        "is_archived",
        "is_autoarchived",
        "is_active",
        "status",
        "status_group",
        "status_substatus",
        "status_name",
        "status_description",
        "status_tooltip",
        "status_failed",
        "moderate_status",
        "validation_status",
        "status_is_created",
        "status_updated_at",
        "errors",
        "availabilities",
        "availability_reasons",
        "has_price",
        "has_stock",
        "requires_marking",
        "is_adult",
        "source_updated_at",
        "last_synced_at",
        "last_sync_error",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-box"


class MarketProductVariantAdmin(
    BaseAdmin, model=MarketProductVariant
):  # type: ignore[call-arg]
    name = "Вариант товара"
    name_plural = "Варианты товаров"
    category = "Маркетплейсы"
    column_list = [
        "product_id",
        "external_variant_id",
        "marketplace_sku",
        "seller_sku",
        "tech_size",
        "size_name",
        "sort_order",
    ]
    column_labels = {
        "product_id": "Товар (ID)",
        "product": "Товар",
        "external_variant_id": "ID варианта",
        "marketplace_sku": "SKU площадки",
        "seller_sku": "Артикул продавца",
        "tech_size": "Тех. размер",
        "size_name": "Размер",
        "barcodes": "Штрихкоды",
        "sort_order": "Порядок",
        "payload": "Исходные данные",
    }
    column_searchable_list = [
        "external_variant_id",
        "marketplace_sku",
        "seller_sku",
        "barcodes",
        "tech_size",
    ]
    column_default_sort = [("product_id", False), ("sort_order", False)]
    column_sortable_list = [
        "product_id",
        "external_variant_id",
        "marketplace_sku",
        "tech_size",
        "sort_order",
    ]
    form_columns = [
        "product_id",
        "external_variant_id",
        "marketplace_sku",
        "seller_sku",
        "tech_size",
        "size_name",
        "barcodes",
        "sort_order",
        "payload",
    ]
    column_details_list = [
        "id",
        "product_id",
        "product",
        "external_variant_id",
        "marketplace_sku",
        "seller_sku",
        "tech_size",
        "size_name",
        "barcodes",
        "sort_order",
        "payload",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-tags"


class MarketplaceCategoryAdmin(
    BaseAdmin, model=MarketplaceCategory
):  # type: ignore[call-arg]
    name = "Категория маркетплейса"
    name_plural = "Категории маркетплейсов"
    category = "Маркетплейсы"
    column_list = [
        "marketplace",
        "language",
        "node_type",
        "external_id",
        "name",
        "disabled",
        "sort_order",
    ]
    column_labels = {
        "marketplace": "Маркетплейс",
        "language": "Язык",
        "node_type": "Тип узла",
        "external_id": "Внешний ID",
        "parent_id": "Родительский узел (ID)",
        "parent": "Родительский узел",
        "name": "Название",
        "disabled": "Отключён",
        "sort_order": "Порядок",
        "payload": "Исходные данные",
    }
    column_searchable_list = ["name", "external_id"]
    column_default_sort = [
        ("marketplace", False),
        ("language", False),
        ("sort_order", False),
    ]
    column_sortable_list = [
        "marketplace",
        "language",
        "node_type",
        "external_id",
        "name",
        "disabled",
        "sort_order",
    ]
    form_columns = [
        "marketplace",
        "language",
        "node_type",
        "external_id",
        "parent_id",
        "name",
        "disabled",
        "sort_order",
        "payload",
    ]
    column_details_list = [
        "id",
        "marketplace",
        "language",
        "node_type",
        "external_id",
        "parent_id",
        "parent",
        "name",
        "disabled",
        "sort_order",
        "payload",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-sitemap"


class OneCGroupAdmin(BaseAdmin, model=OneCGroup):  # type: ignore[call-arg]
    """Админ-представление групп номенклатуры 1С."""

    name = "Группа 1С"
    name_plural = "Группы 1С"
    category = "1С"
    column_list = ["code", "name", "parent_id"]
    column_labels = {
        "id": "ID",
        "code": "Код в 1С",
        "name": "Наименование",
        "parent_id": "Родитель (ID)",
        "parent": "Родительская группа",
        "payload": "Дополнительные поля",
        "created_at": "Создана",
        "updated_at": "Обновлена",
    }
    column_searchable_list = ["name", "code"]
    column_default_sort = [("name", False), ("code", False)]
    column_sortable_list = ["name", "code", "created_at"]
    form_columns = ["name", "code", "parent_id", "payload"]
    column_details_list = [
        "id",
        "name",
        "code",
        "parent_id",
        "parent",
        "payload",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-folder-tree"


class OneCProductAdmin(BaseAdmin, model=OneCProduct):  # type: ignore[call-arg]
    """Админ-представление товаров номенклатуры 1С."""

    name = "Товар 1С"
    name_plural = "Товары 1С"
    category = "1С"
    column_list = ["code", "name", "group_id"]
    column_labels = {
        "id": "ID",
        "code": "Код в 1С",
        "name": "Наименование",
        "group_id": "Группа (ID)",
        "group": "Группа 1С",
        "payload": "Дополнительные поля",
        "created_at": "Создан",
        "updated_at": "Обновлён",
    }
    column_searchable_list = ["name", "code"]
    column_default_sort = [("name", False), ("code", False)]
    column_sortable_list = ["name", "code", "created_at"]
    form_columns = ["name", "code", "group_id", "payload"]
    column_details_list = [
        "id",
        "name",
        "code",
        "group_id",
        "group",
        "payload",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-cubes"


class OneCProductMarketplaceLinkAdmin(
    BaseAdmin, model=OneCProductMarketplaceLink
):  # type: ignore[call-arg]
    """Админ-представление связей товаров 1С с маркетплейсами."""

    name = "Связь 1С ↔ маркетплейс"
    name_plural = "Связи 1С ↔ маркетплейсы"
    category = "1С"
    column_list = [
        "one_c_product_id",
        "marketplace",
        "offer_id",
        "created_at",
    ]
    column_labels = {
        "id": "ID",
        "one_c_product_id": "Товар 1С (ID)",
        "product": "Товар 1С",
        "marketplace": "Маркетплейс",
        "offer_id": "Артикул продавца",
        "payload": "Дополнительные поля",
        "created_at": "Создана",
        "updated_at": "Обновлена",
    }
    column_searchable_list = ["offer_id"]
    column_default_sort = [("marketplace", False), ("offer_id", False)]
    column_sortable_list = [
        "marketplace",
        "offer_id",
        "created_at",
    ]
    form_columns = [
        "one_c_product_id",
        "marketplace",
        "offer_id",
        "payload",
    ]
    column_details_list = [
        "id",
        "one_c_product_id",
        "product",
        "marketplace",
        "offer_id",
        "payload",
        "created_at",
        "updated_at",
    ]
    icon = "fa-solid fa-link"


# Регистрация всех моделей
def register_models(admin: Admin) -> None:
    # Основные сущности
    admin.add_view(DealAdmin)
    admin.add_view(CompanyAdmin)
    admin.add_view(DepartmentAdmin)
    admin.add_view(SourceAdmin)
    admin.add_view(CategoryAdmin)
    admin.add_view(PricePermissionAdmin)
    admin.add_view(InvoiceBusyAdmin)
    admin.add_view(NumberingRuleAdmin)
    admin.add_view(ShippingCompanyAdmin)
    admin.add_view(BillingAdmin)
    admin.add_view(DeliveryNoteAdmin)
    admin.add_view(TimelineCommentAdmin)
    admin.add_view(CreationSourceAdmin)
    admin.add_view(DealTypeAdmin)
    admin.add_view(ManagerAdmin)
    admin.add_view(AddInfoAdmin)
    admin.add_view(UserAdmin)
    admin.add_view(DealExportAdmin)
    admin.add_view(ContractAdmin)
    admin.add_view(ContactAdmin)
    admin.add_view(InvoiceAdmin)
    admin.add_view(MarketplaceAccountAdmin)
    admin.add_view(MarketplaceWarehouseAdmin)
    admin.add_view(MarketplaceCategoryAdmin)
    admin.add_view(MarketplaceCategorySyncAdmin)
    admin.add_view(MarketProductAdmin)
    admin.add_view(MarketProductVariantAdmin)
    admin.add_view(MarketProductSyncAdmin)
    admin.add_view(OneCGroupAdmin)
    admin.add_view(OneCProductAdmin)
    admin.add_view(OneCProductMarketplaceLinkAdmin)
    # admin.add_view(MarketplaceOrderAdmin)
    # admin.add_view(MarketplaceOrderItemAdmin)
    # admin.add_view(MarketplaceSyncRunAdmin)

    """
    admin.add_view(ContactAdmin(Contact, name="Контакты"))
    admin.add_view(DealAdmin(Deal, name="Сделки"))
    admin.add_view(LeadAdmin(Lead, name="Лиды"))
    admin.add_view(InvoiceAdmin(Invoice, name="Счета"))

    # Справочники
    admin.add_view(CurrencyAdmin(Currency, name="Валюты"))
    admin.add_view(CategoryAdmin(Category, name="Категории"))
    admin.add_view(DealTypeAdmin(DealType, name="Типы сделок"))
    admin.add_view(SourceAdmin(Source, name="Источники"))
    admin.add_view(DealStageAdmin(DealStage, name="Стадии сделок"))
    admin.add_view(
        ShippingCompanyAdmin(ShippingCompany, name="Фирмы отгрузки")
    )

    # Пользователи
    admin.add_view(UserAdmin(User, name="Пользователи"))

    # Документы
    admin.add_view(ContractAdmin(Contract, name="Договоры"))
    admin.add_view(DeliveryNoteAdmin(DeliveryNote, name="Накладные"))
    admin.add_view(BillingAdmin(Billing, name="Платежи"))

    # Коммуникации
    admin.add_view(
        CommunicationChannelTypeAdmin(
            CommunicationChannelType, name="Типы каналов"
        )
    )
    admin.add_view(
        CommunicationChannelAdmin(CommunicationChannel, name="Каналы связи")
    )

    # Дополнительные справочники
    admin.add_view(MainActivityAdmin(MainActivity, name="Виды деятельности"))
    admin.add_view(IndustryAdmin(Industry, name="Отрасли"))
    admin.add_view(DefectTypeAdmin(DefectType, name="Виды дефектов"))
   """
