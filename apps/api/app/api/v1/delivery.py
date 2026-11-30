"""Versioned, local-only delivery checkout and request receipts."""
import re
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Annotated, Literal
from uuid import RFC_4122, UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from app.core.security import Identity
from app.db.models import AuditLog, Cart, OrderIntent, Product, Quote, Reservation
from app.db.serviceability import delivery_context, delivery_events, holds, preferences, slots
from app.services.delivery_holds import expire_due_holds, release_hold
from app.services.serviceability import LocationError, check_pin, normalize_pin
from .common import AppSettings, DEMO_COMPANY, Db, IdempotencyKey, Owner, iso_time, legacy_time, record, sqlstate
from .contracts import AddressDto, CheckoutDto, Input, QuoteResponse, UUIDText
from .orders import order_by_key
from .pricing import price_lines, quote_payload, request_hash, sign, valid_signature, validate_demand
from .serviceability import PinCheckError

router = APIRouter(tags=["Delivery"])
POLICY = "demo-delivery-v1"
INDIA = timezone(timedelta(hours=5, minutes=30))
ERRORS = {status: {"model": PinCheckError} for status in (400, 409, 503)}
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def require_customer(owner: Owner) -> Identity:
    if owner.role != "customer":
        raise HTTPException(403, "Choose a demo customer to continue")
    return owner


Customer = Annotated[Identity, Depends(require_customer)]


class Window(BaseModel):
    id: str
    startsAt: str
    endsAt: str


class Windows(BaseModel):
    items: list[Window]
    reasonCode: str | None
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"
    demo: Literal[True] = True


class DeliveryQuoteInput(Input):
    cartId: UUIDText
    pincode: str
    slotId: UUIDText


class DeliveryContext(BaseModel):
    window: Window
    zoneId: str
    cityId: str
    configurationVersion: int
    preferenceRevision: int
    slotRevision: int
    city: str
    state: str
    country: Literal["IN"] = "IN"


class DeliveryQuote(QuoteResponse):
    delivery: DeliveryContext


class DeliveryAddress(AddressDto):
    city: Label
    state: Label
    country: Literal["IN"]


class DeliveryRequest(CheckoutDto):
    slotId: UUIDText
    address: DeliveryAddress


class Receipt(BaseModel):
    id: str
    orderState: str
    addressState: Literal["postal_match_only"] = "postal_match_only"
    paymentState: str
    stockState: str
    deliveryState: str
    holdExpiresAt: datetime
    window: Window
    demo: Literal[True] = True


def enabled(settings: AppSettings, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if (not settings.delivery_checkout_enabled or settings.serviceability_mode != "demo"
            or settings.serviceability_company_id != DEMO_COMPANY):
        raise LocationError("delivery_unavailable", "Delivery checkout is unavailable.")


def window(row) -> Window:
    return Window(id=row["id"], startsAt=iso_time(row["starts_at"]), endsAt=iso_time(row["ends_at"]))


@router.get("/serviceability/slots", response_model=Windows, operation_id="listDeliverySlots", responses=ERRORS)
async def list_slots(request: Request, response: Response, db: Db, settings: AppSettings, pincode: str,
                     start: Annotated[date, Query(alias="from")], end: Annotated[date, Query(alias="to")]):
    enabled(settings, response)
    if set(request.query_params) != {"pincode", "from", "to"} or len(request.query_params.multi_items()) != 3:
        raise LocationError("invalid_parameters", "Supply one PIN, start date and end date.", 400)
    today = datetime.now(INDIA).date()
    if (not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", request.query_params[key]) for key in ("from", "to"))
            or not today <= start <= end < today + timedelta(days=14)):
        raise LocationError("invalid_dates", "Choose dates within the next 14 days.", 400)
    pincode = normalize_pin(pincode)
    await expire_due_holds(db, DEMO_COMPANY)
    selection = await check_pin(db, pincode, settings, audit_manual=False)
    if not selection.deliverable or not selection.zone:
        return Windows(items=[], reasonCode=selection.reasonCode)
    day_end = datetime.combine(end, time.max, INDIA)
    rows = (await db.execute(select(slots).where(
        slots.c.company_id == DEMO_COMPANY, slots.c.zone_id == selection.zone.id,
        slots.c.open.is_(True), slots.c.capacity > slots.c.reserved,
        slots.c.starts_at >= datetime.combine(start, time.min, INDIA),
        slots.c.starts_at <= day_end, slots.c.starts_at > datetime.now(UTC),
    ).order_by(slots.c.starts_at, slots.c.id).limit(100))).mappings().all()
    return Windows(items=[window(row) for row in rows], reasonCode=None if rows else "no_slots")


async def validated_context(db: Db, settings: AppSettings, owner: str, pin: str, slot_id: str, *, lock: bool):
    selection = await check_pin(db, pin, settings, audit_manual=False, lock_area=lock)
    if not selection.deliverable or not selection.zone or not selection.geography:
        raise LocationError(selection.reasonCode, selection.message, 409)
    pref = (await db.execute(select(preferences).where(
        preferences.c.company_id == DEMO_COMPANY, preferences.c.subject == "owner:" + owner,
    ).with_for_update(read=True))).mappings().one_or_none()
    if pref is None or pref["pincode"] != selection.pincode:
        raise LocationError("pin_not_confirmed", "Confirm the delivery PIN under your signed-in account.", 409)
    statement = select(slots).where(slots.c.id == slot_id, slots.c.company_id == DEMO_COMPANY,
                                    slots.c.zone_id == selection.zone.id)
    if lock:
        statement = statement.with_for_update()
    row = (await db.execute(statement)).mappings().one_or_none()
    now = datetime.now(UTC)
    horizon = datetime.combine(now.astimezone(INDIA).date() + timedelta(days=14), time.min, INDIA)
    if row is None or not now < row["starts_at"] < horizon:
        raise LocationError("slot_expired", "Choose another delivery window.", 409)
    if not row["open"]:
        raise LocationError("slot_paused", "This delivery window is paused. Choose another window.", 409)
    if row["reserved"] >= row["capacity"]:
        raise LocationError("slot_full", "This delivery window is full. Choose another window.", 409)
    return DeliveryContext(window=window(row), zoneId=selection.zone.id, cityId=selection.zone.cityId,
                           configurationVersion=selection.configurationVersion,
                           preferenceRevision=pref["revision"], slotRevision=row["revision"],
                           city=selection.geography.city or selection.zone.city, state=selection.geography.state)


async def inventory(db: Db, items: list[dict], *, lock: bool):
    ids = {line["productId"] for line in items}
    scope = Product.company_id == DEMO_COMPANY
    parents = (await db.scalars(select(Product).where(scope, Product.id.in_(ids)))).all()
    ids.update(part["productId"] for product in parents for part in product.components)
    statement = select(Product).where(scope, Product.id.in_(ids)).order_by(Product.id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return {item.id: item for item in await db.scalars(statement)}


def priced(items, products, city):
    try:
        return price_lines(items, products, city)
    except HTTPException as exc:
        raise LocationError("cart_unavailable", exc.detail, 409) from None


@router.post("/delivery/quotes", status_code=201, response_model=DeliveryQuote, operation_id="createDeliveryQuote", responses=ERRORS)
async def create_delivery_quote(body: DeliveryQuoteInput, response: Response, db: Db, owner: Customer, settings: AppSettings):
    enabled(settings, response)
    await expire_due_holds(db, DEMO_COMPANY)
    async with db.begin():
        ctx = await validated_context(db, settings, owner.id, body.pincode, body.slotId, lock=False)
        cart = await db.get(Cart, body.cartId)
        if cart is None or cart.owner_id != owner.id:
            raise HTTPException(404, "Cart not found")
        lines, breakdown = priced(cart.lines, await inventory(db, cart.lines, lock=False), ctx.cityId)
        expiry = min(legacy_time(timedelta(minutes=15)), datetime.fromisoformat(ctx.window.startsAt).replace(tzinfo=None))
        quote = Quote(id=str(uuid4()), cart_id=cart.id, cart_revision=cart.revision, owner_id=owner.id,
                      city=ctx.cityId, pin=normalize_pin(body.pincode), lines=lines, breakdown=breakdown,
                      policy_version=POLICY, expires_at=expiry)
        payload = quote_payload(record(quote))
        context = ctx.model_dump()
        quote.signature = sign({**payload, "delivery": context}, settings.quote_secret.get_secret_value())
        db.add(quote)
        await db.flush()
        await db.execute(delivery_context.insert().values(quote_id=quote.id, slot_id=body.slotId, context=context))
        return {**record(quote), "delivery": context, "demo": True}


async def receipt(db: Db, order: OrderIntent) -> Receipt:
    row = (await db.execute(select(holds.c.expires_at, delivery_context.c.context).select_from(holds).join(
        delivery_context, delivery_context.c.quote_id == order.quote_id,
    ).where(holds.c.order_id == order.id))).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Delivery request not found")
    return Receipt(id=order.id, orderState=order.order_state, paymentState=order.payment_state,
                   stockState=order.stock_state, deliveryState=order.delivery_state,
                   holdExpiresAt=row["expires_at"], window=row["context"]["window"])


async def existing_request(db: Db, owner: str, key: str, digest: str):
    order = await order_by_key(db, owner, key)
    if order is None:
        return None
    if order.request_hash != digest:
        raise LocationError("idempotency_conflict", "This submission key was used for a different request.", 409)
    return await receipt(db, order)


async def allocate_request(db: Db, settings: AppSettings, owner: str, body: DeliveryRequest, key: str, digest: str):
    quote = await db.get(Quote, body.quoteId)
    if quote is None or quote.owner_id != owner or quote.policy_version != POLICY:
        raise HTTPException(404, "Delivery quote not found")
    context = await db.scalar(select(delivery_context.c.context).where(delivery_context.c.quote_id == quote.id))
    if context is None or body.signature != quote.signature or not valid_signature(
        {**quote_payload(record(quote)), "delivery": context}, body.signature, settings.quote_secret.get_secret_value(),
    ):
        raise LocationError("quote_invalid", "This quote could not be verified. Request a fresh quote.", 409)
    if body.address.pin != quote.pin or body.slotId != context["window"]["id"]:
        raise LocationError("delivery_changed", "The address PIN or delivery window changed. Request a fresh quote.", 409)
    if (body.address.city.casefold(), body.address.state.casefold()) != (context["city"].casefold(), context["state"].casefold()):
        raise LocationError("address_mismatch", "Use the city and state that match the delivery PIN.", 409)
    if quote.expires_at <= legacy_time():
        raise LocationError("quote_expired", "This quote expired. Request a fresh quote.", 409)
    ctx = await validated_context(db, settings, owner, quote.pin, body.slotId, lock=True)
    if ctx.model_dump() != context:
        raise LocationError("delivery_changed", "Delivery information changed. Request a fresh quote.", 409)
    cart = await db.get(Cart, quote.cart_id, with_for_update=True)
    if cart is None or cart.owner_id != owner or cart.revision != quote.cart_revision:
        raise LocationError("cart_changed", "Your cart changed. Request a fresh quote.", 409)
    products = await inventory(db, cart.lines, lock=True)
    lines, breakdown = priced(cart.lines, products, quote.city)
    if lines != quote.lines or breakdown != quote.breakdown:
        raise LocationError("pricing_changed", "Pricing changed. Request and review a fresh quote.", 409)
    if quote.expires_at <= legacy_time():
        raise LocationError("quote_expired", "This quote expired. Request a fresh quote.", 409)
    now = datetime.now(UTC)
    changed = await db.scalar(update(slots).where(
        slots.c.id == body.slotId, slots.c.open.is_(True), slots.c.starts_at > now, slots.c.reserved < slots.c.capacity,
    ).values(reserved=slots.c.reserved + 1).returning(slots.c.id))
    if changed is None:
        raise LocationError("slot_unavailable", "The delivery window is no longer available.", 409)
    order = OrderIntent(owner_id=owner, idempotency_key=key, request_hash=digest, quote_id=quote.id,
                        city=quote.city, address=body.address.model_dump(), lines=lines, breakdown=breakdown,
                        payment_state="not_collected", stock_state="held_demo", delivery_state="demo_hold_pending")
    db.add(order)
    await db.flush()
    for product_id, quantity in sorted(validate_demand(cart.lines, products, quote.city).items()):
        products[product_id].stock -= quantity
        db.add(Reservation(order_id=order.id, product_id=product_id, quantity=quantity))
    expires = min(now + timedelta(minutes=15), datetime.fromisoformat(ctx.window.startsAt))
    await db.execute(holds.insert().values(order_id=order.id, slot_id=body.slotId, expires_at=expires, state="held"))
    event = "delivery.request.accepted.v1"
    await db.execute(delivery_events.insert().values(order_id=order.id, event_type=event))
    db.add(AuditLog(actor_id=owner, action=event, entity_id=order.id, detail={"demo": True, "slotId": body.slotId}))
    return await receipt(db, order)


@router.post("/delivery/requests", status_code=201, response_model=Receipt, operation_id="submitDeliveryRequest", responses=ERRORS)
async def submit_request(body: DeliveryRequest, response: Response, db: Db, owner: Customer, settings: AppSettings,
                         idempotency_key: IdempotencyKey = None):
    enabled(settings, response)
    try:
        token = UUID(idempotency_key or "")
        if token.variant != RFC_4122 or len(idempotency_key or "") != 36:
            raise ValueError
    except ValueError:
        raise LocationError("invalid_key", "A UUID Idempotency-Key is required.", 400) from None
    if not body.consent or len(body.address.name.strip()) < 2 or len(body.address.street.strip()) < 8:
        raise LocationError("invalid_address", "Enter a complete demo address and accept the demo terms.", 400)
    key = str(token)
    digest = request_hash(body.model_dump())
    await expire_due_holds(db, DEMO_COMPANY)
    for attempt in range(3):
        try:
            async with db.begin():
                await db.connection(execution_options={"isolation_level": "SERIALIZABLE"})
                prior = await existing_request(db, owner.id, key, digest)
                return prior or await allocate_request(db, settings, owner.id, body, key, digest)
        except DBAPIError as exc:
            state = sqlstate(exc)
            if state not in {"23505", "40001", "40P01"}:
                raise
            if state == "23505" or attempt == 2:
                async with db.begin():
                    prior = await existing_request(db, owner.id, key, digest)
                    if prior:
                        return prior
                raise LocationError("request_conflict", "The request, cart or delivery window changed. Review your quote.", 409) from None


async def customer_request(db: Db, order_id: str, owner: str):
    order = await db.scalar(select(OrderIntent).join(holds, holds.c.order_id == OrderIntent.id).where(
        OrderIntent.id == order_id, OrderIntent.owner_id == owner, OrderIntent.company_id == DEMO_COMPANY,
    ))
    if order is None:
        raise HTTPException(404, "Delivery request not found")
    return order


@router.get("/delivery/requests/{order_id}", response_model=Receipt, operation_id="getDeliveryRequest", responses=ERRORS)
async def get_request(order_id: UUIDText, response: Response, db: Db, owner: Customer, settings: AppSettings):
    enabled(settings, response)
    await expire_due_holds(db, DEMO_COMPANY)
    return await receipt(db, await customer_request(db, order_id, owner.id))


@router.post("/delivery/requests/{order_id}/cancel", response_model=Receipt, operation_id="cancelDeliveryRequest", responses=ERRORS)
async def cancel_request(order_id: UUIDText, response: Response, db: Db, owner: Customer, settings: AppSettings):
    enabled(settings, response)
    await expire_due_holds(db, DEMO_COMPANY)
    async with db.begin():
        order = await customer_request(db, order_id, owner.id)
        slot_id = await db.scalar(select(holds.c.slot_id).where(holds.c.order_id == order_id))
        await release_hold(db, slot_id, order_id, "cancelled", owner.id)
        await db.refresh(order)
        return await receipt(db, order)
