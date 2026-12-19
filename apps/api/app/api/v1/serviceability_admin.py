"""Company-scoped serviceability administration under the configuration lock."""
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Response
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.db.models import AuditLog
from app.db.serviceability import cities, configuration, memberships, postal_areas, postal_codes, slots, zones
from app.services.serviceability import LocationError, PinCheckResponse, check_pin, current_reference, normalize_pin
from .common import Admin, AppSettings, Db
from .contracts import Input, UUIDText
from .serviceability import PinCheckError

router = APIRouter(prefix="/admin/serviceability", tags=["Delivery administration"])
ERRORS = {status: {"model": PinCheckError} for status in (400, 404, 409, 503)}
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Timestamp = Annotated[AwareDatetime, Field(strict=False)]
Status = Literal["open", "paused", "closed"]


class Change(Input):
    expectedRevision: int = Field(ge=1, lt=2147483647)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=240)]


class ZoneChange(Change):
    cityId: Label
    name: Label
    active: bool
    status: Status


class MembershipChange(Change):
    zoneId: Label
    pincode: str
    active: bool
    effectiveFrom: Timestamp
    effectiveUntil: Timestamp | None = None


class SlotChange(Change):
    zoneId: Label
    startsAt: Timestamp
    endsAt: Timestamp
    capacity: int = Field(ge=0, le=1000)
    open: bool


class AdminDeliveryCity(BaseModel):
    id: str
    name: str
    coverage_scope: str


class Zone(BaseModel):
    id: str
    city_id: str
    name: str
    active: bool
    operational_status: Status


class Membership(BaseModel):
    id: str
    zone_id: str
    pincode: str
    active: bool
    effective_from: datetime
    effective_until: datetime | None


class Capacity(BaseModel):
    id: str
    zone_id: str
    starts_at: datetime
    ends_at: datetime
    capacity: int
    reserved: int
    open: bool


class ChangeLog(BaseModel):
    id: str
    actor: str
    action: str
    timestamp: datetime
    detail: dict


class Dashboard(BaseModel):
    revision: int
    synthetic: bool
    reference: str
    cities: list[AdminDeliveryCity]
    zones: list[Zone]
    memberships: list[Membership]
    slots: list[Capacity]
    recentChanges: list[ChangeLog]
    decision: PinCheckResponse | None


class Revision(BaseModel):
    revision: int
    id: str


def enabled(settings: AppSettings, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not settings.serviceability_admin_enabled:
        raise LocationError("admin_unavailable", "Serviceability administration is disabled.")


async def owned_row(db: Db, table, company: str, item_id: str, *, lock: bool = False):
    query = select(table).where(table.c.company_id == company, table.c.id == item_id)
    if lock:
        query = query.with_for_update()
    row = (await db.execute(query)).mappings().one_or_none()
    if row is None:
        raise LocationError("configuration_not_found", "This configuration record was not found.", 404)
    return row


async def lock_configuration(db: Db, settings: AppSettings, body: Change):
    config, source = await current_reference(db, settings, write=True)
    if config["revision"] != body.expectedRevision:
        raise LocationError("configuration_changed", "Delivery settings changed. Refresh before saving again.", 409)
    return config, source


async def record_change(db: Db, body: Change, config, admin: Admin, kind: str, item_id: str, before, after):
    now = datetime.now(UTC)
    revision = config["revision"] + 1
    await db.execute(update(configuration).where(configuration.c.company_id == config["company_id"]).values(
        revision=revision, updated_at=now, updated_by=admin.id,
    ))

    def serializable(row):
        return {key: value.isoformat() if isinstance(value, datetime) else value for key, value in row.items()} if row else None

    db.add(AuditLog(actor_id=admin.id, action="serviceability." + kind, entity_id=config["company_id"], detail={
        "itemId": item_id, "reason": body.reason, "previousRevision": config["revision"], "revision": revision,
        "before": serializable(before), "after": serializable(after),
    }))
    return Revision(revision=revision, id=item_id)


@router.get("", operation_id="readServiceabilityAdmin", response_model=Dashboard, responses=ERRORS)
async def dashboard(response: Response, db: Db, admin: Admin, settings: AppSettings, pincode: str | None = None):
    enabled(settings, response)
    config, source = await current_reference(db, settings)
    company = config["company_id"]
    pin = normalize_pin(pincode) if pincode is not None else None
    recent = (await db.scalars(select(AuditLog).where(
        AuditLog.entity_id == company, AuditLog.action.startswith("serviceability."),
    ).order_by(AuditLog.created_at.desc(), AuditLog.id).limit(30))).all()
    mappings = [] if pin is None else (await db.execute(select(memberships).where(
        memberships.c.company_id == company, memberships.c.reference_id == source["id"], memberships.c.pincode == pin,
    ).order_by(memberships.c.active.desc(), memberships.c.effective_from.desc()).limit(50))).mappings().all()
    return {
        "revision": config["revision"], "synthetic": source["synthetic"], "reference": source["id"],
        "cities": (await db.execute(select(cities).where(
            cities.c.company_id == company, cities.c.active.is_(True),
        ).order_by(cities.c.name))).mappings().all(),
        "zones": (await db.execute(select(zones).where(zones.c.company_id == company).order_by(zones.c.name))).mappings().all(),
        "memberships": mappings,
        "slots": (await db.execute(select(slots).where(
            slots.c.company_id == company, slots.c.ends_at > datetime.now(UTC),
        ).order_by(slots.c.starts_at).limit(100))).mappings().all(),
        "recentChanges": [ChangeLog(id=row.id, actor=row.actor_id, action=row.action,
                                    timestamp=row.created_at.replace(tzinfo=UTC), detail=row.detail) for row in recent],
        "decision": await check_pin(db, pin, settings, audit_manual=False) if pin else None,
    }


@router.put("/zones", operation_id="createServiceabilityZone", response_model=Revision, responses=ERRORS)
@router.patch("/zones/{zone_id}", operation_id="updateServiceabilityZone", response_model=Revision, responses=ERRORS)
async def save_zone(body: ZoneChange, response: Response, db: Db, admin: Admin, settings: AppSettings, zone_id: str | None = None):
    enabled(settings, response)
    async with db.begin():
        config, _ = await lock_configuration(db, settings, body)
        company = config["company_id"]
        city = await owned_row(db, cities, company, body.cityId)
        before = await owned_row(db, zones, company, zone_id) if zone_id else None
        if not city["active"] or (before is not None and before["city_id"] != city["id"]):
            raise LocationError("city_unavailable", "Choose an active approved city. A zone cannot move between cities.", 409)
        item_id = zone_id or f"{company}:{uuid4()}"
        fields = dict(city_id=city["id"], name=body.name, active=body.active, operational_status=body.status,
                      updated_at=datetime.now(UTC))
        statement = update(zones).where(zones.c.id == item_id).values(**fields) if before else insert(zones).values(
            id=item_id, company_id=company, **fields,
        )
        after = (await db.execute(statement.returning(zones))).mappings().one()
        return await record_change(db, body, config, admin, "zone_saved", item_id, before, after)


@router.put("/memberships", operation_id="createServiceabilityMembership", response_model=Revision, responses=ERRORS)
@router.patch("/memberships/{membership_id}", operation_id="updateServiceabilityMembership", response_model=Revision, responses=ERRORS)
async def save_membership(body: MembershipChange, response: Response, db: Db, admin: Admin, settings: AppSettings,
                          membership_id: UUIDText | None = None):
    enabled(settings, response)
    pin = normalize_pin(body.pincode)
    if body.effectiveUntil is not None and body.effectiveUntil <= body.effectiveFrom:
        raise LocationError("invalid_dates", "The end date must follow the start date.", 400)
    async with db.begin():
        config, source = await lock_configuration(db, settings, body)
        company = config["company_id"]
        zone = await owned_row(db, zones, company, body.zoneId)
        city = await owned_row(db, cities, company, zone["city_id"])
        before = await owned_row(db, memberships, company, membership_id) if membership_id else None
        if before is not None and (before["pincode"], before["zone_id"], before["reference_id"]) != (pin, zone["id"], source["id"]):
            raise LocationError("membership_changed", "Deactivate the old mapping and create a new mapping.", 409)
        if body.active:
            scopes = (await db.scalars(select(postal_areas.c.coverage_scope).join(
                postal_codes, (postal_codes.c.reference_id == postal_areas.c.reference_id) & (postal_codes.c.pincode == postal_areas.c.pincode),
            ).where(postal_areas.c.reference_id == source["id"], postal_areas.c.pincode == pin, postal_codes.c.active.is_(True)))).all()
            if (not city["active"] or set(scopes) != {city["coverage_scope"]}
                    or (city["coverage_scope"] == "demo-noida" and not source["synthetic"])
                    or city["coverage_scope"] not in {"delhi-nct", "gurugram-city", "demo-noida"}):
                raise LocationError("pin_not_approved", "The reviewed postal source does not approve this PIN for the zone.", 409)
            overlap = select(memberships.c.id).where(
                memberships.c.company_id == company, memberships.c.reference_id == source["id"],
                memberships.c.pincode == pin, memberships.c.active.is_(True),
                or_(memberships.c.effective_until.is_(None), memberships.c.effective_until > body.effectiveFrom),
            )
            if body.effectiveUntil is not None:
                overlap = overlap.where(memberships.c.effective_from < body.effectiveUntil)
            if membership_id:
                overlap = overlap.where(memberships.c.id != membership_id)
            if await db.scalar(overlap.limit(1)):
                raise LocationError("membership_overlap", "An active mapping overlaps that date range.", 409)
        elif before is None:
            raise LocationError("membership_inactive", "New mappings must be active.", 400)
        item_id = membership_id or str(uuid4())
        fields = dict(active=body.active, effective_from=body.effectiveFrom, effective_until=body.effectiveUntil)
        statement = update(memberships).where(memberships.c.id == item_id).values(**fields) if before else insert(memberships).values(
            id=item_id, company_id=company, zone_id=zone["id"], reference_id=source["id"], pincode=pin, **fields,
        )
        after = (await db.execute(statement.returning(memberships))).mappings().one()
        return await record_change(db, body, config, admin, "membership_saved", item_id, before, after)


@router.put("/slots", operation_id="createServiceabilitySlot", response_model=Revision, responses=ERRORS)
@router.patch("/slots/{slot_id}", operation_id="updateServiceabilitySlot", response_model=Revision, responses=ERRORS)
async def save_slot(body: SlotChange, response: Response, db: Db, admin: Admin, settings: AppSettings, slot_id: UUIDText | None = None):
    enabled(settings, response)
    if body.endsAt <= body.startsAt:
        raise LocationError("invalid_dates", "The window must end after it starts.", 400)
    async with db.begin():
        config, _ = await lock_configuration(db, settings, body)
        company = config["company_id"]
        zone = await owned_row(db, zones, company, body.zoneId)
        before = await owned_row(db, slots, company, slot_id, lock=True) if slot_id else None
        if before is not None:
            if (zone["id"], body.startsAt, body.endsAt) != (before["zone_id"], before["starts_at"], before["ends_at"]):
                raise LocationError("window_changed", "Close the old window and create a new window to change its times.", 409)
            if body.capacity < before["reserved"]:
                raise LocationError("capacity_committed", "Capacity cannot be lower than the current holds.", 409)
        elif body.startsAt <= datetime.now(UTC):
            raise LocationError("window_started", "Choose a future delivery window.", 400)
        if body.open and not zone["active"]:
            raise LocationError("zone_disabled", "Enable this zone before opening a window.", 409)
        clash = select(slots.c.id).where(slots.c.company_id == company, slots.c.zone_id == zone["id"])
        if slot_id:
            clash = clash.where(slots.c.id != slot_id)
        exact = (slots.c.starts_at == body.startsAt) & (slots.c.ends_at == body.endsAt)
        overlap = slots.c.open.is_(True) & (slots.c.starts_at < body.endsAt) & (slots.c.ends_at > body.startsAt)
        if await db.scalar(clash.where(or_(exact, overlap) if body.open else exact).limit(1)):
            raise LocationError("window_overlap", "Another delivery window uses that time. Edit the existing window.", 409)
        item_id = slot_id or str(uuid4())
        fields = dict(capacity=body.capacity, open=body.open, revision=before["revision"] + 1 if before else 1)
        statement = update(slots).where(slots.c.id == item_id).values(**fields) if before else insert(slots).values(
            id=item_id, company_id=company, zone_id=zone["id"], starts_at=body.startsAt, ends_at=body.endsAt, **fields,
        )
        after = (await db.execute(statement.returning(slots))).mappings().one()
        return await record_change(db, body, config, admin, "slot_saved", item_id, before, after)
