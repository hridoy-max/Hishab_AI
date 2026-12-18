"""Owner-only export request, status and download."""

from uuid import UUID

from account_exports import (
    download_lease,
    export_view,
    get_export,
    queue_export,
    record_download,
    stream_zip,
    verified_download,
)
from auth.auth import current_identity
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from ledger import not_found
from schemas import AccountExportRequest, AccountExportView, ErrorEnvelope
from starlette.background import BackgroundTask

from routers.ledger import REPLAY_HEADER, IdempotencyKey, LedgerRequestDep

router = APIRouter(
    prefix="/api/v1/account/export",
    tags=["account"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope} for code in (401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)


@router.post(
    "", response_model=AccountExportView, status_code=202, responses={202: REPLAY_HEADER[201]}
)
def request_export(
    body: AccountExportRequest, key: IdempotencyKey, ledger: LedgerRequestDep, response: Response
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        result, replay = queue_export(db, shop_id, key, now_us)
    if replay:
        response.headers["Idempotent-Replay"] = "true"
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get(
    "/{export_id}",
    response_model=AccountExportView,
    responses={
        200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}
    },
)
def read_export(
    export_id: UUID,
    request: Request,
    response: Response,
    ledger: LedgerRequestDep,
    download: bool = False,
):
    with ledger.scope() as (db, shop_id, now_us):
        job = get_export(db, shop_id, export_id)
        if not download:
            response.headers["Cache-Control"] = "no-store"
            return export_view(job, now_us)
        lease = download_lease(job, now_us)
        size, digest = job.size_bytes, job.sha256
    stream = verified_download(request.app.state.account_export_path, lease, size, digest)
    try:
        with ledger.scope(write=True) as (db, shop_id, now_us):
            if shop_id != lease.shop_id:
                raise not_found()
            record_download(db, lease, now_us)
    except BaseException:
        stream.close()
        raise
    return StreamingResponse(
        stream_zip(stream),
        media_type="application/zip",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="hishabai-export-{export_id}.zip"',
            "Content-Length": str(size),
            "X-Content-Type-Options": "nosniff",
        },
        background=BackgroundTask(stream.close),
    )
