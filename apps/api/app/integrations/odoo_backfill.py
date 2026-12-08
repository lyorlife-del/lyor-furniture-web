"""Preview and apply the verified Odoo catalogue to the existing local DB."""
import argparse
import asyncio
import json
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import Settings
from app.db.fixtures import DEMO_PRODUCTS, PILOT_PRODUCTS
from app.db.local import local_fixture_url
from app.db.models import Product
from app.integrations.odoo_events import (
    ORIGIN, EventConflict, ProductEvent, apply_event, cached_images, lock_template, web_category,
)


def prepared(snapshot):
    if snapshot["source"] != ORIGIN or not snapshot["items"] or len(snapshot["items"]) != snapshot["templates"]:
        raise ValueError("A complete LYOR Life snapshot is required.")
    result = []
    for row in snapshot["items"]:
        template_id = row["id"]
        currency = row["currency_id"]
        events = dict(
            _action="Send Product to LYOR Website", _model="product.template", _id=template_id, id=template_id,
            currency=currency[1] if isinstance(currency, list) else None,
        )
        for field in ProductEvent.model_fields:
            if field in row and field not in events:
                events[field] = row[field]
        # Some Odoo servers encode an unset Studio numeric field as false.
        for field in ("x_studio_rental_subscription_per_month", "x_studio_security_deposit"):
            if events.get(field) is False:
                events[field] = 0
        term = events.get("x_studio_rental_subscription")
        if isinstance(term, list):
            events["x_studio_rental_subscription"] = term[1]
        image_map = {}
        images = []
        for image_id in row["x_studio_many2many_field_1kg_1k8gktio3"]:
            image = snapshot["images"][str(image_id)]
            image_map[str(image_id)] = image
            file = image["file"]
            mime = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[Path(file).suffix]
            images.append(dict(id=image_id, name=file, mimetype=mime, src=f"{ORIGIN}/web/image/ir.attachment/{image_id}/datas"))
        events["website_images"] = images
        event = ProductEvent.model_validate(events)
        if cached_images(event, image_map)[1]:
            raise ValueError(f"One or more images for template {template_id} failed verification.")
        category = web_category(row.get("x_studio_web_category"), template_id=template_id, categ_id=row["categ_id"])
        result.append((event, dict(category=category, variants=snapshot["variants"][str(template_id)],
                                   image_map=image_map, taxes=snapshot.get("taxDetails", []))))
    if len({event.id for event, _ in result}) != len(result):
        raise ValueError("The source snapshot contains duplicate templates.")
    return sorted(result, key=lambda row: row[0].id)


async def run(settings, rows, backup):
    engine = create_async_engine(local_fixture_url(settings), connect_args={"client_encoding": "UTF8"})
    fixtures = {row["id"]: row["sku"] for row in json.loads(DEMO_PRODUCTS.read_text(encoding="utf8"))}
    fixtures.update({"pilot-" + row["sku"].lower(): row["sku"] for row in json.loads(PILOT_PRODUCTS.read_text(encoding="utf8"))})
    try:
        async with AsyncSession(engine) as db, db.begin():
            if backup:
                for event, _ in rows:
                    await lock_template(db, event.id)
                await db.execute(text('LOCK TABLE "Product" IN SHARE ROW EXCLUSIVE MODE'))
            existing = (await db.execute(text('SELECT to_jsonb(p) FROM "Product" p ORDER BY id'))).scalars().all()
            known = {item["id"]: item for item in existing if item["companyId"] == "lyor-demo"}
            mock = [key for key, row in known.items() if fixtures.get(key) == row["sku"] and (row["active"] or row["published"])]
            print(json.dumps({
                "preview": [{"template": event.id, "published": event.published, "active": event.x_studio_active,
                             "existing": event.product_id in known} for event, _ in rows],
                "mockToDeactivate": len(mock),
                "managedMissingFromSnapshot": sorted(key for key, item in known.items()
                    if key.startswith("odoo-live-") and item["published"] and key not in {event.product_id for event, _ in rows}),
            }))
            if not backup:
                return
            with backup.open("x", encoding="utf8") as file:
                versions = (await db.execute(text("SELECT to_jsonb(v) FROM odoo_catalogue_versions v"))).scalars().all()
                json.dump({"products": existing, "odooVersions": versions}, file, ensure_ascii=True, indent=2)
            counts = {"imported": 0, "updated": 0, "skipped": 0, "deactivated": 0, "hiddenOdoo": 0}
            missing = {}
            for event, options in rows:
                if not event.published and event.product_id not in known:
                    counts["skipped"] += 1
                    continue
                outcome, gaps = await apply_event(db, event, **options)
                counts[outcome] += 1
                if gaps:
                    missing[str(event.id)] = gaps
                if not event.published and outcome != "skipped":
                    counts["hiddenOdoo"] += 1
            if mock:
                result = await db.execute(update(Product).where(Product.id.in_(mock), Product.company_id == "lyor-demo").values(
                    active=False, published=False,
                ))
                counts["deactivated"] = result.rowcount
        print(json.dumps({"applied": counts, "missing": missing, "backup": str(backup)}))
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    if args.apply != bool(args.backup):
        parser.error("Apply requires a new backup path.")
    config = dotenv_values(args.env_file, interpolate=False)
    try:
        settings = Settings(database_url=config["DATABASE_URL"].split("?", 1)[0], demo_mode=True,
                            quote_secret=config.get("QUOTE_SECRET") or "catalogue-backfill-local-verification")
        rows = prepared(json.loads(args.snapshot.read_text(encoding="utf8")))
        asyncio.run(run(settings, rows, args.backup), loop_factory=asyncio.SelectorEventLoop)
    except (ValueError, KeyError, OSError, EventConflict) as err:
        raise SystemExit("Odoo backfill failed: " + str(err)) from None


if __name__ == "__main__":
    main()
