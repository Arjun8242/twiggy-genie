import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from time import monotonic, sleep
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.identity import routes
from backend.app.identity.models import AuthToken, Profile, User
from backend.app.main import create_app

pytestmark = pytest.mark.postgres
EVAL_PROFILE = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]}
PASSWORD = "milestone-test-fictional-password"


@pytest.fixture
def client(migrated_engine):
    with TestClient(create_app(migrated_engine)) as api:
        yield api


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def eval_token(client, payload=None):
    response = client.post(
        "/api/eval/token", json=EVAL_PROFILE if payload is None else payload
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert set(response.json()) == {"token"}
    return response.json()["token"]


def profile(client, token):
    response = client.get("/api/profile", headers=bearer(token))
    assert response.status_code == 200
    return response.json()


def test_signup_login_and_logout(client, migrated_engine, caplog):
    caplog.set_level("INFO")
    credentials = {"username": "TestUser", "password": PASSWORD}
    signup = client.post("/api/auth/signup", json=credentials | EVAL_PROFILE)
    assert signup.status_code == 201
    first = signup.json()["token"]
    duplicate = client.post(
        "/api/auth/signup", json=credentials | EVAL_PROFILE | {"username": "testuser"}
    )
    assert duplicate.status_code == 409
    login = client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200
    second = login.json()["token"]
    assert first != second
    assert profile(client, first) == profile(client, second)
    for username in ("TestUser", "unknown"):
        wrong = client.post(
            "/api/auth/login", json={"username": username, "password": "wrong"}
        )
        assert wrong.status_code == 401
        assert wrong.headers["www-authenticate"] == "Bearer"

    with Session(migrated_engine) as session:
        user = session.scalars(select(User)).one()
        assert user.username == "testuser"
        assert user.password_hash.startswith("$argon2id$")
        assert PASSWORD not in user.password_hash
        assert not user.is_eval
        tokens = session.scalars(select(AuthToken)).all()
        assert len(tokens) == 2
        assert all(token.digest not in {first, second} for token in tokens)
        assert all(
            token.expires_at - token.created_at == timedelta(hours=24)
            for token in tokens
        )

    assert client.post("/api/auth/logout", headers=bearer(first)).status_code == 204
    assert client.get("/api/profile", headers=bearer(first)).status_code == 401
    assert client.post("/api/auth/logout", headers=bearer(first)).status_code == 401
    assert profile(client, second)["revision"] == 1
    assert not any(secret in caplog.text for secret in (PASSWORD, first, second))


def test_fresh_eval_users_are_isolated(client, migrated_engine):
    first, second = eval_token(client), eval_token(client)
    a, b = profile(client, first), profile(client, second)
    assert first != second
    assert a["user_id"] != b["user_id"]
    assert a["address"] == {
        "label": "Bengaluru city center",
        "lat": 12.9680135,
        "lng": 77.587095,
    }
    assert a["budget"] == b["budget"] == 500
    response = client.patch(
        "/api/profile",
        headers=bearer(first),
        json={"user_id": b["user_id"], "budget": 1},
    )
    assert response.status_code == 422
    assert (
        client.get(
            "/api/profile", headers=bearer(first), params={"user_id": b["user_id"]}
        ).json()
        == a
    )
    assert (
        client.patch(
            "/api/profile", headers=bearer(first), json={"budget": 400}
        ).status_code
        == 200
    )
    assert profile(client, first)["budget"] == 400
    assert profile(client, second) == b
    with Session(migrated_engine) as session:
        users = session.scalars(select(User)).all()
        assert len(users) == 2
        assert all(
            user.is_eval and user.username is None and user.password_hash is None
            for user in users
        )


@pytest.mark.parametrize(
    ("city", "diet", "lat", "lng"),
    [
        ("Bengaluru", "veg", 12.9680135, 77.587095),
        ("Mumbai", "jain", 19.076, 72.8777),
        ("Delhi", "eggetarian", 28.6139, 77.209),
        ("Hyderabad", "nonveg", 17.385, 78.4867),
        ("Pune", "veg", 18.5204, 73.8567),
        ("Chennai", "nonveg", 13.0827, 80.2707),
    ],
)
def test_diet_and_city_presets(client, city, diet, lat, lng):
    token = eval_token(
        client, {"city": city, "diet": diet, "allergens": [], "budget": 0}
    )
    saved = profile(client, token)
    assert saved["city"] == city
    assert saved["diet"] == diet
    assert saved["budget"] == 0
    assert saved["address"] == {"label": f"{city} city center", "lat": lat, "lng": lng}


def test_profile_revisions_and_address_reset(client):
    token = eval_token(client)
    patch = {
        "address": {"label": " Private test destination ", "lat": 12.9, "lng": 77.6},
        "allergens": ["Groundnut", "tree-nuts", "peanut"],
        "diet": "jain",
    }
    updated = client.patch("/api/profile", headers=bearer(token), json=patch)
    assert updated.status_code == 200
    assert updated.json()["revision"] == 2
    assert updated.json()["allergens"] == ["peanut", "tree_nut"]
    assert updated.json()["address"]["label"] == "Private test destination"
    assert (
        client.patch("/api/profile", headers=bearer(token), json=patch).json()
        == updated.json()
    )
    assert (
        client.patch(
            "/api/profile", headers=bearer(token), json={"budget": True}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/profile", headers=bearer(token), json={"city": None}
        ).status_code
        == 422
    )
    assert profile(client, token) == updated.json()
    moved = client.patch(
        "/api/profile", headers=bearer(token), json={"city": "Pune"}
    ).json()
    assert moved["revision"] == 3 and moved["address"]["label"] == "Pune city center"
    custom = client.patch(
        "/api/profile", headers=bearer(token), json={"address": patch["address"]}
    )
    assert custom.json()["revision"] == 4
    cleared = client.patch(
        "/api/profile", headers=bearer(token), json={"address": None}
    ).json()
    assert (
        cleared["revision"] == 5 and cleared["address"]["label"] == "Pune city center"
    )


def test_concurrent_disjoint_profile_patches_preserve_revisions(
    client, migrated_engine
):
    token = eval_token(client)
    user_id = UUID(profile(client, token)["user_id"])
    blocked_writers = text(
        """
        WITH RECURSIVE blocked(pid) AS (
            SELECT CAST(:holder AS integer)
            UNION
            SELECT waiting.pid
            FROM (
                SELECT DISTINCT pid FROM pg_locks WHERE NOT granted AND pid IS NOT NULL
            ) AS waiting
            JOIN blocked ON blocked.pid = ANY(pg_blocking_pids(waiting.pid))
        )
        SELECT count(*) - 1 FROM blocked
        """
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        with Session(migrated_engine) as holder, holder.begin():
            holder.scalars(
                select(Profile).where(Profile.user_id == user_id).with_for_update()
            ).one()
            holder_pid = holder.scalar(select(func.pg_backend_pid()))
            futures = [
                pool.submit(
                    client.patch, "/api/profile", headers=bearer(token), json=patch
                )
                for patch in ({"budget": 325}, {"diet": "jain"})
            ]
            with migrated_engine.connect() as observer:
                deadline = monotonic() + 10
                while observer.scalar(blocked_writers, {"holder": holder_pid}) != 2:
                    assert monotonic() < deadline, (
                        "Both PATCHes must wait on the held row"
                    )
                    assert not any(future.done() for future in futures)
                    sleep(0.02)
            assert not any(future.done() for future in futures)
        responses = [future.result(timeout=10) for future in futures]
    assert all(response.status_code == 200 for response in responses)
    assert sorted(response.json()["revision"] for response in responses) == [2, 3]
    saved = profile(client, token)
    assert (saved["budget"], saved["diet"], saved["revision"]) == (325, "jain", 3)


def test_missing_invalid_and_expired_bearers(client, migrated_engine):
    for headers in ({}, {"Authorization": "Basic malformed"}, bearer("a" * 43)):
        response = client.get("/api/profile", headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
    token = eval_token(client)
    for scheme in ("Bearer", "bEaReR"):
        response = client.get(
            "/api/profile", headers={"Authorization": f"{scheme}   {token}"}
        )
        assert response.status_code == 200
    assert (
        client.get(
            "/api/profile", headers={"Authorization": f"Bearer\t{token}"}
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/profile",
            headers=[
                ("Authorization", f"Bearer {token}"),
                ("Authorization", f"Bearer {token}"),
            ],
        ).status_code
        == 401
    )
    with Session(migrated_engine) as session, session.begin():
        session.execute(
            update(AuthToken).values(
                created_at=func.now() - timedelta(hours=25),
                expires_at=func.now() - timedelta(hours=1),
            )
        )
    assert client.get("/api/profile", headers=bearer(token)).status_code == 401


def test_issuance_limits_apply_without_reusing_an_account(monkeypatch, migrated_engine):
    # Start an independent application with a one-request evaluation window.
    monkeypatch.setenv("TWIGGY_EVAL_REQUESTS_PER_MINUTE", "1")
    with TestClient(create_app(migrated_engine)) as limited:
        token = eval_token(limited)
        response = limited.post("/api/eval/token", json=EVAL_PROFILE)
        assert response.status_code == 429
        assert int(response.headers["retry-after"]) > 0
        assert profile(limited, token)["revision"] == 1
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_issuance_limits_isolate_clients_and_login_accounts(
    monkeypatch, migrated_engine
):
    for route in ("SIGNUP", "LOGIN", "EVAL"):
        monkeypatch.setenv(f"TWIGGY_{route}_REQUESTS_PER_MINUTE", "10")
        monkeypatch.setenv(f"TWIGGY_{route}_REQUESTS_PER_CLIENT_PER_MINUTE", "1")
    monkeypatch.setenv("TWIGGY_LOGIN_REQUESTS_PER_ACCOUNT_PER_MINUTE", "1")
    now = 100.0
    monkeypatch.setattr(routes, "monotonic", lambda: now)
    app = create_app(migrated_engine)
    alice = {"username": "Alice", "password": PASSWORD}
    bob = {"username": "Bob", "password": PASSWORD}

    async def exercise_limits():
        nonlocal now
        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, client=("192.0.2.1", 1000)),
                base_url="http://testserver",
            ) as first,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, client=("192.0.2.2", 2000)),
                base_url="http://testserver",
            ) as second,
        ):
            for route, first_payload, next_payload, expected in (
                ("/api/auth/signup", EVAL_PROFILE | alice, EVAL_PROFILE | bob, 201),
                ("/api/eval/token", EVAL_PROFILE, EVAL_PROFILE, 200),
            ):
                assert (
                    await first.post(route, json=first_payload)
                ).status_code == expected
                response = await first.post(
                    route, json=next_payload, headers={"X-Forwarded-For": "192.0.2.2"}
                )
                assert response.status_code == 429
                assert response.headers["retry-after"] == "60"
                assert (
                    await second.post(route, json=next_payload)
                ).status_code == expected

            login = "/api/auth/login"
            assert (
                await first.post(login, json=alice | {"password": "wrong"})
            ).status_code == 401
            assert (await first.post(login, json=bob)).status_code == 429
            response = await second.post(login, json=alice | {"username": "ALICE"})
            assert response.status_code == 429
            assert response.headers["retry-after"] == "60"
            assert (await second.post(login, json=bob)).status_code == 200

            now += 60
            assert (await second.post(login, json=alice)).status_code == 200

    with TestClient(app):
        asyncio.run(exercise_limits())
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 4
        assert session.scalar(select(func.count()).select_from(AuthToken)) == 6


def test_database_rejects_noncanonical_usernames_and_blank_addresses(
    client, migrated_engine
):
    signup = client.post(
        "/api/auth/signup",
        json=EVAL_PROFILE | {"username": "TestUser", "password": PASSWORD},
    )
    assert signup.status_code == 201
    token = signup.json()["token"]
    saved = profile(client, token)
    user_id = UUID(saved["user_id"])
    for statement, constraint in (
        (
            update(User).where(User.id == user_id).values(username="TestUser"),
            "ck_users_canonical_username",
        ),
        (
            update(Profile)
            .where(Profile.user_id == user_id)
            .values(address_label=" \t\r\n\u00a0\u2003"),
            "ck_profiles_address_label",
        ),
    ):
        with (
            pytest.raises(IntegrityError) as error,
            Session(migrated_engine) as session,
        ):
            session.execute(statement)
        assert error.value.orig.diag.constraint_name == constraint
    assert profile(client, token) == saved
    label = "ಬೆಂಗಳೂರು"
    response = client.patch(
        "/api/profile",
        headers=bearer(token),
        json={"address": {"label": label, "lat": 12.9, "lng": 77.6}},
    )
    assert response.status_code == 200
    assert profile(client, token)["address"]["label"] == label


def test_database_write_failures_are_logged_without_private_data(
    client, migrated_engine, caplog
):
    token = eval_token(client)
    saved = profile(client, token)
    private_label = "synthetic-private-address-for-m2"
    with migrated_engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE profiles ADD CONSTRAINT test_reject_budget CHECK (budget <> 12345)"
        )
    changes = {"budget": 12345, "address": {"label": private_label, "lat": 0, "lng": 0}}
    responses = [
        client.patch("/api/profile", json=changes, headers=bearer(token)),
        client.post(
            "/api/auth/signup",
            json=EVAL_PROFILE
            | changes
            | {"username": "testuser", "password": PASSWORD},
        ),
    ]
    for response in responses:
        assert response.status_code == 500
        assert response.json() == {"detail": "Database operation failed."}
        assert response.headers["cache-control"] == "no-store"
    assert profile(client, token) == saved
    with Session(migrated_engine) as session:
        for model in (User, Profile, AuthToken):
            assert session.scalar(select(func.count()).select_from(model)) == 1
    records = [record for record in caplog.records if record.name == "backend.app.main"]
    assert len(records) == 2
    assert all(record.exc_info is None for record in records)
    assert all(
        private not in caplog.text for private in (private_label, token, PASSWORD)
    )


def test_invalid_signup_and_eval_requests_are_redacted_and_atomic(
    client, migrated_engine, caplog
):
    caplog.set_level("INFO")
    sensitive = "test-body-marker-private"
    response = client.post(
        "/api/auth/signup",
        json=EVAL_PROFILE
        | {"username": "invalid username", "password": PASSWORD, "address": sensitive},
    )
    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"field": "username", "code": "invalid_value"},
        {"field": "address", "code": "invalid_value"},
    ]
    assert not any(
        value in response.text or value in caplog.text
        for value in (PASSWORD, sensitive)
    )
    # A JSON escape can carry an unpaired surrogate even though Argon2 needs UTF-8.
    response = client.post(
        "/api/auth/login",
        content=r'{"username":"testuser","password":"\ud800"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    response = client.post(
        "/api/eval/token",
        json=EVAL_PROFILE | {"allergens": [sensitive], sensitive: PASSWORD},
    )
    assert response.status_code == 422
    assert response.json()["errors"] == [
        {
            "field": "allergens",
            "code": "invalid_value",
            "allowed_values": [
                "peanut",
                "tree_nut",
                "dairy",
                "soy",
                "gluten",
                "egg",
                "shellfish",
            ],
        },
        {"field": "body", "code": "unknown_field"},
    ]
    assert all(
        marker not in response.text and marker not in caplog.text
        for marker in (sensitive, PASSWORD)
    )
    for patch in (
        {"diet": "invalid"},
        {"city": "invalid"},
        {"allergens": ["nuts"]},
        {"budget": -1},
        {"budget": 2.5},
        {"address": {"label": sensitive, "lat": 91, "lng": 0}},
    ):
        assert (
            client.post("/api/eval/token", json=EVAL_PROFILE | patch).status_code == 422
        )
    with Session(migrated_engine) as session:
        for model in (User, Profile, AuthToken):
            assert session.scalar(select(func.count()).select_from(model)) == 0
