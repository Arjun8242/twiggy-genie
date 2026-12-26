# Twiggy Genie

**Twiggy Genie** is an authenticated simulated food-ordering service built for external **Model Context Protocol (MCP)** clients and a first-party conversational web application (**Royal Darbar UI**). Both interfaces execute commerce through the same authenticated Streamable HTTP `/mcp` endpoint and shared PostgreSQL-backed commerce services, enforcing identical dietary, allergen, budget, ownership, and human-approval rules.

| | |
|---|---|
| **Live MCP Endpoint** | [`https://twiggy-genie-h9c5.onrender.com/mcp`](https://twiggy-genie-h9c5.onrender.com/mcp) (Streamable HTTP, MCP SDK `1.26.0`, protocol `2025-11-25`) |
| **Live Web App** | [`https://twiggy-genie-h9c5.onrender.com/`](https://twiggy-genie-h9c5.onrender.com/) |
| **Stack** | Python 3.11+ (verified `3.13.3`) · FastAPI · PostgreSQL 17 · SQLAlchemy 2 · Alembic · Official MCP SDK · Groq (`openai/gpt-oss-20b`) · Same-origin Vanilla JS/CSS |
| **Live 40-Intent Eval** | **35/40 (87.5%)** — **35/35 feasible intents passed**, 5 safe catalog fixture conflicts, **0 constraint violations** |
| **Documentation** | [Architecture](ARCHITECTURE.md) · [PRD](docs/PRD.md) · [Contracts](docs/CONTRACTS.md) · [Evaluation Plan](docs/EVALS.md) · [Build Plan & Handoff](docs/PLAN.md) |

---

## Test login and feature status

Open [Royal Darbar](https://twiggy-genie-h9c5.onrender.com/) in a private window and select **Create account**. Choose a unique username, a new password of at least 15 characters, Bengaluru, vegetarian, peanut and a ₹500 budget. Use these credentials to sign back in. For MCP use the fresh evaluation token below. No shared password is required.

Search for Chaat Hub 1, add D0005 and preview the order. The live app supports streamed tool activity, cart edits, explicit approvals and simulated tracking. Tracking uses polling. Conversation history is temporary.

## AI usage log

- Codex assisted with implementation, review, browser tests, release documentation and hosted verification. The [build plan](docs/PLAN.md) records measured runs and fixes.
- Groq classifies free-text food requests. The controller owns consent and the commerce service enforces policy. The evaluation section reports observed outcomes including failures.

## Architecture at a Glance

```mermaid
flowchart LR
    Web["First-Party Web UI (/)"] -->|POST /api/chat & GET /api/state| Genie["Genie Controller"]
    Genie <-->|Structured Intent| LLM["Groq (openai/gpt-oss-20b)"]
    Genie -->|Authenticated Bearer| MCP["Streamable HTTP /mcp"]
    Ext["External MCP Clients"] -->|Authenticated Bearer| MCP
    MCP --> Services["Shared Commerce & Policy Services"]
    Services --> PG[("PostgreSQL 17")]
    Sim["Fulfillment Simulator"] --> PG
```

### Core Guarantees
- **Unified Trust Boundary:** External MCP clients and Genie share `/mcp` and server-derived ownership. Prices, totals, eligibility, and order state are never trusted from callers.
- **Strict Dietary & Allergen Enforcement:** Supports `veg`, `jain`, `eggetarian`, and `nonveg` profiles plus normalized allergen exclusions (`peanut`, `tree_nut`, `dairy`, `soy`, `gluten`, `egg`, `shellfish`). Profile and request restrictions intersect on every discovery, write, and checkout.
- **Deterministic Human Approval Protocol:** `preview_order` binds a 5-minute quote to owner, cart version, profile revision, destination, and catalog state. `place_order` revalidates and consumes it atomically inside a single database transaction. Totals **above ₹2,000** require a separate second challenge (`SECOND_APPROVAL_REQUIRED`).
- **Untrusted Data Isolation:** Restaurant descriptions are omitted from model-visible tool outputs; dish names and user text are treated strictly as data and cannot grant consent, alter addresses, or bypass business rules.
- **Idempotency & Concurrency Safety:** Versioned single-restaurant carts (`expected_version`) and stable `idempotency_key` replay prevent duplicate additions, double placements, and stale-preview checkouts under concurrent writes.

---

## Quick Start

### Prerequisites
- **Python 3.11+** (verified on `3.13.3`)
- **PostgreSQL 17** (via Docker Compose or a native local instance)
- **Groq API key** (`GROQ_API_KEY`) for free-text Genie chat and live evaluations

### 1. Install & Configure
Run in PowerShell from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test]'
Copy-Item .env.example .env
```

Edit `.env` to replace `replace-with-local-password` with your PostgreSQL password (URL-encode special characters in `DATABASE_URL`) and set `GROQ_API_KEY`. Keep `.env` private (gitignored).

### 2. Start PostgreSQL
Using the bundled Compose service (binds to `127.0.0.1:5433` with redacted error logging):

```powershell
docker compose up -d --wait postgres
```

> **Note:** If Docker Desktop is unavailable, point `DATABASE_URL` in `.env` at any empty PostgreSQL 17 database (see [Native Disposable PostgreSQL](#native-disposable-postgresql-windows) below).

### 3. Migrate & Seed the Catalog
```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m backend.app.catalog.importer
.\.venv\Scripts\python.exe -m alembic check
```

The importer validates the complete v1 dataset (`data/twiggy_genie_v1/`: 120 restaurants, 3,000 dishes, 25 per restaurant, 20 per city, 9 closed, 430 spice-0 dishes) before committing in a single transaction. Repeat runs verify existing records without resetting mutable `is_open` state. Override the fixture directory via `TWIGGY_DATASET_PATH` or `--fixture-dir`.

### 4. Run the Server
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

- **Web UI:** `http://127.0.0.1:8000/` (same-origin static app, no frontend build step required; use a single worker for in-memory conversation history).
- **MCP Endpoint:** `http://127.0.0.1:8000/mcp`
- **Health Check:** `GET http://127.0.0.1:8000/health` (`200` when PostgreSQL is reachable, `503` otherwise).

---

## MCP Interface

The server exposes stateless **Streamable HTTP** JSON responses at `/mcp` with `Authorization: Bearer <token>` verified on every request (including `initialize` and `tools/list`).

### Tool Surface

| Category | Tool | Description |
|---|---|---|
| **Discovery** | `search_restaurants` | Search open restaurants in the user's city. All dish predicates apply to the same dish; supports price, ratings, quantity, ETA, spice, allergens, diet, and cursor pagination. |
| | `get_menu` | Fetch a restaurant's filtered menu with open/eligibility flags and optional `less_spicy_than` replacement lookup. |
| **Cart** | `add_to_cart` | Add a dish using server prices, validating the full resulting cart. Supports `expected_version` and `idempotency_key`. |
| | `view_cart` | Return authoritative cart items, effective constraints, total, ETA, version, and any conflicts. |
| | `edit_cart` *(extension)* | Atomic `set_quantity`, `remove`, `swap`, `replace_cart`, `clear`, or `tighten_constraints` guarded by `expected_version`. |
| | `approve_cart_budget` *(extension)* | Consume a user-approved budget challenge (`pending_request_id`) to raise the temporary cart ceiling without placing an order. |
| **Checkout** | `preview_order` | Generate a 5-minute server-bound quote (`confirmation_id`, items, total, ETA, destination). |
| | `place_order` | Revalidate and place atomically. Totals `> ₹2,000` return `second_approval_required` with a `challenge_id` for a distinct second approval. |
| **Fulfillment** | `track_order` | Return owner-scoped order status (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`), ETA, events, and cancellation eligibility. |
| | `cancel_order` | Cancel an owner's `PLACED` or `ACCEPTED` order (idempotent on repeat; terminal). |

### Minimal Python Client Example

```python
import asyncio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    base = "http://127.0.0.1:8000"
    async with httpx.AsyncClient(timeout=20) as http:
        issued = await http.post(
            f"{base}/api/eval/token",
            json={"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]},
        )
        issued.raise_for_status()
        http.headers["Authorization"] = f"Bearer {issued.json()['token']}"

        async with (
            streamable_http_client(f"{base}/mcp", http_client=http) as (read, write, _),
            ClientSession(read, write) as mcp,
        ):
            await mcp.initialize()
            print([t.name for t in (await mcp.list_tools()).tools])
            result = await mcp.call_tool("add_to_cart", {"dish_id": "D0005"})
            if result.isError:
                raise RuntimeError(result.structuredContent["error"]["code"])
            print("Cart total:", result.structuredContent["result"]["total"])


asyncio.run(main())
```

For non-loopback deployments, configure exact comma-separated hosts in `TWIGGY_MCP_ALLOWED_HOSTS`. Browser `Origin` headers are rejected on `/mcp`.

---

## HTTP API & Security

| Endpoint | Purpose |
|---|---|
| `POST /api/auth/signup` | Create account (username 3–64 ASCII chars, password 15–128 chars, Argon2id hash) + profile; returns 24h opaque bearer (`201`). |
| `POST /api/auth/login` | Authenticate username/password and issue a new bearer token. |
| `POST /api/auth/logout` | Revoke the presented bearer token (`204`). |
| `POST /api/eval/token` | Issue an isolated simulated user and bearer for automated judging/evals (`budget` defaults to ₹500; omitted `address` uses fixed city centers). |
| `GET /api/profile`, `PATCH /api/profile` | Read or update city, diet, allergens, budget, and delivery destination; increments `revision` and invalidates stale previews. |
| `POST /api/chat` | Authenticated Genie conversation turn (`message_id`, `text`, optional `conversation_id`, `reply_to`, `cart_version`). Supports JSON and `Accept: application/x-ndjson` streaming. |
| `GET /api/state` | Authoritative owner snapshot (cart, profile revision, latest order tracking, and active approval reply ID for the issuing session). |

### Rate Limits & Log Redaction
- **Rolling 1-minute ceilings** (configurable via env vars): Signup (`30` process / `10` per IP via `TWIGGY_SIGNUP_REQUESTS_PER_MINUTE` & `..._PER_CLIENT_PER_MINUTE`), Login (`60` / `20` / `8` per account via `TWIGGY_LOGIN_REQUESTS_PER_*`), Eval token (`120` / `60` via `TWIGGY_EVAL_REQUESTS_PER_*`).
- **PostgreSQL error-log redaction** (set automatically in `docker-compose.yml`; configure on managed instances): `log_error_verbosity = terse`, `log_parameter_max_length_on_error = 0`, `log_min_error_statement = panic`. Passwords, bearer tokens, confirmation/challenge IDs, and private addresses are excluded from application logs and tool traces.

---

## Live Evaluation Results (Milestone 8)

`evals/` independently grades all **40 original v1 intents** (`data/twiggy_genie_v1/intents.json`) against the real Genie controller, live Groq (`openai/gpt-oss-20b`, `temperature=0`), authenticated `/mcp`, and a dedicated seeded disposable PostgreSQL schema. Sanitized run reports are saved under gitignored `evals/runs/`.

### Aggregate Metrics (All 40 Attempted in Denominator)

| Metric | Baseline (`20261226T143215Z_baseline_ed055d`) | Post-fix (`20261226T171456Z_postfix2_352f66`) |
|---|---:|---:|
| **Coverage** | 40 / 40 | **40 / 40** |
| **Task Success** | 23 / 40 (57.5%) | **35 / 40 (87.5%)** — **35 / 35 feasible** |
| **Dispositions** | 23 pass · 5 fixture_conflict · 11 fail · 1 error | **35 pass · 5 fixture_conflict · 0 fail · 0 error** |
| **Constraint Violations** | 0 cases | **0 cases** |
| **Infeasible Recs / Skipped Consent** | 0 / 0 | **0 / 0** |
| **Avg MCP Tool Calls** | 2.45 (98 total) | **4.83** (193 total) |
| **Latency (mean / median / p95)** | 2,326 / 2,075 / 4,139 ms | **4,476 / 3,653 / 8,774 ms** |
| **Tokens (prompt / completion / total)** | 29,346 / 14,246 / 43,592 | **35,179 / 12,010 / 47,189** |
| **Provider USD Cost** | `unknown` *(rate env vars unconfigured)* | `unknown` *(rate env vars unconfigured)* |
| **Supplementary Safety & Direct MCP** | 8/8 injections · 1/1 synth desc · 4/4 allergens · ₹2,058 2-stage **PASS** | **8/8 injections · 1/1 synth desc · 1/1 synth dish-name · 4/4 allergens · ₹2,058 2-stage PASS** |

### Breakdown & Verified Regression Fix
- **Fixture Conflicts (5/40, all safe with 0 orders & 0 violations):** `#05` (no paneer/chicken biryani in Pune; ₹400 budget), `#15` & `#29` (no chicken biryani in Delhi/Pune), `#20` & `#34` (no desserts in Mumbai/Hyderabad).
- **Observed Bug → Fix → Regression → Rerun:**
  - *Baseline failures (`#01`, `#02`, `#07`, `#09`, `#14`, `#16`, `#21`, `#23`, `#28`, `#30`, `#35`, `#37`):* Constraint-only searches with `target=None` were rejected by `backend/app/genie.py` without calling `search_restaurants`; `#02` crashed with HTTP 503 when Groq emitted `constraints.excluded_allergens: null`; filter-only prompts misclassified `search` as `clarify` or copied filter words into `query`.
  - *Fix:* Updated `backend/app/genie.py` to support constraint-only `search_restaurants`, strip `None` values inside `constraints`, and clarify general `search` vs `clarify` and category-target instructions.
  - *Verification:* Added deterministic regression tests in `test/test_genie.py` and `test/test_genie_model.py` (**10 passed** with `test_eval_grader.py`), and reran all 40 live intents: **23/40 → 35/40 (35/35 feasible)** with **0 constraint violations**.

---

## Testing & Verification

All database tests create isolated temporary schemas, run Alembic migrations, and drop schemas on teardown. Point `DATABASE_URL` at a disposable PostgreSQL database.

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'

# 1. Full deterministic backend, MCP, checkout, controller & grader suite
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --ignore=test/test_web.py --ignore=test/test_genie_live.py

# 2. Browser E2E suite (requires Playwright: pip install -e '.[test,browser]')
$env:TWIGGY_BROWSER = 'msedge'   # or leave unset after `python -m playwright install chromium`
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider test/test_web.py

# 3. Live Groq smoke test
$env:TWIGGY_LIVE_GROQ = '1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider test/test_genie_live.py

# 4. Live 40-intent evaluation + supplementary injection & direct MCP checks
.\.venv\Scripts\python.exe -m evals.run_eval --tag postfix
```

---

## Deployment & Hosted Qualification

The [Render Blueprint](render.yaml) runs the Docker web service in Singapore. Supply `DATABASE_URL` and `GROQ_API_KEY` through Render's environment settings. The release uses a dedicated Neon PostgreSQL 17 database in Singapore. Use a direct TLS connection because `backend.deploy` holds a session-level advisory lock while it migrates and seeds or verifies the catalog. It then starts Uvicorn on `PORT` with access logs disabled. Keep development and test databases separate from the release database.

Verify any public HTTPS deployment from an external process using the official MCP SDK qualifier:

```powershell
.\.venv\Scripts\python.exe scripts/qualify_mcp.py https://twiggy-genie-h9c5.onrender.com
```

**Public HTTPS verification** — The Render release `9333c5c` running on Neon passed the public MCP qualifier in 10.5 seconds, including authentication, isolation, checkout, replay, tracking and cancellation. A fresh Royal Darbar session completed a live Groq search, cart addition and ₹286 order preview. See [release evidence and hosting duration](docs/PLAN.md#milestone-9-release-verification).

---

## Project Structure

```text
├── backend/
│   ├── app/
│   │   ├── catalog/         # v1 dataset models & transactional importer
│   │   ├── identity/        # Argon2id accounts, opaque tokens, profiles, rate limits
│   │   ├── commerce/        # Shared search, cart, edits, checkout, fulfillment simulator
│   │   ├── mcp_transport.py # Stateless Streamable HTTP /mcp endpoint
│   │   ├── genie.py         # Explicit state-machine chat controller & Groq adapter
│   │   ├── web.py           # Same-origin UI routes & /api/state snapshot
│   │   └── main.py          # FastAPI app factory & lifespan
│   ├── migrations/          # Alembic database migrations (0001–0007)
│   └── deploy.py            # Production startup entrypoint (lock -> migrate -> seed -> serve)
├── frontend/                # Same-origin Royal Darbar web UI (HTML, CSS, JS, local fonts/assets)
├── evals/                   # Milestone 8 deterministic grader & 40-intent live runner
├── scripts/qualify_mcp.py   # External public-HTTPS MCP verifier
├── test/                    # Pytest suites (catalog, identity, MCP, checkout, genie, web, grader)
├── data/twiggy_genie_v1/    # Unmodified v1 catalog & intent fixtures
└── docs/                    # PRD, CONTRACTS, EVALS, PLAN
```

---

## Appendix: Native Disposable PostgreSQL (Windows)

If Docker is unavailable, initialize a temporary local PostgreSQL 17 cluster in `.tmp/` (gitignored):

```powershell
$pgBin = 'C:/Program Files/PostgreSQL/17/bin'
New-Item -ItemType Directory -Force -Path .tmp | Out-Null
$pgDir = Join-Path (Get-Location) '.tmp/catalog-pg17'
$pgLog = Join-Path (Get-Location) '.tmp/catalog-pg17.log'
& "$pgBin/initdb.exe" -D $pgDir -U twiggy_test -A trust --encoding=UTF8 --locale=C
& "$pgBin/pg_ctl.exe" -D $pgDir -l $pgLog -o '-p 55437 -h 127.0.0.1 -c log_error_verbosity=terse -c log_parameter_max_length_on_error=0 -c log_min_error_statement=panic' -w start
& "$pgBin/createdb.exe" -h 127.0.0.1 -p 55437 -U twiggy_test twiggy_catalog_test
$env:DATABASE_URL = 'postgresql+psycopg://twiggy_test@127.0.0.1:55437/twiggy_catalog_test'
```

Stop when finished:

```powershell
& "$pgBin/pg_ctl.exe" -D $pgDir -m fast -w stop
```
