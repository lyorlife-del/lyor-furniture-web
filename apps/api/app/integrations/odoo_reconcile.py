"""Reconcile the Odoo catalogue after a missed notification or a media-only update."""
import argparse
import asyncio
from getpass import getpass
import json
import os
from pathlib import Path

from dotenv import load_dotenv
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import load_settings
from app.db.local import catalogue_database_url
from app.db.serviceability import odoo_versions
from app.integrations.odoo_catalog import CatalogCheckError
from app.integrations.odoo_ecommerce import read_website_selection
from app.integrations.odoo_events import ORIGIN, EventConflict, StudioProductNotification, sync_studio_notification
from app.integrations.odoo_sync import discover, dispatch, full_audit, replay
from app.integrations.odoo_sync_gcp import CloudTasks


async def reconcile(settings, template_id, *, dry_run=False):
    if not settings.odoo_api_key:
        raise ValueError("Configure LYOR_ODOO_API_KEY for catalogue reconciliation.")
    key = settings.odoo_api_key.get_secret_value()
    engine = create_async_engine(catalogue_database_url(settings))
    try:
        if settings.odoo_incremental_enabled or dry_run:
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            if dry_run:
                result = await discover(sessions, settings, dry_run=True)
                print(json.dumps(result), flush=True)
                return bool(result.get("errors"))
            if template_id is not None:
                result = await replay(sessions, settings, template_id, audit=True, manual=True)
            else:
                result = await full_audit(sessions, settings)
            if settings.odoo_sync_queue:
                async with CloudTasks(settings) as queue:
                    result["dispatched"] = await dispatch(sessions, settings.odoo_database, queue.send, limit=8,
                                                          template_id=template_id)
            print(json.dumps(result), flush=True)
            return result.get("outcome") in {"busy", "failed", "retry_scheduled", "superseded"}
        if template_id is None:
            with httpx.Client(timeout=15, trust_env=False) as client:
                published, _ = read_website_selection(client, ORIGIN, settings.odoo_database, key)
            async with AsyncSession(engine) as db:
                tracked = await db.scalars(select(odoo_versions.c.product_id))
                ids = {int(product_id.removeprefix("odoo-live-")) for product_id in tracked}
            ids.update(row.id for row in published)
        else:
            ids = {template_id}
        failed = False
        for identifier in sorted(ids):
            notification = StudioProductNotification.model_validate({
                "_action": "Catalogue Reconciliation(#1)", "_id": identifier, "_model": "product.template",
            })
            try:
                async with AsyncSession(engine) as db:
                    outcome, missing = await sync_studio_notification(db, notification, key, settings.odoo_database)
                print(json.dumps({"template": identifier, "outcome": outcome, "missing": missing}), flush=True)
            except (CatalogCheckError, EventConflict, ValueError, KeyError, TypeError, OSError):
                failed = True
                print(json.dumps({"template": identifier, "outcome": "failed"}), flush=True)
        return failed
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template-id", type=int, help="Reconcile only this Odoo template")
    parser.add_argument("--env-file", type=Path, help="Load LYOR_* settings from a local dotenv file.")
    parser.add_argument("--prompt-key", action="store_true", help="Read LYOR_ODOO_API_KEY without echoing it.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect incremental metadata without advancing checkpoints.")
    args = parser.parse_args()
    if args.dry_run and args.template_id is not None:
        parser.error("Use --dry-run without --template-id")
    if args.env_file:
        load_dotenv(args.env_file, override=False)
    if args.prompt_key:
        os.environ["LYOR_ODOO_API_KEY"] = getpass("Odoo product-read API key: ")
    try:
        failed = asyncio.run(reconcile(load_settings(), args.template_id, dry_run=args.dry_run), loop_factory=asyncio.SelectorEventLoop)
    except (CatalogCheckError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
