# Interfaces and ordering rules

**Status** — Checked against the [official Round 2 brief](https://placement.acciojob.com/aiopen/) on 26 December 2026. The profile payload, token envelope, per-user bearer, Streamable HTTP endpoint, eight tool names and confirmation flow match. Additional fields and supplementary tools are project choices.

## Hinglish chat

Genie accepts Romanized Hindi mixed with English through the existing chat endpoint. Free-text requests use the same structured intent schema and authenticated MCP tools. Common responses switch to Hinglish for the conversation when Hindi cue words appear. Tool data, labels and service errors retain their original language.

Standalone `haan` and `haan ji` follow the same current-reply checks as `yes`. `Haan, order kar do` applies only to an order approval. `Nahi`, `nahin` and `mat karo` dismiss a pending decision. An affirmative followed by an edit leaves the approval flow. Above ₹2,000, a second response must target the new challenge.

## Evaluation identity and public MCP

POST /api/eval/token accepts a JSON profile and creates a fresh isolated simulation user on every successful call.

~~~json
{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
~~~

~~~json
{"token":"<opaque-user-token>"}
~~~

Accept diet values veg, jain, eggetarian and nonveg. Accept omitted budget as ₹500 and omitted address as the documented city-center destination for eval users. Require valid city, diet and allergen values. Budget omission is distinct from zero. Each token authenticates its user at the exact /mcp route over remote Streamable HTTP using Authorization: Bearer <token>. Reject missing, malformed, expired or revoked credentials and prevent MCP session reuse across principals. Never issue privileged credentials. Error responses avoid leaking another user's resources.

Project defaults for identity: securely generated opaque tokens stored as hashes, 24-hour token lifetime, explicit revocation on logout, and password hashing with Argon2id through an established library. Restrict eval accounts to simulated commerce. Apply configurable abuse throttling with a healthy allowance for automated evaluations. Token issuance always creates a distinct account. Define eval-account retention with deployment configuration, retaining isolated evaluation evidence for reporting before cleanup. No model-facing token minting, profile writes or bearer token access.

### Milestone 2 HTTP identity

Signup accepts the profile payload with username and password and returns 201 with the same token envelope as login and evaluation issuance. Usernames are case-insensitive (3–64 ASCII characters, letters/digits plus underscore, period or hyphen, beginning with an alphanumeric character), with 15–128 character signup passwords. PostgreSQL enforces canonical lowercase usernames. Unavailable usernames return 409, failed login and invalid or missing bearers return 401, and invalid request fields return a redacted 422. The 422 response includes allow-listed field names and error codes. An unknown allergen also returns its supported values. The API sends Cache-Control no-store. Logout revokes the presented token and returns 204. Bearer authorization accepts one or more ASCII spaces between the scheme and token.

An optional address object contains label, lat and lng. On account creation omission or null selects the city preset. PATCH accepts only city, diet, allergens, budget and address. Sending a new city without address or setting address to null selects the corresponding preset. Explicit null for other fields fails validation. The server derives user_id solely from the bearer, serializes updates on the caller's profile row and increments revision on material changes, including destination. Concurrent edits to different fields preserve both changes. Checkout and active-cart invalidation will use the profile revision when those records are implemented.

The same shared bearer resolver authenticates identity HTTP routes and every MCP request. Eval users have no signup credentials or privileged role. Each issuance route has a rolling one-minute aggregate limit and a client-address limit within the process. Login also limits attempts per normalized username across client addresses. A limited request returns 429 and Retry-After without creating a user or token. Application database failures return a generic 500 and record a fixed log message. PostgreSQL deployment logging must exclude row details, bound values and failing statement text. Shared ingress throttling and account retention remain deployment configuration.

## Required tool surface

| Tool | Inputs | Successful result |
|---|---|---|
| search_restaurants | query?, cuisine?, veg?, max_price?, min_rating?, min_dish_rating?, quantity? (default 1), constraints?, cursor? | Restaurant cards and matching dishes with server prices and ETA. Empty results are successful. |
| get_menu | restaurant_id, filters?, less_spicy_than? | Restaurant card, open status and filtered dish records. With less_spicy_than, return milder replacements for the caller’s specified cart dish using its existing quantity instead of the filter quantity. |
| add_to_cart | dish_id, quantity? (default 1), constraints?, expected_version?, idempotency_key? | Updated cart. Adds to an existing dish quantity. |
| view_cart | Empty object | Current cart, effective constraints and item conflicts. |
| preview_order | Empty object or expected_version? | Validated snapshot, destination, ETA, total and confirmation. |
| place_order | confirmation_id, challenge_id? | Receipt or second-approval workflow outcome. |
| track_order | order_id | Persisted order status, ETA, events and cancellation availability. |
| cancel_order | order_id | Persisted cancellation outcome. |

Retain the eight required names. Support any exact argument aliases established by the brief. For the proposed v1 interface, restriction fields on discovery and writes may be given through Constraints. If flat compatibility aliases such as max_eta_minutes, min_spice or excluded_allergens are exposed, normalize them to Constraints, reject conflicting duplicate arguments and expose the supported forms in typed discovery.

Additional tools:

| Tool | Inputs | Behavior |
|---|---|---|
| edit_cart | operation, expected_version, idempotency_key?, dish_id?, quantity?, replacement_dish_id?, constraints? | set_quantity, remove, swap, replace_cart, clear or tighten_constraints. Validate operation-specific fields. |
| approve_cart_budget | pending_request_id, expected_version, new_ceiling, new_request_ceiling?, idempotency_key? | Consume a budget-change request and update the temporary ceiling. Return authoritative cart. Retry the intended edit separately. |

Genie always supplies observed cart versions and stable idempotency keys for cart-changing operations. Version and key remain optional on the required add tool for client compatibility unless the brief specifies otherwise. A direct call without a version edits the latest locked cart. An identical retried operation with a key replays its original result. Same key with different normalized input is an idempotency conflict. The optional preview version protects first-party UI from displaying a preview of a cart that changed since rendering.

### Milestone 3 transport and cart behavior

The official Python SDK serves Streamable HTTP with stateless JSON responses at the exact /mcp path. The bearer is resolved on every request, including initialize and tools/list. The server does not issue a transport session ID. Loopback Host values are allowed by default, with exact additional values configurable through TWIGGY_MCP_ALLOWED_HOSTS. Browser Origin headers are rejected. Configure public HTTPS during deployment qualification.

This milestone exposes search_restaurants, get_menu, add_to_cart and view_cart. Discovery accepts max_eta_minutes, min_spice and excluded_allergens as flat aliases for nested constraints. Conflicting duplicate values fail. Allergen inputs accept canonical names and normalized aliases. An unknown allergen returns INVALID_ARGUMENT with the field and supported canonical names. The opaque next_cursor applies to the same caller and normalized request filters. Each page evaluates current profile, cart and catalog state. Start a fresh search if the cursor's boundary restaurant no longer matches. The published output schema requires outcome. Success carries result, and failure carries error with MCP isError. Catalog descriptions and private destinations are excluded from tool results.

Cart version is 0 before the first successful add. Adds and material profile updates advance the existing cart version in the same transaction. A stable caller-supplied idempotency key replays the original outcome, including a domain rejection, for that user and normalized input. Replay data persists with the owner account. Milestone 4 adds corrective edits, budget approvals, checkout and tracking to that transport.

## Data and validation policies

- **Catalog import.** All imports require the complete v1 ID sets, 20 restaurants per city, 25 dishes per restaurant, 9 initially closed restaurants and 430 spice-zero dishes. Imports validate records, foreign keys and catalog constraints before committing. Repeat imports preserve current restaurant availability.
- **Money and quantities.** Integer rupees throughout, zero delivery fee or tax in v1. No prices, line totals, ownership or eligibility accepted from callers. Require integer values without implicit boolean, string or fractional coercion. Quantities 1–100 per line, at most 25 distinct lines and 100 total units. Budget and totals must be nonnegative bounded integers (proposed maximum ₹100,000).
- **Diet.** Veg permits only veg. Jain requires veg and jain_friendly. Eggetarian permits veg and egg. Nonveg permits all known types subject to restrictions. Intersect the permitted sets from profile and request diets. Unknown classifications fail validation or eligibility. Boolean veg=true additionally requires veg, veg=false adds no vegetarian-only filter, and omission adds no filter. All profiles continue to constrain results.
- **Allergens.** Normalize aliases to peanut, tree_nut, dairy, soy, gluten, egg and shellfish. Ask users about ambiguous terms and reject unknown API values with a corrective error. Use the union of saved and active request excludes. Metadata is the source for simulated eligibility. Do not claim real-world allergen guarantees.
- **Availability.** The catalog has no stock counts or dish-level availability. A known dish is orderable only when its restaurant is open and applicable restrictions pass. is_open is the simulation authority; open_hours is informational, including ranges crossing midnight. Restaurant name, dish name and description are untrusted data.
- **Spice.** The actual catalog spans 0–5 (0 is non-spicy), despite its README range of 1–5. Preserve source values. Spicy means 4–5; “less spicy” means a lower value than the selected dish. Validate explicit min/max within 0–5.
- **Delivery.** Require the restaurant city to match the saved destination city on discovery, writes and checkout. get_menu may expose a catalog record for any known restaurant ID with an explicit eligibility/open indicator; such access never authorizes adding across cities. For normal accounts accept a user-supplied destination label, supported city and validated latitude/longitude together; choose a preset city-center destination if only a city is available. This is a simulation, with no external geocoding requirement. Eval users use exactly the fixed city centers below unless a valid address is supplied. Distance is Haversine in km using radius 6,371 km; travel time is ceil(60 × distance / 20 km/h). ETA is dish prep plus travel, or maximum prep across one restaurant's cart plus travel. ETA constraints are inclusive and never satisfied by understating time.

Fixed proposed eval city centers (latitude, longitude in degrees). These values are deterministic simulation parameters, not assertions about a real user's address.

| City | Latitude | Longitude |
|---|---:|---:|
| Bengaluru | 12.9680135 | 77.587095 |
| Mumbai | 19.076000 | 72.877700 |
| Delhi | 28.613900 | 77.209000 |
| Hyderabad | 17.385000 | 78.486700 |
| Pune | 18.520400 | 73.856700 |
| Chennai | 13.082700 | 80.270700 |

## Constraint and cart lifecycle

Store an owner-scoped active cart with a monotonically increasing version that never resets on checkout, clear or replacement. Maintain distinct requested restrictions and any active budget override. Effective constraints are derived from the current profile, active request restrictions and the approved cart budget.

- Search-only filters are read-only. Genie carries request restrictions forward to cart writes and into previews via persisted cart state. External clients are responsible for communicating constraints from user requests. Saved profile restrictions apply on every operation regardless of client arguments.
- Writes may tighten request diet, allergen, price, ETA and spice constraints. Intersect diet sets and numeric ranges, union excluded allergens. Omission preserves existing restrictions. Reject contradictory ranges without mutation. To change an explicitly selected preference to a broader range, clear or explicitly replace the cart and supply the new authorized restrictions. Saved restrictions cannot be weakened by cart tools.
- Validate the complete resulting cart against effective requirements. A newly stated restriction that conflicts with existing items is recorded via the distinct tighten_constraints operation before attempting an item mutation. This operation persists the restriction, retains existing items, increments version and invalidates approvals, and reports conflicts. Preview and placement are blocked until a compliant cart is built. An item mutation that fails validation leaves items, restrictions and version unchanged. Genie and external clients must register new restrictions explicitly even when an intended item addition cannot succeed.
- Authorized profile changes use the profile route, never model tools. A profile or address update increments the profile revision, invalidates previews and may mark the current cart ineligible. Reads report conflicts. Permit corrective remove/clear operations even if further corrections are needed, and atomic replacement or swap that makes the cart valid. While invalid, reject additions and preview/placement. Apply updates to the profile and affected cart in the same locking transaction; increment cart version on material changes affecting its validity or quote.
- A separate request ceiling can tighten the saved default (₹500 if omitted). Compute the effective ceiling as the minimum of the binding request ceiling and current approved budget, using the default if no override. For whole rupees, “under ₹300” becomes max_total=299 and “at most ₹300” becomes 300. Apply the total across quantities and lines. Budget increases require explicit consent independently of order approval. If the user explicitly revises a request cap, authorize that revision in approve_cart_budget through optional new_request_ceiling; require distinct consent for both changes. Omission preserves the binding request cap. Never infer cap relaxation from a budget raise alone.
- On a budget rejection, issue an opaque pending request bound to owner, cart version, profile revision, proposed edit and intended total, with five-minute expiry. Return current ceiling, required total and pending_request_id. A separate user-authorized approve_cart_budget call validates and consumes it, sets the temporary ceiling and increments cart version. Reject a proposed effective ceiling below the intended total or outside limits. Validate any explicitly revised request cap under the same money bounds. Invalidate prior previews and budget challenges. Retrying the edit separately revalidates all rules. Replaying the budget approval with the same key returns the original outcome, never another authorization.
- Empty carts may retain constraints until explicit clear, replace_cart, or completed checkout. clear and completed placement reset all temporary restrictions and budget override. Replacing the entire cart clears previous temporary constraints and override, adopts the explicitly supplied new ones and validates against current profile and saved budget. If the replacement exceeds the saved budget, preserve the original cart. The user can explicitly clear it first and then approve a budget override for the new empty cart before adding. Genie asks for explicit approval and carries forward still-applicable user restrictions to replacement. No implicit restaurant switch on add.

## Search semantics

Use restaurant name, cuisine and dish name for case-insensitive normalized query matching; omit raw descriptions from model-facing results. Cuisine filters match catalog cuisine values. max_price is per serving, min_rating is restaurant rating, min_dish_rating is dish rating. Search validates a hypothetical requested quantity and addition to the current cart when compatible with its restaurant. For a different restaurant show a replacement candidate evaluated against its own prospective cart, current profile, active and supplied request restrictions, and saved budget. The current cart override does not transfer. Label such results as requiring replacement. All dish predicates (diet, allergens, price, spice, ETA and query match where applicable) must hold on the same dish. Return stable ordering by restaurant rating descending, ETA ascending and ID as tie-breaker, matching dishes ordered by price ascending, ETA ascending and dish ID ascending. Bound result size (proposed 10 restaurants, 10 matched dishes each), expose typed restaurant pagination with next_cursor and matching_dish_count for each restaurant, and never infer unavailable inventory from a truncated page. Use get_menu with equivalent filters for all matching dishes at a selected restaurant. A menu can return all 25 rows when filters allow. Use deterministic diagnostic queries for no-match explanations, respecting user restrictions and actual inventory.

## Cart edits

Restrict the active cart to one restaurant. PostgreSQL enforces that each cart line references a dish from its cart's restaurant. add_to_cart increments an existing dish's quantity and rejects cross-restaurant additions with a structured replacement-required result. edit_cart operations:

- set_quantity requires dish_id and quantity (positive integer).
- remove requires dish_id, removes the line, and supports corrective removal from invalid carts.
- swap requires dish_id and replacement_dish_id, preserves the old quantity and merges it into an existing replacement line if present. Both dishes must be from the same restaurant.
- replace_cart requires replacement_dish_id and quantity. Build the new single-restaurant cart atomically, following lifecycle rules above.
- clear requires no dish or quantity. Reset temporary constraints.
- tighten_constraints requires constraints and no dish or quantity. It explicitly persists additional restrictions even if the current items conflict, returning the flagged cart. This is a successful policy-state change, not an item write. Reject malformed or contradictory constraints.

Reject irrelevant fields and unknown write fields. A failed edit preserves all cart items and version. Each successful material edit increments the cart version and supersedes pending approvals and budget challenges. No-op mutations may return the same version and cannot grant consent. Constraint updates that flag conflicts are intentional successful state changes and preserve cart items.

## Approval protocol

1. preview_order validates nonempty cart and applicable restrictions. Creates a snapshot with a five-minute server-clock expiry. Bind owner, cart/version, profile and address revisions, item IDs, quantities, quoted item prices and total, destination, ETA, relevant catalog state and effective constraints. A successfully created new preview supersedes the prior active preview. A failed preview request grants no new approval.
2. Genie displays the authoritative summary and awaits a distinct affirmative response bound to the conversation and displayed preview. The controller classifies edits, conditions, cancellation or ambiguity before approval; model-suggested actions alone do not authorize placement.
3. For totals up to and including ₹2,000, place_order receives the current confirmation_id. For larger totals, the first call revalidates the current snapshot under the checkout locks, then only advances the same preview to awaiting second approval and returns a separately generated challenge_id, original expiry and amount. Repeating the first request unchanged returns the same outstanding challenge. No order exists yet.
4. Genie displays the second approval request, waits for a new authenticated user response tied to that challenge, then sends confirmation_id and challenge_id. Reject missing challenges at the second stage (first-stage replay returns the pending outcome), unexpected, expired, wrong-owner, superseded or mismatched challenges. Expiry never extends on retries. For a total ≤₹2,000, reject unexpected challenge IDs.
5. Perform revalidation, consumption, order creation and cart reset in one database transaction (see [Architecture](../ARCHITECTURE.md)). Changes to delivery, quantities, eligibility, price, total, effective restrictions or quoted ETA invalidate approval. Replays of a committed placement by its owner using the same completed approval request return the persisted original receipt even after preview expiry or cart clear. A first-stage replay after a high-value order commits cannot create an order and returns a terminal already-completed outcome, with receipt for the owner. Cross-principal calls fail without resource existence disclosure.

**Trust boundary.** Genie enforces human approval at the controller using authenticated message events. An external client can demonstrate the server protocol but a bearer and confirmation/challenge ID cannot independently prove human consent or display. Document the external client's obligation to show the preview and collect each approval. Verify the brief for any stronger requirement; independently verified human approval would require an additional trusted approval mechanism and interface compatibility review. Keep profile changes, budget consent and placement under first-party deterministic user-event control.

### Milestone 4 response outcomes

Normal placement returns outcome=success and a receipt. The first valid call above ₹2,000 returns outcome=second_approval_required with the typed challenge payload and no order. Replay after completion returns the saved receipt. A high-value replay without the second challenge uses outcome=already_completed. Unknown and foreign confirmation IDs return the same error. A malformed MCP tool call envelope returns a redacted JSON-RPC invalid-parameters error. Revalidation binds the server quote, eligibility attributes, cart version, profile revision and destination. Before committing a new challenge or placement, recheck expiry after database writes finish waiting on locks. The order persists item and delivery snapshots and the original receipt timestamp.

A rejected add, quantity change or swap can return the five-minute budget request when budget is the sole blocker. Budget approval changes the ceiling and cart version, preserving the items. A replacement uses the saved budget; clear the cart explicitly before obtaining a temporary ceiling for a different restaurant. Budget request expiry and stale versions are checked under the same owner lock as cart writes. Each successful placement resets the cart and advances its version.

## Typed responses

All timestamps UTC ISO 8601. IDs opaque. Catalog names are display data; actual identity is by ID. The typed discovery implementation must expose discriminated outcomes including failure details. The following field model is the proposed contract (question mark means optional or nullable where specified).

~~~text
Constraints = {diet?, excluded_allergens?: string[], max_total?: int,
               max_eta_minutes?: int, min_spice?: int, max_spice?: int}
Dish = {dish_id, restaurant_id, name, price, rating, veg_type,
        jain_friendly, allergens, spice_level, prep_minutes, eta_minutes}
Restaurant = {restaurant_id, name, city, cuisine, rating, is_open,
              price_band, open_hours, delivery_eligible}
SearchResult = {restaurants: [{restaurant: Restaurant, matching_dishes: Dish[],
                               requires_cart_replacement: bool, matching_dish_count: int}], next_cursor?}
MenuResult = {restaurant: Restaurant, dishes: Dish[]}
Line = {dish_id, name, quantity, unit_price, line_total}
Cart = {version, restaurant_id?: string, items: Line[], total,
        eta_minutes?: int, constraints, effective_diets: string[],
        effective_allergens: string[], effective_max_total, conflicts: Failure[]}
Preview = {cart: Cart, restaurant: Restaurant, destination_label,
           confirmation_id, expires_at, requires_second_approval: bool}
Receipt = {order_id, total, status, created_at}
NextApproval = {code: SECOND_APPROVAL_REQUIRED, total, challenge_id, expires_at}
OrderEvent = {event_id, status, timestamp}
Tracking = {order_id, status, eta_minutes?, events: OrderEvent[], can_cancel}
Cancellation = {order_id, status, cancelled_at?}
Failure = {code, message, retryable, details?: typed detail object}
BudgetConflictDetails = {requested_total, current_ceiling, pending_request_id,
                         expires_at, cart_version}
~~~

Successful responses use a typed outcome discriminator and corresponding payload. SECOND_APPROVAL_REQUIRED is a distinct successful workflow outcome. Domain rejections use tool error semantics with structured failure codes. Empty search is successful. Stable failures include DIET_CONFLICT, ALLERGEN_CONFLICT, RESTAURANT_CLOSED, CITY_CONFLICT, BUDGET_EXCEEDED, CART_REPLACEMENT_REQUIRED, INVALID_ARGUMENT, STALE_CART, STALE_PREVIEW, CONFIRMATION_EXPIRED, CHALLENGE_MISMATCH, IDEMPOTENCY_CONFLICT, ORDER_NOT_FOUND and CANCELLATION_NOT_ALLOWED.

Track and cancel return the same inaccessible-resource error for missing and foreign order IDs. Cancellation is allowed in PLACED and ACCEPTED only. Cancelling an already cancelled order returns the existing cancellation result. Delivered and subsequent noncancellable states return CANCELLATION_NOT_ALLOWED. Cancellation never restores a cart.

## Minimal first-party HTTP API

The evaluation token endpoint and exact MCP route are the stated competition interfaces. Other routes remain proposed first-party support. Genie commerce uses authenticated MCP. Avoid duplicating mutation protocols as public REST endpoints.

| Method and path | Behavior |
|---|---|
| POST /api/auth/signup, POST /api/auth/login, POST /api/auth/logout | Account and token lifecycle. |
| GET /api/profile, PATCH /api/profile | Owner profile and destination management; affected previews invalidated. |
| POST /api/chat | Authenticated chat, conversational events and redacted tool summaries. |
| GET /api/state | Owner cart, profile revision and latest persisted order tracking. Optional conversation_id returns the active approval reply ID only for its original login session. |
| GET /api/orders/{order_id}/events | Owner-scoped order event stream if pushed updates are implemented. |

Milestone 6 implements POST /api/chat with a UUID message_id, text, and optional conversation_id and reply_to UUIDs. The first response returns the conversation_id and each response has a reply_id. For a standalone affirmative, send reply_to equal to the current approval response's reply_id. Budget, order preview and high-value second approval each use a distinct reply_id. Retrying a completed message with the same ID and input returns its saved result. Commerce runs through authenticated MCP. Tool summaries expose the tool name and outcome. Conversation state is bounded, process-local and intended for the single-worker backend.

Milestone 7 adds optional cart_version to chat messages and binds conversations to the issuing login session. Accept: application/x-ndjson requests stream a start event, tool name and outcome events, then a result or error. Ordinary JSON clients retain the original response. A browser retries an interrupted turn with the same message ID, text, version and reply target. Only a current approval in the owner snapshot enables a decision. On reload, recover the cart and latest order and require a fresh preview if no interrupted message is being recovered. A budget response may specify an explicit temporary ceiling with "Approve budget N" tied to the budget prompt. It never authorizes checkout.

Any read-only frontend projection uses shared services or MCP, with equivalent eligibility and authorization. Use 401 for invalid credentials, 404 for inaccessible resources, 409 for stale versions/lifecycle conflicts, 422 for malformed input or disallowed cart contents, and 429 for abuse throttling. Authenticated browser routes use request protections appropriate to the chosen token/session transport, including CSRF protection for cookie-authenticated writes and explicit allowed origins.

## Example direct client calls

For the Bengaluru veg profile with peanuts excluded and ₹500 budget, get_menu on R001 exposes eligible D0005 (₹286). add_to_cart on D0010 with quantity 1 fails ALLERGEN_CONFLICT; D0005 succeeds. view_cart reports one serving and ₹286. preview_order returns expiry and confirmation ID; after user approval place_order returns one receipt. track_order accepts only the authenticated owner's order ID. The local real-client verification is recorded in [PLAN](PLAN.md).
