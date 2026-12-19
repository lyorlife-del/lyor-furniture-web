"""Cloud Tasks transport and verification for Google service-account ID tokens."""

import asyncio
import base64
import json
from datetime import UTC
import re
from time import monotonic
from urllib.parse import urlsplit

from google.auth import jwt
from google.auth.exceptions import GoogleAuthError
import httpx

from app.integrations.odoo_catalog import CatalogCheckError

CERTS_URL = "https://www.googleapis.com/oauth2/v1/certs"
METADATA_TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
QUEUE_PATH = re.compile(r"projects/[a-z0-9-]+/locations/[a-z0-9-]+/queues/[a-zA-Z0-9_-]+\Z")
WORK_PATH = "/api/v1/internal/odoo-sync/work"
TICK_PATH = "/api/v1/internal/odoo-sync/tick"
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


class GoogleIdentity:
    def __init__(self):
        self.certs = {}
        self.until = 0.0
        self.lock = asyncio.Lock()

    async def verify(self, authorization, audience, email):
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token or len(token) > 12_000 or not audience or not email:
            return False
        async with self.lock:
            if monotonic() >= self.until:
                async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
                    response = await client.get(CERTS_URL)
                    response.raise_for_status()
                certs = response.json()
                if not isinstance(certs, dict) or not certs or not all(isinstance(pem, str) for pem in certs.values()):
                    raise CatalogCheckError("Google signing keys are unavailable", code="oidc_unavailable", retryable=True)
                lifetime = re.search(r"max-age=(\d+)", response.headers.get("Cache-Control", ""))
                self.certs = certs
                self.until = monotonic() + min(int(lifetime[1]) if lifetime else 300, 3600)
        try:
            claims = jwt.decode(token, certs=self.certs, audience=audience, clock_skew_in_seconds=15)
        except (GoogleAuthError, TypeError, ValueError, KeyError):
            return False
        return (claims.get("iss") in GOOGLE_ISSUERS and claims.get("email_verified") is True
                and claims.get("email") == email and bool(claims.get("sub")))


class CloudTasks:
    def __init__(self, settings):
        self.queue = settings.odoo_sync_queue or ""
        self.audience = settings.odoo_sync_audience or ""
        origin = urlsplit(self.audience)
        if (not QUEUE_PATH.fullmatch(self.queue) or origin.scheme != "https" or not origin.hostname
                or not origin.hostname.endswith(".run.app") or origin.netloc != origin.hostname
                or origin.path or origin.query or origin.fragment or not settings.odoo_sync_task_email):
            raise CatalogCheckError("Invalid Cloud Tasks configuration", code="queue_config")
        self.email = settings.odoo_sync_task_email
        self.client = httpx.AsyncClient(timeout=4, trust_env=False)
        self.access_token = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.client.aclose()

    async def send(self, work):
        try:
            if not self.access_token:
                response = await self.client.get(METADATA_TOKEN_URL, headers={"Metadata-Flavor": "Google"})
                response.raise_for_status()
                if response.headers.get("Metadata-Flavor") != "Google":
                    raise ValueError("Unexpected metadata response")
                self.access_token = response.json()["access_token"]
            body = {key: work[key] for key in ("template_id", "generation", "delivery")}
            task = {
                "name": f"{self.queue}/tasks/odoo-{work['generation']}-{work['delivery']}",
                "scheduleTime": work["due_at"].astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "dispatchDeadline": "100s",
                "httpRequest": {
                    "httpMethod": "POST", "url": self.audience + WORK_PATH,
                    "headers": {"Content-Type": "application/json"},
                    "body": base64.b64encode(json.dumps(body).encode()).decode(),
                    "oidcToken": {"serviceAccountEmail": self.email, "audience": self.audience},
                },
            }
            response = await self.client.post(f"https://cloudtasks.googleapis.com/v2/{self.queue}/tasks",
                                             headers={"Authorization": f"Bearer {self.access_token}"}, json={"task": task})
            if response.status_code != 409:
                response.raise_for_status()
        except (httpx.HTTPError, KeyError, ValueError) as error:
            code = "queue_transport"
            if isinstance(error, httpx.HTTPStatusError):
                code = f"queue_http_{error.response.status_code}"
            raise CatalogCheckError("Cloud Tasks request failed", code=code, retryable=True) from None
