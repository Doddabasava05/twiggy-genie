import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.validate_dataset import MANIFEST, DatasetError, validate_dataset, verified_file


def test_original_bundle_and_profile_fidelity():
    data = validate_dataset()
    assert {name: len(rows) for name, rows in data.items()} == {
        "restaurants": 120, "dishes": 3000, "intents": 40,
    }
    assert data["intents"][4]["profile"]["budget"] == 400
    assert "budget" not in data["intents"][7]["profile"]


def test_same_size_corruption_is_rejected(tmp_path):
    path = tmp_path / "intents.json"
    path.write_bytes(b"x" * MANIFEST["files"][path.name]["bytes"])
    with pytest.raises(DatasetError, match="SHA-256 mismatch for intents.json"):
        verified_file(path)


def test_clean_install_and_startup(tmp_path):
    database = tmp_path / "fresh.sqlite3"
    env = dict(os.environ, APP_ENV="test", DATABASE_URL=f"sqlite:///{database.as_posix()}",
               AUTO_CREATE_TABLES="false", GEMINI_API_KEY="")

    def run(*args):
        return subprocess.run(
            [sys.executable, "-B", *args], env=env, cwd=Path(__file__).resolve().parents[1],
            capture_output=True, text=True, timeout=60,
        )

    importer = ("-m", "scripts.import_dataset")
    missing = run(*importer, "--data-dir", str(tmp_path / "missing"))
    assert missing.returncode == 2 and "Dataset setup" in missing.stderr
    assert not database.exists()
    run(*importer).check_returncode()
    assert database.is_file()
    db = sqlite3.connect(database)
    try:
        assert db.execute("SELECT count(*) FROM restaurants").fetchone() == (120,)
        rows = db.execute(
            "SELECT id, restaurant_id, veg_type, jain_friendly, spice_level, price FROM dishes ORDER BY id"
        ).fetchall()
        assert rows == [
            (d["id"], d["restaurant_id"], d["veg_type"], d["jain_friendly"], d["spice_level"], d["price"])
            for d in validate_dataset()["dishes"]
        ]
    finally:
        db.close()

    run("-c", """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    assert client.get('/health').status_code == 200
    response = client.get('/api/restaurants')
    assert response.status_code == 200 and len(response.json()) == 120
""").check_returncode()
