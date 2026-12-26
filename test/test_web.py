import os
from uuid import uuid4

import pytest
from sqlalchemy import select

from backend.app.commerce.models import CartItem, Order
from backend.app.genie import Intent, groq_intent

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("hinglish", [False, True], ids=["english", "hinglish"])
def test_browser_checkout(live_server, migrated_engine, monkeypatch, hinglish):
    pw = pytest.importorskip("playwright.sync_api")
    search = "Chaat Hub 1 dikhao" if hinglish else "Find Chaat Hub 1"
    double = "Isko do kar do" if hinglish else "Make it two"
    edit = "Haan, lekin ek hi rehne do" if hinglish else "Yes, but make it one"

    async def classifier(message, cart):
        if os.getenv("TWIGGY_LIVE_GROQ") == "1":
            return await groq_intent(message, cart)
        return {
            search: Intent(action="search", target="Chaat Hub 1"),
            double: Intent(action="quantity", quantity=2),
            edit: Intent(action="quantity", quantity=1),
        }[message]

    def orders():
        with migrated_engine.connect() as db:
            return db.scalars(select(Order.id)).all()

    with (
        live_server(genie_classifier=classifier) as url,
        pw.sync_playwright() as driver,
    ):
        monkeypatch.setenv("TWIGGY_GENIE_MCP_URL", url + "/mcp")
        browser = driver.chromium.launch(channel=os.getenv("TWIGGY_BROWSER"))
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(error.name))
        page.set_default_timeout(15000)
        expect = pw.expect
        expect.set_options(timeout=15000)
        username = uuid4().hex

        def login(tab, signup=False):
            tab.goto(url)
            if signup:
                tab.locator("#toggle").click()
                tab.locator('[name="allergens"]').fill("peanut")
            tab.locator('[name="username"]').fill(username)
            tab.locator('[name="password"]').fill("synthetic browser passphrase")
            tab.locator("#save").click()
            expect(tab.locator("#cart")).to_contain_text("empty" if signup else "286")

        def send(text):
            page.get_by_label("Message Genie").fill(text)
            page.get_by_label("Message Genie").press("Enter")
            expect(page.locator("#composer")).not_to_have_attribute("inert", "")

        login(page, True)
        for width in (375, 768, 1024, 1440):
            page.set_viewport_size({"width": width, "height": 880})
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.evaluate(
                "Array.from(document.images).every(i => i.naturalWidth)"
            )
            expect(page.locator("#composer")).to_be_in_viewport()
            if width < 1100:
                page.locator("#hamburger").click()
                expect(page.locator("#profile")).to_be_in_viewport()
                page.keyboard.press("Escape")
                page.locator("#basket").click()
                expect(page.locator("#preview")).to_be_in_viewport()
                page.locator("#closeCart").click()
        page.locator("#fresh").click()
        cart = page.locator("#cart")
        decision = page.locator("#decision")
        page.locator("#profile").click()
        page.locator("summary").click()
        page.locator('[name="label"]').fill("Home <b>North</b>")
        page.locator("#save").click()
        expect(page.locator("#account")).not_to_be_visible()
        send("Add D0010")
        expect(page.locator("article").last).to_contain_text("add_to_cart error")
        expect(cart).to_contain_text("empty")
        send(search)
        if hinglish:
            expect(page.locator("article").last).to_contain_text("Yeh options")
        dish = page.locator(".dish").filter(has_text="D0005")
        expect(dish).to_contain_text("Spice")
        dish.get_by_text("Add", exact=True).click()
        expect(cart).to_contain_text("Total ₹286")
        send(double)
        expect(decision).to_contain_text("Temporary budget")
        expect(page.locator("article").last).to_contain_text("₹572")
        expect(cart).to_contain_text("Total ₹286")
        decision.locator("input").fill("600")
        decision.get_by_text("Approve budget").click()
        expect(cart).to_contain_text("Budget ₹600")
        send(double)
        expect(cart).to_contain_text("Total ₹572")
        page.locator("#preview").click()
        expect(decision).to_contain_text("Home <b>North</b>")
        expect(decision).to_contain_text("Total ₹572")
        send(edit)
        expect(cart).to_contain_text("Total ₹286")
        expect(decision).to_be_empty()
        assert not orders()
        if hinglish:
            send("Haan")
            assert not orders()
            page.locator("#preview").click()
            expect(decision).to_contain_text("Confirm order")
            send("Nahi")
            expect(decision).to_be_empty()
            assert not orders()
        page.locator("#preview").click()
        expect(decision).to_contain_text("Confirm order")

        other = browser.new_page(viewport={"width": 390, "height": 800})
        login(other)
        assert other.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert (
            other.evaluate(
                """async id => (await fetch('/api/state?conversation_id='+id,
            {headers:{Authorization:'Bearer '+sessionStorage.token}})).status""",
                page.evaluate("sessionStorage.conversation"),
            )
            == 404
        )
        other.locator("#basket").click()
        other.locator("#preview").click()
        expect(other.locator("#decision")).to_contain_text("Confirm order")
        expect(decision).to_be_empty()
        page.locator("#preview").click()
        expect(decision).to_contain_text("Total ₹286")
        expect(other.locator("#decision")).to_be_empty()

        # Drop the entire HTTP reply only after the real placement completes.
        def lose_receipt(route):
            response = route.fetch()
            assert response.ok
            route.abort()

        page.route("**/api/chat", lose_receipt, times=1)
        if hinglish:
            # A lost response intentionally leaves the composer blocked until recovery.
            page.get_by_label("Message Genie").fill("Haan, order kar do!")
            page.get_by_label("Message Genie").press("Enter")
        else:
            decision.get_by_text("Confirm order").click()
        expect(page.locator("#retry")).to_be_visible()
        assert len(orders()) == 1
        page.reload()
        expect(page.locator("article")).to_contain_text(
            "Order place ho gaya" if hinglish else "Order placed"
        )
        expect(page.locator("#tracking")).to_contain_text(orders()[0])
        expect(page.locator("#tracking")).to_contain_text("Cancellation")
        expect(cart).to_contain_text("empty")
        expect(cart).to_contain_text("Budget ₹500")
        # An idle second session picks up the checkout when the tab regains focus.
        other.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(other.locator("#cart")).to_contain_text("empty")
        assert len(orders()) == 1
        with migrated_engine.connect() as db:
            assert db.execute(select(CartItem)).first() is None
        assert not errors
        browser.close()


def test_stream_and_high_value_approval(live_server, migrated_engine, monkeypatch):
    import asyncio
    from threading import Event

    pw = pytest.importorskip("playwright.sync_api")
    release = Event()

    async def classifier(message, cart):
        assert message == "Make it six"
        assert await asyncio.to_thread(release.wait, 15)
        return Intent(action="quantity", quantity=6)

    with (
        live_server(genie_classifier=classifier) as url,
        pw.sync_playwright() as driver,
    ):
        monkeypatch.setenv("TWIGGY_GENIE_MCP_URL", url + "/mcp")
        browser = driver.chromium.launch(channel=os.getenv("TWIGGY_BROWSER"))
        page = browser.new_page()
        page.clock.install()
        reads = []
        page.on(
            "request",
            lambda req: reads.append(req.url) if "/api/state" in req.url else None,
        )
        page.goto(url)
        page.locator("#toggle").click()
        page.locator('[name="username"]').fill(uuid4().hex)
        page.locator('[name="password"]').fill("synthetic browser passphrase")
        page.locator('[name="budget"]').fill("2500")
        page.locator("#save").click()
        expect = pw.expect
        expect.set_options(timeout=15000)
        cart = page.locator("#cart")
        expect(cart).to_contain_text("empty")
        message = page.get_by_label("Message Genie")
        message.fill("Show menu R001")
        message.press("Enter")
        dish = page.locator(".dish").filter(has_text="D0001")
        dish.get_by_text("Add", exact=True).click()
        expect(cart).to_contain_text("Total ₹343")
        before = len(reads)
        page.clock.fast_forward(30000)
        assert len(reads) == before
        message.fill("Make it six")
        message.press("Enter")
        # The first redacted event must render while classification is still blocked.
        try:
            expect(page.locator("article").last).to_contain_text("view_cart success")
            expect(cart).to_contain_text("Total ₹343")
        finally:
            release.set()
        expect(cart).to_contain_text("Total ₹2058")
        page.locator("#preview").click()
        page.get_by_text("Confirm order", exact=True).click()
        again = page.get_by_role("button", name="Confirm again")
        expect(again).to_contain_text("2058")
        expect(page.locator("article").last).to_contain_text("₹2058")
        before = len(reads)
        page.clock.fast_forward(8000)
        assert len(reads) == before
        with page.expect_response("**/api/state*"):
            page.clock.fast_forward(2000)
        assert len(reads) == before + 1
        with migrated_engine.connect() as db:
            assert db.execute(select(Order)).first() is None
        again.click()
        expect(page.locator("#tracking")).to_contain_text("2058")
        with page.expect_response("**/api/state*"):
            page.clock.fast_forward(10000)
        expect(cart).to_contain_text("empty")
        with migrated_engine.connect() as db:
            assert len(db.scalars(select(Order.id)).all()) == 1
        expect(page.locator("#thread")).not_to_contain_text("challenge_id")
        expect(page.locator("#thread")).not_to_contain_text("confirmation_id")
        page.locator("#logout").click()
        expect(page.locator("#save")).to_be_visible()
        assert page.evaluate("sessionStorage.length") == 0
        browser.close()


def test_stream_rejects_stale_edits_and_foreign_sessions(live_url, monkeypatch):
    import json

    import httpx
    from test_mcp import PROFILE, _bearer

    monkeypatch.setenv("TWIGGY_GENIE_MCP_URL", live_url + "/mcp")
    with httpx.Client(base_url=live_url, timeout=30, trust_env=False) as http:
        assert http.get("/api/state").status_code == 401

        def issue():
            return _bearer(http.post("/api/eval/token", json=PROFILE).json()["token"])

        owner, peer = issue(), issue()
        context = {}

        def turn(text, version, headers=owner):
            response = http.post(
                "/api/chat",
                headers={**headers, "Accept": "application/x-ndjson"},
                json={
                    **context,
                    "message_id": str(uuid4()),
                    "text": text,
                    "cart_version": version,
                },
            )
            if headers is peer:
                assert response.status_code == 404
                return
            assert response.status_code == 200
            events = [json.loads(line) for line in response.iter_lines()]
            assert events[0] == {"started": True}
            for event in events[1:-1]:
                assert set(event["tool"]) == {"tool", "outcome"}
            result = events[-1]["result"]
            context["conversation_id"] = result["conversation_id"]
            return result

        cart = turn("Add D0005", 0)["cart"]
        turn("Remove D0005", cart["version"], peer)
        assert http.get("/api/state", headers=peer).json()["cart"]["items"] == []
        assert turn("Remove D0005", 0)["code"] == "STALE_CART"
        budget_prompt = turn("Set quantity of D0005 to 2", cart["version"])
        assert budget_prompt["approval"] == "budget"
        assert "₹572" in budget_prompt["message"]
        assert "â‚¹" not in budget_prompt["message"]
        assert (
            turn("Replace with D0010", cart["version"])["code"] == "ALLERGEN_CONFLICT"
        )
        assert http.get("/api/state", headers=owner).json()["cart"] == cart
        replaced = turn("Replace with D0013", cart["version"])["cart"]
        assert [item["dish_id"] for item in replaced["items"]] == ["D0013"]
        assert turn("Remove D0013", replaced["version"])["cart"]["items"] == []
