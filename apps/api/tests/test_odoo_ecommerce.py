import json

import httpx
import pytest

from app.integrations import odoo_ecommerce as ecommerce
from app.integrations.odoo_catalog import CatalogCheckError
from app.integrations.odoo_ecommerce_apply import projection


def template(product_id, published=True):
    return {
        "id": product_id, "active": True, "display_name": "Cane Book Shelves",
        "default_code": False, "categ_id": [2, "Furniture / Storage"], "currency_id": 1,
        "product_variant_ids": [product_id + 1000],
        ecommerce.PUBLISH: published, "x_studio_website_approval_status": "Approved",
        "x_studio_website_display_name": "Book shelves",
        "x_studio_product_description": "This is a book shelves",
        "x_studio_product_dimension": "7 kg 4*2cm",
        ecommerce.RATE: 5000.0, "x_studio_rental_subscription": "3 month",
        ecommerce.IMAGES: [101, 102, 103],
    }


def read(handler, url="https://lyor-life.odoo.com"):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return ecommerce.read_website_selection(client, url, "lyor-life", "test-credential")


def test_website_selection_pages_and_preserves_studio_fields(monkeypatch):
    monkeypatch.setattr(ecommerce, "PAGE_SIZE", 2)
    pages = []

    def handler(request):
        assert request.method == "POST"
        assert request.headers["X-Odoo-Database"] == "lyor-life"
        assert request.headers["Authorization"] == "Bearer test-credential"
        body = json.loads(request.content)
        if request.url.path.endswith("/fields_get"):
            assert body["allfields"] == [ecommerce.IMAGES]
            return httpx.Response(200, json={ecommerce.IMAGES: {"type": "many2many", "relation": "product.image"}})
        assert request.url.path == "/json/2/product.template/search_read"
        assert ["active", "=", True] in body["domain"]
        assert [ecommerce.PUBLISH, "=", True] in body["domain"]
        assert "x_studio_website_approval_status" in body["fields"]
        assert body["order"] == "id asc"
        start = body["domain"][-1][2]
        pages.append(start)
        return httpx.Response(200, json=[template(1274), template(1275)] if start == 0 else [template(1276)])

    rows, media = read(handler)
    assert pages == [0, 1275]
    assert [row.id for row in rows] == [1274, 1275, 1276]
    assert rows[0].x_studio_website_display_name == "Book shelves"
    assert rows[0].x_studio_rental_subscription_per_month == 5000.0
    assert rows[0].x_studio_rental_subscription == "3 month"
    assert rows[0].x_studio_many2many_field_1kg_1k8gktio3 == [101, 102, 103]
    assert media == "product.image"


@pytest.mark.parametrize("item", [template(1274, False), {**template(1274), "active": False}])
def test_rejects_rows_outside_selection(item):
    with pytest.raises(CatalogCheckError, match="outside"):
        read(lambda request: httpx.Response(200, json=[item]))


def test_redirect_and_error_body_are_not_trusted():
    def handler(request):
        assert request.url.host == "lyor-life.odoo.com"
        return httpx.Response(302, headers={"Location": "https://example.test"}, text="response-secret")

    with pytest.raises(CatalogCheckError, match="HTTP 302") as error:
        read(handler)
    assert "response-secret" not in str(error.value)


def test_rejects_different_origin_without_a_request():
    with pytest.raises(CatalogCheckError, match="LYOR Life"):
        read(lambda request: pytest.fail("A foreign origin received a request"), "https://example.test")


def test_projection_preserves_inr_paise_website_name_and_rental_term():
    row = {**template(1274), "currency_id": [20, "INR"], ecommerce.IMAGES: []}
    snapshot = {
        "source": "https://lyor-life.odoo.com", "templates": 1, "items": [row],
        "variants": {"1274": [{"id": 2274, "display_name": "Cane Book Shelves"}]}, "images": {},
    }
    product, = projection(snapshot)
    assert product["id"] == "odoo-live-1274"
    assert product["monthlyPaise"] == 500000
    assert product["name"] == "Book shelves"
    assert product["dimensions"] == "7 kg 4*2cm"
    assert "Rental term: 3 month." in product["description"]
    row["currency_id"] = [1, "USD"]
    with pytest.raises(ValueError, match="currency"):
        projection(snapshot)
    row[ecommerce.PUBLISH] = False
    with pytest.raises(ValueError, match="published"):
        projection(snapshot)
