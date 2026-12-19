"""Versioned Odoo product projection. This module never writes to Odoo."""
import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from anyio import to_thread
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StrictBool, StringConstraints, TypeAdapter, field_validator, model_validator
from sqlalchemy import delete, func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
import httpx

from app.db.models import Product
from app.db.odoo_sync import staged_images
from app.db.serviceability import odoo_images, odoo_versions
from app.integrations.odoo_preview import PUBLIC_MEDIA
from app.integrations.odoo_catalog import CatalogCheckError, odoo_endpoint, read_odoo
from app.integrations.odoo_ecommerce import FIELDS, RELEASE_FIELDS, collect_details, website_rows
from app.integrations.odoo_media import CatalogueMedia, GALLERY_LIMIT, read_rows, relation_id
from app.integrations.odoo_sync_state import fingerprint

MEDIA = PUBLIC_MEDIA / "odoo-ecommerce"
ORIGIN = "https://lyor-life.odoo.com"
Label = Annotated[str, StringConstraints(max_length=240)]
Money = Annotated[Decimal, Field(ge=0, le=Decimal("21474836.47"), decimal_places=2)]
OdooId = Annotated[int, Field(gt=0, le=2147483647)]
money_type = TypeAdapter(Money)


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
    x_studio_variant: StrictBool | None = None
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


class StudioProductNotification(BaseModel):
    # The standard Studio sender includes selected record fields. Their values
    # are hints only. Reconcile the record by ID against the configured source.
    action: Annotated[str, StringConstraints(max_length=240, pattern=r"^.+\(#(?:NewId_)?[0-9]+\)$")] = Field(alias="_action")
    model: Literal["product.template"] = Field(alias="_model")
    event_id: OdooId = Field(alias="_id")
    id: OdooId | None = None

    @model_validator(mode="after")
    def validate_identity(self):
        if self.id is not None and self.id != self.event_id:
            raise ValueError("Inconsistent template ID")
        return self


def paise(value: Decimal) -> int:
    return int(value * 100)


WEB_CATEGORIES = {
    "bedroom": "bedroom",
    "dining": "dining",
    "living": "living",
    "living room": "living",
    "accessories": "accessories",
    "storage": "storage",
    "appliances": "appliances",
    "study": "study",
    "work from home": "study",
    "bundles": "bundles",
    "room bundles": "bundles",
    "room bundle": "bundles",
}


def catalogue_category(template_id, category):
    if template_id == 1274:
        return "storage"
    if isinstance(category, (tuple, list)) and category[1].endswith("/ Appliances"):
        return "appliances"
    return "uncategorized"


def web_category(value, *, template_id=None, categ_id=None):
    """Map Odoo x_studio_web_category selection or relation values to storefront category keys."""
    if isinstance(value, (tuple, list)):
        candidates = [value[0], value[1]] if len(value) == 2 else list(value)
    else:
        candidates = [value]
    for candidate in candidates:
        if isinstance(candidate, str):
            normalized = " ".join(candidate.strip().replace("_", " ").replace("-", " ").casefold().split())
            if normalized in WEB_CATEGORIES:
                return WEB_CATEGORIES[normalized]
    return catalogue_category(template_id, categ_id)


def read_template(client, url, headers, template_id, *, fields=(), allow_missing=False):
    raw = read_odoo(client, url, headers, "product.template", "search_read", {
        "context": {"active_test": False}, "domain": [["id", "=", template_id]],
        "fields": FIELDS + RELEASE_FIELDS + list(fields), "limit": 2,
    })
    rows = website_rows.validate_json(json.dumps(raw), strict=True)
    if not rows and allow_missing:
        return None, None
    if len(rows) != 1 or rows[0].id != template_id:
        raise CatalogCheckError("Odoo could not resolve the event template")
    return rows[0], raw[0]


def read_taxes(client, url, headers, tax_ids, *, strict=False):
    if not tax_ids:
        return []
    try:
        return read_odoo(client, url, headers, "account.tax", "search_read", {
            "domain": [["id", "in", tax_ids]], "limit": len(tax_ids),
            "fields": ["id", "name", "amount", "amount_type", "price_include", "active"],
        })
    except CatalogCheckError:
        if strict:
            raise
        return None


def studio_catalogue(client, url, headers, event, row, raw, *, media=None):
    media = media or CatalogueMedia(event.product_id)
    attachment_ids = row.x_studio_many2many_field_1kg_1k8gktio3
    if len(attachment_ids) > GALLERY_LIMIT:
        raise CatalogCheckError("Odoo website gallery exceeds the image limit.")
    photos = media.attachments(client, url, headers, attachment_ids)
    photos.extend(media.gallery(client, url, headers, raw["product_template_image_ids"], template_id=row.id))
    if not photos and (image := media.template_image(client, url, headers, raw)):
        photos.append(image)
    variants_enabled = raw["x_studio_variant"]
    if type(variants_enabled) is not bool:
        raise CatalogCheckError("Odoo returned an invalid variant flag.")
    ids = event.product_variant_ids if variants_enabled else event.product_variant_ids[:1]
    fields = ["display_name", "product_tmpl_id", "active"]
    if variants_enabled:
        fields.extend(("x_studio_variant_display_name", "x_studio_variant_product_desc",
                       "x_studio_variant_product_dimension", "x_studio_variant_rental_subscription",
                       "x_studio_variant_security_deposit", "product_variant_image_ids"))
    rows = media.variants(client, url, headers, ids, fields)
    options = []
    for variant_id in ids:
        variant = rows[variant_id]
        if relation_id(variant["product_tmpl_id"]) != row.id:
            raise CatalogCheckError("Variant belongs to a different template.")
        if not variant["active"]:
            continue
        option = dict(id=str(variant_id), name=variant["display_name"], monthlyDeltaPaise=0,
                      rentalTerm=event.x_studio_rental_subscription or None)
        if variants_enabled:
            images = media.gallery(client, url, headers, variant["product_variant_image_ids"],
                                   template_id=row.id, variant_id=variant_id)
            if image := media.variant_image(client, url, headers, variant_id):
                images.insert(0, image)
            option.update(
                name=variant["x_studio_variant_display_name"] or option["name"],
                description=variant["x_studio_variant_product_desc"] or "",
                dimensions=variant["x_studio_variant_product_dimension"] or "",
                monthlyPaise=paise(money_type.validate_python(variant["x_studio_variant_rental_subscription"] or 0)),
                depositPaise=paise(money_type.validate_python(variant["x_studio_variant_security_deposit"] or 0)),
                images=list(dict.fromkeys(images)),
            )
        options.append(option)
    catalogue_images = list(dict.fromkeys(photos))
    if not catalogue_images:
        catalogue_images = list(dict.fromkeys(image for option in options for image in option.get("images", [])))
    return {"images": catalogue_images, "variants": options}, media.blobs


def template_event(row, raw):
    currency = row.currency_id
    term = row.x_studio_rental_subscription
    values = {field: raw[field] for field in ProductEvent.model_fields if field in raw}
    values.update(
        _action="Send Product to LYOR Website", _model="product.template", _id=row.id,
        currency=currency[1] if isinstance(currency, tuple) else None,
        x_studio_active=row.active and row.x_studio_active is True,
        x_studio_publish_to_ecommerce=row.active and row.x_studio_publish_to_ecommerce,
        x_studio_rental_subscription=term[1] if isinstance(term, tuple) else term,
        website_images=[],
    )
    for field in ("x_studio_rental_subscription_per_month", "x_studio_security_deposit"):
        if values.get(field) is False:
            values[field] = 0
    return ProductEvent.model_validate(values)


def resolve_studio_notification(notification: StudioProductNotification, key: str, database: str):
    url, headers = odoo_endpoint(ORIGIN, database, key)
    with httpx.Client(timeout=4.0, trust_env=False) as client:
        fields = ("x_studio_variant", "product_template_image_ids", "image_1920")
        row, raw = read_template(client, url, headers, notification.event_id, fields=fields)
        event = template_event(row, raw)
        if not event.published:
            return event, {"studio": {"images": [], "variants": []}, "media_blobs": {}}
        studio, blobs = studio_catalogue(client, url, headers, event, row, raw)
        taxes = read_taxes(client, url, headers, event.taxes_id)
        # Related reads are separate JSON-2 requests. Apply only if the
        # template revision we used is still current.
        confirmed, _ = read_template(client, url, headers, notification.event_id)
        if confirmed.write_date != row.write_date:
            raise CatalogCheckError("Odoo changed the template during reconciliation")
        category = web_category(raw.get("x_studio_web_category"), template_id=row.id, categ_id=row.categ_id)
        studio["category"] = category
        return event, dict(
            category=category,
            studio=studio, media_blobs=blobs, taxes=taxes,
        )


def resolve_event_details(event: ProductEvent, key: str, database: str):
    url, headers = odoo_endpoint(ORIGIN, database, key)
    with httpx.Client(timeout=4.0, trust_env=False) as client:
        row, raw = read_template(client, url, headers, event.id)
        if (ProductEvent.utc_odoo_date(row.write_date) != event.write_date
                or set(row.product_variant_ids) != set(event.product_variant_ids)
                or set(row.x_studio_many2many_field_1kg_1k8gktio3) != {image.id for image in event.website_images}):
            raise CatalogCheckError("Odoo details have a different product version")
        variants, images = collect_details(client, url, headers, [row], "ir.attachment", MEDIA)
        taxes = read_taxes(client, url, headers, event.taxes_id)
    return dict(category=web_category(raw.get("x_studio_web_category"), template_id=row.id, categ_id=row.categ_id),
                variants=variants[str(row.id)], image_map=images, taxes=taxes)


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
    values.setdefault("x_studio_variant", None)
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


async def sync_studio_notification(db, notification, key, database):
    async with db.begin():
        # Serialize current source reads with updates on the same template,
        # including child media updates with an unchanged template timestamp.
        await lock_template(db, notification.event_id)
        event, details = await to_thread.run_sync(resolve_studio_notification, notification, key, database)
        return await apply_event(db, event, **details)


async def apply_event(db: AsyncSession, event: ProductEvent, *, category=None, variants=None, image_map=None,
                      taxes=None, studio=None, media_blobs=None, media_refs=None, media_digests=None, claim=None):
    # Serialize before reading the version, including the first insert for a template.
    await lock_template(db, event.id)
    saved = (await db.execute(select(odoo_versions).where(
        odoo_versions.c.product_id == event.product_id,
    ))).mappings().one_or_none()
    raw = event.model_dump(mode="json", by_alias=True)
    previous = saved["payload"] if saved else {}
    if saved is not None and event.write_date < saved["written_at"]:
        return "skipped", []
    if saved is not None and event.write_date == saved["written_at"]:
        same_event = event_values(raw) == event_values(previous["event"])
        if studio is None:
            if not same_event:
                raise EventConflict("Different data has the same Odoo write_date. Reconcile in Odoo first.")
            return "skipped", []
        if media_digests is None and same_event and studio == previous.get("studio"):
            return "skipped", []
    product = await db.get(Product, event.product_id, with_for_update=True)
    if product is not None and (product.company_id != "lyor-demo" or product.slug != event.product_id):
        raise EventConflict("The stable template ID conflicts with an unmanaged listing.")
    if image_map is None:
        image_map = previous.get("images", {})
    paths, missing = (studio["images"], []) if studio is not None else cached_images(event, image_map)
    labels = {entry["id"]: entry["name"] for entry in (product.variants if product else [])}
    if variants is not None:
        if {entry["id"] for entry in variants} != set(event.product_variant_ids):
            raise EventConflict("Resolved variants do not match the Odoo template.")
        labels.update({str(entry["id"]): entry["display_name"] for entry in variants})
    options = []
    option_ids = event.product_variant_ids[:1] if event.x_studio_variant is False else event.product_variant_ids
    for variant_id in option_ids if studio is None else []:
        label = labels.get(str(variant_id))
        if not label:
            missing.append(f"variant attributes {variant_id}")
        options.append({"id": str(variant_id), "name": label or f"Odoo variant {variant_id}", "monthlyDeltaPaise": 0,
                        "rentalTerm": event.x_studio_rental_subscription or None,
                        **({"images": []} if event.x_studio_variant is True else {})})
    if studio is not None:
        options = studio["variants"] if event.published else (product.variants if product else [])
    taxes = taxes if taxes is not None else previous.get("taxes", [])
    taxes = sorted((tax for tax in taxes if tax["id"] in event.taxes_id), key=lambda tax: tax["id"])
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
    projection_hash = fingerprint({"product": values, "taxes": taxes})
    same_projection = product is not None and fingerprint({
        "product": {key: getattr(product, key) for key in values}, "taxes": previous.get("taxes", []),
    }) == projection_hash
    optimized = media_digests is not None
    action = "updated" if product is not None else "imported"
    if product is None:
        product = Product(id=event.product_id, slug=event.product_id, sku=event.product_id, company_id="lyor-demo",
                          cities=["noida"], material="", color="", components=[], featured=False, stock=0, **values)
        db.add(product)
    elif not optimized or not same_projection:
        for key, value in values.items():
            setattr(product, key, value)
    else:
        action = "skipped"
    await db.flush()
    payload = {"event": raw, "images": image_map, "taxes": taxes}
    if studio is not None:
        payload["studio"] = studio
        if optimized:
            payload.update(projection_hash=projection_hash, media_refs=media_refs)
            published_digests = set(await db.scalars(select(odoo_images.c.digest).where(
                odoo_images.c.product_id == event.product_id,
            )))
            missing_digests = media_digests - published_digests
            if missing_digests:
                copied = set(await db.scalars(insert(odoo_images).from_select(
                    ["product_id", "digest", "content_type", "content"], select(
                        literal(event.product_id), staged_images.c.digest, staged_images.c.content_type, staged_images.c.content,
                    ).where(staged_images.c.source == claim["source"], staged_images.c.template_id == event.id,
                            staged_images.c.lease == claim["lease"], staged_images.c.digest.in_(missing_digests)),
                ).on_conflict_do_nothing().returning(odoo_images.c.digest)))
                if copied != missing_digests:
                    raise CatalogCheckError("Missing staged media", code="staged_media_missing", retryable=True)
            if obsolete := published_digests - media_digests:
                await db.execute(delete(odoo_images).where(odoo_images.c.product_id == event.product_id,
                                                           odoo_images.c.digest.in_(obsolete)))
        else:
            for digest, (content_type, content) in media_blobs.items():
                await db.execute(insert(odoo_images).values(
                    product_id=event.product_id, digest=digest, content_type=content_type, content=content,
                ).on_conflict_do_nothing())
            await db.execute(delete(odoo_images).where(odoo_images.c.product_id == event.product_id,
                                                       odoo_images.c.digest.not_in(media_blobs)))
    ledger = dict(written_at=event.write_date, payload=payload)
    if not optimized or saved is None or saved["written_at"] != event.write_date or previous != payload:
        await db.execute(insert(odoo_versions).values(product_id=event.product_id, **ledger).on_conflict_do_update(
            index_elements=[odoo_versions.c.product_id], set_=ledger,
        ))
    return action, missing
