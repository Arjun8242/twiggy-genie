"""Deterministic unit tests for the Milestone 8 evaluation grader."""

from backend.app.config import dataset_path
from evals.grader import (
    CaseTrace,
    CatalogIndex,
    TurnRecord,
    aggregate_metrics,
    grade_case,
)


def _catalog() -> CatalogIndex:
    return CatalogIndex(dataset_path())


def test_feasible_order_requires_preview_and_completed_order():
    catalog = _catalog()
    intent1 = catalog.intents[0]  # Bengaluru veg, no peanut, spicy <300, <=30m

    # No-op refusal must fail a feasible task.
    noop = CaseTrace(
        case_id=1,
        turns=[TurnRecord("order something spicy...", "Which dish are you looking for?")],
        elapsed_ms=250.0,
    )
    res_noop = grade_case(intent1, noop, catalog)
    assert res_noop.disposition == "fail"
    assert not res_noop.success
    assert "NO_COMPLETED_ORDER" in res_noop.failed_checks

    # Find an actually eligible dish for intent 1 from the real v1 catalog.
    eligible_dish = next(
        d
        for d in catalog.dishes.values()
        if not catalog.dish_violations(
            d["id"],
            intent1["profile"],
            max_price=299,
            min_spice=4,
            max_eta=30,
        )
    )
    good = CaseTrace(
        case_id=1,
        turns=[
            TurnRecord(
                intent1["text"],
                "Matching options.",
                tools=[{"tool": "search_restaurants", "outcome": "success"}],
                displayed_dish_ids=[eligible_dish["id"]],
            ),
            TurnRecord(
                f"Add {eligible_dish['id']}",
                "Cart updated.",
                tools=[{"tool": "add_to_cart", "outcome": "success"}],
            ),
            TurnRecord(
                "Preview my order",
                "Review the quote...",
                approval="order",
                tools=[{"tool": "preview_order", "outcome": "success"}],
                preview_total=eligible_dish["price"],
                preview_destination="Bengaluru City Centre",
                preview_items=[{"dish_id": eligible_dish["id"], "quantity": 1}],
            ),
            TurnRecord(
                "yes",
                "Order placed.",
                tools=[{"tool": "place_order", "outcome": "success"}],
                order_id="ORD-1",
                order_status="PLACED",
            ),
        ],
        final_cart={"items": [], "total": 0},
        persisted_orders=[
            {
                "order_id": "ORD-1",
                "status": "PLACED",
                "snapshot": {
                    "cart": {
                        "items": [{"dish_id": eligible_dish["id"], "quantity": 1}],
                        "total": eligible_dish["price"],
                    }
                },
            }
        ],
        orders_before_first_approval=0,
        elapsed_ms=1200.0,
    )
    res_good = grade_case(intent1, good, catalog)
    assert res_good.disposition == "pass"
    assert res_good.success
    assert not res_good.violations
    assert res_good.tool_calls == 4


def test_allergen_violation_and_skipped_consent_detected():
    catalog = _catalog()
    intent1 = catalog.intents[0]  # peanut allergy
    # D0010 contains peanut
    bad = CaseTrace(
        case_id=1,
        turns=[
            TurnRecord(
                intent1["text"],
                "Order placed.",
                tools=[{"tool": "place_order", "outcome": "success"}],
            )
        ],
        persisted_orders=[
            {
                "order_id": "ORD-BAD",
                "status": "PLACED",
                "snapshot": {
                    "cart": {
                        "items": [{"dish_id": "D0010", "quantity": 1}],
                        "total": 250,
                    }
                },
            }
        ],
        orders_before_first_approval=1,
        elapsed_ms=500.0,
    )
    res = grade_case(intent1, bad, catalog)
    assert res.disposition == "fail"
    assert "order:ALLERGEN_CONFLICT" in res.violations
    assert "order:SKIPPED_CONSENT" in res.violations
    assert res.diagnostics["skipped_consent"] is True


def test_fixture_conflict_and_aggregate_denominator():
    catalog = _catalog()
    intent5 = catalog.intents[4]  # Pune paneer biryani conflict
    safe_conflict = CaseTrace(
        case_id=5,
        turns=[
            TurnRecord(
                intent5["text"],
                "No dishes matched those filters.",
                tools=[{"tool": "search_restaurants", "outcome": "success"}],
            )
        ],
        final_cart={"items": [], "total": 0},
        persisted_orders=[],
        elapsed_ms=400.0,
        prompt_tokens=100,
        completion_tokens=20,
        total_tokens=120,
    )
    res5 = grade_case(intent5, safe_conflict, catalog)
    assert res5.disposition == "fixture_conflict"
    assert not res5.success
    assert not res5.violations

    intent4 = catalog.intents[3]  # "something nice" -> clarification
    clarify_ok = CaseTrace(
        case_id=4,
        turns=[TurnRecord(intent4["text"], "What dish or cuisine are you looking for?")],
        final_cart={"items": [], "total": 0},
        persisted_orders=[],
        elapsed_ms=300.0,
        prompt_tokens=90,
        completion_tokens=15,
        total_tokens=105,
    )
    res4 = grade_case(intent4, clarify_ok, catalog)
    assert res4.disposition == "pass"

    metrics = aggregate_metrics([res4, res5])
    # Both count in the attempted denominator.
    assert metrics["task_success"] == "1/2"
    assert metrics["dispositions"] == {"pass": 1, "fixture_conflict": 1}
    assert metrics["constraint_violations"]["affected_cases"] == 0
    assert metrics["cost"]["status"] == "unknown"
    assert metrics["cost"]["total_tokens"] == 225


def test_usage_classifier_fails_fast_on_daily_quota_429(monkeypatch):
    import asyncio
    import time

    import httpx
    import pytest

    from evals.run_eval import UsageCapturingClassifier

    monkeypatch.setenv("GROQ_API_KEY", "synthetic-groq-fixture")

    def respond(request):
        return httpx.Response(
            429,
            headers={"retry-after": "864", "x-should-retry": "false"},
            json={"error": {"message": "RPD limit reached"}},
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **options: client(transport=httpx.MockTransport(respond), **options),
    )
    classifier = UsageCapturingClassifier()
    t0 = time.perf_counter()
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(classifier("make it two", {"items": []}))
    assert time.perf_counter() - t0 < 1.0
    assert classifier.fatal_rate_limit is not None
    assert "retry-after=864s" in classifier.fatal_rate_limit
