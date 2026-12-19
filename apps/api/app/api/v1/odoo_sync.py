"""Private Scheduler and Tasks endpoints. Excluded from storefront contracts."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.integrations.odoo_catalog import CatalogCheckError
from app.integrations.odoo_sync import discover, dispatch, process, queue_health
from app.integrations.odoo_sync_gcp import CloudTasks, TICK_PATH, WORK_PATH
from .common import AppSettings, Authorization

router = APIRouter(include_in_schema=False)
Token = Annotated[str, StringConstraints(pattern=r"^[a-f\d]{32}$")]


class Tick(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dry_run: bool = False


class Work(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: int = Field(gt=0, le=2147483647, strict=True)
    generation: Token
    delivery: Token


async def authenticate(request, settings, authorization, principal):
    if not settings.odoo_incremental_enabled:
        raise HTTPException(404, "Unavailable")
    try:
        valid = await request.app.state.odoo_identity.verify(authorization, settings.odoo_sync_audience, principal)
    except (httpx.HTTPError, CatalogCheckError, ValueError):
        raise HTTPException(503, "Service identity verification unavailable") from None
    if not valid:
        raise HTTPException(401, "Service identity required")


@router.post(TICK_PATH.removeprefix("/api/v1"))
async def tick(request: Request, tick_input: Tick, settings: AppSettings, authorization: Authorization = None):
    await authenticate(request, settings, authorization, settings.odoo_sync_scheduler_email)
    result = await discover(request.app.state.sessions, settings, dry_run=tick_input.dry_run)
    if not tick_input.dry_run:
        async with CloudTasks(settings) as queue:
            result["dispatched"] = await dispatch(request.app.state.sessions, settings.odoo_database, queue.send, limit=8)
        result["work"] = await queue_health(request.app.state.sessions, settings.odoo_database)
    return result


@router.post(WORK_PATH.removeprefix("/api/v1"))
async def run_work(request: Request, item: Work, settings: AppSettings, authorization: Authorization = None):
    await authenticate(request, settings, authorization, settings.odoo_sync_task_email)
    result = await process(request.app.state.sessions, settings, item.template_id, item.generation, item.delivery)
    if result["outcome"] == "retry_scheduled":
        async with CloudTasks(settings) as queue:
            await dispatch(request.app.state.sessions, settings.odoo_database, queue.send, template_id=item.template_id)
    return result
