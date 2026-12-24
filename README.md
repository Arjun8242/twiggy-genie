# Twiggy Genie

Twiggy Genie is a simulated food-ordering service for authenticated external MCP clients and a first-party web chat. The current implementation includes the catalog foundation and authentication and profiles. See [implementation plan](docs/PLAN.md), [product requirements](docs/PRD.md), [architecture](ARCHITECTURE.md), [contracts](docs/CONTRACTS.md) and [evaluation plan](docs/EVALS.md).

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

GET /health reports process liveness. Set DATABASE_URL and migrate before starting the app. Ordering tools, remote MCP, the model and UI are planned for later milestones.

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

The independent review reproduced an incomplete catalog importing successfully with 119 restaurants and 2,975 dishes, as well as acceptance of incorrect IDs and invalid direct database writes. The added regression tests now verify that these operations fail without persisted changes and a subsequent complete v1 import succeeds. See [PLAN.md](docs/PLAN.md) for the complete handoff. Live MCP tests, ordering guardrails and original-intent evaluations belong to later milestones.


### Milestone 2 verification

On disposable PostgreSQL 17.4, the database upgraded from the seeded catalog revision to 0003_identity. Alembic found no schema drift and a repeat seed verified the existing catalog. The full suite passed **42 tests**, including independent eval users, password and bearer lifecycle, all diet/city presets, profile ownership, concurrent revisions, and validation/log redaction. See [PLAN.md](docs/PLAN.md#milestone-2-verified-evidence).
