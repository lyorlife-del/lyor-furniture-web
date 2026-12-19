from hmac import compare_digest
from time import monotonic

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from app.integrations.odoo_sync_gcp import TICK_PATH, WORK_PATH


class LegacyHttpLimits:
    def __init__(self, app):
        self.app = app
        self.windows = {}
        self.interest_windows = {}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = getattr(scope["app"].state, "settings", None)
        if settings is not None and settings.environment == "staging":
            method, path = scope["method"], scope["path"]
            webhook = method == "POST" and path == "/api/v1/webhooks/odoo/product-template"
            healthy = method == "GET" and path == "/api/v1/health"
            sync = method == "POST" and path in {TICK_PATH, WORK_PATH}
            if not webhook and not healthy and not sync:
                secret = settings.staging_proxy_secret.get_secret_value().encode()
                supplied = Headers(scope=scope).get("x-lyor-staging-proxy", "").encode()
                if not compare_digest(secret, supplied):
                    await JSONResponse({"message": "Authentication required"}, 401)(scope, receive, send)
                    return
                rental_pilot = settings.staging_rental_enquiries_enabled and (method, path) in {
                    ("PUT", "/api/v1/cart"), ("POST", "/api/v1/rental-enquiries"),
                }
                if not (method == "GET" or rental_pilot or (method == "POST" and path.startswith("/api/v1/products/")
                                                            and path.endswith("/availability-interest"))):
                    await JSONResponse({"message": "This action is disabled in staging"}, 403)(scope, receive, send)
                    return
        client = scope.get("client")
        host = client[0] if client else ""
        now = monotonic()
        if len(self.windows) > 1000:
            self.windows = {ip: window for ip, window in self.windows.items() if window[1] > now}
        count, reset = self.windows.get(host, (0, now))
        if reset <= now:
            count, reset = 0, now + 60
        self.windows[host] = (count + 1, reset)
        if count >= 180:
            await JSONResponse({"message": "Too many requests. Please wait a minute."}, 429)(
                scope, receive, send
            )
            return
        if scope["method"] == "POST" and (scope["path"].rstrip("/") in {"/api/v1/serviceability/interests", "/api/v1/rental-enquiries"}
                                          or scope["path"].endswith("/availability-interest")):
            if len(self.interest_windows) > 1000:
                self.interest_windows = {ip: window for ip, window in self.interest_windows.items() if window[1] > now}
            count, reset = self.interest_windows.get(host, (0, now))
            if reset <= now:
                count, reset = 0, now + 60
            self.interest_windows[host] = (count + 1, reset)
            if count >= 12:
                await JSONResponse({
                    "statusCode": 429, "error": "Too Many Requests", "code": "interest_throttled",
                    "retryable": True, "message": "Please wait a minute before sending another interest request.",
                }, 429, headers={"Cache-Control": "no-store", "Retry-After": str(max(1, int(reset - now) + 1))})(
                    scope, receive, send,
                )
                return
        if scope["method"] in {"POST", "PUT", "PATCH"}:
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > 128 * 1024:
                    await JSONResponse({"statusCode": 413, "message": "Request body is too large"}, 413)(
                        scope, receive, send
                    )
                    return
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            pending = bytes(body)
            content_type = dict(scope["headers"]).get(b"content-type", b"")
            if not pending and content_type.partition(b";")[0].strip().lower() == b"application/json":
                await JSONResponse({
                    "statusCode": 400,
                    "message": "Body cannot be empty when content-type is set to 'application/json'",
                }, 400)(scope, receive, send)
                return
            original_receive = receive

            async def replay():
                nonlocal pending
                if pending is None:
                    return await original_receive()
                chunk, pending = pending, None
                return {"type": "http.request", "body": chunk, "more_body": False}

            receive = replay
        await self.app(scope, receive, send)
