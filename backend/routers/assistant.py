"""Read-only text assistant over approved report services."""

from typing import Annotated

from auth.auth import current_identity
from fastapi import APIRouter, Depends
from pydantic import Field
from schemas import AssistantAnswer, AssistantClarify, AssistantQuery, ErrorEnvelope
from text_assistant import query_assistant

from routers.ledger import LedgerRequestDep

router = APIRouter(
    prefix="/api/v1/assistant",
    tags=["assistant"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope}
        for code in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)
AnswerOrClarify = Annotated[AssistantAnswer | AssistantClarify, Field(discriminator="kind")]


@router.post("/query", response_model=AnswerOrClarify)
def answer_report_question(body: AssistantQuery, ledger: LedgerRequestDep):
    with ledger.scope() as (db, shop_id, now_us):
        return query_assistant(db, shop_id, body, now_us)
