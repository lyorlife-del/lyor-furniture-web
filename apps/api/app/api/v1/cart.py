import re

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app.core.security import require_identity
from app.db.models import Cart, Product

from .common import DEMO_COMPANY, VALIDATION, AppSettings, Authorization, Db, legacy_time, record, sqlstate
from .contracts import CartDto, CartResponse, SavedCartResponse

router = APIRouter(prefix="/cart", tags=["Cart"])
CART_REFERENCE = re.compile(r"[0-9a-f-]{36}", re.IGNORECASE | re.ASCII)
CART_CONFLICT = "Cart changed in another tab. Refresh and try again."


def is_odoo_rental(line: dict) -> bool:
    return line["mode"] == "rent" and line["productId"].startswith("odoo-live-")


def validate_odoo_rental(line: dict, product: Product | None, city: str) -> None:
    from .pricing import listing_available

    if not listing_available(product, city):
        raise HTTPException(409, "A rental listing is no longer available in this city")
    if not any(option["id"] == line["variantId"] for option in product.variants):
        raise HTTPException(400, "Choose a valid product variant")


async def find_cart(db: Db, cart_id: str, settings: AppSettings, token: str | None) -> Cart:
    if not CART_REFERENCE.fullmatch(cart_id):
        raise HTTPException(400, "Invalid cart reference")
    cart = await db.get(Cart, cart_id)
    if cart is None or (cart.owner_id and (not token or cart.owner_id != require_identity(settings, token).id)):
        raise HTTPException(404, "Cart not found")
    return cart


async def with_products(db: Db, cart: Cart) -> dict:
    ids = {line["productId"] for line in cart.lines} if isinstance(cart.lines, list) else set()
    summaries = []
    if ids:
        rows = await db.scalars(select(Product).where(Product.id.in_(ids), Product.company_id == DEMO_COMPANY))
        for row in rows:
            live = row.id.startswith("odoo-live-")
            eligible = row.active and row.published and cart.city in (row.cities or [])
            if live or eligible:
                item = dict(id=row.id, slug=row.slug, name=row.name, image=row.image,
                            monthlyPaise=row.monthly_paise, purchasePaise=row.purchase_paise)
                if live:
                    lines = [line for line in cart.lines if line["productId"] == row.id]
                    demand = sum(line["quantity"] for line in lines if not is_odoo_rental(line))
                    variant_ids = {variant["id"] for variant in row.variants}
                    item["available"] = eligible and row.stock >= demand and all(
                        line["variantId"] in variant_ids and (line["mode"] != "buy" or row.purchase_paise > 0)
                        for line in lines
                    )
                summaries.append(item)
    return {**record(cart), "products": summaries}


@router.get("/{id}", operation_id="getCart", response_model=CartResponse, response_model_exclude_unset=True)
async def get_cart(id: str, db: Db, settings: AppSettings, authorization: Authorization = None):
    cart = await find_cart(db, id, settings, authorization)
    return await with_products(db, cart)


@router.put("", operation_id="saveCart", response_model=SavedCartResponse, responses=VALIDATION, response_model_exclude_unset=True)
async def save_cart(body: CartDto, db: Db, settings: AppSettings, authorization: Authorization = None):
    owner = require_identity(settings, authorization).id if authorization else None
    lines = [line.model_dump() for line in body.lines]
    if settings.environment == "staging" and any(not is_odoo_rental(line) for line in lines):
        raise HTTPException(400, "Only Odoo rentals can be added to the staging cart")
    if len({(line.productId, line.mode) for line in body.lines}) != len(lines):
        raise HTTPException(400, "Merge duplicate cart lines")
    try:
        async with db.begin():
            cart = await db.get(Cart, body.cartId, with_for_update=True)
            if cart is None:
                if body.revision != 0:
                    raise HTTPException(409, "Refresh this cart before saving")
                cart = Cart(id=body.cartId, owner_id=owner, revision=0)
                db.add(cart)
            else:
                if cart.owner_id and cart.owner_id != owner:
                    raise HTTPException(404, "Cart not found")
                if cart.revision != body.revision:
                    raise HTTPException(409, CART_CONFLICT)
            previous = {(line["productId"], line["mode"]): line for line in (cart.lines or [])}
            changed_ids = set()
            for line in body.lines:
                if not line.productId.startswith("odoo-live-"):
                    continue
                old = previous.get((line.productId, line.mode))
                if old is None or old["variantId"] != line.variantId or old["quantity"] < line.quantity or cart.city != body.city:
                    changed_ids.add(line.productId)
            if changed_ids:
                from .pricing import validate_demand
                inventory = {row.id: row for row in await db.scalars(
                    select(Product).where(Product.id.in_(changed_ids), Product.company_id == DEMO_COMPANY)
                    .order_by(Product.id).with_for_update(read=True)
                )}
                changed = [line for line in lines if line["productId"] in changed_ids]
                for line in changed:
                    if is_odoo_rental(line):
                        validate_odoo_rental(line, inventory.get(line["productId"]), body.city)
                validate_demand([line for line in changed if not is_odoo_rental(line)], inventory, body.city)
            cart.city = body.city
            cart.owner_id = cart.owner_id or owner
            cart.lines = lines
            cart.revision += 1
            cart.updated_at = legacy_time()
            await db.flush()
            return {**await with_products(db, cart), "demo": True}
    except DBAPIError as error:
        if sqlstate(error) in {"23505", "40001"}:
            raise HTTPException(409, CART_CONFLICT) from None
        raise
