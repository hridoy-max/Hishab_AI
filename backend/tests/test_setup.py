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
                "/api/v1/auth/logout",
                "/api/v1/auth/logout-all",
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
    assert set(Base.metadata.tables) == {"users", "auth_sessions"}
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    assert ScriptDirectory.from_config(config).get_heads() == ["0001_identity"]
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
    }
