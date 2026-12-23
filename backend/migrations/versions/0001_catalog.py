"""Create the restaurant and dish catalog."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_catalog"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("cuisine", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lng", sa.Float(), nullable=False),
        sa.Column("rating", sa.Float(), nullable=False),
        sa.Column("open_hours", sa.String(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.Integer(), nullable=False),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="ck_restaurants_rating"),
        sa.CheckConstraint("lat BETWEEN -90 AND 90", name="ck_restaurants_lat"),
        sa.CheckConstraint("lng BETWEEN -180 AND 180", name="ck_restaurants_lng"),
        sa.CheckConstraint(
            "price_band BETWEEN 1 AND 4", name="ck_restaurants_price_band"
        ),
    )
    op.create_index("ix_restaurants_city", "restaurants", ["city"])
    op.create_index("ix_restaurants_is_open", "restaurants", ["is_open"])
    op.create_table(
        "dishes",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "restaurant_id",
            sa.String(),
            sa.ForeignKey("restaurants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("veg_type", sa.String(), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.Integer(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"
        ),
        sa.CheckConstraint(
            "NOT jain_friendly OR veg_type = 'veg'", name="ck_dishes_jain"
        ),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_dishes_spice"),
        sa.CheckConstraint("price > 0", name="ck_dishes_price"),
        sa.CheckConstraint("prep_minutes >= 0", name="ck_dishes_prep"),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="ck_dishes_rating"),
        sa.CheckConstraint(
            "allergens <@ ARRAY['peanut','tree_nut','dairy','soy','gluten','egg','shellfish']::varchar[] "
            "AND array_position(allergens, NULL) IS NULL",
            name="ck_dishes_allergens",
        ),
    )
    op.create_index("ix_dishes_restaurant_id", "dishes", ["restaurant_id"])


def downgrade() -> None:
    op.drop_table("dishes")
    op.drop_table("restaurants")
