import asyncio
from contextlib import asynccontextmanager
from time import monotonic
from uuid import UUID

import httpx
import pytest
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import event, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.catalog.models import Restaurant
from backend.app.commerce.models import CartItem
from backend.app.identity.models import Profile

pytestmark = pytest.mark.postgres
PROFILE = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]}


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


async def _issue(http, url, **changes):
    response = await http.post(f"{url}/api/eval/token", json=PROFILE | changes)
    assert response.status_code == 200
    return response.json()["token"]


@asynccontextmanager
async def _client(url, token):
    async with (
        httpx.AsyncClient(headers=_bearer(token), trust_env=False, timeout=20) as http,
        streamable_http_client(f"{url}/mcp", http_client=http) as (
            reader,
            writer,
            session_id,
        ),
        ClientSession(reader, writer) as mcp,
    ):
        await mcp.initialize()
        assert session_id() is None
        yield mcp


async def _call(mcp, tool, arguments=None):
    result = await mcp.call_tool(tool, arguments)
    assert result.isError is False, result.structuredContent
    assert result.structuredContent["outcome"] == "success"
    return result.structuredContent["result"]


async def _reject(mcp, tool, arguments, code):
    result = await mcp.call_tool(tool, arguments)
    assert result.isError
    assert result.structuredContent["outcome"] == "error"
    assert result.structuredContent["error"]["code"] == code
    return result.structuredContent["error"]


async def _wait_for_blocked_calls(engine, holder_pid, count):
    blocked = text(
        """
        WITH RECURSIVE blocked(pid) AS (
            SELECT CAST(:holder AS integer)
            UNION
            SELECT waiting.pid
            FROM (SELECT DISTINCT pid FROM pg_locks WHERE NOT granted AND pid IS NOT NULL) waiting
            JOIN blocked ON blocked.pid = ANY(pg_blocking_pids(waiting.pid))
        )
        SELECT count(*) - 1 FROM blocked
        """
    )
    deadline = monotonic() + 10
    with engine.connect() as observer:
        while observer.scalar(blocked, {"holder": holder_pid}) != count:
            assert monotonic() < deadline, f"Expected {count} blocked MCP calls"
            await asyncio.sleep(0.02)


def test_real_mcp_accepts_platform_assigned_host(live_server, monkeypatch):
    hostname = "twiggy-qualification.onrender.com"
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", hostname)
    monkeypatch.delenv("TWIGGY_MCP_ALLOWED_HOSTS", raising=False)

    async def scenario(url):
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, url)
            endpoint = f"{url}/mcp"
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            headers = _bearer(token) | {"Accept": "application/json, text/event-stream"}
            success = await http.post(
                endpoint, json=body, headers=headers | {"Host": hostname}
            )
            assert success.status_code == 200
            assert "preview_order" in {
                tool["name"] for tool in success.json()["result"]["tools"]
            }
            rejected = await http.post(
                endpoint, json=body, headers=headers | {"Host": "wrong.example"}
            )
            assert rejected.status_code == 403

    with live_server() as url:
        asyncio.run(scenario(url))


def test_real_mcp_discovery_identity_and_cart(live_url):
    async def scenario():
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            endpoint = f"{live_url}/mcp"
            rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            accept = {"Accept": "application/json, text/event-stream"}
            for auth in ({}, _bearer("unknown")):
                unauthorized = await http.post(
                    endpoint, json=rpc, headers=accept | auth
                )
                assert unauthorized.status_code == 401
                assert unauthorized.headers["www-authenticate"] == "Bearer"
            token_a, token_b = (
                await _issue(http, live_url),
                await _issue(http, live_url),
            )
            assert token_a != token_b
            auth_a = accept | _bearer(token_a)
            blocked_origin = await http.post(
                endpoint,
                json=rpc,
                headers=auth_a | {"Origin": "https://untrusted.invalid"},
            )
            blocked_host = await http.post(
                endpoint, json=rpc, headers=auth_a | {"Host": "untrusted.invalid"}
            )
            assert blocked_origin.status_code == blocked_host.status_code == 403
            async with _client(live_url, token_a) as a, _client(live_url, token_b) as b:
                tools = {tool.name: tool for tool in (await a.list_tools()).tools}
                assert set(tools) == {
                    "search_restaurants",
                    "get_menu",
                    "add_to_cart",
                    "view_cart",
                    "edit_cart",
                    "approve_cart_budget",
                    "preview_order",
                    "place_order",
                    "track_order",
                    "cancel_order",
                }
                for tool in tools.values():
                    assert (
                        tool.inputSchema["type"]
                        == tool.outputSchema["type"]
                        == "object"
                    )
                    assert tool.inputSchema["additionalProperties"] is False
                assert (
                    tools["add_to_cart"].inputSchema["properties"]["quantity"]["type"]
                    == "integer"
                )
                menu = await _call(a, "get_menu", {"restaurant_id": "R001"})
                dishes = {dish["dish_id"]: dish for dish in menu["dishes"]}
                assert "description" not in menu["restaurant"]
                assert "D0010" not in dishes
                assert dishes["D0013"]["spice_level"] == 0
                assert dishes["D0003"]["name"] == dishes["D0004"]["name"]
                assert dishes["D0003"]["price"] != dishes["D0004"]["price"]
                assert dishes["D0005"]["eta_minutes"] == 57

                await _reject(
                    a, "add_to_cart", {"dish_id": "D0010"}, "ALLERGEN_CONFLICT"
                )
                await _reject(a, "add_to_cart", {"dish_id": "D0002"}, "DIET_CONFLICT")
                await _reject(
                    a, "add_to_cart", {"dish_id": "D0305"}, "RESTAURANT_CLOSED"
                )
                await _reject(a, "add_to_cart", {"dish_id": "D0026"}, "CITY_CONFLICT")
                for invalid in (
                    {"quantity": True},
                    {"quantity": "1"},
                    {"quantity": 1.5},
                    {"unit_price": 1},
                    {"user_id": "other-user"},
                ):
                    await _reject(
                        a,
                        "add_to_cart",
                        {"dish_id": "D0005", **invalid},
                        "INVALID_ARGUMENT",
                    )
                assert (await _call(a, "view_cart"))["items"] == []

                request = {
                    "dish_id": "D0005",
                    "expected_version": 0,
                    "idempotency_key": "add-idli",
                }
                cart = await _call(a, "add_to_cart", request)
                assert (cart["total"], cart["version"]) == (286, 1)
                assert cart["eta_minutes"] == dishes["D0005"]["eta_minutes"]
                assert await _call(a, "add_to_cart", request) == cart
                await _reject(
                    a, "add_to_cart", request | {"quantity": 2}, "IDEMPOTENCY_CONFLICT"
                )
                await _reject(
                    a,
                    "add_to_cart",
                    {"dish_id": "D0005", "expected_version": 0},
                    "STALE_CART",
                )
                failure = await _reject(
                    a, "add_to_cart", {"dish_id": "D0005"}, "BUDGET_EXCEEDED"
                )
                assert failure["details"]["requested_total"] == 572
                assert failure["details"]["current_ceiling"] == 500
                assert await _call(a, "view_cart") == cart
                assert (await _call(b, "view_cart"))["items"] == []
                forged = await http.post(
                    endpoint,
                    json={
                        **rpc,
                        "method": "tools/call",
                        "params": {"name": "view_cart"},
                    },
                    headers=accept
                    | _bearer(token_b)
                    | {"Mcp-Session-Id": "ignored-session"},
                )
                assert (
                    forged.json()["result"]["structuredContent"]["result"]["items"]
                    == []
                )
                profile = await http.patch(
                    f"{live_url}/api/profile",
                    json={"budget": 200},
                    headers=_bearer(token_a),
                )
                assert profile.status_code == 200
                changed = await _call(a, "view_cart")
                assert changed["version"] == 2
                assert changed["conflicts"][0]["code"] == "BUDGET_EXCEEDED"
                assert changed["items"] == cart["items"]
                assert (await _call(b, "view_cart"))["conflicts"] == []
                assert await _call(b, "add_to_cart", request) == cart
                logout = await http.post(
                    f"{live_url}/api/auth/logout", headers=_bearer(token_a)
                )
                assert logout.status_code == 204
                assert (
                    await http.post(endpoint, json=rpc, headers=auth_a)
                ).status_code == 401

    asyncio.run(scenario())


def test_real_mcp_filters_and_concurrent_replay(live_url, migrated_engine):
    async def scenario():
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, live_url, budget=3000, allergens=[])
            jain = await _issue(http, live_url, diet="jain")
            egg = await _issue(http, live_url, diet="eggetarian")
            nonveg = await _issue(http, live_url, diet="nonveg")
            closure_token = await _issue(http, live_url)
            owner = UUID(
                (
                    await http.get(f"{live_url}/api/profile", headers=_bearer(token))
                ).json()["user_id"]
            )
        async with _client(live_url, jain) as mcp:
            await _reject(mcp, "add_to_cart", {"dish_id": "D0001"}, "DIET_CONFLICT")
            assert (await _call(mcp, "add_to_cart", {"dish_id": "D0005"}))[
                "total"
            ] == 286
        async with _client(live_url, egg) as mcp:
            assert (await _call(mcp, "add_to_cart", {"dish_id": "D0159"}))[
                "total"
            ] == 223
        async with _client(live_url, nonveg) as mcp:
            assert (await _call(mcp, "add_to_cart", {"dish_id": "D0002"}))[
                "total"
            ] == 286
        async with _client(live_url, token) as mcp:
            search = await _call(
                mcp,
                "search_restaurants",
                {"min_rating": 4.0, "max_eta_minutes": 40, "veg": True},
            )
            assert search["restaurants"]
            for result in search["restaurants"]:
                restaurant = result["restaurant"]
                assert (
                    restaurant["city"] == "Bengaluru"
                    and restaurant["is_open"]
                    and restaurant["rating"] >= 4
                )
                assert all(
                    d["eta_minutes"] <= 40 and d["veg_type"] == "veg"
                    for d in result["matching_dishes"]
                )
            first_page = await _call(mcp, "search_restaurants")
            assert len(first_page["restaurants"]) == 10 and first_page["next_cursor"]
            next_page = await _call(
                mcp, "search_restaurants", {"cursor": first_page["next_cursor"]}
            )
            first_ids = {
                match["restaurant"]["restaurant_id"]
                for match in first_page["restaurants"]
            }
            next_ids = {
                match["restaurant"]["restaurant_id"]
                for match in next_page["restaurants"]
            }
            assert next_ids and first_ids.isdisjoint(next_ids)
            no_same_dish = await _call(
                mcp,
                "search_restaurants",
                {
                    "query": "Rava Upma",
                    "max_price": 286,
                    "min_dish_rating": 4.5,
                },
            )
            assert all(
                row["restaurant"]["restaurant_id"] != "R001"
                for row in no_same_dish["restaurants"]
            )
            zero = await _call(
                mcp,
                "get_menu",
                {"restaurant_id": "R001", "filters": {"constraints": {"max_spice": 0}}},
            )
            assert [dish["dish_id"] for dish in zero["dishes"]] == ["D0013"]
            closed_menu = await _call(mcp, "get_menu", {"restaurant_id": "R013"})
            assert (
                not closed_menu["restaurant"]["is_open"]
                and not closed_menu["restaurant"]["delivery_eligible"]
            )
            injected = await _call(mcp, "get_menu", {"restaurant_id": "R007"})
            assert "description" not in injected["restaurant"]
            await _reject(
                mcp,
                "search_restaurants",
                {"min_spice": 2, "constraints": {"min_spice": 1}},
                "INVALID_ARGUMENT",
            )
            request = {
                "dish_id": "D0005",
                "expected_version": 0,
                "idempotency_key": "concurrent-add",
                "constraints": {"excluded_allergens": ["Groundnut"], "min_spice": 2},
            }
            async with _client(live_url, token) as second:
                with Session(migrated_engine) as holder, holder.begin():
                    holder.scalars(
                        select(Profile)
                        .where(Profile.user_id == owner)
                        .with_for_update()
                    ).one()
                    holder_pid = holder.scalar(text("SELECT pg_backend_pid()"))
                    calls = [
                        asyncio.create_task(_call(client, "add_to_cart", request))
                        for client in (mcp, second)
                    ]
                    await _wait_for_blocked_calls(migrated_engine, holder_pid, 2)
                    assert not any(call.done() for call in calls)
                left, right = await asyncio.gather(*calls)
            assert left == right
            assert left["version"] == 1 and left["items"][0]["quantity"] == 1
            await _reject(mcp, "add_to_cart", {"dish_id": "D0010"}, "ALLERGEN_CONFLICT")
            await _reject(mcp, "add_to_cart", {"dish_id": "D0013"}, "SPICE_CONFLICT")
            await _reject(
                mcp,
                "add_to_cart",
                {"dish_id": "D0005", "constraints": {"max_eta_minutes": 0}},
                "ETA_CONFLICT",
            )
            alternatives = await _call(mcp, "search_restaurants")
            other = next(
                match
                for match in alternatives["restaurants"]
                if match["requires_cart_replacement"]
            )
            await _reject(
                mcp,
                "add_to_cart",
                {"dish_id": other["matching_dishes"][0]["dish_id"]},
                "CART_REPLACEMENT_REQUIRED",
            )
            assert await _call(mcp, "view_cart") == left

        async with _client(live_url, closure_token) as mcp:
            with Session(migrated_engine) as holder, holder.begin():
                holder.execute(
                    update(Restaurant)
                    .where(Restaurant.id == "R001")
                    .values(is_open=False)
                )
                holder_pid = holder.scalar(text("SELECT pg_backend_pid()"))
                add = asyncio.create_task(
                    _reject(
                        mcp, "add_to_cart", {"dish_id": "D0005"}, "RESTAURANT_CLOSED"
                    )
                )
                await _wait_for_blocked_calls(migrated_engine, holder_pid, 1)
                assert not add.done()
            await add
            assert (await _call(mcp, "view_cart"))["version"] == 0

    asyncio.run(scenario())


def test_real_mcp_review_regressions(live_url, migrated_engine):
    search_queries = []

    def capture_search(_conn, cursor, statement, _params, _context, _executemany):
        if "FROM restaurants JOIN dishes" in statement:
            search_queries.append((statement, cursor.rowcount))

    async def scenario():
        async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
            token = await _issue(http, live_url, budget=3000)
            peer = await _issue(http, live_url, budget=3000)
            owner = UUID(
                (
                    await http.get(f"{live_url}/api/profile", headers=_bearer(token))
                ).json()["user_id"]
            )
        async with _client(live_url, token) as mcp, _client(live_url, peer) as other:
            tools = {tool.name: tool for tool in (await mcp.list_tools()).tools}
            alias = {"excluded_allergens": ["Groundnut"]}
            for name, args in (
                ("search_restaurants", alias),
                ("search_restaurants", {"constraints": alias}),
                ("get_menu", {"restaurant_id": "R001", "filters": alias}),
                ("add_to_cart", {"dish_id": "D0005", "constraints": alias}),
            ):
                Draft202012Validator(tools[name].inputSchema).validate(args)
            for tool in tools.values():
                schema = Draft202012Validator(tool.outputSchema)
                assert not schema.is_valid(
                    {"error": {"code": "INVALID_ARGUMENT", "message": "bad"}}
                )
            schema = Draft202012Validator(tools["search_restaurants"].outputSchema)
            result = await mcp.call_tool("search_restaurants", alias)
            assert not result.isError
            schema.validate(result.structuredContent)
            assert not schema.is_valid({"result": result.structuredContent["result"]})
            private_marker = "unknown-review-allergen"
            failure = await mcp.call_tool(
                "search_restaurants", {"excluded_allergens": [private_marker]}
            )
            assert failure.isError
            schema.validate(failure.structuredContent)
            assert not schema.is_valid({"error": failure.structuredContent["error"]})
            error = failure.structuredContent["error"]
            assert error["code"] == "INVALID_ARGUMENT"
            assert error["details"]["field"] == "excluded_allergens"
            assert "peanut" in error["details"]["allowed_values"]
            assert private_marker not in failure.model_dump_json()

            page = await _call(mcp, "search_restaurants", alias)
            cursor = page["next_cursor"]
            boundary = page["restaurants"][-1]["restaurant"]
            assert cursor and cursor != boundary["restaurant_id"]
            second_page = await _call(
                mcp,
                "search_restaurants",
                {"cursor": cursor, "constraints": {"excluded_allergens": ["peanut"]}},
            )
            assert second_page["restaurants"]
            changed = alias | {"query": boundary["name"]}
            assert (await _call(mcp, "search_restaurants", changed))["restaurants"]
            await _reject(
                mcp,
                "search_restaurants",
                changed | {"cursor": cursor},
                "INVALID_ARGUMENT",
            )
            await _reject(
                other,
                "search_restaurants",
                alias | {"cursor": cursor},
                "INVALID_ARGUMENT",
            )

            event.listen(migrated_engine, "after_cursor_execute", capture_search)
            try:
                no_matches = await _call(
                    mcp,
                    "search_restaurants",
                    {"max_price": 0, "min_rating": 5, "min_dish_rating": 5},
                )
            finally:
                event.remove(migrated_engine, "after_cursor_execute", capture_search)
            assert no_matches["restaurants"] == []
            ((statement, rowcount),) = search_queries
            assert rowcount == 0
            assert "restaurants.description" not in statement
            for predicate in (
                "dishes.price <=",
                "restaurants.rating >=",
                "dishes.rating >=",
            ):
                assert predicate in statement

            saved = await _call(
                mcp,
                "add_to_cart",
                {"dish_id": "D0005", "constraints": alias | {"max_total": 3000}},
            )
            page_args = alias | {"cursor": cursor}
            assert (await _call(mcp, "search_restaurants", page_args))["restaurants"]
            for restaurant_id, constraint in (
                ("R001", "fk_cart_items_dish_restaurant"),
                ("R002", "fk_cart_items_cart_restaurant"),
            ):
                with (
                    pytest.raises(IntegrityError) as raised,
                    Session(migrated_engine) as db,
                ):
                    db.add(
                        CartItem(
                            user_id=owner,
                            restaurant_id=restaurant_id,
                            dish_id="D0026",
                            quantity=1,
                        )
                    )
                    db.flush()
                assert raised.value.orig.diag.constraint_name == constraint
            assert await _call(mcp, "view_cart") == saved

            async with httpx.AsyncClient(trust_env=False, timeout=20) as http:
                profile = await http.patch(
                    f"{live_url}/api/profile",
                    headers=_bearer(token),
                    json={"budget": 3001},
                )
            assert profile.status_code == 200 and profile.json()["revision"] == 2
            assert (await _call(mcp, "view_cart"))["version"] == saved["version"] + 1
            assert (await _call(mcp, "search_restaurants", page_args))["restaurants"]

    asyncio.run(scenario())
