# Twiggy Genie

**Find a meal, review the cart and decide when to order.** Twiggy Genie is a food-ordering simulator built for the India AI Open assessment. Browse menus in the React dashboard or ask Genie, a Gemini assistant, to help through chat. Both paths use the same FastAPI commerce services. The simulator has no restaurant dispatch or payment integration.

## Highlights

“Dinner for two under ₹500” gives Genie a budget and a group size. It still needs to know what to order. Genie can ask about the dish, quantity or restaurant, and you can follow its tool activity in chat.

- **Personal preferences.** Register, manage delivery addresses and set a diet, allergen exclusions and an optional budget.
- **Menu discovery.** Filter restaurants, inspect menu details and listed allergens, compare delivery estimates and edit a single-restaurant cart.
- **Checkout controls.** The backend checks the cart against your profile and calculates totals in integer rupees. Totals above ₹2,000 require a separate acknowledgement before final confirmation.
- **Order tracking.** Follow a simulated order and cancel while its status is `PLACED` or `ACCEPTED`.

**Verification snapshot** — 284 backend tests and 17 frontend tests passed. All 18 commerce tests also passed on isolated PostgreSQL 16. Docker image builds and complete Compose integration remain unverified. See [verification and remaining work](IMPLEMENTATION_PLAN.md).

## Table of contents

- [Highlights](#highlights) · [Demo and screenshots](#demo-and-screenshots)
- [Architecture and stack](#architecture-and-stack) · [Project layout](#project-layout)
- [Local installation](#local-installation) · [Dataset setup](#dataset-setup) · [Backend](#backend) · [Frontend](#frontend)
- [Offline verification](#offline-verification) · [Environment variables](#environment-variables)
- [API and MCP](#api-and-mcp) · [MCP ordering workflow](#mcp-ordering-workflow)
- [Historical evaluation results](#historical-evaluation-results) · [Security and privacy](#security-and-privacy)
- [Deployment preparation](#deployment-preparation) · [Known limitations](#known-limitations)

## Demo and screenshots

- **Demo video URL — pending.** Insert a link here after recording the search, cart review and confirmation steps with a synthetic account.
- **Live application URL — pending.** Insert a verified public URL here only after deployment and access checks.

### Screenshots

Replace each instruction below with a genuine screenshot and descriptive alt text. Use synthetic account data, hide personal details and credentials, and check permission to share any visible dataset content.

1. **Desktop** — insert a capture here showing chat, restaurant cards and the cart side by side.
2. **Mobile** — insert captures here showing navigation and the order review screen before confirmation.

## Architecture and stack

React, TypeScript, Vite, Tailwind CSS and React Router provide the interface. FastAPI and Pydantic handle REST. The Python agent calls Gemini and uses the official MCP SDK over Streamable HTTP for commerce. REST and MCP share SQLAlchemy services. Development uses SQLite. The deployment configuration uses Nginx, PostgreSQL 16, psycopg and Alembic. See the [architecture diagram and trust boundaries](ARCHITECTURE.md).

## Project layout

**Repository files** (selected paths relative to the project root)

```text
.
├── backend/
│   ├── app/             API routes, security, commerce, MCP and Genie
│   ├── migrations/      Alembic baseline and migration environment
│   ├── scripts/         Dataset manifest, validation, import and evaluation
│   ├── tests/           Backend, transport and safety tests
│   ├── Dockerfile
│   ├── EVALUATION.md
│   └── requirements.txt
├── frontend/
│   ├── src/             React app, API client, account state and tests
│   ├── Dockerfile
│   ├── nginx.conf       Static assets, REST and MCP proxy
│   ├── package.json
│   └── package-lock.json
├── .env.production.example
├── docker-compose.yml
├── ARCHITECTURE.md
├── DATASET_ANALYSIS.md
├── EVALUATION_RESULTS.md
├── IMPLEMENTATION_PLAN.md
└── README.md
```

**Private local files** are ignored by Git. A fresh checkout includes the [dataset analysis](DATASET_ANALYSIS.md), manifest and [historical summary](EVALUATION_RESULTS.md). Obtain the dataset separately. Raw evaluation reports are unnecessary for local startup.

```text
work/dataset_inspect/twiggy_genie_v1/   Authorized dataset installation
outputs/evaluation/                    Historical reports and checkpoints
backend/evaluation-data/               Isolated evaluation database
backend/twiggy.db                      Default development database
backend/.env                           Private development settings
frontend/.env                          Local public API configuration
.env                                   Private Compose settings
```

## Local installation

Use Python 3.13 and Node.js 24 with npm. The checks here used Python 3.13.5, Node 24.16 and npm 11.13.0. The backend dependencies are in `backend/requirements.txt`. The frontend uses `frontend/package.json` and `package-lock.json`. Start in the project root in PowerShell 7.

### Dataset setup

The India AI Open Round 2 bundle describes assessment use. No redistribution grant was found. Keep the archive and extracted records private and outside version control. Authorized participants can obtain the [original assessment ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) or request the same v1 archive from the organizer if the link expires.

Save the ZIP in Downloads. For a new installation, verify it against [the manifest](backend/scripts/dataset_manifest.json) before extraction. Skip extraction for an existing installation and run the validator below.

```powershell
$manifest = Get-Content -Raw .\backend\scripts\dataset_manifest.json | ConvertFrom-Json
$zip = Join-Path "$HOME\Downloads" $manifest.archive.name
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256 -ErrorAction Stop).Hash -ne $manifest.archive.sha256) {
    throw "Unexpected archive. Obtain the original v1 ZIP."
}
if (!(Test-Path .\work\dataset_inspect\twiggy_genie_v1)) {
    Expand-Archive -LiteralPath $zip -DestinationPath .\work\dataset_inspect
}
```

The directory `work/dataset_inspect/twiggy_genie_v1/` must contain `README.md`, `restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv` and `intents.json`. Keep original line endings and encoding. The offline validator checks all six sizes and SHA-256 hashes, record schemas, stable IDs, relationships and CSV parity. Expect 120 restaurants, 3,000 dishes and 40 intents. On mismatch, preserve the existing files separately and re-extract the original bundle.

### Backend

Check that `python --version` reports Python 3.13. If your default interpreter differs, substitute the full path to Python 3.13 for `python` when creating the virtual environment.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m scripts.validate_dataset
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

In private `backend/.env` use `APP_ENV=development`, `DATABASE_URL=sqlite:///./twiggy.db` and a unique random `AUTH_TOKEN_SECRET` of at least 32 characters. Set `GEMINI_API_KEY` and `GEMINI_MODEL` for live chat only. Check for shell overrides before importing. On Windows, if `ZoneInfo("Asia/Kolkata")` is unavailable, install the IANA time zone data in the active environment with `python -m pip install tzdata`. The importer validates the bundle before creating tables and upserts restaurants and dishes by source ID. Intents remain evaluation inputs. Run in the same terminal on a fresh local database.

```powershell
python -m scripts.import_dataset
if ($LASTEXITCODE -ne 0) { throw "Import failed" }
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Check `http://127.0.0.1:8000/health` and `/api/restaurants`. Authenticated Streamable HTTP clients connect to `http://127.0.0.1:8000/mcp` with a bearer token.

### Frontend

In a second terminal from the project root, use the local Vite executable to bind only to localhost. For the IPv4 backend above, set `VITE_API_BASE_URL=http://127.0.0.1:8000` in `frontend/.env`. The development client otherwise defaults to `http://localhost:8000`.

```powershell
cd frontend
npm ci
.\node_modules\.bin\vite.cmd --host localhost --port 5173 --strictPort
```

Open `http://localhost:5173`.

### Offline verification

Use a separate PowerShell terminal at the project root after dataset setup, dependency installation and private signing-secret configuration. The backend suite uses synthetic accounts, local TCP ports and test databases. Keep the test environment overrides confined to that terminal.

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:APP_ENV = 'test'
$env:DATABASE_URL = 'sqlite:///:memory:'
$env:GEMINI_API_KEY = 'offline-test-only'
python -m pytest -q
python -m pip check
cd ..\frontend
npm test
npm run lint
.\node_modules\.bin\tsc.cmd -b --force
npm run build
```

## Environment variables

Backend settings are read from environment variables (or `.env`):

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLite URL locally. Use `postgresql+psycopg://...` in production |
| `AUTH_TOKEN_SECRET` | Private signing secret required for authentication |
| `GEMINI_API_KEY` | Server-only Gemini credential |
| `GEMINI_MODEL` | Configurable Gemini model (default `gemini-3.5-flash-lite`) |
| `GEMINI_TIMEOUT_SECONDS` | Provider timeout |
| `CORS_ALLOWED_ORIGINS` | JSON array of exact trusted frontend origins |
| `MCP_INTERNAL_BASE_URL` | Origin used by Genie's in-process Streamable HTTP client. Defaults to `http://127.0.0.1:8000`. Omit paths, trailing slash and credentials. |
| `MCP_ALLOWED_HOSTS` | Exact Host headers, including any non-default port. Defaults to `["localhost:8000","127.0.0.1:8000"]`. The internal authority must appear in this list. |
| `MCP_ALLOWED_ORIGINS` | Exact permitted MCP Origin headers. Defaults to `[]`, allowing clients that omit Origin. Configure browser origins separately from FastAPI CORS. |
| `AUTO_CREATE_TABLES` | Local bootstrap only. Production requires `false` and a migrated database. |
| `AVERAGE_TRAVEL_SPEED_KMH` | Estimated urban travel speed, default 25 |
| `ORDER_CONFIRMATION_TTL_SECONDS` | Preview confirmation lifetime |

`frontend/.env` may define `VITE_API_BASE_URL`; all frontend variables are public. Never put credentials or tokens there. `.env` files are ignored by Git. `.env.production.example` is a template, not a deployable secret file.

## API and MCP

REST routes include:

- `POST /api/auth/register`, `POST /api/auth/login`
- `GET/PUT/PATCH /api/profile`, address CRUD under `/api/addresses`
- `POST /api/eval/token` (synthetic user, disabled in production)
- `GET /api/restaurants`, `GET /api/restaurants/{id}/menu`
- `GET /api/cart`, cart item `POST/PUT/DELETE`, `POST /api/cart/preview`
- `POST /api/cart/acknowledge-high-value`, `POST /api/orders`, order tracking/status/cancellation routes
- `POST /api/agent/conversations`, `POST /api/agent/conversations/{id}/messages`, `GET /api/agent/conversations/{id}`
- `GET /health`

Registration, login, health and catalog reads are public. Personal data and commerce mutations require a bearer token. `/mcp` uses the official Streamable HTTP protocol and authenticates each request. Its eight tools reuse commerce services and accept no user ID.

### MCP ordering workflow

For a request such as “Find dinner for two under ₹500,” Genie can start with a search. Browsing alone gives no permission to change the cart. The following steps illustrate one possible conversation.

| Step | MCP tool | What happens |
| --- | --- | --- |
| 1. Find restaurants | `search_restaurants` | Genie searches for options in the user's city and applies relevant preferences. |
| 2. Check the menu | `get_menu` | Genie checks dishes and prices, clarifies ambiguous selections and asks before substituting an unavailable item. |
| 3. Build the cart | `view_cart`, `add_to_cart` | After a clear request to add a dish, Genie checks the current cart and requests the change. The backend validates the selection. |
| 4. Review | `preview_order` | Genie shows the items, quantities, total and ETA. A cart change invalidates the preview. |
| 5. Acknowledge if needed | `preview_order` | Above ₹2,000, Genie shows a warning. Only after explicit acknowledgement can it submit the acknowledgement ID for a final preview. |
| 6. Confirm placement | `place_order` | Genie asks for final confirmation. After explicit consent, it submits the preview's single-use, unexpired confirmation ID. The backend rechecks the cart before creating a simulated order. |
| 7. Follow the order | `track_order`, `cancel_order` | Check status or request cancellation while the order is `PLACED` or `ACCEPTED`. |

**Acknowledging a high total never authorizes placement.** If the preview expires or the cart changes, review a fresh preview and confirm again.

## Historical evaluation results

The completed historical Gemini run covered all 40 original intents. **31 of 40 passed every recorded assertion** and 9 failed at least one. Of 75 individual assertions, 66 passed and 9 failed. The evaluator recorded zero demonstrated constraint violations. It cannot establish that every recommendation was safe.

**Task success was 14/17 (82.35%).** Only clarification and refusal-or-alternative expectations define task completion. The other 23 intents were constraint-only and remain `not_scored`. There were no incomplete rows in the completed report. It averaged 3.575 MCP calls and 47.650 seconds across 40 final rows. Available usage for 36 rows gave an estimated US$0.1969048.

The first pass was rate-limited. The completed report retains eight original outcomes and 32 retried outcomes. Later targeted regressions are separate evidence. See the [five-report comparison](EVALUATION_RESULTS.md) and [scoring, isolation and runner instructions](backend/EVALUATION.md). These figures predate later remediation. No new full benchmark has established the current model's performance.

## Security and privacy

- **Manually revoke any exposed Gemini key** in the issuing provider's console. For this project, confirm that the previously disclosed key has been revoked, review usage and configure only a replacement in private server settings. Removing a key from a file cannot revoke it.
- The repository templates leave credential fields blank. Keep private environment files, tokens, database snapshots, evaluation diagnostics and local datasets out of public commits. Review historical artifacts for assessment content and personal information before sharing.
- Passwords use salted scrypt. Bearer tokens are signed and expire. Browser storage retains the bearer across reloads, so protect the origin against script injection and sign out on shared devices. Sign-out clears the active account's local references. The server verifies account and MCP session ownership.
- Live chat sends conversation context and tool results to Gemini. Use synthetic information for testing. Never enter credentials or payment details in chat. Restaurant descriptions are untrusted. Backend checks remain mandatory regardless of model output.
- See [deployment preparation](#deployment-preparation) for signing requirements, host and origin restrictions, and the single-worker limit.

## Deployment preparation

**Verification pending.** Docker image builds and end-to-end Compose integration still require Docker Engine verification. The commands below describe the intended setup. No successful deployment is claimed.

### Supported topology

Use Docker Engine and Compose v2. Run **one backend replica with one Uvicorn worker**. The MCP SDK keeps authenticated sessions in process memory. Clients must reinitialize after restart. Multi-worker and multi-replica routing have not been verified. Put a TLS ingress on the same host in front of `127.0.0.1:8080`. Preserve Host, Origin, Authorization and MCP session headers and disable buffering for `/mcp`.

Nginx serves compiled assets and React routes such as `/profile`. It proxies same-origin `/api/*` and Streamable HTTP `/mcp` to FastAPI. A separate frontend build can set `VITE_API_BASE_URL` to an explicit HTTPS API origin. The production evaluation token endpoint returns 404.

### Private configuration

Create a private root `.env` from `.env.production.example`. Leave `backend/.env` for development. Restrict file permissions and avoid sharing rendered Compose configuration or container inspection output.

- Supply a unique random `AUTH_TOKEN_SECRET` of at least 32 characters with varied characters. Predictable, repeated, placeholder and shared signing secrets are rejected. Supply an independent high-entropy `POSTGRES_PASSWORD` of at least 16 characters and a server-only `GEMINI_API_KEY`. Set `GEMINI_MODEL` explicitly. Startup checks configuration locally. Provider validity requires separate verification.
- Set `POSTGRES_USER` and `POSTGRES_DB`. Compose passes separate fields and the backend escapes the password when assembling its psycopg URL. Single-quote literal values containing dollar signs in the Compose environment file. Outside Compose, supply an explicit `postgresql+psycopg://` URL with appropriate TLS options. The PostgreSQL image provisions the initial user as an administrator. Supply a least-privilege runtime role before public use.
- Replace **all** sample domains. Set `MCP_INTERNAL_BASE_URL` to the actual HTTPS origin without a trailing slash. Include its exact authority in `MCP_ALLOWED_HOSTS`. Set `MCP_ALLOWED_ORIGINS` and `CORS_ALLOWED_ORIGINS` to JSON arrays of approved HTTPS origins. The internal MCP client uses in-process HTTP with the configured authority.
- Compose enforces `APP_ENV=production` and `AUTO_CREATE_TABLES=false`. PostgreSQL 16 persists data in `postgres_data`. Neither PostgreSQL nor Uvicorn publishes a host port. Back up before upgrades. Changing initialization variables does not rotate credentials on an existing volume.

### Startup and migrations

Run from the project root with a fresh volume or reviewed, versioned database. Compose waits for PostgreSQL readiness, runs a one-shot Alembic upgrade, and waits for backend health before starting Nginx.

```powershell
docker compose config --quiet
docker compose build
docker compose up -d --wait
docker compose ps -a
docker compose exec backend python -m alembic current
docker compose exec backend python -m alembic check
Invoke-RestMethod http://127.0.0.1:8080/health
Invoke-RestMethod http://127.0.0.1:8080/api/health
```

The first probe checks Nginx. The second reaches FastAPI `/health` and checks database connectivity. Check that `migrate` exited successfully. For explicit upgrades during maintenance use `docker compose run --rm migrate`. Outside Compose, run `python -m alembic upgrade head` and `python -m alembic check` from `backend/` with settings pointing at the intended fresh database. Baseline `0001` creates 16 application tables. Alembic tracks its revision separately. Production startup rejects a missing or stale revision.

**Existing unversioned databases require manual review.** Back up and compare a restored copy against the baseline before adoption. The migration refuses application tables without a revision. Do not stamp, downgrade or reset an existing database to bypass the check. Keep evaluation databases out of migrations.

For authorized assessment installations only, follow [Dataset setup](#dataset-setup) and mount the six files read-only. This optional import writes to the selected Compose database.

```powershell
$data = (Resolve-Path .\work\dataset_inspect\twiggy_genie_v1).Path
docker compose run --rm --no-deps -v "$($data):/data:ro" backend python -m scripts.validate_dataset --data-dir /data
if ($LASTEXITCODE -ne 0) { throw "Dataset validation failed" }
docker compose run --rm --no-deps -v "$($data):/data:ro" backend python -m scripts.import_dataset --data-dir /data
```

## Known limitations

- Menu declarations cannot establish clinical allergen safety. An empty allergen list means nothing was listed. Search uses the supplied open flag. Checkout also checks trading hours.
- ETA is a distance-based estimate. The simulator has no live inventory, traffic, courier or payment feed.
- The dashboard restores up to 20 recent conversation IDs for the current account. After sign-out, no conversation-list endpoint repopulates those local references.
- The [dependency audit](frontend/DEPENDENCY_SECURITY_AUDIT.md) is a dated snapshot. Recheck dependencies before release.
- Verify both images and the full Compose workflow on Docker Engine before public use. TLS ingress, backups and runtime database permissions require operator configuration.
