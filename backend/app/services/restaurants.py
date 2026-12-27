from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.services.dish_safety import _diet_violation, dish_violations
from app.services.availability_clock import IST, kolkata_now

from app.models.commerce import Dish, DishAllergen, Restaurant
from app.core.config import get_settings
from app.core.allergens import UNKNOWN_ALLERGEN_TOKEN

EARTH_RADIUS_KM = 6371.0088


@dataclass(frozen=True)
class SearchFilters:
    diet: str | None = None
    allergens: tuple[str, ...] = ()
    city: str | None = None
    cuisine: str | None = None
    vegetarian: bool | None = None
    jain_friendly: bool | None = None
    min_rating: float | None = None
    min_price_band: int | None = None
    max_price_band: int | None = None
    min_price: int | None = None
    max_price: int | None = None
    min_spice_level: int | None = None
    max_spice_level: int | None = None
    diet_filter: str | None = None
    is_open: bool | None = None
    max_eta_minutes: int | None = None
    delivery_latitude: float | None = None
    delivery_longitude: float | None = None
    query: str | None = None
    sort_by: str = "recommended"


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


def _operating_window(restaurant: Restaurant) -> tuple[time, time] | None:
    if not restaurant.is_open:
        return None
    try:
        start_text, end_text = restaurant.open_hours.split("-", 1)
        start = time.fromisoformat(start_text)
        end = time.fromisoformat(end_text)
        if start.tzinfo or end.tzinfo:
            return None
    except (AttributeError, ValueError):
        return None
    return start, end


def restaurant_accepts_orders(restaurant: Restaurant, at: datetime | None = None) -> bool:
    """The dataset flag gates the local schedule. Naive test times denote IST."""
    window = _operating_window(restaurant)
    if window is None:
        return False
    start, end = window
    if start == end:
        return True
    if at is None:
        at = kolkata_now()
    elif at.tzinfo is not None:
        at = at.astimezone(IST)
    current = at.time()
    if start < end:
        return start <= current < end
    # Overnight window, e.g. 18:00–02:00.
    return current >= start or current < end


def _matching_restaurants(db: Session, filters: SearchFilters) -> list[tuple[Restaurant, int]]:
    query = select(Restaurant, Dish).join(Dish, Dish.restaurant_id == Restaurant.id)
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
    item_conditions = []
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
    if filters.min_spice_level is not None:
        item_conditions.append(Dish.spice_level >= filters.min_spice_level)
    if filters.max_spice_level is not None:
        item_conditions.append(Dish.spice_level <= filters.max_spice_level)
    query = query.where(*item_conditions).order_by(Restaurant.id)
    if filters.allergens:
        query = query.options(selectinload(Dish.allergens))
    matches: dict[str, tuple[Restaurant, int]] = {}
    allergens = list(filters.allergens)
    q = filters.query.strip().lower() if filters.query else None
    for restaurant, dish in db.execute(query):
        if q and not (
            q in restaurant.name.lower()
            or q in restaurant.cuisine.lower()
            or q in dish.name.lower()
        ):
            continue
        if filters.diet_filter and _diet_violation(filters.diet_filter, dish):
            continue
        if filters.diet and dish_violations(
            filters.diet, allergens, dish, [a.allergen for a in dish.allergens] if allergens else []
        ):
            continue
        if restaurant.id not in matches or dish.prep_minutes < matches[restaurant.id][1]:
            matches[restaurant.id] = restaurant, dish.prep_minutes
    return list(matches.values())


def matching_dishes_for_query(
    db: Session,
    filters: SearchFilters,
    restaurant_ids: list[str],
) -> dict[str, list[Dish]]:
    """Return eligible dishes matching filters.query per restaurant, preserving dish IDs and safety rules."""
    if not filters.query or not restaurant_ids:
        return {}
    q = filters.query.strip().lower()
    if not q:
        return {}
    stmt = (
        select(Dish)
        .where(Dish.restaurant_id.in_(restaurant_ids), func.lower(Dish.name).contains(q))
        .order_by(Dish.rating.desc(), Dish.id)
    )
    if filters.vegetarian is True:
        stmt = stmt.where(Dish.veg_type == "veg")
    elif filters.vegetarian is False:
        stmt = stmt.where(Dish.veg_type.in_(("egg", "nonveg")))
    if filters.jain_friendly is True:
        stmt = stmt.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
    elif filters.jain_friendly is False:
        stmt = stmt.where(Dish.jain_friendly.is_(False))
    if filters.min_price is not None:
        stmt = stmt.where(Dish.price >= filters.min_price)
    if filters.max_price is not None:
        stmt = stmt.where(Dish.price <= filters.max_price)
    if filters.min_spice_level is not None:
        stmt = stmt.where(Dish.spice_level >= filters.min_spice_level)
    if filters.max_spice_level is not None:
        stmt = stmt.where(Dish.spice_level <= filters.max_spice_level)
    if filters.allergens:
        stmt = stmt.options(selectinload(Dish.allergens))
    allergens = list(filters.allergens)
    by_restaurant: dict[str, list[Dish]] = {}
    for dish in db.scalars(stmt):
        if filters.diet_filter and _diet_violation(filters.diet_filter, dish):
            continue
        if filters.diet and dish_violations(
            filters.diet, allergens, dish, [a.allergen for a in dish.allergens] if allergens else []
        ):
            continue
        bucket = by_restaurant.setdefault(dish.restaurant_id, [])
        if len(bucket) < 3:
            bucket.append(dish)
    return by_restaurant


def opening_status(db: Session, filters: SearchFilters) -> tuple[datetime, bool, datetime | None]:
    """Find the next daily opening among the dashboard's matching restaurants."""
    now = kolkata_now()
    earliest = None
    for restaurant, prep in _matching_restaurants(db, filters):
        if filters.max_eta_minutes is not None:
            eta = calculate_eta(db, restaurant, prep, filters.delivery_latitude, filters.delivery_longitude)
            if eta.minutes > filters.max_eta_minutes:
                continue
        if restaurant_accepts_orders(restaurant, now):
            return now, True, None
        window = _operating_window(restaurant)
        if window is None:
            continue
        opening = datetime.combine(now.date(), window[0], tzinfo=now.tzinfo)
        if opening <= now:
            opening += timedelta(days=1)
        if earliest is None or opening < earliest:
            earliest = opening
    return now, False, earliest


def search_restaurants(db: Session, filters: SearchFilters) -> list[tuple[Restaurant, int, bool, bool]]:
    restaurants = _matching_restaurants(db, filters)
    results: list[tuple[Restaurant, int, bool, bool]] = []
    # Use one timestamp for both filtering and the displayed status, even at closing time.
    now = kolkata_now()
    for restaurant, fastest_prep in restaurants:
        accepting = restaurant_accepts_orders(restaurant, now)
        if filters.is_open is not None and accepting != filters.is_open:
            continue
        eta = calculate_eta(
            db, restaurant, int(fastest_prep), filters.delivery_latitude, filters.delivery_longitude
        )
        if filters.max_eta_minutes is not None and eta.minutes > filters.max_eta_minutes:
            continue
        results.append((restaurant, eta.minutes, eta.is_fallback, accepting))
    if filters.sort_by == "rating":
        results.sort(key=lambda row: (-row[0].rating, row[1], row[0].id))
    elif filters.sort_by == "eta":
        results.sort(key=lambda row: (row[1], -row[0].rating, row[0].id))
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
