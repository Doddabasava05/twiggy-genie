from __future__ import annotations

import math
from dataclasses import dataclass

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.models.commerce import Dish, DishAllergen, Restaurant
from app.core.config import get_settings
from app.core.allergens import UNKNOWN_ALLERGEN_TOKEN

EARTH_RADIUS_KM = 6371.0088


@dataclass(frozen=True)
class SearchFilters:
    city: str | None = None
    cuisine: str | None = None
    vegetarian: bool | None = None
    jain_friendly: bool | None = None
    min_rating: float | None = None
    min_price_band: int | None = None
    max_price_band: int | None = None
    min_price: int | None = None
    max_price: int | None = None
    is_open: bool | None = None
    max_eta_minutes: int | None = None
    delivery_latitude: float | None = None
    delivery_longitude: float | None = None


@dataclass(frozen=True)
class Eta:
    minutes: int
    is_fallback: bool
    distance_km: float


def haversine_km(latitude_a: float, longitude_a: float, latitude_b: float, longitude_b: float) -> float:
    """Return great-circle distance using the Haversine formula."""
    lat_a, lat_b = math.radians(latitude_a), math.radians(latitude_b)
    delta_lat = lat_b - lat_a
    delta_lon = math.radians(longitude_b - longitude_a)
    value = math.sin(delta_lat / 2) ** 2 + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(value)))


def city_centroid(db: Session, city: str) -> tuple[float, float] | None:
    result = db.execute(
        select(func.avg(Restaurant.latitude), func.avg(Restaurant.longitude)).where(
            func.lower(Restaurant.city) == city.strip().lower()
        )
    ).one()
    if result[0] is None or result[1] is None:
        return None
    return float(result[0]), float(result[1])


def calculate_eta(
    db: Session,
    restaurant: Restaurant,
    prep_minutes: int,
    delivery_latitude: float | None,
    delivery_longitude: float | None,
    fallback_city: str | None = None,
) -> Eta:
    if (delivery_latitude is None) != (delivery_longitude is None):
        raise ValueError("delivery latitude and longitude must be provided together")
    if delivery_latitude is None:
        centroid = city_centroid(db, fallback_city or restaurant.city)
        if centroid is None:
            # A restaurant is itself a deterministic final fallback if its city has no centroid data.
            centroid = (restaurant.latitude, restaurant.longitude)
        destination_latitude, destination_longitude = centroid
        fallback = True
    else:
        destination_latitude, destination_longitude = delivery_latitude, delivery_longitude
        fallback = False
    distance = haversine_km(restaurant.latitude, restaurant.longitude, destination_latitude, destination_longitude)
    travel_minutes = math.ceil(distance / get_settings().average_travel_speed_kmh * 60)
    return Eta(minutes=prep_minutes + travel_minutes, is_fallback=fallback, distance_km=distance)


def search_restaurants(db: Session, filters: SearchFilters) -> list[tuple[Restaurant, int, bool]]:
    query = select(Restaurant)
    if filters.city:
        query = query.where(func.lower(Restaurant.city) == filters.city.strip().lower())
    if filters.cuisine:
        query = query.where(func.lower(Restaurant.cuisine) == filters.cuisine.strip().lower())
    if filters.min_rating is not None:
        query = query.where(Restaurant.rating >= filters.min_rating)
    if filters.min_price_band is not None:
        query = query.where(Restaurant.price_band >= filters.min_price_band)
    if filters.max_price_band is not None:
        query = query.where(Restaurant.price_band <= filters.max_price_band)
    if filters.is_open is not None:
        query = query.where(Restaurant.is_open.is_(filters.is_open))
    item_conditions = [Dish.restaurant_id == Restaurant.id]
    if filters.vegetarian is True:
        item_conditions.append(Dish.veg_type == "veg")
    elif filters.vegetarian is False:
        item_conditions.append(Dish.veg_type.in_(("egg", "nonveg")))
    if filters.jain_friendly is True:
        item_conditions.extend((Dish.veg_type == "veg", Dish.jain_friendly.is_(True)))
    elif filters.jain_friendly is False:
        item_conditions.append(Dish.jain_friendly.is_(False))
    if filters.min_price is not None:
        item_conditions.append(Dish.price >= filters.min_price)
    if filters.max_price is not None:
        item_conditions.append(Dish.price <= filters.max_price)
    query = query.where(exists(select(Dish.id).where(*item_conditions)))

    restaurants = db.scalars(query.order_by(Restaurant.id)).all()
    if not restaurants:
        return []
    prep_query = select(Dish.restaurant_id, func.min(Dish.prep_minutes)).where(
        Dish.restaurant_id.in_([item.id for item in restaurants])
    )
    if filters.vegetarian is True:
        prep_query = prep_query.where(Dish.veg_type == "veg")
    elif filters.vegetarian is False:
        prep_query = prep_query.where(Dish.veg_type.in_(("egg", "nonveg")))
    if filters.jain_friendly is True:
        prep_query = prep_query.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
    elif filters.jain_friendly is False:
        prep_query = prep_query.where(Dish.jain_friendly.is_(False))
    if filters.min_price is not None:
        prep_query = prep_query.where(Dish.price >= filters.min_price)
    if filters.max_price is not None:
        prep_query = prep_query.where(Dish.price <= filters.max_price)
    prep_query = prep_query.group_by(Dish.restaurant_id)
    prep_by_restaurant = {restaurant_id: prep for restaurant_id, prep in db.execute(prep_query).all()}
    results: list[tuple[Restaurant, int, bool]] = []
    for restaurant in restaurants:
        fastest_prep = prep_by_restaurant.get(restaurant.id)
        if fastest_prep is None:
            continue
        eta = calculate_eta(
            db, restaurant, int(fastest_prep), filters.delivery_latitude, filters.delivery_longitude
        )
        if filters.max_eta_minutes is not None and eta.minutes > filters.max_eta_minutes:
            continue
        results.append((restaurant, eta.minutes, eta.is_fallback))
    return results


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    delivery_latitude: float | None = None,
    delivery_longitude: float | None = None,
) -> tuple[Restaurant, list[tuple[Dish, list[str], bool, int, bool]]] | None:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        return None
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)).all()
    allergen_rows = db.execute(
        select(DishAllergen.dish_id, DishAllergen.allergen)
        .where(DishAllergen.dish_id.in_([dish.id for dish in dishes]))
        .order_by(DishAllergen.allergen)
    ).all() if dishes else []
    allergens_by_dish: dict[str, list[str]] = {}
    for dish_id, allergen in allergen_rows:
        allergens_by_dish.setdefault(dish_id, []).append(allergen)
    menu = []
    for dish in dishes:
        eta = calculate_eta(db, restaurant, dish.prep_minutes, delivery_latitude, delivery_longitude)
        raw_allergens = allergens_by_dish.get(dish.id, [])
        metadata_known = UNKNOWN_ALLERGEN_TOKEN not in raw_allergens
        allergens = [value for value in raw_allergens if value != UNKNOWN_ALLERGEN_TOKEN]
        menu.append((dish, allergens, metadata_known, eta.minutes, eta.is_fallback))
    return restaurant, menu
