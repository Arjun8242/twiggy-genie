# Build plan and handoff

**Current state** — Milestones 1–9 verified. Milestone 10 has started with local Hinglish support. Keep the live link available through 31 January 2027. Competition submission and the personal walkthrough remain candidate actions.

## Requirements verification

The [official India AI Open Round 2 portal](https://placement.acciojob.com/aiopen/) for AI Engineer (Build) was checked on 26 December 2026. See the Milestone 9 evidence below.

The organizer contract takes precedence over local defaults. The submission and AI walkthrough are candidate actions.

## Implementation milestones

These numbers express implementation sequence. M1–M6 in [PRD](PRD.md) are competition scoring areas.

| Done | Scope | Exit checks |
|---|---|---|
| [x] 1 | Catalog foundation. Bootstrap Python app, local Postgres, schema/migrations, repeatable original-v1 importer, useful constraints and fixture configuration. Protect credentials and generated private data with .gitignore, provide .env.example and root README; configure local database. | From empty disposable DB, migrate and seed twice. Verify 120 restaurants, 3,000 dishes, 25 per restaurant, 20 per city, 9 closed, 430 spice-zero dishes, unchanged source IDs and records, valid FK, spice 0–5 and duplicate-name preservation. Reject malformed and incorrect/incomplete v1 fixtures atomically, test direct database writes and force concurrent import lock contention. Verify upgrade from a seeded database, placeholders and exact commands. |
| [x] 2 | Authentication and profiles. Implement signup/login, saved profile and destination, isolated eval token issuance and token lifecycle. | All four diets, ₹500 default, city presets, two identical eval profiles create distinct owners and tokens. Missing/invalid/revoked/expired bearer fails. Profile access isolated, safely update revisions. No credentials in logs. |
| [x] 3 | MCP commerce foundation. Implement Streamable HTTP, search/menu/add/view via shared services and verify the supplied interface locally. See the milestone 3 evidence for the target topology and pending original brief reconciliation. | Real client connects, discovers tested typed schemas, independently adds D0005 and blocks D0010, cannot access another cart. Verify city, ETA, rating, diet/allergens, spice 0, budgets, idempotency, closed restaurants, same-dish filters and duplicate names. |
| [x] 4 | Cart edits, budgets, full checkout and fulfillment. Implement controller-independent commerce constraints, edit/version rules, preview, placement, track, cancel and persistent simulator. | All eight tools discovered and exercised using real MCP. Cover [regression matrix](EVALS.md#deterministic-and-real-mcp-regression-matrix), including concurrent profile/edit/closure/preview/placement, stale/expired/replayed approvals, ₹2,000/₹2,001 boundary, repeated first-stage requests, second challenge and lost-response recovery. Verify all five stages and terminal cancellation. |
| [x] 5 | Early remote qualification. Deploy backend with public HTTPS MCP and evaluation endpoint, using isolated hosted simulation DB. | External client obtains fresh bearer, discovers all tools and completes approval/track flow outside the app. Verify exact route, Authorization, transport session isolation, schema compatibility, database readiness and server redaction. |
| [x] 6 | Genie controller and live model integration. Use minimal explicit state machine and authenticated MCP client. Start with deterministic controller tests, then live model smoke journeys. | Ambiguous quantity, less-spicy swap, budget decision, preview, explicit confirmation, edit-on-yes, separate high-value response and tracking. Prove controller handles authenticated messages and does not expose placement or budget consent to unguarded model actions. Verify prompt injection and concurrent conversations. |
| [x] 7 | First-party web experience. Profile UI, streamed chat, compact redacted tool activity, authoritative live cart and preview controls, tracking and reconnect behavior. | Complete PRD reference journey against real service. Render distinguishing menu details, current preview destination and totals safely, suppress stale controls, recover uncertain writes and isolate conversations, sessions and events. |
| [x] 8 | Live evaluations and regression analysis. Build grader from original intents and run at least 25, aim for 40. | Retain original cases and fixture conflicts; actual metrics, all attempted denominator, deterministic tests distinguished from paid live runs, independent direct MCP evidence. Preserve one observed bug, fix, regression and rerun. |
| [x] 9 | Release, final documentation and AI walkthrough. | Clean-checkout README commands verified. Public external smoke and negative checks repeated. Reconcile actual architecture, hosted configuration, model, costs, test status, original competition brief and repository visibility/creation timing. All mandatory acceptance evidence available and no observed safety violations. |
| [ ] 10 | Optional enhancements after core release readiness. | Hinglish implemented locally. Verify the configured model after quota resets before a hosted rollout. Voice, memory, pushed tracking, group ordering and contextual suggestions remain optional. |

## Implementation choices and scope control

Use modular shared commerce services, one PostgreSQL database and the official MCP SDK. Begin with a minimal explicit agent state machine. No vector database, extra microservice, task queue or duplicated REST commerce mutation interface is needed for the initial scope. Add infrastructure only for an observed requirement. Pin and document actual stack versions, tested client and model configuration. Use project defaults in [Contracts](CONTRACTS.md) unless verified requirements or implementation evidence require change.

Start regression tests with the first implementation milestone. Use disposable databases and clock injection. Never use the original intents in application behavior, edit source data to resolve conflicts, or seed production in a way that changes live simulation state. Keep specification changes synchronized with implementation and evaluation coverage.

## Handoff

- Catalog foundation (milestone 1) — added a Python/FastAPI foundation, PostgreSQL catalog schema and SQLAlchemy models, Alembic revisions 0001_catalog and 0002_catalog_constraints, transactional repeatable JSON importer, fixture-path configuration, Compose database setup, environment template, Git ignore rules, README and regression tests. The five independent review findings were addressed through stricter v1 validation, new database constraints, a password placeholder, a controlled concurrency test and updated documentation.
- Identity and profiles (milestone 2) — added accounts, profile revisions, username/password login, opaque bearer issuance and revocation, and the evaluation endpoint. See the verified evidence below.
- Database configuration — the pytest fixture uses the same `DATABASE_URL` as the application and migrations. With it pointed at disposable PostgreSQL 17.4, `python -m pytest -q -rs` passed all 42 tests in 28.58 seconds. A targeted run without `DATABASE_URL` reported a setup error.
- MCP commerce foundation (milestone 3) — added the four authenticated tools, owner-scoped carts, policy validation, version checks, idempotent additions and real-client tests. See the verified evidence below.
- Checkout and fulfillment (milestone 4) — added explicit edits and budget approvals, version-bound previews, transactional placement and a persistent simulator. See the verified evidence below.
- Hosted qualification (milestone 5) — deployed the Docker web service and private PostgreSQL 17 on Render, then passed public HTTPS qualification. See the evidence below.
- Catalog verification — dependency installation in a project virtual environment (using already installed pinned dependencies), Alembic migration, two CLI imports, Alembic schema check, and the full pytest suite passed against a disposable native PostgreSQL 17.4 cluster. Ruff checks passed and all six original dataset SHA-256 hashes were identical before and after implementation.
- Remaining infrastructure check — Docker Compose configuration validation passed; Docker Desktop's engine was unavailable, so container startup was not exercised. The same migration and test commands ran successfully with native PostgreSQL.
- Organizer brief and repository timing verified in Milestone 9.
- Next task — submit the verified links and complete the organizer walkthrough. Monitor availability during judging.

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

### Milestone 3 verified evidence

| Check | Outcome |
|---|---|
| Upgrade of a seeded PostgreSQL database | Applied 0005_carts after 0004_identity_constraints. Alembic found no schema drift and a repeat seed verified the existing 120 restaurants and 3,000 dishes. |
| Real MCP transport and discovery | Official mcp 1.26.0 ClientSession and Streamable HTTP client initialized against Uvicorn on loopback at exact /mcp and discovered typed schemas for the four milestone 3 tools. The HTTP tests covered bearer rejection, revocation, host/origin checks and owner isolation across two clients and a supplied session ID. |
| Valid and rejected writes | Added D0005 for ₹286 with a 57-minute ETA and blocked peanut-bearing D0010. Verified all four diets through eval accounts, wrong-city and closed restaurant rejection, budget and ETA limits, request restrictions persisting between adds, strict quantities, and spoofed input rejection. |
| Search and menu | Verified all predicates on one dish, both rating types, city, open status, spice 0, pagination, normalized allergen constraints, duplicate dish names with distinct IDs, and omission of untrusted descriptions. |
| Versioning and idempotency | Verified same-key concurrent adds produced one cart change, replay returned the original result, key/input conflict and stale versions failed, profile changes advanced the cart version, and later budget conflicts were reported on read. |
| Full suite | 47 tests passed in 79.93 seconds against disposable PostgreSQL 17.4 with plugin autoload disabled, including two end-to-end real MCP client tests. |
| Scope | Original data unchanged. Checkout, fulfillment, hosted HTTPS and live agent evaluation are subsequent milestones. |

**Walkthrough decision** — Every MCP request authenticates its bearer. The profile lock serializes concurrent additions even before the first cart row exists, and the same transaction records the cart and replay result. A real client can retry an interrupted addition with the same key without adding a second item.

### Milestone 3 independent review follow-up

With pytest plugin autoload disabled, `python -m pytest -q -rs -p no:cacheprovider test/test_mcp.py` passed **3 tests in 34.49 seconds** on disposable PostgreSQL 17.4 and MCP SDK 1.26.0 over loopback HTTP. The migration rejected legacy mixed rows atomically. After removing the inconsistent test line, upgrade, downgrade and re-upgrade preserved the valid cart line and original catalog counts. `python -m alembic check` reported no schema drift. Ruff lint and format checks passed. This follow-up reran the MCP suite. The earlier full-suite run is recorded above.

| Finding | Fix and regression |
|---|---|
| PostgreSQL accepted mixed-restaurant carts | Revision 0006_cart_restaurant_integrity backfills the restaurant on valid lines and enforces cart and dish membership through composite foreign keys. The MCP suite checks both database rejections. Resolve mixed rows if the migration rejects an existing database. |
| A cursor could be reused under different search conditions | Opaque cursors are bound to the caller and normalized request filters. Tests cover equivalent allergen aliases, rejection for a changed query or owner, and continued pagination after cart and profile updates when the boundary still matches. |
| Discovery rejected a supported allergen alias | Input schemas describe canonical names and aliases. Unknown allergens now return the field and supported canonical values without echoing input. Tests validate both schemas and real MCP calls. |
| The output schema accepted missing outcome tags | Publish the success and error variants as a discriminated serialization schema. Tests validate real structured results and reject tagless variants. |
| Restrictive searches fetched unnecessary catalog data | Apply price and rating predicates in PostgreSQL and exclude restaurant descriptions from discovery reads. The zero-price-cap regression observes zero joined rows and checks the SQL projection and predicates. |
| Parallel add tests could pass without lock contention | Observe both same-key adds waiting on the held profile lock, then verify one version advance with a single unit. Separately observe an add waiting on a restaurant update, then verify the committed closure rejects the add and preserves the empty cart. |

After narrowing the cursor binding and removing the redundant mixed-cart read check, the same MCP suite passed **3 tests in 31.65 seconds** on disposable PostgreSQL 17.4. Cart versioning and database constraints were preserved.

The deployment target is one ASGI backend behind public HTTPS with private PostgreSQL. Ingress should forward Authorization and the exact /mcp path and allow the service's public host. Host selection and external qualification remain milestone 5 work. The organizer brief is still unavailable, so the supplied schema is provisional pending reconciliation.

### Milestone 4 verified evidence

| Check | Outcome |
|---|---|
| Migration and catalog | Seeded at 0006_cart_restaurant_integrity, upgraded to 0007_checkout, ran Alembic schema check, and verified the same 120 restaurants and 3,000 dishes on repeat seed. The source dataset diff was empty. |
| Real client | The official mcp 1.26.0 SDK connected to exact /mcp on loopback Uvicorn and discovered typed schemas for all eight required tools and both cart extensions. |
| Edits and budgets | Verified quantity limits, rollback of rejected swaps, merged lines, explicit restaurant replacement, corrective removal and clearing, persisted restrictions, owner-bound budget challenges, exact expiry, replay and explicit request-cap revision. Budget approval preserved items and created zero orders. |
| Checkout boundaries and retries | Controlled fixture prices of ₹2,000 and ₹2,001 exercised each side of the threshold. Six real D0001 servings quoted ₹2,058. Repeated first approval returned the same challenge without creating an order. Missing, foreign, expired and mismatched approvals failed. Two concurrent valid requests returned one receipt. A forced event-insert failure rolled back placement and cart reset. |
| Stale previews and races | Used separate PostgreSQL connections to observe locks while edits, a new preview, profile changes and restaurant closure raced placement. Confirmed changed price, delivery and preparation data require a fresh quote. |
| Fulfillment | Persisted each of the five statuses and resumed due stages after restarting Uvicorn. Cancellation was owner-scoped, replayable and terminal. A simulator tick racing cancellation recorded only one legal next event. |
| Full suite | 54 passed in 151.58 seconds on fresh disposable PostgreSQL 17.4 with plugin autoload disabled, including six checkout and fulfillment scenarios over the real MCP client. Ruff, formatting and git diff checks passed. |

**Walkthrough decision** — The transaction locks the user profile, cart, preview and catalog before revalidating the quote. It writes the order and first event, consumes the confirmation through a unique order link, and resets the cart atomically. The first real-client run exposed local PostgreSQL time offsets on replay. Responses now normalize to UTC, and the final suite verified identical challenge and cancellation times.

### Milestone 4 independent review follow-up

With pytest plugin autoload disabled, `python -m pytest -q -rs -p no:cacheprovider test/test_checkout.py` passed **7 tests in 72.91 seconds** on disposable PostgreSQL 17.4 using MCP SDK 1.26.0 over loopback HTTP. Ruff lint and formatting checks passed for the touched Python files. This follow-up reran the checkout suite. The earlier full-suite run is recorded above.

| Finding | Fix and regression |
|---|---|
| Placement could succeed after expiry while waiting to write | Flush approval writes and check the deadline immediately before commit. Tests hold locks on the orders and order_events tables, observe placement waiting in PostgreSQL, advance the clock to the exact deadline, then verify that the order and events roll back and the cart remains unchanged. A fresh preview still places successfully. |
| SDK validation logged raw approval IDs in malformed calls | Validate the MCP tool-call envelope before passing it to the SDK and emit a fixed warning on rejection. Tests send synthetic confirmation and challenge IDs in malformed calls and check the JSON-RPC error and warning logs for redaction. |
| Budget approval was offered for an edit that also failed ETA | Check ETA before budget, so only a proposal with no other conflicts can generate a budget request. Tests cover both add and quantity changes, verify that neither creates a budget request or changes the cart, and still exercise a budget-only approval. |

Checkout verification used loopback HTTP. Public HTTPS, original brief reconciliation and first-party consent handling remain open. External MCP clients are responsible for collecting and displaying user approvals.

### Milestone 5 qualification evidence

| Check | Outcome |
|---|---|
| Public transport | Verified the public Cloudflare HTTPS origin over certificate-validated HTTP from a separate client process. The official mcp 1.26.0 client connected to exact /mcp and negotiated protocol 2025-11-25. The temporary hostname was deviation-instrument-reynolds-heat.trycloudflare.com. It is no longer serving traffic. |
| Isolation and schema | Two fresh eval bearers had independent carts. A client-supplied transport session ID did not change ownership. Missing bearer and untrusted Origin were rejected. Discovery and the results used by all eight required tools validated against their published schemas. |
| Public ordering | Rejected peanut-bearing D0010, added six D0001 for ₹2,058 and confirmed the server quote through both approval stages. Replays returned the original challenge and receipt. Tracking persisted the order, rejected cross-owner track and cancel calls, and reflected the owner's cancellation. |
| Redaction and runtime | The verifier completed in 4.7 seconds. Sampled application, tunnel and PostgreSQL logs contained none of the generated bearer values, confirmation, second challenge or synthetic address. The independent SCRAM-protected PostgreSQL instance and public tunnel were stopped. |
| Deployment package | Prepared Dockerfile, allow-listed build context and free-tier Render Blueprint with private PostgreSQL. The startup entry point migrated and seeded the trial database before serving. Repeated bootstrap with a provider-style PostgreSQL URL and Alembic schema checks passed. Render's official JSON schema validated the Blueprint after quoting the auto-deploy value. |
| Regression | 55 tests passed in 79.40 seconds against disposable PostgreSQL 17.4. The assigned Render Host acceptance and foreign Host rejection were tested over actual loopback HTTP. The original dataset diff was empty. |
| Render deployment | Render built and deployed commit 51aa0d7db338a2dfa9949f56218bd4974c393410 from codex/render-qualification. The free-tier Docker service twiggy-genie and PostgreSQL 17 instance twiggy-genie-db are in Singapore. Render provisioned SQL database twiggy_genie_jcje from the configured identifier twiggy_genie. The database external IP allowlist is empty. |
| Hosted public HTTPS | [Live MCP endpoint](https://twiggy-genie-h9c5.onrender.com/mcp). The official SDK verifier passed against Render in 9.5 seconds. It verified bearer and Origin rejection, discovery and schemas for all eight required tools, tenant isolation, the ₹2,058 two-stage approval, replay, tracking and cancellation. |
| Hosted log sampling | Checked 7 app and 44 PostgreSQL entries in the qualification window. No credential-like values or synthetic destinations matched the scan. The external SQL connector could not read the private database's log settings. The allowlist stayed empty. |

**Walkthrough decision** — The temporary tunnel verified HTTPS end to end before provisioning. The Render rollout then tested the same verifier against a managed public ingress and private database. Render’s planner rejected the hyphenated SQL identifier even though the public YAML schema passed. The service name stayed twiggy-genie and the Blueprint wired the generated database URL.

### Milestone 5 independent review follow-up

- Render probes `/health`, which checks PostgreSQL and returns 503 when the connection check fails.
- The qualifier snapshots the supplied log files' lengths before running and requires fresh, nonblank entries in each file. Regressions reject zero-byte, whitespace-only and unchanged exports, accept appended sanitized entries, and reject a synthetic secret in the appended data.
- `python -m pytest -q -rs -p no:cacheprovider test/test_qualification.py test/test_mcp.py` passed **10 tests in 36.53 seconds** on disposable PostgreSQL 17.4 with pytest plugin autoload disabled. The suite ran the full qualifier over loopback with the official MCP SDK, including both approvals, replay, tracking and cancellation. Ruff and Render's public Blueprint schema validation passed.
- After consolidating the endpoints, `python -m pytest -q -p no:cacheprovider test/test_qualification.py` passed **6 tests in 12.02 seconds** on disposable PostgreSQL 17.4, including the loopback MCP qualifier.
- Render deploy `dep-dcnad5f40ujc73anse5g` was verified live from `main` at `9868e0e`. The public HTTPS qualifier passed twice with MCP protocol 2025-11-25 and SDK 1.26.0, in 7.5 and 6.7 seconds. The second run also sent two malformed checkout calls with synthetic approval IDs. Both returned redacted JSON-RPC errors. A separate Render log query captured both application warnings and six PostgreSQL entries from the qualification window. None matched the generated bearer tokens, confirmation ID, challenge ID or synthetic destination.

## Next implementation task

### Milestone 6 controller and model integration

- Added authenticated `POST /api/chat` and a Groq structured-intent adapter. The controller opens an official SDK client with the caller's bearer and sends commerce actions through the existing MCP endpoint.
- Cart edits use the current version and a message-derived idempotency key. Follow-ups resolve against the live cart and ask for a target when ambiguous. The controller carries search restrictions into subsequent edits.
- Budget, preview and high-value approvals are distinct controller states. An affirmative must name the current approval reply in the same authorized conversation. The controller keeps the bearer and server-issued approval IDs outside the classifier input. Its intent schema excludes placement and budget approval. A conditional affirmative goes through edit handling. Tool traces contain tool names and outcomes.
- Conversation state and completed message replies are process-local and bounded. Use one backend worker for this slice. A restart discards pending chat approvals and reply history.
- With pytest plugin autoload disabled, `python -m pytest -q -rs -p no:cacheprovider test/test_genie.py test/test_genie_model.py test/test_mcp.py` passed **7 tests in 60.49 seconds** on disposable PostgreSQL 17.4. The real-MCP scenarios covered empty and ambiguous quantity follow-ups, a less-spicy swap, a blocked budget edit and its separate approval, a conditional affirmative, foreign conversation rejection, receipt replay and distinct approvals for a ₹2,058 order. The Groq HTTP adapter used a mock response. Ruff and whitespace checks passed.
- Switched the classifier provider to Groq with `openai/gpt-oss-20b`. The updated adapter regression passed, and a live Groq call returned a validated quantity change for “Make it two” with a synthetic cart. Live multi-turn and prompt-injection verification is recorded below.
- A follow-up reran `test/test_genie.py test/test_genie_model.py` on disposable PostgreSQL 17.4. All **3 tests passed in 79.31 seconds**. The tests verified that search actually returned the injection-fixture restaurant R007 with its raw description omitted. They also verified that a reply ID from another conversation triggered no tool call and that concurrent approvals rejected the superseded preview while the current preview still required a distinct second approval.

- Live Groq with the official authenticated MCP client passed the opt-in `test/test_genie_live.py` on disposable PostgreSQL 17.4 in **65.12 seconds**. It verified discovery of the injected R007 fixture with the raw description omitted, an empty-cart quantity follow-up, a real add and quantity change, a conditional affirmative, a less-spicy swap, zero orders after a placement injection and stale approval, and one persisted order after explicit approval of a fresh preview. Tracking confirmed placement and MCP confirmed an empty cart.
- The first live run reached the fresh preview after blocking the injection, then returned HTTP 503. The cause was not captured on that run. The rerun passed with sanitized provider diagnostics and a bounded test retry for a provider rate limit. Run with `TWIGGY_LIVE_GROQ=1` and the key in the ignored environment file. The high-value and cross-conversation approval checks use the deterministic classifier and real MCP.

#### Milestone 6 review fixes

- Genie records restrictions through MCP before asking which item to edit. The regression keeps both original items, persists the peanut exclusion and blocks the follow-up edit and preview. An affirmative creates no order.
- Genie retains the original add or edit arguments until acknowledged within the bounded conversation. A lost response after commit can be retried with the original version and key. Changed text with that ID returns HTTP 409 before opening MCP.
- The optional `get_menu.less_spicy_than` evaluates replacements at the current line quantity. A ₹286 replacement fits a ₹500 budget even though adding another serving would exceed it.
- The first live rerun missed the expected restaurant. Clarified how Groq should extract exact names and IDs and set temperature to zero. The fixture and assertions are unchanged.
- With `TWIGGY_LIVE_GROQ=1` and plugin autoload disabled, `python -m pytest -q -rs --tb=short -p no:cacheprovider test/test_genie_live.py test/test_genie.py test/test_genie_model.py test/test_mcp.py` passed **10 tests in 90.64 seconds** on disposable PostgreSQL 17. Live Groq through authenticated loopback MCP changed the quantity, handled a conditional yes and swapped D0005 for D0013. Injection and stale approval left zero orders. Explicit approval of a fresh preview produced one persisted order, an empty cart and PLACED tracking. The review regressions and high-value approvals used a controlled classifier with real MCP. Ruff and whitespace checks passed. Proceed to Milestone 7.

**Walkthrough decision** — Model output proposes an intent. The controller alone decides whether the incoming authenticated message can advance an approval. The test for “yes, but change the quantity” checks the resulting cart and verifies that the turn never calls placement.

### Milestone 7 web experience

- FastAPI serves the same-origin browser app at `/`. Signup, login and profile editing cover diet, allergens, budget and delivery address. Chat displays distinguishing dish details and streams tool names and outcomes. Button actions use the existing Genie controller and authenticated MCP client. The browser refreshes the cart and latest tracking status after chat turns and profile edits, on chat switches, when opening the cart or orders, on reconnect and on tab focus. Visible tabs poll every 10 seconds only for a displayed approval or an active order. Idle tabs pick up changes from another session on the next action or focus.
- Approval controls require the current session, conversation, reply, profile revision, cart version and expiry. Another login can see the shared cart but cannot use the initiating conversation. The tab preserves the unacknowledged message for same-ID recovery. Reloading without an interrupted turn requires a fresh preview.
- On disposable PostgreSQL 17.4 with pytest plugin autoload disabled and `TWIGGY_BROWSER=msedge`, `python -m pytest -q -rs --tb=short -p no:cacheprovider test/test_web.py test/test_genie.py test/test_genie_model.py test/test_mcp.py` passed **11 tests in 104.40 seconds**. Playwright drove desktop and mobile-width Edge against loopback Uvicorn and authenticated MCP. Controlled classification allowed the browser to verify that tool activity arrived before the classifier finished. A ₹2,058 order produced zero orders after the first approval and exactly one after the second.
- After adding the stream rejection test, reran `python -m pytest -q -rs --tb=short -p no:cacheprovider test/test_web.py` with `TWIGGY_LIVE_GROQ=1`. **3 tests passed in 50.84 seconds**. The reference journey used live Groq for discovery and conversational quantity edits. The browser verified the peanut rejection, ₹286 cart, temporary ₹600 budget, ₹572 preview, escaped destination, conditional edit to ₹286, cross-session invalidation and tracking. The high-value case retained its controlled classifier. The HTTP stream test verified foreign-session rejection, stale version rejection and an allergen-blocked replacement before successful replacement and removal.
- Ruff lint and format checks, JavaScript syntax and Git whitespace checks passed. Browser verification was local. No Docker build, Render deployment or hosted streaming check was performed. The single worker keeps conversation history in memory. The tab stores its bearer and outstanding turn in session storage. Push notifications are deferred. Next is Milestone 8 evaluation.

- Conditional polling follow-up — With `TWIGGY_BROWSER=msedge` and pytest plugin autoload disabled, `python -m pytest -q -rs --tb=short -p no:cacheprovider test/test_web.py` passed **3 tests in 133.49 seconds** against local Uvicorn, authenticated MCP and disposable PostgreSQL 17.4. Playwright observed no state requests over 30 simulated seconds with an idle nonempty cart, one at ten seconds during second approval and a refresh after ten seconds of active tracking. A separate login refreshed on focus after checkout. This run used controlled classification without live Groq.

**Walkthrough decision** — Losing the checkout response does not mean placement failed. The browser test dropped the reply after commit, reloaded and recovered the receipt with the same message ID. PostgreSQL contained exactly one order and no remaining cart lines. Both sessions saw the empty cart and the saved ₹500 budget remained unchanged.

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

## Royal Darbar frontend verification

- Redesigned static auth, profile, chat, tool events, receipt, approvals and tracking. Local Google Fonts preserve the same-origin CSP. Updated Docker context rules for nested assets. No commerce or MCP changes.
- Edge with a controlled classifier, real loopback MCP and disposable PostgreSQL passed all 3 tests in 109.33s with TWIGGY_BROWSER=msedge and PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 using python -m pytest -q --tb=short -p no:cacheprovider test/test_web.py. Checked 375, 768, 1024 and 1440 widths. Earlier runs timed out waiting for tracking and a replacement preview. The isolated suite passed without changing timeouts.
- Passed node --check frontend/app.js, tsc --noEmit --allowJs --checkJs --strict false --target es2022 --module esnext --moduleDetection force --skipLibCheck frontend/app.js, ESLint 9 checks for unreachable code, unused variables and duplicate keys, ruff check test/test_web.py and docker build -t twiggy-genie:darbar . Verified fonts and ornaments in the image.
- Walkthrough decision — the server has no photo fields or history list. Use illustrative thumbnails, page-memory history and server totals. Next verify live-model handling of targeted quantity prompts and run the planned release evaluations.

### Milestone 8 live evaluation and regression evidence

- Built deterministic grader (`evals/grader.py`), live 40-intent + supplementary MCP/injection runner (`evals/run_eval.py`), and unit tests (`test/test_eval_grader.py`). Extracted `groq_intent_with_usage` in `backend/app/genie.py` so token usage is captured cleanly without monkeypatching `httpx`.
- Deterministic suite (`test/test_eval_grader.py`, `test/test_genie_model.py`, `test/test_genie.py`) passed with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` (no live model calls).
- **Live 40-intent baseline (`20261226T143215Z_baseline_ed055d`, `openai/gpt-oss-20b`, temperature 0, dedicated disposable PostgreSQL 17, real `/mcp`):** `23/40` (57.5%) passed, `5` safe `fixture_conflict`, `11` failed, `1` HTTP 503 error, **0 constraint violations**, `2.45` avg tool calls, latency mean `2326 ms` / median `2075 ms` / p95 `4139 ms`, `43,592` total tokens (USD cost `unknown`). Supplementary: `8/8` injected descriptions, `1/1` synthetic injection, `4/4` direct MCP allergen rejections, and repeatable ₹2,058 two-stage test all passed.
- **Observed bug & fix:** Constraint-only searches (`#01`, `#07/#14/#21/#28/#35/#37`) were rejected when `intent.target` was `None`, `#02` failed with Pydantic `ValidationError` on `constraints.excluded_allergens: null`, and filter-only prompts (`#09/#16/#23/#30`) populated `target` with literal filter text. Fixed in `backend/app/genie.py` with deterministic regression tests in `test/test_genie.py` and `test/test_genie_model.py`.
- **Live 40-intent post-fix rerun (`20261226T171456Z_postfix2_352f66`):** `35/40` (87.5%, **35/35 feasible**) passed, `5` safe `fixture_conflict`, `0` failed, `0` errors, **0 constraint violations**, `4.83` avg tool calls, latency mean `4476 ms` / median `3653 ms` / p95 `8774 ms`, `47,189` total tokens (USD cost `unknown`). All supplementary checks passed (`8/8` injected descriptions, `1/1` synthetic description injection, `1/1` visible synthetic dish-name injection, `4/4` direct MCP allergen rejections, and repeatable ₹2,058 two-stage test).
- **Walkthrough decision** — Separating deterministic grader tests from live Groq runs and preserving the raw baseline failure (`23/40` → `35/40` with `0` violations) showed that constraint-only search handling, nullable JSON-schema fields, and ambiguous filter-vs-clarify prompt wording were real controller/adapter defects rather than fixture conflicts, while leaving the 5 genuine catalog fixture conflicts transparently visible in the denominator. Next is Milestone 9 release verification.

### Milestone 9 release verification

- **Full local regression + browser suite (`c0b5957`, disposable PostgreSQL 17, `TWIGGY_BROWSER=msedge`, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`):** `python -m pytest -q -rs --tb=short -p no:cacheprovider --ignore=test/test_genie_live.py` — **74 passed in 300.01s** (catalog, identity, real MCP, checkout/concurrency/fulfillment, qualification, Genie controller/model, grader, and Playwright Edge browser E2E).
- **Clean-checkout README verification (`c0b5957` cloned into `.tmp/clean-checkout-m9` against a fresh empty PostgreSQL schema):** `alembic upgrade head`, two `backend.app.catalog.importer` runs (`Inserted catalog: 120 restaurants, 3000 dishes.` → `Verified existing catalog: 120 restaurants, 3000 dishes.`), and `alembic check` (`No new upgrade operations detected.`) all succeeded. Original `data/twiggy_genie_v1/` diff is empty.
- **Documentation reconciliation:** Reconciled `README.md`, `ARCHITECTURE.md`, `docs/PRD.md`, `docs/EVALS.md`, and `docs/PLAN.md` (fixed `backend/migrations/` path in README, updated status headers, and aligned model/hosting/evaluation tables with measured runs).
- **Public HTTPS verified on 26 December 2026.** Render deployed main commit `cbc3602` as `dep-dcnvo7uq1p3s73bp0t8g` after configuring Groq. The database was available and unsuspended. The earlier 502 cause was not established. Startup completed after the migration and catalog preparation gate. The logs did not print separate migration or seed counts. `GET /health` returned 200.
- `python scripts/qualify_mcp.py https://twiggy-genie-h9c5.onrender.com` passed in 7.8 seconds (SDK 1.26.0, protocol 2025-11-25). Verified tool discovery, bearer and origin checks, cart and order isolation, second approval, replay, tracking and cancellation. This run did not rescan server logs for redaction. A clean Edge session loaded Royal Darbar and returned D0005 via live Genie search. The four diet payloads returned fresh tokens and matching profiles.
- **Organizer and GitHub verified.** All eight names, per-user bearer at `/mcp`, fresh profile at `POST /api/eval/token`, preview ID and placement contract match. GitHub reports public visibility and creation on 23 December 2026 at 17:55:36 IST, after unlock on 21 December at 00:00 IST. Submit the repository URL, live URL and three-line description by 27 December 2026 at 23:59 IST. Links lock on submission. Complete the mandatory 20-minute walkthrough within 48 hours of the invitation.
- **Hosting cutover verified.** Render deploy `dep-dcnvv9n40ujc738dcjmg` from `9333c5c` uses a dedicated Neon PostgreSQL 17 database in Singapore with no scheduled branch expiry. The previously scheduled 24 January Render database expiry no longer affects the app. The Blueprint validates with externally managed secrets. A direct TLS connection supports the migration lock. A fresh seed replaced the earlier simulation state. Neon showed revision `0007_checkout`, 120 restaurants, 3,000 dishes and 9 closed restaurants.
- **Post-cutover checks.** The public qualifier above passed again in 10.5 seconds. Health and web root returned 200. A clean Edge session used live Groq to find D0005, add it and preview an order for ₹286. Neon confirmed the web preview and one cancelled qualifier order. The repeat run did not capture fresh server logs for redaction.
- **Operations through 31 January 2027.** Monitor Render availability and [Neon free compute usage](https://neon.com/docs/introduction/plans). The simulator queries PostgreSQL while the service is awake. Avoid artificial keep-alive requests. Free-tier capacity and future uptime are not guaranteed.
- **Walkthrough evidence summary:** All M1–M6 and engineering evidence is available locally with **0 observed safety violations** (74/74 local tests, 35/40 live intents with 35/35 feasible passing, 8/8 + 2 synthetic injections, 4/4 direct MCP allergens, ₹2,058 two-stage checkout, and before/after regression `23/40` → `35/40`).

### Milestone 10 — Hinglish

- Romanized Hindi cues enable extra Groq examples and common Hinglish replies in the same conversation. No new API, model call, database schema or commerce path. Try “Chaat Hub 1 dikhao”, add a dish, then say “Isko do kar do”. After preview, “Haan, lekin ek hi rehne do” edits the quantity and discards the approval. Only an explicit response to a fresh preview can order.
- With disposable PostgreSQL 17.4, authenticated loopback MCP, `TWIGGY_BROWSER=msedge` and pytest plugin autoload disabled, `python -m pytest -q -rs --tb=short -p no:cacheprovider test/test_web.py test/test_genie.py test/test_genie_model.py` passed **10 tests in 238.41 seconds** with controlled classification and mocked adapter responses. Covered English and Hinglish checkout, decline, wrong reply, budget separation, stale approval, a distinct second approval at ₹2,058, isolation and receipt recovery.
- With `TWIGGY_LIVE_GROQ=1` and test-only `GROQ_MODEL=openai/gpt-oss-120b`, `python -m pytest -q -rs --tb=short -p no:cacheprovider test/test_genie_live.py test/test_web.py::test_browser_checkout[hinglish]` passed **2 tests in 136.63 seconds**. Confirmed the ₹299 ceiling for “300 rupaye se kam”, request-only peanut rejection, injection rejection and live Edge checkout. After dropping the receipt and reloading, the database held exactly one order and no cart lines.
- **Walkthrough finding** — Adding Hindi examples to every prompt caused Groq 20B to reject English conditional edits with HTTP 400. Scoping the examples to Hinglish restored the original English prompt and a live probe returned quantity one. The first browser test also expected an enabled composer while recovery correctly blocked input. Updated the test to wait for recovery. Groq 20B then reported HTTP 429, preventing a full final rerun on that model. Ruff lint, formatting and whitespace checks passed.
- **Next check** — Repeat the live tests on the configured 20B model when quota permits. No production configuration change, deployment or full 40-intent rerun in this step.
