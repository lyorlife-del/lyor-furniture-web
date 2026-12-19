"""Read the live LYOR eCommerce selection for review before any database change."""

import json
import os
import base64
import binascii
import hashlib
from argparse import ArgumentParser
from getpass import getpass
from pathlib import Path

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel, FiniteFloat, PositiveInt, StrictBool, TypeAdapter, ValidationError

from app.integrations.odoo_catalog import CatalogCheckError, odoo_endpoint, read_odoo

PUBLISH = "x_studio_publish_to_ecommerce"
IMAGES = "x_studio_many2many_field_1kg_1k8gktio3"
RATE = "x_studio_rental_subscription_per_month"
FIELDS = [
    "id", "active", "display_name", "default_code", "categ_id", "currency_id", "product_variant_ids",
    PUBLISH, "x_studio_website_approval_status", "x_studio_website_display_name",
    "x_studio_product_description", "x_studio_product_dimension", RATE,
    "x_studio_rental_subscription", IMAGES, "x_studio_web_category",
]
RELEASE_FIELDS = [
    "list_price", "taxes_id", "x_studio_active", "x_studio_security_deposit",
    "attribute_line_ids", "create_date", "write_date",
]
PAGE_SIZE = 100
MAX_PAGES = 100


class WebsiteTemplate(BaseModel):
    id: PositiveInt
    active: StrictBool
    display_name: str
    default_code: str | StrictBool
    categ_id: tuple[PositiveInt, str] | PositiveInt | StrictBool
    currency_id: tuple[PositiveInt, str] | PositiveInt | StrictBool
    product_variant_ids: list[PositiveInt]
    x_studio_publish_to_ecommerce: StrictBool
    x_studio_website_approval_status: str | StrictBool
    x_studio_website_display_name: str | StrictBool
    x_studio_product_description: str | StrictBool
    x_studio_product_dimension: str | StrictBool
    x_studio_rental_subscription_per_month: FiniteFloat | StrictBool
    x_studio_rental_subscription: str | tuple[PositiveInt, str] | PositiveInt | StrictBool
    x_studio_many2many_field_1kg_1k8gktio3: list[PositiveInt]
    x_studio_web_category: str | tuple[PositiveInt, str] | PositiveInt | StrictBool | None = None
    list_price: FiniteFloat | None = None
    taxes_id: list[PositiveInt] = []
    x_studio_active: StrictBool | None = None
    x_studio_security_deposit: FiniteFloat | None = None
    attribute_line_ids: list[PositiveInt] = []
    create_date: str | None = None
    write_date: str | None = None


website_rows = TypeAdapter(list[WebsiteTemplate])


def read_website_selection(client: httpx.Client, base_url: str, database: str, api_key: str, *, release=False):
    url, headers = odoo_endpoint(base_url, database, api_key)
    if str(url).rstrip("/") != "https://lyor-life.odoo.com":
        raise CatalogCheckError("The live website selection requires the approved LYOR Life Odoo origin.")
    selected: list[WebsiteTemplate] = []
    last_id = 0
    for _ in range(MAX_PAGES):
        raw = read_odoo(client, url, headers, "product.template", "search_read", {
            "domain": [["active", "=", True], [PUBLISH, "=", True], ["id", ">", last_id]],
            "fields": FIELDS + RELEASE_FIELDS if release else FIELDS, "limit": PAGE_SIZE, "order": "id asc",
        })
        try:
            page = website_rows.validate_json(json.dumps(raw), strict=True)
        except (ValidationError, ValueError):
            raise CatalogCheckError("Odoo returned unexpected eCommerce template data.") from None
        ids = [row.id for row in page]
        if (
            len(page) > PAGE_SIZE or ids != sorted(set(ids))
            or (ids and ids[0] <= last_id)
            or any(not row.active or not row.x_studio_publish_to_ecommerce for row in page)
        ):
            raise CatalogCheckError("Odoo returned rows outside the requested active, published selection.")
        selected.extend(page)
        if len(page) < PAGE_SIZE:
            break
        last_id = ids[-1]
    else:
        raise CatalogCheckError("The published selection exceeded the safe review limit.")

    image_metadata = read_odoo(client, url, headers, "product.template", "fields_get", {
        "allfields": [IMAGES], "attributes": ["relation", "type"],
    })
    try:
        field = image_metadata[IMAGES]
        if field["type"] != "many2many" or not isinstance(field["relation"], str) or not field["relation"]:
            raise ValueError
    except (TypeError, KeyError, ValueError):
        raise CatalogCheckError("Odoo did not identify the website image relation.") from None
    return selected, field["relation"]


def collect_details(client, url, headers, templates, image_model, directory: Path):
    variants = {}
    for template in templates:
        ids = template.product_variant_ids
        rows = read_odoo(client, url, headers, "product.product", "search_read", {
            "domain": [["id", "in", ids], ["active", "=", True]],
            "fields": ["id", "display_name", "default_code", "product_tmpl_id"],
            "limit": len(ids) + 1, "order": "id asc",
        }) if ids else []
        if not isinstance(rows, list) or {row["id"] for row in rows} != set(ids) or len(rows) != len(ids):
            raise CatalogCheckError(f"Could not reconcile active variants for template {template.id}.")
        for row in rows:
            owner = row["product_tmpl_id"]
            if (owner[0] if isinstance(owner, list) else owner) != template.id or not isinstance(row["display_name"], str):
                raise CatalogCheckError(f"Unexpected variant for template {template.id}.")
        variants[str(template.id)] = rows
    images = {}
    ids = {identifier for template in templates for identifier in template.x_studio_many2many_field_1kg_1k8gktio3}
    if ids and image_model != "ir.attachment":
        raise CatalogCheckError("The website images use an unsupported Odoo relation.")
    signatures = {
        "image/jpeg": (".jpg", lambda data: data.startswith(b"\xff\xd8\xff")),
        "image/png": (".png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
        "image/webp": (".webp", lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP"),
    }
    directory.mkdir(parents=True, exist_ok=True)
    for identifier in sorted(ids):
        rows = read_odoo(client, url, headers, "ir.attachment", "search_read", {
            "domain": [["id", "=", identifier]], "fields": ["id", "mimetype", "datas"], "limit": 2,
        })
        try:
            row, = rows
            encoded = row["datas"]
            suffix, matches = signatures[row["mimetype"]]
            if row["id"] != identifier or not isinstance(encoded, str) or len(encoded) > 7_000_000:
                raise ValueError
            data = base64.b64decode(encoded, validate=True)
            if not matches(data):
                raise ValueError
        except (KeyError, TypeError, ValueError, binascii.Error):
            raise CatalogCheckError(f"Website image {identifier} is missing, oversized or unsupported.") from None
        digest = hashlib.sha256(data).hexdigest()
        name = f"{identifier}-{digest[:16]}{suffix}"
        (directory / name).write_bytes(data)
        images[str(identifier)] = {"file": name, "sha256": digest}
    return variants, images


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="Read credentials from an existing local dotenv file.")
    parser.add_argument("--prompt-key", action="store_true", help="Read a product key without echoing it.")
    parser.add_argument("--output", type=Path, help="Write the completed selection to a local JSON file.")
    parser.add_argument("--media-dir", type=Path, help="Stage product variants and website images with the selection.")
    parser.add_argument("--release", action="store_true", help="Retrieve the commercial fields for the versioned storefront import.")
    args = parser.parse_args()
    config = dotenv_values(args.env_file, interpolate=False) if args.env_file else {}

    def setting(name, default=""):
        return os.environ.get(name) or config.get(name) or default

    try:
        api_key = getpass("Odoo product-read API key: ") if args.prompt_key else setting("LYOR_ODOO_API_KEY")
        base_url = setting("LYOR_ODOO_URL", "https://lyor-life.odoo.com")
        database = setting("LYOR_ODOO_DATABASE", "lyor-life")
        with httpx.Client(timeout=15.0, trust_env=False) as client:
            selected, image_model = read_website_selection(
                client, base_url, database, api_key, release=args.release,
            )
            variants, images = ({}, {})
            if args.media_dir:
                url, headers = odoo_endpoint(base_url, database, api_key)
                variants, images = collect_details(client, url, headers, selected, image_model, args.media_dir)
            tax_details, tax_error = [], None
            tax_ids = sorted({tax for row in selected for tax in row.taxes_id})
            if args.release and tax_ids:
                try:
                    url, headers = odoo_endpoint(base_url, database, api_key)
                    tax_details = read_odoo(client, url, headers, "account.tax", "search_read", {
                        "domain": [["id", "in", tax_ids]], "limit": len(tax_ids),
                        "fields": ["id", "name", "amount", "amount_type", "price_include", "active"],
                    })
                except CatalogCheckError as error:
                    tax_error = str(error)
    except CatalogCheckError as error:
        raise SystemExit(f"Odoo website selection failed: {error}") from None
    snapshot = json.dumps({
        "source": base_url.rstrip("/"), "templates": len(selected), "imageModel": image_model,
        "variants": variants, "images": images, "taxDetails": tax_details, "taxError": tax_error,
        "items": [row.model_dump() for row in selected],
    }, ensure_ascii=True, indent=2)
    if args.output:
        args.output.write_text(snapshot + "\n", encoding="utf-8")
        print(f"Verified {len(selected)} published Odoo templates.")
    else:
        print(snapshot)


if __name__ == "__main__":
    main()
