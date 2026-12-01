"""Replace the local mock catalogue with a reviewed LYOR Life snapshot."""
import argparse
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.types.json import Jsonb
from sqlalchemy.engine import make_url

from app.db.fixtures import DEMO_PRODUCTS, PILOT_PRODUCTS
from app.integrations.odoo_ecommerce import website_rows
from app.integrations.odoo_preview import PUBLIC_MEDIA

MEDIA = PUBLIC_MEDIA / "odoo-ecommerce"
SOURCE = "https://lyor-life.odoo.com"


def projection(snapshot):
    templates = website_rows.validate_json(json.dumps(snapshot["items"]), strict=True)
    if (snapshot["source"] != SOURCE or not templates or snapshot["templates"] != len(templates)
            or len({row.id for row in templates}) != len(templates)
            or not all(row.active and row.x_studio_publish_to_ecommerce for row in templates)):
        raise ValueError("A nonempty reviewed selection of active, published LYOR templates is required.")
    listings = []
    for row in templates:
        rate = row.x_studio_rental_subscription_per_month
        paise = Decimal(str(rate)) * 100 if rate is not False else Decimal(0)
        currency = row.currency_id
        if (paise < 0 or paise > 2147483647 or paise != paise.to_integral_value()
                or (paise > 0 and (not isinstance(currency, tuple) or currency[1] != "INR"))):
            raise ValueError(f"Review the Odoo monthly rate and currency for template {row.id}.")
        variants = snapshot["variants"][str(row.id)]
        if sorted(item["id"] for item in variants) != sorted(row.product_variant_ids):
            raise ValueError(f"Variant IDs do not match template {row.id}.")
        images = []
        for attachment_id in row.x_studio_many2many_field_1kg_1k8gktio3:
            item = snapshot["images"][str(attachment_id)]
            name = item["file"]
            if not re.fullmatch(rf"{attachment_id}-[0-9a-f]{{16}}\.(?:jpg|png|webp)", name):
                raise ValueError("Invalid website image path.")
            if hashlib.sha256((MEDIA / name).read_bytes()).hexdigest() != item["sha256"]:
                raise ValueError("A staged website image has changed.")
            images.append("/images/odoo-ecommerce/" + name)
        description = row.x_studio_product_description or ""
        term = row.x_studio_rental_subscription
        if isinstance(term, (str, tuple)) and term:
            term_label = term[1] if isinstance(term, tuple) else term
            description = "\n\n".join(filter(None, [description, f"Rental term: {term_label}."]))
        category = "storage" if row.id == 1274 else (
            "appliances" if isinstance(row.categ_id, tuple) and row.categ_id[1].endswith("/ Appliances")
            else "uncategorized"
        )
        identifier = f"odoo-live-{row.id}"
        listings.append({
            "id": identifier, "sku": row.default_code or identifier, "slug": identifier,
            "name": row.x_studio_website_display_name or row.display_name, "category": category,
            "description": description, "dimensions": row.x_studio_product_dimension or "",
            "monthlyPaise": int(paise), "image": images[0] if images else "", "images": Jsonb(images),
            "variants": Jsonb([{"id": str(item["id"]), "name": item["display_name"], "monthlyDeltaPaise": 0}
                               for item in variants]),
        })
    return listings


UPSERT = """
INSERT INTO "Product" (id, sku, slug, name, category, description, dimensions, "monthlyPaise", image,
    images, variants, "companyId", cities, material, color, components, stock, "purchasePaise", active, published)
VALUES (%(id)s, %(sku)s, %(slug)s, %(name)s, %(category)s, %(description)s, %(dimensions)s, %(monthlyPaise)s,
    %(image)s, %(images)s, %(variants)s, 'lyor-demo', ARRAY['noida'], '', '', '[]'::jsonb, 0, 0, true, true)
ON CONFLICT (id) DO UPDATE SET sku = excluded.sku, name = excluded.name, category = excluded.category,
    description = excluded.description, dimensions = excluded.dimensions, "monthlyPaise" = excluded."monthlyPaise",
    image = excluded.image, images = excluded.images, variants = excluded.variants, active = true, published = true
WHERE "Product"."companyId" = 'lyor-demo' AND "Product".stock = 0 AND "Product".slug = excluded.slug
RETURNING id
"""

REFERENCES = """
SELECT "productId" FROM "Reservation"
UNION SELECT item->>'productId' FROM "Cart", jsonb_array_elements(lines) item
UNION SELECT item->>'productId' FROM "Quote", jsonb_array_elements(lines) item
UNION SELECT item->>'productId' FROM "OrderIntent", jsonb_array_elements(lines) item
"""


def replace(db, listings, backup: Path):
    seed = {row["id"]: row["sku"] for row in json.loads(DEMO_PRODUCTS.read_text(encoding="utf-8"))}
    seed.update({"pilot-" + row["sku"].lower(): row["sku"] for row in json.loads(PILOT_PRODUCTS.read_text(encoding="utf-8"))})
    db.execute('LOCK TABLE "Product" IN SHARE ROW EXCLUSIVE MODE')
    existing = db.execute('SELECT to_jsonb(p) FROM "Product" p ORDER BY id').fetchall()
    mock = set()
    old_live = set()
    for (row,) in existing:
        if row["companyId"] != "lyor-demo":
            continue
        identifier = row["id"]
        if identifier in seed and seed[identifier] == row["sku"]:
            mock.add(identifier)
        elif re.fullmatch(r"odoo-live-[1-9][0-9]*", identifier) and row["slug"] == identifier and row["stock"] == 0:
            old_live.add(identifier)
        elif row["active"] and row["published"]:
            raise ValueError("An unmanaged published listing is present. Review ownership before replacing the catalogue.")
    # Use exclusive creation so a later run cannot overwrite the original backup.
    with backup.open("x", encoding="utf-8") as file:
        json.dump([row for (row,) in existing], file, ensure_ascii=True, indent=2)
    references = {value for (value,) in db.execute(REFERENCES)}
    removed = sorted(mock - references)
    kept = sorted(mock & references)
    db.execute('DELETE FROM "Product" WHERE id = ANY(%s)', (removed,))
    hidden = sorted(set(kept) | (old_live - {row["id"] for row in listings}))
    db.execute('UPDATE "Product" SET active=false, published=false WHERE id = ANY(%s)', (hidden,))
    for listing in listings:
        if db.execute(UPSERT, listing).fetchone() is None:
            raise ValueError("An existing listing conflicts with the Odoo projection.")
    public_ids = {row[0] for row in db.execute(
        '''SELECT id FROM "Product" WHERE "companyId" = 'lyor-demo' AND active AND published'''
    )}
    if public_ids != {listing["id"] for listing in listings}:
        raise ValueError("The resulting public catalogue was not exactly the Odoo selection.")
    return {"imported": len(listings), "mockDeleted": len(removed), "mockArchivedForHistory": len(kept)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True)
    args = parser.parse_args()
    try:
        url = make_url(dotenv_values(args.env_file, interpolate=False)["DATABASE_URL"])
        if (url.host, url.port, url.database, url.username) != ("127.0.0.1", 5432, "lyor", "lyor"):
            raise ValueError("The target must be the approved local LYOR database.")
        listings = projection(json.loads(args.snapshot.read_text(encoding="utf-8")))
        with psycopg.connect(host=url.host, port=url.port, dbname=url.database, user=url.username,
                             password=url.password, connect_timeout=3, client_encoding="UTF8") as db:
            result = replace(db, listings, args.backup)
    except (ValueError, KeyError, OSError, psycopg.Error) as error:
        if isinstance(error, (ValueError, OSError)) and not isinstance(error, psycopg.Error):
            raise SystemExit(f"Local catalogue was not replaced: {error}") from None
        raise SystemExit("Local catalogue was not replaced. Check the snapshot and database constraints.") from None
    print(json.dumps(result))


if __name__ == "__main__":
    main()
