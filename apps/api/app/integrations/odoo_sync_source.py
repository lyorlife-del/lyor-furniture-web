"""Catalogue reads use Odoo metadata first and stage only changed binaries."""

from datetime import UTC, datetime, timedelta
from time import monotonic

import httpx

from app.integrations.odoo_catalog import CatalogCheckError, odoo_endpoint, read_odoo
from app.integrations.odoo_ecommerce import FIELDS, IMAGES, PUBLISH, RELEASE_FIELDS
from app.integrations.odoo_events import ORIGIN, read_taxes, read_template, studio_catalogue, template_event, web_category
from app.integrations.odoo_media import CatalogueMedia, GALLERY_LIMIT, read_rows, relation_id
from app.integrations.odoo_sync_state import fingerprint

STREAM_FIELDS = {
    "product.template": ["active", PUBLISH, "x_studio_website_approval_status"],
    "product.product": ["product_tmpl_id", "active"],
    "product.image": ["product_tmpl_id", "product_variant_id", "sequence"],
    "ir.attachment": ["checksum"],
}
TEMPLATE_EXTRA = ("x_studio_variant", "product_template_image_ids")
PAGE_SIZE = 100
VARIANT_DETAILS = ("display_name", "product_tmpl_id", "active", "x_studio_variant_display_name",
                   "x_studio_variant_product_desc", "x_studio_variant_product_dimension", "x_studio_variant_rental_subscription",
                   "x_studio_variant_security_deposit", "product_variant_image_ids", "image_variant_1024")


class Source:
    def __init__(self, settings, *, seconds):
        self.url, self.headers = odoo_endpoint(ORIGIN, settings.odoo_database, settings.odoo_api_key.get_secret_value())
        self.deadline = monotonic() + seconds
        self.calls = 0
        self.bytes = 0
        self.client = httpx.Client(timeout=httpx.Timeout(6, connect=3), trust_env=False,
                                   event_hooks={"request": [self.check_budget], "response": [self.count_bytes]})

    def check_budget(self, request):
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise CatalogCheckError("Odoo sync reached its time budget", code="source_deadline", retryable=True)
        request.extensions["lyor_odoo_deadline"] = self.deadline
        request.extensions["timeout"] = {key: min(value, remaining) for key, value in request.extensions["timeout"].items()}
        self.calls += 1

    def count_bytes(self, response):
        size = response.headers.get("content-length", "")
        if size.isdecimal():
            self.bytes += int(size)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def read(self, model, arguments):
        return read_odoo(self.client, self.url, self.headers, model, "search_read", arguments)

    def template(self, identifier):
        return read_template(self.client, self.url, self.headers, identifier,
                             fields=TEMPLATE_EXTRA, allow_missing=True)

    def preflight(self):
        required = {
            "product.template": set(FIELDS + RELEASE_FIELDS + list(TEMPLATE_EXTRA) + ["image_1920"]),
            "product.product": set(VARIANT_DETAILS) | {"id", "write_date"},
            "product.image": set(STREAM_FIELDS["product.image"]) | {"id", "write_date", "image_1024"},
            "ir.attachment": {"id", "write_date", "type", "checksum", "datas"},
            "account.tax": {"id", "name", "amount", "amount_type", "price_include", "active"},
        }
        for model, fields in required.items():
            result = read_odoo(self.client, self.url, self.headers, model, "fields_get", {
                "allfields": sorted(fields), "attributes": ["type", "relation"],
            })
            if not isinstance(result, dict) or fields - result.keys():
                raise CatalogCheckError("Required Odoo fields are unavailable", code="source_required_fields")
            if model == "product.template" and result[IMAGES].get("relation") != "ir.attachment":
                raise CatalogCheckError("Unexpected website attachment model", code="source_media_model")
            metadata_fields = sorted(fields - {"datas", "image_1920", "image_1024", "image_variant_1024"})
            rows = self.read(model, {"context": {"active_test": False}, "domain": [["id", ">", 0]],
                                     "fields": metadata_fields, "limit": 1})
            if not isinstance(rows, list) or len(rows) > 1 or any(not isinstance(row, dict) for row in rows):
                raise CatalogCheckError("Invalid Odoo capability read", code="source_required_fields")


def odoo_time(value):
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def revision(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def changed_page(source, stream, domain, cursor, upper):
    since, identifier = cursor
    next_second = since + timedelta(seconds=1)
    context = {"active_test": False}
    seek = source.read(stream, {"context": context, "fields": ["id", "write_date"], "limit": 1,
        "order": "write_date asc, id asc", "domain": domain + [
            ["write_date", ">=", odoo_time(since)], ["write_date", "<", odoo_time(upper + timedelta(seconds=1))],
            "|", ["write_date", ">=", odoo_time(next_second)], ["id", ">", identifier],
        ]})
    if seek == []:
        return []
    if not isinstance(seek, list) or len(seek) != 1:
        raise CatalogCheckError("Invalid Odoo change cursor", code="source_cursor_order", retryable=True)
    bucket = revision(seek[0]["write_date"]).replace(microsecond=0)
    last_id = identifier if bucket == since else 0
    if not since <= bucket <= upper:
        raise CatalogCheckError("Odoo returned a cursor outside the window", code="source_cursor_order", retryable=True)
    # Odoo can expose seconds when the database stores fractions. Page by ID
    # within each one-second bucket to avoid skipping tied records.
    page = source.read(stream, {"context": context, "fields": ["id", "write_date", *STREAM_FIELDS[stream]],
        "order": "id asc", "limit": PAGE_SIZE, "domain": domain + [
            ["write_date", ">=", odoo_time(bucket)], ["write_date", "<", odoo_time(bucket + timedelta(seconds=1))],
            ["id", ">", last_id],
        ]})
    if not isinstance(page, list) or not 0 < len(page) <= PAGE_SIZE:
        raise CatalogCheckError("Odoo change page shifted during reading", code="source_changed", retryable=True)
    keys = [(revision(row["write_date"]).replace(microsecond=0), row["id"]) for row in page]
    if keys != sorted(set(keys)) or any(type(key[1]) is not int or key[0] != bucket or key <= cursor for key in keys):
        raise CatalogCheckError("Odoo change page did not advance in order", code="source_cursor_order", retryable=True)
    return list(zip(keys, page, strict=True))


class RevisionMedia(CatalogueMedia):
    def __init__(self, event, previous, existing, stage, *, audit):
        super().__init__(event.product_id)
        self.previous = previous
        self.existing = existing
        self.stage = stage
        self.audit = audit
        self.refs = {}
        self.related = []
        self.links = set()

    def store(self, digest, content_type, data):
        if digest not in self.existing:
            self.stage(digest, content_type, data)

    def metadata(self, client, url, headers, model, ids, fields):
        requested = [*fields, "write_date"]
        rows = read_rows(client, url, headers, model, ids, requested, batch_size=100)
        self.related.append((model, ids, requested, rows))
        self.links.update((model, identifier) for identifier in ids)
        return rows

    def image(self, client, url, headers, model, identifier, field, marker, *, checksum=None):
        key = f"{model}:{identifier}:{field}"
        version = fingerprint(["checksum", checksum] if checksum else ["revision", marker])
        prior = self.previous.get(key, {})
        if (checksum or (marker and not self.audit)) and prior.get("revision") == version:
            digest = prior.get("digest")
            if digest is None or digest in self.existing:
                self.refs[key] = prior
                return self.image_path(digest) if digest else None
        row = read_rows(client, url, headers, model, [identifier], [field])[identifier]
        path = self.add(row[field]) if row[field] else None
        self.refs[key] = dict(revision=version, digest=path.rsplit("/", 1)[-1] if path else None)
        return path

    def attachments(self, client, url, headers, ids):
        rows = self.metadata(client, url, headers, "ir.attachment", ids, ["checksum", "type"])
        photos = []
        for identifier in ids:
            row = rows[identifier]
            if row["type"] != "binary":
                raise CatalogCheckError("Website attachment is not a binary image", code="invalid_media_type")
            if not (path := self.image(client, url, headers, "ir.attachment", identifier, "datas",
                                       row["write_date"], checksum=row["checksum"])):
                raise CatalogCheckError("Missing website attachment bytes", code="missing_image", retryable=True)
            photos.append(path)
        return photos

    def gallery(self, client, url, headers, ids, *, template_id, variant_id=None):
        if len(ids) > GALLERY_LIMIT:
            raise CatalogCheckError("Odoo gallery exceeds the image limit.")
        rows = self.metadata(client, url, headers, "product.image", ids,
                             ["product_tmpl_id", "product_variant_id", "sequence"])
        photos = []
        for identifier in sorted(ids, key=lambda value: (rows[value]["sequence"], value)):
            row = rows[identifier]
            owner, template = relation_id(row["product_variant_id"]), relation_id(row["product_tmpl_id"])
            valid = (owner == variant_id and (not template or template == template_id)) if variant_id else not owner and template == template_id
            if not valid:
                raise CatalogCheckError("Gallery image belongs to a different product.", code="image_owner")
            if not (path := self.image(client, url, headers, "product.image", identifier, "image_1024", row["write_date"])):
                raise CatalogCheckError("Missing gallery image bytes", code="missing_image", retryable=True)
            photos.append(path)
        return photos

    def template_image(self, client, url, headers, raw):
        return self.image(client, url, headers, "product.template", raw["id"], "image_1920", raw["write_date"])

    def variants(self, client, url, headers, ids, fields):
        self.variant_rows = self.metadata(client, url, headers, "product.product", ids, fields)
        return self.variant_rows

    def variant_image(self, client, url, headers, identifier):
        row = self.variant_rows[identifier]
        return self.image(client, url, headers, "product.product", identifier, "image_variant_1024", row["write_date"])

    def verify(self, source):
        for model, ids, fields, before in self.related:
            if ids and read_rows(source.client, source.url, source.headers, model, ids, fields, batch_size=100) != before:
                raise CatalogCheckError("Related records changed during sync", code="source_changed", retryable=True)


def resolve(source, identifier, previous, existing, stage, *, audit):
    row, raw = source.template(identifier)
    if row is None:
        if audit and source.read("product.template", {
            "context": {"active_test": False}, "domain": [[PUBLISH, "=", True]], "fields": ["id"], "limit": 1,
        }) and source.template(identifier)[0] is None:
            return None, {"written_at": None}, set()
        raise CatalogCheckError("Could not confirm the template exists", code="template_not_visible", retryable=True)
    approval = row.x_studio_website_approval_status
    if not (row.active and row.x_studio_publish_to_ecommerce and isinstance(approval, str)
            and approval.strip().casefold() == "approved"):
        # Publication must not depend on a variant, tax or image request.
        return None, {"written_at": revision(row.write_date), "active": row.active and row.x_studio_active is True}, set()
    event = template_event(row, raw)
    media = RevisionMedia(event, previous, existing, stage, audit=audit)
    studio, _ = studio_catalogue(source.client, source.url, source.headers, event, row, raw, media=media)
    taxes = read_taxes(source.client, source.url, source.headers, event.taxes_id, strict=True)
    media.verify(source)
    if source.template(identifier)[1] != raw:
        raise CatalogCheckError("Template changed during sync", code="source_changed", retryable=True)
    category = web_category(raw.get("x_studio_web_category"), template_id=row.id, categ_id=row.categ_id)
    studio["category"] = category
    return event, dict(studio=studio, category=category, taxes=taxes,
                       media_refs=media.refs, media_digests=media.digests), media.links
