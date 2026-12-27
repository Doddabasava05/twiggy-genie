from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, model_validator


class MatchedDish(BaseModel):
    id: str
    name: str
    price: int


class OpeningStatus(BaseModel):
    checked_at: datetime
    open_now: bool
    next_open_at: datetime | None


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    latitude: float
    longitude: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    estimated_eta_minutes: int
    eta_is_fallback: bool
    matched_dishes: list[MatchedDish] = []


class DishSummary(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_metadata_known: bool = True
    price: int
    prep_minutes: int
    rating: float
    estimated_eta_minutes: int
    eta_is_fallback: bool


class RestaurantMenu(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    restaurant: RestaurantSummary
    dishes: list[DishSummary]

    @model_validator(mode="after")
    def unique_menu_records(self):
        # Primary keys identify options. Equal names or prices never establish identity.
        records: dict[str, DishSummary] = {}
        for dish in self.dishes:
            if dish.restaurant_id != self.restaurant.id:
                raise ValueError("Dish belongs to another restaurant")
            if records.setdefault(dish.id, dish) != dish:
                raise ValueError("Conflicting records for the same dish ID")
        self.dishes = list(records.values())
        return self
