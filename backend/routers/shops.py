"""Authenticated shop bootstrap API."""

from typing import Annotated
from uuid import UUID

from auth.auth import bearer, current_identity
from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from schemas import ErrorEnvelope, ShopCreate, ShopDetails
from shop import bootstrap_shop

from routers.identity import DatabaseSession, Now

router = APIRouter(prefix="/api/v1/shops", tags=["shops"])


@router.post(
    "",
    response_model=ShopDetails,
    status_code=201,
    dependencies=[Depends(current_identity)],
    responses={
        201: {"headers": {"Idempotent-Replay": {"schema": {"type": "string", "enum": ["true"]}}}},
        **{code: {"model": ErrorEnvelope} for code in (401, 409, 413, 415, 422, 500, 503)},
    },
)
def create_shop(
    body: ShopCreate,
    request: Request,
    db: DatabaseSession,
    now_us: Now,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
):
    receipt, replay = bootstrap_shop(
        db, lambda: current_identity(request, credentials, db, now_us), key, body.name
    )
    return JSONResponse(
        content=receipt.response_body,
        status_code=receipt.status_code,
        headers={"Idempotent-Replay": "true"} if replay else None,
    )
