"""Consent receipt and withdrawal for synthetic coverage interest."""
import hashlib
import hmac
import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Response
from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.security import require_identity
from app.db.serviceability import interests
from app.services.serviceability import LocationError, check_pin
from .common import AppSettings, Authorization, Db, IdempotencyKey
from .contracts import EnquiryDto, Input
from .serviceability import PinCheckError

router = APIRouter(prefix="/serviceability/interests", tags=["Coverage interest"])
CONSENT = "coverage-email-v1"
ELIGIBLE = {"outside_coverage", "mapping_inactive", "mapping_not_effective"}
Token = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Key = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")]
ERRORS = {status: {"model": PinCheckError} for status in (400, 409, 429, 503)}


class Interest(Input):
    pincode: str
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)]
    channel: Literal["email"]
    consent: bool
    consentVersion: Literal["coverage-email-v1"]
    withdrawalCode: Token

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return EnquiryDto.validate_email(value)


class Withdrawal(Input):
    withdrawalCode: Token | None = None
    requestKey: Key | None = None


class InterestRecord(BaseModel):
    requestKey: str
    pincode: str
    channel: Literal["email"]
    createdAt: datetime


class Acknowledgement(BaseModel):
    received: Literal[True] = True


def enabled(settings: AppSettings, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not settings.expansion_interest_enabled or settings.serviceability_mode != "demo" or not settings.expansion_interest_secret:
        raise LocationError("interest_unavailable", "Coverage interest is unavailable.")


def digest_token(token: str) -> str:
    return hashlib.sha256(bytes.fromhex(token)).hexdigest()


def customer(settings: AppSettings, authorization: Authorization):
    owner = require_identity(settings, authorization)
    if owner.role != "customer":
        raise LocationError("customer_required", "Choose a demo customer to manage account interest.", 403)
    return owner


@router.post("", status_code=202, operation_id="saveExpansionInterest", response_model=Acknowledgement, responses=ERRORS)
async def save_interest(body: Interest, response: Response, db: Db, settings: AppSettings,
                        authorization: Authorization = None, idempotency_key: IdempotencyKey = None):
    enabled(settings, response)
    if not body.consent:
        raise LocationError("consent_required", "Select the coverage notification consent checkbox.", 400)
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", idempotency_key or ""):
        raise LocationError("invalid_key", "A UUID v4 Idempotency-Key is required.", 400)
    owner = customer(settings, authorization).id if authorization else None
    email = body.email
    contact_key = hmac.new(settings.expansion_interest_secret.get_secret_value().encode(),
                           email.casefold().encode(), hashlib.sha256).hexdigest()
    async with db.begin():
        selection = await check_pin(db, body.pincode, settings, audit_manual=False)
        if selection.validity != "valid" or selection.reasonCode not in ELIGIBLE:
            raise LocationError("interest_ineligible", "Coverage interest is available for verified PINs outside active coverage.", 409)
        await db.execute(insert(interests).values(
            id=str(uuid4()), company_id=settings.serviceability_company_id, pincode=selection.pincode,
            contact_key=contact_key, email=email, owner_id=owner, request_key=idempotency_key,
            token_hash=digest_token(body.withdrawalCode), channel=body.channel, consent_version=CONSENT,
            created_at=datetime.now(UTC),
        ).on_conflict_do_nothing())
    return Acknowledgement()


@router.get("/mine", operation_id="listMyExpansionInterests", response_model=list[InterestRecord], responses=ERRORS)
async def list_interests(response: Response, db: Db, settings: AppSettings, authorization: Authorization = None):
    response.headers["Cache-Control"] = "no-store"
    owner = customer(settings, authorization)
    rows = (await db.execute(select(interests.c.request_key, interests.c.pincode, interests.c.channel, interests.c.created_at)
        .where(interests.c.company_id == settings.serviceability_company_id,
               interests.c.owner_id == owner.id, interests.c.withdrawn_at.is_(None))
        .order_by(interests.c.created_at.desc()).limit(50))).mappings()
    return [InterestRecord(requestKey=row["request_key"], pincode=row["pincode"], channel=row["channel"],
                           createdAt=row["created_at"]) for row in rows]


@router.post("/withdraw", operation_id="withdrawExpansionInterest", response_model=Acknowledgement, responses=ERRORS)
async def withdraw(body: Withdrawal, response: Response, db: Db, settings: AppSettings, authorization: Authorization = None):
    # Allow withdrawal even after new interest submissions are disabled.
    response.headers["Cache-Control"] = "no-store"
    if (body.withdrawalCode is None) == (body.requestKey is None):
        raise LocationError("withdrawal_input", "Supply one withdrawal code or account request reference.", 400)
    condition = [interests.c.company_id == settings.serviceability_company_id, interests.c.withdrawn_at.is_(None)]
    if body.withdrawalCode is not None:
        condition.append(interests.c.token_hash == digest_token(body.withdrawalCode))
    else:
        owner = customer(settings, authorization)
        condition.extend([interests.c.owner_id == owner.id, interests.c.request_key == body.requestKey])
    async with db.begin():
        await db.execute(update(interests).where(*condition).values(email=None, withdrawn_at=datetime.now(UTC)))
    return Acknowledgement()
