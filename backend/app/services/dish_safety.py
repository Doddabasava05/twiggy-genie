"""One set of dish checks for profile-aware discovery and commerce."""
from app.core.allergens import UNKNOWN_ALLERGEN_TOKEN, ingredient_conflicts, normalize_allergens
from app.models.commerce import Dish


def _diet_violation(diet: str, dish: Dish) -> bool:
    if diet == "veg":
        return dish.veg_type != "veg"
    if diet == "jain":
        return dish.veg_type != "veg" or not dish.jain_friendly
    if diet == "eggetarian":
        return dish.veg_type not in ("veg", "egg")
    return diet != "nonveg"


def dish_violations(diet: str, profile_tokens: list[str], dish: Dish, dish_tokens: list[str]) -> list[str]:
    violations: list[str] = []
    if _diet_violation(diet, dish):
        violations.append("diet_restriction")
    if profile_tokens:
        if UNKNOWN_ALLERGEN_TOKEN in dish_tokens:
            violations.append("allergen_metadata_unknown")
        else:
            canonical_dish_tokens = normalize_allergens(dish_tokens)
            matches = sorted((set(profile_tokens) & set(canonical_dish_tokens))
                             | ingredient_conflicts(dish.name, profile_tokens))
            if matches:
                violations.append("allergen_match:" + ",".join(matches))
    return violations
