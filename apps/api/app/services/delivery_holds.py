"""Release synthetic stock and capacity using the same database transaction."""
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, OrderIntent, Product, Reservation
from app.db.serviceability import delivery_events, holds, slots


async def release_hold(db: AsyncSession, slot_id: str, order_id: str, reason: str, actor: str) -> bool:
    # Slot before hold/order before products, matching allocation order.
    await db.scalar(select(slots.c.id).where(slots.c.id == slot_id).with_for_update())
    condition = [holds.c.order_id == order_id, holds.c.slot_id == slot_id, holds.c.state == "held"]
    if reason == "expired":
        condition.append(holds.c.expires_at <= datetime.now(UTC))
    changed = await db.scalar(update(holds).where(*condition).values(state=reason).returning(holds.c.order_id))
    if changed is None:
        return False
    order = await db.get(OrderIntent, order_id, with_for_update=True)
    reservations = (await db.scalars(select(Reservation).where(
        Reservation.order_id == order_id,
    ).order_by(Reservation.product_id))).all()
    for item in reservations:
        await db.execute(update(Product).where(Product.id == item.product_id).values(stock=Product.stock + item.quantity))
        await db.delete(item)
    await db.execute(update(slots).where(slots.c.id == slot_id).values(reserved=slots.c.reserved - 1))
    order.order_state = reason
    order.stock_state = "released"
    order.delivery_state = "demo_hold_" + reason
    event_type = "delivery.request." + reason + ".v1"
    await db.execute(delivery_events.insert().values(order_id=order_id, event_type=event_type))
    db.add(AuditLog(actor_id=actor, action=event_type, entity_id=order_id, detail={"demo": True}))
    await db.flush()
    return True


async def expire_due_holds(db: AsyncSession, company: str) -> int:
    # Separate commits keep cleanup durable even if the next quote or request fails.
    async with db.begin():
        due = (await db.execute(select(holds.c.slot_id, holds.c.order_id).join(
            slots, slots.c.id == holds.c.slot_id,
        ).where(slots.c.company_id == company, holds.c.state == "held",
                holds.c.expires_at <= datetime.now(UTC)).order_by(holds.c.expires_at).limit(25))).all()
    released = 0
    for row in due:
        async with db.begin():
            released += await release_hold(db, row.slot_id, row.order_id, "expired", "delivery-expiry")
    return released


async def sweep_local_holds():
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.api.v1.common import DEMO_COMPANY
    from app.core.config import load_settings
    from app.db.local import local_fixture_url

    engine = create_async_engine(local_fixture_url(load_settings()))
    try:
        released = 0
        async with AsyncSession(engine) as db:
            while count := await expire_due_holds(db, DEMO_COMPANY):
                released += count
        print(f"Expired {released} local demo delivery holds.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    import asyncio

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(sweep_local_holds())
