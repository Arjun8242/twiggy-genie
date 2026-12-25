import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from time import monotonic
from uuid import UUID

import httpx
import pytest
from sqlalchemy import func, select, text, update
from test_mcp import (
    _bearer,
    _call,
    _client,
    _issue,
    _reject,
    _wait_for_blocked_calls,
)

from backend.app.catalog.models import Dish, Restaurant
from backend.app.commerce.fulfillment import advance_due
from backend.app.commerce.models import BudgetRequest, Order, OrderEvent
from backend.app.identity.models import Profile

pytestmark = pytest.mark.postgres


class Clock:
    value = datetime(2030, 1, 1, tzinfo=UTC)

    def __call__(self):
        return self.value

    def advance(self, *, seconds):
        self.value += timedelta(seconds=seconds)


def _order_count(engine):
    with engine.connect() as connection:
        return connection.scalar(select(func.count()).select_from(Order))


async def _preview(mcp):
    return await _call(mcp, "preview_order")


async def _place(mcp, preview):
    return await _call(
        mcp, "place_order", {"confirmation_id": preview["confirmation_id"]}
    )


async def _pending(mcp, preview):
    result = await mcp.call_tool(
        "place_order", {"confirmation_id": preview["confirmation_id"]}
    )
    assert not result.isError
    assert result.structuredContent["outcome"] == "second_approval_required"
    assert result.structuredContent["result"]["code"] == "SECOND_APPROVAL_REQUIRED"
    return result.structuredContent["result"]


def test_real_mcp_budget_and_corrective_edits(live_url, migrated_engine):
    async def scenario():
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, live_url)
            peer = await _issue(http, live_url)
            temporary = await _issue(http, live_url, budget=1)
        async with _client(live_url, temporary) as empty:
            denied = await _reject(
                empty, "add_to_cart", {"dish_id": "D0005"}, "BUDGET_EXCEEDED"
            )
            approved = await _call(
                empty,
                "approve_cart_budget",
                {
                    "pending_request_id": denied["details"]["pending_request_id"],
                    "expected_version": 0,
                    "new_ceiling": 286,
                },
            )
            assert approved["version"] == 1 and approved["items"] == []
            assert (
                await _call(
                    empty, "add_to_cart", {"dish_id": "D0005", "expected_version": 1}
                )
            )["total"] == 286
        async with _client(live_url, token) as mcp, _client(live_url, peer) as other:
            await _reject(mcp, "preview_order", {}, "EMPTY_CART")
            initial = await _call(mcp, "add_to_cart", {"dish_id": "D0005"})
            quote = await _preview(mcp)
            edit = {
                "operation": "set_quantity",
                "dish_id": "D0005",
                "quantity": 2,
                "expected_version": 1,
            }
            for bad in (True, -1, 0, 1.5, 101):
                await _reject(
                    mcp, "edit_cart", edit | {"quantity": bad}, "INVALID_ARGUMENT"
                )
            impossible_eta = {"max_eta_minutes": 0}
            with migrated_engine.connect() as db:
                count_requests = select(func.count()).select_from(BudgetRequest)
                pending_before = db.scalar(count_requests)
                for tool, request in (
                    ("add_to_cart", {"dish_id": "D0005"}),
                    ("edit_cart", edit),
                ):
                    failure = await _reject(
                        mcp,
                        tool,
                        request | {"constraints": impossible_eta},
                        "ETA_CONFLICT",
                    )
                    assert failure["details"] is None
                assert db.scalar(count_requests) == pending_before
            assert await _call(mcp, "view_cart") == initial
            failed = await _reject(mcp, "edit_cart", edit, "BUDGET_EXCEEDED")
            assert failed["details"]["requested_total"] == 572
            assert failed["details"]["current_ceiling"] == 500
            assert await _call(mcp, "view_cart") == initial
            budget = {
                "expected_version": 1,
                "pending_request_id": failed["details"]["pending_request_id"],
                "new_ceiling": 600,
                "idempotency_key": "one-budget-approval",
            }
            await _reject(
                other, "approve_cart_budget", budget, "BUDGET_REQUEST_NOT_FOUND"
            )
            await _reject(
                mcp,
                "approve_cart_budget",
                budget | {"new_ceiling": 550, "idempotency_key": "too-low"},
                "BUDGET_EXCEEDED",
            )
            approved = await _call(mcp, "approve_cart_budget", budget)
            assert approved["total"] == 286 and approved["version"] == 2
            assert await _call(mcp, "approve_cart_budget", budget) == approved
            await _reject(
                mcp,
                "approve_cart_budget",
                budget | {"new_ceiling": 601},
                "IDEMPOTENCY_CONFLICT",
            )
            await _reject(
                mcp,
                "approve_cart_budget",
                budget | {"idempotency_key": "another-key"},
                "STALE_CART",
            )
            await _reject(
                mcp,
                "place_order",
                {"confirmation_id": quote["confirmation_id"]},
                "STALE_PREVIEW",
            )
            assert _order_count(migrated_engine) == 0
            two = await _call(
                mcp,
                "edit_cart",
                edit | {"expected_version": 2, "idempotency_key": "two-idli"},
            )
            assert two["total"] == 572 and two["version"] == 3
            assert (
                await _call(
                    mcp,
                    "edit_cart",
                    edit | {"expected_version": 2, "idempotency_key": "two-idli"},
                )
                == two
            )
            swap = {"operation": "swap", "dish_id": "D0005", "expected_version": 3}
            await _reject(
                mcp,
                "edit_cart",
                swap | {"replacement_dish_id": "D0010"},
                "ALLERGEN_CONFLICT",
            )
            assert await _call(mcp, "view_cart") == two
            swapped = await _call(
                mcp, "edit_cart", swap | {"replacement_dish_id": "D0013"}
            )
            assert (
                swapped["items"][0]["quantity"] == 2
                and swapped["items"][0]["dish_id"] == "D0013"
            )
            tightened = await _call(
                mcp,
                "edit_cart",
                {
                    "operation": "tighten_constraints",
                    "expected_version": 4,
                    "constraints": {"min_spice": 1},
                },
            )
            assert tightened["conflicts"][0]["code"] == "SPICE_CONFLICT"
            await _reject(mcp, "preview_order", {}, "SPICE_CONFLICT")
            removed = await _call(
                mcp,
                "edit_cart",
                {"operation": "remove", "expected_version": 5, "dish_id": "D0013"},
            )
            assert removed["items"] == [] and removed["constraints"]["min_spice"] == 1
            cleared = await _call(
                mcp, "edit_cart", {"operation": "clear", "expected_version": 6}
            )
            assert (
                cleared["constraints"]["min_spice"] is None
                and cleared["effective_max_total"] == 500
            )
            assert cleared["version"] == 7
            # A strict requested ceiling requires its own explicitly revised value.
            denial = await _reject(
                mcp,
                "add_to_cart",
                {
                    "dish_id": "D0005",
                    "constraints": {"max_total": 285},
                },
                "BUDGET_EXCEEDED",
            )
            raise_budget = {
                "pending_request_id": denial["details"]["pending_request_id"],
                "expected_version": 7,
                "new_ceiling": 550,
            }
            await _reject(mcp, "approve_cart_budget", raise_budget, "BUDGET_EXCEEDED")
            revised = await _call(
                mcp, "approve_cart_budget", raise_budget | {"new_request_ceiling": 286}
            )
            assert revised["effective_max_total"] == 286
            assert (await _call(mcp, "add_to_cart", {"dish_id": "D0005"}))[
                "total"
            ] == 286
            assert _order_count(migrated_engine) == 0

    asyncio.run(scenario())


def test_real_mcp_checkout_boundaries_replays_and_expiry(
    live_server, migrated_engine, caplog
):
    clock = Clock()
    caplog.set_level("INFO")

    async def scenario(url):
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            tokens = [await _issue(http, url, budget=5000) for _ in range(3)]
        async with (
            _client(url, tokens[0]) as low,
            _client(url, tokens[1]) as high,
            _client(url, tokens[2]) as peer,
        ):
            # Synthetic boundary prices in disposable PostgreSQL only.
            with migrated_engine.begin() as db:
                db.execute(update(Dish).where(Dish.id == "D0005").values(price=2000))
            cart = await _call(low, "add_to_cart", {"dish_id": "D0005"})
            first = await _preview(low)
            current = await _preview(low)
            assert not current["requires_second_approval"]
            await _reject(
                low,
                "place_order",
                {"confirmation_id": first["confirmation_id"]},
                "STALE_PREVIEW",
            )
            await _reject(
                peer,
                "place_order",
                {"confirmation_id": current["confirmation_id"]},
                "CONFIRMATION_NOT_FOUND",
            )
            await _reject(low, "place_order", {}, "INVALID_ARGUMENT")
            await _reject(
                low,
                "place_order",
                {
                    "confirmation_id": current["confirmation_id"],
                    "challenge_id": token_urlsafe(32),
                },
                "CHALLENGE_MISMATCH",
            )
            receipt = await _place(low, current)
            assert receipt["total"] == 2000
            empty = await _call(low, "view_cart")
            assert empty["items"] == [] and empty["version"] == cart["version"] + 1
            await _reject(
                peer,
                "track_order",
                {"order_id": receipt["order_id"]},
                "ORDER_NOT_FOUND",
            )
            await _reject(
                peer,
                "cancel_order",
                {"order_id": receipt["order_id"]},
                "ORDER_NOT_FOUND",
            )
            with migrated_engine.begin() as db:
                db.execute(update(Dish).where(Dish.id == "D0005").values(price=2001))
            await _call(high, "add_to_cart", {"dish_id": "D0005"})
            quote = await _preview(high)
            assert quote["requires_second_approval"]
            pending = await _pending(high, quote)
            assert await _pending(high, quote) == pending
            assert (
                pending["total"] == 2001
                and pending["expires_at"] == quote["expires_at"]
            )
            assert _order_count(migrated_engine) == 1
            final = {
                "confirmation_id": quote["confirmation_id"],
                "challenge_id": pending["challenge_id"],
            }
            async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
                for request_id, secret in enumerate(final.values(), start=1):
                    bad_call = await http.post(
                        f"{url}/mcp",
                        headers=_bearer(tokens[1])
                        | {"Accept": "application/json, text/event-stream"},
                        json={
                            "jsonrpc": "2.0",
                            "id": request_id,
                            "method": "tools/call",
                            "params": {"name": "place_order", "arguments": secret},
                        },
                    )
                    assert bad_call.status_code == 200
                    assert bad_call.json()["id"] == request_id
                    assert bad_call.json()["error"]["code"] == -32602
                    assert secret not in bad_call.text
                    assert secret not in caplog.text
            assert "Rejected malformed MCP tool call" in caplog.text
            await _reject(
                high,
                "place_order",
                final | {"challenge_id": token_urlsafe(32)},
                "CHALLENGE_MISMATCH",
            )
            clock.advance(seconds=300)
            await _reject(high, "place_order", final, "CONFIRMATION_EXPIRED")
            assert await _place(low, current) == receipt
            quote = await _preview(high)
            pending = await _pending(high, quote)
            final = {
                "confirmation_id": quote["confirmation_id"],
                "challenge_id": pending["challenge_id"],
            }
            async with _client(url, tokens[1]) as retry:
                a, b = await asyncio.gather(
                    *(_call(client, "place_order", final) for client in (high, retry))
                )
            assert a == b and a["total"] == 2001
            assert _order_count(migrated_engine) == 2
            after = await high.call_tool(
                "place_order", {"confirmation_id": quote["confirmation_id"]}
            )
            assert not after.isError
            assert after.structuredContent == {
                "outcome": "already_completed",
                "result": a,
            }
            for secret in (
                *tokens,
                current["confirmation_id"],
                final["confirmation_id"],
                final["challenge_id"],
                current["destination_label"],
            ):
                assert secret not in caplog.text

    with live_server(clock=clock) as url:
        asyncio.run(scenario(url))


def test_real_mcp_placement_expires_while_waiting_to_write(
    live_server, migrated_engine
):
    clock = Clock()

    async def scenario(url):
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, url)
        async with _client(url, token) as mcp:
            original = await _call(mcp, "add_to_cart", {"dish_id": "D0005"})
            for lock in (
                "LOCK TABLE orders IN SHARE MODE",
                "LOCK TABLE order_events IN SHARE MODE",
            ):
                quote = await _preview(mcp)
                clock.advance(seconds=299)
                with migrated_engine.begin() as holder:
                    holder.execute(text(lock))
                    pid = holder.scalar(text("SELECT pg_backend_pid()"))
                    placement = asyncio.create_task(
                        _reject(
                            mcp,
                            "place_order",
                            {"confirmation_id": quote["confirmation_id"]},
                            "CONFIRMATION_EXPIRED",
                        )
                    )
                    await _wait_for_blocked_calls(migrated_engine, pid, 1)
                    assert not placement.done()
                    clock.advance(seconds=1)
                await placement
                assert _order_count(migrated_engine) == 0
                with migrated_engine.connect() as db:
                    assert db.scalar(select(func.count()).select_from(OrderEvent)) == 0
                assert await _call(mcp, "view_cart") == original

            receipt = await _place(mcp, await _preview(mcp))
            assert receipt["total"] == original["total"]
            assert _order_count(migrated_engine) == 1

    with live_server(clock=clock, simulator_interval=3600) as url:
        asyncio.run(scenario(url))


def test_real_mcp_preview_races_and_catalog_revalidation(live_url, migrated_engine):
    async def scenario():
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, live_url, budget=1000)
            profile = await http.get(f"{live_url}/api/profile", headers=_bearer(token))
            user_id = UUID(profile.json()["user_id"])
            async with (
                _client(live_url, token) as mcp,
                _client(live_url, token) as other,
            ):
                cart = await _call(mcp, "add_to_cart", {"dish_id": "D0005"})
                quote = await _preview(mcp)
                for action in ("edit", "preview", "profile", "closure"):
                    confirmation = {"confirmation_id": quote["confirmation_id"]}
                    with migrated_engine.begin() as holder:
                        pid = holder.scalar(text("SELECT pg_backend_pid()"))
                        if action == "closure":
                            holder.execute(
                                update(Restaurant)
                                .where(Restaurant.id == "R001")
                                .values(is_open=False)
                            )
                            first = None
                        else:
                            holder.execute(
                                select(Profile.user_id)
                                .where(Profile.user_id == user_id)
                                .with_for_update()
                            )
                            if action == "edit":
                                operation = _call(
                                    mcp,
                                    "edit_cart",
                                    {
                                        "operation": "set_quantity",
                                        "dish_id": "D0005",
                                        "quantity": 2,
                                        "expected_version": cart["version"],
                                    },
                                )
                            elif action == "preview":
                                operation = _preview(mcp)
                            else:
                                operation = http.patch(
                                    f"{live_url}/api/profile",
                                    headers=_bearer(token),
                                    json={
                                        "address": {
                                            "label": "Private test destination",
                                            "lat": 12.95,
                                            "lng": 77.59,
                                        }
                                    },
                                )
                            first = asyncio.create_task(operation)
                            await _wait_for_blocked_calls(migrated_engine, pid, 1)
                        attempt = asyncio.create_task(
                            _reject(other, "place_order", confirmation, "STALE_PREVIEW")
                        )
                        await _wait_for_blocked_calls(
                            migrated_engine, pid, 1 if first is None else 2
                        )
                    if first is not None:
                        await first
                    await attempt
                    assert _order_count(migrated_engine) == 0
                    if action == "closure":
                        with migrated_engine.begin() as db:
                            db.execute(
                                update(Restaurant)
                                .where(Restaurant.id == "R001")
                                .values(is_open=True)
                            )
                        await _reject(mcp, "place_order", confirmation, "STALE_PREVIEW")
                    quote = await _preview(mcp)
                with migrated_engine.begin() as db:
                    db.execute(
                        update(Dish)
                        .where(Dish.id == "D0005")
                        .values(price=280, prep_minutes=31)
                    )
                await _reject(
                    mcp,
                    "place_order",
                    {"confirmation_id": quote["confirmation_id"]},
                    "STALE_PREVIEW",
                )
                assert _order_count(migrated_engine) == 0
                new = await _preview(mcp)
                assert new["cart"]["total"] == 560
                assert new["destination_label"] == "Private test destination"

    asyncio.run(scenario())


def test_real_mcp_fulfillment_restart_and_cancellation(live_server):
    clock = Clock()

    async def wait_status(mcp, order, status):
        deadline = monotonic() + 10
        while True:
            tracking = await _call(mcp, "track_order", order)
            if tracking["status"] == status:
                return tracking
            assert monotonic() < deadline
            await asyncio.sleep(0.03)

    async def start_orders(url):
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, url)
        async with _client(url, token) as mcp:
            ids = []
            for _ in range(2):
                await _call(mcp, "add_to_cart", {"dish_id": "D0005"})
                ids.append(
                    {"order_id": (await _place(mcp, await _preview(mcp)))["order_id"]}
                )
            assert (await _call(mcp, "track_order", ids[0]))["status"] == "PLACED"
            clock.advance(seconds=342)
            await wait_status(mcp, ids[1], "ACCEPTED")
            cancelled = await _call(mcp, "cancel_order", ids[1])
            assert await _call(mcp, "cancel_order", ids[1]) == cancelled
            return token, ids

    async def finish_orders(url, token, ids):
        async with _client(url, token) as mcp:
            delivered = await wait_status(mcp, ids[0], "DELIVERED")
            assert delivered["eta_minutes"] == 0
            assert [event["status"] for event in delivered["events"]] == [
                "PLACED",
                "ACCEPTED",
                "PREPARING",
                "OUT_FOR_DELIVERY",
                "DELIVERED",
            ]
            assert [event["event_id"] for event in delivered["events"]] == [
                1,
                2,
                3,
                4,
                5,
            ]
            await _reject(mcp, "cancel_order", ids[0], "CANCELLATION_NOT_ALLOWED")
            cancelled = await _call(mcp, "track_order", ids[1])
            assert (
                cancelled["status"] == "CANCELLED" and cancelled["eta_minutes"] is None
            )
            assert [event["status"] for event in cancelled["events"]] == [
                "PLACED",
                "ACCEPTED",
                "CANCELLED",
            ]
            assert await _call(mcp, "track_order", ids[0]) == delivered

    with live_server(clock=clock, simulator_interval=0.05) as url:
        token, ids = asyncio.run(start_orders(url))
    clock.advance(seconds=3600)
    with live_server(clock=clock, simulator_interval=0.05) as url:
        asyncio.run(finish_orders(url, token, ids))


def test_real_mcp_fixture_high_value_rollback_and_worker_race(
    live_server, migrated_engine
):
    clock = Clock()

    async def scenario(url):
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, url, budget=2500)
            restricted = await _issue(http, url, budget=250)
        async with _client(url, restricted) as mcp:
            failure = await _reject(
                mcp, "add_to_cart", {"dish_id": "D0005"}, "BUDGET_EXCEEDED"
            )
            clock.advance(seconds=300)
            await _reject(
                mcp,
                "approve_cart_budget",
                {
                    "pending_request_id": failure["details"]["pending_request_id"],
                    "expected_version": 0,
                    "new_ceiling": 500,
                },
                "BUDGET_REQUEST_EXPIRED",
            )
        async with _client(url, token) as mcp:
            original = await _call(
                mcp, "add_to_cart", {"dish_id": "D0001", "quantity": 6}
            )
            assert original["total"] == 2058
            quote = await _preview(mcp)
            pending = await _pending(mcp, quote)
            assert _order_count(migrated_engine) == 0
            request = {
                "confirmation_id": quote["confirmation_id"],
                "challenge_id": pending["challenge_id"],
            }
            with migrated_engine.begin() as db:
                db.execute(
                    text(
                        "ALTER TABLE order_events ADD CONSTRAINT test_reject_placed CHECK (status <> 'PLACED')"
                    )
                )
            await _reject(mcp, "place_order", request, "UNAVAILABLE")
            assert _order_count(migrated_engine) == 0
            assert await _call(mcp, "view_cart") == original
            with migrated_engine.begin() as db:
                db.execute(
                    text("ALTER TABLE order_events DROP CONSTRAINT test_reject_placed")
                )
            receipt = await _call(mcp, "place_order", request)
            assert receipt["total"] == 2058
            order = {"order_id": receipt["order_id"]}
            eta = quote["cart"]["eta_minutes"] * 60
            clock.advance(seconds=eta // 10)
            await asyncio.to_thread(advance_due, migrated_engine, clock)
            assert (await _call(mcp, "track_order", order))["status"] == "ACCEPTED"
            clock.advance(seconds=eta // 10)
            cancellation, _ = await asyncio.gather(
                mcp.call_tool("cancel_order", order),
                asyncio.to_thread(advance_due, migrated_engine, clock),
            )
            tracking = await _call(mcp, "track_order", order)
            if cancellation.isError:
                assert (
                    cancellation.structuredContent["error"]["code"]
                    == "CANCELLATION_NOT_ALLOWED"
                )
                assert tracking["status"] == "PREPARING"
            else:
                assert tracking["status"] == "CANCELLED"
            assert [event["status"] for event in tracking["events"]] == [
                "PLACED",
                "ACCEPTED",
                tracking["status"],
            ]

    with live_server(clock=clock, simulator_interval=3600) as url:
        asyncio.run(scenario(url))


def test_real_mcp_merges_swap_and_replaces_restaurant(live_url):
    async def scenario():
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, live_url, budget=1000)
        async with _client(live_url, token) as mcp:
            await _call(mcp, "add_to_cart", {"dish_id": "D0005"})
            await _call(mcp, "add_to_cart", {"dish_id": "D0013"})
            merged = await _call(
                mcp,
                "edit_cart",
                {
                    "operation": "swap",
                    "expected_version": 2,
                    "dish_id": "D0005",
                    "replacement_dish_id": "D0013",
                },
            )
            assert len(merged["items"]) == 1 and merged["items"][0]["quantity"] == 2
            assert merged["total"] == 572
            changed = await _call(
                mcp,
                "edit_cart",
                {
                    "operation": "replace_cart",
                    "expected_version": 3,
                    "replacement_dish_id": "D0151",
                    "quantity": 1,
                },
            )
            assert changed["restaurant_id"] == "R007" and changed["version"] == 4
            assert [line["dish_id"] for line in changed["items"]] == ["D0151"]
            assert await _call(mcp, "view_cart") == changed

    asyncio.run(scenario())
