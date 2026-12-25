from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models.identity import Address, User, UserProfile
from app.core.security import verify_password


@pytest.fixture
def client() -> Iterator[TestClient]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def override_get_db() -> Iterator[Session]:
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def register(client: TestClient, email: str = "person@example.com") -> dict[str, str]:
    response = client.post(
        "/api/auth/register", json={"email": email, "password": "correct-horse-123"}
    )
    assert response.status_code == 201
    return response.json()


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_registration_hashes_password_and_login_works(client: TestClient) -> None:
    result = register(client)
    assert result["token"]
    user_id = result["user"]["id"]
    db_override = app.dependency_overrides[get_db]
    db = next(db_override())
    user = db.get(User, user_id)
    assert user is not None
    assert user.password_hash != "correct-horse-123"
    assert user.password_hash.startswith("scrypt$")
    assert verify_password("correct-horse-123", user.password_hash)
    db.close()

    login_response = client.post(
        "/api/auth/login", json={"email": "PERSON@example.com", "password": "correct-horse-123"}
    )
    assert login_response.status_code == 200
    assert login_response.json()["user"]["id"] == user_id


def test_duplicate_registration_and_invalid_credentials_are_rejected(client: TestClient) -> None:
    register(client)
    duplicate = client.post(
        "/api/auth/register", json={"email": "person@example.com", "password": "correct-horse-123"}
    )
    bad_password = client.post(
        "/api/auth/login", json={"email": "person@example.com", "password": "incorrect-password"}
    )
    unknown_user = client.post(
        "/api/auth/login", json={"email": "unknown@example.com", "password": "incorrect-password"}
    )
    assert duplicate.status_code == 409
    assert bad_password.status_code == 401
    assert unknown_user.status_code == 401


def test_bearer_token_is_required_and_validated(client: TestClient) -> None:
    assert client.get("/api/addresses").status_code == 401
    assert client.get("/api/addresses", headers=auth("not-a-token")).status_code == 401
    result = register(client)
    assert client.get("/api/addresses", headers=auth(result["token"])).status_code == 200


def test_profile_update_and_allergen_alias_normalization(client: TestClient) -> None:
    result = register(client)
    response = client.put(
        "/api/profile",
        headers=auth(result["token"]),
        json={"diet": "jain", "allergens": ["peanuts", "tree nuts", "treenut"], "city": "Pune", "default_budget": 700},
    )
    assert response.status_code == 200
    assert response.json() == {
        "diet": "jain", "allergens": ["peanut", "tree_nut"], "city": "Pune", "default_budget": 700
    }
    patch = client.patch("/api/profile", headers=auth(result["token"]), json={"diet": "eggetarian"})
    assert patch.status_code == 200
    assert patch.json()["diet"] == "eggetarian"
    assert patch.json()["city"] == "Pune"


def test_profile_data_is_user_scoped(client: TestClient) -> None:
    first = register(client, "first@example.com")
    second = register(client, "second@example.com")
    client.put(
        "/api/profile", headers=auth(first["token"]),
        json={"diet": "veg", "allergens": [], "city": "Bengaluru"},
    )
    assert client.get("/api/profile", headers=auth(second["token"])).status_code == 404


def test_addresses_can_be_created_retrieved_updated_and_are_isolated(client: TestClient) -> None:
    first = register(client, "first@example.com")
    second = register(client, "second@example.com")
    create = client.post(
        "/api/addresses", headers=auth(first["token"]),
        json={"label": "Home", "address_text": "12 Example Street, Bengaluru", "city": "Bengaluru"},
    )
    assert create.status_code == 201
    address_id = create.json()["id"]
    assert create.json()["is_default"] is True
    assert client.get(f"/api/addresses/{address_id}", headers=auth(first["token"])).status_code == 200
    update = client.patch(
        f"/api/addresses/{address_id}", headers=auth(first["token"]), json={"label": "Office"}
    )
    assert update.status_code == 200
    assert update.json()["label"] == "Office"
    assert client.get(f"/api/addresses/{address_id}", headers=auth(second["token"])).status_code == 404
    assert client.patch(
        f"/api/addresses/{address_id}", headers=auth(second["token"]), json={"label": "Stolen"}
    ).status_code == 404
    assert client.get("/api/addresses", headers=auth(second["token"])).json() == []


def test_default_address_switch_and_delete(client: TestClient) -> None:
    result = register(client)
    first = client.post(
        "/api/addresses", headers=auth(result["token"]),
        json={"address_text": "12 First Street", "city": "Pune"},
    ).json()
    second = client.post(
        "/api/addresses", headers=auth(result["token"]),
        json={"address_text": "88 Second Street", "city": "Pune", "is_default": True},
    ).json()
    addresses = client.get("/api/addresses", headers=auth(result["token"])).json()
    assert [item["is_default"] for item in addresses] == [False, True]
    response = client.delete(f"/api/addresses/{second['id']}", headers=auth(result["token"]))
    assert response.status_code == 204
    remaining = client.get(f"/api/addresses/{first['id']}", headers=auth(result["token"])).json()
    assert remaining["is_default"] is True


def test_evaluation_token_creates_fresh_profiled_user(client: TestClient) -> None:
    payload = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
    first = client.post("/api/eval/token", json=payload)
    second = client.post("/api/eval/token", json=payload)
    assert first.status_code == second.status_code == 200
    assert set(first.json()) == {"token"}
    assert first.json()["token"] != second.json()["token"]
    profile = client.get("/api/profile", headers=auth(first.json()["token"]))
    assert profile.status_code == 200
    assert profile.json() == {
        "diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "default_budget": 500
    }


def test_evaluation_token_preserves_unspecified_budget_as_none(client: TestClient) -> None:
    response = client.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Mumbai"})
    assert response.status_code == 200
    profile = client.get("/api/profile", headers=auth(response.json()["token"]))
    assert profile.status_code == 200
    assert profile.json() == {
        "diet": "nonveg", "allergens": [], "city": "Mumbai", "default_budget": None,
    }


def test_evaluation_token_preserves_explicit_400_budget(client: TestClient) -> None:
    response = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 400})
    assert response.status_code == 200
    profile = client.get("/api/profile", headers=auth(response.json()["token"]))
    assert profile.status_code == 200
    assert profile.json()["default_budget"] == 400


@pytest.mark.parametrize("payload", [
    {"diet": "vegan", "allergens": [], "city": "Bengaluru", "budget": 500},
    {"diet": "veg", "allergens": [], "city": "", "budget": 500},
    {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": -1},
    {"diet": "veg", "allergens": [""], "city": "Bengaluru", "budget": 500},
])
def test_invalid_evaluation_profiles_are_rejected(client: TestClient, payload: dict[str, object]) -> None:
    assert client.post("/api/eval/token", json=payload).status_code == 422
