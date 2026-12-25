from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.core.config import get_settings
from app.core.allergens import UNKNOWN_ALLERGEN_TOKEN, normalize_allergens
from app.database.base import Base
from app.database.session import engine, SessionLocal
from app.models import Dish, DishAllergen, Restaurant
from scripts.validate_dataset import DATA_DIR, DatasetError, validate_dataset

logger = logging.getLogger(__name__)


def import_dataset(data_dir: Path, db: Session) -> dict[str, int]:
    return _import_verified(validate_dataset(data_dir), db)


def _import_verified(data: dict[str, list[dict[str, Any]]], db: Session) -> dict[str, int]:
    restaurants = data["restaurants"]
    dishes = data["dishes"]
    restaurant_ids = {str(row["id"]) for row in restaurants}
    if len(restaurant_ids) != len(restaurants):
        raise ValueError("Restaurant source IDs are not unique")
    dish_ids = [str(row["id"]) for row in dishes]
    if len(set(dish_ids)) != len(dish_ids):
        raise ValueError("Dish source IDs are not unique")
    missing_refs = sorted({str(row["restaurant_id"]) for row in dishes} - restaurant_ids)
    if missing_refs:
        raise ValueError(f"Dish references unknown restaurants: {', '.join(missing_refs)}")

    restaurant_created = restaurant_updated = dish_created = dish_updated = 0
    with db.begin():
        for row in restaurants:
            item = db.get(Restaurant, str(row["id"]))
            if item is None:
                item = Restaurant(id=str(row["id"]))
                db.add(item)
                restaurant_created += 1
            else:
                restaurant_updated += 1
            item.name = row["name"]
            item.city = row["city"]
            item.cuisine = row["cuisine"]
            item.description = row["description"]
            item.latitude = float(row["lat"])
            item.longitude = float(row["lng"])
            item.rating = float(row["rating"])
            item.open_hours = row["open_hours"]
            item.is_open = bool(row["is_open"])
            item.price_band = int(row["price_band"])
        db.flush()

        for row in dishes:
            item = db.get(Dish, str(row["id"]))
            if item is None:
                item = Dish(id=str(row["id"]))
                db.add(item)
                dish_created += 1
            else:
                dish_updated += 1
            item.restaurant_id = str(row["restaurant_id"])
            item.name = row["name"]
            item.veg_type = row["veg_type"]
            item.jain_friendly = bool(row["jain_friendly"])
            item.spice_level = int(row["spice_level"])
            item.price = int(row["price"])
            item.prep_minutes = int(row["prep_minutes"])
            item.rating = float(row["rating"])
            raw_allergens = row.get("allergens")
            item.allergens = (
                [DishAllergen(allergen=UNKNOWN_ALLERGEN_TOKEN)]
                if raw_allergens is None
                else [DishAllergen(allergen=token) for token in normalize_allergens(raw_allergens)]
            )

    return {
        "restaurants_read": len(restaurants), "restaurants_created": restaurant_created,
        "restaurants_updated": restaurant_updated, "dishes_read": len(dishes),
        "dishes_created": dish_created, "dishes_updated": dish_updated,
        "restaurant_count": len(restaurant_ids),
        "dish_count": len(dish_ids),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Idempotently import Twiggy dataset JSON files")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="Directory containing the six original v1 files")
    args = parser.parse_args()
    get_settings().validate_evaluation_database()
    try:
        data = validate_dataset(args.data_dir)
    except DatasetError as exc:
        parser.error(str(exc))
    if get_settings().app_env.casefold() == "evaluation":
        get_settings().evaluation_database_path.parent.mkdir(parents=True, exist_ok=True)
    configure_logging()
    if not get_settings().production:
        Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        summary = _import_verified(data, db)
        logger.info("Dataset import summary: %s", json.dumps(summary, sort_keys=True))
        print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
