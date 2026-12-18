"""Typed local configuration; relative database paths are backend-relative."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, EmailStr, Field, SecretStr, field_validator, model_validator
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
    verification_mail_mode: Literal["disabled", "mailpit", "smtp"] = "disabled"
    smtp_host: str = "127.0.0.1"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_security: Literal["none", "starttls", "tls"] = "none"
    smtp_username: str | None = Field(default=None, repr=False)
    smtp_password: SecretStr | None = Field(default=None, repr=False)
    smtp_from_email: EmailStr = "no-reply@example.com"
    public_base_url: AnyHttpUrl = "http://127.0.0.1:8001"
    evidence_storage_path: Path = BACKEND_DIR / ".local" / "evidence"
    account_export_path: Path = BACKEND_DIR / ".local" / "exports"

    @field_validator("evidence_storage_path", "account_export_path")
    @classmethod
    def resolve_private_storage(cls, path: Path) -> Path:
        return (BACKEND_DIR / path).resolve()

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
        if self.verification_mail_mode == "mailpit":
            if self.app_environment == "production":
                raise ValueError("Mailpit is forbidden in production")
            if self.smtp_host not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError("Development Mailpit must use a loopback SMTP host")
            if self.smtp_security != "none" or self.smtp_username or self.smtp_password:
                raise ValueError("Local Mailpit uses unauthenticated loopback SMTP")
        if self.verification_mail_mode == "smtp" and self.smtp_security == "none":
            raise ValueError("Real SMTP requires TLS or STARTTLS")
        if bool(self.smtp_username) != bool(self.smtp_password):
            raise ValueError("SMTP username and password must be supplied together")
        if (
            self.public_base_url.username
            or self.public_base_url.password
            or self.public_base_url.query
            or self.public_base_url.fragment
            or self.public_base_url.path not in {None, "/"}
        ):
            raise ValueError("Public base URL must be an origin without credentials or query")
        if (
            self.verification_mail_mode != "disabled"
            and self.public_base_url.scheme != "https"
            and (
                self.app_environment == "production"
                or self.public_base_url.host not in {"127.0.0.1", "localhost", "[::1]"}
            )
        ):
            raise ValueError("Verification links require HTTPS outside local development")
        if Path(make_url(self.database_url).database) == Path(
            make_url(self.test_database_url).database
        ):
            raise ValueError("Development and test database files must be different")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
