"""Шифруемые типы SQLAlchemy для секретов интеграций.
Секреты маркетплейсов (Api-Key, Bearer-токены, client_secret) не должны
лежать в БД в открытом виде: дамп базы, реплика или лог запроса не должны
давать доступ к кабинетам продавцов. Шифрование выполняется на уровне типа,
поэтому забыть зашифровать поле в сервисе невозможно.
Ключ берётся из ``settings.ENCRYPTION_KEY (Fernet, 32 байта в base64).
"""
from functools import lru_cache
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.types import TypeDecorator
from core.logger import logger
from core.settings import settings


@lru_cache(maxsize=1)
def _get_cipher() -> Fernet:
    """Возвращает Fernet-шифр, построенный из настройки ENCRYPTION_KEY.
    Returns:
        Готовый к работе шифр Fernet.
    Raises:
        RuntimeError: если ключ отсутствует или имеет неверный формат.
    """
    try:
        return Fernet(settings.ENCRYPTION_KEY.encode())
    except (ValueError, TypeError) as exc:
        logger.critical("Некорректный ENCRYPTION_KEY: %s", exc)
        raise RuntimeError("Invalid ENCRYPTION_KEY configuration") from exc


class EncryptedString(TypeDecorator[str]):
    """Строка, которая хранится в БД в зашифрованном виде (Fernet).
    В атрибуте модели значение всегда открытое, в БД — токен Fernet в
    base64. Шифрование/дешифрование синхронное и выполняется на CPU
    (микросекунды на значение), поэтому не нарушает правило «никакого
    блокирующего I/O в async-контексте».
    """
    impl = Text
    cache_ok = True
    def process_bind_param(
        self, value: str | None, dialect: Dialect
    ) -> str | None:
        """Шифрует значение перед записью в БД."""
        if value is None:
            return None
        return _get_cipher().encrypt(value.encode()).decode()
    def process_result_value(
        self, value: str | None, dialect: Dialect
    ) -> str | None:
        """Расшифровывает значение, прочитанное из БД."""
        if value is None:
            return None
        try:
            return _get_cipher().decrypt(value.encode()).decode()
        except InvalidToken:
            logger.error(
                "Не удалось расшифровать секрет: ENCRYPTION_KEY не "
                "совпадает с ключом шифрования"
            )
            raise
