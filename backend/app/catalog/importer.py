import json
from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from sqlalchemy import insert, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.app.catalog.models import Dish, Restaurant
from backend.app.config import dataset_path
from backend.app.db import make_engine

City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"]
Allergen = Literal["peanut", "tree_nut", "dairy", "soy", "gluten", "egg", "shellfish"]
Name = Annotated[str, Field(min_length=1, pattern=r"\S")]
Rating = Annotated[float, Field(ge=0, le=5, allow_inf_nan=False)]
RestaurantId = Annotated[str, Field(pattern=r"^R[0-9]{3}$")]
DishId = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
INT_MAX = 2_147_483_647


class CatalogImportError(ValueError):
    """Invalid input or incompatible existing catalog."""


class RestaurantRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: RestaurantId
    name: Name
    city: City
    cuisine: Name
    description: str
    lat: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
    lng: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
    rating: Rating
    open_hours: Annotated[
        str,
        Field(
            pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]-(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
        ),
    ]
    is_open: bool
    price_band: Annotated[int, Field(ge=1, le=4)]


class DishRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: DishId
    restaurant_id: RestaurantId
    name: Name
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: Annotated[int, Field(ge=0, le=5)]
    allergens: list[Allergen]
    price: Annotated[int, Field(gt=0, le=INT_MAX)]
    prep_minutes: Annotated[int, Field(ge=0, le=INT_MAX)]
    rating: Rating

    @model_validator(mode="after")
    def validate_eligibility(self) -> "DishRecord":
        if self.jain_friendly and self.veg_type != "veg":
            raise ValueError("Jain-friendly dishes must be vegetarian.")
        if len(self.allergens) != len(set(self.allergens)):
            raise ValueError("Duplicate allergen.")
        return self


def _unique_json_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise CatalogImportError("Duplicate JSON field.")
        result[key] = value
    return result


def _read_records(path: Path, record_type: type[BaseModel]) -> list[dict]:
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_fields
        )
        records = TypeAdapter(list[record_type]).validate_python(raw)
    except ValidationError as error:
        # Avoid echoing untrusted catalog text in import diagnostics.
        detail = error.errors(
            include_input=False, include_context=False, include_url=False
        )[0]
        location = ".".join(map(str, detail["loc"]))
        raise CatalogImportError(
            f"{path.name}: invalid record at {location}: {detail['msg']}"
        ) from None
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise CatalogImportError(
            f"Could not read valid JSON from {path.name}."
        ) from error
    if not records:
        raise CatalogImportError(f"{path.name}: empty catalog.")
    rows = [record.model_dump() for record in records]
    if len({row["id"] for row in rows}) != len(rows):
        raise CatalogImportError(f"{path.name}: duplicate IDs.")
    return rows


@dataclass(frozen=True)
class ImportResult:
    restaurants: int
    dishes: int
    inserted: bool


def _same_rows(
    stored: list[dict], source: list[dict], *, ignore: tuple[str, ...] = ()
) -> bool:
    def by_id(rows: list[dict]) -> dict:
        return {
            row["id"]: {key: value for key, value in row.items() if key not in ignore}
            for row in rows
        }

    return by_id(stored) == by_id(source)


def _validate_v1_catalog(restaurants: list[dict], dishes: list[dict]) -> None:
    restaurant_ids = {f"R{i:03d}" for i in range(1, 121)}
    dish_ids = {f"D{i:04d}" for i in range(1, 3001)}
    if {row["id"] for row in restaurants} != restaurant_ids:
        raise CatalogImportError("v1 catalog requires restaurant IDs R001–R120.")
    if {row["id"] for row in dishes} != dish_ids:
        raise CatalogImportError("v1 catalog requires dish IDs D0001–D3000.")
    if Counter(row["city"] for row in restaurants) != dict.fromkeys(get_args(City), 20):
        raise CatalogImportError("v1 catalog requires 20 restaurants per city.")
    if Counter(row["restaurant_id"] for row in dishes) != dict.fromkeys(
        restaurant_ids, 25
    ):
        raise CatalogImportError("v1 catalog requires 25 dishes per restaurant.")
    if sum(not row["is_open"] for row in restaurants) != 9:
        raise CatalogImportError("v1 catalog requires 9 closed restaurants.")
    if sum(row["spice_level"] == 0 for row in dishes) != 430:
        raise CatalogImportError("v1 catalog requires 430 spice-zero dishes.")


def import_catalog(
    engine: Engine, fixture_dir: Path, *, synthetic: bool = False
) -> ImportResult:
    """Import v1 atomically; synthetic fixtures require explicit test selection."""
    restaurants = _read_records(fixture_dir / "restaurants.json", RestaurantRecord)
    dishes = _read_records(fixture_dir / "dishes.json", DishRecord)
    restaurant_ids = {row["id"] for row in restaurants}
    if any(row["restaurant_id"] not in restaurant_ids for row in dishes):
        raise CatalogImportError("dishes.json: unknown restaurant reference.")
    if not synthetic:
        _validate_v1_catalog(restaurants, dishes)

    with engine.begin() as connection:
        # Serialize catalog imports and prevent concurrent catalog writes while
        # comparing the existing rows. Reads remain available.
        connection.execute(
            text("LOCK TABLE restaurants, dishes IN SHARE ROW EXCLUSIVE MODE")
        )
        stored_restaurants = [
            dict(row)
            for row in connection.execute(select(Restaurant.__table__)).mappings()
        ]
        stored_dishes = [
            dict(row) for row in connection.execute(select(Dish.__table__)).mappings()
        ]
        if stored_restaurants or stored_dishes:
            # Availability is mutable simulation state. Reseeding never resets it.
            if not (
                _same_rows(stored_restaurants, restaurants, ignore=("is_open",))
                and _same_rows(stored_dishes, dishes)
            ):
                raise CatalogImportError(
                    "Existing catalog differs from the fixture; no rows changed."
                )
            return ImportResult(len(restaurants), len(dishes), inserted=False)

        connection.execute(insert(Restaurant.__table__), restaurants)
        connection.execute(insert(Dish.__table__), dishes)
        return ImportResult(len(restaurants), len(dishes), inserted=True)


def main() -> None:
    parser = ArgumentParser(
        description="Import the v1 JSON catalog into a migrated PostgreSQL database."
    )
    parser.add_argument("--fixture-dir", type=Path, default=dataset_path())
    args = parser.parse_args()

    engine = None
    try:
        engine = make_engine()
        result = import_catalog(engine, args.fixture_dir)
    except CatalogImportError as error:
        parser.exit(1, f"Import failed: {error}\n")
    except (SQLAlchemyError, ValueError):
        parser.exit(
            1, "Import failed: check the database configuration and migrations.\n"
        )
    finally:
        if engine is not None:
            engine.dispose()
    action = "Inserted" if result.inserted else "Verified existing"
    print(
        f"{action} catalog: {result.restaurants} restaurants, {result.dishes} dishes."
    )


if __name__ == "__main__":
    main()
