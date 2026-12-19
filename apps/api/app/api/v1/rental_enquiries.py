import httpx
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.core.security import require_identity
from app.db.models import Product

from .cart import find_cart, is_odoo_rental, validate_odoo_rental
from .common import DEMO_COMPANY, AppSettings, Authorization, Db
from .contracts import RentalEnquiryDto, RentalEnquiryResponse
from .pricing import request_hash, validate_demand

router = APIRouter(tags=["Rental enquiries"])


async def send_enquiry(settings: AppSettings, text: str, key: str) -> str:
    if not (settings.rental_enquiry_email and settings.rental_enquiry_from and settings.rental_enquiry_resend_key):
        raise HTTPException(503, "Rental enquiry email is not configured")
    try:
        async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
            response = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {settings.rental_enquiry_resend_key.get_secret_value()}",
                         "Idempotency-Key": key},
                json={"from": settings.rental_enquiry_from, "to": [settings.rental_enquiry_email],
                      "subject": "LYOR rental request", "text": text},
            )
            response.raise_for_status()
            receipt = response.json().get("id")
            if isinstance(receipt, str) and receipt:
                return receipt
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    raise HTTPException(503, "Email delivery could not be confirmed. Your cart is saved. Try again.")


@router.post("/rental-enquiries", operation_id="submitRentalEnquiry", response_model=RentalEnquiryResponse, status_code=202)
async def submit_rental_enquiry(body: RentalEnquiryDto, db: Db, settings: AppSettings,
                                authorization: Authorization = None):
    identity = require_identity(settings, authorization) if authorization else None
    if identity and identity.role != "customer":
        raise HTTPException(403, "Sign in with a customer account to submit a rental request")
    async with db.begin():
        cart = await find_cart(db, body.cartId, settings, authorization)
        if cart.revision != body.cartRevision:
            raise HTTPException(409, "Refresh your cart before submitting the rental request")
        lines = [line for line in cart.lines if line["mode"] == "rent"]
        if not any(is_odoo_rental(line) for line in lines):
            raise HTTPException(400, "Add an Odoo rental to submit a catalogue rental request")
        ids = {line["productId"] for line in lines}
        products = {product.id: product for product in await db.scalars(select(Product).where(
            Product.id.in_(ids), Product.company_id == DEMO_COMPANY,
        ))}
        component_ids = {part["productId"] for product in products.values() for part in product.components} - ids
        if component_ids:
            products.update({product.id: product for product in await db.scalars(select(Product).where(
                Product.id.in_(component_ids), Product.company_id == DEMO_COMPANY,
            ))})
        validate_demand([line for line in lines if not is_odoo_rental(line)], products, cart.city)
        items = []
        for line in lines:
            product = products.get(line["productId"])
            if is_odoo_rental(line):
                validate_odoo_rental(line, product, cart.city)
            variant = next(option for option in product.variants if option["id"] == line["variantId"])
            items.append(f'{line["quantity"]} × {product.name} ({variant["name"]}, {line["tenure"]} months)')

    text = "\n".join([f"Customer phone: +91 {body.phone}", f"Delivery PIN: {body.pin}", "", *items,
                      "", "Please confirm stock, rental pricing and delivery with the customer."])
    key = "lyor-rental-" + request_hash(body.model_dump())
    return {"receiptId": await send_enquiry(settings, text, key)}
