import asyncio

import httpx
import pytest
from sqlalchemy import event, inspect, text
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def health_app(db_engine, test_settings, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "get_settings", lambda: test_settings)
    return app_module.create_app()


def request(app, path):
    async def send():
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            return await client.get(path)

    return asyncio.run(send())


@pytest.fixture
def revision_history(tmp_path, monkeypatch):
    from routers import health

    scripts = tmp_path / "migrations"
    versions = scripts / "versions"
    versions.mkdir(parents=True)
    (versions / "first.py").write_text("revision = 'first'\ndown_revision = None\n")
    (versions / "latest.py").write_text("revision = 'latest'\ndown_revision = 'first'\n")
    config = tmp_path / "alembic.ini"
    config.write_text(f"[alembic]\nscript_location = {scripts.as_posix()}\n")
    monkeypatch.setattr(health, "ALEMBIC_CONFIG", config)
    return config


def test_liveness_is_public_and_does_not_touch_database(health_app, db_engine):
    def reject_query(*_args):
        pytest.fail("Liveness must not query a database")

    event.listen(db_engine, "before_cursor_execute", reject_query)
    try:
        response = request(health_app, "/health/live")
    finally:
        event.remove(db_engine, "before_cursor_execute", reject_query)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"
    assert db_engine.pool.checkedout() == 0


def test_unmigrated_database_is_not_ready_without_creating_tables(health_app, db_engine):
    response = request(health_app, "/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert response.headers["cache-control"] == "no-store"
    assert inspect(db_engine).get_table_names() == []
    assert db_engine.pool.checkedout() == 0


def test_actual_migration_makes_database_ready(health_app, migrated_engine):
    response = request(health_app, "/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


@pytest.mark.parametrize(
    ("applied", "expected_status"),
    [
        (None, 503),
        ([], 503),
        (["first"], 503),
        (["latest"], 200),
        (["unknown"], 503),
        (["latest", "unexpected"], 503),
    ],
)
def test_readiness_matches_installed_revision_heads(
    health_app, db_engine, revision_history, applied, expected_status
):
    if applied is not None:
        with db_engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(32))")
            for revision in applied:
                connection.execute(
                    text("INSERT INTO alembic_version VALUES (:revision)"), {"revision": revision}
                )
    before = inspect(db_engine).get_table_names()
    response = request(health_app, "/health/ready")
    assert response.status_code == expected_status
    assert response.json() == {"status": "ready" if expected_status == 200 else "not_ready"}
    assert inspect(db_engine).get_table_names() == before
    assert db_engine.pool.checkedout() == 0


def test_readiness_database_failure_is_safe_and_liveness_still_works(
    health_app, tmp_path, monkeypatch
):
    import database

    # The missing parent makes a real SQLite connection fail; no fake SQL exception.
    unavailable = database.create_db_engine(
        f"sqlite+pysqlite:///{(tmp_path / 'missing-private-folder' / 'db.sqlite3').as_posix()}"
    )
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=unavailable))
    try:
        response = request(health_app, "/health/ready")
        assert response.status_code == 503
        assert response.json() == {"status": "not_ready"}
        assert "missing-private-folder" not in response.text
        assert request(health_app, "/health/live").status_code == 200
        assert unavailable.pool.checkedout() == 0
    finally:
        unavailable.dispose()


def test_disabled_foreign_keys_fail_readiness(health_app, db_engine):
    with db_engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    response = request(health_app, "/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


@pytest.mark.parametrize("missing_part", ["config", "versions"])
def test_missing_migration_configuration_is_not_ready(
    health_app, tmp_path, monkeypatch, missing_part
):
    from routers import health

    config = tmp_path / "missing.ini"
    if missing_part == "versions":
        scripts = tmp_path / "migrations"
        scripts.mkdir()
        config.write_text(f"[alembic]\nscript_location = {scripts.as_posix()}\n")
    monkeypatch.setattr(health, "ALEMBIC_CONFIG", config)
    response = request(health_app, "/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_health_openapi_contract_and_business_routes_remain_absent(health_app):
    response = request(health_app, "/openapi.json")
    paths = response.json()["paths"]
    assert set(paths) == {
        "/health/live",
        "/health/ready",
        "/api/v1/me",
        "/api/v1/shops",
        "/api/v1/customers",
        "/api/v1/customers/{customer_id}",
        "/api/v1/customers/{customer_id}/ledger",
        "/api/v1/customers/{customer_id}/writeoffs",
        "/api/v1/entries",
        "/api/v1/entries/{entry_id}",
        "/api/v1/entries/{entry_id}/revisions",
        "/api/v1/correction-plans",
        "/api/v1/correction-plans/{plan_id}/commit",
        "/api/v1/reports/daily",
        "/api/v1/reports/product-performance",
        "/api/v1/reports/demand",
        "/api/v1/reports/reorder",
        "/api/v1/assistant/query",
        "/api/v1/account/export",
        "/api/v1/account/export/{export_id}",
        "/api/v1/account/privacy-requests",
        "/api/v1/notifications",
        "/api/v1/notifications/{notification_id}",
        "/api/v1/shop/day-coverage/{date}",
        "/api/v1/reports/outstanding",
        "/api/v1/exports/entries.csv",
        "/api/v1/products",
        "/api/v1/products/{product_id}",
        "/api/v1/products/{product_id}/reorder-settings",
        "/api/v1/suppliers",
        "/api/v1/purchases",
        "/api/v1/purchases/{order_id}",
        "/api/v1/purchases/{order_id}/receive",
        "/api/v1/supplier-payments",
        "/api/v1/suppliers/{supplier_id}/ledger",
        "/api/v1/sales",
        "/api/v1/sales/{sale_id}",
        "/api/v1/shop/sales-mode/activate",
        "/api/v1/sales/{sale_id}/returns",
        "/api/v1/sales/{sale_id}/adjustments",
        "/api/v1/purchase-receipts/{receipt_id}/returns",
        "/api/v1/inventory/summary",
        "/api/v1/inventory/products/{product_id}/movements",
        "/api/v1/inventory/adjustments",
        "/api/v1/migration/sessions",
        "/api/v1/migration/sessions/{session_id}",
        "/api/v1/migration/sessions/{session_id}/files",
        "/api/v1/migration/sessions/{session_id}/files/{file_id}",
        "/api/v1/migration/sessions/{session_id}/analyze",
        "/api/v1/migration/sessions/{session_id}/cancel",
        "/api/v1/migration/sessions/{session_id}/records",
        "/api/v1/migration/sessions/{session_id}/records/{record_id}",
        "/api/v1/migration/sessions/{session_id}/decisions",
        "/api/v1/migration/sessions/{session_id}/plans",
        "/api/v1/migration/plans/{plan_id}/approve",
        "/api/v1/migration/sessions/{session_id}/commit",
        "/api/v1/migration/sessions/{session_id}/report",
        "/api/v1/auth/logout",
        "/api/v1/auth/logout-all",
        "/api/v1/auth/signup",
        "/api/v1/auth/forgot-password",
        "/api/v1/auth/reset-password",
        "/api/v1/auth/refresh",
        "/api/v1/auth/resend-verification",
        "/api/v1/auth/verify-email",
        "/api/v1/auth/login",
    }
    assert set(paths["/health/ready"]["get"]["responses"]) == {"200", "503"}
    assert "security" not in paths["/health/live"]["get"]
    assert request(health_app, "/api/v1/notifications").status_code == 401
