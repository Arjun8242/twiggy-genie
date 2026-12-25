"""Add persistent checkout, budget approvals and fulfillment."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007_checkout"
down_revision = "0006_cart_restaurant_integrity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("carts", "restaurant_id", existing_type=sa.String(), nullable=True)
    op.add_column("carts", sa.Column("budget_override", sa.Integer()))
    op.create_check_constraint(
        "ck_carts_budget_override", "carts", "budget_override BETWEEN 0 AND 100000"
    )
    op.add_column(
        "cart_add_replays",
        sa.Column("operation", sa.String(24), nullable=False, server_default="add"),
    )
    op.drop_constraint("cart_add_replays_pkey", "cart_add_replays", type_="primary")
    op.create_primary_key(
        "cart_add_replays_pkey", "cart_add_replays", ["user_id", "key", "operation"]
    )
    op.alter_column("cart_add_replays", "operation", server_default=None)
    op.create_table(
        "budget_requests",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cart_version", sa.BigInteger(), nullable=False),
        sa.Column("profile_revision", sa.Integer(), nullable=False),
        sa.Column("proposal", JSONB, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_budget_requests_user_id", "budget_requests", ["user_id"])
    op.create_table(
        "order_previews",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cart_version", sa.BigInteger(), nullable=False),
        sa.Column("profile_revision", sa.Integer(), nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("superseded", sa.Boolean(), nullable=False),
        sa.Column("challenge", sa.String(43)),
    )
    op.create_index("ix_order_previews_user_id", "order_previews", ["user_id"])
    op.create_table(
        "orders",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "confirmation_digest",
            sa.String(64),
            sa.ForeignKey("order_previews.digest"),
            unique=True,
            nullable=False,
        ),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivery_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_transition_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')",
            name="ck_orders_status",
        ),
        sa.CheckConstraint(
            "(next_transition_at IS NULL) = (status IN ('DELIVERED','CANCELLED'))",
            name="ck_orders_terminal_schedule",
        ),
        sa.CheckConstraint(
            "(cancelled_at IS NOT NULL) = (status = 'CANCELLED')",
            name="ck_orders_cancelled_at",
        ),
    )
    op.create_index("ix_orders_user_id", "orders", ["user_id"])
    op.create_index("ix_orders_next_transition_at", "orders", ["next_transition_at"])
    op.create_table(
        "order_events",
        sa.Column(
            "order_id",
            sa.String(32),
            sa.ForeignKey("orders.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("event_id", sa.Integer(), primary_key=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for table in ("order_events", "orders", "order_previews", "budget_requests"):
        op.drop_table(table)
    op.execute("DELETE FROM cart_add_replays WHERE operation <> 'add'")
    op.drop_constraint("cart_add_replays_pkey", "cart_add_replays", type_="primary")
    op.create_primary_key(
        "cart_add_replays_pkey", "cart_add_replays", ["user_id", "key"]
    )
    op.drop_column("cart_add_replays", "operation")
    op.execute("DELETE FROM carts WHERE restaurant_id IS NULL")
    op.drop_constraint("ck_carts_budget_override", "carts", type_="check")
    op.drop_column("carts", "budget_override")
    op.alter_column("carts", "restaurant_id", existing_type=sa.String(), nullable=False)
