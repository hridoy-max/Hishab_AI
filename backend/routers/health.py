"""Public, read-only process and database/migration readiness probes."""

from pathlib import Path
from typing import Annotated

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from config import BACKEND_DIR
from database import get_db
from fastapi import APIRouter, Depends, Response, status
from schemas import HealthStatus
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

router = APIRouter(prefix="/health", tags=["health"])
ALEMBIC_CONFIG = BACKEND_DIR / "alembic.ini"


def schema_is_current(connection: Connection) -> bool:
    scripts = ScriptDirectory.from_config(Config(str(ALEMBIC_CONFIG)))
    if not Path(scripts.versions).is_dir():
        return False
    expected = set(scripts.get_heads())
    applied = set(MigrationContext.configure(connection).get_current_heads())
    # Before the first real schema, both sets are empty. No revision is invented.
    return applied == expected


@router.get("/live", response_model=HealthStatus)
def liveness(response: Response) -> HealthStatus:
    response.headers["Cache-Control"] = "no-store"
    # Deliberately no database or identity dependency.
    return HealthStatus(status="ok")


@router.get(
    "/ready",
    response_model=HealthStatus,
    responses={503: {"model": HealthStatus, "description": "Database or schema not ready"}},
)
def readiness(response: Response, session: Annotated[Session, Depends(get_db)]) -> HealthStatus:
    response.headers["Cache-Control"] = "no-store"
    try:
        connection = session.connection()
        ready = (
            connection.scalar(text("SELECT 1")) == 1
            and connection.scalar(text("PRAGMA foreign_keys")) == 1
            and schema_is_current(connection)
        )
    except (SQLAlchemyError, CommandError, OSError):
        # Never publish SQL, paths, connection details or revision identifiers.
        ready = False
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthStatus(status="not_ready")
    return HealthStatus(status="ready")
