"""Public verified registration/login and protected identity/revocation routes."""

import logging
import secrets
from typing import Annotated

from auth.auth import (
    Identity,
    IssuedSession,
    current_identity,
    refresh_session,
    revoke_sessions,
    utc_now_us,
)
from auth.delivery import DeliveryUnavailable
from auth.recovery import request_reset, reset_password
from auth.registration import consume_rate_limit, login, resend_verification, signup, verify_email
from database import get_db
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from schemas import (
    NEW_PASSWORD_MAX_LENGTH,
    NEW_PASSWORD_MIN_LENGTH,
    CredentialsRequest,
    EmailRequest,
    EmailVerified,
    EmptyRequest,
    ErrorEnvelope,
    LoginResponse,
    OwnerIdentity,
    RecoveryAccepted,
    RefreshRequest,
    ResetPasswordRequest,
    SignupAccepted,
    SignupRequest,
    VerifyEmailRequest,
)
from shop import owner_shop, shop_details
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

public_router = APIRouter(
    prefix="/api/v1/auth",
    tags=["authentication"],
    responses={code: {"model": ErrorEnvelope} for code in (400, 401, 413, 415, 422, 429, 500, 503)},
)

verification_router = APIRouter(tags=["authentication"])
logger = logging.getLogger(__name__)


@verification_router.get("/auth/verify-email", response_class=HTMLResponse, include_in_schema=False)
def verification_link_page() -> HTMLResponse:
    # The fragment never reaches the server. A deliberate confirmation POST means
    # mail scanners and GET prefetches cannot consume the single-use credential.
    nonce = secrets.token_urlsafe(16)
    page = """<!doctype html><html lang="bn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>HishabAI — Email verification</title><body>
<h1>ইমেইল যাচাই</h1><p id="status" role="status">আপনি নিবন্ধন করে থাকলে নিচের বোতাম চাপুন।</p>
<button id="verify" type="button">ইমেইল যাচাই করুন</button>
<p><a href="/docs">API documentation</a></p>
<noscript>এই verification link ব্যবহার করতে JavaScript চালু করুন।</noscript>
<script nonce="NONCE_VALUE">
let token = new URLSearchParams(window.location.hash.slice(1)).get('token');
history.replaceState(null, '', window.location.pathname);
const button = document.getElementById('verify');
const status = document.getElementById('status');
if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
  button.disabled = true;
  status.textContent = 'লিংকটি সঠিক নয়। নতুন verification email অনুরোধ করুন।';
}
button.addEventListener('click', async () => {
  button.disabled = true;
  try {
    const response = await fetch('/api/v1/auth/verify-email', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({verification_token: token}), credentials: 'omit'
    });
    const result = await response.json();
    if (response.ok) {
      token = '';
      status.textContent = 'ইমেইল যাচাই হয়েছে। এখন লগইন করতে পারবেন।';
    } else {
      status.textContent = result.error?.message_bn || 'যাচাই করা যায়নি। আবার চেষ্টা করুন।';
      button.disabled = ![429, 503, 500].includes(response.status);
    }
  } catch (_) {
    status.textContent = 'সংযোগ পাওয়া যায়নি। আবার চেষ্টা করুন।';
    button.disabled = false;
  }
});
</script></body></html>""".replace("NONCE_VALUE", nonce)
    return credential_page(page, nonce)


def credential_page(page: str, nonce: str) -> HTMLResponse:
    return HTMLResponse(
        page,
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        },
    )


@verification_router.get(
    "/auth/reset-password", response_class=HTMLResponse, include_in_schema=False
)
def reset_link_page() -> HTMLResponse:
    nonce = secrets.token_urlsafe(16)
    page = """<!doctype html><html lang="bn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>HishabAI | পাসওয়ার্ড পরিবর্তন</title>
<h1>পাসওয়ার্ড পরিবর্তন</h1>
<p id="status" role="status">৬ থেকে ৮ অক্ষরের নতুন পাসওয়ার্ড দিন।</p>
<label for="password">নতুন পাসওয়ার্ড</label>
<input id="password" type="password" autocomplete="new-password">
<button id="reset" type="button">পাসওয়ার্ড পরিবর্তন করুন</button>
<noscript>এই লিংক ব্যবহার করতে JavaScript চালু করুন।</noscript>
<script nonce="NONCE_VALUE">
let token = new URLSearchParams(location.hash.slice(1)).get('token');
history.replaceState(null, '', location.pathname);
const button = document.getElementById('reset');
const password = document.getElementById('password');
const status = document.getElementById('status');
if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
  button.disabled = true;
  status.textContent = 'নতুন পাসওয়ার্ড পরিবর্তনের লিংক অনুরোধ করুন।';
}
button.addEventListener('click', async () => {
  const length = Array.from(password.value).length;
  if (length < PASSWORD_MIN_VALUE || length > PASSWORD_MAX_VALUE) {
    status.textContent = '৬ থেকে ৮ অক্ষরের পাসওয়ার্ড দিন।';
    return;
  }
  button.disabled = true;
  try {
    const response = await fetch('/api/v1/auth/reset-password', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({reset_token: token, new_password: password.value}),
      credentials: 'omit'
    });
    if (response.ok) {
      token = '';
      password.value = '';
      password.disabled = true;
      status.textContent = 'পাসওয়ার্ড পরিবর্তন হয়েছে। এখন লগইন করুন।';
    } else {
      const result = await response.json();
      status.textContent = result.error.message_bn;
      button.disabled = response.status === 400;
    }
  } catch (_) {
    status.textContent = 'সংযোগ পাওয়া যায়নি। আবার চেষ্টা করুন।';
    button.disabled = false;
  }
});
</script></html>"""
    page = (
        page.replace("NONCE_VALUE", nonce)
        .replace("PASSWORD_MIN_VALUE", str(NEW_PASSWORD_MIN_LENGTH))
        .replace("PASSWORD_MAX_VALUE", str(NEW_PASSWORD_MAX_LENGTH))
    )
    return credential_page(page, nonce)


def reserve_attempt(request: Request, db: Session, action: str, email: str, now_us: int) -> None:
    # Never derive the peer from untrusted Forwarded/X-Forwarded-For headers.
    peer = request.client.host if request.client else "unknown"
    consume_rate_limit(db, action, email, peer, now_us)


@public_router.post("/signup", response_model=SignupAccepted, status_code=202)
def register(body: SignupRequest, request: Request, db: DatabaseSession, now_us: Now):
    reserve_attempt(request, db, "signup", body.email, now_us)
    delivery = request.app.state.verification_delivery
    delivery.ensure_available()
    signup(db, body.email, body.password.get_secret_value(), now_us, delivery.send)
    return SignupAccepted()


@public_router.post("/verify-email", response_model=EmailVerified)
def confirm_email(body: VerifyEmailRequest, request: Request, db: DatabaseSession, now_us: Now):
    token = body.verification_token.get_secret_value()
    reserve_attempt(request, db, "verify", token, now_us)
    verify_email(db, token, now_us)
    return EmailVerified()


@public_router.post("/resend-verification", response_model=SignupAccepted, status_code=202)
def resend(body: EmailRequest, request: Request, db: DatabaseSession, now_us: Now):
    # Signup and resend share one send quota to prevent bypassing email limits.
    reserve_attempt(request, db, "signup", body.email, now_us)
    delivery = request.app.state.verification_delivery
    delivery.ensure_available()
    resend_verification(db, body.email, now_us, delivery.send)
    return SignupAccepted()


@public_router.post("/login", response_model=LoginResponse)
def password_login(body: CredentialsRequest, request: Request, db: DatabaseSession, now_us: Now):
    reserve_attempt(request, db, "login", body.email, now_us)
    credential = login(db, body.email, body.password.get_secret_value(), now_us)
    return session_response(credential, now_us)


def session_response(credential: IssuedSession, now_us: int) -> LoginResponse:
    return LoginResponse(
        access_token=credential.token,
        expires_in=(credential.expires_at_us - now_us) // 1_000_000,
        refresh_token=credential.refresh_token,
        refresh_expires_in=(credential.refresh_expires_at_us - now_us) // 1_000_000,
    )


@public_router.post("/forgot-password", response_model=RecoveryAccepted, status_code=202)
def forgot_password(body: EmailRequest, request: Request, db: DatabaseSession, now_us: Now):
    reserve_attempt(request, db, "forgot", body.email, now_us)
    delivery = request.app.state.verification_delivery
    try:
        delivery.ensure_available()
        request_reset(db, body.email, now_us, delivery.send_reset)
    except DeliveryUnavailable:
        # Keep the same response even if SMTP rejects a specific recipient.
        logger.warning("reset_delivery_unavailable request_id=%s", request.state.request_id)
    return RecoveryAccepted()


@public_router.post("/reset-password", status_code=204)
def confirm_reset(body: ResetPasswordRequest, request: Request, db: DatabaseSession, now_us: Now):
    token = body.reset_token.get_secret_value()
    reserve_attempt(request, db, "reset", token, now_us)
    reset_password(db, token, body.new_password.get_secret_value(), now_us)
    return Response(status_code=204)


@public_router.post("/refresh", response_model=LoginResponse)
def refresh(body: RefreshRequest, request: Request, db: DatabaseSession, now_us: Now):
    token = body.refresh_token.get_secret_value()
    reserve_attempt(request, db, "refresh", token, now_us)
    return session_response(refresh_session(db, token, now_us), now_us)


@router.get("/me", response_model=OwnerIdentity)
def me(identity: VerifiedIdentity, db: DatabaseSession) -> OwnerIdentity:
    shop = owner_shop(db, identity.user_id)
    return OwnerIdentity(user_id=identity.user_id, shop=shop_details(shop) if shop else None)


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
