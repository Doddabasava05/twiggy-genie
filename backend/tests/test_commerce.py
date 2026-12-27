from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import sqlite3
from threading import Barrier
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.allergens import UNKNOWN_ALLERGEN_TOKEN
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models.commerce import Dish, DishAllergen, Order
from app.models.order_confirmation import OrderConfirmation
from app.models.identity import User
from app.services.commerce import CommerceError, decrement_cart_item, restaurant_accepts_orders
from app.models.commerce import Restaurant
from scripts.import_dataset import import_dataset
from scripts.validate_dataset import DATA_DIR


@pytest.fixture(scope="module")
def commerce_context() -> Iterator[tuple[TestClient, Any]]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        import_dataset(DATA_DIR, db)
        for restaurant_id in ("R001", "R002"):
            restaurant = db.get(Restaurant, restaurant_id)
            restaurant.open_hours = "00:00-00:00"
            restaurant.is_open = True
        db.commit()

    def override_get_db() -> Iterator[Session]:
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.clear()
    engine.dispose()


def create_evaluation_user(client: TestClient, *, diet: str = "veg", allergens: list[str] | None = None, budget: int = 10000) -> tuple[str, str]:
    response = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": "Bengaluru", "budget": budget},
    )
    assert response.status_code == 200
    token = response.json()["token"]
    profile = client.get("/api/profile", headers=auth(token)).json()
    # User ID is available through the user-owned profile's authenticated DB token in tests via the address-free route path.
    return token, profile["diet"]


def create_registered_user(client: TestClient, email: str, *, diet: str = "veg", allergens: list[str] | None = None, budget: int = 10000) -> str:
    response = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-123"})
    assert response.status_code == 201
    token = response.json()["token"]
    profile = client.put(
        "/api/profile", headers=auth(token),
        json={"diet": diet, "allergens": allergens or [], "city": "Bengaluru", "default_budget": budget},
    )
    assert profile.status_code == 200
    return token


def add_real_address(client: TestClient, token: str, *, latitude: float = 13.04221, longitude: float = 77.61355) -> int:
    response = client.post(
        "/api/addresses", headers=auth(token),
        json={"label": "Home", "address_text": "12 Example Street, Bengaluru", "city": "Bengaluru", "latitude": latitude, "longitude": longitude},
    )
    assert response.status_code == 201
    return response.json()["id"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def add_item(client: TestClient, token: str, dish_id: str = "D0001", quantity: int = 1) -> dict[str, Any]:
    return client.post(
        "/api/cart/items", headers=auth(token), json={"dish_id": dish_id, "quantity": quantity}
    ).json()


def get_preview(client: TestClient, token: str) -> dict[str, Any]:
    response = client.post("/api/cart/preview", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def place(client: TestClient, token: str, confirmation_id: str):
    return client.post("/api/orders", headers=auth(token), json={"confirmation_id": confirmation_id})


def test_cart_crud_versions_totals_and_empty_cart(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "cart-crud@example.com")
    empty = client.get("/api/cart", headers=auth(token)).json()
    assert empty["items"] == [] and empty["total"] == 0
    first = add_item(client, token, quantity=2)
    assert first["cart_version"] == 1 and first["total"] == 686
    added = add_item(client, token, quantity=1)
    assert added["cart_version"] == 2 and added["items"][0]["quantity"] == 3
    updated = client.put("/api/cart/items/D0001", headers=auth(token), json={"quantity": 4})
    assert updated.status_code == 200
    assert updated.json()["cart_version"] == 3 and updated.json()["total"] == 1372
    removed = client.delete("/api/cart/items/D0001", headers=auth(token))
    assert removed.status_code == 200
    assert removed.json()["cart_version"] == 4 and removed.json()["items"] == []
    assert client.delete("/api/cart/items/D0001", headers=auth(token)).status_code == 404


def test_decrement_from_two_persists_one_item(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "cart-decrement@example.com")
    before = add_item(client, token, quantity=2)
    assert before["items"][0]["quantity"] == 2

    response = client.put("/api/cart/items/D0001", headers=auth(token), json={"quantity": 1})

    assert response.status_code == 200
    updated = response.json()
    assert updated["cart_version"] == before["cart_version"] + 1
    assert len(updated["items"]) == 1
    item = updated["items"][0]
    assert (item["dish_id"], item["quantity"]) == ("D0001", 1)
    assert updated["total"] == item["unit_price"]
    assert client.get("/api/cart", headers=auth(token)).json() == updated


def test_decrement_removes_only_the_last_unit_and_keeps_other_dishes(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "decrement-sequence@example.com", diet="nonveg")
    assert add_item(client, token, quantity=3)["items"][0]["quantity"] == 3
    cart = add_item(client, token, dish_id="D0002")
    other = next(item for item in cart["items"] if item["dish_id"] == "D0002")
    endpoint = "/api/cart/items/D0001/decrement"

    for remaining in (2, 1, 0):
        response = client.post(endpoint, headers=auth(token), json={"cart_version": cart["cart_version"]})
        assert response.status_code == 200
        updated = response.json()
        assert updated["cart_version"] == cart["cart_version"] + 1
        assert updated["cart_id"] == cart["cart_id"]
        lines = {item["dish_id"]: item for item in updated["items"]}
        assert lines["D0002"] == other
        if remaining:
            assert lines["D0001"]["quantity"] == remaining
            assert lines["D0001"]["line_total"] == remaining * lines["D0001"]["unit_price"]
        else:
            assert "D0001" not in lines
        assert updated["total"] == sum(item["line_total"] for item in lines.values())
        assert client.get("/api/cart", headers=auth(token)).json() == updated
        cart = updated

    assert client.post(endpoint, headers=auth(token), json={"cart_version": cart["cart_version"]}).status_code == 404
    assert client.get("/api/cart", headers=auth(token)).json() == cart


def test_rapid_decrements_cannot_both_use_the_same_cart_version(commerce_context, tmp_path) -> None:
    client, engine = commerce_context
    email = "decrement-concurrent@example.com"
    token = create_registered_user(client, email)
    original = add_item(client, token, quantity=2)
    path = tmp_path / "concurrent.sqlite"
    # Use independent connections rather than the shared in-memory test connection.
    with sqlite3.connect(path) as copy:
        with engine.connect() as source:
            source.connection.driver_connection.backup(copy)
    concurrent = create_engine(f"sqlite:///{path}")
    ready = Barrier(2, timeout=10)

    def attempt():
        with Session(concurrent) as db:
            user = db.scalar(select(User).where(User.email == email))
            assert user is not None
            ready.wait()
            try:
                return decrement_cart_item(db, user, "D0001", original["cart_version"])
            except CommerceError as exc:
                assert exc.status_code == 409 and exc.code == "cart_stale"
                return None

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: attempt(), range(2)))
        successful = [cart for cart in results if cart is not None]
        assert len(successful) == 1
        assert successful[0]["items"][0]["quantity"] == 1
        with concurrent.connect() as db:
            assert db.exec_driver_sql("select quantity from cart_items where cart_id = ?", (original["cart_id"],)).all() == [(1,)]
    finally:
        concurrent.dispose()


def test_cart_isolation_and_single_restaurant_rule(commerce_context) -> None:
    client, _ = commerce_context
    first = create_registered_user(client, "owner@example.com")
    second = create_registered_user(client, "other@example.com")
    assert add_item(client, first)["items"]
    assert client.get("/api/cart", headers=auth(second)).json()["items"] == []
    assert client.put("/api/cart/items/D0001", headers=auth(second), json={"quantity": 3}).status_code == 404
    mixed = client.post("/api/cart/items", headers=auth(first), json={"dish_id": "D0027", "quantity": 1})
    assert mixed.status_code == 409


def test_invalid_dish_diet_and_allergens_are_rejected(commerce_context) -> None:
    client, engine = commerce_context
    vegetarian = create_registered_user(client, "diet-check@example.com", diet="veg")
    assert client.post("/api/cart/items", headers=auth(vegetarian), json={"dish_id": "D0002"}).status_code == 409
    peanut_allergic = create_registered_user(client, "peanut-check@example.com", allergens=["peanuts"])
    assert client.post("/api/cart/items", headers=auth(peanut_allergic), json={"dish_id": "D0010"}).status_code == 409
    assert client.post("/api/cart/items", headers=auth(vegetarian), json={"dish_id": "missing"}).status_code == 404

    with Session(engine) as db:
        unknown = Dish(
            id="DTESTUNK", restaurant_id="R001", name="Unknown allergen sample", veg_type="veg",
            jain_friendly=True, spice_level=0, price=100, prep_minutes=10, rating=4.0,
        )
        db.add(unknown)
        db.add(DishAllergen(dish_id=unknown.id, allergen=UNKNOWN_ALLERGEN_TOKEN))
        db.commit()
    assert client.post("/api/cart/items", headers=auth(peanut_allergic), json={"dish_id": "DTESTUNK"}).status_code == 409
    unknown_menu = client.get("/api/restaurants/R001/menu").json()
    unknown_line = next(dish for dish in unknown_menu["dishes"] if dish["id"] == "DTESTUNK")
    assert unknown_line["allergens"] == [] and unknown_line["allergen_metadata_known"] is False


def test_jain_and_eggetarian_diet_rules(commerce_context) -> None:
    client, _ = commerce_context
    jain = create_registered_user(client, "jain-check@example.com", diet="jain")
    assert client.post("/api/cart/items", headers=auth(jain), json={"dish_id": "D0008"}).status_code == 409
    assert add_item(client, jain, "D0005")["is_valid"] is True
    eggetarian = create_registered_user(client, "egg-check@example.com", diet="eggetarian")
    assert add_item(client, eggetarian, "D0005")["is_valid"] is True
    assert client.post("/api/cart/items", headers=auth(eggetarian), json={"dish_id": "D0002"}).status_code == 409


def test_cart_view_revalidates_after_profile_changes(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "profile-change@example.com", diet="nonveg")
    assert add_item(client, token, "D0002")["is_valid"]
    changed = client.put(
        "/api/profile", headers=auth(token),
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "default_budget": 10000},
    )
    assert changed.status_code == 200
    cart = client.get("/api/cart", headers=auth(token)).json()
    assert cart["is_valid"] is False
    assert any("diet_restriction" in issue for issue in cart["violations"])
    assert client.post("/api/cart/preview", headers=auth(token)).status_code == 409


@pytest.mark.parametrize("restaurant_id,clock,available", [
    ("R003", "09:59", False), ("R003", "10:00", True), ("R003", "23:00", False),
    ("R010", "17:59", False), ("R010", "18:00", True), ("R010", "01:59", True),
    ("R010", "02:00", False), ("R013", "12:00", False),
])
def test_search_menu_and_selected_dish_share_availability(
    commerce_context, monkeypatch, restaurant_id, clock, available
):
    client, _ = commerce_context
    now = datetime.fromisoformat(f"2026-12-26T{clock}:00+05:30")
    monkeypatch.setattr("app.services.restaurants.kolkata_now", lambda: now)
    token, _ = create_evaluation_user(client, diet="nonveg")
    for flag in (True, False):
        results = client.get("/api/restaurants", params={"is_open": flag}).json()
        assert all(row["is_open"] is flag for row in results)
        assert (restaurant_id in {row["id"] for row in results}) == (available == flag)
    menu = client.get(f"/api/restaurants/{restaurant_id}/menu").json()
    assert menu["restaurant"]["is_open"] is available
    dish = menu["dishes"][0]
    assert dish["restaurant_id"] == restaurant_id
    added = client.post("/api/cart/items", headers=auth(token), json={"dish_id": dish["id"], "quantity": 1})
    if available:
        assert added.status_code == 201
        assert added.json()["restaurant_id"] == restaurant_id
        assert added.json()["items"][0]["dish_id"] == dish["id"]
    else:
        assert added.status_code == 409
        assert added.json()["detail"]["code"] == "restaurant_closed"
        assert client.get("/api/cart", headers=auth(token)).json()["items"] == []


def test_overnight_hours_convert_utc_to_kolkata():
    restaurant = Restaurant(is_open=True, open_hours="18:00-02:00")
    assert restaurant_accepts_orders(restaurant, datetime(2026, 1, 1, 12, 30, tzinfo=timezone.utc))
    assert not restaurant_accepts_orders(restaurant, datetime(2026, 1, 1, 20, 30, tzinfo=timezone.utc))
    restaurant.open_hours = "invalid"
    assert not restaurant_accepts_orders(restaurant)


def test_closed_restaurants_and_overnight_hours(commerce_context) -> None:
    client, engine = commerce_context
    token = create_registered_user(client, "closed-restaurant@example.com")
    # R013 is explicitly closed in the source dataset.
    closed_dish = "D0301"
    response = client.post("/api/cart/items", headers=auth(token), json={"dish_id": closed_dish})
    assert response.status_code == 409
    with Session(engine) as db:
        overnight = db.get(Restaurant, "R010")
        assert restaurant_accepts_orders(overnight, datetime(2026, 1, 1, 23, 0)) is True
        assert restaurant_accepts_orders(overnight, datetime(2026, 1, 1, 1, 0)) is True
        assert restaurant_accepts_orders(overnight, datetime(2026, 1, 1, 12, 0)) is False


def test_preview_confirmation_requires_address_for_normal_user(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "no-address@example.com")
    add_item(client, token)
    response = client.post("/api/cart/preview", headers=auth(token))
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "address_required"


def test_placement_rechecks_address_after_preview(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "address-removed@example.com")
    address_id = add_real_address(client, token)
    add_item(client, token)
    preview = get_preview(client, token)
    assert client.delete(f"/api/addresses/{address_id}", headers=auth(token)).status_code == 204
    response = place(client, token, preview["confirmation_id"])
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "address_required"


def test_placement_rechecks_profile_allergens_after_preview(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "allergen-changed@example.com")
    add_real_address(client, token)
    add_item(client, token, "D0010")
    preview = get_preview(client, token)
    profile = client.put(
        "/api/profile", headers=auth(token),
        json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "default_budget": 10000},
    )
    assert profile.status_code == 200
    response = place(client, token, preview["confirmation_id"])
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "cart_unsafe"


def test_injected_clock_closes_restaurant_after_preview(commerce_context):
    from scripts.run_demo import DemoClock
    from contextlib import closing

    client, _ = commerce_context
    token = create_registered_user(client, "schedule-boundary@example.invalid", diet="nonveg")
    add_real_address(client, token)
    instant = datetime.fromisoformat("2026-12-26T01:59:00+05:30")
    scoped = DemoClock(app, instant)
    # The commerce fixture already owns the app lifespan.
    with closing(TestClient(scoped)) as session:
        dish = session.get("/api/restaurants/R010/menu").json()["dishes"][0]
        assert add_item(session, token, dish["id"])["is_valid"]
        preview = get_preview(session, token)
        scoped.instant += timedelta(minutes=1)
        assert not session.get("/api/restaurants/R010/menu").json()["restaurant"]["is_open"]
        assert session.post("/api/cart/preview", headers=auth(token)).json()["detail"]["code"] == "restaurant_closed"
        assert place(session, token, preview["confirmation_id"]).json()["detail"]["code"] == "restaurant_closed"


def test_preview_and_placement_recheck_restaurant_availability(commerce_context) -> None:
    client, engine = commerce_context
    token = create_registered_user(client, "restaurant-closed-after-preview@example.com")
    add_real_address(client, token)
    add_item(client, token)
    with Session(engine) as db:
        db.get(Restaurant, "R001").is_open = False
        db.commit()
    assert client.get("/api/cart", headers=auth(token)).json()["is_valid"] is False
    assert client.post("/api/cart/preview", headers=auth(token)).status_code == 409
    with Session(engine) as db:
        db.get(Restaurant, "R001").is_open = True
        db.commit()
    preview = get_preview(client, token)
    with Session(engine) as db:
        db.get(Restaurant, "R001").is_open = False
        db.commit()
    response = place(client, token, preview["confirmation_id"])
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "restaurant_closed"
    with Session(engine) as db:
        db.get(Restaurant, "R001").is_open = True
        db.commit()


def test_confirmation_is_bound_expires_and_invalidates_after_cart_change(commerce_context) -> None:
    client, engine = commerce_context
    first = create_registered_user(client, "confirm-owner@example.com")
    second = create_registered_user(client, "confirm-other@example.com")
    add_real_address(client, first)
    add_item(client, first)
    preview = get_preview(client, first)
    assert preview["confirmation_id"]
    assert place(client, second, preview["confirmation_id"]).status_code == 409
    with Session(engine) as db:
        # Only a hash of the opaque confirmation token is persisted.
        import hashlib
        confirmation = db.get(OrderConfirmation, hashlib.sha256(preview["confirmation_id"].encode()).hexdigest())
        assert confirmation is not None
        confirmation.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    assert place(client, first, preview["confirmation_id"]).status_code == 409

    add_item(client, first, quantity=1)
    fresh_preview = get_preview(client, first)
    assert add_item(client, first, quantity=1)["cart_version"] > fresh_preview["cart_version"]
    assert place(client, first, fresh_preview["confirmation_id"]).status_code == 409


def test_successful_placement_uses_selected_cart_eta_and_tracks_events(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "order-success@example.com")
    add_real_address(client, token)
    add_item(client, token, "D0001", 1)  # 10 minute prep
    add_item(client, token, "D0005", 1)  # 30 minute prep: cart ETA uses the slowest selected item
    preview = get_preview(client, token)
    assert preview["preparation_minutes"] == 30
    assert preview["estimated_eta_minutes"] == 30
    order_response = place(client, token, preview["confirmation_id"])
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()
    assert order["status"] == "PLACED" and order["total"] == 629
    assert order["is_fallback_address"] is False
    assert order["eta_is_fallback"] is False
    assert [event["status"] for event in order["status_events"]] == ["PLACED"]
    assert client.get(f"/api/orders/{order['id']}", headers=auth(token)).json()["status"] == "PLACED"
    assert client.get("/api/cart", headers=auth(token)).json()["items"] == []
    assert place(client, token, preview["confirmation_id"]).status_code == 409


def test_evaluation_city_fallback_and_high_value_two_stage_confirmation(commerce_context) -> None:
    client, _ = commerce_context
    token, _ = create_evaluation_user(client, budget=10000)
    add_item(client, token, "D0001", 6)  # ₹2,058, above the high-value threshold
    warning = get_preview(client, token)
    assert warning["total"] == 2058
    assert warning["high_value_acknowledgement_required"] is True
    assert "exceeds ₹2,000" in warning["high_value_warning"]
    assert warning["confirmation_id"] is None
    assert warning["is_fallback_address"] is True
    assert warning["eta_is_fallback"] is True
    assert place(client, token, warning["acknowledgement_id"]).status_code == 409
    ack = client.post(
        "/api/cart/acknowledge-high-value", headers=auth(token),
        json={"acknowledgement_id": warning["acknowledgement_id"]},
    )
    assert ack.status_code == 200 and ack.json()["acknowledged"] is True
    final_preview = get_preview(client, token)
    assert final_preview["high_value_acknowledgement_required"] is False
    assert final_preview["confirmation_id"]
    order = place(client, token, final_preview["confirmation_id"])
    assert order.status_code == 201
    assert order.json()["is_fallback_address"] is True
    assert order.json()["eta_is_fallback"] is True


def test_budget_restriction_is_enforced_before_confirmation(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "budget@example.com", budget=300)
    add_real_address(client, token)
    add_item(client, token, "D0001")
    preview = client.post("/api/cart/preview", headers=auth(token))
    assert preview.status_code == 409
    assert preview.json()["detail"]["code"] == "budget_exceeded"


def test_invalid_transitions_cancellation_rules_and_tracking(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "status-flow@example.com")
    add_real_address(client, token)
    add_item(client, token)
    placed = place(client, token, get_preview(client, token)["confirmation_id"]).json()
    order_id = placed["id"]
    invalid_skip = client.patch(
        f"/api/orders/{order_id}/status", headers=auth(token), json={"status": "PREPARING"}
    )
    assert invalid_skip.status_code == 409
    accepted = client.patch(
        f"/api/orders/{order_id}/status", headers=auth(token), json={"status": "ACCEPTED"}
    )
    assert accepted.status_code == 200
    preparing = client.patch(
        f"/api/orders/{order_id}/status", headers=auth(token), json={"status": "PREPARING"}
    )
    assert preparing.status_code == 200
    assert client.post(f"/api/orders/{order_id}/cancel", headers=auth(token)).status_code == 409
    for target in ("OUT_FOR_DELIVERY", "DELIVERED"):
        response = client.patch(f"/api/orders/{order_id}/status", headers=auth(token), json={"status": target})
        assert response.status_code == 200
    delivered = client.get(f"/api/orders/{order_id}", headers=auth(token)).json()
    assert [event["status"] for event in delivered["status_events"]] == [
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"
    ]
    assert client.post(f"/api/orders/{order_id}/cancel", headers=auth(token)).status_code == 409


def test_cancel_only_placed_or_accepted_and_cancelled_is_terminal(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "cancel-flow@example.com")
    add_real_address(client, token)
    add_item(client, token)
    order = place(client, token, get_preview(client, token)["confirmation_id"]).json()
    cancelled = client.post(f"/api/orders/{order['id']}/cancel", headers=auth(token))
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    assert client.post(f"/api/orders/{order['id']}/cancel", headers=auth(token)).status_code == 409
    assert client.patch(
        f"/api/orders/{order['id']}/status", headers=auth(token), json={"status": "ACCEPTED"}
    ).status_code == 409


def test_cancellation_is_allowed_after_acceptance(commerce_context) -> None:
    client, _ = commerce_context
    token = create_registered_user(client, "cancel-accepted@example.com")
    add_real_address(client, token)
    add_item(client, token)
    order = place(client, token, get_preview(client, token)["confirmation_id"]).json()
    assert client.patch(
        f"/api/orders/{order['id']}/status", headers=auth(token), json={"status": "ACCEPTED"}
    ).status_code == 200
    response = client.post(f"/api/orders/{order['id']}/cancel", headers=auth(token))
    assert response.status_code == 200 and response.json()["status"] == "CANCELLED"


def test_order_tracking_is_user_isolated(commerce_context) -> None:
    client, _ = commerce_context
    owner = create_registered_user(client, "track-owner@example.com")
    stranger = create_registered_user(client, "track-stranger@example.com")
    add_real_address(client, owner)
    add_item(client, owner)
    order = place(client, owner, get_preview(client, owner)["confirmation_id"]).json()
    assert client.get(f"/api/orders/{order['id']}", headers=auth(stranger)).status_code == 404


def test_order_history_is_authenticated_user_isolated_and_filterable(commerce_context) -> None:
    client, _ = commerce_context
    assert client.get("/api/orders").status_code == 401

    user_a = create_registered_user(client, "history-a@example.com")
    user_b = create_registered_user(client, "history-b@example.com")

    assert client.get("/api/orders", headers=auth(user_a)).json() == []

    add_real_address(client, user_a)
    add_item(client, user_a)
    placed = place(client, user_a, get_preview(client, user_a)["confirmation_id"]).json()
    assert placed["restaurant_name"]
    assert placed["created_at"]

    add_item(client, user_a)
    to_cancel = place(client, user_a, get_preview(client, user_a)["confirmation_id"]).json()
    client.post(f"/api/orders/{to_cancel['id']}/cancel", headers=auth(user_a)).raise_for_status()

    all_a = client.get("/api/orders", headers=auth(user_a)).json()
    assert {o["id"] for o in all_a} == {placed["id"], to_cancel["id"]}

    cancelled_a = client.get("/api/orders", params={"status": "CANCELLED"}, headers=auth(user_a)).json()
    assert [o["id"] for o in cancelled_a] == [to_cancel["id"]]

    # User B must never see User A's orders
    assert client.get("/api/orders", headers=auth(user_b)).json() == []
    assert client.get("/api/orders", params={"status": "BOGUS"}, headers=auth(user_a)).status_code == 422
