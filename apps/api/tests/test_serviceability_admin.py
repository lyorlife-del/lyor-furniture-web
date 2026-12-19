import asyncio
from datetime import UTC, datetime, timedelta
from os import getenv
from secrets import token_hex
from uuid import uuid4

import httpx
import pytest
from asgi_lifespan import LifespanManager
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.local import local_fixture_url
from app.db.serviceability import interests, slots
from app.main import create_app
from app.services.postal_import import activate_manifest, stage_reference
from test_serviceability import anyio_backend, manifest, settings


@pytest.mark.anyio
async def test_admin_revisions_approval_capacity_and_interest():
    url = getenv("LYOR_LOC05_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires a dedicated disposable LOC-05 database")
    config = settings(serviceability_admin_enabled=True, expansion_interest_enabled=True,
                      expansion_interest_secret="test-dedicated-interest-secret-32-characters").model_copy(
        update={"database_url": SecretStr(url)})
    engine = create_async_engine(local_fixture_url(config))
    app = create_app(config)
    admin = {"Authorization": "Bearer demo-admin"}
    staff = {"Authorization": "Bearer demo-catalog"}
    a = {"Authorization": "Bearer demo-customer-a"}
    b = {"Authorization": "Bearer demo-customer-b"}
    dashboard = "admin/serviceability"
    starts = datetime.now(UTC) + timedelta(days=1)
    try:
        async with AsyncSession(engine) as db, db.begin():
            demo = manifest()
            await stage_reference(db, demo, source_reviewed=False)
            await activate_manifest(db, demo, actor="test")
        async with LifespanManager(app), httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test/api/v1/") as client:
            assert (await client.get(dashboard)).status_code == 401
            assert (await client.get(dashboard, headers=staff)).status_code == 403
            assert (await client.put(dashboard + "/zones", headers=a, json={})).status_code == 403
            initial = (await client.get(dashboard, headers=admin, params={"pincode": "122002"})).json()
            zone_id = "lyor-demo:DEMO-001"
            zone = next(row for row in initial["zones"] if row["id"] == zone_id)
            prefix = dashboard + "/zones/"

            async def change(method, resource, revision, **fields):
                return await client.request(method, dashboard + "/" + resource, headers=admin,
                                            json={"expectedRevision": revision, "reason": "Synthetic test change", **fields})

            paused = await change("PATCH", "zones/" + zone_id, 1, cityId=zone["city_id"], name=zone["name"], status="paused", active=True)
            assert paused.status_code == 200, paused.text
            assert (await client.get("serviceability/pincode/122002")).json()["reasonCode"] == "zone_paused"
            stale = await client.patch(prefix + zone_id, headers=admin, json={
                "expectedRevision": 1, "reason": "Old revision", "cityId": zone["city_id"],
                "name": zone["name"], "status": "open", "active": True,
            })
            assert stale.status_code == 409
            mapping = initial["memberships"][0]
            values = dict(zoneId=zone_id, pincode="122002", active=False, effectiveFrom=mapping["effective_from"])
            removed = await change("PATCH", "memberships/" + mapping["id"], 2, **values)
            assert removed.status_code == 200, removed.text
            assert (await client.get("serviceability/pincode/122002")).json()["reasonCode"] == "mapping_inactive"
            wrong = await change("PUT", "memberships", 3, **{**values, "pincode": "400001", "active": True})
            assert wrong.json()["code"] == "pin_not_approved"
            values["active"] = True
            attempts = await asyncio.gather(*(change("PUT", "memberships", 3, **values) for _ in range(2)))
            assert sorted(response.status_code for response in attempts) == [200, 409], [r.text for r in attempts]
            overlap = await change("PUT", "memberships", 4, **values)
            assert overlap.json()["code"] == "membership_overlap"
            cross_company = await change("PATCH", "zones/other:DEMO-001", 4,
                                         cityId=zone["city_id"], name=zone["name"], status="open", active=True)
            assert cross_company.status_code == 404
            slot_values = dict(zoneId=zone_id, capacity=2, open=True, startsAt=starts.isoformat(), endsAt=(starts + timedelta(hours=2)).isoformat())
            made = await change("PUT", "slots", 4, **slot_values)
            assert made.status_code == 200, made.text
            slot_id = made.json()["id"]
            async with AsyncSession(engine) as db, db.begin():
                await db.execute(update(slots).where(slots.c.id == slot_id).values(reserved=1))
            reduction = await change("PATCH", "slots/" + slot_id, 5, **{**slot_values, "capacity": 0})
            assert reduction.json()["code"] == "capacity_committed"
            closed = await change("PATCH", "slots/" + slot_id, 5, **{**slot_values, "capacity": 1, "open": False})
            assert closed.status_code == 200, closed.text
            state = (await client.get(dashboard, headers=admin, params={"pincode": "122002"})).json()
            assert state["revision"] == 6 and state["slots"][0]["reserved"] == 1
            audit = next(row for row in state["recentChanges"] if row["detail"]["revision"] == 6)
            assert audit["actor"] == "system-admin" and audit["detail"]["before"]["capacity"] == 2
            assert audit["detail"]["after"]["capacity"] == 1 and audit["detail"]["reason"] == "Synthetic test change"

            token = token_hex(32)
            key = str(uuid4())
            payload = dict(pincode="400001", email="fictional@example.test", channel="email",
                           consent=True, consentVersion="coverage-email-v1", withdrawalCode=token)
            path = "serviceability/interests"

            async def signup(body=payload, request_key=key, owner=None):
                return await client.post(path, json=body, headers={"Idempotency-Key": request_key, **(owner or {})})

            assert (await signup({**payload, "consent": False})).status_code == 400
            assert (await signup({**payload, "pincode": "999999"})).status_code == 409
            assert (await signup({**payload, "pincode": "201304"})).status_code == 409
            first = await signup()
            duplicate = await signup({**payload, "email": "FICTIONAL@example.test", "withdrawalCode": token_hex(32)}, str(uuid4()))
            assert first.status_code == duplicate.status_code == 202
            assert first.json() == duplicate.json() == (await signup()).json() == {"received": True}
            # Reusing a guest key with altered contact still cannot create a row.
            assert (await signup({**payload, "email": "other@example.test", "withdrawalCode": token_hex(32)})).status_code == 202
            account_key = str(uuid4())
            owned = await signup({**payload, "email": "owner@example.test", "withdrawalCode": token_hex(32)}, account_key, a)
            assert owned.status_code == 202
            assert (await client.get(path + "/mine", headers=a)).json()[0]["requestKey"] == account_key
            assert (await client.get(path + "/mine", headers=b)).json() == []
            assert (await client.post(path + "/withdraw", json={"requestKey": account_key}, headers=b)).json() == {"received": True}
            assert (await client.get(path + "/mine", headers=a)).json()
            config.expansion_interest_enabled = False
            assert (await client.get(path + "/mine", headers=a)).json()
            assert (await client.post(path + "/withdraw", json={"requestKey": account_key}, headers=a)).status_code == 200
            for code in (token_hex(32), token, token):
                assert (await client.post(path + "/withdraw", json={"withdrawalCode": code})).json() == {"received": True}
            config.expansion_interest_enabled = True
            for _ in range(5):
                response = await signup()
            assert response.status_code == 429 and response.headers["Retry-After"]
            async with AsyncSession(engine) as db:
                stored = (await db.execute(select(interests))).mappings().all()
                assert len(stored) == 2 and all(row["email"] is None and row["withdrawn_at"] for row in stored)
                assert all(row["token_hash"] != token for row in stored)
    finally:
        await engine.dispose()
