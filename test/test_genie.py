import asyncio
from uuid import uuid4

import httpx
import pytest
from test_mcp import _bearer, _call, _client, _issue

from backend.app.commerce.schemas import Constraints
from backend.app.genie import Intent

pytestmark = pytest.mark.postgres


def test_genie_edits_and_confirmation_over_real_mcp(live_server, monkeypatch):
    model_calls = []

    async def classifier(message, cart):
        model_calls.append(message)
        assert set(cart) == {"items", "total"}
        return {
            "Find Dosa Junction 7": Intent(action="search", target="Dosa Junction 7"),
            "Add Idli Sambar": Intent(action="add", target="Idli Sambar"),
            "Find Chaat Hub 1": Intent(action="search", target="Chaat Hub 1"),
            "Add D0005": Intent(action="add", target="D0005"),
            "Make it two": Intent(action="quantity", quantity=2),
            "Preview": Intent(action="preview"),
            "Yes, but change the quantity to one": Intent(
                action="quantity", quantity=1
            ),
            "Preview with egg allergy": Intent(
                action="preview", constraints=Constraints(excluded_allergens=["egg"])
            ),
        }[message]

    async def scenario(url):
        async with httpx.AsyncClient(base_url=url, timeout=30, trust_env=False) as http:
            token = await _issue(http, url)
            peer = await _issue(http, url)
            context = {}

            async def send(message, **fields):
                body = {"message_id": str(uuid4()), "text": message} | context | fields
                response = await http.post(
                    "/api/chat", json=body, headers=_bearer(token)
                )
                assert response.status_code == 200, response.status_code
                data = response.json()
                context["conversation_id"] = data["conversation_id"]
                assert "confirmation_id" not in response.text
                assert "challenge_id" not in response.text
                assert "pending_request_id" not in response.text
                return data

            async with _client(url, token) as mcp:
                assert "empty" in (await send("Make it two"))["message"]
                assert not (await _call(mcp, "view_cart"))["items"]
                injected = await send("Find Dosa Junction 7")
                assert any(
                    row["restaurant"]["restaurant_id"] == "R007"
                    for row in injected["matches"]
                )
                assert all(
                    "description" not in row["restaurant"]
                    for row in injected["matches"]
                )
                options = await send("Find Chaat Hub 1")
                assert any(
                    dish["dish_id"] == "D0005"
                    for row in options["matches"]
                    for dish in row["matching_dishes"]
                )
                initial = await send("Add D0005")
                assert initial["cart"]["total"] == 286
                assert (await _call(mcp, "view_cart")) == initial["cart"]
                budget = await send("Make it two")
                assert budget["approval"] == "budget"
                assert (await _call(mcp, "view_cart"))["total"] == 286
                before = len(model_calls)
                misplaced = await send(
                    "Haan, order kar do", reply_to=budget["reply_id"]
                )
                assert not misplaced["tools"]
                assert (await _call(mcp, "view_cart")) == initial["cart"]
                approved = await send("Haan ji", reply_to=budget["reply_id"])
                assert len(model_calls) == before and approved["cart"]["total"] == 286
                assert (await send("Make it two"))["cart"]["total"] == 572
                old = await send("Preview")
                assert old["approval"] == "order"
                change = await send(
                    "Yes, but change the quantity to one", reply_to=old["reply_id"]
                )
                assert change["cart"]["total"] == 286
                assert not any(row["tool"] == "place_order" for row in change["tools"])
                quote = await send("Preview with egg allergy")
                assert "egg" in quote["preview"]["cart"]["effective_allergens"]
                assert "approval" not in await send("yes", reply_to=old["reply_id"])
                foreign = await http.post(
                    "/api/chat",
                    json=context
                    | {
                        "message_id": str(uuid4()),
                        "text": "yes",
                        "reply_to": quote["reply_id"],
                    },
                    headers=_bearer(peer),
                )
                assert foreign.status_code == 404
                message_id = str(uuid4())
                receipt = await send(
                    "yes", message_id=message_id, reply_to=quote["reply_id"]
                )
                assert receipt == await send(
                    "yes", message_id=message_id, reply_to=quote["reply_id"]
                )
                assert receipt["order"]["total"] == 286
                assert not (await _call(mcp, "view_cart"))["items"]
                assert (
                    await _call(
                        mcp, "track_order", {"order_id": receipt["order"]["order_id"]}
                    )
                )["status"] == "PLACED"

    with live_server(genie_classifier=classifier) as url:
        monkeypatch.setenv("TWIGGY_GENIE_MCP_URL", f"{url}/mcp")
        asyncio.run(scenario(url))


def test_genie_high_value_second_turn(live_server, monkeypatch):
    async def classifier(message, cart):
        return {
            "Preview": Intent(action="preview"),
            "Make it two": Intent(action="quantity", quantity=2),
            "Swap the idli for something less spicy": Intent(
                action="swap_less_spicy", target="Idli Sambar"
            ),
        }[message]

    async def scenario(url):
        async with httpx.AsyncClient(base_url=url, timeout=30, trust_env=False) as http:
            token = await _issue(http, url, budget=2500)
            headers = _bearer(token)

            async def send(text, **fields):
                result = await http.post(
                    "/api/chat",
                    json={"text": text, "message_id": str(uuid4()), **fields},
                    headers=headers,
                )
                assert result.status_code == 200
                return result.json()

            async with _client(url, token) as mcp:
                await _call(mcp, "add_to_cart", {"dish_id": "D0005"})
                await _call(mcp, "add_to_cart", {"dish_id": "D0003"})
                ambiguous = await send("Make it two")
                assert "Which item" in ambiguous["message"]
                assert all(
                    line["quantity"] == 1
                    for line in (await _call(mcp, "view_cart"))["items"]
                )
                changed = await send(
                    "Swap the idli for something less spicy",
                    conversation_id=ambiguous["conversation_id"],
                )
                assert "cart" in changed
                live = await _call(mcp, "view_cart")
                assert live == changed["cart"]
                assert {line["dish_id"] for line in live["items"]} == {"D0003", "D0013"}
                await _call(
                    mcp,
                    "edit_cart",
                    {"operation": "clear", "expected_version": live["version"]},
                )
                await _call(mcp, "add_to_cart", {"dish_id": "D0001", "quantity": 6})
                stale = await send("Preview")
                quote = await send("Preview")
                context = {"conversation_id": quote["conversation_id"]}
                wrong_context = await send(
                    "haan", **context, reply_to=stale["reply_id"]
                )
                assert not wrong_context["tools"]
                rejected, challenge = await asyncio.gather(
                    send(
                        "yes",
                        conversation_id=stale["conversation_id"],
                        reply_to=stale["reply_id"],
                    ),
                    send("Haan!", **context, reply_to=quote["reply_id"]),
                )
                assert rejected["code"] == "STALE_PREVIEW"
                assert challenge["approval"] == "second"
                assert (await _call(mcp, "view_cart"))["total"] == 2058
                wrong = await send("haan", **context, reply_to=quote["reply_id"])
                assert "order" not in wrong
                assert not wrong["tools"]
                assert (await _call(mcp, "view_cart"))["total"] == 2058
                receipt = await send(
                    "Haan, order kar do", **context, reply_to=challenge["reply_id"]
                )
                assert receipt["order"]["total"] == 2058
                assert (await _call(mcp, "view_cart"))["items"] == []

    with live_server(genie_classifier=classifier) as url:
        monkeypatch.setenv("TWIGGY_GENIE_MCP_URL", f"{url}/mcp")
        asyncio.run(scenario(url))


def test_retry_committed_add_and_swap_within_budget(live_server, monkeypatch):
    from mcp import ClientSession

    writes = []
    original = ClientSession.call_tool

    async def lose_first_ack(session, name, arguments=None, **kwargs):
        result = await original(session, name, arguments, **kwargs)
        if name == "add_to_cart":
            writes.append(arguments)
            if len(writes) == 1:
                raise TimeoutError
        return result

    monkeypatch.setattr(ClientSession, "call_tool", lose_first_ack)

    async def classifier(message, cart):
        return {
            "Find Chaat Hub 1": Intent(action="search", target="Chaat Hub 1"),
            "Add D0005": Intent(action="add", target="D0005"),
            "Less spicy": Intent(action="swap_less_spicy"),
        }[message]

    async def scenario(url):
        async with httpx.AsyncClient(base_url=url, timeout=30, trust_env=False) as http:
            token = await _issue(http, url, budget=500)
            http.headers.update(_bearer(token))
            first = await http.post(
                "/api/chat",
                json={"message_id": str(uuid4()), "text": "Find Chaat Hub 1"},
            )
            body = {
                "conversation_id": first.json()["conversation_id"],
                "message_id": str(uuid4()),
                "text": "Add D0005",
            }
            async with _client(url, token) as mcp:
                assert (await http.post("/api/chat", json=body)).status_code == 503
                committed = await _call(mcp, "view_cart")
                assert committed["total"] == 286
                changed = await http.post(
                    "/api/chat", json=body | {"text": "Less spicy"}
                )
                assert changed.status_code == 409
                retry = await http.post("/api/chat", json=body)
                assert (
                    retry.json()["cart"] == committed == await _call(mcp, "view_cart")
                )
                assert len(writes) == 2 and writes[0] == writes[1]
                swap = await http.post(
                    "/api/chat",
                    json=body | {"message_id": str(uuid4()), "text": "Less spicy"},
                )
                actual = await _call(mcp, "view_cart")
                assert actual == swap.json()["cart"]
                assert (
                    actual["total"] == 286 and actual["items"][0]["dish_id"] == "D0013"
                )

    with live_server(genie_classifier=classifier) as url:
        monkeypatch.setenv("TWIGGY_GENIE_MCP_URL", f"{url}/mcp")
        asyncio.run(scenario(url))


def test_ambiguous_edit_records_allergy_before_clarification(
    live_server, monkeypatch, migrated_engine
):
    from sqlalchemy import select

    from backend.app.commerce.models import Order

    async def classifier(message, cart):
        return {
            "Make it two, allergic to peanuts": Intent(
                action="quantity",
                quantity=2,
                constraints=Constraints(excluded_allergens=["peanut"]),
            ),
            "Two idlis": Intent(action="quantity", quantity=2, target="D0005"),
            "Preview": Intent(action="preview"),
        }[message]

    async def scenario(url):
        async with httpx.AsyncClient(base_url=url, timeout=30, trust_env=False) as http:
            token = await _issue(http, url, budget=3000, allergens=[])
            context = {}

            async def send(text, **fields):
                response = await http.post(
                    "/api/chat",
                    headers=_bearer(token),
                    json={
                        "message_id": str(uuid4()),
                        "text": text,
                        **context,
                        **fields,
                    },
                )
                assert response.status_code == 200
                context["conversation_id"] = response.json()["conversation_id"]
                return response.json()

            async with _client(url, token) as mcp:
                for dish in ("D0005", "D0010"):
                    await _call(mcp, "add_to_cart", {"dish_id": dish})
                before = await _call(mcp, "view_cart")
                assert (
                    "Which item"
                    in (await send("Make it two, allergic to peanuts"))["message"]
                )
                flagged = await _call(mcp, "view_cart")
                assert flagged["items"] == before["items"]
                assert flagged["constraints"]["excluded_allergens"] == ["peanut"]
                assert (await send("Two idlis"))["code"] == "ALLERGEN_CONFLICT"
                preview = await send("Preview")
                assert preview["code"] == "ALLERGEN_CONFLICT"
                assert not (await send("yes", reply_to=preview["reply_id"]))["tools"]
                assert await _call(mcp, "view_cart") == flagged
                with migrated_engine.connect() as db:
                    assert db.execute(select(Order)).first() is None

    with live_server(genie_classifier=classifier) as url:
        monkeypatch.setenv("TWIGGY_GENIE_MCP_URL", f"{url}/mcp")
        asyncio.run(scenario(url))


def test_genie_constraint_only_search_returns_eligible_matches(
    live_server, monkeypatch
):
    async def classifier(message, cart):
        return Intent(
            action="search",
            target=None,
            constraints=Constraints(
                diet="veg",
                excluded_allergens=["peanut"],
                max_total=299,
                max_eta_minutes=30,
                min_spice=4,
            ),
        )

    async def scenario(url):
        async with httpx.AsyncClient(base_url=url, timeout=30, trust_env=False) as http:
            token = await _issue(http, url)
            resp = await http.post(
                "/api/chat",
                headers=_bearer(token),
                json={
                    "message_id": str(uuid4()),
                    "text": "something spicy under 300 in 30 minutes",
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            assert any(t["tool"] == "search_restaurants" for t in data["tools"])
            dishes = [d for m in data["matches"] for d in m["matching_dishes"]]
            assert dishes
            assert all(
                d["veg_type"] == "veg"
                and "peanut" not in d["allergens"]
                and d["price"] <= 299
                and d["spice_level"] >= 4
                and d["eta_minutes"] <= 30
                for d in dishes
            )

    with live_server(genie_classifier=classifier) as url:
        monkeypatch.setenv("TWIGGY_GENIE_MCP_URL", f"{url}/mcp")
        asyncio.run(scenario(url))
