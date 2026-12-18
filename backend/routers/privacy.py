"""Accept verified owner privacy requests for later review."""

from uuid import uuid4

from auth.auth import current_identity
from fastapi import APIRouter, Depends
from ledger import datetime_at, receipted_post
from schemas import ErrorEnvelope, PrivacyRequestInput, PrivacyRequestReceipt
from table import PrivacyRequest, Shop

from routers.ledger import REPLAY_HEADER, IdempotencyKey, LedgerRequestDep, write_response

PATH = "/api/v1/account/privacy-requests"
router = APIRouter(
    tags=["account"],
    dependencies=[Depends(current_identity)],
    responses={code: {"model": ErrorEnvelope} for code in (401, 403, 409, 413, 415, 422, 500, 503)},
)


@router.post(PATH, response_model=PrivacyRequestReceipt, status_code=201, responses=REPLAY_HEADER)
def submit_privacy_request(
    body: PrivacyRequestInput, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):

        def record_case():
            case_id = uuid4()
            db.add(
                PrivacyRequest(
                    id=case_id,
                    shop_id=shop_id,
                    requested_by=db.get(Shop, shop_id).owner_id,
                    request_type=body.request_type,
                    details=body.details,
                    submitted_at_us=now_us,
                )
            )
            return PrivacyRequestReceipt(
                case_id=case_id, request_type=body.request_type, submitted_at=datetime_at(now_us)
            )

        receipt, replay = receipted_post(db, shop_id, key, PATH, body, record_case)
    return write_response(receipt, replay)
