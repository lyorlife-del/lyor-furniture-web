"""Read approved Odoo product variants before mapping them into LYOR."""

import argparse
import json
import json
import os
import re
from collections.abc import Mapping
from time import monotonic
from typing import Any

import httpx
from pydantic import BaseModel, Field, TypeAdapter, ValidationError


class CatalogCheckError(Exception):
    def __init__(self, message, *, code="source_data", retryable=False, retry_after=None):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after


class OdooProduct(BaseModel):
    id: int = Field(gt=0)
    default_code: str | None
    name: str = Field(min_length=1)


product_rows = TypeAdapter(list[OdooProduct])


def odoo_endpoint(base_url: str, database: str, api_key: str) -> tuple[httpx.URL, dict[str, str]]:
    try:
        url = httpx.URL(base_url.rstrip("/"))
    except httpx.InvalidURL:
        raise CatalogCheckError("The Odoo URL is invalid.") from None
    if (
        url.scheme != "https"
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        raise CatalogCheckError("Use an HTTPS Odoo URL without credentials, a query, or a fragment.")
    if not database.strip() or not api_key.strip():
        raise CatalogCheckError("Set the Odoo database name and a product-read API key.")
    return url, {"Authorization": f"Bearer {api_key}", "X-Odoo-Database": database}


def read_odoo(
    client: httpx.Client, url: httpx.URL, headers: Mapping[str, str], model: str,
    method: str, arguments: Mapping[str, Any],
) -> Any:
    if method not in {"search_read", "fields_get"} or not re.fullmatch(r"[a-z_]+(?:\.[a-z_]+)+", model):
        raise CatalogCheckError("Only approved Odoo read methods are supported.", code="source_method")
    try:
        with client.stream("POST", f"{str(url).rstrip('/')}/json/2/{model}/{method}",
                           headers=headers, json=arguments, follow_redirects=False) as response:
            status = response.status_code
            if status != 200:
                retry_after = response.headers.get("Retry-After", "")
                raise CatalogCheckError(f"Odoo {model} read returned HTTP {status}.", code=f"odoo_http_{status}",
                                        retryable=status in (408, 429) or status >= 500,
                                        retry_after=int(retry_after) if retry_after.isdecimal() and len(retry_after) < 9 else None)
            fields = set(arguments.get("fields", ()))
            limit = 40 * 1024 * 1024
            if arguments.get("limit") == 2 and fields.intersection({"datas", "image_1920", "image_1024", "image_variant_1024"}):
                limit = 7_100_000
            data = bytearray()
            deadline = response.request.extensions.get("lyor_odoo_deadline")
            for chunk in response.iter_bytes(chunk_size=64 * 1024):
                if deadline is not None and monotonic() >= deadline:
                    raise CatalogCheckError("Odoo read exceeded its time budget", code="source_deadline", retryable=True)
                if len(data) + len(chunk) > limit:
                    raise CatalogCheckError("Odoo read exceeded the response limit.", code="source_response_limit")
                data.extend(chunk)
    except httpx.RequestError as error:
        code = "odoo_timeout" if isinstance(error, httpx.TimeoutException) else "odoo_connection"
        raise CatalogCheckError("Could not reach Odoo. Check the URL, TLS, and network access.",
                                code=code, retryable=True) from None
    try:
        return json.loads(data)
    except ValueError:
        raise CatalogCheckError("Odoo returned a non-JSON response.") from None


def read_products(
    client: httpx.Client,
    base_url: str,
    database: str,
    api_key: str,
    skus: list[str] | None = None,
    *,
    product_ids: list[int] | None = None,
) -> list[OdooProduct]:
    url, headers = odoo_endpoint(base_url, database, api_key)
    if (skus is None) == (product_ids is None):
        raise CatalogCheckError("Select products by SKU or Odoo variant ID.")
    field, keys = ("default_code", skus) if skus is not None else ("id", product_ids)
    if not keys or len(keys) > 20 or len(set(keys)) != len(keys):
        raise CatalogCheckError("Provide between 1 and 20 distinct SKUs or Odoo variant IDs.")
    if any(key <= 0 if isinstance(key, int) else not key.strip() for key in keys):
        raise CatalogCheckError("Provide non-empty SKUs or positive Odoo variant IDs.")

    try:
        rows = read_odoo(client, url, headers, "product.product", "search_read", {
            "domain": [["active", "=", True], [field, "in", keys]],
            "fields": ["id", "default_code", "name"], "limit": len(keys) + 1, "order": "id asc",
        })
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and row.get("default_code") is False:
                    row["default_code"] = None
        products = product_rows.validate_python(rows, strict=True)
    except (ValidationError, ValueError):
        raise CatalogCheckError("Odoo returned unexpected product data.") from None

    by_key = {getattr(product, field): product for product in products}
    label = "SKU" if field == "default_code" else "variant ID"
    if len(by_key) != len(products):
        raise CatalogCheckError(f"Odoo returned duplicate product {label}s. Resolve the variant mapping.")
    if by_key.keys() - set(keys):
        raise CatalogCheckError(f"Odoo returned products outside the requested {label} set.")
    if missing := set(keys) - by_key.keys():
        raise CatalogCheckError(f"No readable active variant for {label}(s): " + ", ".join(map(str, sorted(missing))))
    return [by_key[key] for key in keys]


def read_configured_products(
    *, skus: list[str] | None = None, product_ids: list[int] | None = None,
) -> list[OdooProduct]:
    with httpx.Client(timeout=15.0) as client:
        return read_products(
            client,
            os.environ.get("LYOR_ODOO_URL", ""),
            os.environ.get("LYOR_ODOO_DATABASE", ""),
            os.environ.get("LYOR_ODOO_API_KEY", ""),
            skus,
            product_ids=product_ids,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--sku", action="append")
    selection.add_argument("--product-id", action="append", type=int)
    args = parser.parse_args()
    try:
        products = read_configured_products(
            skus=[sku.strip() for sku in args.sku] if args.sku else None,
            product_ids=args.product_id,
        )
    except CatalogCheckError as error:
        parser.exit(1, f"Odoo catalogue check failed: {error}\n")
    print(json.dumps([product.model_dump() for product in products], indent=2))


if __name__ == "__main__":
    main()
