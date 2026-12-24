from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(is_eval AND username IS NULL AND password_hash IS NULL) OR "
            "(NOT is_eval AND username IS NOT NULL AND password_hash IS NOT NULL)",
            name="ck_users_account_kind",
        ),
        CheckConstraint(
            """username COLLATE "C" ~ '^[a-z0-9][a-z0-9_.-]{2,63}$'""",
            name="ck_users_canonical_username",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    username: Mapped[str | None] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    is_eval: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint(
            "city IN ('Bengaluru','Mumbai','Delhi','Hyderabad','Pune','Chennai')",
            name="ck_profiles_city",
        ),
        CheckConstraint(
            "diet IN ('veg','jain','eggetarian','nonveg')", name="ck_profiles_diet"
        ),
        CheckConstraint("budget BETWEEN 0 AND 100000", name="ck_profiles_budget"),
        CheckConstraint("revision >= 1", name="ck_profiles_revision"),
        CheckConstraint(
            # Match the whitespace stripped by the HTTP address validator across locales.
            r"""address_label COLLATE "C" ~ U&'[^\0009-\000D\001C-\0020\0085\00A0"""
            r"""\1680\2000-\200A\2028\2029\202F\205F\3000]'""",
            name="ck_profiles_address_label",
        ),
        CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name="ck_profiles_coordinates",
        ),
        CheckConstraint(
            "allergens <@ ARRAY['peanut','tree_nut','dairy','soy','gluten','egg','shellfish']::varchar[] "
            "AND array_position(allergens, NULL) IS NULL",
            name="ck_profiles_allergens",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    city: Mapped[str] = mapped_column(String)
    diet: Mapped[str] = mapped_column(String)
    allergens: Mapped[list[str]] = mapped_column(ARRAY(String))
    budget: Mapped[int]
    address_label: Mapped[str] = mapped_column(String(240))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    revision: Mapped[int]


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="ck_auth_tokens_expiry"),
    )

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
