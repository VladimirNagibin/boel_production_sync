import asyncio
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse

from core.logger import logger
from core.settings import settings
from models.deal_models import Deal as DealDB
from models.enums import ProcessingStatusEnum, StageSemanticEnum
from schemas.company_schemas import CompanyCreate
from schemas.contact_schemas import ContactCreate
from schemas.deal_schemas import DealCreate, DealUpdate
from schemas.invoice_schemas import InvoiceCreate, InvoiceUpdate
from schemas.lead_schemas import LeadCreate
from schemas.product_schemas import EntityTypeAbbr

# from services.bitrix_services.webhook_service import WebhookService
from services.products.product_bitrix_services import ProductUpdateResult

from ..base_services.base_service import BaseEntityClient
from ..exceptions import (
    BitrixApiError,
    DealProcessingError,
    LockAcquisitionError,
    MaxRetriesExceededError,
    WebhookSecurityError,
    WebhookValidationError,
)
from ..products.product_bitrix_services import ProductBitrixClient
from ..timeline_comments.timeline_comment_bitrix_services import (
    TimeLineCommentBitrixClient,
)
from .deal_bitrix_services import DealBitrixClient
from .deal_data_provider import DealDataProvider
from .deal_extend_processing import DealProcessingClient
from .deal_lock_service import LockService
from .deal_processing_status_service import DealProcessingStatusService
from .deal_report_helpers import (
    create_dataframe,
    create_excel_file,
    process_deal_row_report,
)
from .deal_repository import DealRepository
from .deal_source_classifier import WEBSITE_CREATOR, identify_source
from .deal_source_handler import DealSourceHandler
from .deal_stage_handler import DealStageHandler
from .deal_update_tracker import DealUpdateTracker
from .deal_with_invoice_handler import DealWithInvioceHandler
from .enums import (
    EXCLUDE_FIELDS_FOR_COMPARE,
    CreationSourceEnum,
    DealSourceEnum,
    DealTypeEnum,
    NotificationScopeEnum,
)
from .site_order_handler import SiteOrderHandler

SOURCE_SITE_ORDER = "21"
STAGE_INVOICE_FAIL = "DT31_1:D"
CONDITION_MOVING_STAGE = {
    1: (
        "Для перехода на стадию ВЫЯВЛЕНИЕ ПОТРЕБНОСТИ должны быть заполнены "
        "контактные данные (компания или контакт)"
    ),
    2: (
        "Для перехода на стадию ЗАИНТЕРЕСОВАН должны быть заполнены "
        "товары, основная деятельность и город"
    ),
    3: (
        "Для перехода на стадию СОГЛАСОВАНИЕ УСЛОВИЙ должны быть заполнены "
        "компания покупателя и фирма отгрузки"
    ),
    4: (
        "Для перехода на стадию ВЫСТАВЛЕНИЕ СЧЁТА должно быть наличие "
        "договора с компанией по фирме отгрузки. "
        "Исключения: Отгрузка по Системам - договор не требуется. "
        "Предоплата по ИП Гузикову - используется счет-оферта без заключения "
        "договора."
    ),
}
CONDITION_MOVING_STAGE_ALT = {
    1: (
        "Для перехода на стадию ВЫЯВЛЕНИЕ ПОТРЕБНОСТИ должны быть заполнены "
        "контактные данные (компания или контакт)"
    ),
    2: (
        "Для перехода на стадию для выставления счёта должны быть заполнены корректные товары"
    ),
    3: (
        "Для перехода на стадию СОГЛАСОВАНИЕ УСЛОВИЙ должны быть заполнены "
        "компания покупателя и фирма отгрузки"
    ),
    4: (
        "Для перехода на стадию  для выставления счёта должно быть наличие "
        "договора с компанией по фирме отгрузки. "
        "Исключения: Отгрузка по Системам - договор не требуется. "
        "Предоплата по ИП Гузикову - используется счет-оферта без заключения "
        "договора."
    ),
}
MAX_AGE = 300
INVOICE_STAGES = ("C1:FINAL_INVOICE", "C1:UC_3MNSSD")
PREVIOUS_STAGE = {"C1:FINAL_INVOICE": "C1:PREPARATION", "C1:UC_3MNSSD": "C1:UC_NJTC98"}


class DealClient(BaseEntityClient[DealDB, DealRepository, DealBitrixClient]):
    """Клиент для работы со сделками"""

    def __init__(
        self,
        deal_bitrix_client: DealBitrixClient,
        deal_repo: DealRepository,
        timeline_comments_bitrix_client: TimeLineCommentBitrixClient,
        product_bitrix_client: ProductBitrixClient,
        lock_service: LockService,
    ):
        super().__init__()
        self._bitrix_client = deal_bitrix_client
        self._repo = deal_repo
        self.timeline_comments_bitrix_client = timeline_comments_bitrix_client
        self.product_bitrix_client = product_bitrix_client
        self.lock_service = lock_service

        self.stage_handler = DealStageHandler(self)
        self.data_provider = DealDataProvider(self)
        self.update_tracker = DealUpdateTracker()
        self.site_order_handler = SiteOrderHandler(self)
        self.deal_with_invoice_handler = DealWithInvioceHandler(self)
        self.deal_source_handler = DealSourceHandler(self)
        self.deal_ext_service = DealProcessingClient()
        self.deal_processing_status_service = DealProcessingStatusService(self)

        self.retry_config: dict[str, Any] = {
            "max_retries": getattr(settings, "lock_max_retries", 3),
            "base_delay": getattr(settings, "lock_base_delay", 1.0),
            "max_delay": getattr(settings, "lock_max_delay", 30.0),
            "jitter": getattr(settings, "lock_jitter", True),
            "lock_timeout": getattr(settings, "default_lock_timeout", 300),
        }

    @property
    def entity_name(self) -> str:
        return "deal"

    @property
    def bitrix_client(self) -> DealBitrixClient:
        return self._bitrix_client

    @property
    def repo(self) -> DealRepository:
        return self._repo

    @property
    def webhook_config(self) -> dict[str, Any]:
        return {
            "allowed_events": set(
                settings.web_hook_config.get("allowed_events", [])
            ),
            "expected_tokens": settings.web_hook_config.get(
                "expected_tokens", {}
            ),
            "max_age": MAX_AGE,
        }

    # deal report for the period
    async def _prepare_data_report(
        self, start_date: datetime, end_date: datetime
    ) -> list[dict[str, Any]]:
        """Подготавливает данные для экспорта"""
        logger.info(f"Preparing deal report from {start_date} to {end_date}")

        try:
            deals = await self.repo.fetch_deals(start_date, end_date)
            if not deals:
                logger.warning(f"No deals found for {start_date}-{end_date}")
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No deals found in specified period",
                )

            return [await process_deal_row_report(deal) for deal in deals]
        except Exception as e:
            logger.error(f"Failed to prepare deal report: {str(e)}")
            raise

    async def export_deals_to_excel(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> str:
        """Основной метод экспорта сделок в Excel"""
        logger.info(
            f"Exporting deals to Excel from {start_date} to {end_date}"
        )

        try:
            data = await self._prepare_data_report(start_date, end_date)
            df = await create_dataframe(data)
            return await create_excel_file(df)
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Export failed: {str(e)}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Export error: {str(e)}",
            ) from e

    async def handle_deal(self, external_id: int) -> bool | None:
        """Обрабатывает сделку"""
        try:
            self.update_tracker.reset()
            self.data_provider.clear_cache()
            self.update_tracker.init_deal(external_id)

            deal_b24, deal_db, changes = await self.get_changes_b24_db(
                external_id, exclude_fields=EXCLUDE_FIELDS_FOR_COMPARE
            )
            logger.debug(f"Changes detected for deal {external_id}: {changes}")

            if not deal_b24:
                error_msg = f"Deal with id={external_id} not found"
                logger.error(error_msg)
                raise BitrixApiError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    error=error_msg,
                )

            if deal_b24.category_id == 1:
                result = await self._handle_deal_alt(deal_b24, deal_db, changes)
                if not result:
                    logger.warning(f"Deal {external_id} processing returned False")
                    return None
                return True

            if deal_b24.category_id != 0:
                error_msg = (
                    f"Deal with id={external_id} not in the main funnel"
                )
                logger.warning(error_msg)
                return None

            result = await self._handle_deal(deal_b24, deal_db, changes)
            if not result:
                logger.warning(f"Deal {external_id} processing returned False")
                return None

            if deal_db and deal_db.is_frozen:
                return True

            if self.update_tracker.has_changes() or changes or not deal_db:
                sync_result = await self._synchronize_deal_data(
                    deal_b24, deal_db, changes
                )
                logger.info(
                    f"Deal {external_id} synchronization "
                    f"{'succeeded' if sync_result else 'failed'}"
                )
                return sync_result
            logger.info(
                f"Deal {external_id} processed successfully with no changes"
            )
            return None
        except Exception as e:
            logger.error(f"Error processing deal {external_id}: {str(e)}")
            raise
        finally:
            self.data_provider.clear_cache()
            self.update_tracker.reset()
            logger.info(f"Finished processing deal {external_id}")

    async def _handle_deal_alt(
        self,
        deal_b24: DealCreate,
        deal_db: DealCreate | None,
        changes: dict[str, dict[str, Any]] | None,
    ) -> bool | None:
        """Обработка сделки в альтернативной воронке"""
        logger.debug(f"Handling deal {deal_b24.external_id}")

        try:
            invoice = await self.data_provider.get_invoice_data(deal_b24)
            if invoice is None:
                logger.info(f"Deal {deal_b24.external_id} has no invoice")
                await self._check_update_products(deal_b24, deal_b24.external_id)
                if deal_b24.stage_id not in INVOICE_STAGES:
                    return True
                contract_handler = self.stage_handler.contract_handler
                contract_success = await contract_handler.process_contracts(deal_b24)
                products = await self.data_provider.get_products_data()
                if not contract_success:
                    ...
                    # await self._send_message_unavailable_stage(5, 4, deal_b24, True) 
                if not (products and products.count_products > 0):
                    ...
                    # await self._send_message_unavailable_stage(3, 2, deal_b24, True) 
                if (not (products and products.count_products > 0)) or (not contract_success):
                    deal_update = DealUpdate()
                    deal_update.external_id = deal_b24.external_id
                    deal_update.stage_id = PREVIOUS_STAGE.get(deal_b24.stage_id, "C1:NEW")
                    await self._bitrix_client.update(deal_update)
                return (contract_success and products and products.count_products > 0)   
            else:
                logger.info(f"Deal {deal_b24.external_id} has invoice")
                invoice_success = await self.deal_with_invoice_handler.handle_deal_with_invoice_alt(
                            deal_b24, deal_db, invoice, changes
                        )
                if self.update_tracker.has_changes():
                    deal_update = self.update_tracker.get_deal_update()
                    # Обновляем данные в Bitrix24
                    await self.bitrix_client.update(deal_update)
                return invoice_success
        except Exception as e:
            logger.error(
                f"Error processing deal {deal_b24.external_id}: {e!s}"
            )
            raise

    async def _handle_deal(
        self,
        deal_b24: DealCreate,
        deal_db: DealCreate | None,
        changes: dict[str, dict[str, Any]] | None,
    ) -> bool | None:
        """Обработка сделки"""
        logger.debug(f"Handling deal {deal_b24.external_id}")

        try:
            invoice = await self.data_provider.get_invoice_data(deal_b24)

            if deal_db and deal_db.is_frozen:
                logger.info(f"Deal {deal_b24.external_id} is frozen")
                return await self._handle_frozen_deal(deal_b24, changes)

            if deal_b24.stage_semantic_id == StageSemanticEnum.FAIL:
                logger.info(f"Deal {deal_b24.external_id} is in FAIL stage")
                return await self._handle_fail_stage_deal(
                    deal_b24, deal_db, invoice, changes
                )

            if invoice is None:
                logger.info(f"Deal {deal_b24.external_id} has no invoice")
                return await self._handle_deal_without_invoice(
                    deal_b24, deal_db, changes
                )
            else:
                logger.info(f"Deal {deal_b24.external_id} has invoice")
                return await self._handle_deal_with_invoice(
                    deal_b24, deal_db, invoice, changes
                )
        except Exception as e:
            logger.error(
                f"Error processing deal {deal_b24.external_id}: {e!s}"
            )
            raise

    async def _handle_frozen_deal(
        self,
        deal_b24: DealCreate,
        changes: dict[str, dict[str, Any]] | None,
    ) -> bool:
        """Обработка замороженной сделки"""
        # TODO: Реализовать логику обработки замороженной сделки: Откат товаров
        logger.info(f"Processing frozen deal: {deal_b24.external_id}")
        if not changes:
            return True
        try:
            deal_update = DealUpdate(external_id=deal_b24.external_id)
            for key, value in changes.items():
                setattr(deal_update, key, value["external"])
            await self.bitrix_client.update(deal_update)
            return True
        except Exception:
            return False

    async def _handle_fail_stage_deal(
        self,
        deal_b24: DealCreate,
        deal_db: DealCreate | None,
        invoice: InvoiceCreate | None,
        changes: dict[str, dict[str, Any]] | None,
    ) -> bool:
        """Обработка провала сделки"""
        logger.info(f"Processing fail deal: {deal_b24.external_id}")

        await self.check_source(deal_b24, deal_db)

        if deal_b24.stage_id != deal_b24.current_stage_id:
            self.update_tracker.update_field(
                "current_stage_id", deal_b24.stage_id, deal_b24
            )
        if invoice:
            await self.move_invoice_in_fail_stage_1s(invoice)

        return True

    async def move_invoice_in_fail_stage_1s(
        self, invoice: InvoiceCreate
    ) -> None:
        if (
            invoice.invoice_stage_id != STAGE_INVOICE_FAIL
            or invoice.current_stage_id != STAGE_INVOICE_FAIL
        ):
            invoice_update_data: dict[str, Any] = {
                "external_id": invoice.external_id,
                "stage_id": STAGE_INVOICE_FAIL,
                "current_stage_id": STAGE_INVOICE_FAIL,
            }
            invoice_update = InvoiceUpdate(**invoice_update_data)
            try:
                invoice_service = await self.repo.get_invoice_client()
                await invoice_service.bitrix_client.update(invoice_update)
                if invoice.external_id and isinstance(
                    invoice.external_id, int
                ):
                    await invoice_service.import_from_bitrix(
                        int(invoice.external_id)
                    )
                if (
                    invoice.is_loaded
                    and invoice.external_id
                    and isinstance(invoice.external_id, int)
                ):
                    invoice_service.send_invoice_request_to_fail(
                        invoice.external_id
                    )
            except Exception as e:
                logger.error(
                    f"Failed to update invoice ID {invoice.external_id}: "
                    f"{str(e)}"
                )
                ...
                # return False

    async def _handle_deal_without_invoice(
        self,
        deal_b24: DealCreate,
        deal_db: DealCreate | None,
        changes: dict[str, dict[str, Any]] | None,
    ) -> bool:
        """Обработка сделки без счёта"""
        logger.info(f"Processing deal without invoice: {deal_b24.external_id}")

        await self.site_order_handler.check_new_site_order(deal_b24)

        external_id = self.get_external_id(deal_b24)
        if external_id is None:
            logger.error(
                f"Deal {deal_b24.external_id} has no valid external ID"
            )
            return False

        current_stage = await self._get_current_stage_order(deal_b24)
        current_stage_db = None
        if deal_db:
            current_stage_db = await self._get_current_stage_order(deal_db)
        if not current_stage:
            logger.error(
                "Cannot determine current stage for deal "
                f"{deal_b24.external_id}"
            )
            return False

        await self.check_source(deal_b24, deal_db)

        await self._check_update_products(deal_b24, external_id)

        if deal_b24.source_id and deal_b24.source_id == SOURCE_SITE_ORDER:
            await self.site_order_handler.handle_site_order(deal_b24)
        if changes:
            if change_status := changes.get("processing_status"):
                self.update_tracker.update_field(
                    "processing_status",
                    change_status["external"],
                    deal_b24,
                )

        available_stage = await self.stage_handler.check_available_stage(
            deal_b24
        )
        if (
            current_stage
            and available_stage
            and current_stage != available_stage
        ):
            if current_stage > available_stage:
                await self._send_message_unavailable_stage(
                    current_stage, available_stage, deal_b24
                )
            stage_id = await self.repo.get_external_id_by_sort_order_stage(
                available_stage
            )
            self.update_tracker.update_field("stage_id", stage_id, deal_b24)
        if current_stage_db and current_stage_db < available_stage:
            self.update_tracker.update_field(
                "moved_date", datetime.now(timezone.utc), deal_b24
            )
            self.update_tracker.update_field(
                "processing_status",
                ProcessingStatusEnum.NOT_DEFINE,
                deal_b24,
            )
        return True

    async def _check_update_products(
        self, deal_b24: DealCreate, external_id: int
    ) -> None:
        product_client = self.product_bitrix_client
        products_update: ProductUpdateResult = (
            await product_client.check_update_products_entity(
                external_id, EntityTypeAbbr.DEAL
            )
        )
        # Если товары заменялись, тогда сообщение ответственному
        # (кроме заказов с сайта).
        if products_update.has_changes:
            removed_products = products_update.removed_products
            replaced_products = products_update.replaced_products
            link = self.bitrix_client.get_formatted_link(
                deal_b24.external_id, deal_b24.title
            )
            if removed_products:
                removed_info = (
                    f"Сделка {link}: удалены товары {len(removed_products)}шт."
                    f"\n{[p.product_name for p in removed_products]}"
                )
                await self.bitrix_client.send_message_b24(
                    deal_b24.assigned_by_id, removed_info
                )
            if replaced_products:
                products_replaced = [
                    f"{change['old_product'].product_name} -> "
                    f"{change['new_product'].product_name}"
                    for change in replaced_products
                ]
                products_replaced_ = "\n".join(products_replaced)
                replaced_info = (
                    f"Сделка {link}: заменены товары {len(replaced_products)}"
                    f"шт.\n{products_replaced_}"
                )
                await self.bitrix_client.send_message_b24(
                    deal_b24.assigned_by_id, replaced_info
                )

        products = products_update.products
        if products:
            self.data_provider.set_cached_products(products)
            logger.debug(
                f"Cached {products.count_products} products for deal "
                f"{external_id}"
            )

    async def _get_current_stage_order(
        self, deal_b24: DealCreate
    ) -> int | None:
        """Получает информацию о текущем этапе сделки"""
        current_stage_name = deal_b24.stage_id
        current_stage = await self.repo.get_sort_order_by_external_id_stage(
            current_stage_name
        )

        if not current_stage:
            logger.warning(
                "Cannot find stage information for deal: "
                f"{deal_b24.external_id}"
            )

        return current_stage

    async def _send_message_unavailable_stage(
        self, current_stage: int, available_stage: int, deal_b24: DealCreate, alt: bool = False
    ) -> None:
        messages: list[str] = []
        for i in range(available_stage, current_stage):
            if alt:
                messages.append(CONDITION_MOVING_STAGE_ALT[i])
            else:
                messages.append(CONDITION_MOVING_STAGE[i])    
        link = (
            f"[url={self.bitrix_client.get_link(deal_b24.external_id)}]"
            f"{deal_b24.title}[/url]"
        )
        await self.bitrix_client.send_message_b24(
            deal_b24.assigned_by_id,
            f"Сделка {link}: {'; '.join(messages)}",
            # deal_b24.assigned_by_id, "; ".join(messages)
        )

    async def _handle_deal_with_invoice(
        self,
        deal_b24: DealCreate,
        deal_db: DealCreate | None,
        invoice: InvoiceCreate,
        changes: dict[str, dict[str, Any]] | None,
    ) -> bool:
        """Обработка сделки с выставленным счётом"""
        logger.info(f"Processing existing deal: {deal_b24.external_id}")

        return await self.deal_with_invoice_handler.handle_deal_with_invoice(
            deal_b24, deal_db, invoice, changes
        )

    def get_external_id(self, deal_b24: DealCreate) -> int | None:
        if not deal_b24.external_id:
            return None
        try:
            return int(deal_b24.external_id)
        except (ValueError, TypeError):
            logger.error(f"Invalid external_id format: {deal_b24.external_id}")
            return None

    async def _synchronize_deal_data(
        self,
        deal_b24: DealCreate,
        deal_db: DealCreate | None,
        changes: dict[str, dict[str, Any]] | None,
    ) -> bool:
        """Синхронизирует данные сделки между Bitrix24 и базой данных"""
        logger.info(f"Synchronizing deal data for {deal_b24.external_id}")
        try:
            deal_update = self.update_tracker.get_deal_update()
            # Обновляем данные в Bitrix24
            await self.bitrix_client.update(deal_update)

            # Обновляем или создаем запись в базе данных
            # Добавляем изменённые атрибуты.
            if changes:
                for key, change in changes.items():
                    if getattr(deal_update, key) is None:
                        setattr(deal_update, key, change["internal"])
                        # self.update_tracker.update_field(
                        #    key, change["internal"], deal_b24
                        # )
            if deal_db:
                await self.repo.update_entity(deal_update)
                logger.debug(
                    f"Updated deal {deal_b24.external_id} in database"
                )
            else:
                await self.repo.create_entity(deal_b24)
                logger.debug(
                    f"Created new deal {deal_b24.external_id} in database"
                )

            logger.info(
                f"Successfully synchronized deal {deal_b24.external_id}"
            )
            return True
        except Exception as e:
            logger.error(
                f"Failed to synchronize deal {deal_b24.external_id}: {str(e)}"
            )
            return False

    async def check_source(
        self,
        deal_b24: DealCreate,
        deal_db: DealCreate | None,
    ) -> bool:
        """Проверка и определение источника сделки"""
        try:
            needs_update = False
            creation_source_id = deal_b24.creation_source_id
            source_id = deal_b24.source_id
            type_id = deal_b24.type_id
            context: dict[str, Any] = {}
            if deal_db and deal_db.is_setting_source:
                creation_corr = CreationSourceEnum.from_value(
                    deal_db.creation_source_id
                )
                type_corr = DealTypeEnum.from_value(deal_db.type_id)
                source_corr = DealSourceEnum.from_value(deal_db.source_id)
            else:
                result = await identify_source(
                    deal_b24,
                    self.get_lead,
                    self.get_company,
                    self.get_comments,
                    context=context,
                )
                if "company" in context:
                    self.data_provider.set_cached_company(context["company"])
                creation_corr, type_corr, source_corr = result
                logger.info(
                    f"{deal_b24.title} - comparison of source changes:"
                    f"{CreationSourceEnum.get_display_name(creation_corr)}"
                    f":{creation_source_id}, "
                    f"{DealTypeEnum.get_display_name(type_corr)}:{type_id}, "
                    f"{DealSourceEnum.get_display_name(source_corr)}:"
                    f"{source_id}"
                )

            needs_update |= await self._update_field_if_needed(
                deal_b24,
                "creation_source_id",
                creation_source_id,
                creation_corr.value,
            )

            needs_update |= await self._update_field_if_needed(
                deal_b24,
                "source_id",
                source_id,
                source_corr.value,
            )

            needs_update |= await self._update_field_if_needed(
                deal_b24,
                "type_id",
                type_id,
                type_corr.value,
            )
            needs_update |= await self._handle_assignment(
                deal_b24, creation_corr, type_corr, deal_db
            )
            logger.debug(
                f"Source check for deal {deal_b24.external_id} completed, "
                f"updates needed: {needs_update}"
            )
            return needs_update
        except Exception as e:
            logger.error(
                f"Error identifying source for deal {deal_b24.external_id}: "
                f"{str(e)}"
            )
            raise

    async def _update_field_if_needed(
        self,
        deal_b24: DealCreate,
        field_name: str,
        current_value: Any,
        correct_value: Any,
    ) -> bool:
        """
        Обновляет поле сделки, если текущее значение отличается от корректного
        """
        if current_value != correct_value:
            self.update_tracker.update_field(
                field_name, correct_value, deal_b24
            )
            logger.info(
                f"Updated {field_name} from {current_value} to {correct_value}"
            )
            return True
        return False

    async def _handle_assignment(
        self,
        deal_b24: DealCreate,
        creation_source: CreationSourceEnum,
        type_corr: DealTypeEnum,
        deal_db: DealCreate | None,
    ) -> bool:
        """
        Обрабатывает назначение ответственного в зависимости от источника
        сделки
        """
        needs_update = False

        if (
            creation_source == CreationSourceEnum.AUTO
            and type_corr == DealTypeEnum.ONLINE_SALES
            and not deal_db
        ):
            if deal_b24.assigned_by_id != WEBSITE_CREATOR:
                self.update_tracker.update_field(
                    "assigned_by_id", WEBSITE_CREATOR, deal_b24
                )
                logger.info(
                    "Assigned to website creator for auto-created deal"
                )
        else:
            if not await self._check_active_manager(deal_b24.assigned_by_id):
                self.update_tracker.update_field(
                    "assigned_by_id", WEBSITE_CREATOR, deal_b24
                )
                logger.info(
                    "Reassigned to website creator due to inactive manager"
                )

        return needs_update

    async def _check_active_manager(self, manager_id: int) -> bool:
        """Проверка активных менеджеров"""
        logger.debug(f"Checking if manager {manager_id} is active")
        try:
            user_service = await self.repo.get_user_client()
            return await user_service.repo.is_activity_manager(manager_id)
        except Exception as e:
            logger.error(f"Failed to check manager {manager_id}: {str(e)}")
            return False

    async def get_lead(self, lead_id: int) -> LeadCreate | None:
        """Получение лида по ID"""
        logger.debug(f"Getting lead with ID: {lead_id}")
        try:
            lead_service = await self.repo.get_lead_client()
            return await lead_service.bitrix_client.get(lead_id)
        except Exception as e:
            logger.error(f"Failed to get lead {lead_id}: {str(e)}")
            return None

    async def get_company(self, company_id: int) -> CompanyCreate | None:
        """Получение компании по ID"""
        logger.debug(f"Getting company with ID: {company_id}")
        try:
            company_service = await self.repo.get_company_client()
            return await company_service.bitrix_client.get(company_id)
        except Exception as e:
            logger.error(f"Failed to get company {company_id}: {str(e)}")
            return None

    async def get_invoice(self, deal_id: int) -> InvoiceCreate | None:
        """Получение счёта по ID сделки"""
        logger.debug(f"Getting invoice for deal ID: {deal_id}")
        try:
            invoice_service = await self.repo.get_invoice_client()
            return await invoice_service.bitrix_client.get_invoice_by_deal_id(
                deal_id
            )
        except Exception as e:
            logger.error(f"Failed to get invoice of deal {deal_id}: {str(e)}")
            return None

    async def get_contact(self, contact_id: int) -> ContactCreate | None:
        """Получение контакта по ID"""
        logger.debug(f"Getting contact with ID: {contact_id}")
        try:
            contact_service = await self.repo.get_contact_client()
            return await contact_service.bitrix_client.get(contact_id)
        except Exception as e:
            logger.error(f"Failed to get contact {contact_id}: {str(e)}")
            return None

    async def get_comments(self, deal_id: int) -> str:
        """Получает комментарии сделки"""
        logger.debug(f"Getting comments for deal ID: {deal_id}")
        try:
            timeline_client = self.timeline_comments_bitrix_client
            comments_result = await timeline_client.get_comments_by_entity(
                "deal", deal_id
            )
            comments: list[str] = [
                comm.comment_entity
                for comm in comments_result.result
                if comm.comment_entity
            ]
            return "; ".join(comments)
        except Exception as e:
            logger.error(f"Failed to get comments deal {deal_id}: {str(e)}")
            return ""

    async def update_comments(
        self, comment: str, deal_b24: DealCreate
    ) -> bool:
        """Обновляет комментарии сделки"""
        logger.debug(f"Updating comments for deal {deal_b24.external_id}")
        try:
            comments_deal = deal_b24.comments
            comments_new = None
            if not comments_deal:
                comments_new = comment
            else:
                if comment in comments_deal:
                    return False
                comments_new = (
                    f"<div>{comments_deal}</div><div>{comment}<br></div>"
                )
                self.update_tracker.update_field(
                    "comments", comments_new, deal_b24
                )
            return True

        except Exception as e:
            logger.error(
                "Failed to update comments for deal "
                f"{deal_b24.external_id}: {str(e)}"
            )
            return False

    async def set_deal_source(
        self,
        user_id: str,
        key: str,
        deal_id: str,
        creation_source: str | None,
        source: str | None,
        type_deal: str | None,
    ) -> bool:
        try:
            return await self.deal_source_handler.set_deal_source(
                user_id, key, deal_id, creation_source, source, type_deal
            )
        except HTTPException:
            # Re-raise HTTP exceptions to be handled by FastAPI
            raise
        except Exception as e:
            logger.error(
                f"Error in process_deal_source: {str(e)}", exc_info=True
            )
            return False

    async def deal_processing(
        self,
        request: Request,
    ) -> JSONResponse:
        """
        Основной метод обработки вебхука сделки
        """
        # ADMIN_ID = 171
        try:
            webhook_payload = await self.webhook_service.process_webhook(
                request
            )

            deal_id = webhook_payload.deal_id
            if not deal_id:
                return self._success_response(
                    "Webhook received but no deal ID found",
                    webhook_payload.event,
                )

            if settings.WEB_HOOK_TEST and deal_id != settings.DEAL_ID_TEST:
                return self._success_response(
                    "Test mode: Webhook received but deal not test",
                    webhook_payload.event,
                )

            if webhook_payload.event == "ONCRMDEALDELETE":
                try:
                    await self.repo.set_deleted_in_bitrix(deal_id)
                except Exception:
                    ...
            # await self.bitrix_client.send_message_b24(
            #    ADMIN_ID,
            #    f"START NEW PROCESS DEAL ID: {deal_id} {webhook_payload.ts}",
            # )
            try:
                async with self.lock_service.acquire_deal_lock_with_retry(
                    deal_id,
                    timeout=self.retry_config["lock_timeout"],
                    max_retries=self.retry_config["max_retries"],
                    base_delay=self.retry_config["base_delay"],
                    max_delay=self.retry_config["max_delay"],
                    jitter=self.retry_config["jitter"],
                ):

                    success = await self.handle_deal(deal_id)

                    if success:
                        try:
                            ext_service = self.deal_ext_service
                            await ext_service.send_deal_processing_request(
                                deal_id, int(webhook_payload.ts)
                            )
                        except HTTPException as e:
                            logger.error(
                                f"Failed to send deal processing request for "
                                f"deal {deal_id}-{webhook_payload.ts}: "
                                f"{str(e)}"
                            )
                        return self._success_response(
                            f"Deal {deal_id} processed successfully",
                            webhook_payload.event,
                        )
                    else:
                        raise DealProcessingError(
                            f"Failed to process deal {deal_id}"
                        )

            except MaxRetriesExceededError:
                # Все попытки исчерпаны
                remain_time = await self.lock_service.get_remaining_lock_time(
                    deal_id
                )
                error_msg = (
                    f"Deal {deal_id} is still locked after "
                    f"{self.retry_config['max_retries']} retries"
                )
                if remain_time:
                    error_msg += f", lock expires in {remain_time:.1f}s"

                logger.warning(error_msg)
                return self._concurrent_processing_response(
                    deal_id, webhook_payload.event
                )

            except LockAcquisitionError as e:
                logger.warning(
                    f"Lock acquisition failed for deal {deal_id}: {e}"
                )
                return self._concurrent_processing_response(
                    deal_id, webhook_payload.event
                )

        except WebhookSecurityError as e:
            logger.warning(f"Webhook security error: {e}")
            return self._error_response(
                status.HTTP_401_UNAUTHORIZED,
                "Security validation failed",
                "Security error",
            )
        except WebhookValidationError as e:
            logger.warning(f"Webhook validation error: {e}")
            return self._error_response(
                status.HTTP_400_BAD_REQUEST,
                "Webhook validation failed",
                "Validation error",
            )
        except DealProcessingError as e:
            logger.error(f"Deal processing error: {e}")
            return self._error_response(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                "Deal processing failed",
                "Processing error",
            )
        except Exception as e:
            logger.error(f"Unexpected error in deal processing: {e}")
            return self._error_response(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                "Internal server error",
                "Unexpected error",
            )

    def _concurrent_processing_response(
        self, deal_id: int, event: str
    ) -> JSONResponse:
        """Ответ при параллельной обработке после исчерпания попыток"""
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "status": "skipped",
                "message": (
                    f"Deal {deal_id} is still being processed by another "
                    "worker"
                ),
                "event": event,
                "timestamp": time.time(),
                "suggestion": "Please try again later",
            },
        )

    async def update_processing_statuses(
        self, relative_time: datetime | None = None
    ) -> dict[str, int]:
        """Обновляет статусы обработки сделок"""
        try:
            status_service = self.deal_processing_status_service
            return await status_service.update_processing_statuses(
                relative_time
            )
        except Exception as e:
            logger.error(f"Error updating processing statuses: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update processing statuses: {str(e)}",
            )

    async def update_single_processing_status(
        self, deal_id: int, relative_time: datetime | None = None
    ) -> bool:
        """Обновляет статус обработки для одной сделки"""
        try:
            status_service = self.deal_processing_status_service
            return await status_service.update_single_deal_status(
                deal_id, relative_time
            )
        except Exception as e:
            logger.error(f"Error updating single processing status: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update single processing status: {str(e)}",
            )

    async def checking_deals(self, last_id: int = 0) -> tuple[int, bool]:
        """
        Функция обработки проверки всех сделок на удаление и воронку
        """
        current_last_id = last_id
        batch_number = 0

        logger.info("Начата проверка всех сделок.")
        try:
            while True:
                try:
                    deals = await self.repo.get_deals_batch(last_id=last_id)
                except Exception as e:
                    logger.error(
                        "Ошибка при получении пачки сделок (last_id=%s): %s",
                        last_id,
                        e,
                        exc_info=True,
                    )
                    raise

                if not deals:
                    logger.info("Все сделки обработаны.")
                    return current_last_id, True
                    # break

                logger.info(
                    "Обрабатывается пачка #%d, количество сделок: %d",
                    batch_number,
                    len(deals),
                )

                for deal in deals:
                    await self._process_deal_data(deal)
                    current_last_id = deal.external_id

                last_id = deals[-1].external_id
                batch_number += 1

                await asyncio.sleep(0.1)
            logger.info("Проверка сделок завершена успешно.")

        except Exception as e:
            logger.critical(
                "Критическая ошибка в процессе проверки сделок: %s",
                e,
                exc_info=True,
            )
            return current_last_id, False
            # raise

    async def _process_deal_data(self, deal: DealDB) -> None:
        """Обрабатывает данные одной сделки из БД."""
        external_id = deal.external_id
        logger.debug("Обработка сделки с external_id=%s", external_id)

        try:
            deal_b24 = await self.bitrix_client.get(external_id)
            await asyncio.sleep(1)  # соблюдение рейт-лимитов API

            if deal_b24.category_id != 0:
                logger.info(
                    "Обновление категории для сделки %s: новая категория %s",
                    external_id,
                    deal_b24.category_id,
                )
                await self._update_category_deal(
                    external_id, deal_b24.category_id
                )
            else:
                logger.debug(
                    "Сделка %s имеет категорию 0 — пропуск.", external_id
                )

        except BitrixApiError as e:
            if e.is_not_found_error():
                logger.info(
                    "Сделка %s не найдена в Б24 — помечена как удалённая.",
                    external_id,
                )
                await self.repo.set_deleted_in_bitrix(external_id)
            else:
                logger.error(
                    "Ошибка API Битрикс24 при обработке сделки %s: %s",
                    external_id,
                    e,
                    exc_info=True,
                )
                raise
        except Exception as e:
            logger.error(
                "Неожиданная ошибка при обработке сделки %s: %s",
                external_id,
                e,
                exc_info=True,
            )
            raise

    async def _update_category_deal(
        self, external_id: int, category_id: int
    ) -> None:
        """Обновляет категорию сделки в локальной БД."""
        try:
            data: dict[str, Any] = {
                "external_id": external_id,
                "category_id": category_id,
            }
            deal_update = DealUpdate(**data)
            await self.repo.update(deal_update)
            logger.debug(
                "Категория для сделки %s успешно обновлена в БД.", external_id
            )
        except Exception as e:
            logger.error(
                "Ошибка при обновлении категории сделки %s в БД: %s",
                external_id,
                e,
                exc_info=True,
            )
            raise

    async def send_notifications_overdue_deals(
        self,
        notification_scope: int = NotificationScopeEnum.SUPERVISOR,
        chat_supervisor: int = settings.CHAT_SUPERVISOR,
        type_chat_supervisor: bool = settings.TYPE_CHAT_SUPERVISOR,
    ) -> None:
        deal_processing_status_service = self.deal_processing_status_service
        await deal_processing_status_service.send_notifications_overdue_deals(
            notification_scope,
            chat_supervisor,
            type_chat_supervisor,
        )
