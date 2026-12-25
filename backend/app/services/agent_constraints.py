"""Turn-level constraints. All catalog and cart facts come from MCP."""
import re
from dataclasses import dataclass, field

_PRICE = re.compile(
    r"\b(under|below|less than|up to|upto|within|at most|no more than|max(?:imum)?|budget)"
    r"(?:\s+(?:of|is|up to))?\s*[:=]?\s*(?:₹|rs\.?|inr)?\s*"
    r"(\d+(?:,\d{2,3})*)(?!\w|\s*(?:min(?:ute)?s?|hours?|people|servings?)\b)", re.I
)


def budget_limit(text, default=None):
    limits = [] if default is None else [default]
    for match in _PRICE.finditer(text):
        amount = int(match[2].replace(",", ""))
        strict = match[1].lower() in {"under", "below", "less than"}
        limits.append(amount - int(strict))
    return min(limits, default=None)


@dataclass(frozen=True)
class RequestFilters:
    city: str
    budget: int | None
    dish: str | None
    cuisine: str | None

    @classmethod
    def parse(cls, text, profile):
        dish = re.search(r"\b(chicken|paneer)\s+biryanis?\b", text, re.I)
        cuisine = re.search(r"\b(Chinese|North Indian|South Indian|Seafood|Healthy|Street Food)\b", text, re.I)
        return cls(profile.city, budget_limit(text, profile.default_budget),
                   dish[1].title() + " Biryani" if dish else None,
                   cuisine[1].title() if cuisine else None)

    def search(self, args):
        args["city"] = self.city
        if self.cuisine:
            args["cuisine"] = self.cuisine
        if self.budget is not None:
            limit = args.get("max_price")
            args["max_price"] = max(0, self.budget if limit is None else min(limit, self.budget))

    def matches(self, dish):
        return (not self.dish or self.dish.casefold() in dish["name"].casefold()) and (
            self.budget is None or dish["price"] <= self.budget
        )

    def unavailable(self, *, checked_menus=False):
        cap = f" within your ₹{self.budget} budget" if self.budget is not None else ""
        where = f"on the {self.city} menus I checked" if checked_menus else f"in {self.city}"
        return (f"I couldn't verify an available {self.dish} {where}{cap}. "
                "Would you like me to look for an alternative dish?")


@dataclass
class DishDiscovery:
    """Only successful, filtered MCP reads from this turn count as evidence."""
    cache: dict = field(default_factory=dict)
    restaurants: set[str] = field(default_factory=set)
    menus: set[str] = field(default_factory=set)
    matched: bool = False
    stalled: bool = False

    @staticmethod
    def key(name, args):
        if name not in {"search_restaurants", "get_menu"}:
            return None
        # Search compares city and cuisine case-insensitively. Preserve ID case,
        # explicit False, and numeric limits including zero.
        return name, tuple(sorted(
            (k, v.strip().casefold() if k in {"city", "cuisine"} and isinstance(v, str) else v)
            for k, v in args.items() if v is not None
        ))

    def record(self, key, payload):
        self.cache[key] = payload
        if key[0] == "get_menu":
            self.menus.add(payload["restaurant"]["id"])
            self.matched |= bool(payload["dishes"])
            self.stalled = False
        else:
            ids = {row["id"] for row in payload["restaurants"]}
            self.stalled = len(self.menus) >= 2 and not ids.difference(self.restaurants, self.menus)
            self.restaurants.update(ids)

    def exhausted(self):
        # A single menu miss or empty cuisine search still leaves room to broaden.
        return not self.matched and (self.stalled or (
            len(self.menus) >= 2 and bool(self.restaurants) and self.restaurants <= self.menus
        ))


class CartClarification(ValueError):
    pass


def mutation_args(text, args, cart, quantity):
    """Resolve absolute versus incremental edits against the authenticated cart."""
    mode = args.get("mode", "add")
    remove = re.search(r"\b(remove|delete|take out)\b", text, re.I)
    edit = re.search(r"\b(make|set|change|update|adjust|replace)\b", text, re.I)
    line = next((i for i in cart["items"] if i["dish_id"] == args.get("dish_id")), None)
    if len(cart["items"]) > 1 and re.search(r"\b(it|that|this|them|those|these)\b", text, re.I):
        raise CartClarification("Which dish in your cart do you mean?")
    if remove:
        if not line:
            raise CartClarification("That item isn't in your cart. Which item should I remove?")
        return {**args, "mode": "remove"}
    if mode not in {"add", "set"}:
        raise CartClarification("Do you want to add, change or remove an item?")
    if edit:
        if not line:
            raise CartClarification("That item isn't in your cart. Which dish should I add, and how many?")
        if quantity is None:
            raise CartClarification("What quantity should I set for that dish?")
        return {**args, "mode": "set", "quantity": quantity}
    if line and mode == "set" and not re.search(r"\b(add|more|another|include)\b", text, re.I):
        raise CartClarification("Should I add more portions or change the existing quantity?")
    return {**args, "mode": "add", "quantity": quantity if quantity is not None else args.get("quantity", 1)}
