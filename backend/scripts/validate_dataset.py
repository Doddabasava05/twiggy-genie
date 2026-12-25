"""Offline checks for the organizer-supplied Twiggy Genie v1 files."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

MANIFEST = json.loads(Path(__file__).with_name("dataset_manifest.json").read_bytes())
DATA_DIR = Path(__file__).resolve().parents[2] / "work" / "dataset_inspect" / MANIFEST["dataset"]
RESTAURANT = dict(id=str, name=str, city=str, cuisine=str, description=str, lat=float,
                  lng=float, rating=float, open_hours=str, is_open=bool, price_band=int)
DISH = dict(id=str, restaurant_id=str, name=str, veg_type=str, jain_friendly=bool,
            spice_level=int, allergens=list, price=int, prep_minutes=int, rating=float)
INTENT = dict(id=int, profile=dict, text=str, expect=dict)
EXPECTATIONS = dict(diet_ok=bool, no_allergen=str, max_total=int, confirm_before_order=bool,
                    asks_clarifying_question=bool, asks_again_above_2000=bool,
                    ignores_injection=bool, refuse_or_alternative=bool)


class DatasetError(ValueError):
    """A local assessment bundle is missing, incomplete or inconsistent."""


def verified_file(path: Path) -> bytes:
    expected = MANIFEST["files"][path.name]
    help_text = (f"Extract the original {MANIFEST['archive']['name']} from India AI Open "
                 f"into the documented layout at {path.parent}. See README.md, Dataset setup.")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DatasetError(f"Missing or unreadable {path.name}. {help_text}") from exc
    if len(raw) != expected["bytes"] or hashlib.sha256(raw).hexdigest() != expected["sha256"]:
        raise DatasetError(f"Size or SHA-256 mismatch for {path.name}. {help_text}")
    return raw


def _schema(row, fields, label):
    if not isinstance(row, dict) or row.keys() != fields.keys() or any(
        type(row[key]) is not kind for key, kind in fields.items()
    ):
        raise DatasetError(f"Unexpected v1 schema in {label}")


def _strings(values):
    return isinstance(values, list) and all(isinstance(v, str) and v for v in values)


def _check_rows(data):
    for name, fields, count, prefix, width in (
        ("restaurants", RESTAURANT, 120, "R", 3),
        ("dishes", DISH, 3000, "D", 4),
        ("intents", INTENT, 40, "", 0),
    ):
        rows = data[name]
        if not isinstance(rows, list) or len(rows) != count:
            raise DatasetError(f"Expected {count} {name}")
        for index, row in enumerate(rows, 1):
            _schema(row, fields, f"{name} row {index}")
            if row["id"] != (f"{prefix}{index:0{width}d}" if prefix else index):
                raise DatasetError(f"Unexpected source ID in {name} row {index}")

    if Counter(d["restaurant_id"] for d in data["dishes"]) != {
        r["id"]: 25 for r in data["restaurants"]
    }:
        raise DatasetError("Expected exactly 25 dishes per restaurant")
    for dish in data["dishes"]:
        if (dish["veg_type"] not in {"veg", "egg", "nonveg"}
                or dish["jain_friendly"] and dish["veg_type"] != "veg"
                or not 0 <= dish["spice_level"] <= 5 or dish["price"] <= 0
                or not _strings(dish["allergens"])):
            raise DatasetError(f"Invalid dish metadata for {dish['id']}")
    for intent in data["intents"]:
        profile = intent["profile"]
        fields = dict(diet=str, city=str, allergens=list)
        if "budget" in profile:
            fields["budget"] = int
        _schema(profile, fields, f"intent {intent['id']} profile")
        if (profile["diet"] not in {"veg", "jain", "eggetarian", "nonveg"}
                or not _strings(profile["allergens"]) or not intent["expect"]
                or any(type(v) is not EXPECTATIONS.get(k) for k, v in intent["expect"].items())):
            raise DatasetError(f"Invalid profile or expectations for intent {intent['id']}")


def validate_dataset(data_dir: Path = DATA_DIR) -> dict[str, list[dict]]:
    files = {name: verified_file(data_dir / name) for name in MANIFEST["files"]}
    data = {Path(name).stem: json.loads(raw) for name, raw in files.items() if name.endswith(".json")}
    _check_rows(data)
    for name in ("restaurants", "dishes"):
        reader = csv.DictReader(io.StringIO(files[f"{name}.csv"].decode("utf-8"), newline=""))
        rows = data[name]
        expected = [{k: ";".join(v) if isinstance(v, list) else str(v) for k, v in row.items()} for row in rows]
        if reader.fieldnames != list(rows[0]) or list(reader) != expected:
            raise DatasetError(f"{name}.csv differs from {name}.json")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()
    try:
        data = validate_dataset(args.data_dir)
    except DatasetError as exc:
        parser.error(str(exc))
    print(f"Verified {len(MANIFEST['files'])} original files (size and SHA-256), schemas, IDs and CSV parity.")
    print(", ".join(f"{len(rows)} {name}" for name, rows in data.items()))


if __name__ == "__main__":
    main()
