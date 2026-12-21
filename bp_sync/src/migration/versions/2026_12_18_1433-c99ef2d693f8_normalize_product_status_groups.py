"""Normalize product status groups

Revision ID: c99ef2d693f8
Revises: e61ebbc5f65d
Create Date: 2026-12-18 14:33:45.038176

Оставляет в market_product_status_enum четыре основных статуса:
in_sale, ready_for_sale, removed_from_sale, archived.
Технические значения unknown и on_moderation переводятся в ready_for_sale
до пересоздания enum-типа.
"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c99ef2d693f8"
down_revision: Union[str, None] = "e61ebbc5f65d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_STATUS_VALUES = (
    "in_sale",
    "ready_for_sale",
    "removed_from_sale",
    "archived",
)
OLD_STATUS_VALUES = (
    "in_sale",
    "ready_for_sale",
    "removed_from_sale",
    "archived",
    "on_moderation",
    "unknown",
)


def upgrade() -> None:
    """Оставляет четыре основных статуса товара."""
    op.execute(
        "UPDATE market_products SET status_group = 'ready_for_sale' "
        "WHERE status_group::text IN ('unknown', 'on_moderation')"
    )
    op.execute(
        "ALTER TABLE market_products ALTER COLUMN status_group DROP DEFAULT"
    )
    op.execute(
        "ALTER TYPE market_product_status_enum "
        "RENAME TO market_product_status_enum_old"
    )
    new_enum = postgresql.ENUM(
        *NEW_STATUS_VALUES,
        name="market_product_status_enum",
    )
    new_enum.create(op.get_bind(), checkfirst=False)
    op.execute(
        "ALTER TABLE market_products ALTER COLUMN status_group "
        "TYPE market_product_status_enum "
        "USING status_group::text::market_product_status_enum"
    )
    op.execute(
        "ALTER TABLE market_products ALTER COLUMN status_group "
        "SET DEFAULT 'ready_for_sale'::market_product_status_enum"
    )
    op.execute(
        "COMMENT ON COLUMN market_products.status_group IS "
        "'Основной статус в кабинете: в продаже, готовы к продаже, "
        "сняты с продажи, архив'"
    )
    op.execute("DROP TYPE market_product_status_enum_old")


def downgrade() -> None:
    """Возвращает технические значения on_moderation и unknown."""
    op.execute(
        "ALTER TABLE market_products ALTER COLUMN status_group DROP DEFAULT"
    )
    op.execute(
        "ALTER TYPE market_product_status_enum "
        "RENAME TO market_product_status_enum_new"
    )
    old_enum = postgresql.ENUM(
        *OLD_STATUS_VALUES,
        name="market_product_status_enum",
    )
    old_enum.create(op.get_bind(), checkfirst=False)
    op.execute(
        "ALTER TABLE market_products ALTER COLUMN status_group "
        "TYPE market_product_status_enum "
        "USING status_group::text::market_product_status_enum"
    )
    op.execute(
        "ALTER TABLE market_products ALTER COLUMN status_group "
        "SET DEFAULT 'unknown'::market_product_status_enum"
    )
    op.execute(
        "COMMENT ON COLUMN market_products.status_group IS "
        "'Основной статус в кабинете: в продаже, готовы к продаже, "
        "сняты с продажи, архив, на модерации'"
    )
    op.execute("DROP TYPE market_product_status_enum_new")
