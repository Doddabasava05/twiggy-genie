from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.session import make_engine
from app.models import Dish, DishAllergen, Restaurant
from scripts.import_dataset import import_dataset
from scripts.validate_dataset import DATA_DIR


def test_dataset_import_and_rerun_are_idempotent() -> None:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        first = import_dataset(DATA_DIR, db)
        second = import_dataset(DATA_DIR, db)
        assert first["restaurants_created"] == 120
        assert first["dishes_created"] == 3000
        assert second["restaurants_created"] == 0
        assert second["dishes_created"] == 0
        assert second["restaurants_updated"] == 120
        assert second["dishes_updated"] == 3000
        assert db.scalar(select(func.count()).select_from(Restaurant)) == 120
        assert db.scalar(select(func.count()).select_from(Dish)) == 3000
        assert db.scalar(select(func.count()).select_from(DishAllergen)) > 0
        assert db.get(Dish, "D0001").restaurant_id == "R001"


def test_repeated_dish_names_are_preserved() -> None:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        import_dataset(DATA_DIR, db)
        same_name_count = db.scalar(select(func.count()).select_from(Dish).where(Dish.name == "Rava Upma"))
        assert same_name_count > 1


def test_foreign_keys_and_expected_indexes_exist() -> None:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    inspector = __import__("sqlalchemy").inspect(engine)
    fk_names = {fk["referred_table"] for fk in inspector.get_foreign_keys("dishes")}
    index_names = {index["name"] for index in inspector.get_indexes("dishes")}
    assert "restaurants" in fk_names
    assert "ix_dishes_restaurant_price" in index_names
