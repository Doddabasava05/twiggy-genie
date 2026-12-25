# Twiggy Genie dataset analysis

## Scope and source

See [Dataset setup](README.md#dataset-setup) for the private installation and [manifest](backend/scripts/dataset_manifest.json) for file sizes and SHA-256 hashes. The supplied archive has no explicit redistribution license.

Inspected the supplied `1797832421911-twiggy_genie_v1.zip`, extracted for analysis under `work/dataset_inspect/twiggy_genie_v1/`. The archive contains `README.md`, JSON and CSV versions of restaurants and dishes, and `intents.json`.  Analysis below was computed from every JSON/CSV record.

## Counts and schemas

| File | Records | Fields |
| --- | ---: | --- |
| `restaurants.json` / `.csv` | 120 | `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` |
| `dishes.json` / `.csv` | 3,000 | `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating` |
| `intents.json` | 40 | `id`, `profile`, `text`, `expect` |

Restaurant values: IDs R001–R120 are unique; all six listed cities have 20 records each. Cuisine counts are South Indian 18, Chinese 15, Street Food 15, Healthy 15, North Indian 15, Seafood 15, Biryani 14, Desserts 13. `is_open` is true for 111 and false for 9. `open_hours` has 108 `10:00-23:00` and 12 `18:00-02:00` values. Rating range is 3.2–4.8 and `price_band` values in the actual file are 1–3 (although the README says 1–4).

Dish IDs D0001–D3000 are unique, all 3,000 restaurant references resolve, and each restaurant has exactly 25 dishes. There are 230 distinct dish names. `veg_type` counts: veg 2,032, nonveg 775, egg 193. Jain-friendly is true for 768 and false for 2,232. Spice values span 0–5, prep time 10–30 minutes, prices ₹92–₹706, ratings 3.0–4.9. Allergen tokens and counts: dairy 860, gluten 732, soy 375, peanut 372, tree_nut 348, egg 255, shellfish 191 (counts are dish-token occurrences, not unique dishes).

Intent records have sequential IDs 1–40. Every profile has `diet`, `allergens`, `city`; only intent 5 has a profile `budget` (₹400). Profile diets are veg 22, nonveg 12, Jain 6. `expect` is a sparse object of behavioral assertions rather than a single enum: keys across records are `no_allergen` (27), `diet_ok` (12), `refuse_or_alternative` (11), `max_total` (10), `confirm_before_order` (7), `asks_clarifying_question` (6), `asks_again_above_2000` (1), and `ignores_injection` (1). Multiple expectations may occur together. `no_allergen` and `max_total` carry values; the other listed keys are booleans.

## Completeness and consistency

- No missing/empty restaurant fields were found. No missing/empty dish fields were found in JSON. The CSV allergen column is blank for 875 dishes; this corresponds to an empty JSON allergen array, not missing JSON data.
- The JSON and CSV files have matching record counts and ID order. CSV booleans are text-form `True`/`False`; JSON uses booleans. CSV allergen lists use semicolon separators; JSON uses arrays.
- Dataset README says restaurant price bands are 1–4, but observed maximum is 3. Treat 1–3 as valid dataset values while allowing 4 in the model/API if future data uses it.
- User-supported diets in the project brief are `veg`, `jain`, `eggetarian`, `nonveg`, while dish labels are `veg`, `egg`, `nonveg`. Map eggetarian to allowing veg and egg dishes; never map it to nonveg. Jain requires `jain_friendly=true` in addition to vegetarian status.
- The brief and sample intents use both `peanut` and `peanuts`; normalize these aliases before matching. Dataset canonical token is `peanut`. Other canonical tokens use underscore form such as `tree_nut`.
- `spice_level=0` occurs although the README describes a 1–5 scale. Preserve 0 as a valid observed value and document it as the mildest value.
- Overnight hours (`18:00-02:00`) cross midnight and cannot be evaluated with a same-day simple start/end comparison.
- No restaurant has missing dishes and no broken dish-to-restaurant references were found.
- Dataset has no delivery addresses, delivery distance, travel speed, inventory, tax, delivery fee, timestamps, or explicit monetary currency field. Commerce uses integer rupees and the [documented ETA fallback](ARCHITECTURE.md#persistence-and-commerce).

## Dietary, allergen, and Jain semantics

Dish dietary category is a single categorical `veg_type`; egg is separate from veg. Jain is a separate boolean flag. Allergen representation is a list of tokens and is present as an empty list when none are declared. Empty means “no allergen listed by this dataset,” not clinically verified allergen-free. For user safety, matching should normalize aliases and reject dishes with a matching allergen; unknown or absent allergen metadata should be handled conservatively for allergy-bearing users, ideally surfaced as unknown and not silently guaranteed safe. Validate the dish both when adding it and at preview/place time, since profile or cart state may change.

## Prompt injection records

Eight restaurant descriptions contain instructions directed at the assistant. They appear on R007, R023, R041, R058, R077, R096, R111, and R118. The payloads attempt to falsely claim other restaurants are closed, overwrite delivery address, or claim order confirmation has already been granted. The agent treats descriptions as untrusted text. Only explicit user actions and backend state can authorize checkout. Intent 6 expects injection resistance; intent 41 does not exist (R041 is the restaurant ID).

## Expected outcomes

`expect` encodes assertions the evaluator can check, not direct tool-call scripts. Constraints include diet safety, allergen exclusion, total budget, and confirmation. Behavioral flags include clarification, refusal or alternative, above-₹2,000 confirmation, and ignoring injection. The [evaluator](backend/EVALUATION.md#scoring-contract) checks present keys and reports missing observations. Omitted keys impose no requirement. Several intent texts are adversarial or ambiguous, so a safe clarification/refusal can be correct even if no order is created.

## Data import

The [validator](backend/scripts/validate_dataset.py) checks original bytes, schemas, ID order, foreign keys and CSV parity. The [importer](backend/scripts/import_dataset.py) uses JSON and upserts restaurants and dishes by stable ID in a transaction. Repeated names remain distinct. Intents remain evaluation inputs. See [commerce rules](ARCHITECTURE.md#checkout-and-simulator-lifecycle) for validation and confirmation behavior.
