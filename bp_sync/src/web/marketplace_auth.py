"""Аутентификация веб-страниц раздела маркетплейсов.

Используется учётная запись администратора из настроек приложения
(``USER_ADMIN`` / ``PASS_ADMIN``). После входа выдаётся подписанный JWT
в HttpOnly-cookie; срок действия и привязка к текущим учётным данным
проверяются на каждом запросе.
"""

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import (
    APIRouter,
    Form,
    HTTPException,
    Query,
    Request,
    status,
)
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt

from core.logger import logger
from core.settings import settings

COOKIE_NAME = "marketplace_session"
TOKEN_SCOPE = "marketplace"
TEMPLATES_DIR = (
    Path(__file__).resolve().parent.parent / "templates" / "marketplace"
)
ASSETS_DIR = Path(__file__).resolve().parent.parent / "static" / "marketplace"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
marketplace_auth_router = APIRouter(
    prefix="/marketplace",
    tags=["marketplace_auth"],
)


def _asset_version() -> str:
    """Возвращает версию статики для сброса кэша браузера."""
    stamps: list[str] = []
    for name in ("app.css", "app.js"):
        try:
            stamps.append(str((ASSETS_DIR / name).stat().st_mtime_ns))
        except OSError:
            continue
    return max(stamps) if stamps else "1"


def _session_ttl_seconds() -> int:
    """Возвращает время жизни сессии маркетплейсов в секундах."""
    hours = max(1, int(settings.MARKETPLACE_SESSION_TTL_HOURS))
    return hours * 60 * 60


def _credentials_version() -> str:
    """Отпечаток текущих учётных данных для отзыва старых сессий."""
    material = f"{settings.USER_ADMIN}:{settings.PASS_ADMIN}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:24]


def _credentials_valid(username: str, password: str) -> bool:
    """Проверяет логин и пароль администратора без утечки по времени."""
    username_ok = hmac.compare_digest(
        username.strip().encode("utf-8"),
        settings.USER_ADMIN.encode("utf-8"),
    )
    password_ok = hmac.compare_digest(
        password.encode("utf-8"),
        settings.PASS_ADMIN.encode("utf-8"),
    )
    return username_ok and password_ok


def _create_token(username: str) -> str:
    """Создаёт подписанный JWT для cookie маркетплейсов."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "scope": TOKEN_SCOPE,
        "cv": _credentials_version(),
        "iat": int(now.timestamp()),
        "exp": int(
            (now + timedelta(seconds=_session_ttl_seconds())).timestamp()
        ),
    }
    return jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def get_marketplace_user(request: Request) -> str | None:
    """Возвращает пользователя из cookie или None, если вход не выполнен."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
    except JWTError:
        return None
    if payload.get("scope") != TOKEN_SCOPE:
        return None
    username = payload.get("sub")
    if not isinstance(username, str) or not username:
        return None
    if not hmac.compare_digest(
        username.encode("utf-8"),
        settings.USER_ADMIN.encode("utf-8"),
    ):
        return None
    version = payload.get("cv")
    if not isinstance(version, str) or not hmac.compare_digest(
        version.encode("utf-8"),
        _credentials_version().encode("utf-8"),
    ):
        return None
    return username


async def require_marketplace_auth(request: Request) -> str:
    """Зависимость FastAPI: пускает только вошедшего администратора."""
    username = get_marketplace_user(request)
    if username is not None:
        request.state.marketplace_user = username
        return username
    if request.method in ("GET", "HEAD"):
        next_path = request.url.path
        if request.url.query:
            next_path = f"{next_path}?{request.url.query}"
        location = "/marketplace/login?" + urlencode({"next": next_path})
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": location},
            detail="Требуется вход в раздел маркетплейсов",
        )
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Требуется вход в раздел маркетплейсов",
    )


def _safe_next_path(value: str | None) -> str:
    """Разрешает редирект только внутрь раздела маркетплейсов."""
    if not value:
        return "/marketplace/"
    candidate = value.strip()
    if not candidate or candidate.startswith("//") or "\\" in candidate:
        return "/marketplace/"
    parsed = urlsplit(candidate)
    if parsed.scheme or parsed.netloc:
        return "/marketplace/"
    path = parsed.path or "/marketplace/"
    if path in ("/marketplace", "/marketplace/login", "/marketplace/logout"):
        if path == "/marketplace":
            return "/marketplace/"
        return "/marketplace/"
    if not path.startswith("/marketplace/"):
        return "/marketplace/"
    if parsed.query:
        return f"{path}?{parsed.query}"
    return path


def _render_login(
    request: Request,
    *,
    next_path: str,
    username: str,
    error: str | None,
    status_code: int,
) -> Any:
    """Рендерит страницу входа в маркетплейсы."""
    return templates.TemplateResponse(
        request,
        "login.html",
        {
            "request": request,
            "next_path": next_path,
            "username": username,
            "error": error,
            "asset_version": _asset_version(),
        },
        status_code=status_code,
    )


@marketplace_auth_router.get("/login", name="marketplace_login")
async def marketplace_login_page(
    request: Request,
    next: str = Query(default="/marketplace/"),
) -> Any:
    """Показывает форму входа (или возвращает внутрь, если уже вошли)."""
    next_path = _safe_next_path(next)
    username = get_marketplace_user(request)
    if username is not None:
        request.state.marketplace_user = username
        return RedirectResponse(
            next_path,
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return _render_login(
        request,
        next_path=next_path,
        username="",
        error=None,
        status_code=status.HTTP_200_OK,
    )


@marketplace_auth_router.post("/login", name="marketplace_login_submit")
async def marketplace_login_submit(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    next: str = Form(default="/marketplace/"),
) -> Any:
    """Проверяет логин/пароль администратора и выдаёт cookie сессии."""
    next_path = _safe_next_path(next)
    normalized_username = username.strip()
    if _credentials_valid(username, password):
        token = _create_token(normalized_username)
        logger.info(
            "Успешный вход в раздел маркетплейсов: %s",
            normalized_username,
        )
        response = RedirectResponse(
            next_path,
            status_code=status.HTTP_303_SEE_OTHER,
        )
        response.set_cookie(
            key=COOKIE_NAME,
            value=token,
            max_age=_session_ttl_seconds(),
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
            path="/marketplace",
        )
        return response
    logger.warning(
        "Неудачная попытка входа в раздел маркетплейсов: %s",
        normalized_username[:64],
    )
    return _render_login(
        request,
        next_path=next_path,
        username=normalized_username,
        error="Неверный логин или пароль",
        status_code=status.HTTP_401_UNAUTHORIZED,
    )


@marketplace_auth_router.api_route(
    "/logout",
    methods=["GET", "POST"],
    name="marketplace_logout",
)
async def marketplace_logout(request: Request) -> Any:
    """Выходит из раздела маркетплейсов, удаляя cookie сессии."""
    response = RedirectResponse(
        "/marketplace/login",
        status_code=status.HTTP_303_SEE_OTHER,
    )
    response.delete_cookie(COOKIE_NAME, path="/marketplace")
    return response
