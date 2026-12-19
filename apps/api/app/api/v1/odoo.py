from datetime import UTC, datetime
from hmac import compare_digest
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.errors import ErrorResponse
from app.db.local import catalogue_database_url
from app.db.models import Product
from app.db.serviceability import odoo_images, odoo_versions, product_interests
from app.integrations.odoo_catalog import CatalogCheckError
from app.integrations.odoo_events import (
    EventConflict, ProductEvent, StudioProductNotification, apply_event, resolve_event_details,
    sync_studio_notification,
)
from app.integrations.odoo_sync import replay
from .common import AppSettings, Authorization, Db, public_listing
from .contracts import EnquiryDto, Input

router = APIRouter(tags=["Odoo catalogue"])


class EventResult(BaseModel):
    outcome: str
    productId: str
    missing: list[str]


@router.post(
    "/webhooks/odoo/product-template",
    operation_id="applyOdooProductTemplate",
    response_model=EventResult,
    responses={status: {"model": ErrorResponse} for status in (400, 401, 409, 503)},
    openapi_extra={"security": [{"bearer": []}]},
)
async def product_template(event: ProductEvent | StudioProductNotification, db: Db, settings: AppSettings, response: Response,
                           request: Request,
                           authorization: Authorization = None):
    response.headers["Cache-Control"] = "no-store"
    if not settings.odoo_webhook_secret:
        raise HTTPException(503, "The Odoo webhook is disabled")
    secret = settings.odoo_webhook_secret.get_secret_value()
    if not compare_digest((authorization or "").encode(), ("Bearer " + secret).encode()):
        raise HTTPException(401, "Webhook authorization required")
    try:
        catalogue_database_url(settings)
    except ValueError:
        raise HTTPException(503, "The Odoo webhook requires the configured local database") from None
    details, warning = {}, None
    if isinstance(event, StudioProductNotification) or settings.environment == "staging":
        if not settings.odoo_api_key:
            raise HTTPException(503, "The Odoo Studio receiver requires a product-read API key")
        notice = event if isinstance(event, StudioProductNotification) else StudioProductNotification.model_validate({
            "_action": "Normalized product notification(#1)", "_id": event.event_id, "_model": "product.template",
        })
        if settings.odoo_incremental_enabled:
            result = await replay(request.app.state.sessions, settings, notice.event_id)
            if result.get("code") == "projection_conflict":
                raise HTTPException(409, "The Odoo template conflicts with an existing listing")
            if result["outcome"] in {"busy", "superseded", "retry_scheduled", "failed"}:
                raise HTTPException(503, "Could not reconcile the Odoo template. Retry the notification.")
            return EventResult(outcome=result["outcome"], productId=f"odoo-live-{notice.event_id}", missing=result["missing"])
        try:
            outcome, missing = await sync_studio_notification(
                db, notice, settings.odoo_api_key.get_secret_value(), settings.odoo_database,
            )
        except (CatalogCheckError, OSError, ValueError, KeyError, TypeError):
            raise HTTPException(503, "Could not reconcile the Odoo template. Retry the notification.") from None
        except EventConflict as error:
            raise HTTPException(409, str(error)) from None
        return EventResult(outcome=outcome, productId=f"odoo-live-{event.event_id}", missing=missing)
    elif settings.odoo_api_key and event.published:
        async with db.begin():
            version = await db.scalar(select(odoo_versions.c.written_at).where(odoo_versions.c.product_id == event.product_id))
        if version is None or version < event.write_date:
            try:
                details = await run_in_threadpool(resolve_event_details, event, settings.odoo_api_key.get_secret_value(), settings.odoo_database)
            except (CatalogCheckError, OSError, ValueError, KeyError, TypeError):
                warning = "Odoo details could not be resolved for this event version."
    try:
        async with db.begin():
            outcome, missing = await apply_event(db, event, **details)
    except EventConflict as error:
        raise HTTPException(409, str(error)) from None
    return EventResult(outcome=outcome, productId=event.product_id, missing=missing + ([warning] if warning else []))


@router.get("/odoo-images/{product_id}/{digest}", include_in_schema=False)
async def catalogue_image(
    product_id: Annotated[str, Path(pattern=r"^odoo-live-[1-9][0-9]{0,9}$")],
    digest: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
    db: Db,
):
    image = (await db.execute(select(odoo_images.c.content_type, odoo_images.c.content)
                              .join(Product, Product.id == odoo_images.c.product_id)
                              .where(Product.id == product_id, odoo_images.c.digest == digest,
                                     *public_listing()))).one_or_none()
    if image is None:
        raise HTTPException(404, "Image not found")
    return Response(image.content, media_type=image.content_type,
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


class ProductInterestInput(Input):
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)]
    consent: bool

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        return EnquiryDto.validate_email(value)


class InterestSaved(BaseModel):
    saved: bool = True


@router.post("/products/{slug}/availability-interest", operation_id="saveProductAvailabilityInterest",
             response_model=InterestSaved, status_code=201)
async def product_interest(slug: str, body: ProductInterestInput, db: Db, settings: AppSettings, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not body.consent:
        raise HTTPException(400, "Choose consent for this product notification")
    try:
        catalogue_database_url(settings)
    except ValueError:
        raise HTTPException(503, "Product notifications are unavailable") from None
    async with db.begin():
        product = await db.scalar(select(Product).where(Product.slug == slug, *public_listing()).with_for_update(read=True))
        if (product is None or not product.id.startswith("odoo-live-") or (product.active and product.stock > 0)):
            raise HTTPException(409, "This product is not accepting availability requests")
        await db.execute(insert(product_interests).values(
            product_id=product.id, email=body.email.casefold(), created_at=datetime.now(UTC),
        ).on_conflict_do_nothing())
    return InterestSaved()
