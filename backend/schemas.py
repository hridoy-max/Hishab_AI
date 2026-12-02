"""Request/response schemas for implemented HishabAI endpoints."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class HealthStatus(BaseModel):
    status: Literal["ok", "ready", "not_ready"]


class OwnerIdentity(BaseModel):
    user_id: UUID
    shop: None = None
    capabilities: list[str] = Field(default_factory=list)


class ApiError(BaseModel):
    code: str
    message_bn: str
    request_id: UUID


class ErrorEnvelope(BaseModel):
    error: ApiError


class EmptyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
