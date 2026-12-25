from __future__ import annotations

from pydantic import BaseModel, ConfigDict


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
