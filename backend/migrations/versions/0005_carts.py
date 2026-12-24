"""Add owner-scoped carts and idempotent addition records."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_carts"
down_revision = "0004_identity_constraints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "carts",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "restaurant_id",
            sa.String(),
            sa.ForeignKey("restaurants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("constraints", JSONB(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_carts_version"),
    )
    op.create_table(
        "cart_items",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("carts.user_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "dish_id",
            sa.String(),
            sa.ForeignKey("dishes.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity BETWEEN 1 AND 100", name="ck_cart_items_quantity"),
    )
    op.create_table(
        "cart_add_replays",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("key", sa.String(128), primary_key=True),
        sa.Column("request", JSONB(), nullable=False),
        sa.Column("response", JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("cart_add_replays")
    op.drop_table("cart_items")
    op.drop_table("carts")
