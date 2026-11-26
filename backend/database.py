"""Shared ORM metadata and session lifecycle; no automatic schema creation."""

from collections.abc import Generator
from sqlite3 import Connection as SQLiteConnection

from config import get_settings
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def create_db_engine(database_url: str) -> Engine:
    engine = create_engine(database_url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: SQLiteConnection, _record: object) -> None:
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    return engine


engine = create_db_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    # Closing rolls back an uncommitted transaction, including on dependency failure.
    # Future domain operations own their explicit commit/rollback boundaries.
    with SessionLocal() as session:
        yield session
