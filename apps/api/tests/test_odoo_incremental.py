from asyncio import SelectorEventLoop, gather
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from os import getenv
from uuid import uuid4

import httpx
import pytest
from asgi_lifespan import LifespanManager
from sqlalchemy import func, select, update

from app.core.config import Settings
from app.db.local import local_fixture_url
from app.db.odoo_sync import checkpoints, work
from app.db.serviceability import odoo_images
from app.integrations import odoo_sync
from app.integrations.odoo_catalog import CatalogCheckError
from app.integrations.odoo_events import ProductEvent
from app.integrations.odoo_sync_source import RevisionMedia, changed_page, resolve as resolve_source
from app.integrations.odoo_sync_state import commit_page, current, fingerprint, release_scan, scan_claim
from app.main import create_app


@pytest.fixture
def anyio_backend():
    return "asyncio", {"loop_factory": SelectorEventLoop}


def settings(url=None):
    return Settings(environment="test", demo_mode=True, odoo_incremental_enabled=True,
                    database_url=url or "postgresql://lyor_test@127.0.0.1:5433/lyor_test_mock",
                    odoo_database="incremental-test-" + uuid4().hex, odoo_api_key="dummy-read-key",
                    quote_secret="incremental-sync-isolated-quote-key",
                    odoo_sync_scheduler_email="scheduler@example.invalid", odoo_sync_task_email="worker@example.invalid")


def test_cursor_pages_same_second_by_id():
    now = datetime(2026, 12, 12, tzinfo=UTC)
    calls = []

    class Fake:
        def read(self, stream, arguments):
            calls.append(arguments)
            if arguments["limit"] == 1:
                return [{"id": 9, "write_date": "2026-12-12 00:00:00.120001"}]
            return [{"id": 8, "write_date": "2026-12-12 00:00:00.910022"},
                    {"id": 9, "write_date": "2026-12-12 00:00:00.120001"}]

    page = changed_page(Fake(), "product.template", [], (now, 7), now)
    assert [key for key, _ in page] == [(now, 8), (now, 9)]
    assert calls[1]["order"] == "id asc"
    assert ["id", ">", 7] in calls[1]["domain"]
    assert ["write_date", "<", "2026-12-12 00:00:01"] in calls[1]["domain"]


def test_media_reuses_existing_checksum_after_metadata_change(monkeypatch):
    from app.integrations import odoo_sync_source
    digest = "a" * 64
    previous = {"ir.attachment:21:datas": {"revision": fingerprint(["checksum", "source-sha1"]), "digest": digest}}
    media = RevisionMedia(type("Event", (), {"product_id": "odoo-live-14"})(), previous, {digest},
                          lambda *_: pytest.fail("unexpected blob write"), audit=True)

    def read(*args, **kwargs):
        assert "datas" not in args[-1]
        return {21: {"type": "binary", "checksum": "source-sha1", "write_date": "2026-12-12 00:00:00"}}

    monkeypatch.setattr(odoo_sync_source, "read_rows", read)
    assert media.attachments(None, None, None, [21]) == [f"/api/odoo-images/odoo-live-14/{digest}"]
    assert media.links == {("ir.attachment", 21)}


def test_independent_child_changes_and_daily_only_hard_removal():
    now = datetime.now(UTC)
    known = {14, 15}
    owners = {"product.product": {21: {14}}, "product.image": {40: {14}}, "ir.attachment": {41: {14, 15}}}
    changed_variant = [((now, 21), {"product_tmpl_id": 15, "active": False})]
    assert next(odoo_sync.samples_for("product.product", changed_variant, known, owners))[3] == {14, 15}
    changed_gallery = [((now, 40), {"product_tmpl_id": False, "product_variant_id": 21, "sequence": 10})]
    assert next(odoo_sync.samples_for("product.image", changed_gallery, known, owners))[3] == {14}
    assert next(odoo_sync.samples_for("ir.attachment", [((now, 41), {"checksum": "new"})], known, owners))[3] == {14, 15}

    class Missing:
        def template(self, identifier):
            return None, None

        def read(self, model, arguments):
            return [{"id": 15}]

    with pytest.raises(CatalogCheckError, match="Could not confirm", check=lambda error: error.retryable):
        resolve_source(Missing(), 14, {}, set(), None, audit=False)
    assert resolve_source(Missing(), 14, {}, set(), None, audit=True) == (None, {"written_at": None}, set())


@pytest.mark.anyio
async def test_oidc_checks_signed_identity_and_audience():
    from time import monotonic, time

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from google.auth import crypt, jwt

    from app.integrations.odoo_sync_gcp import GoogleIdentity

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signer = crypt.RSASigner.from_string(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ), key_id="local")
    verifier = GoogleIdentity()
    verifier.certs = {"local": key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()}
    verifier.until = monotonic() + 60
    email = "worker@example.invalid"
    audience = "https://api-staging.example.invalid"
    claims = dict(iat=int(time()), exp=int(time()) + 60, iss="https://accounts.google.com", sub="123",
                  email=email, email_verified=True, aud=audience)
    token = "Bearer " + jwt.encode(signer, claims).decode()
    assert await verifier.verify(token, audience, email)
    assert not await verifier.verify(token, audience + "/other", email)
    assert not await verifier.verify(token, audience, "scheduler@example.invalid")
    unsigned_email = "Bearer " + jwt.encode(signer, claims | {"email_verified": False}).decode()
    assert not await verifier.verify(unsigned_email, audience, email)


@pytest.mark.anyio
async def test_private_sync_routes_require_the_correct_caller(monkeypatch):
    from app.api.v1 import odoo_sync as routes
    from app.integrations.odoo_sync_gcp import GoogleIdentity

    async def verify(self, authorization, audience, email):
        return authorization == "Bearer signed-for-scheduler" and email == "scheduler@example.invalid"

    async def discover(*args, **kwargs):
        assert kwargs["dry_run"]
        return {"outcome": "complete"}

    monkeypatch.setattr(GoogleIdentity, "verify", verify)
    monkeypatch.setattr(routes, "discover", discover)
    app = create_app(settings())
    async with LifespanManager(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        tick = "/api/v1/internal/odoo-sync/tick"
        assert (await client.post(tick, json={"dry_run": True})).status_code == 401
        headers = {"Authorization": "Bearer signed-for-scheduler"}
        assert (await client.post(tick, json={"dry_run": True}, headers=headers)).json() == {"outcome": "complete"}
        assert (await client.post("/api/v1/internal/odoo-sync/work", headers=headers,
                                  json={"template_id": 14, "generation": "a" * 32, "delivery": "b" * 32})).status_code == 401


@pytest.mark.anyio
async def test_checkpoint_queue_failure_retry_and_visibility(monkeypatch):
    url = getenv("LYOR_ODOO_SYNC_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the isolated incremental Odoo database")
    config = settings(url)
    local_fixture_url(config)
    app = create_app(config)
    now = datetime.now(UTC)
    identifier = 91800914
    product_path = f"/api/v1/products/odoo-live-{identifier}"
    source = config.odoo_database
    event = ProductEvent.model_validate({
        "_action": "Send Product to LYOR Website", "_model": "product.template", "_id": identifier,
        "id": identifier, "display_name": "Test desk", "list_price": 100, "taxes_id": [],
        "x_studio_active": True, "x_studio_security_deposit": 25, "x_studio_publish_to_ecommerce": True,
        "x_studio_website_approval_status": "approved", "x_studio_rental_subscription_per_month": 10,
        "currency": "INR", "attribute_line_ids": [], "product_variant_ids": [21], "website_images": [],
        "create_date": (now - timedelta(days=1)).isoformat(), "write_date": now.isoformat(),
    })
    state = {"mode": "failed_image", "reads": 0}
    image = b"\xff\xd8\xff" + b"catalogue fixture"
    digest = sha256(image).hexdigest()

    class Source:
        calls = 1
        bytes = 100

        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def resolve(client, template_id, previous, existing, stage, *, audit):
        state["reads"] += 1
        if state["mode"] == "failed_image":
            raise CatalogCheckError("mock timeout", code="odoo_timeout", retryable=True)
        if state["mode"] == "hidden":
            return None, {"written_at": now + timedelta(seconds=1)}, set()
        if digest not in existing:
            stage(digest, "image/jpeg", image)
        path = f"/api/odoo-images/odoo-live-{identifier}/{digest}"
        variant = {"id": "21", "name": state["mode"], "monthlyPaise": 900, "depositPaise": 1200,
                   "monthlyDeltaPaise": 0, "images": [path]}
        return event, {"category": "study", "studio": {"images": [path], "variants": [variant]},
                       "media_digests": {digest}, "media_refs": {}}, {("product.product", 21)}

    monkeypatch.setattr(odoo_sync, "Source", Source)
    monkeypatch.setattr(odoo_sync, "resolve", resolve)
    async with LifespanManager(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        sessions = app.state.sessions
        async with sessions() as db:
            lease = await scan_claim(db, source)
            assert lease and await scan_claim(db, source) is None
            position = dict(completed_at=now, window_end=None, cursor_at=None, cursor_id=None)
            samples = [(identifier, now, "first", {identifier})]
            assert await commit_page(db, source, lease, "product.template", samples, position) == 1
            assert await commit_page(db, source, lease, "product.template", samples, position) == 0
            await release_scan(db, source, lease)

        async def broken_queue(_):
            raise CatalogCheckError("mock enqueue timeout", retryable=True)

        assert await odoo_sync.dispatch(sessions, source, broken_queue) == 0
        async with sessions() as db, db.begin():
            assert await db.scalar(select(checkpoints.c.completed_at).where(checkpoints.c.source == source)) == now
            recorded = (await db.execute(select(work).where(current(source, identifier)))).mappings().one()
            assert recorded["status"] == "pending"
            await db.execute(update(work).where(current(source, identifier)).values(dispatch_after=now))
        sent = []

        async def queue(task):
            sent.append(task)

        assert await odoo_sync.dispatch(sessions, source, queue) == 1
        first = sent.pop()
        results = await gather(*[odoo_sync.process(sessions, config, identifier, first["generation"], first["delivery"]) for _ in range(2)])
        assert {result["outcome"] for result in results} == {"retry_scheduled", "skipped"}
        assert state["reads"] == 1
        assert await odoo_sync.dispatch(sessions, source, queue) == 1
        retry = sent.pop()
        assert retry["due_at"] > now and retry["delivery"] != first["delivery"]
        assert (await odoo_sync.process(sessions, config, identifier, retry["generation"], retry["delivery"]))["outcome"] == "skipped"
        async with sessions() as db, db.begin():
            await db.execute(update(work).where(current(source, identifier)).values(due_at=now))
        state["mode"] = "Brown"
        assert (await odoo_sync.process(sessions, config, identifier, retry["generation"], retry["delivery"]))["outcome"] == "imported"
        initial = await client.get(product_path)
        etag = initial.headers["etag"]
        assert (await client.get(product_path, headers={"If-None-Match": etag})).status_code == 304
        assert (await odoo_sync.replay(sessions, config, identifier, manual=True))["outcome"] == "skipped"
        state["mode"] = "Green"
        assert (await odoo_sync.replay(sessions, config, identifier, manual=True))["outcome"] == "updated"
        edited = await client.get(product_path, headers={"If-None-Match": etag})
        assert edited.status_code == 200 and edited.json()["variants"][0]["name"] == "Green"
        async with sessions() as db:
            assert await db.scalar(select(func.count()).select_from(odoo_images).where(
                odoo_images.c.product_id == f"odoo-live-{identifier}",
            )) == 1
        state["mode"] = "hidden"
        assert (await odoo_sync.replay(sessions, config, identifier, manual=True))["outcome"] == "updated"
        assert (await client.get(product_path, headers={"If-None-Match": edited.headers["etag"]})).status_code == 404
        assert (await client.get(f"/api/v1/odoo-images/odoo-live-{identifier}/{digest}")).status_code == 404
        state["mode"] = "Stale"
        assert (await odoo_sync.replay(sessions, config, identifier, manual=True))["outcome"] == "skipped"
        assert (await client.get(product_path)).status_code == 404


def test_retry_budget_and_permanent_errors():
    transient = CatalogCheckError("rate limited", retryable=True, retry_after=120)
    assert odoo_sync.retry_time({"attempt": 1}, transient) >= datetime.now(UTC) + timedelta(seconds=119)
    assert odoo_sync.retry_time({"attempt": 6}, transient) is None
    assert odoo_sync.retry_time({"attempt": 1}, CatalogCheckError("invalid credential")) is None
