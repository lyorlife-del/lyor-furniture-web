from asyncio import SelectorEventLoop
from os import getenv
from uuid import uuid4

import httpx
import pytest
from asgi_lifespan import LifespanManager
from sqlalchemy import func, select, update

from app.core.config import Settings
from app.db.local import local_fixture_url
from app.db.models import Product
from app.db.serviceability import odoo_versions, product_interests
from app.main import create_app


@pytest.fixture
def anyio_backend():
    return "asyncio", {"loop_factory": SelectorEventLoop}


@pytest.mark.anyio
async def test_versioned_odoo_webhook_and_saved_cart():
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
        assert detail["available"] is False and detail["images"] == []
        assert (await send(list_price=1200)).json()["outcome"] == "skipped"
        assert (await send(list_price=123)).status_code == 409
        assert (await send(write_date="2026-12-01 12:47:05", list_price=123)).json()["outcome"] == "skipped"
        assert (await client.get(product_path)).json()["purchasePaise"] == 120000

        # Opening stock is configured only in this disposable database.
        async with app.state.sessions.begin() as db:
            await db.execute(update(Product).where(Product.id == product_id).values(stock=2))
        assert (await client.get(product_path)).json()["available"] is True
        line = {"productId": product_id, "mode": "rent", "quantity": 1, "variantId": "301", "tenure": 3}
        cart = {"cartId": str(uuid4()), "city": "noida", "revision": 0, "lines": [line]}
        saved = await client.put(cart_path, json=cart)
        assert saved.status_code == 200 and saved.json()["products"][0]["available"] is True
        cart["revision"] = saved.json()["revision"]

        assert (await send(x_studio_active=False, write_date="2026-12-01 12:49:00")).json()["outcome"] == "updated"
        item = (await client.get("/api/v1/catalog", params={"q": "Book shelves"})).json()["items"][0]
        assert item["id"] == product_id and item["available"] is False and item["availabilityInterest"] is True
        saved_cart = (await client.get(f"{cart_path}/{cart['cartId']}")).json()
        assert saved_cart["lines"] == [line] and saved_cart["products"][0]["available"] is False
        assert (await client.put(cart_path, json={**cart, "lines": [{**line, "quantity": 2}]})).status_code == 409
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
            assert row.stock == 2 and row.published is False
            for table in (odoo_versions, product_interests):
                assert await db.scalar(select(func.count()).select_from(table).where(table.c.product_id == product_id)) == 1
