"""Require every cart item to belong to its cart's restaurant."""

import sqlalchemy as sa
from alembic import op

revision = "0006_cart_restaurant_integrity"
down_revision = "0005_carts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_carts_user_restaurant", "carts", ["user_id", "restaurant_id"]
    )
    op.create_unique_constraint(
        "uq_dishes_restaurant_id_id", "dishes", ["restaurant_id", "id"]
    )
    op.add_column("cart_items", sa.Column("restaurant_id", sa.String()))
    op.execute(
        "UPDATE cart_items SET restaurant_id = carts.restaurant_id "
        "FROM carts WHERE cart_items.user_id = carts.user_id"
    )
    op.alter_column("cart_items", "restaurant_id", nullable=False)
    op.create_foreign_key(
        "fk_cart_items_cart_restaurant",
        "cart_items",
        "carts",
        ["user_id", "restaurant_id"],
        ["user_id", "restaurant_id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_cart_items_dish_restaurant",
        "cart_items",
        "dishes",
        ["restaurant_id", "dish_id"],
        ["restaurant_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint("cart_items_user_id_fkey", "cart_items", type_="foreignkey")
    op.drop_constraint("cart_items_dish_id_fkey", "cart_items", type_="foreignkey")


def downgrade() -> None:
    op.create_foreign_key(
        "cart_items_user_id_fkey",
        "cart_items",
        "carts",
        ["user_id"],
        ["user_id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "cart_items_dish_id_fkey",
        "cart_items",
        "dishes",
        ["dish_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "fk_cart_items_dish_restaurant", "cart_items", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_cart_items_cart_restaurant", "cart_items", type_="foreignkey"
    )
    op.drop_column("cart_items", "restaurant_id")
    op.drop_constraint("uq_dishes_restaurant_id_id", "dishes", type_="unique")
    op.drop_constraint("uq_carts_user_restaurant", "carts", type_="unique")
