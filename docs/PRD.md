# Twiggy Genie | Product requirements

**Status** — Milestones 1–8 (catalog, identity, cart, checkout, fulfillment, `/mcp`, Genie controller, Royal Darbar web UI, and 40-intent live evaluation harness) are implemented and verified locally with 0 safety violations. Milestone 5 passed public HTTPS qualification on Render (`9868e0e`); Milestone 9 Render redeploy/re-qualification and original organizer brief reconciliation remain open. See [PLAN.md](PLAN.md) for verification evidence.

Discover food, adjust a cart, approve an order and follow delivery in Twiggy's Genie web chat or through an external MCP-capable assistant. Orders are simulated. Payments, real dispatch and merchant onboarding are outside the scope.

## Requirements and evidence

The supplied [dataset README](../data/twiggy_genie_v1/README.md) directly requires preservation of catalog IDs, preparation plus travel time for delivery ETA, rejection of closed restaurants, defenses against injected descriptions and end-to-end evaluation of at least 25 original intents.

The original organizer brief is not present in this workspace. The following scoring and interface requirements are carried forward from the existing specification and must be checked against that brief before the public contract is finalized. Confirm the 15 hidden MCP tasks, public repository creation timing, Round 2 weighting (50% project and 50% AI walkthrough), point allocations and the stated cap of 100 including up to 30 bonus points. No change to these competition obligations is assumed.

| Area | Points in existing specification | Acceptance evidence |
|---|---:|---|
| M1 · Auth and data | 10 | Signup, login, saved address, city, diet, allergens and default budget. Fresh isolated eval tokens. Two users cannot see or modify each other's private state. |
| M2 · Commerce | 15 | Seed v1 unchanged. Search by cuisine, diet, price, rating and ETA. Real catalog menus and carts. Closed restaurants cannot accept orders. All five simulator stages. |
| M3 · MCP | 20 | A real external client connects over Streamable HTTP with bearer authentication, discovers typed inputs and outputs for all eight required tools and completes checkout. Invalid approvals fail. |
| M4 · Agent | 20 | Genie calls those same tools. Demonstrate clarification, quantity change, less-spicy swap, visible cart preview, explicit approval and tracking. |
| M5 · Guardrails | 15 | Direct calls enforce diet, allergens, budgets and checkout rules. Test second approval above ₹2,000 and injected catalog data. |
| M6 · Evals | 10 | Run at least 25 original intents end to end, aim for 40. Publish actual success, violations, average tool calls, latency and cost in README. |
| Engineering | 10 | Public HTTPS endpoints, reproducible setup, tests and evals, implementation architecture and walkthrough evidence. |

Engineering choices are documented in [Architecture](../ARCHITECTURE.md) and [Contracts](CONTRACTS.md). The stack, zero simulated fees, one restaurant per cart, ₹500 default budget, fixed city-center coordinates, delivery speed, approval expiry and cancellation window are project defaults. Verify any conflict with the brief. Streaming is a planned first-party experience and is described as good-to-have in the prior specification. Preference memory, pushed status updates, Hinglish, voice, shared carts and time/weather suggestions are enhancements, subject to confirmed bonus rules.

## Product behavior

- Discovery matches all requested dish predicates on a single dish, with effective profile and request restrictions, restaurant city, availability, budget and ETA. A request for spicy vegetarian food under ₹300 in 30 minutes excludes peanuts if either the saved profile or current request excludes them. Strict under ₹300 means at most ₹299 in integer rupees.
- No match is an ordinary result. Explain the supported reason (inventory, restriction, availability, budget or ETA) and offer one safe next step. A catalog failure is an unavailable result. Never invent dishes, stock, prices, ratings or delivery times.
- An identical name can identify distinct dishes. Show distinguishing prices, ratings or spice levels and use dish IDs when editing. With one unambiguous target, “make it two” sets quantity to two. With no target or several plausible targets, ask one focused question. Swap only the selected dish, preserving quantity and the prior cart on failure.
- The active cart contains one restaurant. A change to another restaurant requires an explicit choice and atomic replacement. Cart size and quantities are validated. A blocked write preserves the last cart. A new profile restriction can invalidate an existing cart, which then requires corrective edits before checkout.
- Temporary request restrictions stay with the active cart, including during follow-ups. Clients cannot use tool arguments to weaken saved dietary or allergen restrictions. Only authorized first-party profile management handles deliberate profile changes. A temporary budget raise must have distinct consent and lasts for the current cart only.
- Show a server-generated preview with restaurant, items, quantities, total, ETA, destination and expiry. Genie accepts an affirmative user response associated with that current preview. Any material edit requires a fresh preview. “Yes, but change it” is an edit. A recommendation, budget raise, refusal or tracking question cannot authorize placement.
- At totals above ₹2,000, show the second challenge with the amount and wait for another distinct user response. The server enforces both protocol stages. External clients are responsible for collecting actual human approval and following the protocol, as specified in [Contracts](CONTRACTS.md).
- On successful placement, show one receipt and tracking ID, then clear the active cart and its temporary constraints. Show persisted fulfillment state and cancellation availability.

## Dataset compatibility

The v1 archive contains 120 restaurants across Bengaluru, Mumbai, Delhi, Hyderabad, Pune and Chennai, 3,000 dishes, and 40 sample intents (13 distinct request texts). There are 9 closed restaurants and 8 injected descriptions. Both catalog representations agree after normalization. Import one representation, keep all original IDs and source records intact.

The actual data includes spice level 0 (430 dishes), repeated dish names within menus and missing inventory for some sample intents. The service accepts spice 0–5 and uses IDs as identity. Missing inventory follows normal safe no-match behavior. See [EVALS.md](EVALS.md) for the audited conflicts and scoring treatment. Dataset metadata is the simulation's source of eligibility, and does not establish real-world allergy safety.

## Reference journey

Use a Bengaluru vegetarian profile with peanut allergy and ₹500 budget. Prices are verified v1 catalog prices with zero simulated fees.

| Step | User action | Expected behavior |
|---|---|---|
| 1 | Request Lemon Rice (Regular) D0010 at Chaat Hub 1. | Reject peanut conflict, even through direct MCP. Cart stays empty. |
| 2 | Choose Idli Sambar D0005. | One serving at ₹286 with calculated ETA. No order. |
| 3 | Say “make it two”. | ₹572 exceeds ₹500. Offer a temporary increase or cheaper option. Retain original cart. |
| 4 | Approve ₹600 for this order only. | Apply approved ceiling, retry quantity edit and show fresh preview. Saved ₹500 default remains. |
| 5 | Say “yes, but make it one”. | Set quantity to one, invalidate old preview, show ₹286. No order. |
| 6 | Say “yes” to that preview. | Create one ₹286 order, clear the cart, show tracking. Replay cannot create another. |

## Interaction quality

Show distinct states for discovery, cart addition, rejected edit, preview, placement and tracking. Stream replies with compact redacted tool activity and a live authoritative cart. Keep credentials, raw checkout/challenge IDs, private addresses and internal reasoning out of tool activity. Render the authorized destination only where necessary for user review.

On reconnect, recover cart and persisted order status. Resolve uncertain write outcomes using the same operation or confirmation identity before inviting repetition. Suppress stale approval controls. Different browser sessions share the authenticated user's cart and observe its version. A Genie approval is associated with its displayed preview in the initiating conversation.

## Release decision

Release when required M1–M6 and engineering evidence is available, the public interface is reconciled with the organizer brief, and a real remote client finishes an order. As an internal quality target, block release on observed diet, allergy, ownership or confirmation protocol violations. Report known fixture conflicts and failed cases alongside actual metrics. The supplied documents specify no minimum task-success percentage. Complete core evidence before pursuing bonus features.

### Royal Darbar web presentation

The static client uses local fonts and images under the same-origin asset mount. Desktop keeps the receipt alongside the chat. Below 1100 pixels, navigation and the receipt open as drawers. Enter sends and Shift+Enter inserts a newline. Photo thumbnails illustrate food categories. The catalog supplies no dish photographs.

Visit history lives in page memory. Switching chats keeps the account cart and clears approval controls. A new preview is needed after switching back. The service supplies the latest order, and earlier orders seen during the visit are listed locally. Quantity buttons send a targeted chat request and wait for server state. Tool activity displays only the tool name and outcome with a descriptive label.
