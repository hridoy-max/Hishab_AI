from pathlib import Path

import pytest
from config import Settings
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


def pytest_addoption(parser):
    parser.addoption("--mailpit", action="store_true", help="Run localhost Mailpit SMTP/API tests")


@pytest.fixture
def test_settings(tmp_path):
    # Never read a developer's .env for fixtures. Isolate each test's two paths.
    return Settings(
        _env_file=None,
        app_environment="test",
        evidence_storage_path=tmp_path / "evidence",
        account_export_path=tmp_path / "exports",
        database_url=f"sqlite+pysqlite:///{(tmp_path / 'development-sentinel.sqlite3').as_posix()}",
        test_database_url=f"sqlite+pysqlite:///{(tmp_path / 'test.sqlite3').as_posix()}",
    )


@pytest.fixture
def db_engine(test_settings, monkeypatch):
    # Imports during fixture setup must also use synthetic settings, not local .env.
    monkeypatch.setattr("config.get_settings", lambda: test_settings)
    import database

    test_url = test_settings.test_database_url  # Explicitly select test storage.
    assert test_url != test_settings.database_url
    engine = database.create_db_engine(test_url)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(
        database, "SessionLocal", sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    )
    try:
        yield engine
    finally:
        engine.dispose()
        assert not Path(make_url(test_settings.database_url).database).exists()


@pytest.fixture
def migrated_engine(db_engine):
    from alembic import command
    from alembic.config import Config
    from config import BACKEND_DIR

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    with db_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    return db_engine
