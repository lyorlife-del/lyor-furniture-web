# Migration implementation history

Add a dated entry after every completed phase. Include changed paths, API and database impact, tests actually run, unresolved issues, rollback, and the acceptance status.

See the [historical change log](../doc/change-log.md) for earlier implementation history.

## 2026-11-25 — Phase 00 evidence complete

- Added the root `docs/` architecture, phase plans, decisions, API compatibility matrix, and synthetic reference fixtures. Updated `README.md`, `AGENTS.md`, and `scripts/check-docs.mjs` for the migration docs and phase gates.
- Public API, frontend, schema, and historical SQL migrations were unchanged. The PostgreSQL migration was exercised on an isolated source fixture before creating test clones.
- Verified 31 HTTP probes across 18 operations, 15 API tests, two frontend component tests, 11 Playwright journeys, 22 screenshots, two REA traces, populated database-copy equivalence, and actual legacy BullMQ delivery and deduplication. Build, lint, TypeScript, and documentation link checks passed.
- Phase 00 is awaiting acceptance. Python cross-runtime tests, Celery processing, and hosted worker-pool verification are later gates. Rollback of the documentation change uses the baseline commit. See the [Phase 00 record](implementation/phase-00-baseline.md).

## 2026-11-25 — Phase 00 accepted

The user accepted the Phase 00 verification and authorized the Phase 01 foundation. The next acceptance gate is Phase 01. Production actions still require separate approval.

## 2026-11-25 — Phase 01 evidence complete

- Added the Python 3.12 project, uv lockfile, FastAPI application, settings, demo identity and role dependencies, error handlers, and tests under `apps/api/`. Added Python cache and environment ignores.
- Published a candidate OpenAPI document for liveness and readiness. The legacy API, browser proxy, and generated frontend contract continue serving the marketplace. PostgreSQL was used for a read-only readiness probe. Schema and data migration work remains Phase 02.
- All 22 pytest and HTTPX tests passed. Live NestJS and FastAPI comparisons matched before and during an isolated PostgreSQL outage. The documented selector loop fixed readiness on Windows. Repository lint, documentation links, and whitespace checks passed.
- Stopped the temporary verification processes. Rollback is to omit the parallel Python service. See the [Phase 01 gate](implementation/phase-01-fastapi-foundation.md) for the remaining work and acceptance status.

## 2026-11-25 — Phase 01 accepted

The user accepted the FastAPI foundation and authorized Phase 02. The next gate covers database mapping, Alembic, and isolated restore verification.

## 2026-11-25 — Phase 02 evidence complete

- Added PostgreSQL models, local-target checks, and Python catalogue tools under `apps/api/app/db/`. Added the Alembic environment, frozen baseline DDL and schema evidence, tests, and updated the Python dependency lock.
- The legacy frontend, API, worker, and Prisma migration are still the active reference. The fresh Alembic revision reproduced the legacy schema. The guarded stamp recorded the equivalent baseline on an isolated restore while preserving the original schema and rows.
- Verified 29 Python tests, fresh and restored PostgreSQL catalogue equivalence, backup and data restore, fixture idempotency, and rejection of schema drift, bad history, purge, and destructive downgrade.
- Phase 02 awaits acceptance. Rollback retains the compatible legacy schema and uses the verified backup for data recovery if required. See the [Phase 02 verification](implementation/phase-02-postgresql-alembic.md).

## 2026-11-25 — Phase 02 accepted

The user accepted the PostgreSQL and Alembic verification and authorized Phase 03. The next gate covers API, signing, and storefront parity.

## 2026-11-25 — Phase 03 evidence complete

- Added FastAPI catalogue, serviceability, cart, quote, order, enquiry, and staff routes in `apps/api/app/api/v1/`. Added legacy HTTP handling, Python and differential tests, and a separate generated candidate contract in `packages/api-contracts/`.
- The 18 legacy routes were reproduced without changing the PostgreSQL schema or frontend source. The default frontend target remains the legacy API. Order creation preserves the transactional outbox and audit write.
- Passed 68 differential HTTP probes and validation comparisons, two cross-runtime quote and order handoffs, duplicate-submit checks, 35 Python tests, 11 Playwright tests per backend, and 22 pixel-identical screenshot pairs. REA completed four browser replays. The existing browser-proxy replay limitation is recorded in the phase report.
- Phase 03 awaits acceptance. Rollback for preview users is pointing the existing API URL back at NestJS. See [Phase 03 verification](implementation/phase-03-api-parity.md).

## 2026-11-25 — Phase 03 accepted

The user accepted API and storefront parity and authorized Phase 04 worker migration and isolated queue recovery checks.

## 2026-11-25 — Phase 04 evidence complete

- Added the Celery worker and PostgreSQL lease dispatcher under `apps/api/app/workers/` and updated `apps/api/pyproject.toml` and `apps/api/uv.lock`. Reused rental demand calculations in `apps/api/app/api/v1/pricing.py`. Reservation, audit, and outbox completion commit together.
- Guarded unsafe replay in `apps/api/app/api/v1/staff.py` and `apps/api/src/modules/admin/module.ts`. Updated the request body in `apps/web/src/app/admin/page.tsx` for the existing admin recovery action. The existing replay route now returns HTTP 409 when an order reference requires manual reconciliation. PostgreSQL schema and migration history were preserved.
- Added the read-only BullMQ inventory in `scripts/reconcile-bullmq.mjs` and the rehearsal in `tests/parity/phase04-worker.mjs`. All seven worker scenarios passed, including real Redis interruption, worker crash and rollback, browser replay, and paused-queue handover. The FastAPI suite passed 35 tests and the legacy NestJS suite passed 15 tests. The legacy build and Python lock check passed.
- Phase 04 awaits acceptance. Rollback starts by stopping the Celery dispatcher and accounting for active deliveries against the PostgreSQL outbox before restoring BullMQ consumption. Production cutover and cloud worker validation remain pending. See the [Phase 04 verification and rollback procedure](implementation/phase-04-celery-outbox.md).

## 2026-11-25 — Phase 05 started

- The user authorized continuing past Phase 04 and requested storefront verification of actual Odoo products before the broader adapter work.
- Added the read-only SKU check in `apps/api/app/integrations/odoo_catalog.py` and the mocked transport tests in `apps/api/tests/test_odoo_catalog.py`. The check adds a local CLI command and makes no HTTP route, storefront, or database schema changes. To roll it back, remove the standalone CLI and its tests.
- Python tests returned 39 passed, including all six catalogue checks. Three existing PostgreSQL tests skipped because the isolated test launch did not configure a database. Documentation links passed. The CLI exited with code 1 when Odoo configuration was missing.
- Live verification awaits approved Odoo product access and the furniture SKU and display mappings. See the [Phase 05 catalogue pilot](implementation/phase-05-integrations.md).

## 2026-11-25 — Odoo staging product access verified

- Authenticated JSON-2 product and metadata reads returned HTTP 200. Local pilot SKUs returned zero matches. Five sampled furniture variants had image data, empty Internal References, and disabled rental and publication flags. A rental-enabled sample also returned records.
- Product selection and the approved rental rate, Noida availability, and publication mappings remain open. This step updated documentation and wrote no Odoo or PostgreSQL business data. See the [Phase 05 catalogue evidence](implementation/phase-05-integrations.md).

## 2026-11-25 — Phase 05 display-only preview verified

- Added variant-ID reads to `apps/api/app/integrations/odoo_catalog.py` and a guarded projection command in `apps/api/app/integrations/odoo_preview.py`. Tests are in `apps/api/tests/test_odoo_catalog.py` and `apps/api/tests/test_odoo_preview.py`. The preview writes only to a disposable, explicitly named PostgreSQL database. The API routes, database schema, and frontend source are preserved.
- Verified all five requested IDs against live staging, passed 45 Python tests with disposable PostgreSQL, and passed the Playwright storefront check using a synthetic listing. The browser displayed the expected image and monthly rate, opened the product details, and disabled the cart action.
- Rollback is stopping the isolated preview and discarding its database. The live catalogue pilot still requires approved product selection and rate, image, and Noida availability mappings. Phase 05 remains in progress.

## 2026-11-25 — User-selected Odoo templates resolved

- Authenticated staging reads confirmed that action 2967 opens product templates. Resolved the five supplied IDs to ten active variants. One template has six finish and size combinations.
- Staged and decoded five WebP template photos in ignored `.data/phase05-odoo-assets/`. Recorded the mapping and pending rate and location fields in the local selection file. No application, schema, or operational data changes were made. Rollback is discarding the staged local assets.
- The five templates have no configured rental rules. The warehouse-name search returned no Noida match. Confirm rates and serviceable location, and select the table variants. See the [Phase 05 product mapping](implementation/phase-05-integrations.md).

## 2026-11-25 — Odoo staging plan drafted

- Added the [Odoo documentation index](odoo/README.md), area architecture, staged implementation checklist, setup runbooks and operational flows under `docs/odoo/`. Linked them from the architecture, marketplace master plan and Phase 05 record.
- Recorded owner decisions, prerequisites, verification and rollback for product setup, physical inventory, rentals and marketplace handoff. The documentation step changes no application code, API contract, database schema or Odoo data.
- `npm.cmd run docs:check` passed for 189 Markdown documents. `git diff --check` passed. Odoo configuration and storefront acceptance tests remain part of the staging rollout.
- Phase 05 remains open while staging inventory and rental setup are pending. Phase 06 waits for Phase 05 acceptance.

## 2026-11-27 — Figma homepage integrated

- Implemented the supplied Figma homepage on `/` with the LYOR brand, local design assets, responsive navigation, lifestyle carousel, rental preferences, catalogue cards, wishlist and FAQ. The homepage keeps the existing LYOR catalogue and product links. Sample reviews are labelled, and appliances without mapped products link to catalogue searches.
- Pass the selected rental tenure to the existing product page. Reuse serviceability, session, cart and pricing logic. Wishlist selections are stored on the current device. No backend API, database, external integration or phase-gate changes were made.
- Updated the homepage Playwright scenario for the reference layout and its interactive flows. Roll back by reverting the homepage, its header variant and assets, the tenure handoff and the matching browser assertions.
- Workspace build, lint, type checks, unit tests and documentation checks passed. The isolated database suite passed all 15 API tests. All 11 browser tests passed on isolated PostgreSQL, including the mobile layout, image loading, catalogue search, tenure handoff, saved cart and demo checkout.

## 2026-11-27 — Figma design system extended across the marketplace

- Shared the homepage header, footer, wishlist, location dialog and visual tokens across the existing routes. Updated the catalogue, product gallery, bundles, cart, checkout, customer dashboard and staff screens. The same theme applies to business enquiries, policies and route recovery screens.
- Kept the current API and database contracts. Catalogue tenure travels in the web URL and does not change the API query. A cart edit refreshes the quote flow. Checkout shows the signed quote breakdown and an owner-scoped demo receipt without implying completed payment or delivery.
- The builds, lint, type checks, unit and database tests, OpenAPI regeneration and documentation checks passed. All 13 Playwright tests passed against each API runtime on isolated PostgreSQL databases. Catalogue, product and bundle previews loaded their images without horizontal overflow at 1440 px and 375 px.
- Live payment verification, delivery slots, production identity, custom bundles and additional catalogue facets remain contract dependencies. Revert the shared shell, theme and affected frontend routes and their assertions to roll back. See the [storefront design system](architecture/storefront-design-system.md).

## 2026-11-27 — LOC-00 audit and architecture prepared

- Audited the existing header dialog, persisted PIN/cart/quote state, FastAPI serviceability/catalogue/pricing/order routes, eight SQLAlchemy tables, Alembic baseline, demo authentication, Redis/Celery workers, Figma checkout reference, environment examples and cloud/CI files. Preserved the user's staged storefront changes.
- Added location HLD/LLD, provider and database design under `docs/architecture/`, four operational flows under `docs/flows/`, and the [LOC phase plan and evidence](implementation/location-serviceability-plan.md). Appended the master plan and decision register; migration Phase 05 remains open. No application, API, schema, business-record, external-system or deployment changes were made.
- Recorded the user's confirmed policy covering all valid PIN codes in Delhi's entire NCT and Gurugram city. The postal source and verified PIN list remain pending; derive coverage after source approval. Documented separate postal validity, configured eligibility, capacity, stock, payment and confirmation states, plus versioned quote/request compatibility and external reconciliation.
- Baseline lint, type checks, unit tests, isolated database tests (15 API tests), contract generation and builds passed; restricted database/build/contract attempts required approved unrestricted reruns. Python returned 41 passed and 4 database-dependent skips. All 13 Playwright tests passed against FastAPI on a fresh isolated database and an ignored web-source copy; the user's existing dev server was preserved. Documentation checks passed for 199 Markdown documents and whitespace checks passed. Generated contracts have no diff. See the phase plan for commands, environmental failures and existing warnings. No live geocoding, stock/payment, GCP or performance verification is claimed.
- Rollback removes only LOC-00 documentation additions/appended records. LOC-00 awaits user acceptance before LOC-01 implementation; all production and worker-cutover approvals remain separate.

## 2026-11-27 — LOC-00 accepted; LOC-01 implementation started

The user accepted LOC-00 and authorized manual PIN validation. Added the FastAPI manual-check/error routes, database-backed eligibility service, reviewed offline reference importer, synthetic postal fixture, eight additive Core tables and frozen Alembic revision. Added the opt-in existing-dialog integration with confirmation, stale-request cancellation, PIN/city persistence and quote invalidation while preserving cart contents. Generated only additive FastAPI contracts; the legacy contract, pricing, checkout and workers remain unchanged. Architecture, flows, decisions and verification are tracked in the [LOC plan](implementation/location-serviceability-plan.md).

Initial isolated verification passed 66 Python tests with no skips, including migration/restore and concurrent configuration checks, and all 13 existing browser journeys. Four new browser assertions needed correction for hidden-background access and cart-save timing; final outcomes are recorded at the LOC-01 gate. No live postal source, external integration, production zone, database, worker cutover or deployment was enabled. Production actions retain separate approvals.

## 2026-11-27 — LOC-01 technical evidence complete

- Database-backed manual checks and opt-in PIN confirmation are verified. Added immutable reviewed-source staging, audited configuration activation, effective-date and company boundaries, fail-closed source errors, and safe empty-only downgrade. The new Alembic revision preserves the eight original tables, all original records in restored copies and Prisma history. The feature remains disabled by default; no approved live postal source or verified list exists yet.
- Final isolated Python run passed 67 tests without skips, including failed-activation rollback and concurrent configuration changes. All 13 existing browser tests passed, and all five new feature scenarios passed, including desktop/tablet/mobile, stale responses and cart/tenure retention. The tablet test found and verified a fix for 10 pixels of existing navigation overflow; the existing scroll behavior now covers tablet widths. Initial test assertion/timing failures and the intermediate overflow failure are retained in the phase record.
- Required lint, type checks, unit tests, 15-test isolated database suite, legacy contracts, additive FastAPI contracts, build and documentation checks passed. Original generated legacy contracts have no diff. Restricted-account write failures required approved unrestricted runs; existing Vite/Next.js image warnings remain recorded. Temporary services stopped and generated route-type changes were restored. No live geocoding, slot, stock, payment, load, GCP or deployment verification is claimed.
- Source and operational changes are under `apps/api/app/services/`, `apps/api/app/db/serviceability.py`, `apps/api/app/api/v1/serviceability.py`, additive Alembic files, the opt-in web dialog/store/header, candidate contract tooling, focused tests and [location records](implementation/location-serviceability-plan.md). Application rollback disables the flags and retains populated additive tables/audits; live source activation, production changes and worker cutover keep their own approval boundaries. LOC-01 awaits user acceptance before LOC-02.

## 2026-11-27 — LOC-01 accepted and LOC-02 locally verified

Added opt-in current-location detection with manual fallback, explicit confirmation and a typed FastAPI resolver. The Google adapter requires explicit live configuration and shared Redis limits. The isolated rehearsal passed 98 Python tests, 13 baseline browser journeys and 10 location journeys. The separate legacy database suite passed 15 tests. Redis concurrency and quota recovery passed using a temporary local container. Build, lint, type checks, unit suites, contracts and the offline dependency lock passed. Provider transport used synthetic responses. The approved live smoke and postal source remain pending. LOC-02 awaits acceptance. See the [phase evidence and rollback instructions](implementation/location-serviceability-plan.md#loc-02-current-location--2026-11-27).

## 2026-11-27 — LOC-02 accepted and LOC-03 locally verified

Added an opt-in PIN-aware catalogue and detail view, server-backed guest and customer preferences with revision checks, cross-tab refresh, and availability warnings for retained cart items. Alembic adds one preference table. All 100 isolated Python tests, 15 legacy DB tests, 13 baseline browser journeys and 11 location journeys passed. Build, lint, type checks, unit tests and regenerated contracts passed. The rehearsal uses fictional product assignments. Live postal data, stock and rates remain pending. LOC-03 awaits acceptance before cart and checkout work. See the [phase evidence and rollback instructions](implementation/location-serviceability-plan.md#loc-03-catalogue--2026-11-27).

## 2026-11-30 — LOC-03 accepted and LOC-04 locally verified

Added an opt-in demo checkout with configured delivery windows, a versioned signed quote, final eligibility and inventory checks, and an owner-scoped pending request receipt. Acceptance creates a temporary local stock and capacity hold with a separate delivery outbox record. Cancellation and expiry release it exactly once. The 101-test Python rehearsal, 15-test legacy database suite and all 25 browser journeys passed. Build, lint, type checks, unit tests, contracts and documentation checks passed. The rehearsal uses synthetic data. Live integrations and production actions keep their separate gates. LOC-04 awaits acceptance before zone administration and expansion interest. See the [phase evidence and rollback instructions](implementation/location-serviceability-plan.md#loc-04-cart-and-checkout--2026-11-30).

## 2026-11-30 — LOC-04 accepted and LOC-05 locally verified

Added administrator-only delivery zones, effective PIN mappings, capacity controls and versioned audit history. Added optional email interest and consent withdrawal for synthetic data, with the feature switches off by default. All 102 isolated Python tests, 15 legacy database tests and 27 browser journeys passed. Build, lint, type checks, unit tests, both contract generators and documentation checks passed. Withdrawal remains available while signups are disabled. Live contact handling and notification delivery remain gated. LOC-05 awaits acceptance. See the [phase evidence and rollback instructions](implementation/location-serviceability-plan.md#loc-05-serviceability-administration-and-notify-me--2026-11-30).

## 2026-11-30 — Figma navigation and LYOR logo

- Added the supplied mark and LYOR wordmark to the shared header and footer. Implemented search suggestions, the catalogue-backed results list, the device-local wishlist page and count, and the Figma cart and demo account layouts. Moved How renting works above Trending furniture on the homepage.
- Updated the PIN dialog while preserving the verified PIN lookup, confirmation, current-location and delivery-window behavior. Search uses the existing catalogue contract. This update has no backend or schema changes.
- The build, lint, TypeScript, unit tests, contract generation and documentation checks passed. The isolated verification passed 102 Python tests, 28 Playwright tests and 15 legacy database tests. Desktop and mobile Chrome checks verified the supplied logo, search panel, wishlist and sign-in layout.
- Production sign-in, OTP and payment remain outside this UI update. To roll back, revert the shared navigation and page components, their stylesheet and tests. Preserve existing device-local wishlist records.

## 2026-12-01 — Storefront Figma interaction refactor

- Added the desktop and mobile authentication previews and connected local demo sign-in. Rebuilt the ten-category navigation overlay with Figma artwork, responsive tiles and keyboard behavior. Updated card links and product options, including image zoom, rental review and server-confirmed cart feedback.
- Playwright passed 31 scenarios against an isolated FastAPI preview. FastAPI passed 102 tests and the separate legacy database suite passed 15. Build, lint, TypeScript, workspace unit tests, both contract generators and documentation checks passed.
- API and database changes for this phase are zero. Production identity, OTP, password recovery, payments, and unsupported catalogue facets remain external or contract dependencies. Revert the storefront source, assets, browser assertions and related document changes together to roll back. See the [Figma frame inventory, verification and rollout gaps](implementation/storefront-figma-audit-2026-12-01.md).

## 2026-12-01 — LOC-05 accepted and LOC-06 local readiness verified

- Verified the current worktree with 102 Python tests, 15 legacy database tests and 31 browser journeys. Build, lint, type checks, unit tests, both contract generators and documentation checks passed. Redis quota and recovery checks passed in a temporary local container. The built storefront rejected demo sign-in in its production profile.
- Verified the flag rollback on the migrated test database and preserved requests, hold records, outbox events and consent records. The synthetic load rehearsal used 20,004 active postal rows, eight concurrent clients and 128 requests. PIN lookup p95 was 105.26 ms on loopback with zero unexpected statuses.
- Added geocoding attempt timing and outcome telemetry without coordinates or credentials. Live provider and GCP staging verification remain blocked by the required access, data and migration approvals. LOC-06 local evidence awaits acceptance. See the [readiness results and release gates](implementation/location-serviceability-plan.md#loc-06-production-readiness--2026-12-01).

## 2026-12-01 — LOC-06 local evidence accepted

The user accepted the local verification results. Live readiness remains open pending approval of the postal source and verified coverage list, Google staging access, and migration Phase 05 acceptance before the GCP staging rehearsal.

## 2026-12-01 — Odoo eCommerce catalogue loaded locally

Read the five active LYOR Life product templates marked Publish to eCommerce, their variants and linked website images. The approved local catalogue-only replacement removed 88 unreferenced mock products and archived one referenced product. The backup contains 89 original rows. Seven carts and three order requests were preserved. Verified five public catalogue rows through the local API and checked the Book shelves gallery, rate and term in Chrome. Listings with missing rates show Rate on request. Warehouse availability and booking remain gated. See the [Phase 05 integration record](implementation/phase-05-integrations.md#local-catalogue-replacement--2026-12-01).

## 2026-12-01 — LYOR logo across storefront brand labels

Reused the existing LYOR mark beside the wordmark in desktop and mobile authentication and beside the branded labels on home, business, account and footer surfaces. The shared header and footer use the same brand components. Build, lint, TypeScript, unit tests, contract generation, documentation checks, 15 isolated legacy database tests, and 17 storefront Playwright regressions passed. Focused Chrome checks verified the logo loaded on desktop and mobile. This UI update adds no API or database changes. To roll back, revert the shared brand markup, its storefront call sites, and its stylesheet changes.

Extended the same logo to the sign-up invitation, sign-up copy, authentication disclosure and policies introduction. Desktop and mobile Chrome checks confirmed that the images load and the existing sign-up and demo sign-in controls work with their original labels. Web build, lint, type checks and documentation checks passed.

## 2026-12-01 — Versioned Odoo catalogue cutover to local FastAPI

- Added a timestamped Odoo template webhook, separate sale, rental and deposit values, final approval and active-state rules, product notification consent and saved-cart availability checks. The local Next.js storefront reads the FastAPI catalogue without mock fallbacks in its Odoo profile.
- Backed up the local LYOR database rows. Updated five Odoo listings and hid all five because Odoo reports first-level approval and an inactive Studio flag. Imported zero, skipped zero and deactivated zero additional mock products on apply. An unchanged snapshot replay skipped five. The original non-catalogue rows matched the backup. Chrome confirmed the empty catalogue, hidden template 1274 and three anonymously accessible images.
- Passed 109 FastAPI tests, 31 Playwright journeys, 15 isolated legacy database tests, build, lint, type checking, workspace unit tests and both contract generators. Odoo remained read-only. The local catalogue cutover awaits acceptance. Warehouse and stock reconciliation, tax allocation and broader sandbox checks remain open. See the [Phase 05 verification and restart commands](implementation/phase-05-integrations.md#versioned-publication-and-availability--2026-12-01).

## 2026-12-01 — Shared GCP staging preflight

Checked the requested `lyor-furniture-rental` project using the current Google Cloud CLI login. Project and billing reads were denied, and the Cloud Run Admin API was disabled. The deployment remains pending project access and verification of the intended credits account. See the [staging preflight](implementation/phase-06-gcp-staging.md#shared-staging-deployment-preflight).

The updated Google Cloud login verified the active project. The project has no billing link. Built and smoke-tested separate Linux images for Next.js and FastAPI against disposable PostgreSQL. The billing account, region and staging spend limit await confirmation before cloud provisioning.

## 2026-12-01 — Private Cloud Run storefront preview in Taiwan

Verified the updated billing link, published the staging images to Artifact Registry and deployed the private storefront to `asia-east1`. Verified authenticated HTTP 200 and anonymous HTTP 403. FastAPI staging safeguards passed the 93-test local Python run. The database approval remains pending, so the preview catalogue returns HTTP 503. See the [staging URL and access command](implementation/phase-06-gcp-staging.md#private-taiwan-storefront-preview).

## 2026-12-01 — GitHub Actions for Taiwan staging

Added a deployment on pushes to `main` after legacy and FastAPI verification. The workflow publishes commit-tagged images, checks the candidate storefront revision before routing traffic and uses a scoped Google Cloud federated identity. The local rehearsal passed 111 FastAPI tests, 31 browser journeys and 15 legacy database tests. Both image builds, API contract checks, workflow validation and rollout simulations passed. The first hosted deployment awaits the workflow merge. See the [CI/CD implementation and rollback steps](implementation/phase-06-gcp-staging.md#github-actions-deployment-on-main).

## 2026-12-08 — Odoo Studio catalogue webhook

Added standard Studio template notification support to the authenticated catalogue endpoint, using JSON-2 source reads and the existing versioned projection. Regenerated the FastAPI contract. The supplied archived template stayed hidden, and the regression verified approved variants and images, duplicate and stale handling, and upstream failure using mocks. Passed 112 FastAPI tests, 31 Playwright journeys and 15 legacy database tests. No migration or deployment was required. See the [source mapping, sender requirements and rollback steps](implementation/phase-05-integrations.md#studio-notification-reconciliation--2026-12-08).

Verified Cassie Dining Table template 3619, its four variants, and 17 variant-media links in the live Odoo database using read-only calls. A locally replayed notice imported the current approved listing into a disposable database. Its duplicate was skipped and the listing was visible with ordering unavailable. Variant-level price and media projection and Studio sender delivery remain open. No application code, Odoo records, or shared database records changed during the check. See the [Cassie evidence](implementation/phase-05-integrations.md#cassie-dining-table-source-verification--2026-12-08).

## 2026-12-08 — Durable Odoo galleries and variant catalogue

Added PostgreSQL media storage, a public-listing media route, variant-aware catalogue display, and a reconciliation command for missed notifications and media-only changes. The local sync processed eight Odoo templates and showed three approved listings. Chrome verified Cassie’s images, variant rates and deposits. Passed 112 FastAPI tests, 31 Playwright journeys and 15 legacy database tests. See the [catalogue pipeline, testing and rollback](implementation/phase-05-integrations.md#durable-catalogue-galleries-and-variant-data--2026-12-08).

## 2026-12-08 — Odoo storefront category mapping

Corrected `Living` and `Accessories` category projection and added regression coverage for category filtering and duplicate delivery. Reconciled Harnest Armchair in the local database and verified the Living Room storefront filter. Passed 19 isolated Odoo tests and published the verified API image to Artifact Registry. The hosted catalogue returned HTTP 503 during preflight while the FastAPI service and staging database remain pending. See the [category evidence and rollback](implementation/phase-05-integrations.md#odoo-web-category-projection--2026-12-08).

## 2026-12-09 — Staging FastAPI and initial Odoo catalogue

Verified the successful Cloud SQL staging migration and corrected the FastAPI revision's service identity. Authenticated database readiness returned HTTP 200 and anonymous requests returned HTTP 403. Ran the initial Odoo reconciliation and retried one failed template successfully. The staging API showed three approved pilot products and returned Harnest under Living, plus Cassie's four variants and a stored image. The hosted storefront proxy still returned HTTP 503. See the [staging deployment evidence](implementation/phase-06-gcp-staging.md#staging-database-private-api-and-first-odoo-import).

## 2026-12-09 — Storefront connection to the private staging API

Added Cloud Run identity tokens to server-rendered catalogue requests and the storefront API proxy. Verified catalogue, product variant and image responses in a tagged Cloud Run revision, plus the anonymous admin denial. Desktop and mobile Chrome checks passed. Promoted the verified revision and confirmed the three approved products and a stored image on the staging storefront. See the [configuration and rollback](implementation/phase-06-gcp-staging.md#connect-the-staging-storefront-to-fastapi).

## 2026-12-09 — Odoo publication and variant switches

Added the optional Odoo variant flag to the FastAPI contract and verified visibility and media transitions in the isolated database. The storefront now displays the picker even for one enabled variant and keeps template photos visible when variants are disabled. The updated GCP staging services and recurring reconciliation use current Odoo values. See the [approval rule and verification](implementation/phase-05-integrations.md#publication-and-variant-switches--2026-12-09).

## 2026-12-09 — GitHub Actions rollout for the full staging catalogue

Expanded the main-branch deployment workflow to update FastAPI, the storefront and the Odoo reconciliation job by image digest. Added authenticated API, catalogue and image checks and rollback of traffic and the job image. Actionlint, Bash syntax validation and nine mocked rollout scenarios passed. Granted the existing federated deployer access to the staging API and job using their existing runtime account. The live Odoo flags release was deployed manually. The hosted workflow awaits a merge to `main`. See the [staging rollout procedure](implementation/phase-06-gcp-staging.md#github-actions-rollout-for-the-api-and-odoo-job).

## 2026-12-09 — Odoo Active availability status

Added the `catalogueActive` response field and connected the home page, catalogue cards and product details to the Odoo Active checkbox. Verified Available display at zero checkout stock while preserving checkout eligibility checks. Deployed to GCP staging after desktop and mobile smoke checks. See the [source mapping and verification](implementation/phase-05-integrations.md#odoo-active-and-storefront-availability--2026-12-09).

## 2026-12-12 — Incremental Odoo reconciliation implemented locally

- Added FastAPI discovery and worker endpoints, Google OIDC and Cloud Tasks adapters, and the daily audit and manual replay modes. Migration `0008_odoo_incremental` adds six tables for checkpoints, discovery leases, observations, work, linked records and transient image staging. Existing catalogue media and product tables retain their schema.
- Added checksum-based image reuse and targeted conditional validation for Odoo product details in the Next.js server. The generated storefront contracts have no drift.
- Passed 120 FastAPI tests, 31 Playwright journeys, 15 legacy database tests, five web unit tests, lint, type checks, the production build, and both contract generators. The offline 20-image benchmark reused every unchanged binary and downloaded only the edited binary in the one-change case.
- Staging acceptance is pending. Verify live source field access, actual Scheduler and Cloud Tasks OIDC delivery, and billable usage before enabling the feature. See the [rollout and rollback runbook](implementation/odoo-incremental-sync.md).

## 2026-12-19 — Odoo catalogue release deployed to staging

- Promoted `lyor-staging-api-00011-wom` and `lyor-staging-web-00012-reh` to full staging traffic and updated the `lyor-staging-odoo-reconcile` job image.
- Verified API health, storefront readiness, three Odoo rental listings, catalogue flags and an HTTP 200 response for both the rental page and a stored product image.
- The updated full reconciliation job completed successfully in staging execution `lyor-staging-odoo-reconcile-4mn6p`.
- Incremental sync remains disabled. The five-minute full reconciliation schedule remains in use. Schema migration `0008`, Cloud Tasks and incremental scheduler activation remain pending.
- To roll back this release, route staging traffic to API revision `lyor-staging-api-00006-teg` and web revision `lyor-staging-web-00009-tex`. Restore the reconciliation job image to `fastapi@sha256:53d5976fbb1e0778d968bc08004a7e8ed36c6f1def088c16d812d4f73228f94e` from the `lyor-staging` Artifact Registry repository.

## 2026-12-19 — Rental-only storefront and phone sign-in screen

- Added a Next.js runtime flag for Buy, updated catalogue and cart navigation, and added the phone-only sign-in page with a return path to the guest cart.
- Added the signed-in rental enquiry draft using the configured mailbox. The draft lists eligible rental products, variants, quantities, tenures and the saved PIN.
- Kept the FastAPI contracts and database schema intact. OTP verification and automatic email delivery remain pending. See the [pilot flow and configuration](implementation/phase-05-integrations.md#rental-only-storefront-and-enquiry) for rollback.
- Passed 31 Playwright flows, 120 FastAPI tests, 15 legacy database tests and 5 web unit tests. Lint, type checks, production build, API contract generation and documentation checks also passed. Verified locally with disposable databases and a fictional enquiry address.

## 2026-12-19 — Figma sign-in layout restored for mobile-number entry

- Reused the existing Figma sign-in dialog, imagery, LYOR branding and responsive styles. The form accepts a mobile number and provides a Send OTP action with SMS delivery pending. Header, cart, checkout, account and direct sign-in share the dialog.
- No API or database changes. To roll back the layout, restore the previous Next.js revision. Verified the desktop and mobile dialog, cart retention, 31 Playwright flows, 120 FastAPI tests, five web unit tests, lint, type checks and the production build.

## 2026-12-19 — Odoo rental requests before inventory integration

- Active, published Odoo rentals with valid variants can be saved to the cart without rentable stock or a fixed source term. The guest cart collects a mobile number and PIN before sending the LYOR team a rental request.
- `POST /api/v1/rental-enquiries` revalidates the saved cart and sends a plain-text request through the configured Resend mailbox. There are no schema changes and no commercial order, stock reservation or payment is created. See the [pilot configuration and rollback](implementation/phase-05-integrations.md#rental-only-storefront-and-enquiry).
- Passed 122 FastAPI tests, 31 Playwright flows, 15 legacy database tests and five web unit tests. Build, lint, type checks, contract generation and documentation checks passed. The mobile smoke used mocked email delivery. After restarting local FastAPI, the live local cart accepted Nordic Bed, Harnest Armchair and Cassie Dining Table, and the test cart was emptied. Live mailbox delivery and the GCP rollout are pending.

## 2026-12-19 — Figma product cart controls deployed to staging web

- Updated [product-details.tsx](../apps/web/src/components/product-details.tsx) to keep rental tenure options visible when non-Odoo, non-pilot items change availability across PINs, and updated [loc01-verification.mjs](../tests/parity/loc01-verification.mjs) to pass `STOREFRONT_BUY_ENABLED=false` and `RENTAL_ENQUIRY_EMAIL` to the preview server. Added mobile button-dimension assertions in [marketplace.spec.ts](../tests/e2e/marketplace.spec.ts) and save-confirmation/focus-return unit tests in [product-variants.test.tsx](../apps/web/test/product-variants.test.tsx).
- Verified `npm.cmd run lint`, `typecheck`, `test` (6/6 web, 8/8 API unit), `test:db` (15/15), `contracts`, `contracts:fastapi`, `build`, `docs:check`, and `node tests/parity/loc01-verification.mjs` (122 FastAPI pytest tests, 31/31 Playwright journeys).
- Built and pushed `web:staging-20261219-cart-ui` (`sha256:9cacae9ee4d7e1a959ba4c2204f769c069e93ede0c7928972ac0a9121f84f06a`) and promoted `lyor-staging-web-00014-poy` to 100% traffic after smoke-checking `/api/health/ready`, `/noida/buy` redirect (`307 /noida/rent`), `/`, `/api/catalog?mode=rent&city=noida` (`3` Odoo listings), `/noida/product/odoo-live-3592` (`200`), and `/api/odoo-images/...` (`200 image/webp`).
- `lyor-staging-api-00011-wom` was kept in place; rebuilding `infra/Dockerfile.fastapi` locally failed TLS verification against `ghcr.io/astral-sh/uv:0.11.25` (`x509: certificate signed by unknown authority`). `LYOR_ODOO_INCREMENTAL_ENABLED`, `LYOR_STAGING_RENTAL_ENQUIRIES_ENABLED`, and migration `0008` remain disabled/pending. To roll back the web release, route traffic to `lyor-staging-web-00012-reh`.

## 2026-12-19 — FastAPI rental cart pilot enabled on staging

- Layered updated `apps/api/app`, `apps/api/alembic`, and `apps/api/alembic.ini` onto the cached `fastapi:odoo-incremental-20261212-r1` dependency image (matching the unchanged `pyproject.toml`/`uv.lock` from `2026-12-12`) to bypass the local `ghcr.io` TLS proxy error without modifying `infra/Dockerfile.fastapi`.
- Pushed `fastapi:staging-20261219-cart-ui` (`sha256:2cc50671c89e21542f4cca65e857fca6cff2316f1ac076e6f91cb48780c8c28b`), deployed tagged candidate `lyor-staging-api-00013-geq` with `LYOR_STAGING_RENTAL_ENQUIRIES_ENABLED=true`, verified ID-token `/api/v1/health` (`200`) and anonymous `401` on `/api/v1/catalog` and `/api/v1/cart`, then promoted to 100% traffic and removed the temporary tag.
- Verified live staging end-to-end through `https://lyor-staging-web-15040804081.asia-east1.run.app`: `/api/health/ready` (`200`), `PUT /api/cart` adding `odoo-live-3597` / variant `30221` (`200`, `lines=1`, `rev=1`) and clearing it (`200`, `lines=0`, `rev=2`), while `POST /api/quotes` remains `403`.
- `LYOR_ODOO_INCREMENTAL_ENABLED` stays `false`, migration `0008` remains pending, and Resend email settings (`LYOR_RENTAL_ENQUIRY_EMAIL`, `LYOR_RENTAL_ENQUIRY_FROM`, `LYOR_RENTAL_ENQUIRY_RESEND_KEY`) are not yet configured. To roll back, route API traffic to `lyor-staging-api-00011-wom` and web traffic to `lyor-staging-web-00012-reh`.
