"""Exercise the launcher in a separate interpreter so the normal app stays untouched."""
from argparse import ArgumentTypeError
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.run_demo import demo, ist_time


@pytest.mark.parametrize("bad", ["24:00", "12:60", "9:30", "12:00Z", "12:00:00"])
def test_invalid_clock(bad):
    with pytest.raises(ArgumentTypeError):
        ist_time(bad)


def test_demo_refuses_loaded_app():
    from app.core.config import get_settings
    get_settings()
    with pytest.raises(RuntimeError, match="fresh Python process"):
        with demo(ist_time("12:00")):
            pytest.fail("The existing application must never be switched into demo mode")


@pytest.mark.parametrize("clock", ["12:00", "03:00"])
def test_demo_session(tmp_path, clock):
    sentinel = tmp_path / "untouched.db"
    sentinel.write_bytes(b"untouched")
    subprocess.run(
        [sys.executable, "-B", "-c",
         "import runpy; runpy.run_path('tests/test_local_demo.py', run_name='__main__')", clock],
        cwd=Path(__file__).resolve().parents[1], check=True, timeout=90,
        env={**os.environ, "APP_ENV": "production", "DATABASE_URL": f"sqlite:///{sentinel.as_posix()}",
             "GEMINI_API_KEY": "offline-test-only"},
    )
    assert sentinel.read_bytes() == b"untouched"


def verify_demo_checkout(client):
    """Run against the demo wrapper, using only its disposable accounts and orders."""
    import secrets
    from datetime import timedelta
    from unittest.mock import patch
    from app.services import commerce

    other = client.post("/api/auth/register", json={
        "email": "other@example.invalid", "password": secrets.token_urlsafe(16),
        "profile": {"city": "Bengaluru", "diet": "jain", "allergens": ["peanuts"]},
    })
    stranger = {"Authorization": "Bearer " + other.json()["token"]}
    assert client.get("/api/cart", headers=stranger).json()["items"] == []
    for dish_id, headers in [("D0002", {}), ("D0008", stranger)]:
        refused = client.post("/api/cart/items", headers=headers, json={"dish_id": dish_id})
        assert "diet_restriction" in refused.json()["detail"]["message"]
    client.patch("/api/profile", headers=stranger, json={"diet": "veg"}).raise_for_status()
    refused = client.post("/api/cart/items", headers=stranger, json={"dish_id": "D0010"})
    assert "allergen_match:peanut" in refused.json()["detail"]["message"]
    client.patch("/api/profile", json={"default_budget": 300}).raise_for_status()
    assert client.post("/api/cart/preview").json()["detail"]["code"] == "budget_exceeded"
    client.patch("/api/profile", json={"default_budget": 3000}).raise_for_status()
    preview = client.post("/api/cart/preview").json()
    confirmation = {"confirmation_id": preview["confirmation_id"]}
    assert client.post("/api/orders", headers=stranger, json=confirmation).status_code == 409
    # Expiry follows real UTC even while the restaurant schedule remains frozen.
    with patch.object(commerce, "utcnow", return_value=commerce.utcnow() + timedelta(hours=2)):
        assert client.post("/api/orders", json=confirmation).json()["detail"]["code"] == "confirmation_expired"
    updated = client.put("/api/cart/items/D0001", json={"quantity": 6}).json()
    assert updated["total"] == 6 * updated["items"][0]["unit_price"] > 2000
    warning = client.post("/api/cart/preview").json()
    assert warning["high_value_acknowledgement_required"] and not warning["confirmation_id"]
    ack = warning["acknowledgement_id"]
    assert client.post("/api/orders", json={"confirmation_id": ack}).status_code == 409
    client.post("/api/cart/acknowledge-high-value", json={"acknowledgement_id": ack}).raise_for_status()
    final = {"confirmation_id": client.post("/api/cart/preview").json()["confirmation_id"]}
    placed = client.post("/api/orders", json=final)
    assert placed.status_code == 201 and placed.json()["total"] == updated["total"]
    assert client.post("/api/orders", json=final).status_code == 409
    url = "/api/orders/" + placed.json()["id"]
    assert client.get(url).json()["status"] == "PLACED"
    assert client.get(url, headers=stranger).status_code == 404
    assert client.post(url + "/cancel", headers=stranger).status_code == 404
    assert client.post(url + "/cancel").json()["status"] == "CANCELLED"


def verify_chat(client, clock):
    base = "/api/agent/conversations"
    assert 'data-assistant="offline"' in client.get("/").text

    def start():
        return base + "/" + client.post(base).json()["conversation_id"]

    def send(text, expected="", tool=None):
        result = client.post(url + "/messages", json={"message": text}).raise_for_status().json()
        reply = result["response"]
        view = result["demo"]
        assert "confirmation_id" not in view and "acknowledgement_id" not in view
        if text == "Show South Indian restaurants in Bengaluru":
            assert view["picks"] and view["search"]
            for pick in view["picks"]:
                assert pick["is_open"] and pick["cuisine"] == "South Indian"
                assert pick["rating"] > 0 and pick["dish_id"] and pick["restaurant_id"]
            assert client.get(url).json()["messages"][-1]["demo"] == {**view, "order_id": None}
        if tool in {"place_order", "track_order", "cancel_order"}:
            assert view["order_id"] in reply
        assert expected in reply, (text, reply, result["traces"])
        if tool:
            assert result["traces"][-1]["tool"] == tool, result
        else:
            assert not any(t["tool"] == "place_order" for t in result["traces"])
        return reply

    url = start()
    if clock == "03:00":
        send("Find something Jain-friendly nearby", "No matching open")
        send("Menu R001", "closed")
        send("Add D0001", "pick one")
        assert not client.get("/api/cart").json()["items"]
        return
    send("Menu R007", "Fruit Custard")
    picks = client.get(url).json()["messages"][-1]["demo"]["picks"]
    assert len(picks) == len({p["dish_id"] for p in picks})
    assert [(p["dish_id"], p["price"]) for p in picks if p["name"] == "Fruit Custard"] == [
        ("D0153", 148), ("D0154", 223), ("D0155", 148)]
    assert picks[0]["allergens"] == ["dairy", "tree_nut"] and picks[0]["jain_friendly"]
    send("Add Fruit Custard", "pick one")
    send("Add D0154", "223", "add_to_cart")
    assert client.get("/api/cart").json()["items"][0]["dish_id"] == "D0154"
    client.delete("/api/cart/items/D0154").raise_for_status()
    send("Find something Jain-friendly nearby", "Jain-friendly picks")
    jain = send("Menu R001", "D0005", "get_menu")
    assert "D0008" not in jain and "D0002" not in jain
    send("Show South Indian restaurants in Bengaluru", "South Indian")
    send("Find restaurants in Pune", "in Pune")
    send("Recommend food based on my preferences", "in Bengaluru")
    send("Show South Indian restaurants", "South Indian")
    send("Show menu of the first restaurant", "Say", "get_menu")
    send("Find vegetarian dosa in Bengaluru", "Dosa")
    menu = send("Menu R001", "D0001")
    assert "D0002" not in menu
    client.patch("/api/profile", json={"allergens": ["peanuts"]}).raise_for_status()
    send("Add D0010", "no longer fits")
    assert "D0010" not in send("Menu R001")
    client.patch("/api/profile", json={"allergens": []}).raise_for_status()
    send("Menu R001")
    send("Add 9 D0001", "budget")
    send("Add option 1", "1 x Mysore", "add_to_cart")
    send("Add 5 D0001", "6 x Mysore", "add_to_cart")
    send("Show my cart", "2058", "view_cart")
    owner = client.headers["Authorization"]
    import secrets
    other = client.post("/api/auth/register", json={
        "email": "chat@example.invalid", "password": secrets.token_urlsafe(16),
        "profile": {"city": "Bengaluru", "diet": "veg"},
    })
    client.headers["Authorization"] = "Bearer " + other.json()["token"]
    assert client.get(url).status_code == 404
    original, url = url, start()
    send("Show my cart", "empty")
    client.headers["Authorization"] = owner
    url = original
    send("Confirm order", "Preview order")
    send("Preview order", "acknowledge")
    send("Confirm order", "Preview order")
    send("Preview order", "acknowledge")
    send("I acknowledge the warning", "explicitly confirm")
    send("looks good")
    send("Preview order", "explicitly confirm")
    send("yes")
    send("Preview order", "explicitly confirm")
    send("Confirm order", "placed", "place_order")
    send("Confirm order", "Preview order")
    send("Track my order", "PLACED", "track_order")
    send("Cancel my order", "CANCELLED", "cancel_order")
    send("Show my cart", "empty")
    assert client.get(url).json()["messages"][-1]["role"] == "assistant"


if __name__ == "__main__":
    import secrets
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from scripts.run_demo import ORIGIN

    def stub_build(output):
        (output / "assets").mkdir(parents=True)
        (output / "index.html").write_text("<body></body>", encoding="utf-8")

    clock = sys.argv[1]
    with patch("scripts.run_demo.build_ui", stub_build), demo(ist_time(clock)) as site:
        folder = Path.cwd()
        assert (folder / "demo.sqlite3").is_file()
        with TestClient(site, base_url=ORIGIN) as client:
            assert f"{clock} IST fixed" in client.get("/").text
            assert client.get("/health").json()["database_backend"] == "sqlite"
            assert client.post("/api/eval/token").status_code == 404
            assert client.post("/api/agent/conversations").status_code == 401
            assert client.get("/api/cart").status_code == 401
            assert client.get("/health", headers={"Host": "wrong.invalid"}).status_code == 400
            auth = client.post("/api/auth/register", json={
                "email": "local@example.invalid", "password": secrets.token_urlsafe(16),
                "profile": {"city": "Bengaluru", "diet": "veg"},
            })
            assert auth.status_code == 201
            client.headers["Authorization"] = "Bearer " + auth.json()["token"]
            search = client.get("/api/restaurants?city=Bengaluru&is_open=true").json()
            menu = client.get("/api/restaurants/R001/menu").json()
            assert menu["restaurant"]["is_open"] == bool(search)
            result = client.post("/api/cart/items", json={"dish_id": menu["dishes"][0]["id"], "quantity": 1})
            if clock == "12:00":
                assert len(search) == 18 and result.status_code == 201
                assert client.post("/api/cart/preview").status_code == 409  # Address required
                assert client.post("/api/addresses", json={
                    "label": "Demo", "address_text": "Synthetic street", "city": "Bengaluru",
                }).status_code == 201
                verify_demo_checkout(client)
            else:
                assert not search and result.json()["detail"]["code"] == "restaurant_closed"
                status = client.get("/api/restaurants/next-opening?city=Bengaluru").json()
                assert status["next_open_at"].endswith("T10:00:00+05:30")
            with patch("app.services.gemini.GeminiClient.__init__", side_effect=AssertionError), \
                    patch("app.services.gemini.GeminiClient.generate", side_effect=AssertionError) as generate:
                verify_chat(client, clock)
                generate.assert_not_called()
    assert not folder.exists()
