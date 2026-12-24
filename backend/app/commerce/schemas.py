from typing import Annotated, Generic, Literal, TypeVar, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from backend.app.catalog.vocabulary import (
    ALLERGEN_ALIASES,
    Allergen,
    normalize_allergen_aliases,
)
from backend.app.identity.schemas import Budget, Diet

RestaurantId = Annotated[str, Field(pattern=r"^R[0-9]{3}$")]
DishId = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
Quantity = Annotated[int, Field(ge=1, le=100)]
Spice = Annotated[int, Field(ge=0, le=5)]
Eta = Annotated[int, Field(ge=0, le=100_000)]
Rating = Annotated[float, Field(ge=0, le=5, allow_inf_nan=False)]
SearchText = Annotated[str, Field(min_length=1, max_length=120)]
ALLERGEN_VALUES = get_args(Allergen)
AllergenInput = Annotated[
    Allergen,
    WithJsonSchema(
        {
            "type": "string",
            "description": (
                "Canonical names and aliases are case-insensitive. "
                "Canonical names: "
                + ", ".join(ALLERGEN_VALUES)
                + ". Aliases: "
                + ", ".join(ALLERGEN_ALIASES)
                + "."
            ),
            "examples": [*ALLERGEN_VALUES, *ALLERGEN_ALIASES],
        },
        mode="validation",
    ),
]


class Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)

    @field_validator("excluded_allergens", mode="before", check_fields=False)
    @classmethod
    def normalize_allergens(cls, value):
        return normalize_allergen_aliases(value)


class Constraints(Input):
    diet: Diet | None = None
    excluded_allergens: Annotated[list[AllergenInput], Field(max_length=32)] = Field(
        default_factory=list
    )
    max_total: Budget | None = None
    max_eta_minutes: Eta | None = None
    min_spice: Spice | None = None
    max_spice: Spice | None = None

    @field_validator("excluded_allergens")
    @classmethod
    def canonical_allergens(cls, value: list[Allergen]) -> list[Allergen]:
        return sorted(set(value))

    @model_validator(mode="after")
    def consistent_spice(self):
        if (
            self.min_spice is not None
            and self.max_spice is not None
            and self.min_spice > self.max_spice
        ):
            raise ValueError("Minimum spice exceeds maximum spice.")
        return self


class Discovery(Input):
    query: SearchText | None = None
    cuisine: SearchText | None = None
    veg: bool | None = None
    max_price: Budget | None = None
    min_rating: Rating | None = None
    min_dish_rating: Rating | None = None
    quantity: Quantity = 1
    constraints: Constraints = Field(default_factory=Constraints)
    # Flat aliases supported for external clients.
    max_eta_minutes: Eta | None = None
    min_spice: Spice | None = None
    excluded_allergens: Annotated[list[AllergenInput], Field(max_length=32)] | None = (
        None
    )


class SearchInput(Discovery):
    cursor: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None


class MenuInput(Input):
    restaurant_id: RestaurantId
    filters: Discovery = Field(default_factory=Discovery)


class AddInput(Input):
    dish_id: DishId
    quantity: Quantity = 1
    constraints: Constraints = Field(default_factory=Constraints)
    expected_version: Annotated[int, Field(ge=0, le=2**63 - 1)] | None = None
    idempotency_key: (
        Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")] | None
    ) = None


class RestaurantCard(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    price_band: int
    open_hours: str
    delivery_eligible: bool


class DishCard(BaseModel):
    dish_id: str
    restaurant_id: str
    name: str
    price: int
    rating: float
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    prep_minutes: int
    eta_minutes: int


class Match(BaseModel):
    restaurant: RestaurantCard
    matching_dishes: list[DishCard]
    requires_cart_replacement: bool
    matching_dish_count: int


class SearchResult(BaseModel):
    restaurants: list[Match]
    next_cursor: str | None = None


class MenuResult(BaseModel):
    restaurant: RestaurantCard
    dishes: list[DishCard]


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class FailureDetails(BaseModel):
    dish_id: str | None = None
    requested_total: int | None = None
    current_ceiling: int | None = None


class AllergenInputDetails(BaseModel):
    field: Literal["excluded_allergens"] = "excluded_allergens"
    allowed_values: list[Allergen]


class Failure(BaseModel):
    code: str
    message: str
    retryable: bool = False
    details: FailureDetails | AllergenInputDetails | None = None


class CartView(BaseModel):
    version: int
    restaurant_id: str | None
    items: list[CartLine]
    total: int
    eta_minutes: int | None
    constraints: Constraints
    effective_diets: list[Diet]
    effective_allergens: list[Allergen]
    effective_max_total: int
    conflicts: list[Failure]


T = TypeVar("T")


class Success(BaseModel, Generic[T]):
    model_config = ConfigDict(
        extra="forbid", json_schema_serialization_defaults_required=True
    )
    outcome: Literal["success"] = "success"
    result: T


class Rejection(BaseModel):
    model_config = ConfigDict(
        extra="forbid", json_schema_serialization_defaults_required=True
    )
    outcome: Literal["error"] = "error"
    error: Failure
