import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values, load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, insert, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.catalog.importer import (
    CatalogImportError,
    ImportResult,
    import_catalog,
)
from backend.app.catalog.models import Dish, Restaurant
from backend.app.config import ROOT, dataset_path
from backend.app.db import make_engine
from backend.app.main import app


@pytest.fixture
def migrated_engine():
    load_dotenv(ROOT / ".env")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database.")
    admin = make_engine(url)
    schema = f"catalog_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(
        admin.url, connect_args={"options": f"-csearch_path={schema}"}
    )
    try:
        migrate(engine)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


def migrate(engine, revision="head", *, downgrade=False):
    config = Config(str(ROOT / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        if downgrade:
            command.downgrade(config, revision)
        else:
            command.upgrade(config, revision)


def original_records():
    path = dataset_path()
    return tuple(
        json.loads((path / f"{name}.json").read_text(encoding="utf-8"))
        for name in ("restaurants", "dishes")
    )


def catalog_rows(engine):
    with engine.connect() as connection:
        return tuple(
            [dict(row) for row in connection.execute(select(table)).mappings()]
            for table in (Restaurant.__table__, Dish.__table__)
        )


def write_fixture(directory: Path, restaurants, dishes):
    for name, rows in (("restaurants", restaurants), ("dishes", dishes)):
        (directory / f"{name}.json").write_text(json.dumps(rows), encoding="utf-8")


def test_health():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_environment_template_uses_password_placeholder():
    settings = dotenv_values(ROOT / ".env.example")
    assert settings["POSTGRES_PASSWORD"] == "replace-with-local-password"
    url = make_url(settings["DATABASE_URL"])
    assert url.password == settings["POSTGRES_PASSWORD"]
    assert url.username == settings["POSTGRES_USER"]
    assert url.database == settings["POSTGRES_DB"]
    assert url.port == int(settings["POSTGRES_PORT"])
    assert "TEST_DATABASE_URL" not in settings


@pytest.mark.postgres
def test_seed_twice_preserves_every_source_field(migrated_engine):
    source_restaurants, source_dishes = original_records()
    assert import_catalog(migrated_engine, dataset_path()) == ImportResult(
        120, 3000, True
    )
    first = catalog_rows(migrated_engine)
    assert import_catalog(migrated_engine, dataset_path()) == ImportResult(
        120, 3000, False
    )
    second = catalog_rows(migrated_engine)
    for actual, source in zip(second, (source_restaurants, source_dishes)):
        assert sorted(actual, key=lambda row: row["id"]) == sorted(
            source, key=lambda row: row["id"]
        )
    assert first == second
    restaurants, dishes = second
    assert {r["id"] for r in restaurants} == {f"R{i:03d}" for i in range(1, 121)}
    assert {d["id"] for d in dishes} == {f"D{i:04d}" for i in range(1, 3001)}
    assert Counter(r["city"] for r in restaurants) == dict.fromkeys(
        ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"], 20
    )
    assert Counter(d["restaurant_id"] for d in dishes) == {
        r["id"]: 25 for r in restaurants
    }
    assert sum(not r["is_open"] for r in restaurants) == 9
    assert sum(d["spice_level"] == 0 for d in dishes) == 430
    assert len({(d["restaurant_id"], d["name"]) for d in dishes}) < len(dishes)


@pytest.mark.postgres
def test_live_availability_is_preserved_on_reseed(migrated_engine):
    import_catalog(migrated_engine, dataset_path())
    with migrated_engine.begin() as connection:
        connection.execute(
            update(Restaurant).where(Restaurant.id == "R001").values(is_open=False)
        )
    assert not import_catalog(migrated_engine, dataset_path()).inserted
    with migrated_engine.connect() as connection:
        assert (
            connection.scalar(select(Restaurant.is_open).where(Restaurant.id == "R001"))
            is False
        )


@pytest.mark.postgres
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("price", -1),
        ("price", True),
        ("spice_level", 6),
        ("allergens", ["unknown"]),
        ("restaurant_id", "R999"),
        ("id", "D0001"),
    ],
)
def test_invalid_source_leaves_empty_catalog(migrated_engine, tmp_path, field, value):
    restaurants, dishes = original_records()
    dishes[-1][field] = value
    write_fixture(tmp_path, restaurants, dishes)
    with pytest.raises(CatalogImportError):
        import_catalog(migrated_engine, tmp_path)
    assert catalog_rows(migrated_engine) == ([], [])


@pytest.mark.postgres
@pytest.mark.parametrize(
    ("scenario", "message"),
    [
        ("truncated", "restaurant IDs"),
        ("restaurant_id", "restaurant IDs"),
        ("dish_id", "dish IDs"),
        ("city_distribution", "20 restaurants per city"),
        ("menu_distribution", "25 dishes per restaurant"),
        ("closed_count", "9 closed restaurants"),
        ("spice_zero_count", "430 spice-zero dishes"),
    ],
)
def test_v1_import_rejects_incomplete_or_incorrect_catalog(
    migrated_engine, tmp_path, scenario, message
):
    restaurants, dishes = original_records()
    first_restaurant = restaurants[0]["id"]
    if scenario == "truncated":
        restaurants.pop(0)
        dishes = [dish for dish in dishes if dish["restaurant_id"] != first_restaurant]
    elif scenario == "restaurant_id":
        restaurants[0]["id"] = "R000"
        for dish in dishes:
            if dish["restaurant_id"] == first_restaurant:
                dish["restaurant_id"] = "R000"
    elif scenario == "dish_id":
        dishes[0]["id"] = "D9999"
    elif scenario == "city_distribution":
        restaurants[0]["city"] = next(
            row["city"] for row in restaurants if row["city"] != restaurants[0]["city"]
        )
    elif scenario == "menu_distribution":
        dishes[0]["restaurant_id"] = next(
            row["id"] for row in restaurants if row["id"] != dishes[0]["restaurant_id"]
        )
    elif scenario == "closed_count":
        restaurants[0]["is_open"] = not restaurants[0]["is_open"]
    else:
        next(dish for dish in dishes if dish["spice_level"] == 0)["spice_level"] = 1
    write_fixture(tmp_path, restaurants, dishes)

    with pytest.raises(CatalogImportError, match=message):
        import_catalog(migrated_engine, tmp_path)
    assert catalog_rows(migrated_engine) == ([], [])
    if scenario == "truncated":
        assert import_catalog(migrated_engine, dataset_path()) == ImportResult(
            120, 3000, True
        )


@pytest.mark.postgres
def test_synthetic_fixture_requires_explicit_selection(migrated_engine, tmp_path):
    restaurants, dishes = original_records()
    restaurant = restaurants[0]
    dish = next(row for row in dishes if row["restaurant_id"] == restaurant["id"])
    write_fixture(tmp_path, [restaurant], [dish])

    with pytest.raises(CatalogImportError):
        import_catalog(migrated_engine, tmp_path)
    assert catalog_rows(migrated_engine) == ([], [])
    assert import_catalog(migrated_engine, tmp_path, synthetic=True) == ImportResult(
        1, 1, True
    )
    assert import_catalog(migrated_engine, tmp_path, synthetic=True) == ImportResult(
        1, 1, False
    )


@pytest.mark.postgres
def test_conflicting_source_is_rejected_without_changes(migrated_engine, tmp_path):
    import_catalog(migrated_engine, dataset_path())
    before = catalog_rows(migrated_engine)
    restaurants, dishes = original_records()
    dishes[-1]["price"] += 1
    write_fixture(tmp_path, restaurants, dishes)
    with pytest.raises(CatalogImportError, match="Existing catalog differs"):
        import_catalog(migrated_engine, tmp_path)
    assert catalog_rows(migrated_engine) == before


@pytest.mark.postgres
def test_dish_insert_database_failure_rolls_back_restaurants(migrated_engine):
    # Force a database-side failure after the restaurant insertion.
    with migrated_engine.begin() as connection:
        connection.execute(text("ALTER TABLE dishes ADD CHECK (price < 0)"))
    with pytest.raises(IntegrityError):
        import_catalog(migrated_engine, dataset_path())
    assert catalog_rows(migrated_engine) == ([], [])


@pytest.mark.postgres
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("restaurant_id", "R999"),
        ("price", -1),
        ("spice_level", 6),
        ("veg_type", "unknown"),
        ("allergens", ["unknown"]),
    ],
)
def test_database_rejects_invalid_dishes(migrated_engine, field, value):
    restaurants, dishes = original_records()
    bad_dish = dict(dishes[0], **{field: value})
    with migrated_engine.begin() as connection:
        connection.execute(insert(Restaurant.__table__), restaurants[:1])
    with pytest.raises(IntegrityError), migrated_engine.begin() as connection:
        connection.execute(insert(Dish.__table__), [bad_dish])
    assert catalog_rows(migrated_engine)[1] == []


@pytest.mark.postgres
@pytest.mark.parametrize(
    ("table", "invalid_fields"),
    [
        (
            Restaurant.__table__,
            [
                ("city", "invalid-city", "ck_restaurants_city"),
                ("name", "", "ck_restaurants_name"),
                ("name", " \t\n", "ck_restaurants_name"),
                ("cuisine", "", "ck_restaurants_cuisine"),
                ("open_hours", "invalid", "ck_restaurants_open_hours"),
                ("open_hours", "24:00-02:00", "ck_restaurants_open_hours"),
                ("id", "invalid", "ck_restaurants_id_format"),
            ],
        ),
        (
            Dish.__table__,
            [
                ("name", "", "ck_dishes_name"),
                ("name", " \t\n", "ck_dishes_name"),
                ("id", "invalid", "ck_dishes_id_format"),
                ("allergens", ["peanut", "peanut"], "ck_dishes_unique_allergens"),
            ],
        ),
    ],
)
def test_database_rejects_invalid_catalog_inserts_and_updates(
    migrated_engine, table, invalid_fields
):
    restaurants, dishes = original_records()
    restaurant = restaurants[0]
    dish = next(row for row in dishes if row["restaurant_id"] == restaurant["id"])
    with migrated_engine.begin() as connection:
        connection.execute(insert(Restaurant.__table__), [restaurant])
        connection.execute(insert(Dish.__table__), [dish])
    before = catalog_rows(migrated_engine)
    valid = restaurant if table is Restaurant.__table__ else dish
    new_id = "R999" if table is Restaurant.__table__ else "D9999"

    for field, value, constraint in invalid_fields:
        candidate = dict(valid, id=new_id)
        candidate[field] = value
        statements = (
            insert(table).values(candidate),
            update(table).where(table.c.id == valid["id"]).values({field: value}),
        )
        for statement in statements:
            with (
                pytest.raises(IntegrityError) as error,
                migrated_engine.begin() as connection,
            ):
                connection.execute(statement)
            assert error.value.orig.diag.constraint_name == constraint
        assert catalog_rows(migrated_engine) == before


@pytest.mark.postgres
def test_concurrent_seed_is_single_insert(migrated_engine):
    first_has_lock = Event()
    release_first = Event()
    first_pid = None

    def hold_first_import(
        connection, cursor, statement, parameters, context, executemany
    ):
        nonlocal first_pid
        if (
            statement.startswith("LOCK TABLE restaurants, dishes")
            and not first_has_lock.is_set()
        ):
            first_pid = connection.connection.driver_connection.info.backend_pid
            first_has_lock.set()
            assert release_first.wait(60), (
                "Timed out waiting to release the first import"
            )

    event.listen(migrated_engine, "after_cursor_execute", hold_first_import)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(import_catalog, migrated_engine, dataset_path())
            try:
                assert first_has_lock.wait(30), (
                    "First import did not acquire its table locks"
                )
                second = executor.submit(
                    import_catalog, migrated_engine, dataset_path()
                )
                deadline = monotonic() + 30
                with migrated_engine.connect() as observer:
                    while monotonic() < deadline:
                        blocked = observer.scalar(
                            text(
                                "SELECT EXISTS (SELECT 1 FROM pg_locks "
                                "WHERE NOT granted AND :pid = ANY(pg_blocking_pids(pid)))"
                            ),
                            {"pid": first_pid},
                        )
                        if blocked:
                            break
                        assert not second.done(), (
                            "Second import completed before the first released its lock"
                        )
                        sleep(0.05)
                    else:
                        pytest.fail(
                            "Second import never waited on the first import's lock"
                        )
            finally:
                release_first.set()
            assert first.result(timeout=30) == ImportResult(120, 3000, True)
            assert second.result(timeout=30) == ImportResult(120, 3000, False)
    finally:
        event.remove(migrated_engine, "after_cursor_execute", hold_first_import)
    assert tuple(map(len, catalog_rows(migrated_engine))) == (120, 3000)


@pytest.mark.postgres
def test_catalog_constraint_migration_preserves_seeded_rows(migrated_engine):
    migrate(migrated_engine, "0001_catalog", downgrade=True)
    assert import_catalog(migrated_engine, dataset_path()).inserted
    before = catalog_rows(migrated_engine)
    migrate(migrated_engine)
    assert catalog_rows(migrated_engine) == before
    assert not import_catalog(migrated_engine, dataset_path()).inserted


@pytest.mark.postgres
def test_migration_downgrade_and_upgrade(migrated_engine):
    migrate(migrated_engine, "base", downgrade=True)
    assert not inspect(migrated_engine).has_table("restaurants")
    assert not inspect(migrated_engine).has_table("dishes")
    migrate(migrated_engine)
    assert inspect(migrated_engine).has_table("restaurants")
    assert inspect(migrated_engine).has_table("dishes")
