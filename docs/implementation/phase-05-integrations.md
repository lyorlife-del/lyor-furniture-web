# Phase 05 — Integration compatibility

## Entry

Phase 04 accepted and adapter owners approve applicable sandbox access.

## Odoo catalogue pilot

The user authorized proceeding to Phase 05 on 2026-11-25 and asked to verify actual Odoo furniture in the existing storefront first. The catalogue check reads selected product variants through Odoo 19 JSON-2. It identifies a variant by its SKU and numeric Odoo ID and checks for missing, duplicate, or out-of-scope rows. It performs no marketplace database writes. [Odoo 19 JSON-2 reference](https://www.odoo.com/documentation/19.0/developer/reference/external_api.html)

Supply the approved Odoo HTTPS URL, database, and a product-read key scoped to the relevant company. Select three to five furniture SKUs. Confirm the sources for monthly rental pricing, approved images, Noida publication, and stock or availability. Keep the key in the local process environment. Run this from `apps/api/` with the locked development environment:

```powershell
uv run --locked python -m app.integrations.odoo_catalog --sku YOUR-SKU-1 --sku YOUR-SKU-2
uv run --locked python -m app.integrations.odoo_catalog --product-id 30081 --product-id 30074
```

The check reads `LYOR_ODOO_URL`, `LYOR_ODOO_DATABASE`, and `LYOR_ODOO_API_KEY`. After checking the mapping, apply the reviewed catalogue projection to an isolated local preview database first. Compare the imported listing and detail page to the approved names, images, monthly prices, and Noida availability. Keep quotes, reservations, and commercial orders on the mock workflow during catalogue verification. Verify the projection can be reverted without affecting existing listings or operational records.

The Phase 05 catalogue check and its six tests are in `apps/api/app/integrations/odoo_catalog.py` and `apps/api/tests/test_odoo_catalog.py`.

The authenticated staging check on 2026-11-25 returned HTTP 200 for JSON-2 product and field reads. The local pilot spreadsheet SKUs returned zero matches. Five furniture candidates had images and empty Internal References. Those five were marked neither rentable nor published in Odoo. A separate rental-enabled sample included mattresses and curtains. Catalogue import and storefront verification await approved pilot product IDs or matching SKUs, monthly rates, and the Noida availability and publication mapping. The live check made no changes to Odoo or the marketplace database.

### Display-only preview

The ID lookup verified all five staging candidates using their Odoo variant IDs. A blank Internal Reference remains blank in the read result. The preview importer in `apps/api/app/integrations/odoo_preview.py` requires an explicit manifest pairing each approved variant ID with Noida, a category, approved description and monthly rate in paise, and image assets staged under `apps/web/public/images/`. Odoo supplies the product name. Preview listings have zero stock and cannot be reserved. The preview does not establish real Noida availability.

Run from `apps/api/`. Validate before applying. For apply mode use a freshly migrated disposable database named `lyor_test_odoo_*` on `127.0.0.1:5433`, the local test settings documented in Phase 02, and the same Odoo read credentials as the catalogue check.

```powershell
uv run --locked python -m app.integrations.odoo_preview "../../.data/odoo-noida-preview.json"
uv run --locked python -m app.integrations.odoo_preview "../../.data/odoo-noida-preview.json" --apply
```

The manifest is a JSON object with an `items` array. Each item specifies `odoo_id`, `category`, `city`, `monthly_paise`, `description`, and `images`. Applying creates or refreshes only the identified preview records. A conflicting listing rolls back the transaction. Roll back the preview by stopping its services and discarding the dedicated database.

Verification ran 45 Python tests on disposable PostgreSQL. The tests covered the variant-ID read, preview boundary, idempotent insert and update, rejection of a conflicting row, and compatible catalogue/detail responses. A Playwright check loaded the existing Noida rental page and verified the synthetic fixture's image, ₹530 monthly rate, detail navigation, and disabled cart action. No real listing was published.

### User-selected Odoo products

Odoo action 2967 opens `product.template`. The record numbers from its URLs must be resolved to variants before import. Direct variant lookup of some of those numbers returned unrelated products.

| Template | Product | Verified variant IDs |
| --- | --- | --- |
| 2880 | Axel Study Chair, Maxwell Black | 28112 |
| 2781 | Axel Study Table | 27148, 27149, 27150, 27151, 27152, 27153 |
| 3222 | Axel Study Table, Rosewood | 29664 |
| 3243 | Baltic Partition Rack, Brass/Rosewood | 29691 |
| 3501 | Bar Chair, Black Base/Beige | 30029 |

All five templates and ten variants were active in the authorized staging reads. All five templates had the rental and publication flags off, with zero linked rental pricing rules. The stock warehouse search found no records with Noida in the name. Confirm the actual servicing location. The pilot price list has generic Study Table and Study Chair tiers. Confirm which rates apply to these Odoo variants.

The five template WebP files were saved and decoded successfully under ignored `.data/phase05-odoo-assets/`. Templates 2781 and 3222 returned identical image content. The local selection file records template and variant IDs, image filenames and hashes, and empty approved rate and Noida availability fields. No Odoo rows or storefront listings were changed. Rollback for this preparation is discarding the staged local asset folder.

## Implementation

The [Odoo staging plan](../odoo/plan/implementation-plan.md) tracks catalogue, inventory and rental preparation. Product discovery and the preview importer are verified. The approved stock location, physical counts, variant choices and rental pricing must be configured and verified before real-product storefront acceptance.

Implement mock parity and adapter boundaries in `apps/api/app/integrations/`. Record IAM and tenant restrictions, Odoo 19 commercial mappings, Atlas task ownership, PMS references, and payment verification contracts in the architecture and decision records.

## Acceptance and rollback

Use synthetic fixtures to verify sandbox permissions, retry and replay, duplicate prevention, and reconciliation. Record the approved system owner and evidence for each enabled capability.

Keep a capability gated when its contract or controls are unverified. Reconcile any uncertain provider state by its durable external reference.

Record changed paths and actual commands and outcomes in the [implementation history](../DEVELOPMENT_CHANGELOG.md). Stop for phase acceptance.

### LYOR Life eCommerce catalogue selection

The requested source is `https://lyor-life.odoo.com`, separate from the earlier staging database. The read-only selection uses `product.template`, `active = true`, and the custom `x_studio_publish_to_ecommerce = true` filter. It returns the website name, description, dimensions, rental amount, term, currency reference, variant IDs, and website-image relation. Approval status is recorded for review. The custom checkbox still determines publication scope. References to currency, variants and website images must be resolved against the live account before projecting them. [Odoo 19 JSON-2 API](https://www.odoo.com/documentation/19.0/developer/misc/api/odoo.html)

From the repository root in PowerShell, use a product-read credential in the ignored root `.env` as `LYOR_ODOO_API_KEY`. The command defaults to the LYOR Life hostname and database name. For a deployment with an explicit database mapping, configure `LYOR_ODOO_DATABASE` in the same local file.

```powershell
Push-Location apps/api
.\.venv\Scripts\python.exe -m app.integrations.odoo_ecommerce --env-file ../../.env
Pop-Location
```

The command returns catalogue metadata and counts. It does not modify Odoo, PostgreSQL or the storefront. With `--prompt-key` it accepts the key without echoing. Use `--output` to write the snapshot under ignored `.data` and `--media-dir ../web/public/images/odoo-ecommerce` to include variants and linked website images. Media is staged under its source attachment ID and content hash.

#### Local catalogue replacement · 2026-12-01

The user confirmed the existing local database `127.0.0.1:5432/lyor` and catalogue-only cleanup. Authenticated reads verified five active templates with the custom publish field set. The live selection maps 14 active variants and three readable gallery attachments. Test P1, Test P2, NC Putty, Book shelves and Display Wall Panel all matched the filter. Book shelves uses its Odoo website display name, INR 5,000 monthly rate and three-month term. The remaining four rows have no positive rental rate and display Rate on request. Appliances map to the existing appliances category, Book shelves to storage, and the remaining unmapped rows are uncategorized. No product purchase price or warehouse stock was sourced. All five are display-only and have zero local stock.

The explicit local apply command takes a new backup path. It validates the snapshot and gallery hashes before connecting. It then locks the product catalogue, backs up the previous rows and performs the replacement in one transaction. It deletes only identifiable unreferenced mock catalogue fixtures and archives fixtures referenced by carts, quotes, requests or reservations. It refuses other destinations and conflicting unmanaged public rows. These commands run from `apps/api` in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m app.integrations.odoo_ecommerce --prompt-key --output ../../.data/odoo-ecommerce-live.json --media-dir ../web/public/images/odoo-ecommerce
$catalogueBackup = "../../.data/odoo-catalogue-before-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + ".json"
.\.venv\Scripts\python.exe -m app.integrations.odoo_ecommerce_apply ../../.data/odoo-ecommerce-live.json --env-file ../../.env --backup $catalogueBackup
```

The initial apply stopped before any mutation because the existing database uses WIN1252 and the JSON backup required UTF-8. The retry requested client-side UTF-8 conversion and committed five listings, deleted 88 unreferenced mock listings, and archived one referenced mock listing. The backup `.data/odoo-catalogue-before-20261201-122718.json` contains all 89 original products. Queries after the transaction confirmed seven carts, three order requests and zero reservations, the same counts as before. Chrome verified the exact Odoo rate at a different requested tenure, the three website images, the term, missing-rate handling and the absence of an add-to-cart action. The first browser attempt lacked the bundled Chromium executable. Installed Chrome worked after scoping the missing-rate assertion to the detail price.

This is a one-time local snapshot. Warehouse mapping, authoritative availability, commercial booking and sandbox integration acceptance remain pending. Odoo was accessed read-only.

The isolated regression run `1796108383867` passed 108 Python tests and all 31 browser journeys. The separate legacy database suite passed all 15 tests. Build, lint, type checks, unit tests, both contract generators, documentation and whitespace checks passed. The default Jest unit run passed eight tests and skipped its seven database-dependent cases. Existing Vite and Starlette warnings were retained. The regression used disposable databases so the fixture loader could not reintroduce mock products into the updated local database. A final Chrome check of the normal rental page rendered exactly the five imported listings.

#### Versioned publication and availability · 2026-12-01

The current local workflow uses the authenticated FastAPI route `POST /api/v1/webhooks/odoo/product-template`. Use a separate `LYOR_ODOO_WEBHOOK_SECRET` as its bearer credential. Keep the Odoo read credential in the API process under `LYOR_ODOO_API_KEY` if new events need enrichment. The local receiver does not configure a sender in Odoo. A template uses `odoo-live-<id>`. Its variants use their Odoo variant IDs and their verified Odoo display names when available. A PostgreSQL transaction serializes events for each template and records the UTC `write_date`. Replays and older events are skipped. Different data at the same timestamp returns HTTP 409.

A listing requires both the Studio publish checkbox and final approval (`approved`). The Studio active flag controls cart eligibility alongside stock and delivery. An inactive approved listing stays visible and offers product-specific notification signup. The signup stores consent locally and displays confirmation after the write succeeds. Outbound notification delivery remains a separate capability. Saved cart lines retain the product reference and show an unavailable state if the listing can no longer be ordered. Checkout revalidates the cart. Sale price, monthly rent and security deposit retain their independent Odoo values, including zero. Tax IDs and readable tax records are retained for reconciliation. Checkout for live Odoo products requires verified stock allocation and tax calculation.

The authenticated LYOR Life read found five active Odoo templates with the publish box checked. All five had `first level approved` and `x_studio_active = false`. Local apply updated five existing projections, imported zero, skipped zero and deactivated zero additional mock rows. The earlier archived mock reference remains in the database. The current command deactivates only matching mock fixtures and preserves all product IDs. The live template 1274 has eight variants (12335–12342), three website images, INR 1,200 sale price, INR 5,000 monthly rent, and a zero deposit. Final approval was missing, so its public detail and catalogue entries are hidden. Chrome verified the empty live catalogue and decoded all three staged images as an anonymous visitor. The source has no Internal Reference for these five templates. Variant labels were available. Two categories project to Appliances and 1274 projects to Storage. The other two listings lack a reviewed marketplace category mapping and retain the uncategorized state.

Verified the local database server as `127.0.0.1:5432/lyor` and schema `0006_odoo_catalogue`. The pre-change logical row backup is `.data/lyor-before-odoo-webhook-20261201-152905.json`. The catalogue and event ledger have a separate backup at `.data/odoo-approval-before-20261201-152930.json`. Compared every original non-catalogue row to the backup, including seven carts, three quotes, three order requests and three outbox rows. Next.js at port 3000 reads FastAPI at port 4164 with `ODOO_CATALOGUE_ENABLED=true`. The earlier web environment file is backed up at `.data/web-before-odoo-fastapi-20261201-153107.env`.

Use these PowerShell commands from the repository root to read a fresh Odoo snapshot, preview the exact local changes and apply them with a new backup. Review the preview before running the final apply. The earlier one-time replacement above is historical evidence.

```powershell
Push-Location apps/api
.\.venv\Scripts\python.exe -m app.integrations.odoo_ecommerce --prompt-key --release --output ../../.data/odoo-ecommerce-release.json --media-dir ../web/public/images/odoo-ecommerce
.\.venv\Scripts\python.exe -m app.integrations.odoo_backfill ../../.data/odoo-ecommerce-release.json --env-file ../../.env
$catalogueBackup = "../../.data/odoo-approval-before-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + ".json"
.\.venv\Scripts\python.exe -m app.integrations.odoo_backfill ../../.data/odoo-ecommerce-release.json --env-file ../../.env --apply --backup $catalogueBackup
Pop-Location
```

The local FastAPI process can be restarted with the ignored local configuration created for this check. Start Next.js in a separate terminal with `npm.cmd run dev -w @lyor/web`.

```powershell
Push-Location apps/api
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 4164 --loop asyncio:SelectorEventLoop --no-access-log --env-file ../../.data/odoo-local-api.env
```

Phase 05 still requires verified warehouse coverage, stock reconciliation, applicable sandbox integration checks and acceptance before GCP staging. The Delhi NCT and Gurugram coverage policy is recorded. The approved postal source and verified PIN coverage list are pending.

#### Verification

The isolated run `1796119759141` passed all 109 FastAPI tests and all 31 Playwright journeys. The webhook regression exercised the reference payload, first-level versus final approval, duplicate and stale events, exact monetary values, stock-gated cart additions, inactive saved carts, consent and unpublishing. The local live snapshot replay skipped all five records and made no catalogue changes. The separate legacy database run `1796120012084` passed all 15 tests. Build, lint, type checking, workspace unit tests and both contract generators passed. The restricted Windows type-check attempt could not write the ignored TypeScript build metadata. The permitted rerun passed. The workspace unit run skipped seven database-dependent Jest cases which passed in the dedicated database run. External stock, tax allocation, notification delivery and Odoo webhook sender verification are pending.
