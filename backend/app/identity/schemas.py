from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

from backend.app.catalog.vocabulary import Allergen, City

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Budget = Annotated[int, Field(ge=0, le=100_000)]
CITY_CENTERS: dict[City, tuple[float, float]] = {
    "Bengaluru": (12.9680135, 77.587095),
    "Mumbai": (19.076000, 72.877700),
    "Delhi": (28.613900, 77.209000),
    "Hyderabad": (17.385000, 78.486700),
    "Pune": (18.520400, 73.856700),
    "Chennai": (13.082700, 80.270700),
}
ALLERGEN_ALIASES = {
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nuts": "tree_nut",
    "soya": "soy",
}


class Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class Address(Input):
    label: Annotated[str, Field(min_length=1, max_length=240)]
    lat: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
    lng: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]

    @field_validator("label", mode="before")
    @classmethod
    def clean_label(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if not value.isprintable():
                raise ValueError("Use a printable address label.")
        return value


class ProfileFields(Input):
    @field_validator("allergens", mode="before", check_fields=False)
    @classmethod
    def normalize_allergens(cls, value):
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if isinstance(item, str):
                item = item.strip().lower().replace("-", "_").replace(" ", "_")
                item = ALLERGEN_ALIASES.get(item, item)
            normalized.append(item)
        return normalized

    @field_validator("allergens", check_fields=False)
    @classmethod
    def sort_allergens(cls, value):
        return None if value is None else sorted(set(value))


class ProfileInput(ProfileFields):
    city: City
    diet: Diet
    allergens: Annotated[list[Allergen], Field(max_length=32)]
    budget: Budget = 500
    address: Address | None = None


class Credentials(Input):
    username: Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{2,63}$")]
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.lower()

    @field_validator("password")
    @classmethod
    def validate_unicode_password(cls, value: SecretStr) -> SecretStr:
        try:
            value.get_secret_value().encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("Password must be valid Unicode.") from None
        return value


class Signup(ProfileInput, Credentials):
    password: Annotated[SecretStr, Field(min_length=15, max_length=128)]


class ProfilePatch(ProfileFields):
    city: City | None = None
    diet: Diet | None = None
    allergens: Annotated[list[Allergen], Field(max_length=32)] | None = None
    budget: Budget | None = None
    address: Address | None = None

    @model_validator(mode="after")
    def reject_null_fields(self):
        if any(
            getattr(self, field) is None
            for field in self.model_fields_set - {"address"}
        ):
            raise ValueError("Only address may be cleared with null.")
        return self


class ProfileView(BaseModel):
    user_id: UUID
    city: City
    diet: Diet
    allergens: list[Allergen]
    budget: Budget
    address: Address
    revision: int


class TokenResponse(BaseModel):
    token: str
