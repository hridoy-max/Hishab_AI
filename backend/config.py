"""Typed local configuration; relative database paths are backend-relative."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

BACKEND_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="forbid",
        hide_input_in_errors=True,
    )

    app_environment: Literal["development", "test", "production"] = "development"

    database_url: str = Field(default="sqlite+pysqlite:///./.local/hishabai.sqlite3", repr=False)
    test_database_url: str = Field(
        default="sqlite+pysqlite:///./.local/hishabai-test.sqlite3", repr=False
    )

    @field_validator("database_url", "test_database_url")
    @classmethod
    def validate_local_database(cls, value: str) -> str:
        try:
            url = make_url(value)
        except ArgumentError:
            raise ValueError("Expected a file-backed SQLite URL") from None
        if (
            url.drivername != "sqlite+pysqlite"
            or not url.database
            or url.database == ":memory:"
            or url.database.startswith("file:")
            or url.host
            or url.username
            or url.password
            or url.port
            or url.query
        ):
            raise ValueError("This setup supports only local file-backed sqlite+pysqlite URLs")
        path = Path(url.database)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        return url.set(database=path.resolve().as_posix()).render_as_string()

    @model_validator(mode="after")
    def require_separate_databases(self) -> "Settings":
        if Path(make_url(self.database_url).database) == Path(
            make_url(self.test_database_url).database
        ):
            raise ValueError("Development and test database files must be different")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
