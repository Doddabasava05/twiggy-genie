from __future__ import annotations

import re

_ALIASES = {
    "peanuts": "peanut",
    "tree nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
}
UNKNOWN_ALLERGEN_TOKEN = "__unknown__"

_INGREDIENTS = {
    "shellfish": r"prawns?|shrimps?|crabs?|lobsters?|shellfish",
    "egg": r"eggs?",
    "peanut": r"peanuts?|groundnuts?",
    "dairy": r"dairy|milk|butter|paneer|cheese|yogh?urt|cream",
    "soy": r"soy|soya|tofu",
    "tree_nut": r"tree[ _-]nuts?|cashews?|almonds?|walnuts?|pistachios?",
}


def ingredient_conflicts(text: str, allergens: list[str]) -> set[str]:
    """Explicit ingredient names supplement declared metadata, never override it."""
    return {a for a in allergens if re.search(
        rf"\b(?:{_INGREDIENTS.get(a, re.escape(a))})\b", text, re.I
    )}


def normalize_allergen(value: str) -> str:
    token = re.sub(r"\s+", " ", value.strip().lower().replace("-", " "))
    return _ALIASES.get(token, token.replace(" ", "_"))


def normalize_allergens(values: list[str]) -> list[str]:
    return sorted({normalize_allergen(value) for value in values if value.strip()})
