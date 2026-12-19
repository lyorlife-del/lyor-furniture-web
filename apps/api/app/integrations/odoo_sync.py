"""Incremental discovery and durable per-product reconciliation."""

import json
from datetime import UTC, datetime, timedelta
from random import uniform
from time import monotonic
from uuid import uuid4

from anyio import from_thread, to_thread
from pydantic import ValidationError
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError

from app.db.models import Product
from app.db.odoo_sync import checkpoints, links, staged_images, work
from app.db.serviceability import odoo_images, odoo_versions
from app.integrations.odoo_catalog import CatalogCheckError
from app.integrations.odoo_ecommerce import PUBLISH
from app.integrations.odoo_ecommerce import read_website_selection
from app.integrations.odoo_events import EventConflict, apply_event, lock_template
from app.integrations.odoo_media import relation_id
from app.integrations.odoo_sync_source import STREAM_FIELDS, Source, changed_page, resolve
from app.integrations.odoo_sync_state import (
    DISPATCH_GRACE, MAX_ATTEMPTS, claim_work, commit_page, current, enqueue, fence, finalize,
    fingerprint, release_scan, scan_claim, set_links,
)

OVERLAP = timedelta(minutes=10)
DISCOVERY_DELAY = timedelta(minutes=1)


def log(event, **details):
    print(json.dumps({"event": event, **details}, sort_keys=True), flush=True)


async def scope(db, source):
    rows = await db.scalars(select(odoo_versions.c.product_id))
    known = {int(identifier[10:]) for identifier in rows if identifier.startswith("odoo-live-") and identifier[10:].isdigit()}
    owners = {stream: {} for stream in STREAM_FIELDS}
    for stream, record_id, template_id in await db.execute(select(
        links.c.stream, links.c.record_id, links.c.template_id,
    ).where(links.c.source == source)):
        owners[stream].setdefault(record_id, set()).add(template_id)
    return known, owners


def stream_domain(stream, known, owners):
    if stream == "product.template":
        return ["|", [PUBLISH, "=", True], ["id", "in", sorted(known)]]
    if stream == "product.product":
        return [["product_tmpl_id", "in", sorted(known)]]
    if stream == "product.image":
        return ["|", ["product_tmpl_id", "in", sorted(known)], ["id", "in", sorted(owners[stream])]]
    return [["id", "in", sorted(owners[stream])]]


def samples_for(stream, page, known, owners):
    for (written, identifier), row in page:
        targets = set(owners[stream].get(identifier, ()))
        if stream == "product.template":
            targets.add(identifier)
        elif stream in ("product.product", "product.image"):
            owner = relation_id(row["product_tmpl_id"])
            if owner in known:
                targets.add(owner)
            if stream == "product.image":
                targets.update(owners["product.product"].get(relation_id(row["product_variant_id"]), ()))
        yield identifier, written, fingerprint(row), targets


async def discover(sessions, settings, *, dry_run=False):
    source = settings.odoo_database
    started = monotonic()
    async with sessions() as db:
        if not (lease := await scan_claim(db, source)):
            return {"outcome": "busy"}
        stats = {"outcome": "complete", "pages": 0, "candidates": 0, "errors": []}
        try:
            async with db.begin():
                known, owners = await scope(db, source)
                saved = {row["stream"]: dict(row) for row in (await db.execute(
                    select(checkpoints).where(checkpoints.c.source == source),
                )).mappings()}
                if not dry_run:
                    await db.execute(delete(staged_images).where(staged_images.c.expires_at < func.clock_timestamp()))
            ceiling = datetime.now(UTC).replace(microsecond=0) - DISCOVERY_DELAY
            pending = list(STREAM_FIELDS)
            with Source(settings, seconds=23) as client:
                if dry_run:
                    try:
                        await to_thread.run_sync(client.preflight)
                    except (CatalogCheckError, TypeError, ValueError, KeyError) as error:
                        stats["errors"].append({"stream": "preflight", "code": getattr(error, "code", "invalid_source_metadata")})
                        pending.clear()
                for _ in range(16):
                    if not pending or monotonic() - started > 20:
                        break
                    stream = pending.pop(0)
                    state = saved.get(stream, {})
                    completed = state.get("completed_at")
                    upper = state.get("window_end") or ceiling
                    if completed and completed >= upper:
                        continue
                    cursor = (state.get("cursor_at") or (completed or upper) - OVERLAP, state.get("cursor_id") or 0)
                    try:
                        page = await to_thread.run_sync(changed_page, client, stream, stream_domain(stream, known, owners), cursor, upper)
                    except (CatalogCheckError, KeyError, ValueError, TypeError) as error:
                        stats["errors"].append({"stream": stream, "code": getattr(error, "code", "invalid_source_metadata")})
                        continue
                    position = dict(completed_at=completed if page else upper, window_end=upper if page else None,
                                    cursor_at=page[-1][0][0] if page else None, cursor_id=page[-1][0][1] if page else None)
                    stats["candidates"] += await commit_page(
                        db, source, lease, stream, samples_for(stream, page, known, owners), position, dry_run=dry_run,
                    )
                    stats["pages"] += bool(page)
                    saved[stream] = position
                    if page:
                        pending.append(stream)
                stats.update(odoo_calls=client.calls, odoo_bytes=client.bytes, backlog=bool(pending),
                             checkpoint_age_seconds={stream: (int((ceiling - state["completed_at"]).total_seconds())
                                                                      if state.get("completed_at") else None)
                                                     for stream, state in saved.items()})
            if stats["errors"]:
                stats["outcome"] = "partial"
        finally:
            await release_scan(db, source, lease)
    log("odoo_discovery", source=source, dry_run=dry_run, duration_ms=round((monotonic() - started) * 1000), **stats)
    return stats


async def dispatch(sessions, source, send, *, limit=24, template_id=None):
    now = datetime.now(UTC)
    async with sessions() as db, db.begin():
        due = select(work).where(
            work.c.source == source, work.c.status.in_(("pending", "running")), work.c.dispatch_after <= now,
            or_(work.c.lease_until.is_(None), work.c.lease_until <= now),
        )
        if template_id is not None:
            due = due.where(work.c.template_id == template_id)
        rows = (await db.execute(due.order_by(work.c.due_at, work.c.template_id).limit(limit)
                                 .with_for_update(skip_locked=True))).mappings().all()
        tasks = []
        for row in rows:
            identity = current(source, row["template_id"])
            if row["attempt"] >= MAX_ATTEMPTS:
                await db.execute(update(work).where(identity).values(
                    status="failed", error_code="attempt_limit_after_lease", error_at=now,
                    updated_at=now, lease=None, lease_until=None,
                ))
                log("odoo_work_exhausted", source=source, template_id=row["template_id"], code="attempt_limit_after_lease")
                continue
            delivery = uuid4().hex
            await db.execute(update(work).where(identity).values(
                delivery=delivery, dispatch_after=max(now, row["due_at"]) + DISPATCH_GRACE,
                lease=None, lease_until=None, status="pending",
            ))
            tasks.append(dict(row) | {"delivery": delivery})
    published = 0
    for task in tasks:
        try:
            await send(task)
            published += 1
        except (CatalogCheckError, TimeoutError) as error:
            # The queue may have accepted the task before the connection broke.
            # The persisted grace deadline permits a later safe replacement.
            log("odoo_task_dispatch_failed", source=source, template_id=task["template_id"],
                generation=task["generation"], code=getattr(error, "code", "queue_timeout"))
    return published


async def queue_health(sessions, source):
    async with sessions() as db:
        row = (await db.execute(select(
            func.count().filter(work.c.status.in_(("pending", "running"))).label("pending"),
            func.count().filter(work.c.status == "failed").label("failed"),
            func.min(work.c.due_at).filter(work.c.status.in_(("pending", "running"))).label("oldest_due"),
        ).where(work.c.source == source))).one()
    health = {"pending": row.pending, "failed": row.failed,
              "overdue_seconds": max(0, int((datetime.now(UTC) - row.oldest_due).total_seconds())) if row.oldest_due else 0}
    log("odoo_work_health", source=source, **health)
    return health


def retry_time(claim, error):
    if not error.retryable or claim["attempt"] >= MAX_ATTEMPTS:
        return None
    ceiling = min(3600, 30 * 2 ** (claim["attempt"] - 1))
    seconds = min(21600, max(uniform(ceiling / 2, ceiling), error.retry_after or 0))
    return datetime.now(UTC) + timedelta(seconds=seconds)


async def stage_image(sessions, claim, digest, content_type, data):
    async with sessions() as db, db.begin():
        if not await fence(db, claim):
            raise CatalogCheckError("Product lease was superseded", code="stale_claim")
        await db.execute(insert(staged_images).values(
            source=claim["source"], template_id=claim["template_id"], lease=claim["lease"], digest=digest,
            content_type=content_type, content=data, expires_at=datetime.now(UTC) + timedelta(hours=2),
        ).on_conflict_do_nothing())


async def hide_listing(db, identifier, written_at, active=False):
    product_id = f"odoo-live-{identifier}"
    await lock_template(db, identifier)
    saved = (await db.execute(select(odoo_versions).where(odoo_versions.c.product_id == product_id))).mappings().one_or_none()
    if not saved or (written_at and written_at < saved["written_at"]):
        return "skipped"
    result = await db.execute(update(Product).where(
        Product.id == product_id, Product.company_id == "lyor-demo", Product.slug == product_id,
        or_(Product.published.is_(True), Product.active.is_distinct_from(active)),
    ).values(published=False, active=active, images=[], image="").returning(Product.id))
    hidden = result.scalar_one_or_none()
    if hidden:
        await db.execute(delete(odoo_images).where(odoo_images.c.product_id == product_id))
    prior = saved["payload"]
    payload = prior | {"media_refs": {}, "studio": {"images": [], "variants": []}, "event": prior["event"] | {
        "x_studio_publish_to_ecommerce": False, "x_studio_active": active,
    }}
    if (written_at and written_at > saved["written_at"]) or payload != saved["payload"]:
        await db.execute(update(odoo_versions).where(odoo_versions.c.product_id == product_id)
                         .values(written_at=written_at or saved["written_at"], payload=payload))
    return "updated" if hidden else "skipped"


async def process(sessions, settings, template_id, generation, delivery):
    started = monotonic()
    source = settings.odoo_database
    async with sessions() as db:
        claim = await claim_work(db, source, template_id, generation, delivery)
    if claim is None:
        return {"outcome": "skipped", "missing": []}
    product_id = f"odoo-live-{template_id}"
    calls, size = 0, 0
    try:
        async with sessions() as db, db.begin():
            previous = await db.scalar(select(odoo_versions.c.payload).where(odoo_versions.c.product_id == product_id)) or {}
            existing = set(await db.scalars(select(odoo_images.c.digest).where(odoo_images.c.product_id == product_id)))
        def fetch():
            nonlocal calls, size
            with Source(settings, seconds=75) as client:
                try:
                    return resolve(client, template_id, previous.get("media_refs", {}), existing,
                                   lambda *args: from_thread.run(stage_image, sessions, claim, *args), audit=claim["audit"])
                finally:
                    calls, size = client.calls, client.bytes

        event, details, entries = await to_thread.run_sync(fetch)
        async with sessions() as db, db.begin():
            if not await fence(db, claim):
                return {"outcome": "superseded", "missing": []}
            await lock_template(db, template_id)
            last_write = await db.scalar(select(odoo_versions.c.written_at).where(odoo_versions.c.product_id == product_id))
            source_write = event.write_date if event is not None else details["written_at"]
            if last_write and source_write and source_write < last_write:
                outcome, missing = "skipped", []
            elif event is None:
                outcome, missing = await hide_listing(db, template_id, **details), []
                await set_links(db, source, template_id, entries)
            else:
                outcome, missing = await apply_event(db, event, claim=claim, **details)
                await set_links(db, source, template_id, entries)
            await finalize(db, claim)
    except (CatalogCheckError, EventConflict, ValidationError, TypeError, KeyError, ValueError, OSError, DBAPIError) as error:
        failure = error if isinstance(error, CatalogCheckError) else CatalogCheckError(
            "Catalogue work failed", code="database_error" if isinstance(error, DBAPIError) else
            "projection_conflict" if isinstance(error, EventConflict) else "invalid_source_data",
            retryable=isinstance(error, (OSError, DBAPIError)),
        )
        due = retry_time(claim, failure)
        async with sessions() as db, db.begin():
            if not await fence(db, claim):
                return {"outcome": "superseded", "missing": []}
            await finalize(db, claim, error=failure.code, due=due)
        outcome, missing = ("retry_scheduled" if due else "failed"), []
        log("odoo_product_failure", source=source, template_id=template_id, generation=generation,
            attempt=claim["attempt"], code=failure.code, next_attempt=due.isoformat() if due else None,
            odoo_calls=calls, odoo_bytes=size, duration_ms=round((monotonic() - started) * 1000))
        return {"outcome": outcome, "missing": missing, "code": failure.code}
    log("odoo_product_sync", source=source, template_id=template_id, generation=generation, outcome=outcome,
        odoo_calls=calls, odoo_bytes=size, duration_ms=round((monotonic() - started) * 1000))
    return {"outcome": outcome, "missing": missing}


async def replay(sessions, settings, template_id, *, audit=False, manual=False):
    source = settings.odoo_database
    async with sessions() as db, db.begin():
        previous = (await db.execute(select(work.c.status, work.c.lease_until).where(
            current(source, template_id),
        ).with_for_update())).one_or_none()
        if previous and previous.lease_until and previous.lease_until > datetime.now(UTC):
            return {"outcome": "busy", "missing": []}
        if previous and previous.status in ("pending", "running", "failed") and not manual:
            return {"outcome": "busy", "missing": []}
        generation = await enqueue(db, source, template_id, audit=audit)
        delivery = await db.scalar(select(work.c.delivery).where(current(source, template_id)))
    return await process(sessions, settings, template_id, generation, delivery)


async def full_audit(sessions, settings):
    source = settings.odoo_database
    with Source(settings, seconds=100) as client:
        published, model = await to_thread.run_sync(
            read_website_selection, client.client, str(client.url), source, settings.odoo_api_key.get_secret_value(),
        )
    if model != "ir.attachment":
        raise CatalogCheckError("Unexpected website attachment model", code="source_media_model")
    async with sessions() as db, db.begin():
        known, _ = await scope(db, source)
        statuses = dict((await db.execute(select(work.c.template_id, work.c.status).where(work.c.source == source))).all())
        identifiers = known | {row.id for row in published}
        queued = 0
        for template_id in sorted(identifiers):
            if statuses.get(template_id) in (None, "complete"):
                await enqueue(db, source, template_id, audit=True)
                queued += 1
            elif statuses[template_id] == "pending":
                await db.execute(update(work).where(current(source, template_id), work.c.status == "pending").values(audit=True))
    log("odoo_full_audit", source=source, templates=len(identifiers), queued=queued,
        odoo_calls=client.calls, odoo_bytes=client.bytes)
    return {"templates": len(identifiers), "queued": queued}
