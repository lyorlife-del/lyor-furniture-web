import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app

PROXY = "isolated-staging-proxy-secret-for-tests"
WEBHOOK = "isolated-staging-webhook-secret-for-tests"
DATABASE = (
    "postgresql://lyor_staging:fixture@/lyor_staging"
    "?host=/cloudsql/lyor-furniture-rental:asia-east1:lyor-staging-pg"
)


def settings(**changes):
    return Settings(**{
        "environment": "staging", "demo_mode": False, "database_url": DATABASE,
        "quote_secret": "isolated-staging-quote-secret-for-tests",
        "staging_proxy_secret": PROXY, "odoo_webhook_secret": WEBHOOK,
        **changes,
    })


def test_staging_cannot_use_demo_identities_or_a_different_database():
    for changes in (
        {"demo_mode": True},
        {"database_url": DATABASE.replace("lyor-staging-pg", "production")},
        {"odoo_webhook_secret": PROXY},
    ):
        with pytest.raises(ValidationError):
            settings(**changes)


def test_staging_rejects_untrusted_reads_and_commercial_writes():
    with TestClient(create_app(settings())) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/catalog").status_code == 401
        assert client.get("/api/docs-json").status_code == 401
        assert client.put("/api/v1/cart", headers={"X-LYOR-Staging-Proxy": PROXY}).status_code == 403
        assert client.post("/api/v1/quotes", headers={"X-LYOR-Staging-Proxy": PROXY}).status_code == 403
        assert client.post("/api/v1/webhooks/odoo/product-template", json={}).status_code == 400


def test_staging_rental_enquiries_only_open_cart_and_enquiry_behind_proxy():
    headers = {"X-LYOR-Staging-Proxy": PROXY}
    with TestClient(create_app(settings(staging_rental_enquiries_enabled=True))) as client:
        assert client.put("/api/v1/cart", json={}).status_code == 401
        assert client.post("/api/v1/rental-enquiries", json={}).status_code == 401
        assert client.put("/api/v1/cart", json={}, headers=headers).status_code in {400, 422}
        assert client.post("/api/v1/rental-enquiries", json={}, headers=headers).status_code in {400, 422}
        assert client.post("/api/v1/quotes", json={}, headers=headers).status_code == 403
        assert client.post("/api/v1/orders", json={}, headers=headers).status_code == 403
