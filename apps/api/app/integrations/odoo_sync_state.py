"""Database transactions shared by the scheduler, task handler and recovery job."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.db.odoo_sync import checkpoints, links, observations, scans, staged_images, work

MAX_ATTEMPTS = 6
SCAN_LEASE = timedelta(seconds=90)
WORK_LEASE = timedelta(seconds=120)
DISPATCH_GRACE = timedelta(minutes=5)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


async def scan_claim(db, source):
    lease = uuid4().hex
    async with db.begin():
        await db.execute(insert(scans).values(source=source).on_conflict_do_nothing())
        now = await db.scalar(select(func.clock_timestamp()))
        won = await db.scalar(update(scans).where(scans.c.source == source, or_(
            scans.c.lease_until.is_(None), scans.c.lease_until <= now,
        )).values(lease=lease, lease_until=now + SCAN_LEASE).returning(scans.c.lease))
    return won


async def release_scan(db, source, lease):
    async with db.begin():
        await db.execute(update(scans).where(scans.c.source == source, scans.c.lease == lease)
                         .values(lease=None, lease_until=None))


async def enqueue(db, source, template_id, *, audit=False):
    now = datetime.now(UTC)
    values = dict(generation=uuid4().hex, status="pending", attempt=0, delivery=uuid4().hex,
                  due_at=now, dispatch_after=now, lease=None, lease_until=None, error_code=None,
                  error_at=None, audit=audit, updated_at=now)
    return await db.scalar(insert(work).values(source=source, template_id=template_id, **values)
                           .on_conflict_do_update(index_elements=[work.c.source, work.c.template_id], set_=values)
                           .returning(work.c.generation))


async def commit_page(db, source, lease, stream, samples, position, *, dry_run=False):
    """Samples and their cursor are committed together, including ownership changes."""
    async with db.begin():
        scan = await db.scalar(select(scans.c.lease).where(
            scans.c.source == source, scans.c.lease_until > func.clock_timestamp(),
        ).with_for_update())
        if scan != lease:
            raise RuntimeError("Discovery lease expired")
        dirty = set()
        for record_id, written_at, digest, owners in samples:
            statement = insert(observations).values(source=source, stream=stream, record_id=record_id,
                                                     written_at=written_at, fingerprint=digest)
            if dry_run:
                observed = (await db.execute(select(observations.c.written_at, observations.c.fingerprint).where(
                    observations.c.source == source, observations.c.stream == stream,
                    observations.c.record_id == record_id,
                ))).one_or_none()
                changed = observed is None or (written_at >= observed.written_at and digest != observed.fingerprint)
            else:
                changed = await db.scalar(statement.on_conflict_do_update(
                    index_elements=[observations.c.source, observations.c.stream, observations.c.record_id],
                    set_=dict(written_at=written_at, fingerprint=digest),
                    where=(observations.c.written_at <= written_at) & (
                        (observations.c.fingerprint != digest) | (observations.c.written_at < written_at)),
                ).returning(observations.c.record_id))
            if changed:
                dirty.update(owners)
        if not dry_run:
            for template_id in sorted(dirty):
                await enqueue(db, source, template_id)
            await db.execute(insert(checkpoints).values(source=source, stream=stream, **position)
                             .on_conflict_do_update(index_elements=[checkpoints.c.source, checkpoints.c.stream], set_=position))
    return len(dirty)


def current(source, template_id):
    return (work.c.source == source) & (work.c.template_id == template_id)


async def claim_work(db, source, template_id, generation, delivery):
    async with db.begin():
        now = await db.scalar(select(func.clock_timestamp()))
        row = (await db.execute(select(work).where(current(source, template_id)).with_for_update())).mappings().one_or_none()
        if (not row or row["generation"] != generation or row["delivery"] != delivery
                or row["status"] in ("complete", "failed")):
            return None
        if row["due_at"] > now or (row["lease_until"] and row["lease_until"] > now):
            return None
        if row["attempt"] >= MAX_ATTEMPTS:
            await db.execute(update(work).where(current(source, template_id)).values(
                status="failed", error_code="attempt_limit_after_lease", error_at=now,
                updated_at=now, lease=None, lease_until=None,
            ))
            return None
        changes = dict(status="running", lease=uuid4().hex, lease_until=now + WORK_LEASE,
                       attempt=row["attempt"] + 1, updated_at=now)
        await db.execute(update(work).where(current(source, template_id)).values(**changes))
        return dict(row) | changes


async def fence(db, claim):
    return await db.scalar(select(work.c.lease).where(
        current(claim["source"], claim["template_id"]), work.c.generation == claim["generation"],
        work.c.lease == claim["lease"], work.c.lease_until > func.clock_timestamp(),
    ).with_for_update()) == claim["lease"]


async def finalize(db, claim, *, error=None, due=None):
    now = datetime.now(UTC)
    status = "complete" if error is None else "pending" if due else "failed"
    values = dict(status=status, lease=None, lease_until=None, error_code=error,
                  error_at=now if error else None, updated_at=now)
    if due:
        values.update(due_at=due, dispatch_after=now, delivery=uuid4().hex)
    await db.execute(update(work).where(current(claim["source"], claim["template_id"])).values(**values))
    await db.execute(delete(staged_images).where(
        staged_images.c.source == claim["source"], staged_images.c.template_id == claim["template_id"],
        staged_images.c.lease == claim["lease"],
    ))


async def set_links(db, source, template_id, entries):
    ownership = (links.c.source == source) & (links.c.template_id == template_id)
    previous = set((await db.execute(select(links.c.stream, links.c.record_id).where(ownership))).tuples().all())
    for stream, record_id in previous - entries:
        await db.execute(delete(links).where(ownership, links.c.stream == stream, links.c.record_id == record_id))
    if additions := entries - previous:
        await db.execute(insert(links).values([
            dict(source=source, template_id=template_id, stream=stream, record_id=record_id)
            for stream, record_id in sorted(additions)
        ]))
