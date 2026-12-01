"""Versioned Odoo product projection. This module never writes to Odoo."""
import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StrictBool, StringConstraints, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
import httpx

from app.db.models import Product
from app.db.serviceability import odoo_versions
from app.integrations.odoo_preview import PUBLIC_MEDIA
from app.integrations.odoo_catalog import CatalogCheckError, odoo_endpoint, read_odoo
from app.integrations.odoo_ecommerce import FIELDS, RELEASE_FIELDS, collect_details, website_rows

MEDIA = PUBLIC_MEDIA / "odoo-ecommerce"
ORIGIN = "https://lyor-life.odoo.com"
Label = Annotated[str, StringConstraints(max_length=240)]
Money = Annotated[Decimal, Field(ge=0, le=Decimal("21474836.47"), decimal_places=2)]
OdooId = Annotated[int, Field(gt=0, le=2147483647)]


class WebsiteImage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: OdooId
    name: Label
    mimetype: Literal["image/jpeg", "image/png", "image/webp"]
    src: str

    @model_validator(mode="after")
    def check_source(self):
        if self.src != f"{ORIGIN}/web/image/ir.attachment/{self.id}/datas":
            raise ValueError("Unexpected Odoo image source")
        return self


class ProductEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["Send Product to LYOR Website"] = Field(alias="_action")
    model: Literal["product.template"] = Field(alias="_model")
    event_id: OdooId = Field(alias="_id")
    id: OdooId
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    list_price: Money
    taxes_id: list[PositiveInt] = Field(max_length=100)
    x_studio_active: StrictBool
    x_studio_security_deposit: Money
    x_studio_publish_to_ecommerce: StrictBool
    x_studio_website_approval_status: Label | Literal[False] | None = None
    x_studio_website_display_name: Label | Literal[False] | None = None
    x_studio_product_description: Annotated[str, StringConstraints(max_length=15000)] | Literal[False] | None = None
    x_studio_product_dimension: Label | Literal[False] | None = None
    x_studio_rental_subscription_per_month: Money
    x_studio_rental_subscription: Label | Literal[False] | None = None
    currency: Literal["INR"]
    attribute_line_ids: list[PositiveInt] = Field(max_length=100)
    product_variant_ids: list[OdooId] = Field(max_length=500)
    website_images: list[WebsiteImage] = Field(max_length=30)
    create_date: datetime
    write_date: datetime

    @field_validator("create_date", "write_date", mode="before")
    @classmethod
    def utc_odoo_date(cls, value):
        if not isinstance(value, str):
            raise ValueError("Expected an Odoo timestamp")
        parsed = datetime.fromisoformat(value)
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)

    @field_validator("list_price", "x_studio_security_deposit", "x_studio_rental_subscription_per_month", mode="before")
    @classmethod
    def numeric_amount(cls, value):
        if isinstance(value, bool):
            raise ValueError("Expected a numeric amount")
        return value

    @model_validator(mode="after")
    def validate_identity(self):
        if self.id != self.event_id or self.write_date < self.create_date:
            raise ValueError("Inconsistent template ID or event timestamp")
        if len(set(self.product_variant_ids)) != len(self.product_variant_ids):
            raise ValueError("Duplicate Odoo variant ID")
        if len({image.id for image in self.website_images}) != len(self.website_images):
            raise ValueError("Duplicate website image")
        return self

    @property
    def published(self):
        status = self.x_studio_website_approval_status
        return self.x_studio_publish_to_ecommerce and isinstance(status, str) and status.strip().casefold() == "approved"

    @property
    def product_id(self):
        return f"odoo-live-{self.id}"


class EventConflict(Exception):
    pass


def paise(value: Decimal) -> int:
    return int(value * 100)


def catalogue_category(template_id, category):
    if template_id == 1274:
        return "storage"
    if isinstance(category, (tuple, list)) and category[1].endswith("/ Appliances"):
        return "appliances"
    return "uncategorized"


def resolve_event_details(event: ProductEvent, key: str, database: str):
    url, headers = odoo_endpoint(ORIGIN, database, key)
    with httpx.Client(timeout=4.0, trust_env=False) as client:
        raw = read_odoo(client, url, headers, "product.template", "search_read", {
            "context": {"active_test": False}, "domain": [["id", "=", event.id]],
            "fields": FIELDS + RELEASE_FIELDS, "limit": 2,
        })
        rows = website_rows.validate_json(json.dumps(raw), strict=True)
        if len(rows) != 1 or rows[0].id != event.id:
            raise CatalogCheckError("Odoo could not resolve the event template")
        row = rows[0]
        if (ProductEvent.utc_odoo_date(row.write_date) != event.write_date
                or set(row.product_variant_ids) != set(event.product_variant_ids)
                or set(row.x_studio_many2many_field_1kg_1k8gktio3) != {image.id for image in event.website_images}):
            raise CatalogCheckError("Odoo details have a different product version")
        variants, images = collect_details(client, url, headers, rows, "ir.attachment", MEDIA)
        taxes = None
        if event.taxes_id:
            try:
                taxes = read_odoo(client, url, headers, "account.tax", "search_read", {
                    "domain": [["id", "in", event.taxes_id]], "limit": len(event.taxes_id),
                    "fields": ["id", "name", "amount", "amount_type", "price_include", "active"],
                })
            except CatalogCheckError:
                pass
    return dict(category=catalogue_category(row.id, row.categ_id), variants=variants[str(row.id)],
                image_map=images, taxes=taxes)


def cached_images(event, image_map):
    paths, missing = [], []
    for image in event.website_images:
        item = image_map.get(str(image.id))
        name = item["file"] if item else ""
        file = MEDIA / name
        if (item and file.parent == MEDIA and name.startswith(f"{image.id}-")
                and file.suffix in {".jpg", ".png", ".webp"} and file.is_file()
                and hashlib.sha256(file.read_bytes()).hexdigest() == item["sha256"]):
            paths.append("/images/odoo-ecommerce/" + name)
        else:
            missing.append(f"website image {image.id}")
    return paths, missing


def event_values(raw):
    """Compare values from both webhook JSON and snapshot serialization."""
    values = raw.copy()
    for key in ("list_price", "x_studio_security_deposit", "x_studio_rental_subscription_per_month"):
        values[key] = Decimal(values[key])
    for key in ("taxes_id", "attribute_line_ids"):
        values[key] = sorted(values[key])
    values["website_images"] = [
        (image["id"], image["mimetype"], image["src"]) for image in values["website_images"]
    ]
    return values


async def lock_template(db, template_id):
    await db.execute(select(func.pg_advisory_xact_lock(52904, template_id)))


async def apply_event(db: AsyncSession, event: ProductEvent, *, category=None, variants=None, image_map=None, taxes=None):
    # Serialize before reading the version, including the first insert for a template.
    await lock_template(db, event.id)
    saved = (await db.execute(select(odoo_versions).where(
        odoo_versions.c.product_id == event.product_id,
    ))).mappings().one_or_none()
    raw = event.model_dump(mode="json", by_alias=True)
    if saved is not None and event.write_date <= saved["written_at"]:
        if event.write_date == saved["written_at"] and event_values(raw) != event_values(saved["payload"]["event"]):
            raise EventConflict("Different data has the same Odoo write_date. Reconcile in Odoo first.")
        return "skipped", []
    product = await db.get(Product, event.product_id, with_for_update=True)
    if product is not None and (product.company_id != "lyor-demo" or product.slug != event.product_id):
        raise EventConflict("The stable template ID conflicts with an unmanaged listing.")
    previous = saved["payload"] if saved else {}
    if image_map is None:
        image_map = previous.get("images", {})
    paths, missing = cached_images(event, image_map)
    labels = {entry["id"]: entry["name"] for entry in (product.variants if product else [])}
    if variants is not None:
        if {entry["id"] for entry in variants} != set(event.product_variant_ids):
            raise EventConflict("Resolved variants do not match the Odoo template.")
        labels.update({str(entry["id"]): entry["display_name"] for entry in variants})
    options = []
    for variant_id in event.product_variant_ids:
        label = labels.get(str(variant_id))
        if not label:
            missing.append(f"variant attributes {variant_id}")
        options.append({"id": str(variant_id), "name": label or f"Odoo variant {variant_id}", "monthlyDeltaPaise": 0,
                        "rentalTerm": event.x_studio_rental_subscription or None})
    taxes = taxes if taxes is not None else previous.get("taxes", [])
    taxes = [tax for tax in taxes if tax["id"] in event.taxes_id]
    if set(event.taxes_id) != {tax["id"] for tax in taxes}:
        missing.append("tax details")
    if category is None and product is None:
        missing.append("category")
    description = event.x_studio_product_description or ""
    if event.x_studio_rental_subscription:
        description = "\n\n".join(filter(None, [description, f"Rental term: {event.x_studio_rental_subscription}."]))
    values = dict(
        name=event.x_studio_website_display_name or event.display_name, category=category or (product.category if product else "uncategorized"),
        description=description, dimensions=event.x_studio_product_dimension or "",
        monthly_paise=paise(event.x_studio_rental_subscription_per_month), purchase_paise=paise(event.list_price),
        deposit_paise=paise(event.x_studio_security_deposit), images=paths, image=paths[0] if paths else "",
        variants=options, active=event.x_studio_active, published=event.published,
    )
    action = "updated" if product is not None else "imported"
    if product is None:
        product = Product(id=event.product_id, slug=event.product_id, sku=event.product_id, company_id="lyor-demo",
                          cities=["noida"], material="", color="", components=[], featured=False, stock=0, **values)
        db.add(product)
    else:
        for key, value in values.items():
            setattr(product, key, value)
    await db.flush()
    ledger = dict(written_at=event.write_date, payload={"event": raw, "images": image_map, "taxes": taxes})
    await db.execute(insert(odoo_versions).values(product_id=event.product_id, **ledger).on_conflict_do_update(
        index_elements=[odoo_versions.c.product_id], set_=ledger,
    ))
    return action, missing
