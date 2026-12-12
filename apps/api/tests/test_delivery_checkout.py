import asyncio
from datetime import UTC, datetime, timedelta
from os import getenv
from uuid import uuid4

import httpx
import pytest
from asgi_lifespan import LifespanManager
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.v1.delivery import INDIA
from app.api.v1 import delivery
from app.db.local import local_fixture_url
from app.db.models import OrderIntent, OutboxEvent, Product, Reservation
from app.db.serviceability import delivery_events, holds, slots, zones
from app.main import create_app
from app.services.postal_import import activate_manifest, stage_reference
from app.services.serviceability import LocationError
from test_serviceability import anyio_backend, manifest, settings


@pytest.mark.anyio
async def test_delivery_requests_compete_replay_release_and_expire(monkeypatch):
    url = getenv("LYOR_LOC04_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires the dedicated disposable LOC-04 database")
    config = settings(delivery_checkout_enabled=True).model_copy(update={"database_url": SecretStr(url)})
    app = create_app(config)
    slot_id = str(uuid4())
    zone_id = "lyor-demo:DEMO-NOIDA"
    starts = datetime.now(UTC) + timedelta(days=1)
    day = starts.astimezone(INDIA).date().isoformat()
    customers = [{"Authorization": f"Bearer demo-customer-{who}"} for who in ("a", "b")]
    engine = create_async_engine(local_fixture_url(config))
    try:
        async with AsyncSession(engine) as db, db.begin():
            demo = manifest()
            await stage_reference(db, demo, source_reviewed=False)
            await activate_manifest(db, demo, actor="test")
            await db.execute(slots.insert().values(
                id=slot_id, company_id="lyor-demo", zone_id=zone_id, starts_at=starts,
                ends_at=starts + timedelta(hours=2), capacity=1, open=True, revision=1,
            ))
            stock = await db.scalar(select(Product.stock).where(Product.id == "mira-sofa"))
        async with LifespanManager(app), httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test/api/v1/") as client:
            query = {"from": day, "to": day, "pincode": "201304"}
            windows = await client.get("serviceability/slots", params=query)
            assert windows.status_code == 200 and windows.json()["items"][0]["id"] == slot_id
            assert (await client.get("serviceability/slots", params={**query, "pincode": "110024"})).json()["reasonCode"] == "no_slots"
            assert (await client.get("serviceability/slots", params={**query, "to": "2099-01-01"})).status_code == 400
            assert (await client.get("serviceability/slots", params={**query, "pincode": "400001"})).json()["items"] == []
            bodies, keys, cart_ids = [], [], []
            for customer in customers:
                saved = await client.put("location-preference", headers=customer, json={"pincode": "201304", "expectedRevision": 0})
                assert saved.status_code == 200, saved.text
                cart_id = str(uuid4())
                cart_ids.append(cart_id)
                cart = await client.put("cart", headers=customer, json={
                    "cartId": cart_id, "city": "noida", "revision": 0,
                    "lines": [{"productId": "mira-sofa", "variantId": "standard", "tenure": 12, "quantity": 1, "mode": "rent"}],
                })
                assert cart.status_code == 200, cart.text
                created = await client.post("delivery/quotes", headers=customer, json={"cartId": cart_id, "pincode": "201304", "slotId": slot_id})
                assert created.status_code == 201, created.text
                quote = created.json()
                keys.append(str(uuid4()))
                bodies.append({"quoteId": quote["id"], "signature": quote["signature"], "consent": True,
                               "slotId": slot_id, "address": {"name": "Fictional Customer", "phone": "9000000000",
                               "street": "Demo apartment, Demo Road", "pin": "201304", "city": "Noida", "state": "Uttar Pradesh", "country": "IN"}})

            async def send(index, body=None, key=None):
                return await client.post("delivery/requests", headers={**customers[index], "Idempotency-Key": key or keys[index]},
                                         json=body or bodies[index])

            assert (await send(1, body=bodies[0])).status_code == 404
            assert (await send(0, body={**bodies[0], "signature": "0" * 64})).json()["code"] == "quote_invalid"
            assert (await send(0, body={**bodies[0], "address": {**bodies[0]["address"], "pin": "122002"}})).json()["code"] == "delivery_changed"
            assert (await send(0, body={**bodies[0], "address": {**bodies[0]["address"], "state": "Haryana"}})).json()["code"] == "address_mismatch"
            with monkeypatch.context() as clock:
                clock.setattr(delivery, "legacy_time", lambda: (datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None))
                assert (await send(0)).json()["code"] == "quote_expired"
            async with AsyncSession(engine) as db, db.begin():
                await db.execute(update(slots).where(slots.c.id == slot_id).values(revision=2))
            assert (await send(0)).json()["code"] == "delivery_changed"
            async with AsyncSession(engine) as db, db.begin():
                await db.execute(update(slots).where(slots.c.id == slot_id).values(revision=1))
            async with AsyncSession(engine) as db, db.begin():
                await db.execute(update(zones).where(zones.c.id == zone_id).values(operational_status="paused"))
            assert (await send(0)).json()["code"] == "zone_paused"
            async with AsyncSession(engine) as db, db.begin():
                await db.execute(update(zones).where(zones.c.id == zone_id).values(operational_status="open"))
                assert await db.scalar(select(func.count()).select_from(holds)) == 0
                assert await db.scalar(select(Product.stock).where(Product.id == "mira-sofa")) == stock
            async def fail_receipt(*args):
                raise LocationError("test_rollback", "Simulated transaction failure.")

            with monkeypatch.context() as failure:
                failure.setattr(delivery, "receipt", fail_receipt)
                failed = await send(0)
                assert failed.status_code == 503
            async with AsyncSession(engine) as db:
                assert await db.scalar(select(slots.c.reserved)) == 0
                assert await db.scalar(select(func.count()).select_from(OrderIntent)) == 0
                assert await db.scalar(select(func.count()).select_from(delivery_events)) == 0
                assert await db.scalar(select(Product.stock).where(Product.id == "mira-sofa")) == stock
            results = await asyncio.gather(send(0), send(1))
            assert sorted(r.status_code for r in results) == [201, 409], [r.text for r in results]
            winner = next(index for index, result in enumerate(results) if result.status_code == 201)
            loser = 1 - winner
            accepted = results[winner].json()
            assert accepted["orderState"] == "pending" and accepted["paymentState"] == "not_collected"
            assert accepted["stockState"] == "held_demo" and accepted["addressState"] == "postal_match_only"
            history = await client.get("me/orders", headers=customers[winner])
            assert history.status_code == 200, history.text
            assert history.json()[0]["address"] == {
                key: bodies[winner]["address"][key] for key in ("name", "phone", "street", "pin")
            }
            detail = await client.get("me/orders/" + accepted["id"], headers=customers[winner])
            assert detail.status_code == 200 and detail.json()["paymentState"] == "not_collected"
            assert (await send(winner)).json()["id"] == accepted["id"]
            assert (await send(winner, body={**bodies[winner], "address": {**bodies[winner]["address"], "name": "Different Demo Name"}})).json()["code"] == "idempotency_conflict"
            assert (await client.get("serviceability/slots", params=query)).json()["items"] == []
            async with AsyncSession(engine) as db:
                assert await db.scalar(select(func.count()).select_from(OrderIntent)) == 1
                assert await db.scalar(select(func.count()).select_from(delivery_events)) == 1
                assert await db.scalar(select(func.count()).select_from(OutboxEvent)) == 0
                assert await db.scalar(select(Product.stock).where(Product.id == "mira-sofa")) == stock - 1
            cancel = "delivery/requests/" + accepted["id"] + "/cancel"
            assert (await client.post(cancel, headers=customers[loser])).status_code == 404
            cancelled = await asyncio.gather(*(client.post(cancel, headers=customers[winner]) for _ in range(2)))
            assert all(response.json()["orderState"] == "cancelled" for response in cancelled), [response.text for response in cancelled]
            async with AsyncSession(engine) as db, db.begin():
                assert await db.scalar(select(Product.stock).where(Product.id == "mira-sofa")) == stock
                await db.execute(update(Product).where(Product.id == "mira-sofa").values(stock=0))
            assert (await send(loser)).json()["code"] == "cart_unavailable"
            async with AsyncSession(engine) as db, db.begin():
                await db.execute(update(Product).where(Product.id == "mira-sofa").values(stock=stock))
            second = await send(loser)
            assert second.status_code == 201, second.text
            async with AsyncSession(engine) as db, db.begin():
                await db.execute(update(holds).where(holds.c.order_id == second.json()["id"]).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
            assert (await client.get("serviceability/slots", params=query)).json()["items"]
            assert (await send(loser)).json()["orderState"] == "expired"
            async with AsyncSession(engine) as db:
                assert await db.scalar(select(slots.c.reserved)) == 0
                assert await db.scalar(select(Product.stock).where(Product.id == "mira-sofa")) == stock
                assert await db.scalar(select(func.count()).select_from(Reservation)) == 0
                assert await db.scalar(select(func.count()).select_from(delivery_events)) == 4
    finally:
        await engine.dispose()
