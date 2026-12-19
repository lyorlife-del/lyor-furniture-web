"""Offline comparison for one unchanged 20-image product. Run directly."""

import base64
import gc
from hashlib import sha1, sha256
import json
from statistics import median
from time import perf_counter
import tracemalloc
from types import SimpleNamespace

import httpx

from app.integrations.odoo_media import CatalogueMedia
from app.integrations.odoo_sync_source import RevisionMedia
from app.integrations.odoo_sync_state import fingerprint

PRODUCT = SimpleNamespace(product_id="odoo-live-1")
FILES = {number: b"\xff\xd8\xff" + bytes([number]) * (128 * 1024 - 3) for number in range(1, 21)}
BINARY = {number: base64.b64encode(data).decode() for number, data in FILES.items()}
REFERENCES = {f"ir.attachment:{number}:datas": {
    "revision": fingerprint(["checksum", sha1(data).hexdigest()]), "digest": sha256(data).hexdigest(),
} for number, data in FILES.items()}
DIGESTS = {ref["digest"] for ref in REFERENCES.values()}


def measure(optimized, changed):
    counters = {"requests": 0, "response_bytes": 0, "binary_files": 0, "blob_writes": 0}
    changed_bytes = b"\xff\xd8\xff" + b"x" * (128 * 1024 - 3)
    changed_blob = base64.b64encode(changed_bytes).decode()
    changed_checksum = sha1(changed_bytes).hexdigest()

    def simulate(request):
        args = json.loads(request.content)
        columns = args["fields"]
        ids = args["domain"][0][2]
        counters["requests"] += 1
        rows = []
        for identifier in ids:
            updated = changed and identifier == 1
            record = dict(id=identifier, checksum=changed_checksum if updated else sha1(FILES[identifier]).hexdigest(),
                          type="binary", write_date="2026-12-12 00:00:00")
            if "datas" in columns:
                counters["binary_files"] += 1
                record["datas"] = changed_blob if updated else BINARY[identifier]
            rows.append({key: record[key] for key in columns})
        response = httpx.Response(200, json=rows)
        counters["response_bytes"] += len(response.content)
        return response

    def stage(*_):
        counters["blob_writes"] += 1

    gc.collect()
    tracemalloc.start()
    start = perf_counter()
    with httpx.Client(transport=httpx.MockTransport(simulate), trust_env=False) as client:
        media = RevisionMedia(PRODUCT, REFERENCES, DIGESTS, stage, audit=False) if optimized else CatalogueMedia(PRODUCT.product_id)
        media.attachments(client, httpx.URL("https://odoo.example.invalid"), {}, list(FILES))
    counters["peak_bytes"] = tracemalloc.get_traced_memory()[1]
    counters["ms"] = (perf_counter() - start) * 1000
    tracemalloc.stop()
    return counters


if __name__ == "__main__":
    for name, args in {"full_unchanged": (False, False), "reuse_unchanged": (True, False),
                       "full_one_changed": (False, True), "reuse_one_changed": (True, True)}.items():
        samples = [measure(*args) for _ in range(5)]
        print(json.dumps({"case": name} | {key: round(median(row[key] for row in samples), 2) for key in samples[0]}))
