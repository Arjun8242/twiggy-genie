from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db import Base


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_carts_version"),
        UniqueConstraint("user_id", "restaurant_id", name="uq_carts_user_restaurant"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id", ondelete="RESTRICT")
    )
    version: Mapped[int] = mapped_column(BigInteger)
    constraints: Mapped[dict] = mapped_column(JSONB)


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 100", name="ck_cart_items_quantity"),
        ForeignKeyConstraint(
            ["user_id", "restaurant_id"],
            ["carts.user_id", "carts.restaurant_id"],
            name="fk_cart_items_cart_restaurant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "dish_id"],
            ["dishes.restaurant_id", "dishes.id"],
            name="fk_cart_items_dish_restaurant",
            ondelete="RESTRICT",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(String, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(String)
    quantity: Mapped[int]


class CartAddReplay(Base):
    __tablename__ = "cart_add_replays"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request: Mapped[dict] = mapped_column(JSONB)
    response: Mapped[dict] = mapped_column(JSONB)
