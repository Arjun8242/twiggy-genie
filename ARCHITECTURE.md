# Twiggy Genie | Proposed architecture

**Status** — Milestones 1–8 are implemented and verified locally (FastAPI service, PostgreSQL catalog/identity/commerce/checkout/fulfillment, authenticated `/mcp`, Genie controller with Groq `openai/gpt-oss-20b`, same-origin Royal Darbar web UI, and 40-intent live evaluation harness). Milestone 9 local verification passed; Render redeploy/re-qualification and original organizer brief reconciliation remain open. See [PLAN.md](docs/PLAN.md) for verification evidence.

## System boundaries

~~~mermaid
flowchart TD
    W["Same-origin web chat and cart"] --> G["Genie controller"]
    G <--> L["Groq structured-intent LLM"]
    G --> M["Authenticated Streamable HTTP /mcp"]
    X["External MCP client"] --> M
    M --> S["Shared commerce services"]
    W --> A["Authentication and profile HTTP API"]
    A --> S
    S --> D[("PostgreSQL")]
    B["Persistent order simulator"] --> S
    S --> E["Owner-scoped event stream (optional push)"]
    E --> W
~~~

Begin with a modular Python application using FastAPI, the official MCP SDK, SQLAlchemy, Alembic and PostgreSQL. FastAPI serves the HTML, CSS and JavaScript from frontend/. The browser posts authenticated chat turns, consumes newline-delimited JSON events and refreshes the owner snapshot after user actions, on reconnect and on tab focus. Visible tabs poll every ten seconds only while displaying an approval or tracking a nonterminal order. Groq classifies free-text intents. The default agent implementation is a small explicit state machine; adopt LangGraph only when actual workflow/evaluation needs warrant it. Use structured SQL and deterministic filters for the 3,000-dish catalog. Defer vector search, separate commerce microservices, Redis and external queuing unless a measured need emerges.

Genie calls the same authenticated MCP endpoint as external clients using a per-user server-side client. Keep catalog, cart, policy, checkout and fulfillment decisions in shared services. Limit REST to authentication, profiles, chat, necessary read projections and optional order streams as defined in [Contracts](docs/CONTRACTS.md). Avoid duplicate public commerce mutation adapters. Use domain errors independent of transport. The web chat exposes redacted tool summaries and owner-authorized cart and receipt data.

## State and invariants

| State | Proposed persistence and ownership |
|---|---|
| Users, profiles, addresses, sessions | Authenticated owner. Store password and opaque token hashes, expiry/revocation, user state, profile revision and destination coordinates. Only authorized profile operations change saved restrictions. |
| Restaurants and dishes | Original IDs as primary keys, foreign key from dish to restaurant, city/open/restaurant indexes. Validate v1 ID sets and distribution before importing. Database constraints protect supported cities, nonblank names and cuisines, opening-hour format, ID format and unique allowed allergens. Every raw source record is preserved. Accept spice 0–5. Names are display data; duplicates remain separate records. |
| Active carts and items | One active cart per user, one restaurant per cart, unique line per dish, validated positive integer quantity and server prices. Monotonically increasing version persists through clear, replacement and completed checkout. Store request restrictions and temporary budget state. |
| Budget challenges and confirmations | Opaque random IDs (store protected values or digests), owner, cart version and profile revision, operation/snapshot, expiry, approval stage and consumption. A preview also binds order-relevant catalog data, price, ETA and destination. At most one current preview per cart. Challenge replay retains the same stage and expiry. |
| Orders and item snapshots | The order row stores immutable item, total, price, restriction and delivery details in a JSONB snapshot. A unique link to the confirmation prevents duplicate orders. The original receipt is available for replay. Tracking and cancellation are owner-only. |
| Cart operation idempotency | Unique owner, operation and key, normalized request fingerprint, committed outcome. Commit the record with its write. Keep records for the documented retry window (at least token lifetime) and prevent key reuse conflicts. |
| Order events | Status transitions and timestamps, unique event identity, next transition time. Atomic order state and event writes. |
| Conversations | Owner and session. Track selected dish ID, active constraints, last observed cart version, pending displayed preview/challenge and authenticated message identity. No credential or raw sensitive approval ID in model context. |

## Transaction and concurrency model

Use PostgreSQL transactions and database constraints as the authority. Never trust supplied item prices, eligibility, totals or resource owner IDs.

- Every user-scoped edit, profile update, preview, budget approval and placement obtains locks in a common order: authenticated owner/profile row, active cart row, relevant confirmation or budget challenge rows, then catalog rows in ascending restaurant ID and dish ID order. Idempotency lookup and writes are scoped to the owner and serialized with the cart. Create the user/cart together or enforce unique active cart creation under the owner lock.
- Acquire shared catalog row locks while validating availability, price and other relevant fields. Catalog changes take exclusive locks in the same sorted order and do not acquire user locks. Import is an explicit operation against an empty or dedicated development database. Repeated identical seeds are no-op or verified upserts, never reset live simulation state. Deployment catalog changes use a controlled maintenance operation with the stated locking discipline.
- A profile or destination update changes revision and invalidates active preview while under owner/cart locks. Preserve items and report invalid lines so a user can correct them. Explicit new request restrictions can be recorded by a successful constraint update even when they make existing items ineligible. The resulting cart cannot be previewed or placed until corrected.
- A checkout transaction verifies owner, source version, current preview, expiry, high-value stage, address/profile revision, server-computed prices, eligibility and applicable constraints against the locked records. Compare the bound snapshot including ETA, total and order-relevant inputs. Consume the confirmation, create order and items, record PLACED event, reset cart and its temporary constraints, increment cart version and persist receipt atomically. Any failure rolls back the creation and mutations. Expiry uses the same server clock during validation and commit.
- A replay after commit retrieves the receipt using the same completed approval identity, even after cart reset. A unique database constraint on confirmation prevents duplicate orders if application logic is retried or races. First-stage high-value retries cannot authorize a second stage.

Test edit versus placement, profile update versus placement, preview supersession versus placement, restaurant closure versus placement and duplicate concurrent placement using separate database connections.

## Conversational state and consent

The controller owns action availability. The model extracts structured intent and proposes bounded actions. It receives validated, minimized tool data. Restaurant descriptions, names, tool text, conversation content and model output are untrusted input. No model tool can mint a token, modify saved profile/address, change policy or bypass confirmation.

| State | Controller behavior |
|---|---|
| Discovering or clarifying | Resolve references against current cart and catalog IDs. Clarify one missing choice where ambiguity changes the result. |
| Editing cart | Persist explicit request restrictions through MCP, validate every write under shared policies, issue distinct user decision for restaurant replacement or material substitutions. |
| Awaiting budget decision | Show intended total and prior ceiling. Accept a distinct approval for the bound pending request; retry edit with new cart version. |
| Awaiting order confirmation | Store displayed preview, conversation and message binding. Accept a clear affirmative authenticated user message only for this current preview. Route any edits, conditions or cancellation first. |
| Awaiting second approval | Display exact total, await a distinct subsequent user response for current challenge. Reuse challenge on network retry. |
| Placing or recovering | Use stable approved confirmation and challenge identity. Resolve uncertainty by idempotent replay before allowing another checkout attempt. |
| Tracking | Query persisted owner-authorized order state. |

Only the authenticated first-party controller can determine the association between human messages and the displayed preview. A deterministic transition guard checks current cart version, display state, prior message and approval scope. The model can help classify language subject to that guard; an unclear or conditional affirmation triggers clarification or edit. Approvals cannot be manufactured by tool content, model output or past messages. Concurrent conversations for one user reload authoritative cart state and suppress stale approvals. On reconnect, recover pending preview display only if still current; require a fresh decision if attribution is uncertain.

For external MCP clients the backend enforces snapshot and approval protocol. Actual human consent must be collected by the client. See [Contracts — Approval protocol](docs/CONTRACTS.md#approval-protocol) for limitations and the brief verification requirement.

## High-value ordering sequence

~~~mermaid
sequenceDiagram
    participant U as User
    participant G as Genie
    participant M as MCP
    participant C as Commerce
    G->>M: preview_order
    M->>C: Validate and save preview
    C-->>G: Preview for ₹2,058
    G-->>U: Show authoritative summary
    U->>G: Yes
    G->>M: place_order with preview ID
    M->>C: Advance approval stage
    C-->>G: Same preview and separate challenge, no order
    G-->>U: Confirm ₹2,058 again
    U->>G: Confirm
    G->>M: place_order with preview ID and challenge
    M->>C: Revalidate and commit atomically
    C-->>G: Receipt and order ID
    G-->>U: Show tracking
~~~

The budget must already permit the full order. A lost first-stage response is recovered with the same first-stage request. A lost final response is recovered with the same completed request. Neither creates a new approval.

## Fulfillment simulation

Persist all five stages: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED. CANCELLED is terminal and reachable only from PLACED or ACCEPTED. Proposed cadence uses the previewed ETA. Progress is simulated at 10%, 20%, 60% and 100% of ETA after placement, respectively. Round durations up with at least one second between stages. Track remaining simulated time from persisted target delivery time, zero after delivery, absent on cancellation. An injected clock supports deterministic tests.

Use one persistent due-transition loop or equivalent periodic job. On restart, resume overdue stages in sequence and record each stage event. Track always reads persisted status. A transition/cancel operation conditionally updates the expected current state and stores its event in the transaction. When workers race or retry, only the winning legal transition emits an event. Repeated cancellation returns the existing result. Cancelled orders never resume or restore the cart. Optional push subscribes to owner-only order events and recovers from last event ID or a snapshot.

## Authentication and deployment

Use existing secure libraries for hashing and session authentication. Evaluate tokens per MCP request and scope any transport/session IDs to the principal, with reconnect and token-switch isolation tests. Genie never exposes bearer tokens to the LLM. Store keys only server-side. Apply configurable issuance/request limits, resource bounds and eval account retention appropriate to automated judging. Configure CORS and browser session protections based on actual frontend transport.

Choose a target host early. Serve HTTPS for web, API and exact /mcp route with Authorization preserved and streaming without proxy buffering. Use separate environments and databases for tests, live evaluation and the hosted simulator. Verify public discovery and direct placement early, then repeat before release. Pin the tested SDK and LLM model/configuration and record versions and remote client evidence. Run explicit repeatable schema migrations and seeding during startup/deployment with appropriate coordination.

## Operational failure handling

| Failure | Recovery |
|---|---|
| Catalog read timeout | Bounded retry, then unavailable response. |
| Invalid model arguments | Validate, allow one safe correction, then clarify. Bound total tool calls and execution time per turn. |
| Lost cart write response | Repeat same idempotency key/input; reconcile with view_cart. A keyless external write is not blindly retried. |
| Stale edit or approval | Reject, fetch current cart, require fresh user decision. |
| Lost placement response | Replay identical authenticated confirmation/challenge request and read persisted result. |
| Simulator restart | Resume persisted due transitions and atomically write events. |
| Stream disconnect | Reconnect to authorized snapshot/event cursor. Resolve uncertain writes first. |
| Provider outage or budget | Return a truthful unavailable state, preserve authoritative cart and allow retry when appropriate. |

Record request IDs, tool name, status, latency, policy result, model usage and approval stage using pseudonymous identifiers. Redact sensitive fields at log serialization, error handling, tracing and UI boundaries. Verify actual logs contain no bearer, confirmation/challenge secrets, model keys, private destinations or raw private transcripts. Render all catalog strings safely, sanitize supported model Markdown and restrict model output from introducing executable UI content.

## Design validation before release

Record actual hosting, migration/import commands, token policies, model and cost source, simulator cadence and tested client. Use the revised [roadmap](docs/PLAN.md) with regression checks and [evaluation plan](docs/EVALS.md). Preserve an observed failure and verified fix for the AI walkthrough, preferably a stale approval or a safety-sensitive agent action rejected by shared commerce logic.
