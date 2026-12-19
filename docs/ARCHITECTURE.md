# LYOR marketplace architecture

The approved target is a Python 3.12 FastAPI modular monolith with Uvicorn, Pydantic v2, PostgreSQL, SQLAlchemy 2, Alembic, and Celery with Redis. The existing Next.js App Router, React, TypeScript, Tailwind CSS, UI components, and same-origin browser workflows are the parity reference. FastAPI publishes OpenAPI for generated TypeScript contracts. Web, API, and worker processes deploy independently on GCP.

| Boundary | Authority |
| --- | --- |
| Odoo 19 | Authoritative SKUs, stock, commercial orders, invoices, and accounting |
| Atlas | Fulfilment, delivery, installation, maintenance, and operational evidence |
| PMS | Property, site, room, and asset assignments |
| LYOR | Catalogue presentation, sessions, carts, quotes, order projections, and integration outbox |

| Design | Scope |
| --- | --- |
| [FastAPI high-level design](architecture/fastapi-hld.md) | Domain and runtime boundaries |
| [FastAPI low-level design](architecture/fastapi-lld.md) | Router, API, transaction, and compatibility contracts |
| [Database design](architecture/database-design.md) | Eight-table preservation and Alembic adoption |
| [Celery design](architecture/celery-worker-design.md) | Dispatch, processing, and queue reconciliation |
| [GCP deployment](architecture/gcp-deployment.md) | Service topology, verification, and rollback |
| [Odoo 19 architecture and rollout](odoo/README.md) | Catalogue, inventory, rental pricing, and fulfilment boundaries |
| [Storefront design system](architecture/storefront-design-system.md) | Figma sources, shared tokens, route coverage and API dependencies |
| [Location and serviceability design](architecture/location-serviceability-hld.md) | LOC audit, postal/zone authority, provider and capacity boundaries, independently gated rollout |

The [historical architecture](../doc/architecture.md) describes the current legacy implementation. The [master plan](MASTER_IMPLEMENTATION_PLAN.md) records approved changes and evidence.

The Next.js storefront reads `STOREFRONT_BUY_ENABLED` at runtime and defaults to rentals. Rental enquiries use the existing cart and stock checks. The customer sign-in page is phone-only, with SMS delivery pending. Signed-in customers can prepare an email enquiry from eligible rental lines when the Next.js runtime has a configured recipient. The [rental pilot flow](implementation/phase-05-integrations.md#rental-only-storefront-and-enquiry) covers configuration and rollback.
