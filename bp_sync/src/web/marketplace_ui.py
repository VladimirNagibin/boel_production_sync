"""Веб-интерфейс раздела маркетплейсов (Jinja2 + httpx).

Страницы рендерятся на сервере через Jinja2, данные получают через
httpx-клиент из внутреннего API ``/api/v1/marketplaces``.
"""

import asyncio
import json
import math
import re
import uuid
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.templating import Jinja2Templates

from core.logger import logger
from core.settings import settings
from models.enums import (
    MarketplaceEnum,
    MarketProductStatusEnum,
    MarketProductSubstatusEnum,
)
from web.marketplace_auth import require_marketplace_auth

TEMPLATES_DIR = (
    Path(__file__).resolve().parent.parent / "templates" / "marketplace"
)
ASSETS_DIR = Path(__file__).resolve().parent.parent / "static" / "marketplace"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _asset_version() -> str:
    """Возвращает версию статики для сброса кэша браузера."""
    stamps: list[str] = []
    for name in ("app.css", "app.js"):
        try:
            stamps.append(str((ASSETS_DIR / name).stat().st_mtime_ns))
        except OSError:
            continue
    return max(stamps) if stamps else "1"


DISPLAY_TZ = ZoneInfo("Asia/Novosibirsk")
MONTHS_RU = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)

STATUS_TONES = {
    "in_sale": "success",
    "ready_for_sale": "info",
    "removed_from_sale": "warning",
    "archived": "neutral",
}
STATUS_COLORS = {
    "in_sale": "#10b981",
    "ready_for_sale": "#3b82f6",
    "removed_from_sale": "#f59e0b",
    "archived": "#94a3b8",
}
SUBSTATUS_TONES = {
    "errors": "danger",
    "needs_revision": "warning",
}

NAV_SECTIONS = [
    {
        "label": "Обзор",
        "items": [
            {
                "key": "dashboard",
                "label": "Главная",
                "href": "/marketplace/",
                "icon": "grid",
            },
        ],
    },
    {
        "label": "Каталог",
        "items": [
            {
                "key": "products",
                "label": "Товары",
                "href": "/marketplace/products",
                "icon": "box",
            },
            {
                "key": "onec_products",
                "label": "Товары 1С",
                "href": "/marketplace/onec-products",
                "icon": "database",
            },
            {
                "key": "stocks",
                "label": "Остатки",
                "href": "/marketplace/stocks",
                "icon": "layers",
                "soon": True,
            },
            {
                "key": "prices",
                "label": "Цены",
                "href": "/marketplace/prices",
                "icon": "tag",
                "soon": True,
            },
            {
                "key": "categories",
                "label": "Категории",
                "href": "/marketplace/categories",
                "icon": "tree",
                "soon": True,
            },
        ],
    },
    {
        "label": "Продажи",
        "items": [
            {
                "key": "orders",
                "label": "Заказы",
                "href": "/marketplace/orders",
                "icon": "receipt",
                "soon": True,
            },
            {
                "key": "analytics",
                "label": "Аналитика",
                "href": "/marketplace/analytics",
                "icon": "chart",
                "soon": True,
            },
            {
                "key": "promotion",
                "label": "Продвижение",
                "href": "/marketplace/promotion",
                "icon": "megaphone",
                "soon": True,
            },
        ],
    },
    {
        "label": "Управление",
        "items": [
            {
                "key": "accounts",
                "label": "Кабинеты",
                "href": "/marketplace/accounts",
                "icon": "store",
            },
            {
                "key": "settings",
                "label": "Настройки",
                "href": "/marketplace/settings",
                "icon": "settings",
                "soon": True,
            },
        ],
    },
]

PLACEHOLDERS: dict[str, dict[str, Any]] = {
    "stocks": {
        "title": "Остатки",
        "kicker": "FBO · FBS · rFBS",
        "description": (
            "Единый остаток по складам маркетплейсов и синхронизация с 1С. "
            "Раздел пока в разработке."
        ),
        "icon": "layers",
        "features": [
            "Остатки FBO, FBS и rFBS по складам и кабинетам",
            "Резервы, товары в пути и доступные к продаже остатки",
            "Автоматическое обновление остатков из 1С",
            "История изменений и контроль расхождений",
        ],
    },
    "prices": {
        "title": "Цены",
        "kicker": "Цены и скидки",
        "description": (
            "Контроль цен, скидок и ценовых индексов по всем кабинетам "
            "в одном месте. Раздел пока в разработке."
        ),
        "icon": "tag",
        "features": [
            "Цены продавца и цены с учётом акций",
            "Минимальные цены и ценовые индексы площадок",
            "Массовое изменение цен и плановая загрузка из 1С",
            "Правила ценообразования и контроль демпинга",
        ],
    },
    "orders": {
        "title": "Заказы",
        "kicker": "FBS · FBO · rFBS",
        "description": (
            "Заказы маркетплейсов, статусы отгрузки и связь со сделками "
            "Битрикс24. Раздел пока в разработке."
        ),
        "icon": "receipt",
        "features": [
            "Заказы и отправления Ozon, Wildberries и Яндекс Маркета",
            "Автоматическое создание сделок в Битрикс24",
            "Статусы сборки, отгрузки и трек-номера",
            "Проблемные заказы, отмены и возвраты",
        ],
    },
    "analytics": {
        "title": "Аналитика",
        "kicker": "Продажи и эффективность",
        "description": (
            "Выручка, заказы и маржинальность по кабинетам и товарам. "
            "Раздел пока в разработке."
        ),
        "icon": "chart",
        "features": [
            "Выручка, заказы и средний чек по дням",
            "Маржинальность с учётом комиссий и логистики",
            "ABC-анализ ассортимента и оборачиваемость",
            "Сравнение кабинетов и маркетплейсов",
        ],
    },
    "promotion": {
        "title": "Продвижение",
        "kicker": "Акции и реклама",
        "description": (
            "Акции, рекламные кампании и показатели эффективности "
            "продвижения. Раздел пока в разработке."
        ),
        "icon": "megaphone",
        "features": [
            "Участие в акциях и распродажах площадок",
            "Ставки, бюджеты и рекламные кампании",
            "ДРР, показы, клики и окупаемость",
            "Стоп-листы и лимиты по товарам",
        ],
    },
    "categories": {
        "title": "Категории",
        "kicker": "Дерево категорий",
        "description": (
            "Дерево категорий и типов товаров маркетплейсов для привязки "
            "карточек. Раздел пока в разработке."
        ),
        "icon": "tree",
        "features": [
            "Дерево категорий Ozon, Wildberries и Яндекс Маркета",
            "Языки и версии дерева категорий",
            "Привязка товаров к категориям и типам",
            "Поиск по категориям и обязательным атрибутам",
        ],
    },
    "settings": {
        "title": "Настройки",
        "kicker": "Кабинеты и правила",
        "description": (
            "Кабинеты, правила синхронизации и соответствие складов. "
            "Раздел пока в разработке."
        ),
        "icon": "settings",
        "features": [
            "Кабинеты, API-ключи и назначения доступов",
            "Расписание и правила синхронизации",
            "Соответствие складов маркетплейсов складам 1С",
            "Уведомления об ошибках обмена",
        ],
    },
}


def _parse_dt(value: Any) -> datetime | None:
    """Разбирает ISO-дату или datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(
                value.strip().replace("Z", "+00:00")
            )
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def format_datetime(value: Any) -> str:
    """Форматирует дату для интерфейса."""
    parsed = _parse_dt(value)
    if parsed is None:
        return "—"
    return parsed.astimezone(DISPLAY_TZ).strftime("%d.%m.%Y, %H:%M")


def format_date(value: Any) -> str:
    """Форматирует дату без времени."""
    parsed = _parse_dt(value)
    if parsed is None:
        return "—"
    return parsed.astimezone(DISPLAY_TZ).strftime("%d.%m.%Y")


def timeago(value: Any) -> str:
    """Возвращает относительное время."""
    parsed = _parse_dt(value)
    if parsed is None:
        return "—"
    now = datetime.now(timezone.utc)
    delta = now - parsed.astimezone(timezone.utc)
    seconds = max(0, int(delta.total_seconds()))
    if seconds < 60:
        return "только что"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} мин назад"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} ч назад"
    days = hours // 24
    if days < 7:
        return f"{days} дн назад"
    return parsed.astimezone(DISPLAY_TZ).strftime("%d.%m.%Y")


def format_number(value: Any) -> str:
    """Форматирует число с пробелами между разрядами."""
    try:
        return f"{int(value):,}".replace(",", " ")
    except (TypeError, ValueError):
        return str(value)


def format_percent(value: Any) -> str:
    """Форматирует процент."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number.is_integer():
        return f"{int(number)}%"
    return f"{number:.1f}%".replace(".", ",")


templates.env.filters["format_datetime"] = format_datetime
templates.env.filters["format_date"] = format_date
templates.env.filters["timeago"] = timeago
templates.env.filters["format_number"] = format_number
templates.env.filters["format_percent"] = format_percent

marketplace_ui_router = APIRouter(
    prefix="/marketplace",
    dependencies=[Depends(require_marketplace_auth)],
)


def _today_label() -> str:
    """Возвращает сегодняшнюю дату на русском."""
    now = datetime.now(DISPLAY_TZ)
    return f"{now.day} {MONTHS_RU[now.month - 1]} {now.year}"


def _base_context(
    request: Request,
    page: str,
    page_title: str,
    *,
    primary_account: dict[str, Any] | None = None,
    last_sync: Any = None,
    **extra: Any,
) -> dict[str, Any]:
    """Формирует базовый контекст шаблона."""
    context: dict[str, Any] = {
        "request": request,
        "page": page,
        "page_title": page_title,
        "nav_sections": NAV_SECTIONS,
        "today_label": _today_label(),
        "primary_account": primary_account,
        "last_sync": last_sync,
        "last_sync_ago": timeago(last_sync) if last_sync else None,
        "asset_version": _asset_version(),
        "marketplace_user": (
            getattr(request.state, "marketplace_user", None)
            or settings.USER_ADMIN
        ),
    }
    context.update(extra)
    return context


def _api_client(request: Request) -> httpx.AsyncClient:
    """Создаёт httpx-клиент к внутреннему API приложения."""
    transport = httpx.ASGITransport(app=request.app)
    return httpx.AsyncClient(
        transport=transport,
        base_url="http://marketplace.internal",
        headers={"X-API-Key": settings.BITRIX_CLIENT_SECRET},
        timeout=20.0,
    )


def _pick_primary_account(
    accounts: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Выбирает основной активный кабинет для шапки."""
    for account in accounts:
        if account.get("is_active"):
            return account
    return accounts[0] if accounts else None


def _enrich_product(item: dict[str, Any]) -> dict[str, Any]:
    """Добавляет к товару поля для отображения в интерфейсе."""
    status_group = item.get("status_group") or "ready_for_sale"
    substatus = item.get("status_substatus")
    variants = item.get("variants") or []
    sku = item.get("marketplace_sku")
    if not sku:
        for variant in variants:
            if not isinstance(variant, dict):
                continue
            sku = variant.get("marketplace_sku") or variant.get(
                "external_variant_id"
            )
            if sku:
                break
    errors = item.get("errors") or []
    problem_text = ""
    if errors and isinstance(errors[0], dict):
        first_error = errors[0]
        texts = first_error.get("texts")
        if isinstance(texts, dict):
            problem_text = str(
                texts.get("description")
                or texts.get("short_description")
                or texts.get("message")
                or ""
            ).strip()
        if not problem_text:
            problem_text = str(first_error.get("message") or "").strip()
    updated_at = item.get("source_updated_at") or item.get("last_synced_at")
    return {
        **item,
        "status_label": MarketProductStatusEnum.get_display_name(status_group),
        "status_tone": STATUS_TONES.get(status_group, "neutral"),
        "substatus_label": (
            MarketProductSubstatusEnum.get_display_name(substatus)
            if substatus
            else ""
        ),
        "substatus_tone": (
            SUBSTATUS_TONES.get(substatus, "neutral") if substatus else ""
        ),
        "sku_display": str(sku) if sku else "—",
        "brand_display": item.get("brand") or "Без бренда",
        "problem_text": problem_text,
        "updated_at": updated_at,
        "updated_label": timeago(updated_at),
        "is_archived": bool(item.get("is_archived")),
        "is_autoarchived": bool(item.get("is_autoarchived")),
    }


def _enrich_onec_product(item: dict[str, Any]) -> dict[str, Any]:
    """Дополняет товар 1С данными для отображения в интерфейсе."""
    links_view: list[dict[str, Any]] = []
    for link in item.get("links") or []:
        if not isinstance(link, dict):
            continue
        marketplace = str(link.get("marketplace") or "")
        links_view.append(
            {
                **link,
                "marketplace_label": MarketplaceEnum.get_display_name(
                    marketplace
                ),
            }
        )
    group_name = str(item.get("group_name") or "").strip()
    group_code = str(item.get("group_code") or "").strip()
    return {
        **item,
        "group_display": group_name or "Без группы",
        "group_code_display": group_code or "—",
        "links_view": links_view,
        "links_count": len(links_view),
    }


def _valid_account_id(value: str) -> str:
    """Возвращает UUID-строку или пустую строку."""
    if not value:
        return ""
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return ""


def _clean_html_text(value: Any) -> str:
    """Убирает HTML-разметку из описания товара."""
    if not value:
        return ""
    text = unescape(str(value))
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>", "\n\n", text)
    text = re.sub(r"(?i)</(div|li|tr)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _attribute_values_text(attribute: dict[str, Any]) -> list[str]:
    """Возвращает значения характеристики в виде списка строк."""
    values: list[str] = []
    raw_values = attribute.get("values")
    if isinstance(raw_values, list):
        for item in raw_values:
            if isinstance(item, dict):
                value = item.get("value")
                if value is None:
                    value = item.get("name")
                if value is None:
                    value = item.get("dictionary_value_id")
            else:
                value = item
            if value is None:
                continue
            text = _clean_html_text(value)
            if text and text not in values:
                values.append(text)
    return values


def _prepare_attributes(
    attributes: list[dict[str, Any]] | Any,
) -> list[dict[str, Any]]:
    """Готовит характеристики товара для страницы детали."""
    prepared: list[dict[str, Any]] = []
    if not isinstance(attributes, list):
        return prepared
    for index, attribute in enumerate(attributes):
        if not isinstance(attribute, dict):
            continue
        raw_id = attribute.get("id")
        attribute_id = str(raw_id) if raw_id is not None else "—"
        raw_name = str(attribute.get("name") or "").strip()
        values = _attribute_values_text(attribute)
        prepared.append(
            {
                "index": index,
                "id": attribute_id,
                "name": raw_name or f"Характеристика #{attribute_id}",
                "has_name": bool(raw_name),
                "values": values,
                "value_text": ", ".join(values) if values else "—",
            }
        )
    prepared.sort(
        key=lambda item: (
            not item["has_name"],
            str(item["name"]).lower(),
            str(item["id"]),
        )
    )
    return prepared


def _prepare_errors(errors: Any) -> list[dict[str, Any]]:
    """Готовит ошибки и замечания карточки для отображения."""
    prepared: list[dict[str, Any]] = []
    if not isinstance(errors, list):
        return prepared
    for error in errors:
        if not isinstance(error, dict):
            continue
        texts = error.get("texts")
        text = ""
        attribute_name = ""
        if isinstance(texts, dict):
            text = str(
                texts.get("description")
                or texts.get("short_description")
                or texts.get("message")
                or ""
            ).strip()
            attribute_name = str(texts.get("attribute_name") or "").strip()
        if not text:
            text = str(error.get("message") or "").strip()
        if not text:
            text = json.dumps(error, ensure_ascii=False)
        level = str(error.get("level") or "").upper()
        is_warning = level == "ERROR_LEVEL_WARNING"
        prepared.append(
            {
                "level": level,
                "level_label": "Предупреждение" if is_warning else "Ошибка",
                "tone": "warning" if is_warning else "danger",
                "text": text,
                "attribute_name": attribute_name,
                "code": error.get("code"),
                "fields": error.get("fields") or [],
            }
        )
    return prepared


def _prepare_availabilities(items: Any) -> list[dict[str, Any]]:
    """Готовит данные о доступности SKU для отображения."""
    labels = {
        "AVAILABLE": "Доступен",
        "HIDDEN": "Скрыт",
        "UNAVAILABLE": "Недоступен",
    }
    prepared: list[dict[str, Any]] = []
    if not isinstance(items, list):
        return prepared
    for item in items:
        if not isinstance(item, dict):
            continue
        availability = str(item.get("availability") or "").upper()
        reasons: list[str] = []
        for reason in item.get("reasons") or []:
            if not isinstance(reason, dict):
                continue
            human = reason.get("human_text")
            if isinstance(human, dict):
                text = str(human.get("text") or "").strip()
            else:
                text = ""
            if not text:
                text = str(reason.get("text") or "").strip()
            if text and text not in reasons:
                reasons.append(text)
        prepared.append(
            {
                "sku": item.get("sku") or "—",
                "source": str(item.get("source") or "—").upper(),
                "availability": availability,
                "availability_label": labels.get(
                    availability, availability or "Неизвестно"
                ),
                "tone": {
                    "AVAILABLE": "success",
                    "HIDDEN": "warning",
                    "UNAVAILABLE": "danger",
                }.get(availability, "neutral"),
                "reasons": reasons,
            }
        )
    return prepared


def _yes_no(value: Any) -> str:
    """Возвращает «Да», «Нет» или «—» для булева флага."""
    if value is None:
        return "—"
    return "Да" if bool(value) else "Нет"


def _prepare_detail_product(
    item: dict[str, Any],
    account: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Дополняет карточку товара данными для страницы детали."""
    product = _enrich_product(item)
    images: list[str] = []
    for url in [item.get("primary_image_url"), *(item.get("images") or [])]:
        if isinstance(url, str) and url.strip() and url not in images:
            images.append(url.strip())
    attributes = _prepare_attributes(item.get("attributes"))
    description_text = _clean_html_text(item.get("description"))
    if not description_text:
        for attribute in attributes:
            if attribute.get("id") == "4191" and attribute["values"]:
                description_text = _clean_html_text(attribute["values"][0])
                break

    raw_payload = item.get("payload")
    payload: dict[str, Any] = (
        raw_payload if isinstance(raw_payload, dict) else {}
    )
    length = item.get("length_cm")
    width = item.get("width_cm")
    height = item.get("height_cm")
    dimension_parts = [
        ("%.2f" % float(value)).rstrip("0").rstrip(".")
        for value in (length, width, height)
        if isinstance(value, (int, float))
    ]
    dimensions_display = (
        " × ".join(dimension_parts) + " см" if dimension_parts else "—"
    )
    weight = item.get("weight_kg")
    weight_display = (
        f"{float(weight):.3f}".rstrip("0").rstrip(".") + " кг"
        if isinstance(weight, (int, float))
        else "—"
    )
    variants_view: list[dict[str, Any]] = []
    for variant in item.get("variants") or []:
        if not isinstance(variant, dict):
            continue
        barcodes = [
            str(code).strip()
            for code in variant.get("barcodes") or []
            if str(code).strip()
        ]
        variants_view.append(
            {
                **variant,
                "barcodes": barcodes,
                "barcodes_display": ", ".join(barcodes) if barcodes else "—",
                "sku_display": variant.get("marketplace_sku")
                or variant.get("external_variant_id")
                or "—",
                "payload_json": json.dumps(
                    variant.get("payload") or {},
                    ensure_ascii=False,
                    indent=2,
                ),
            }
        )

    marketplace = item.get("marketplace")
    try:
        marketplace_label = MarketplaceEnum.get_display_name(str(marketplace))
    except Exception:
        marketplace_label = str(marketplace or "—")

    account_name = "—"
    account_meta = ""
    if account:
        account_name = str(account.get("name") or "—")
        account_meta = " · ".join(
            part
            for part in (
                account.get("marketplace_label"),
                account.get("purpose_label"),
            )
            if part
        )

    product.update(
        {
            "marketplace_label": marketplace_label,
            "account_name": account_name,
            "account_meta": account_meta,
            "images_all": images,
            "description_text": description_text,
            "attributes_view": attributes,
            "attributes_count": len(attributes),
            "errors_view": _prepare_errors(item.get("errors")),
            "errors_count": len(item.get("errors") or []),
            "availabilities_view": _prepare_availabilities(
                item.get("availabilities")
            ),
            "dimensions_display": dimensions_display,
            "weight_display": weight_display,
            "payload_json": json.dumps(payload, ensure_ascii=False, indent=2),
            "variants_view": variants_view,
            "category_external_display": (
                f"{payload.get('description_category_id') or '—'}"
                f" / {payload.get('type_id') or '—'}"
            ),
            "has_price_display": _yes_no(item.get("has_price")),
            "has_stock_display": _yes_no(item.get("has_stock")),
            "requires_marking_display": _yes_no(item.get("requires_marking")),
            "is_adult_display": _yes_no(item.get("is_adult")),
            "is_archived_display": _yes_no(item.get("is_archived")),
            "is_autoarchived_display": _yes_no(item.get("is_autoarchived")),
            "is_active_display": _yes_no(item.get("is_active")),
            "status_is_created_display": _yes_no(
                item.get("status_is_created")
            ),
            "box_count_display": (
                str(item.get("box_count"))
                if item.get("box_count") is not None
                else "—"
            ),
        }
    )
    return product


@marketplace_ui_router.get("/", name="marketplace_dashboard")
async def marketplace_dashboard(request: Request) -> Any:
    """Главная страница: статистика синхронизаций и продаж."""
    overview: dict[str, Any] | None = None
    accounts: list[dict[str, Any]] = []
    load_error: str | None = None
    try:
        async with _api_client(request) as client:
            overview_response, accounts_response = await asyncio.gather(
                client.get("/api/v1/marketplaces/overview"),
                client.get("/api/v1/marketplaces/accounts"),
            )
            overview_response.raise_for_status()
            accounts_response.raise_for_status()
            overview = overview_response.json()
            accounts = accounts_response.json().get("accounts", [])
    except Exception:
        logger.exception("Ошибка загрузки обзора маркетплейсов")
        load_error = (
            "Не удалось загрузить данные обзора. "
            "Обновите страницу или проверьте соединение."
        )

    primary_account = _pick_primary_account(accounts)
    products = (overview or {}).get("products", {})
    statuses = [dict(item) for item in products.get("statuses", [])]
    for status in statuses:
        status["color"] = STATUS_COLORS.get(status["value"], "#94a3b8")
        status["tone"] = STATUS_TONES.get(status["value"], "neutral")
    substatuses = products.get("substatuses", [])
    status_by = {item["value"]: item for item in statuses}
    substatus_by = {item["value"]: item for item in substatuses}

    in_sale = status_by.get("in_sale", {})
    ready = status_by.get("ready_for_sale", {})
    archived = status_by.get("archived", {})
    autoarchived_count = int(products.get("autoarchived", 0) or 0)
    archived_sub = f"{format_number(archived.get('count', 0))} в архиве"
    if autoarchived_count:
        archived_sub = (
            f"{archived_sub} · "
            f"{format_number(autoarchived_count)} автоархив"
        )
    errors_count = int(substatus_by.get("errors", {}).get("count", 0))
    revision_count = int(
        substatus_by.get("needs_revision", {}).get("count", 0)
    )
    attention_count = errors_count + revision_count

    kpis = [
        {
            "label": "Товаров в каталоге",
            "value": format_number(products.get("total", 0)),
            "sub": archived_sub,
            "href": "/marketplace/products",
            "tone": "accent",
            "icon": "box",
        },
        {
            "label": "В продаже",
            "value": format_number(in_sale.get("count", 0)),
            "sub": f"{format_percent(in_sale.get('percent', 0))} каталога",
            "href": "/marketplace/products?status_group=in_sale",
            "tone": "success",
            "icon": "trend",
        },
        {
            "label": "Готовы к продаже",
            "value": format_number(ready.get("count", 0)),
            "sub": f"{format_percent(ready.get('percent', 0))} каталога",
            "href": "/marketplace/products?status_group=ready_for_sale",
            "tone": "info",
            "icon": "clock",
        },
        {
            "label": "Требуют внимания",
            "value": format_number(attention_count),
            "sub": (
                f"Ошибки {errors_count} · " f"На доработку {revision_count}"
            ),
            "href": "/marketplace/products?status_substatus=errors",
            "tone": "danger" if attention_count else "neutral",
            "icon": "alert",
        },
    ]

    donut_parts: list[str] = []
    cumulative = 0.0
    status_legend: list[dict[str, Any]] = []
    for status in statuses:
        count = int(status.get("count", 0))
        if count <= 0:
            continue
        start = cumulative
        cumulative = min(100.0, cumulative + float(status.get("percent", 0)))
        donut_parts.append(f"{status['color']} {start:.2f}% {cumulative:.2f}%")
        status_legend.append(status)
    donut_style = (
        f"background: conic-gradient({', '.join(donut_parts)});"
        if donut_parts
        else "background: conic-gradient(#e2e8f0 0 100%);"
    )

    recent_products = []
    for item in (overview or {}).get("recent_products", []):
        enriched = _enrich_product(item)
        enriched["status_label"] = item.get(
            "status_label", enriched["status_label"]
        )
        if item.get("substatus_label"):
            enriched["substatus_label"] = item["substatus_label"]
        recent_products.append(enriched)

    context = _base_context(
        request,
        "dashboard",
        "Главная",
        primary_account=primary_account,
        last_sync=(overview or {}).get("accounts", {}).get("last_synced_at"),
        overview=overview,
        products=products,
        categories=(overview or {}).get("categories", {}),
        warehouses_count=(overview or {}).get("warehouses_count", 0),
        accounts_summary=(overview or {}).get("accounts", {}),
        accounts=accounts,
        kpis=kpis,
        statuses=statuses,
        status_legend=status_legend,
        substatuses=substatuses,
        donut_style=donut_style,
        sales=(overview or {}).get("sales", {}),
        recent_products=recent_products,
        load_error=load_error,
    )
    return templates.TemplateResponse(request, "dashboard.html", context)


@marketplace_ui_router.get("/products", name="marketplace_products")
async def marketplace_products(
    request: Request,
    search: str = Query(default=""),
    marketplace: str = Query(default=""),
    account_id: str = Query(default=""),
    status_group: str = Query(default=""),
    status_substatus: str = Query(default=""),
    is_autoarchived: str = Query(default=""),
    page: int = Query(default=1, ge=1),
) -> Any:
    """Страница товаров с поиском, фильтрами и пагинацией."""
    valid_marketplaces = {item.value for item in MarketplaceEnum}
    valid_statuses = {item.value for item in MarketProductStatusEnum}
    valid_substatuses = {item.value for item in MarketProductSubstatusEnum}
    filter_values = {
        "search": search.strip(),
        "marketplace": (
            marketplace if marketplace in valid_marketplaces else ""
        ),
        "account_id": _valid_account_id(account_id),
        "status_group": (
            status_group if status_group in valid_statuses else ""
        ),
        "status_substatus": (
            status_substatus if status_substatus in valid_substatuses else ""
        ),
        "is_autoarchived": (
            is_autoarchived if is_autoarchived in {"true", "false"} else ""
        ),
    }
    limit = 24
    current_page = max(1, page)
    offset = (current_page - 1) * limit
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    for key, value in filter_values.items():
        if value:
            params[key] = value

    accounts: list[dict[str, Any]] = []
    products_data: dict[str, Any] = {}
    load_error: str | None = None
    try:
        async with _api_client(request) as client:
            products_response, accounts_response = await asyncio.gather(
                client.get("/api/v1/marketplaces/products", params=params),
                client.get("/api/v1/marketplaces/accounts"),
            )
            products_response.raise_for_status()
            accounts_response.raise_for_status()
            products_data = products_response.json()
            accounts = accounts_response.json().get("accounts", [])
    except Exception:
        logger.exception("Ошибка загрузки товаров маркетплейсов")
        load_error = (
            "Не удалось загрузить товары. Попробуйте обновить страницу."
        )

    total = int(products_data.get("total", 0) or 0)
    total_pages = max(1, math.ceil(total / limit))
    if current_page > total_pages:
        current_page = total_pages
    enriched_products = [
        _enrich_product(item) for item in products_data.get("products", [])
    ]
    base_query: dict[str, str] = {
        key: value for key, value in filter_values.items() if value
    }

    def _page_url(number: int) -> str:
        query: dict[str, Any] = dict(base_query)
        query["page"] = number
        return f"/marketplace/products?{urlencode(query)}"

    page_numbers = list(
        range(
            max(1, current_page - 2),
            min(total_pages, current_page + 2) + 1,
        )
    )
    context = _base_context(
        request,
        "products",
        "Товары",
        primary_account=_pick_primary_account(accounts),
        load_error=load_error,
        products=enriched_products,
        accounts=accounts,
        total=total,
        current_page=current_page,
        total_pages=total_pages,
        page_numbers=page_numbers,
        page_url=_page_url,
        prev_url=_page_url(current_page - 1) if current_page > 1 else None,
        next_url=(
            _page_url(current_page + 1) if current_page < total_pages else None
        ),
        filter_values=filter_values,
        marketplaces=[
            {
                "value": item.value,
                "label": MarketplaceEnum.get_display_name(item.value),
            }
            for item in MarketplaceEnum
        ],
        status_options=[
            {
                "value": item.value,
                "label": MarketProductStatusEnum.get_display_name(item.value),
            }
            for item in MarketProductStatusEnum
        ],
        substatus_options=[
            {
                "value": item.value,
                "label": MarketProductSubstatusEnum.get_display_name(
                    item.value
                ),
            }
            for item in MarketProductSubstatusEnum
        ],
    )
    return templates.TemplateResponse(request, "products.html", context)


@marketplace_ui_router.get("/onec-products", name="marketplace_onec_products")
async def marketplace_onec_products(
    request: Request,
    search: str = Query(default=""),
    group_code: str = Query(default=""),
    page: int = Query(default=1, ge=1),
) -> Any:
    """Страница товаров 1С и их связей с маркетплейсами."""
    filter_values = {
        "search": search.strip(),
        "group_code": group_code.strip(),
    }
    limit = 24
    current_page = max(1, page)
    offset = (current_page - 1) * limit
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    for key, value in filter_values.items():
        if value:
            params[key] = value

    accounts: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    products_data: dict[str, Any] = {}
    load_error: str | None = None
    try:
        async with _api_client(request) as client:
            (
                products_response,
                groups_response,
                accounts_response,
            ) = await asyncio.gather(
                client.get("/api/v1/onec/products", params=params),
                client.get(
                    "/api/v1/onec/groups",
                    params={"limit": 1000},
                ),
                client.get("/api/v1/marketplaces/accounts"),
            )
            products_response.raise_for_status()
            groups_response.raise_for_status()
            accounts_response.raise_for_status()
            products_data = products_response.json()
            groups = groups_response.json().get("groups", [])
            accounts = accounts_response.json().get("accounts", [])
    except Exception:
        logger.exception("Ошибка загрузки товаров 1С")
        load_error = (
            "Не удалось загрузить товары 1С. Попробуйте обновить страницу."
        )

    total = int(products_data.get("total", 0) or 0)
    total_pages = max(1, math.ceil(total / limit))
    if current_page > total_pages:
        current_page = total_pages
    products = [
        _enrich_onec_product(item)
        for item in products_data.get("products", [])
    ]
    base_query: dict[str, str] = {
        key: value for key, value in filter_values.items() if value
    }

    def _page_url(number: int) -> str:
        query: dict[str, Any] = dict(base_query)
        query["page"] = number
        return f"/marketplace/onec-products?{urlencode(query)}"

    page_numbers = list(
        range(
            max(1, current_page - 2),
            min(total_pages, current_page + 2) + 1,
        )
    )
    sync_values = [
        str(item["last_sync_at"])
        for item in accounts
        if item.get("last_sync_at")
    ]
    last_sync = max(sync_values) if sync_values else None
    context = _base_context(
        request,
        "onec_products",
        "Товары 1С",
        primary_account=_pick_primary_account(accounts),
        last_sync=last_sync,
        load_error=load_error,
        products=products,
        groups=groups,
        filter_values=filter_values,
        total=total,
        current_page=current_page,
        total_pages=total_pages,
        page_numbers=page_numbers,
        page_url=_page_url,
        prev_url=_page_url(current_page - 1) if current_page > 1 else None,
        next_url=(
            _page_url(current_page + 1) if current_page < total_pages else None
        ),
    )
    return templates.TemplateResponse(request, "onec_products.html", context)


@marketplace_ui_router.get(
    "/products/{product_id}", name="marketplace_product_detail"
)
async def marketplace_product_detail(
    request: Request,
    product_id: str,
) -> Any:
    """Страница отдельного товара со всеми свойствами."""
    product_uuid: str | None = None
    try:
        product_uuid = str(uuid.UUID(product_id))
    except ValueError:
        product_uuid = None

    product: dict[str, Any] | None = None
    accounts: list[dict[str, Any]] = []
    load_error: str | None = None
    if product_uuid is None:
        load_error = "Товар не найден"
    else:
        try:
            async with _api_client(request) as client:
                product_response, accounts_response = await asyncio.gather(
                    client.get(
                        f"/api/v1/marketplaces/products/{product_uuid}"
                    ),
                    client.get("/api/v1/marketplaces/accounts"),
                )
            if accounts_response.status_code == 200:
                accounts = accounts_response.json().get("accounts", [])
            if product_response.status_code == 404:
                load_error = "Товар не найден"
            else:
                product_response.raise_for_status()
                product = product_response.json()
        except Exception:
            logger.exception("Ошибка загрузки карточки товара")
            load_error = (
                "Не удалось загрузить карточку товара. "
                "Попробуйте обновить страницу."
            )

    primary_account = _pick_primary_account(accounts)
    account = None
    if product:
        account = next(
            (
                item
                for item in accounts
                if str(item.get("id")) == str(product.get("account_id"))
            ),
            None,
        )
    detail_product = (
        _prepare_detail_product(product, account) if product else None
    )
    sync_values = [
        str(item["last_sync_at"])
        for item in accounts
        if item.get("last_sync_at")
    ]
    last_sync = (
        max(sync_values)
        if sync_values
        else (product or {}).get("last_synced_at")
    )
    context = _base_context(
        request,
        "products",
        "Карточка товара",
        primary_account=primary_account,
        last_sync=last_sync,
        product=detail_product,
    )
    context["load_error"] = load_error
    return templates.TemplateResponse(
        request,
        "product_detail.html",
        context,
        status_code=200 if detail_product else 404,
    )


@marketplace_ui_router.get("/accounts", name="marketplace_accounts")
async def marketplace_accounts(request: Request) -> Any:
    """Страница кабинетов маркетплейсов."""
    accounts: list[dict[str, Any]] = []
    load_error: str | None = None
    try:
        async with _api_client(request) as client:
            response = await client.get("/api/v1/marketplaces/accounts")
            response.raise_for_status()
            accounts = response.json().get("accounts", [])
    except Exception:
        logger.exception("Ошибка загрузки кабинетов маркетплейсов")
        load_error = "Не удалось загрузить список кабинетов."

    primary_account = _pick_primary_account(accounts)
    sync_values = [
        str(account["last_sync_at"])
        for account in accounts
        if account.get("last_sync_at")
    ]
    last_sync = max(sync_values) if sync_values else None
    context = _base_context(
        request,
        "accounts",
        "Кабинеты",
        primary_account=primary_account,
        last_sync=last_sync,
        accounts=accounts,
        load_error=load_error,
        active_count=sum(1 for item in accounts if item.get("is_active")),
    )
    return templates.TemplateResponse(request, "accounts.html", context)


async def _render_placeholder(request: Request, key: str) -> Any:
    """Рендерит страницу-заглушку раздела."""
    config = PLACEHOLDERS[key]
    context = _base_context(
        request,
        key,
        config["title"],
        placeholder=config,
    )
    return templates.TemplateResponse(request, "placeholder.html", context)


@marketplace_ui_router.get("/stocks", name="marketplace_stocks")
async def marketplace_stocks(request: Request) -> Any:
    """Заглушка раздела «Остатки»."""
    return await _render_placeholder(request, "stocks")


@marketplace_ui_router.get("/prices", name="marketplace_prices")
async def marketplace_prices(request: Request) -> Any:
    """Заглушка раздела «Цены»."""
    return await _render_placeholder(request, "prices")


@marketplace_ui_router.get("/orders", name="marketplace_orders")
async def marketplace_orders(request: Request) -> Any:
    """Заглушка раздела «Заказы»."""
    return await _render_placeholder(request, "orders")


@marketplace_ui_router.get("/analytics", name="marketplace_analytics")
async def marketplace_analytics(request: Request) -> Any:
    """Заглушка раздела «Аналитика»."""
    return await _render_placeholder(request, "analytics")


@marketplace_ui_router.get("/promotion", name="marketplace_promotion")
async def marketplace_promotion(request: Request) -> Any:
    """Заглушка раздела «Продвижение»."""
    return await _render_placeholder(request, "promotion")


@marketplace_ui_router.get("/categories", name="marketplace_categories")
async def marketplace_categories(request: Request) -> Any:
    """Заглушка раздела «Категории»."""
    return await _render_placeholder(request, "categories")


@marketplace_ui_router.get("/settings", name="marketplace_settings")
async def marketplace_settings(request: Request) -> Any:
    """Заглушка раздела «Настройки»."""
    return await _render_placeholder(request, "settings")
