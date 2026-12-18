"""Bound untrusted JSON payloads before application work."""

from uuid import uuid4

from fastapi.responses import JSONResponse

PUBLIC_AUTH_PATHS = {
    "/api/v1/auth/signup",
    "/api/v1/auth/verify-email",
    "/api/v1/auth/login",
    "/api/v1/auth/resend-verification",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/reset-password",
    "/api/v1/auth/refresh",
}
BOUNDED_JSON_PATHS = PUBLIC_AUTH_PATHS | {
    "/api/v1/account/export",
    "/api/v1/account/privacy-requests",
    "/api/v1/assistant/query",
    "/api/v1/shops",
    "/api/v1/customers",
    "/api/v1/entries",
    "/api/v1/correction-plans",
    "/api/v1/products",
    "/api/v1/suppliers",
    "/api/v1/purchases",
    "/api/v1/supplier-payments",
    "/api/v1/shop/sales-mode/activate",
    "/api/v1/sales",
    "/api/v1/inventory/adjustments",
    "/api/v1/migration/sessions",
}
MAX_AUTH_BODY_BYTES = 8192


class AuthRequestLimits:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"].rstrip("/")
        method = scope["method"]
        if not (
            (
                method == "POST"
                and (
                    path in BOUNDED_JSON_PATHS
                    or (path.startswith("/api/v1/customers/") and path.endswith("/writeoffs"))
                    or (path.startswith("/api/v1/entries/") and path.endswith("/revisions"))
                    or (path.startswith("/api/v1/correction-plans/") and path.endswith("/commit"))
                    or (path.startswith("/api/v1/purchases/") and path.endswith("/receive"))
                    or (
                        path.startswith("/api/v1/sales/")
                        and path.endswith(("/returns", "/adjustments"))
                    )
                    or (path.startswith("/api/v1/purchase-receipts/") and path.endswith("/returns"))
                    or (path.startswith("/api/v1/migration/plans/") and path.endswith("/approve"))
                    or (
                        path.startswith("/api/v1/migration/sessions/")
                        and path.endswith(
                            ("/analyze", "/cancel", "/decisions", "/plans", "/commit")
                        )
                    )
                )
            )
            or (
                method == "PATCH"
                and path.startswith(
                    (
                        "/api/v1/customers/",
                        "/api/v1/products/",
                        "/api/v1/migration/sessions/",
                        "/api/v1/notifications/",
                    )
                )
            )
            or (method == "PUT" and path.startswith("/api/v1/shop/day-coverage/"))
        ):
            await self.app(scope, receive, send)
            return

        async def reject(status, code, message):
            request_id = scope.get("state", {}).get("request_id", str(uuid4()))
            response = JSONResponse(
                status_code=status,
                content={"error": {"code": code, "message_bn": message, "request_id": request_id}},
                headers={"Cache-Control": "no-store", "X-Request-ID": request_id},
            )
            await response(scope, receive, send)

        headers = dict(scope["headers"])
        if (
            headers.get(b"content-type", b"").split(b";", 1)[0].strip().lower()
            != b"application/json"
        ):
            await reject(415, "UNSUPPORTED_MEDIA_TYPE", "JSON আকারে তথ্য পাঠান।")
            return
        chunks = []
        total = 0
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            chunk = event.get("body", b"")
            total += len(chunk)
            if total > MAX_AUTH_BODY_BYTES:
                await reject(413, "REQUEST_TOO_LARGE", "পাঠানো তথ্যের আকার বেশি।")
                return
            chunks.append(chunk)
            if not event.get("more_body", False):
                break
        body = b"".join(chunks)
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
