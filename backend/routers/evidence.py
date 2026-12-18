"""Authenticated import staging, multipart intake and original downloads."""

from uuid import UUID

from auth.auth import current_identity
from evidence import attach_original, create_session, get_session, read_original, session_view
from evidence_formats import MAX_FILE_BYTES, evidence_limit, invalid_file, validate_evidence
from evidence_review import correct_record, decide_records, latest_review_join, review_view
from extraction_queue import cancel, enqueue
from fastapi import APIRouter, Depends, Request, Response
from import_plans import approve_opening_plan, create_opening_plan
from import_reports import evidence_review_counts, reconcile_plans, session_posted_totals
from ledger import LedgerError, datetime_at, not_found, receipted_post
from opening_execution import cancel_openings, enqueue_openings
from pydantic import ValidationError
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import parse_options_header
from schemas import (
    AnalyzeEvidenceRequest,
    CancelExtractionRequest,
    ErrorEnvelope,
    EvidenceFileView,
    EvidenceUploadMetadata,
    ExtractedEvidenceView,
    ExtractionJobView,
    ImportReconciliationReport,
    MigrationSessionRequest,
    MigrationSessionView,
    OpeningImportCommit,
    OpeningImportExecutionView,
    OpeningImportPlanView,
    OpeningImportPreview,
    OpeningPlanApprovalRequest,
    OpeningPlanApprovalView,
    Page,
    RecordCorrection,
    RecordDecision,
    RecordId,
    RecordReviewView,
    validate_display_name,
)
from sqlalchemy import select, tuple_
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect
from table import (
    EvidenceReviewRevision,
    ExtractedEvidence,
    ExtractionJob,
    ExtractionTask,
    OpeningImportPlan,
    OpeningPlanApproval,
    SourceFile,
)

from routers.ledger import (
    REPLAY_HEADER,
    Cursor,
    IdempotencyKey,
    LedgerRequestDep,
    Limit,
    cursor_position,
    signed_cursor,
    write_response,
)

router = APIRouter(
    prefix="/api/v1/migration/sessions",
    tags=["private import"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope}
        for code in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)
approval_router = APIRouter(
    prefix="/api/v1/migration/plans",
    tags=["private import"],
    dependencies=[Depends(current_identity)],
    responses=router.responses,
)
UPLOAD_OVERHEAD = 64 * 1024


@router.post("", response_model=MigrationSessionView, status_code=201, responses=REPLAY_HEADER)
def start_import(body: MigrationSessionRequest, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/migration/sessions",
            body,
            lambda: create_session(db, shop_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.get("/{session_id}", response_model=MigrationSessionView)
def import_status(session_id: UUID, ledger: LedgerRequestDep):
    with ledger.scope() as (db, shop_id, _now_us):
        return session_view(db, get_session(db, shop_id, session_id))


@router.post("/{session_id}/analyze", response_model=ExtractionJobView, status_code=202)
def analyze_evidence(session_id: UUID, body: AnalyzeEvidenceRequest, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return enqueue(db, get_session(db, shop_id, session_id), now_us, body)


@router.post(
    "/{session_id}/cancel", response_model=MigrationSessionView, responses={200: REPLAY_HEADER[201]}
)
def cancel_extraction(
    session_id: UUID, body: CancelExtractionRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):

        def cancel_session():
            session = get_session(db, shop_id, session_id)
            cancel(db, session, body.expected_version, body.reason, now_us)
            cancel_openings(db, session)
            return session_view(db, session)

        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/migration/sessions/{session_id}/cancel",
            body,
            cancel_session,
            status_code=200,
        )
    return write_response(receipt, replay)


@router.get("/{session_id}/records", response_model=Page[ExtractedEvidenceView])
def read_records(
    session_id: UUID,
    ledger: LedgerRequestDep,
    job_id: UUID | None = None,
    file_id: UUID | None = None,
    cursor: Cursor = None,
    limit: Limit = 25,
):
    with ledger.scope() as (db, shop_id, now_us):
        get_session(db, shop_id, session_id)
        for model, target in ((ExtractionJob, job_id), (SourceFile, file_id)):
            if target is not None:
                row = db.get(model, (shop_id, target))
                if row is None or row.session_id != session_id:
                    raise not_found()
        scope = (shop_id, "extracted_records", session_id, job_id, file_id)
        query = (
            select(
                ExtractedEvidence,
                ExtractionTask,
                ExtractionJob.parser_version,
                EvidenceReviewRevision,
            )
            .select_from(ExtractedEvidence)
            .join(
                ExtractionTask,
                (ExtractionTask.shop_id == ExtractedEvidence.shop_id)
                & (ExtractionTask.id == ExtractedEvidence.task_id),
            )
            .join(
                ExtractionJob,
                (ExtractionJob.shop_id == ExtractionTask.shop_id)
                & (ExtractionJob.id == ExtractionTask.job_id),
            )
            .outerjoin(EvidenceReviewRevision, latest_review_join())
            .where(ExtractedEvidence.shop_id == shop_id, ExtractedEvidence.session_id == session_id)
        )
        if job_id is not None:
            query = query.where(ExtractionTask.job_id == job_id)
        if file_id is not None:
            query = query.where(ExtractionTask.file_id == file_id)
        if cursor is not None:
            task, ordinal = cursor_position(cursor, scope).split(":", 1)
            query = query.where(
                tuple_(ExtractedEvidence.task_id, ExtractedEvidence.ordinal)
                > (UUID(task), int(ordinal))
            )
        rows = db.execute(
            query.order_by(ExtractedEvidence.task_id, ExtractedEvidence.ordinal).limit(limit + 1)
        ).all()
        last = rows[limit - 1][0] if len(rows) > limit else None
        return Page[ExtractedEvidenceView](
            items=[
                ExtractedEvidenceView(
                    job_id=task.job_id,
                    file_id=task.file_id,
                    ordinal=record.ordinal,
                    parser_version=parser,
                    locator=record.locator,
                    raw=record.raw,
                    **review_view(record, revision).model_dump(),
                )
                for record, task, parser, revision in rows[:limit]
            ],
            as_of=datetime_at(now_us),
            next_cursor=signed_cursor(f"{last.task_id}:{last.ordinal}", scope) if last else None,
        )


@router.patch("/{session_id}/records/{record_id}", response_model=RecordReviewView)
def patch_record(
    session_id: UUID, record_id: RecordId, body: RecordCorrection, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return correct_record(db, get_session(db, shop_id, session_id), record_id, body, now_us)


@router.post("/{session_id}/decisions", response_model=list[RecordReviewView])
def review_records(session_id: UUID, body: RecordDecision, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return decide_records(db, get_session(db, shop_id, session_id), body, now_us)


@router.post(
    "/{session_id}/plans",
    response_model=OpeningImportPlanView,
    status_code=201,
    responses=REPLAY_HEADER,
)
def preview_opening_import(
    session_id: UUID, body: OpeningImportPreview, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        session = get_session(db, shop_id, session_id)
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/migration/sessions/{session_id}/plans",
            body,
            lambda: create_opening_plan(db, session, body, now_us),
        )
    return write_response(receipt, replay)


@router.post("/{session_id}/commit", response_model=OpeningImportExecutionView, status_code=202)
def commit_openings(
    session_id: UUID, body: OpeningImportCommit, request: Request, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return enqueue_openings(
            db,
            get_session(db, shop_id, session_id),
            body,
            now_us,
            request.app.state.evidence_storage_path,
        )


@router.get("/{session_id}/report", response_model=ImportReconciliationReport)
def import_report(
    session_id: UUID,
    ledger: LedgerRequestDep,
    plan_id: UUID | None = None,
    cursor: Cursor = None,
    limit: Limit = 10,
):
    with ledger.scope() as (db, shop_id, now_us):
        session = get_session(db, shop_id, session_id)
        scope = (shop_id, "opening_import_report", session_id, plan_id)
        query = (
            select(OpeningImportPlan, OpeningPlanApproval)
            .outerjoin(
                OpeningPlanApproval,
                (OpeningPlanApproval.shop_id == OpeningImportPlan.shop_id)
                & (OpeningPlanApproval.plan_id == OpeningImportPlan.id),
            )
            .where(OpeningImportPlan.shop_id == shop_id, OpeningImportPlan.session_id == session_id)
        )
        if plan_id is not None:
            plan = db.get(OpeningImportPlan, (shop_id, plan_id))
            if plan is None or plan.session_id != session_id:
                raise not_found()
            query = query.where(OpeningImportPlan.id == plan_id)
        if cursor is not None:
            query = query.where(OpeningImportPlan.id > UUID(cursor_position(cursor, scope)))
        plans = db.execute(query.order_by(OpeningImportPlan.id).limit(limit + 1)).all()
        counts = evidence_review_counts(db, session)
        posted_count, posted, effective = session_posted_totals(db, session)
        return ImportReconciliationReport(
            session_id=session_id,
            canceled=session.canceled_at_us is not None,
            unreviewed_record_count=counts.get("unreviewed", 0),
            eligible_record_count=counts.get("eligible", 0),
            archived_record_count=counts.get("archived", 0),
            posted_batch_count=posted_count,
            posted_total_paisa=posted,
            effective_total_paisa=effective,
            items=reconcile_plans(db, shop_id, plans[:limit]),
            next_cursor=signed_cursor(str(plans[limit - 1][0].id), scope)
            if len(plans) > limit
            else None,
            as_of=datetime_at(now_us),
        )


@approval_router.post("/{plan_id}/approve", response_model=OpeningPlanApprovalView)
def approve_import(
    plan_id: UUID, body: OpeningPlanApprovalRequest, request: Request, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return approve_opening_plan(
            db, shop_id, plan_id, body, now_us, request.app.state.evidence_storage_path
        )


def authorize_upload(ledger, session_id):
    with ledger.scope() as (db, shop_id, _now_us):
        get_session(db, shop_id, session_id)


async def read_form(request: Request):
    media_type, options = parse_options_header(request.headers.get("content-type", ""))
    if media_type != b"multipart/form-data":
        raise LedgerError(415, "UNSUPPORTED_MEDIA_TYPE", "multipart/form-data আকারে ফাইল পাঠান।")
    boundary = options.get(b"boundary", b"")
    if not 1 <= len(boundary) <= 70:
        raise invalid_file()
    data = bytearray()
    try:
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_FILE_BYTES + UPLOAD_OVERHEAD:
                raise evidence_limit()
            data.extend(chunk)
    except ClientDisconnect:
        raise invalid_file() from None
    if not data.endswith((b"\r\n--" + boundary + b"--", b"\r\n--" + boundary + b"--\r\n")):
        raise invalid_file()

    async def bounded_stream():
        yield bytes(data)

    try:
        return await MultiPartParser(
            request.headers, bounded_stream(), max_files=1, max_fields=1, max_part_size=4096
        ).parse()
    except (MultiPartException, MultipartParseError):
        raise invalid_file() from None


def store_upload(ledger, root, session_id, filename, label, data):
    file_format = validate_evidence(filename, data)
    path = None
    try:
        with ledger.scope(write=True) as (db, shop_id, now_us):
            result, path = attach_original(
                db,
                root,
                shop_id,
                session_id,
                now_us,
                filename=filename,
                label=label,
                file_format=file_format,
                data=data,
            )
        return result
    except Exception:
        if path is not None:
            try:
                if db.get(SourceFile, (shop_id, result.id)) is None:
                    path.unlink(missing_ok=True)
            except (OSError, SQLAlchemyError):
                # A database outage can make the commit outcome uncertain. Keep the inaccessible file.
                pass
            finally:
                db.rollback()
        raise


@router.post(
    "/{session_id}/files",
    response_model=EvidenceFileView,
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "additionalProperties": False,
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "label": {"type": "string", "maxLength": 100},
                        },
                    }
                }
            },
        }
    },
)
async def upload_evidence(session_id: UUID, request: Request, ledger: LedgerRequestDep):
    await run_in_threadpool(authorize_upload, ledger, session_id)
    form = await read_form(request)
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile) or set(form) - {"file", "label"}:
            raise invalid_file()
        try:
            filename = validate_display_name(file.filename)
            if not filename or len(filename) > 200 or any(char in filename for char in "\\/:"):
                raise ValueError("Invalid filename")
            meta = EvidenceUploadMetadata(label=form.get("label"))
        except (ValueError, ValidationError):
            raise invalid_file() from None
        if file.size is not None and file.size > MAX_FILE_BYTES:
            raise evidence_limit()
        data = await file.read(MAX_FILE_BYTES + 1)
        return await run_in_threadpool(
            store_upload,
            ledger,
            request.app.state.evidence_storage_path,
            session_id,
            filename,
            meta.label,
            data,
        )
    finally:
        await form.close()


@router.get(
    "/{session_id}/files/{file_id}",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
def download_evidence(session_id: UUID, file_id: UUID, request: Request, ledger: LedgerRequestDep):
    with ledger.scope() as (db, shop_id, _now_us):
        row, data = read_original(
            db, request.app.state.evidence_storage_path, shop_id, session_id, file_id
        )
        extension = row.format
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="evidence-{file_id}.{extension}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )
