"""FastAPI entry point, protected identity boundary and safe error responses."""

import logging
from contextlib import asynccontextmanager
from ipaddress import ip_address
from uuid import UUID, uuid4

from auth.auth import (
    AuthenticationError,
    DatabaseIdentityVerifier,
    IdentityVerifier,
    ensure_real_verifier,
)
from auth.delivery import (
    DeliveryUnavailable,
    VerificationDelivery,
    configured_delivery,
    ensure_delivery_configuration,
)
from auth.http import AuthRequestLimits
from auth.recovery import ResetError
from auth.registration import CredentialsError, RateLimitError, VerificationError
from config import Settings, get_settings
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from ledger import LedgerError
from routers.account_exports import router as account_exports_router
from routers.assistant import router as assistant_router
from routers.catalog import router as catalog_router
from routers.evidence import approval_router as import_approval_router
from routers.evidence import router as evidence_router
from routers.health import router as health_router
from routers.identity import public_router as public_identity_router
from routers.identity import router as identity_router
from routers.identity import verification_router
from routers.inventory import router as inventory_router
from routers.ledger import router as ledger_router
from routers.notifications import router as notifications_router
from routers.privacy import router as privacy_router
from routers.purchasing import router as purchasing_router
from routers.reports import router as reports_router
from routers.sales import router as sales_router
from routers.shops import router as shops_router
from shop import ShopBootstrapConflict
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: Settings | None = None,
    identity_verifier: IdentityVerifier | None = None,
    verification_delivery: VerificationDelivery | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        ensure_real_verifier(application, settings.app_environment)
        ensure_delivery_configuration(application, settings)
        yield

    application = FastAPI(title="HishabAI", version="0.1.0", lifespan=lifespan)
    application.state.environment = settings.app_environment
    application.state.evidence_storage_path = settings.evidence_storage_path
    application.state.account_export_path = settings.account_export_path
    if verification_delivery is not None and settings.app_environment != "test":
        raise RuntimeError("Mail delivery injection requires test environment")
    application.state.verification_delivery = verification_delivery or configured_delivery(settings)
    application.state.identity_verifier = (
        identity_verifier if identity_verifier is not None else DatabaseIdentityVerifier()
    )
    ensure_real_verifier(application, settings.app_environment)
    application.add_middleware(AuthRequestLimits)

    def error_response(
        request: Request, status: int, code: str, message: str, entry_ids: list[UUID] | None = None
    ) -> JSONResponse:
        headers = {"Cache-Control": "no-store", "X-Request-ID": request.state.request_id}
        if status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        error = {"code": code, "message_bn": message, "request_id": request.state.request_id}
        if entry_ids is not None:
            error["entry_ids"] = [str(entry_id) for entry_id in entry_ids]
        return JSONResponse(status_code=status, content={"error": error}, headers=headers)

    @application.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = str(uuid4())
        if settings.verification_mail_mode == "mailpit" and request.url.path.startswith("/api/"):
            try:
                loopback = (
                    request.client is not None and ip_address(request.client.host).is_loopback
                )
            except ValueError:
                loopback = False
            if not loopback:
                return error_response(
                    request, 403, "LOCAL_DEVELOPMENT_ONLY", "এই সেবা শুধু স্থানীয় পরীক্ষার জন্য।"
                )
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 -- final HTTP boundary; never expose internals
            logger.error(
                "request_failed request_id=%s type=%s", request.state.request_id, type(exc).__name__
            )
            response = error_response(request, 500, "INTERNAL_ERROR", "অনুরোধটি সম্পন্ন করা যায়নি।")
        response.headers["X-Request-ID"] = request.state.request_id
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(AuthenticationError)
    async def authentication_error(request: Request, _exc: AuthenticationError):
        return error_response(request, 401, "AUTH_REQUIRED", "আবার লগইন করুন।")

    @application.exception_handler(CredentialsError)
    async def credentials_error(request: Request, _exc: CredentialsError):
        return error_response(request, 401, "INVALID_CREDENTIALS", "ইমেইল বা পাসওয়ার্ড যাচাই করা যায়নি।")

    @application.exception_handler(VerificationError)
    async def verification_error(request: Request, _exc: VerificationError):
        return error_response(
            request, 400, "VERIFICATION_INVALID", "যাচাইয়ের তথ্য সঠিক নয় অথবা মেয়াদ শেষ।"
        )

    @application.exception_handler(ResetError)
    async def reset_error(request: Request, _exc: ResetError):
        return error_response(
            request, 400, "RESET_INVALID", "পাসওয়ার্ড পরিবর্তনের লিংকটি সঠিক নয় অথবা মেয়াদ শেষ।"
        )

    @application.exception_handler(RateLimitError)
    async def rate_limit_error(request: Request, exc: RateLimitError):
        response = error_response(
            request, 429, "RATE_LIMITED", "অনেকবার চেষ্টা হয়েছে। কিছুক্ষণ পরে চেষ্টা করুন।"
        )
        response.headers["Retry-After"] = str(exc.retry_after)
        return response

    @application.exception_handler(ShopBootstrapConflict)
    async def shop_conflict(request: Request, exc: ShopBootstrapConflict):
        return error_response(request, 409, exc.code, exc.message_bn)

    @application.exception_handler(LedgerError)
    async def ledger_error(request: Request, exc: LedgerError):
        return error_response(request, exc.status, exc.code, exc.message_bn, exc.entry_ids)

    @application.exception_handler(DeliveryUnavailable)
    async def delivery_error(request: Request, _exc: DeliveryUnavailable):
        logger.warning("verification_delivery_unavailable request_id=%s", request.state.request_id)
        return error_response(
            request, 503, "DELIVERY_UNAVAILABLE", "ইমেইল পাঠানো যায়নি। পরে আবার চেষ্টা করুন।"
        )

    @application.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, _exc: SQLAlchemyError):
        logger.warning("database_unavailable request_id=%s", request.state.request_id)
        return error_response(
            request, 503, "DEPENDENCY_UNAVAILABLE", "সেবা সাময়িকভাবে অনুপলব্ধ। পরে চেষ্টা করুন।"
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, _exc: RequestValidationError):
        return error_response(request, 422, "INVALID_INPUT", "দেওয়া তথ্য সঠিক নয়।")

    application.include_router(health_router)
    application.include_router(identity_router)
    application.include_router(shops_router)
    application.include_router(ledger_router)
    application.include_router(reports_router)
    application.include_router(catalog_router)
    application.include_router(purchasing_router)
    application.include_router(sales_router)
    application.include_router(inventory_router)
    application.include_router(evidence_router)
    application.include_router(import_approval_router)
    application.include_router(notifications_router)
    application.include_router(assistant_router)
    application.include_router(account_exports_router)
    application.include_router(privacy_router)
    application.include_router(public_identity_router)
    application.include_router(verification_router)
    return application


app = create_app()
