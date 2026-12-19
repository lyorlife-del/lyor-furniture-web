"""Read the media linked by an authoritative Odoo catalogue record."""
import base64
import hashlib
from itertools import batched

from app.integrations.odoo_catalog import CatalogCheckError, read_odoo

GALLERY_LIMIT = 30
IMAGE_LIMIT = 512
BYTE_LIMIT = 64 * 1024 * 1024
ENCODED_IMAGE_LIMIT = 7_000_000


def read_rows(client, url, headers, model, ids, fields, *, batch_size=5):
    if len(ids) > IMAGE_LIMIT or len(ids) != len(set(ids)):
        raise CatalogCheckError(f"Too many or duplicate {model} records.")
    result = {}
    for batch in batched(ids, batch_size):
        rows = read_odoo(client, url, headers, model, "search_read", {
            "context": {"active_test": False}, "domain": [["id", "in", list(batch)]],
            "fields": ["id", *fields], "limit": len(batch) + 1,
        })
        if not isinstance(rows, list) or len(rows) != len(batch) or {row["id"] for row in rows} != set(batch):
            raise CatalogCheckError(f"Could not reconcile the linked {model} records.",
                                    code="linked_record_missing", retryable=True)
        result.update((row["id"], row) for row in rows)
    return result


def relation_id(value):
    return value[0] if isinstance(value, list) and len(value) == 2 else value


class CatalogueMedia:
    def __init__(self, product_id):
        self.product_id = product_id
        self.blobs = {}
        self.size = 0
        self.digests = set()

    def add(self, encoded):
        if not isinstance(encoded, str) or len(encoded) > ENCODED_IMAGE_LIMIT:
            raise CatalogCheckError("Missing or oversized Odoo image.")
        data = base64.b64decode(encoded, validate=True)
        if data.startswith(b"\xff\xd8\xff"):
            content_type = "image/jpeg"
        elif data.startswith(b"\x89PNG\r\n\x1a\n"):
            content_type = "image/png"
        elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            content_type = "image/webp"
        else:
            raise CatalogCheckError("Unsupported Odoo image format.")
        digest = hashlib.sha256(data).hexdigest()
        if digest not in self.digests:
            self.size += len(data)
            if self.size > BYTE_LIMIT or len(self.digests) >= IMAGE_LIMIT:
                raise CatalogCheckError("Odoo product media exceeds the catalogue limit.")
            self.store(digest, content_type, data)
        return self.image_path(digest)

    def store(self, digest, content_type, data):
        self.blobs[digest] = (content_type, data)

    def image_path(self, digest):
        self.digests.add(digest)
        return f"/api/odoo-images/{self.product_id}/{digest}"

    def gallery(self, client, url, headers, ids, *, template_id, variant_id=None):
        if len(ids) > GALLERY_LIMIT:
            raise CatalogCheckError("Odoo gallery exceeds the image limit.")
        images = read_rows(client, url, headers, "product.image", ids,
                           ["product_tmpl_id", "product_variant_id", "image_1024", "sequence"])
        ordered = sorted(ids, key=lambda image_id: (images[image_id]["sequence"], image_id))
        urls = []
        for image_id in ordered:
            row = images[image_id]
            owner = relation_id(row["product_variant_id"])
            template = relation_id(row["product_tmpl_id"])
            if variant_id is None:
                valid = not owner and template == template_id
            else:
                valid = owner == variant_id and (not template or template == template_id)
            if not valid:
                raise CatalogCheckError("Gallery image belongs to a different product.")
            urls.append(self.add(row["image_1024"]))
        return urls

    def attachments(self, client, url, headers, ids):
        rows = read_rows(client, url, headers, "ir.attachment", ids, ["datas"])
        return [self.add(rows[identifier]["datas"]) for identifier in ids]

    def template_image(self, client, url, headers, raw):
        return self.add(raw["image_1920"]) if raw["image_1920"] else None

    def variant_image(self, client, url, headers, identifier):
        row = read_rows(client, url, headers, "product.product", [identifier], ["image_variant_1024"])[identifier]
        return self.add(row["image_variant_1024"]) if row["image_variant_1024"] else None

    def variants(self, client, url, headers, ids, fields):
        return read_rows(client, url, headers, "product.product", ids, fields)
