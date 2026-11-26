"""Request/response schemas for implemented HishabAI endpoints."""

from typing import Literal

from pydantic import BaseModel


class HealthStatus(BaseModel):
    status: Literal["ok", "ready", "not_ready"]
