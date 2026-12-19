from asyncio import SelectorEventLoop
from base64 import b64encode
from os import getenv
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from asgi_lifespan import LifespanManager
from pydantic import SecretStr
from sqlalchemy import func, select

from app.api.v1 import rental_enquiries
from app.core.config import Settings
from app.db.local import local_fixture_url
from app.db.models import Product
from app.db.serviceability import odoo_versions, product_interests
from app.integrations import odoo_events
from app.main import create_app


@pytest.fixture
def anyio_backend():
    return "asyncio", {"loop_factory": SelectorEventLoop}


@pytest.mark.anyio
async def test_rental_request_sends_plain_text_to_configured_mailbox(monkeypatch):
    def email_provider(request):
        assert str(request.url) == "https://api.resend.com/emails"
        assert request.headers["authorization"] == "Bearer example-key"
        assert request.headers["idempotency-key"] == "fixture-key"
        assert b'"to":["rentals@example.test"]' in request.content
        assert b'"text":"Rental details"' in request.content
        return httpx.Response(200, json={"id": "fixture-receipt"})

    monkeypatch.setattr(rental_enquiries, "httpx", SimpleNamespace(
        AsyncClient=lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(email_provider), **kw),
        HTTPError=httpx.HTTPError,
    ))
    settings = SimpleNamespace(rental_enquiry_email="rentals@example.test", rental_enquiry_from="from@example.test",
                               rental_enquiry_resend_key=SecretStr("example-key"))
    assert await rental_enquiries.send_enquiry(settings, "Rental details", "fixture-key") == "fixture-receipt"


@pytest.mark.anyio
async def test_versioned_odoo_webhook_and_saved_cart(monkeypatch):
    url = getenv("LYOR_PHASE05_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set LYOR_PHASE05_TEST_DATABASE_URL to a disposable PostgreSQL database")
    secret = "isolated-odoo-webhook-test-secret"
    settings = Settings(environment="test", demo_mode=True, database_url=url,
                        quote_secret=secret, odoo_webhook_secret=secret)
    local_fixture_url(settings)
    app = create_app(settings)
    product_id = "odoo-live-1274"
    product_path = f"/api/v1/products/{product_id}"
    event_path = "/api/v1/webhooks/odoo/product-template"
    cart_path = "/api/v1/cart"
    event = {
        "_action": "Send Product to LYOR Website", "_model": "product.template", "_id": 1274, "id": 1274,
        "display_name": "Cane Book Shelves", "list_price": 1200.0, "taxes_id": [15],
        "x_studio_active": True, "x_studio_security_deposit": 0.0, "x_studio_publish_to_ecommerce": True,
        "x_studio_website_approval_status": "approved", "x_studio_website_display_name": "Book shelves",
        "x_studio_product_description": "This is a book shelves", "x_studio_product_dimension": "7 kg 4*2cm",
        "x_studio_rental_subscription_per_month": 5000.0, "x_studio_rental_subscription": "3 month",
        "currency": "INR", "attribute_line_ids": [201, 202], "product_variant_ids": list(range(301, 309)),
        "website_images": [{"id": 101, "name": "download.jpg", "mimetype": "image/jpeg",
                            "src": "https://lyor-life.odoo.com/web/image/ir.attachment/101/datas"}],
        "create_date": "2024-12-06 10:30:00", "write_date": "2026-12-01 12:48:00",
    }
    async with LifespanManager(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                                       base_url="http://test") as client:
        async def send(**changes):
            return await client.post(event_path, json={**event, **changes}, headers={"Authorization": f"Bearer {secret}"})

        assert (await client.post(event_path, json=event)).status_code == 401
        assert (await send(_id=999)).status_code == 400
        assert (await send(list_price=False)).status_code == 400
        initial = await send(x_studio_website_approval_status="first level approved", write_date="2026-12-01 12:47:00")
        assert initial.json()["outcome"] == "imported"
        assert (await client.get(product_path)).status_code == 404
        approved = await send()
        assert approved.json()["outcome"] == "updated"
        assert "website image 101" in approved.json()["missing"]
        detail = (await client.get(product_path)).json()
        assert detail["name"] == "Book shelves" and detail["rentalTerm"] == "3 month"
        assert [detail[k] for k in ("purchasePaise", "monthlyPaise", "depositPaise")] == [120000, 500000, 0]
        assert [v["id"] for v in detail["variants"]] == [str(i) for i in range(301, 309)]
        assert detail["catalogueActive"] is True
        assert detail["available"] is False and detail["images"] == []
        assert (await send(list_price=1200)).json()["outcome"] == "skipped"
        assert (await send(list_price=123)).status_code == 409
        assert (await send(write_date="2026-12-01 12:47:05", list_price=123)).json()["outcome"] == "skipped"
        assert (await client.get(product_path)).json()["purchasePaise"] == 120000

        line = {"productId": product_id, "mode": "rent", "quantity": 4, "variantId": "301", "tenure": 6}
        cart = {"cartId": str(uuid4()), "city": "noida", "revision": 0, "lines": [line]}
        invalid = {**cart, "lines": [{**line, "variantId": "missing"}]}
        assert (await client.put(cart_path, json=invalid)).status_code == 400
        saved = await client.put(cart_path, json=cart)
        assert saved.status_code == 200 and saved.json()["products"][0]["available"] is True
        cart["revision"] = saved.json()["revision"]
        assert (await client.post("/api/v1/quotes", json={"cartId": cart["cartId"], "pin": "201304"})).status_code == 409
        enquiry = {"cartId": cart["cartId"], "cartRevision": cart["revision"], "phone": "9999999999", "pin": "201304"}
        request_path = "/api/v1/rental-enquiries"
        assert (await client.post(request_path, json=enquiry)).status_code == 503
        deliveries = []

        async def accept_email(settings, text, key):
            deliveries.append((text, key))
            return "test-receipt"

        monkeypatch.setattr(rental_enquiries, "send_enquiry", accept_email)
        for _ in range(2):
            receipt = await client.post(request_path, json=enquiry)
            assert receipt.status_code == 202 and receipt.json() == {"receiptId": "test-receipt"}
        assert deliveries[0] == deliveries[1]
        assert "4 × Book shelves" in deliveries[0][0] and "6 months" in deliveries[0][0]
        assert "9999999999" in deliveries[0][0] and "201304" in deliveries[0][0]
        assert (await client.post(request_path, json={**enquiry, "cartRevision": 2})).status_code == 409

        assert (await send(x_studio_active=False, write_date="2026-12-01 12:49:00")).json()["outcome"] == "updated"
        item = (await client.get("/api/v1/catalog", params={"q": "Book shelves"})).json()["items"][0]
        assert item["id"] == product_id and item["catalogueActive"] is False
        assert item["available"] is False and item["availabilityInterest"] is True
        saved_cart = (await client.get(f"{cart_path}/{cart['cartId']}")).json()
        assert saved_cart["lines"] == [line] and saved_cart["products"][0]["available"] is False
        assert (await client.put(cart_path, json={**cart, "lines": [{**line, "quantity": 5}]})).status_code == 409
        assert (await client.post(request_path, json=enquiry)).status_code == 409
        assert len(deliveries) == 2
        assert (await client.post("/api/v1/quotes", json={"cartId": cart["cartId"], "pin": "201304"})).status_code == 409
        interest = product_path + "/availability-interest"
        assert (await client.post(interest, json={"email": "test@example.com", "consent": False})).status_code == 400
        for email in ("Test@example.com", "test@example.com"):
            result = await client.post(interest, json={"email": email, "consent": True})
            assert result.status_code == 201 and result.json() == {"saved": True}

        assert (await send(x_studio_publish_to_ecommerce=False, write_date="2026-12-01 12:50:00")).json()["outcome"] == "updated"
        assert (await client.get(product_path)).status_code == 404
        assert (await client.get("/api/v1/catalog", params={"q": "Book shelves"})).json()["total"] == 0
        assert (await client.put(cart_path, json={**cart, "cartId": str(uuid4()), "revision": 0})).status_code == 409
        assert (await client.put(cart_path, json={**cart, "lines": []})).status_code == 200
        assert (await send()).json()["outcome"] == "skipped"

        async with app.state.sessions() as db:
            row = await db.get(Product, product_id)
            assert row.stock == 0 and row.published is False
            for table in (odoo_versions, product_interests):
                assert await db.scalar(select(func.count()).select_from(table).where(table.c.product_id == product_id)) == 1


@pytest.mark.anyio
async def test_studio_notification_reconciles_current_template(monkeypatch):
    url = getenv("LYOR_PHASE05_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set LYOR_PHASE05_TEST_DATABASE_URL to a disposable PostgreSQL database")
    secret = "isolated-odoo-webhook-test-secret"
    settings = Settings(environment="test", demo_mode=True, database_url=url,
                        quote_secret=secret, odoo_webhook_secret=secret)
    local_fixture_url(settings)
    app = create_app(settings)
    notice = {
        "_action": "Send Webhook Notification(#NewId_4610)", "_id": 795, "_model": "product.template",
        "active": False, "attribute_line_ids": [], "create_date": "2024-08-26 15:39:08.506324",
        "display_name": "Asian PU Matte Delete", "id": 795, "is_product_variant": False,
        "list_price": 1.0, "product_variant_count": 1, "public_description": False,
        "x_studio_many2many_field_1kg_1k8gktio3": [], "x_studio_product_description": False,
        "x_studio_product_dimension": False, "x_studio_publish_to_ecommerce": False,
        "x_studio_rental_subscription": False, "x_studio_rental_subscription_per_month": 0.0,
        "x_studio_security_deposit": 0.0, "x_studio_tier": False, "x_studio_variant_payload": False,
        "x_studio_web_category": False, "x_studio_website_display_name": False,
    }
    snapshot = {
        **notice, "currency_id": [20, "INR"], "categ_id": [5, "Catalogue"],
        "default_code": False, "product_variant_ids": [802, 803], "taxes_id": [],
        "product_template_image_ids": [], "image_1920": False, "x_studio_variant": True,
        "x_studio_active": True, "x_studio_website_approval_status": "approved",
        "write_date": "2026-12-08 05:00:00",
    }
    calls = []
    template_reads = 0
    fail_read = False
    change_during_read = False
    revision = 1

    def image_bytes(identifier, version=1):
        return b"\x89PNG\r\n\x1a\n" + f"image-{identifier}-{version}".encode()

    def read_odoo(_client, origin, headers, model, method, arguments):
        nonlocal template_reads
        assert str(origin) == odoo_events.ORIGIN
        assert headers["X-Odoo-Database"] == "lyor-life"
        assert method == "search_read"
        calls.append(model)
        if fail_read:
            raise odoo_events.CatalogCheckError("Test read failure")
        if model == "product.template":
            assert arguments["context"] == {"active_test": False}
            assert arguments["domain"] == [["id", "=", 795]]
            template_reads += 1
            if change_during_read and template_reads % 2 == 0:
                return [{**snapshot, "write_date": "2026-12-08 05:05:00"}]
            return [snapshot.copy()]
        if model == "product.product":
            ids = arguments["domain"][0][2]
            if "image_variant_1024" in arguments["fields"]:
                return [{"id": identifier, "image_variant_1024": False} for identifier in ids]
            return [{"id": identifier, "display_name": f"Cassie Dining Table {identifier}",
                     "product_tmpl_id": [795, "Cassie Dining Table"], "active": True,
                     "x_studio_variant_display_name": "6 seater" if identifier == 802 else "8 seater",
                     "x_studio_variant_product_desc": "Dining table", "x_studio_variant_product_dimension": False,
                     "x_studio_variant_rental_subscription": 1200 if identifier == 802 else 0,
                     "x_studio_variant_security_deposit": 2400 if identifier == 802 else 0,
                     "product_variant_image_ids": list(range(701, 721)) if identifier == 802 else []}
                    for identifier in ids]
        if model == "product.image":
            return [{"id": identifier, "sequence": identifier, "product_tmpl_id": False,
                     "product_variant_id": [802, "6 seater"],
                     "image_1024": b64encode(image_bytes(identifier, revision if identifier == 701 else 1)).decode()}
                    for identifier in arguments["domain"][0][2]]
        assert model == "ir.attachment"
        return [{"id": 501, "datas": b64encode(image_bytes(501)).decode()}]

    monkeypatch.setattr(odoo_events, "read_odoo", read_odoo)
    monkeypatch.setattr("app.integrations.odoo_media.read_odoo", read_odoo)
    event_path = "/api/v1/webhooks/odoo/product-template"
    product_path = "/api/v1/products/odoo-live-795"
    async with LifespanManager(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                                       base_url="http://test") as client:
        async def send(**changes):
            return await client.post(event_path, json={**notice, **changes},
                                     headers={"Authorization": f"Bearer {secret}"})

        assert (await client.post(event_path, json=notice)).status_code == 401
        assert (await send(_id=3619)).status_code == 400
        assert (await send(_model="product.product")).status_code == 400
        assert (await send()).status_code == 503
        assert calls == []
        settings.odoo_api_key = SecretStr("mock-product-read-key")

        response = await send()
        assert response.status_code == 200
        assert response.json()["outcome"] == "imported"
        assert calls == ["product.template"]
        assert (await client.get(product_path)).status_code == 404
        assert (await send()).json()["outcome"] == "skipped"
        minimal = {field: notice[field] for field in ("_action", "_id", "_model")}
        replay = await client.post(event_path, json=minimal, headers={"Authorization": f"Bearer {secret}"})
        assert replay.status_code == 200 and replay.json()["outcome"] == "skipped"

        snapshot.update(active=True, x_studio_publish_to_ecommerce=True, write_date="2026-12-08 05:01:00",
                        x_studio_website_approval_status="draft")
        assert (await send()).json()["outcome"] == "updated"
        assert (await client.get(product_path)).status_code == 404

        snapshot.update(x_studio_website_approval_status="Approved", write_date="2026-12-08 05:02:00",
                        display_name="Cassie Dining Table", x_studio_web_category=[3, "Dining"],
                        x_studio_many2many_field_1kg_1k8gktio3=[501])
        assert (await send()).json()["outcome"] == "updated"
        item = (await client.get(product_path)).json()
        assert item["category"] == "dining" and item["monthlyPaise"] == 0 and not item["available"]
        assert item["catalogueActive"] is True
        assert item["variantsEnabled"] is True
        first, second = item["variants"]
        assert [first["name"], first["monthlyPaise"], first["depositPaise"]] == ["6 seater", 120000, 240000]
        assert [second["name"], second["monthlyPaise"]] == ["8 seater", 0]
        assert len(first["images"]) == 20
        old_image = first["images"][0].replace("/api/", "/api/v1/")
        image = await client.get(old_image)
        assert image.status_code == 200 and image.headers["Content-Type"] == "image/png"
        assert image.content == image_bytes(701)
        assert item["images"][0].startswith("/api/odoo-images/odoo-live-795/")
        assert (await send()).json()["outcome"] == "skipped"
        for source_category, category in (("Living", "living"), ("Accessories", "accessories")):
            snapshot["x_studio_web_category"] = source_category
            assert (await send()).json()["outcome"] == "updated"
            assert (await client.get(product_path)).json()["category"] == category
            listing = await client.get("/api/v1/catalog", params={"mode": "rent", "city": "noida", "category": category})
            assert listing.status_code == 200
            assert "odoo-live-795" in {product["id"] for product in listing.json()["items"]}
            assert (await send()).json()["outcome"] == "skipped"
        revision = 2
        assert (await send()).json()["outcome"] == "updated"
        assert (await client.get(old_image)).status_code == 404
        changed = (await client.get(product_path)).json()["variants"][0]["images"][0].replace("/api/", "/api/v1/")
        assert (await client.get(changed)).content == image_bytes(701, 2)
        snapshot["x_studio_variant"] = False
        assert (await send()).json()["outcome"] == "updated"
        flat = (await client.get(product_path)).json()
        assert flat["variantsEnabled"] is False and len(flat["variants"]) == 1
        assert "images" not in flat["variants"][0]
        assert (await client.get(changed)).status_code == 404
        template_image = flat["images"][0].replace("/api/", "/api/v1/")
        assert (await client.get(template_image)).content == image_bytes(501)

        snapshot.update(x_studio_variant=True, product_variant_ids=[802], product_variant_count=1)
        assert (await send()).json()["outcome"] == "updated"
        single = (await client.get(product_path)).json()
        assert single["variantsEnabled"] is True and len(single["variants"]) == 1
        assert (await client.get(changed)).status_code == 200

        snapshot["x_studio_publish_to_ecommerce"] = False
        calls.clear()
        assert (await send()).json()["outcome"] == "updated"
        assert calls == ["product.template"]
        assert (await client.get(product_path)).status_code == 404
        assert (await client.get(template_image)).status_code == 404
        assert (await client.get(changed)).status_code == 404
        listing = await client.get("/api/v1/catalog", params={"q": "Cassie Dining Table"})
        assert listing.status_code == 200 and listing.json()["total"] == 0
        assert (await send()).json()["outcome"] == "skipped"

        snapshot["x_studio_publish_to_ecommerce"] = True
        assert (await send()).json()["outcome"] == "updated"
        assert (await client.get(product_path)).status_code == 200
        assert (await client.get(changed)).status_code == 200

        snapshot["x_studio_active"] = False
        assert (await send()).json()["outcome"] == "updated"
        detail = await client.get(product_path)
        assert detail.status_code == 200 and detail.json()["catalogueActive"] is False
        snapshot["x_studio_active"] = True
        assert (await send()).json()["outcome"] == "updated"
        detail = (await client.get(product_path)).json()
        assert detail["catalogueActive"] is True and detail["available"] is False

        fail_read = True
        assert (await send()).status_code == 503
        fail_read = False
        assert (await client.get(product_path)).status_code == 200

        snapshot.update(write_date="2026-12-08 05:03:00")
        template_reads = 0
        change_during_read = True
        assert (await send()).status_code == 503
        change_during_read = False
        assert (await client.get(product_path)).status_code == 200
        snapshot.update(active=False, write_date="2026-12-08 05:04:00")
        assert (await send()).json()["outcome"] == "updated"
        assert (await client.get(product_path)).status_code == 404
        snapshot.update(active=True, write_date="2026-12-08 05:02:00")
        assert (await send()).json()["outcome"] == "skipped"
        async with app.state.sessions() as db:
            row = await db.get(Product, "odoo-live-795")
            assert not row.active and not row.published and row.stock == 0


def test_web_category_mapping():
    cases = [
        ("Bedroom", "bedroom"),
        ("Dining", "dining"),
        ("Living", "living"),
        ("Accessories", "accessories"),
        ("Storage", "storage"),
        ("Living room", "living"),
        ("Work from home", "study"),
        ("Room bundles", "bundles"),
        (["Living", "Living"], "living"),
        ("living_room", "living"),
        (False, "uncategorized"),
        (None, "uncategorized"),
    ]
    for source, expected in cases:
        assert odoo_events.web_category(source, template_id=3597, categ_id=(5, "Catalogue")) == expected
    assert odoo_events.web_category(False, template_id=224, categ_id=(8, "All / Appliances")) == "appliances"
    assert odoo_events.web_category(False, template_id=1274, categ_id=(5, "Catalogue")) == "storage"
