from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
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
        CheckConstraint(
            "budget_override BETWEEN 0 AND 100000", name="ck_carts_budget_override"
        ),
        UniqueConstraint("user_id", "restaurant_id", name="uq_carts_user_restaurant"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        ForeignKey("restaurants.id", ondelete="RESTRICT")
    )
    version: Mapped[int] = mapped_column(BigInteger)
    constraints: Mapped[dict] = mapped_column(JSONB)
    budget_override: Mapped[int | None]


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
    operation: Mapped[str] = mapped_column(String(24), primary_key=True)


class BudgetRequest(Base):
    __tablename__ = "budget_requests"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    cart_version: Mapped[int] = mapped_column(BigInteger)
    profile_revision: Mapped[int]
    proposal: Mapped[dict] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OrderPreview(Base):
    __tablename__ = "order_previews"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    cart_version: Mapped[int] = mapped_column(BigInteger)
    profile_revision: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    superseded: Mapped[bool]
    challenge: Mapped[str | None] = mapped_column(String(43))


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')",
            name="ck_orders_status",
        ),
        CheckConstraint(
            "(next_transition_at IS NULL) = (status IN ('DELIVERED','CANCELLED'))",
            name="ck_orders_terminal_schedule",
        ),
        CheckConstraint(
            "(cancelled_at IS NOT NULL) = (status = 'CANCELLED')",
            name="ck_orders_cancelled_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    confirmation_digest: Mapped[str] = mapped_column(
        ForeignKey("order_previews.digest"), unique=True
    )
    snapshot: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivery_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    next_transition_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrderEvent(Base):
    __tablename__ = "order_events"

    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    event_id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(24))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
