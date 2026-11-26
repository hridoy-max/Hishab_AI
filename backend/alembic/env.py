"""Migrate using the application's settings, engine and shared model metadata."""

import table  # noqa: F401 -- register future models with Base.metadata
from alembic import context
from config import get_settings
from database import Base, engine

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=get_settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def configure_connection(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Tests can supply a connection to their explicitly selected test database.
    connection = context.config.attributes.get("connection")
    if connection is not None:
        configure_connection(connection)
    else:
        with engine.connect() as connection:
            configure_connection(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
