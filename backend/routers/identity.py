"""Protected identity inspection and revocation; signup/login are a later part."""

from typing import Annotated

from auth.auth import Identity, current_identity, revoke_sessions, utc_now_us
from database import get_db
from fastapi import APIRouter, Depends, Response
from schemas import EmptyRequest, ErrorEnvelope, OwnerIdentity
from sqlalchemy.orm import Session

router = APIRouter(
    prefix="/api/v1",
    tags=["identity"],
    responses={
        401: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        500: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
)
VerifiedIdentity = Annotated[Identity, Depends(current_identity)]
DatabaseSession = Annotated[Session, Depends(get_db)]
Now = Annotated[int, Depends(utc_now_us)]


@router.get("/me", response_model=OwnerIdentity)
def me(identity: VerifiedIdentity) -> OwnerIdentity:
    return OwnerIdentity(user_id=identity.user_id)


@router.post("/auth/logout", status_code=204)
def logout(
    identity: VerifiedIdentity, db: DatabaseSession, now_us: Now, body: EmptyRequest | None = None
) -> Response:
    revoke_sessions(db, identity, now_us, all_devices=False)
    return Response(status_code=204)


@router.post("/auth/logout-all", status_code=204)
def logout_all(
    identity: VerifiedIdentity, db: DatabaseSession, now_us: Now, body: EmptyRequest | None = None
) -> Response:
    revoke_sessions(db, identity, now_us, all_devices=True)
    return Response(status_code=204)
