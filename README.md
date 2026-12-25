# Twiggy Genie

Twiggy Genie is a simulated food-ordering service for authenticated external MCP clients and a first-party web chat. The current implementation covers catalog, identity, carts, checkout and simulated fulfillment through MCP. See [implementation plan](docs/PLAN.md), [product requirements](docs/PRD.md), [architecture](ARCHITECTURE.md), [contracts](docs/CONTRACTS.md) and [evaluation plan](docs/EVALS.md).

## Local setup

Use Python 3.11 or newer (verified with 3.13.3) and PostgreSQL 17. The following examples use PowerShell from the repository root.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test]'
Copy-Item .env.example .env
~~~

Replace `replace-with-local-password` in .env with your own local PostgreSQL password and use the same password in DATABASE_URL (URL-encode special characters). Keep .env private. For an already running local PostgreSQL server, set DATABASE_URL to an existing empty development database. You can use the supplied Compose configuration to start one. The template uses the local role `postgres` and database `twiggy-genie`.

~~~powershell
docker compose up -d --wait postgres
~~~

The Compose configuration binds the default database to 127.0.0.1:5433, uses a named volume and checks readiness. It requires a running Docker engine. Alternatively, use an installed PostgreSQL 17 server and an isolated database. The verification in this workspace used an isolated native PostgreSQL 17.4 instance because Docker Desktop's engine was unavailable. The Compose file passed configuration validation; container startup remains unverified.

## Migrate and seed

Run the migration and importer using the configured development database.

~~~powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m backend.app.catalog.importer
.\.venv\Scripts\python.exe -m backend.app.catalog.importer
.\.venv\Scripts\python.exe -m alembic check
~~~

The importer reads restaurants.json and dishes.json from data/twiggy_genie_v1/ by default. Override TWIGGY_DATASET_PATH in .env or use an explicit directory argument.

~~~powershell
.\.venv\Scripts\python.exe -m backend.app.catalog.importer --fixture-dir data/twiggy_genie_v1
~~~

The first import validates both files, including the exact v1 restaurant and dish ID sets, 20 restaurants per city, 25 dishes per restaurant, 9 initially closed restaurants and 430 spice-zero dishes, then inserts the restaurants and dishes in one PostgreSQL transaction. These checks also apply to configured fixture directories and repeat imports. An import against a populated catalog verifies its IDs and immutable fields. Identical data is a no-op and conflicting/partial existing data is rejected. The current is_open flag is mutable simulation state and is intentionally preserved on reseed. Both validation errors and database insert errors leave no partially seeded catalog. Concurrent import calls serialize on catalog tables.

The CLI and Python importer both require a complete v1 catalog. Tests can use disposable schemas and temporary copies of the original fixture.

The restaurant and dish tables use original string IDs and a foreign key from each dish to its restaurant. The database constrains ID format, supported cities, nonblank names and cuisines, opening-hour format, price, preparation time, dietary classification, Jain compatibility, rating, coordinates, price band, spice range and the allergen vocabulary. Allergen arrays must contain unique allowed values. Prices are integer rupees; ratings/coordinates use double precision. Duplicate dish names remain separate rows, spice level 0 is valid, and descriptions are stored as literal data. Only JSON catalog files are imported; original CSV and intents files remain unchanged. Revision `0002_catalog_constraints` upgrades existing `0001_catalog` databases in place. If preexisting catalog rows violate the new constraints, the migration fails atomically so they can be investigated before retrying.

## Run the application

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
~~~

GET /health returns 200 when the app can reach PostgreSQL and 503 when the database check fails. Set DATABASE_URL and migrate before starting the app. The authenticated Streamable HTTP endpoint is available at /mcp.

## Authentication and profiles

| Request | Input and result |
|---|---|
| POST /api/auth/signup | JSON with username, password and profile fields. Creates the account and returns a bearer token with status 201. |
| POST /api/auth/login | JSON with username and password. Returns a new bearer token. |
| POST /api/auth/logout | Authorization bearer header. Revokes that session and returns 204. |
| POST /api/eval/token | JSON with city, diet and allergens, plus optional budget and address. Each successful request creates an independent simulated user and returns a token. |
| GET /api/profile | Authorization bearer header. Returns the caller's user ID, city, diet, allergies, budget, address and revision. |
| PATCH /api/profile | Authorization bearer header and any editable profile fields. Returns the updated profile. |

The signup fields are the eval profile fields plus a case-insensitive username of 3–64 ASCII letters, digits, underscores, periods or hyphens, beginning with a letter or digit, and a password of 15–128 characters. Store usernames normalized to lowercase. Passwords use Argon2id and the database stores only bearer digests. Each token expires after 24 hours and logout revokes that token. [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)

In PowerShell, request a simulation token and use it without printing the token.

~~~powershell
$baseUrl = 'http://127.0.0.1:8000'
$payload = @{ city = 'Bengaluru'; diet = 'veg'; allergens = @('peanut') } | ConvertTo-Json
$evalSession = Invoke-RestMethod -Method Post -Uri "$baseUrl/api/eval/token" -ContentType 'application/json' -Body $payload
$headers = @{ Authorization = "Bearer $($evalSession.token)" }
Invoke-RestMethod -Method Get -Uri "$baseUrl/api/profile" -Headers $headers
Invoke-RestMethod -Method Patch -Uri "$baseUrl/api/profile" -Headers $headers -ContentType 'application/json' -Body '{"budget":400}'
Invoke-RestMethod -Method Post -Uri "$baseUrl/api/auth/logout" -Headers $headers | Out-Null
~~~

The budget defaults to ₹500 when omitted. Address is an optional object with label, lat and lng. Omission on creation selects the city preset. On PATCH, send address as null to reset to the preset, or supply the complete object to set a custom destination. Changing city without an address selects the new preset. No-op patches keep the revision. Supported diets, cities and allergens are in [Contracts](docs/CONTRACTS.md).

Issuance limits use a rolling minute. Configure overrides as positive integers.

| Route | Process ceiling | Per client address |
|---|---|---|
| Signup | 30 via `TWIGGY_SIGNUP_REQUESTS_PER_MINUTE` | 10 via `TWIGGY_SIGNUP_REQUESTS_PER_CLIENT_PER_MINUTE` |
| Login | 60 via `TWIGGY_LOGIN_REQUESTS_PER_MINUTE` | 20 via `TWIGGY_LOGIN_REQUESTS_PER_CLIENT_PER_MINUTE` |
| Eval token | 120 via `TWIGGY_EVAL_REQUESTS_PER_MINUTE` | 60 via `TWIGGY_EVAL_REQUESTS_PER_CLIENT_PER_MINUTE` |

Login also limits each normalized username to 8 attempts per minute across client addresses. Override with `TWIGGY_LOGIN_REQUESTS_PER_ACCOUNT_PER_MINUTE`. Behind a proxy, configure Uvicorn to accept forwarded client addresses only from the designated proxy. Shared ingress limits and eval-account retention are deployment work.

Use the PostgreSQL error-log settings below for native or hosted deployments. The Compose service already sets them. Keep passwords, bearer tokens and private address data out of logs and transcripts.

| PostgreSQL setting | Value |
|---|---|
| `log_error_verbosity` | `terse` |
| `log_parameter_max_length_on_error` | `0` |
| `log_min_error_statement` | `panic` |

Revision `0004_identity_constraints` validates existing usernames and delivery labels. If the upgrade rejects preexisting rows, resolve their invalid values before retrying.

## Connect an MCP client

Run the server after applying migrations and seeding the catalog. Use the exact loopback URL http://127.0.0.1:8000/mcp and send the bearer returned by POST /api/eval/token in the Authorization header. The endpoint uses stateless Streamable HTTP with JSON responses. The app resolves the bearer on every HTTP request, including discovery. [Official MCP Python SDK v1.26.0](https://github.com/modelcontextprotocol/python-sdk/tree/v1.26.0)

| Tool | Behavior |
|---|---|
| search_restaurants | Find open restaurants in the saved delivery city. All dish filters apply to the same dish. Supports price, restaurant and dish ratings, quantities, ETA, spice, allergens, diet and pagination. |
| get_menu | Get a restaurant card and filtered dishes, including open and delivery-eligibility flags. |
| add_to_cart | Add a dish using server prices and validate the full resulting cart. Optional expected_version and idempotency_key protect updates and retries. |
| view_cart | Read the caller's cart, restrictions, current total and any conflicts. |
| preview_order | Quote the current cart, cost, ETA and saved destination for approval. |
| place_order | Revalidate a confirmation and place once. Totals above ₹2,000 require a second challenge. |
| track_order | Read the caller's order status, remaining ETA and persisted events. |
| cancel_order | Cancel the caller's order while it is placed or accepted. |
| edit_cart | Set quantity, remove, swap, replace, clear or tighten restrictions using the current version. |
| approve_cart_budget | Apply a separately approved temporary budget change after a budget rejection. |

With the server running, this Python example uses the same official client as the integration tests. It prints tool names and the cart total.

~~~python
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
            print([tool.name for tool in (await mcp.list_tools()).tools])
            result = await mcp.call_tool("add_to_cart", {"dish_id": "D0005"})
            if result.isError:
                raise RuntimeError(result.structuredContent["error"]["code"])
            print(result.structuredContent["result"]["total"])


asyncio.run(main())
~~~

Inputs and structured outputs are published by tool discovery. Domain rejections have MCP isError set and include a stable error code. Use the current cart version for expected_version. A stable idempotency key scopes a cart write and its result to the authenticated owner and tool. Reusing a key with different input returns IDEMPOTENCY_CONFLICT. Use view_cart for the current snapshot after a replay.

For non-loopback access, set TWIGGY_MCP_ALLOWED_HOSTS to the exact allowed Host values (comma-separated, with port where applicable). Browser-origin requests are rejected in this server-to-server configuration. The public HTTPS transport was tested through a temporary Cloudflare ingress. See the qualification evidence below.

### Checkout and fulfillment

Call preview_order with the current expected_version and show the returned items, amount, ETA and destination to the user. After the user approves the displayed quote, submit its confirmation_id to place_order. The five-minute quote becomes stale if the cart, delivery details or relevant catalog data change. Above ₹2,000, place_order first returns second_approval_required with a separate challenge_id and the original expiry. Show the amount again and submit both IDs after the second user approval. External clients are responsible for collecting these approvals. Keep confirmation IDs, challenge IDs and private destinations out of logs and transcripts.

For a budget rejection with pending_request_id, show the proposed total and get explicit budget consent. Call approve_cart_budget with the pending ID, expected_version and new_ceiling. Use new_request_ceiling only with separate consent to revise a specific request cap. Retry the original item change using the new cart version and any revised cap. Then request a new order preview. Budget approval alone creates no order.

Retry a placement using the same confirmation and, where required, the same challenge. A successful replay returns the original receipt and a high-value first-stage retry after completion returns already_completed. Use track_order for current status. The simulator persists PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED. Its worker resumes due stages after a restart. cancel_order can stop a PLACED or ACCEPTED order and returns the original cancellation on repeat.

## Hosted qualification

The [Render Blueprint](render.yaml) declares a Docker web service and a separate PostgreSQL 17 database in Singapore. The database accepts connections from the private network. The Blueprint uses free plans and disables automatic deployments. Render's free service can spin down, and its free database expires after 30 days. [Blueprint reference](https://render.com/docs/blueprint-spec), [Free-tier limits](https://render.com/docs/free)

Apply the Blueprint in an authorized Render workspace connected to this repository. The service receives its private database connection string as DATABASE_URL and the assigned host through RENDER_EXTERNAL_HOSTNAME. Include any custom host in TWIGGY_MCP_ALLOWED_HOSTS. The container runs as an unprivileged user and only copies the two catalog fixtures. Its entry point takes a PostgreSQL lock, applies Alembic migrations, verifies or seeds the catalog, and starts Uvicorn after preparation succeeds. Render supplies PORT and uses /health to check database readiness. [Render environment variables](https://render.com/docs/environment-variables)

The same entry point can run on an approved self-hosted server behind HTTPS ingress. Set DATABASE_URL to an isolated simulation database, preserve /mcp and the Authorization header through the proxy, and use the PostgreSQL logging settings above. The entry point disables Uvicorn access logs. Verify the host's proxy and database logging with the same sanitized acceptance checks before using it for qualification.

~~~powershell
.\.venv\Scripts\python.exe -m backend.deploy
~~~

From a separate client process, run the verifier against the public HTTPS origin. It validates TLS and database readiness, creates two synthetic eval users, validates discovery and tool response schemas, tests the ₹2,058 two-approval flow, and cancels its simulated order. For redaction evidence, capture server logs into local files while the verifier runs. Pass one --server-log argument per file and append entries without rotating or replacing the files during the run. The verifier checks only the entries appended during the run and rejects empty or unchanged exports.

~~~powershell
.\.venv\Scripts\python.exe scripts/qualify_mcp.py https://your-qualification-host
~~~

### Public HTTPS evidence

The Render deployment is live at [twiggy-genie-h9c5.onrender.com](https://twiggy-genie-h9c5.onrender.com). Use [the exact MCP endpoint](https://twiggy-genie-h9c5.onrender.com/mcp) and obtain an eval bearer from POST /api/eval/token on the same origin. Render deployed commit 51aa0d7 from codex/render-qualification. Automatic deployments and Blueprint auto-sync are off.

The official MCP verifier passed against Render in **9.5 seconds** with SDK 1.26.0 and protocol 2025-11-25. It verified all eight required tools, cart and order isolation, both approvals for the ₹2,058 fixture order, receipt replay, tracking and cancellation. A review of 7 application log entries and 44 PostgreSQL log entries found no credential-like values or synthetic destinations. Render confirmed an empty database IP allowlist. The managed PostgreSQL log settings could not be queried through the external connector, so the privacy check covers the sampled logs.

A temporary Cloudflare Quick Tunnel exposed a loopback Uvicorn process backed by its own SCRAM-authenticated PostgreSQL 17.4 instance. The official MCP Python SDK v1.26.0 negotiated protocol 2025-11-25 over public HTTPS and passed the verifier in **4.7 seconds**. It checked all eight required tools, bearer and Origin rejection, tenant isolation, both approvals, receipt replay, tracking, and cancellation. Redaction passed in the sampled application, tunnel, and PostgreSQL logs. The temporary endpoint was shut down after verification. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)

Render's planner required the SQL database identifier `twiggy_genie` and provisioned it as `twiggy_genie_jcje` in the `twiggy-genie-db` instance. The service receives the generated database URL from the Blueprint. **55 regression tests passed** on disposable PostgreSQL. See [PLAN.md](docs/PLAN.md#milestone-5-qualification-evidence).

## Run tests

The app, migrations, and tests all read `DATABASE_URL` from the environment or the root `.env`. Point it at a disposable PostgreSQL database when running tests. If using Compose, create the database once with the configured role.

~~~powershell
docker compose exec postgres createdb -U postgres twiggy_test
$env:DATABASE_URL = 'postgresql+psycopg://postgres:replace-with-local-password@127.0.0.1:5433/twiggy_test'
.\.venv\Scripts\python.exe -m pytest -q
~~~

Replace the password placeholder with the URL-encoded password from `.env`. Adjust the role or port if you customized them. Tests create fresh unique schemas, apply Alembic migrations, and remove those schemas when finished. Missing database configuration appears as a pytest setup error. If you set `$env:DATABASE_URL` in PowerShell for the test run, that value takes precedence over `.env` in that session.

The acceptance suite verifies the original catalog field values and IDs, expected counts, city/menu distribution, closed restaurants, spice 0 and repeated names. It also covers rejected incomplete and incorrect fixtures, repeat/no-op seeding, observed PostgreSQL lock contention between two imports, direct invalid inserts and updates, database rollback, mutable availability, migration reversal, upgrading a seeded database, and the environment template placeholder.

## Native disposable verification (Windows)

The following is the alternative database setup used for milestones 1 and 2. It creates a dedicated local cluster in the ignored project temporary directory. Use this one-time initialization on a new directory. The instance listens only on local loopback at port 55437. The trust authentication setting is for this disposable test cluster only.

~~~powershell
$pgBin = 'C:/Program Files/PostgreSQL/17/bin'
New-Item -ItemType Directory -Force -Path .tmp | Out-Null
$pgDir = Join-Path (Get-Location) '.tmp/catalog-pg17'
$pgLog = Join-Path (Get-Location) '.tmp/catalog-pg17.log'
& "$pgBin/initdb.exe" -D $pgDir -U twiggy_test -A trust --encoding=UTF8 --locale=C
& "$pgBin/pg_ctl.exe" -D $pgDir -l $pgLog -o '-p 55437 -h 127.0.0.1 -c log_error_verbosity=terse -c log_parameter_max_length_on_error=0 -c log_min_error_statement=panic' -w start
& "$pgBin/createdb.exe" -h 127.0.0.1 -p 55437 -U twiggy_test twiggy_catalog_test
$env:DATABASE_URL = 'postgresql+psycopg://twiggy_test@127.0.0.1:55437/twiggy_catalog_test'
~~~

With this `DATABASE_URL` set, run the migration and seed commands if needed and run `.\.venv\Scripts\python.exe -m pytest -q`. When finished, stop the instance.

~~~powershell
& "$pgBin/pg_ctl.exe" -D $pgDir -m fast -w stop
~~~

## Verification

The original dataset README and source data are unchanged. The verified dependency installation in this workspace used an isolated virtual environment with previously installed pinned dependencies (python -m venv --system-site-packages .venv and .venv/Scripts/python.exe -m pip install --no-build-isolation -e '.[test]'). The following milestone 1 checks ran against PostgreSQL 17.4, Python 3.13.3, SQLAlchemy 2.0.51 and Alembic 1.14.1.

| Check | Result |
|---|---|
| Migration | Revisions 0001_catalog and 0002_catalog_constraints applied |
| First seed | Inserted 120 restaurants, 3,000 dishes |
| Repeat seed | Verified 120 restaurants, 3,000 dishes without writes |
| Schema check | No new upgrade operations detected |
| Test suite | 29 passed in 23.96s after simplifying the importer |
| Counts and IDs | Exact source records; 25 dishes per restaurant, 20 restaurants per city, 9 closed, 430 spice-zero dishes |
| Rollback and constraints | Passed malformed-input, incomplete/incorrect v1 rejection, direct insert/update rejection, FK and post-insert rollback tests |
| Repeated and concurrent imports | Passed, including observed lock contention and live availability preservation |
| Upgrade compatibility | Existing seeded revision 0001 catalog preserved when applying revision 0002 |
| Environment template | Verified password placeholder, matching URL settings and ignored local .env |
| Source integrity | All six SHA-256 hashes unchanged |
| Compose configuration | Validated; engine unavailable for container startup |

The independent review reproduced an incomplete catalog importing successfully with 119 restaurants and 2,975 dishes, as well as acceptance of incorrect IDs and invalid direct database writes. The added regression tests now verify that these operations fail without persisted changes and a subsequent complete v1 import succeeds. See [PLAN.md](docs/PLAN.md) for the complete handoff. Live original-intent evaluations belong to a later milestone.


### Milestone 2 verification

On disposable PostgreSQL 17.4, the database upgraded from the seeded catalog revision to 0003_identity. Alembic found no schema drift and a repeat seed verified the existing catalog. The full suite passed **42 tests**, including independent eval users, password and bearer lifecycle, all diet/city presets, profile ownership, concurrent revisions, and validation/log redaction. See [PLAN.md](docs/PLAN.md#milestone-2-verified-evidence).


### Milestone 3 verification

The official MCP Python SDK v1.26.0 client initialized over HTTP against a loopback Uvicorn server and discovered all four milestone 3 tool schemas. The tests verified D0005 at ₹286, rejection of peanut-bearing D0010, two-user cart isolation, discovery filters, profile changes, and concurrent idempotent adds. The full suite passed **47 tests** against disposable PostgreSQL 17.4. See [PLAN.md](docs/PLAN.md#milestone-3-verified-evidence).

To rerun just the real-client tests with DATABASE_URL pointed at disposable PostgreSQL:

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q test/test_mcp.py
~~~

### Milestone 4 verification

The official MCP SDK exercised all eight required tools and two extensions against Uvicorn over loopback HTTP. The full suite passed **54 tests** on disposable PostgreSQL 17.4. It covered stale and expired previews, the ₹2,000/₹2,001 boundary, a ₹2,058 order from the original catalog, concurrent placement, transactional rollback and fulfillment restart and cancellation. Alembic reported no schema drift after upgrading the seeded database. The source dataset was unchanged. See [PLAN.md](docs/PLAN.md#milestone-4-verified-evidence).

With DATABASE_URL pointed at a disposable PostgreSQL database, rerun the real-client checks with:

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q test/test_mcp.py test/test_checkout.py
~~~
