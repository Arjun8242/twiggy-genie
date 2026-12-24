"""Create accounts, delivery profiles and bearer session records."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0003_identity"
down_revision = "0002_catalog_constraints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("username", sa.String(64), unique=True),
        sa.Column("password_hash", sa.Text()),
        sa.Column("is_eval", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(is_eval AND username IS NULL AND password_hash IS NULL) OR "
            "(NOT is_eval AND username IS NOT NULL AND password_hash IS NOT NULL)",
            name="ck_users_account_kind",
        ),
    )
    op.create_table(
        "profiles",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("diet", sa.String(), nullable=False),
        sa.Column("allergens", ARRAY(sa.String()), nullable=False),
        sa.Column("budget", sa.Integer(), nullable=False),
        sa.Column("address_label", sa.String(240), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lng", sa.Float(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "city IN ('Bengaluru','Mumbai','Delhi','Hyderabad','Pune','Chennai')",
            name="ck_profiles_city",
        ),
        sa.CheckConstraint(
            "diet IN ('veg','jain','eggetarian','nonveg')", name="ck_profiles_diet"
        ),
        sa.CheckConstraint("budget BETWEEN 0 AND 100000", name="ck_profiles_budget"),
        sa.CheckConstraint("revision >= 1", name="ck_profiles_revision"),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name="ck_profiles_coordinates",
        ),
        sa.CheckConstraint(
            "allergens <@ ARRAY['peanut','tree_nut','dairy','soy','gluten','egg','shellfish']::varchar[] "
            "AND array_position(allergens, NULL) IS NULL",
            name="ck_profiles_allergens",
        ),
    )
    op.create_table(
        "auth_tokens",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("expires_at > created_at", name="ck_auth_tokens_expiry"),
    )
    op.create_index("ix_auth_tokens_user_id", "auth_tokens", ["user_id"])
    op.create_index("ix_auth_tokens_expires_at", "auth_tokens", ["expires_at"])


def downgrade() -> None:
    op.drop_table("auth_tokens")
    op.drop_table("profiles")
    op.drop_table("users")
