# Build plan and handoff

**Current state** — The catalog foundation and identity/profile features are implemented and verified against disposable PostgreSQL 17.4 on Python 3.13.3. The original dataset remains unchanged. Milestones 3–10 remain open, and the original organizer brief is still missing. No deployed MCP or live-agent evaluation is claimed.

## Requirements verification

The five-document pack distinguishes directly verified dataset requirements, requirements carried forward from the supplied competition specification, and proposed project defaults. Obtain the original organizer brief to verify the stated scoring, interface, required tools/arguments/results, authentication, human approval obligations, tracking/status semantics, streaming and bonus rules, public repository creation timing and hosting/evidence requirements.

This verification is pending. It can occur in parallel with independent catalog bootstrap using the dataset README. Finalize the public MCP schema and hosted judging interface only after reconciliation. If a conflict affects required functionality or consent, update all affected documents before implementing that behavior. Do not claim verified competition compatibility from the proposed interface alone.

## Implementation milestones

These numbers express implementation sequence. M1–M6 in [PRD](PRD.md) are competition scoring areas.

| Done | Scope | Exit checks |
|---|---|---|
| [x] 1 | Catalog foundation. Bootstrap Python app, local Postgres, schema/migrations, repeatable original-v1 importer, useful constraints and fixture configuration. Protect credentials and generated private data with .gitignore, provide .env.example and root README; configure local database. | From empty disposable DB, migrate and seed twice. Verify 120 restaurants, 3,000 dishes, 25 per restaurant, 20 per city, 9 closed, 430 spice-zero dishes, unchanged source IDs and records, valid FK, spice 0–5 and duplicate-name preservation. Reject malformed and incorrect/incomplete v1 fixtures atomically, test direct database writes and force concurrent import lock contention. Verify upgrade from a seeded database, placeholders and exact commands. |
| [x] 2 | Authentication and profiles. Implement signup/login, saved profile and destination, isolated eval token issuance and token lifecycle. | All four diets, ₹500 default, city presets, two identical eval profiles create distinct owners and tokens. Missing/invalid/revoked/expired bearer fails. Profile access isolated, safely update revisions. No credentials in logs. |
| [ ] 3 | MCP commerce foundation. Implement remote Streamable HTTP endpoint, search/menu/add/view via shared services. Verify original brief/interface and plan deployment target. | Real client connects, discovers tested typed schemas, independently adds D0005 and blocks D0010, cannot access another cart. Verify city, ETA, rating, diet/allergens, spice 0, budgets, idempotency, closed restaurants, same-dish filters and duplicate names. |
| [ ] 4 | Cart edits, budgets, full checkout and fulfillment. Implement controller-independent commerce constraints, edit/version rules, preview, placement, track, cancel and persistent simulator. | All eight tools discovered and exercised using real MCP. Cover [regression matrix](EVALS.md#deterministic-and-real-mcp-regression-matrix), including concurrent profile/edit/closure/preview/placement, stale/expired/replayed approvals, ₹2,000/₹2,001 boundary, repeated first-stage requests, second challenge and lost-response recovery. Verify all five stages and terminal cancellation. |
| [ ] 5 | Early remote qualification. Deploy backend with public HTTPS MCP and evaluation endpoint, using isolated hosted simulation DB. | External client obtains fresh bearer, discovers all tools and completes approval/track flow outside the app. Verify exact route, Authorization, transport session isolation, schema compatibility and server redaction. Capture evidence and hosting configuration. |
| [ ] 6 | Genie controller and live model integration. Use minimal explicit state machine and authenticated MCP client. Start with deterministic controller tests, then live model smoke journeys. | Ambiguous quantity, less-spicy swap, budget decision, preview, explicit confirmation, edit-on-yes, separate high-value response and tracking. Prove controller handles authenticated messages and does not expose placement or budget consent to unguarded model actions. Verify prompt injection and concurrent conversations. |
| [ ] 7 | First-party web experience. Profile UI, streamed chat, compact redacted tool activity, authoritative live cart and preview controls, tracking and reconnect behavior. | Complete PRD reference journey against real service. Render distinguishing menu details, current preview destination and totals safely, suppress stale controls, recover uncertain writes and isolate conversations, sessions and events. |
| [ ] 8 | Live evaluations and regression analysis. Build grader from original intents and run at least 25, aim for 40. | Retain original cases and fixture conflicts; actual metrics, all attempted denominator, deterministic tests distinguished from paid live runs, independent direct MCP evidence. Preserve one observed bug, fix, regression and rerun. |
| [ ] 9 | Release, final documentation and AI walkthrough. | Clean-checkout README commands verified. Public external smoke and negative checks repeated. Reconcile actual architecture, hosted configuration, model, costs, test status, original competition brief and repository visibility/creation timing. All mandatory acceptance evidence available and no observed safety violations. |
| [ ] 10 | Optional enhancements after core release readiness. | Prioritize Hinglish, then voice or preference memory and push updates subject to confirmed bonus rules. Shared carts and time/weather suggestions only if their scope and safety are addressed. Repeat guardrail and reconnect checks for new input pathways. |

## Implementation choices and scope control

Use modular shared commerce services, one PostgreSQL database and the official MCP SDK. Begin with a minimal explicit agent state machine. No vector database, extra microservice, task queue or duplicated REST commerce mutation interface is needed for the initial scope. Add infrastructure only for an observed requirement. Pin and document actual stack versions, tested client and model configuration. Use project defaults in [Contracts](CONTRACTS.md) unless verified requirements or implementation evidence require change.

Start regression tests with the first implementation milestone. Use disposable databases and clock injection. Never use the original intents in application behavior, edit source data to resolve conflicts, or seed production in a way that changes live simulation state. Keep specification changes synchronized with implementation and evaluation coverage.

## Handoff

- Catalog foundation (milestone 1) — added a Python/FastAPI foundation, PostgreSQL catalog schema and SQLAlchemy models, Alembic revisions 0001_catalog and 0002_catalog_constraints, transactional repeatable JSON importer, fixture-path configuration, Compose database setup, environment template, Git ignore rules, README and regression tests. The five independent review findings were addressed through stricter v1 validation, new database constraints, a password placeholder, a controlled concurrency test and updated documentation.
- Identity and profiles (milestone 2) — added accounts, profile revisions, username/password login, opaque bearer issuance and revocation, and the evaluation endpoint. See the verified evidence below.
- Database configuration — the pytest fixture uses the same `DATABASE_URL` as the application and migrations. With it pointed at disposable PostgreSQL 17.4, `python -m pytest -q -rs` passed all 42 tests in 28.58 seconds. A targeted run without `DATABASE_URL` reported a setup error.
- Catalog verification — dependency installation in a project virtual environment (using already installed pinned dependencies), Alembic migration, two CLI imports, Alembic schema check, and the full pytest suite passed against a disposable native PostgreSQL 17.4 cluster. Ruff checks passed and all six original dataset SHA-256 hashes were identical before and after implementation.
- Remaining infrastructure check — Docker Compose configuration validation passed; Docker Desktop's engine was unavailable, so container startup was not exercised. The same migration and test commands ran successfully with native PostgreSQL.
- Open authority check — organizer brief missing. Reconcile before final public MCP contract qualification.
- Next task — implementation milestone 3 (MCP commerce foundation), only when requested.

### Milestone 1 verified evidence

| Command or check | Actual outcome |
|---|---|
| python -m venv --system-site-packages .venv and .venv/Scripts/python.exe -m pip install --no-build-isolation -e '.[test]' | Succeeded; Alembic 1.14.1, SQLAlchemy 2.0.51, psycopg 3.3.8 and Python 3.13.3 used. |
| python -m alembic upgrade head (project environment, fresh disposable DB) | Applied revisions 0001_catalog and 0002_catalog_constraints. |
| python -m backend.app.catalog.importer (first run) | Inserted catalog: 120 restaurants, 3000 dishes. |
| python -m backend.app.catalog.importer (second run) | Verified existing catalog: 120 restaurants, 3000 dishes. |
| python -m alembic check | No new upgrade operations detected. |
| python -m pytest -q (disposable PostgreSQL configured, plugin autoload disabled) | 29 passed in 23.96 seconds after simplifying the importer. All PostgreSQL tests ran against isolated schemas in a fresh disposable database. |
| Counts and source fields | Exact original IDs and every catalog field compared; 25 dishes per restaurant, 20 restaurants per city, 9 closed, 430 spice-zero dishes and duplicate names preserved. |
| Negative and recovery paths | Rejected incomplete and wrong-ID v1 fixtures, incorrect city/menu distributions, closure/spice-zero count mismatches, malformed input and conflicting catalog. Verified empty state after rejection, subsequent successful import, direct invalid inserts/updates and FK/rollback paths. |
| Concurrency and migration | Observed a second real PostgreSQL import blocked by the first transaction, then exactly one insertion. Preserved seeded rows upgrading 0001 to 0002. Verified downgrade/upgrade and live availability preservation. |
| ruff check backend test | Passed after import sorting and formatting. |
| docker compose --env-file .env.example config --quiet | Passed; engine startup was unavailable. |
| Dataset and ignore verification | All 6 SHA-256 hashes unchanged; local database, virtual environment, .env and private evaluation paths ignored. Environment template password placeholder and connection settings verified. |

### Independent review follow-up

The initial review reran the existing 18 tests successfully in 95.09 seconds and then reproduced three gaps in disposable database schemas. A truncated fixture with 119 restaurants and 2,975 dishes seeded successfully, a full-size fixture with incorrect IDs seeded successfully, and direct database writes accepted invalid city/name/hours values and duplicate allergens. The review also identified an unsafe credential-like example, a concurrency test without guaranteed contention, and stale documentation.

| Finding | Correction and verified evidence |
|---|---|
| Incomplete or incorrect v1 catalog | Validate the expected ID sets, city/menu distribution, closure and spice-zero counts before opening the write transaction. Regression cases reject the modified fixtures and preserve empty tables. A complete v1 seed succeeds afterwards. All import entry points require the complete v1 catalog. |
| Database integrity | Revision 0002 adds checks for ID formats, supported cities, nonblank names/cuisines, opening hours and unique allergens. Real database inserts and updates fail with the expected constraint names and leave valid rows intact. A previously seeded 0001 database upgrades without losing records. |
| Credential-like template values | Replace the literal value with an explicit password placeholder and verify its consistency with the database URL. Local .env is ignored. |
| Uncontrolled concurrency coverage | Hold the first importer after acquiring PostgreSQL table locks and observe the second importer waiting through pg_locks and pg_blocking_pids before releasing the first. Both operations complete with exactly one insertion. |
| Documentation | Align configuration examples, catalog policies, current implementation status, test coverage and measured verification evidence. Docker Compose configuration validates. Container startup remains unverified because the Docker engine is unavailable. |

**Walkthrough decision** — The importer validates both JSON files before writes and then acquires table locks inside a single transaction. When the catalog already exists, it compares IDs and source fields (except mutable is_open) instead of updating rows. This provides repeatable seeds without resetting simulator availability. An intentionally rejected dish insertion verified the restaurant rows rolled back as well. Service evaluations for MCP and ordering remain pending their own milestones.

**Importer simplification** — The review fixes originally passed 30 tests in 34.66 seconds. The optional synthetic import mode and its dedicated test were subsequently removed so every importer call validates the complete v1 dataset. The remaining partial-fixture rejection and recovery tests continue to cover this invariant. The full suite, both CLI seed runs and Alembic schema check passed again.

### Milestone 2 verified evidence

| Check | Result |
|---|---|
| Upgrade of a seeded PostgreSQL database | Applied 0003_identity after 0002_catalog_constraints. Alembic detected no schema changes pending and a second seed verified the existing 120 restaurants and 3,000 dishes. |
| Full suite | python -m pytest -q ran against real disposable PostgreSQL with plugin autoload disabled. 42 tests passed in 52.87 seconds, including the catalog regressions and 13 identity cases. |
| Account and token lifecycle | Signup, case-insensitive login, duplicate/invalid signup, invalid login, missing/malformed/expired/revoked bearers, logout of one session and independent login sessions. Verified Argon2id hashes, opaque token digests, 24-hour expiry, malformed Unicode password rejection and credential redaction in captured logs and validation responses. |
| Evaluation profiles | Two identical eval requests produced different users and tokens. All four diets, all six city presets, omitted budget at ₹500 and explicit zero verified. Rejected invalid payloads without persisting accounts. Configured rate limit returned 429 without creating another user. |
| Owner-only profile updates | Verified authenticated ownership even with another user's ID in the request, complete custom addresses, city preset resets, normalized allergens, no-op patches and concurrent updates retaining both changes with monotonic revisions. |
| Local checks and scope | Ruff passed and git diff against the original dataset was empty. Remote MCP, checkout, live evaluation and Docker startup were outside this run. |

**Walkthrough decision** — An eval token carries no profile data. The persisted session resolves to one owner, and the server uses that owner to select and lock a profile. The concurrent PATCH regression demonstrates that separate updates preserve both changes and advance the revision twice. Those revisions give later checkout code an authoritative way to detect stale previews.

### Milestone 2 independent review follow-up

On disposable PostgreSQL 17.4 with plugin autoload disabled, `python -m pytest -q -rs -p no:cacheprovider test/test_identity.py` passed **16 tests in 22.68 seconds**. `python -m alembic check` reported no schema drift. Ruff lint and formatting checks passed for the changed identity files, and `docker compose --env-file .env.example config --quiet` passed. This follow-up reran the identity suite. The earlier full-suite evidence is recorded above.

| Finding | Fix and verification |
|---|---|
| PostgreSQL diagnostics exposed delivery labels on rejected writes | Return a generic 500 and log a fixed application event. Configure PostgreSQL to omit diagnostic row details, bound values and failing statement text. Forced signup and PATCH failures rolled back. The application captured no private inputs, and the PostgreSQL log recorded the constraint rejection without the synthetic address. |
| Issuance limits were shared across callers | Apply rolling limits per client address and per normalized login account alongside the route ceilings. Separate test clients verified that one client reaching its limit did not block the other, while case variants of the same account shared the login cooldown. Rejected attempts did not create users or tokens. |
| Database accepted noncanonical usernames and blank address labels | Revision 0004_identity_constraints enforces both invariants. Direct writes with an uppercase username or a Unicode whitespace-only label failed. A valid Kannada label round-tripped. An existing account, profile and bearer survived upgrade, downgrade and re-upgrade. |
| Bearer rejected multiple ASCII spaces | Accept one or more spaces and keep rejecting tabs and duplicate Authorization headers. |
| Validation errors were not actionable | Return allow-listed fields and codes, including supported allergy values for an unknown allergen. Request values and unknown field names remain redacted. |
| The concurrent PATCH test did not prove database contention | Hold the profile row on a separate PostgreSQL connection and observe both API writers waiting through the PostgreSQL lock graph. After release, both changes persist and revisions advance from 1 to 2 and 3. |

The limiter now checks all three limits in one pass. The 16 identity tests passed again on disposable PostgreSQL 17.4 in 9.24 seconds. A comparison with the previous implementation matched admission decisions and Retry-After values for 25,000 simulated requests.

Shared ingress rate limits, eval-account retention and proxy logging policy remain deployment work. Configure the PostgreSQL error-log settings in the README on separately managed instances. The original brief still needs reconciliation before the public MCP schema is finalized.

## Next implementation task

Read AGENTS.md and the revised documents. Implement milestone 3 only when requested. Reuse the shared bearer resolver for the remote MCP endpoint, then verify discovery, catalog tools and owner-isolated cart behavior with a real client. Keep checkout and fulfillment for milestone 4.

## Review process and evidence

For a review-only request, do not edit code or data. Review actual changes against the PRD, applicable contracts and exit checks. Report reproducible policy, concurrency or authorization failures and missing negative tests. State skipped or blocked checks.

Before each implementation session identify the milestone, acceptance tests and affected files. Afterward update this handoff with completed work, verified commands and outcomes, open issues and next step. Leave any unverified milestone open. Preserve an actual decision or observed failure for the AI walkthrough.

| Milestone | Evidence to retain | Walkthrough question |
|---|---|---|
| 1 | Repeat-import counts and malformed input rollback | Why does the importer preserve IDs and work twice? |
| 2 | Redacted fresh-user and token isolation results | How is each authenticated principal identified? |
| 3 | Real MCP discovery and opposite cart outcomes | Why does every direct write check safety? |
| 4 | Concurrency, replay and two-stage trace | How are stale approvals and duplicate orders prevented? |
| 5 | Hosted direct-client test | What did the external client verify? |
| 6 | Clarification and approval transcript | Where does the controller decide between asking and acting? |
| 7 | Live cart and reconnect evidence | How does the UI recover uncertain outcomes? |
| 8 | Actual failure, fix and evaluation results | What changed and how was it verified? |
| 9 | Clean setup and public release smoke test | Which competition evidence is verified? |
| 10 | Demo and updated safety results | How do new modalities preserve approvals? |

## Repository layout

Keep ARCHITECTURE.md at the root. Keep PRD.md, CONTRACTS.md, EVALS.md and PLAN.md under docs/. Retain AGENTS.md and create root README during bootstrap if missing. Keep the original v1 files at data/twiggy_genie_v1/ or configure an alternative source path. Protect tokens, environment files, private traces and credentials from Git. Do not claim repository creation or visibility evidence until verified against the organizer's requirements.
