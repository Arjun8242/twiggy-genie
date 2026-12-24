from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db import Base


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("id ~ '^R[0-9]{3}$'", name="ck_restaurants_id_format"),
        CheckConstraint("name ~ '[^[:space:]]'", name="ck_restaurants_name"),
        CheckConstraint("cuisine ~ '[^[:space:]]'", name="ck_restaurants_cuisine"),
        CheckConstraint(
            "city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Chennai')",
            name="ck_restaurants_city",
        ),
        CheckConstraint(
            "open_hours ~ '^(?:[01][0-9]|2[0-3]):[0-5][0-9]-(?:[01][0-9]|2[0-3]):[0-5][0-9]$'",
            name="ck_restaurants_open_hours",
        ),
        CheckConstraint("rating BETWEEN 0 AND 5", name="ck_restaurants_rating"),
        CheckConstraint("lat BETWEEN -90 AND 90", name="ck_restaurants_lat"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="ck_restaurants_lng"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="ck_restaurants_price_band"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(String, index=True)
    cuisine: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    rating: Mapped[float] = mapped_column(Float)
    open_hours: Mapped[str] = mapped_column(String)
    is_open: Mapped[bool] = mapped_column(Boolean, index=True)
    price_band: Mapped[int] = mapped_column(Integer)


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_dishes_restaurant_id_id"),
        CheckConstraint("id ~ '^D[0-9]{4}$'", name="ck_dishes_id_format"),
        CheckConstraint("name ~ '[^[:space:]]'", name="ck_dishes_name"),
        CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"
        ),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="ck_dishes_jain"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_dishes_spice"),
        CheckConstraint("price > 0", name="ck_dishes_price"),
        CheckConstraint("prep_minutes >= 0", name="ck_dishes_prep"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="ck_dishes_rating"),
        CheckConstraint(
            "allergens <@ ARRAY['peanut','tree_nut','dairy','soy','gluten','egg','shellfish']::varchar[] "
            "AND array_position(allergens, NULL) IS NULL",
            name="ck_dishes_allergens",
        ),
        CheckConstraint(
            "cardinality(allergens) = (('peanut' = ANY(allergens))::integer "
            "+ ('tree_nut' = ANY(allergens))::integer + ('dairy' = ANY(allergens))::integer "
            "+ ('soy' = ANY(allergens))::integer + ('gluten' = ANY(allergens))::integer "
            "+ ('egg' = ANY(allergens))::integer + ('shellfish' = ANY(allergens))::integer)",
            name="ck_dishes_unique_allergens",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(Text)
    veg_type: Mapped[str] = mapped_column(String)
    jain_friendly: Mapped[bool] = mapped_column(Boolean)
    spice_level: Mapped[int] = mapped_column(Integer)
    allergens: Mapped[list[str]] = mapped_column(ARRAY(String))
    price: Mapped[int] = mapped_column(Integer)
    prep_minutes: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)
