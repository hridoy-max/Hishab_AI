import asyncio
from pathlib import Path

import httpx
import pytest
from alembic import command, context
from alembic.config import Config
from alembic.script import ScriptDirectory
from config import BACKEND_DIR, Settings
from pydantic import ValidationError
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError


def test_settings_resolve_backend_paths_from_another_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///./.local/hishabai.sqlite3",
        test_database_url="sqlite+pysqlite:///./.local/hishabai-test.sqlite3",
    )
    assert Path(make_url(settings.database_url).database) == BACKEND_DIR / ".local/hishabai.sqlite3"
    assert Path(make_url(settings.test_database_url).database) == (
        BACKEND_DIR / ".local/hishabai-test.sqlite3"
    )


def test_dotenv_and_environment_precedence(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("DATABASE_URL=sqlite+pysqlite:///./.local/from-file.sqlite3\n")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = Settings(_env_file=env_file)
    assert Path(make_url(settings.database_url).database).name == "from-file.sqlite3"
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///./.local/from-environment.sqlite3")
    assert Path(make_url(Settings(_env_file=env_file).database_url).database).name == (
        "from-environment.sqlite3"
    )


@pytest.mark.parametrize(
    "url",
    ["not-a-url", "", "sqlite+pysqlite:///:memory:", "sqlite+pysqlite://", "postgresql://host/db"],
)
def test_invalid_or_nonlocal_database_rejected(url):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url=url)


def test_same_database_rejected_after_path_normalization():
    with pytest.raises(ValidationError, match="must be different"):
        Settings(
            _env_file=None,
            database_url="sqlite+pysqlite:///./.local/same.sqlite3",
            test_database_url="sqlite+pysqlite:///./.local/../.local/same.sqlite3",
        )


def test_openapi_startup_lists_only_implemented_routes(db_engine):
    from app import create_app

    app = create_app()

    async def request_openapi():
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            response = await client.get("/openapi.json")
            assert response.status_code == 200
            assert response.json()["info"]["title"] == "HishabAI"
            assert set(response.json()["paths"]) == {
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

    asyncio.run(request_openapi())
    assert inspect(db_engine).get_table_names() == []


def test_sqlite_foreign_keys_on_each_connection(db_engine, test_settings):
    assert db_engine.url.database == make_url(test_settings.test_database_url).database
    with db_engine.connect() as first, db_engine.connect() as second:
        assert first.scalar(text("PRAGMA foreign_keys")) == 1
        assert second.scalar(text("PRAGMA foreign_keys")) == 1
        # Temporary constraint probes, not ORM models or application schema.
        first.exec_driver_sql("CREATE TEMP TABLE fk_parent (id INTEGER PRIMARY KEY)")
        first.exec_driver_sql(
            "CREATE TEMP TABLE fk_child (parent_id INTEGER REFERENCES fk_parent(id))"
        )
        with pytest.raises(IntegrityError):
            first.exec_driver_sql("INSERT INTO fk_child VALUES (99)")


@pytest.mark.parametrize("with_error", [False, True])
def test_dependency_closes_session_and_rolls_back(db_engine, with_error):
    from database import get_db

    with db_engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE rollback_probe (value INTEGER)")
    dependency = get_db()
    session = next(dependency)
    session.execute(text("INSERT INTO rollback_probe VALUES (1)"))
    assert db_engine.pool.checkedout() == 1
    if with_error:
        with pytest.raises(RuntimeError, match="synthetic failure"):
            dependency.throw(RuntimeError("synthetic failure"))
    else:
        dependency.close()
    assert db_engine.pool.checkedout() == 0
    with db_engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM rollback_probe")) == 0


def test_alembic_uses_shared_identity_metadata(db_engine, monkeypatch):
    from database import Base
    from table import Base as ModelBase

    assert ModelBase is Base
    assert set(Base.metadata.tables) == {
        "users",
        "auth_sessions",
        "pending_signups",
        "auth_rate_limits",
        "password_resets",
        "refresh_tokens",
        "shops",
        "shop_day_coverage_revisions",
        "product_reorder_revisions",
        "stock_alert_episodes",
        "account_exports",
        "privacy_requests",
        "account_export_downloads",
        "shop_bootstrap_receipts",
        "customers",
        "entries",
        "customer_allocations",
        "customer_writeoffs",
        "customer_identity_revisions",
        "ledger_write_receipts",
        "entry_revisions",
        "correction_plans",
        "correction_groups",
        "products",
        "product_unit_versions",
        "product_units",
        "suppliers",
        "purchase_orders",
        "purchase_order_lines",
        "purchase_invoices",
        "purchase_receipts",
        "receiving_reviews",
        "inventory_movements",
        "supplier_payments",
        "supplier_payment_allocations",
        "sales_mode_activations",
        "sale_invoices",
        "sale_lines",
        "sale_tenders",
        "sale_changes",
        "sale_return_lines",
        "inventory_adjustments",
        "migration_sessions",
        "source_files",
        "extraction_jobs",
        "extraction_tasks",
        "extracted_evidence",
        "evidence_review_revisions",
        "opening_import_plans",
        "opening_plan_approvals",
        "opening_import_batches",
        "sale_price_revision_lines",
        "supplier_returns",
        "supplier_return_lines",
    }
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    assert ScriptDirectory.from_config(config).get_heads() == ["0023_customer_writeoffs"]
    captured = []
    original_configure = context.configure

    def capture_metadata(*args, **kwargs):
        captured.append(kwargs["target_metadata"])
        assert kwargs["connection"].engine is db_engine
        return original_configure(*args, **kwargs)

    monkeypatch.setattr(context, "configure", capture_metadata)
    with db_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.current(config)
        command.upgrade(config, "head")
        command.check(config)
    assert captured and all(metadata is Base.metadata for metadata in captured)
    assert set(inspect(db_engine).get_table_names()) == {
        "alembic_version",
        "users",
        "auth_sessions",
        "pending_signups",
        "auth_rate_limits",
        "password_resets",
        "refresh_tokens",
        "shops",
        "shop_day_coverage_revisions",
        "product_reorder_revisions",
        "stock_alert_episodes",
        "account_exports",
        "privacy_requests",
        "account_export_downloads",
        "shop_bootstrap_receipts",
        "customers",
        "entries",
        "customer_allocations",
        "customer_writeoffs",
        "customer_identity_revisions",
        "ledger_write_receipts",
        "entry_revisions",
        "correction_plans",
        "correction_groups",
        "products",
        "product_unit_versions",
        "product_units",
        "suppliers",
        "purchase_orders",
        "purchase_order_lines",
        "purchase_invoices",
        "purchase_receipts",
        "receiving_reviews",
        "inventory_movements",
        "supplier_payments",
        "supplier_payment_allocations",
        "sales_mode_activations",
        "sale_invoices",
        "sale_lines",
        "sale_tenders",
        "sale_changes",
        "sale_return_lines",
        "inventory_adjustments",
        "migration_sessions",
        "source_files",
        "extraction_jobs",
        "extraction_tasks",
        "extracted_evidence",
        "sale_price_revision_lines",
        "evidence_review_revisions",
        "opening_import_plans",
        "opening_plan_approvals",
        "opening_import_batches",
        "supplier_returns",
        "supplier_return_lines",
    }
