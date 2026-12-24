from typing import Literal

City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"]
Allergen = Literal["peanut", "tree_nut", "dairy", "soy", "gluten", "egg", "shellfish"]

ALLERGEN_ALIASES = {
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nuts": "tree_nut",
    "soya": "soy",
}


def normalize_allergen_aliases(value):
    if not isinstance(value, list):
        return value
    normalized = []
    for item in value:
        if isinstance(item, str):
            item = item.strip().lower().replace("-", "_").replace(" ", "_")
            item = ALLERGEN_ALIASES.get(item, item)
        normalized.append(item)
    return normalized
