"""FastAPI entry point, protected identity boundary and safe error responses."""

import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from auth.auth import (
    AuthenticationError,
    DatabaseIdentityVerifier,
    IdentityVerifier,
    ensure_real_verifier,
)
from config import Settings, get_settings
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from routers.health import router as health_router
from routers.identity import router as identity_router
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


def create_app(
    *, settings: Settings | None = None, identity_verifier: IdentityVerifier | None = None
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        ensure_real_verifier(application, settings.app_environment)
        yield

    application = FastAPI(title="HishabAI", version="0.1.0", lifespan=lifespan)
    application.state.environment = settings.app_environment
    application.state.identity_verifier = (
        identity_verifier if identity_verifier is not None else DatabaseIdentityVerifier()
    )
    ensure_real_verifier(application, settings.app_environment)

    def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
        headers = {"Cache-Control": "no-store", "X-Request-ID": request.state.request_id}
        if status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        return JSONResponse(
            status_code=status,
            content={
                "error": {
                    "code": code,
                    "message_bn": message,
                    "request_id": request.state.request_id,
                }
            },
            headers=headers,
        )

    @application.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = str(uuid4())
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
    return application


app = create_app()
