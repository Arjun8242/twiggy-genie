# Twiggy Genie

Twiggy Genie is a simulated food-ordering service for authenticated external MCP clients and a first-party web chat. The current implementation contains the milestone 1 catalog foundation. See [implementation plan](docs/PLAN.md), [product requirements](docs/PRD.md), [architecture](ARCHITECTURE.md), [contracts](docs/CONTRACTS.md) and [evaluation plan](docs/EVALS.md).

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

For controlled tests, Python callers can explicitly use `import_catalog(engine, fixture_dir, synthetic=True)` with a synthetic catalog in a disposable database. Record validation, foreign keys, database constraints and transactional behavior apply to this path as well. The CLI always validates the complete v1 catalog.

The restaurant and dish tables use original string IDs and a foreign key from each dish to its restaurant. The database constrains ID format, supported cities, nonblank names and cuisines, opening-hour format, price, preparation time, dietary classification, Jain compatibility, rating, coordinates, price band, spice range and the allergen vocabulary. Allergen arrays must contain unique allowed values. Prices are integer rupees; ratings/coordinates use double precision. Duplicate dish names remain separate rows, spice level 0 is valid, and descriptions are stored as literal data. Only JSON catalog files are imported; original CSV and intents files remain unchanged. Revision `0002_catalog_constraints` upgrades existing `0001_catalog` databases in place. If preexisting catalog rows violate the new constraints, the migration fails atomically so they can be investigated before retrying.

## Run the application

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
~~~

GET /health returns process liveness; it does not imply database readiness. Authentication, ordering APIs, MCP, model integration and UI are planned for subsequent milestones.

## Run tests

Use a disposable PostgreSQL database, separate from development or hosted state. If using Compose, create it once with the configured role.

~~~powershell
docker compose exec postgres createdb -U postgres twiggy_test
$env:TEST_DATABASE_URL = 'postgresql+psycopg://postgres:replace-with-local-password@127.0.0.1:5433/twiggy_test'
.\.venv\Scripts\python.exe -m pytest -q
~~~

Replace the password placeholder with the URL-encoded password from .env. Adjust the role or port in the commands if you customized them. Tests create fresh unique schemas, use Alembic migrations and remove only those schemas when finished. If TEST_DATABASE_URL is absent, PostgreSQL tests are skipped. For milestone acceptance, the database-backed tests must run.

The acceptance suite verifies the original catalog field values and IDs, expected counts, city/menu distribution, closed restaurants, spice 0 and repeated names. It also covers rejected incomplete and incorrect fixtures, explicitly selected synthetic fixtures, repeat/no-op seeding, observed PostgreSQL lock contention between two imports, direct invalid inserts and updates, database rollback, mutable availability, migration reversal, upgrading a seeded database, and the environment template placeholder.

## Native disposable verification (Windows)

The following is the alternative database setup used for milestone 1. It creates a dedicated local cluster in the ignored project temporary directory. Use this one-time initialization on a new directory. The instance listens only on local loopback at port 55437. The trust authentication setting is for this disposable test cluster only.

~~~powershell
$pgBin = 'C:/Program Files/PostgreSQL/17/bin'
New-Item -ItemType Directory -Force -Path .tmp | Out-Null
$pgDir = Join-Path (Get-Location) '.tmp/catalog-pg17'
$pgLog = Join-Path (Get-Location) '.tmp/catalog-pg17.log'
& "$pgBin/initdb.exe" -D $pgDir -U twiggy_test -A trust --encoding=UTF8 --locale=C
& "$pgBin/pg_ctl.exe" -D $pgDir -l $pgLog -o '-p 55437 -h 127.0.0.1' -w start
& "$pgBin/createdb.exe" -h 127.0.0.1 -p 55437 -U twiggy_test twiggy_catalog_test
$env:DATABASE_URL = 'postgresql+psycopg://twiggy_test@127.0.0.1:55437/twiggy_catalog_test'
$env:TEST_DATABASE_URL = $env:DATABASE_URL
~~~

Run the migration, two seed commands and tests from the preceding sections against this disposable database. When finished, stop the instance.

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
| Test suite | 30 passed in 34.66s after the Milestone 1 review fixes |
| Counts and IDs | Exact source records; 25 dishes per restaurant, 20 restaurants per city, 9 closed, 430 spice-zero dishes |
| Rollback and constraints | Passed malformed-input, incomplete/incorrect v1 rejection, direct insert/update rejection, FK and post-insert rollback tests |
| Repeated and concurrent imports | Passed, including observed lock contention, explicit synthetic fixtures and live availability preservation |
| Upgrade compatibility | Existing seeded revision 0001 catalog preserved when applying revision 0002 |
| Environment template | Verified password placeholder, matching URL settings and ignored local .env |
| Source integrity | All six SHA-256 hashes unchanged |
| Compose configuration | Validated; engine unavailable for container startup |

The independent review reproduced an incomplete catalog importing successfully with 119 restaurants and 2,975 dishes, as well as acceptance of incorrect IDs and invalid direct database writes. The added regression tests now verify that these operations fail without persisted changes and a subsequent complete v1 import succeeds. See [PLAN.md](docs/PLAN.md) for the complete handoff. Live MCP tests, ordering guardrails and original-intent evaluations belong to later milestones.
