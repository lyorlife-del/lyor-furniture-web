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

#### Studio notification reconciliation · 2026-12-08

The same bearer-protected endpoint accepts a standard Studio notification for `product.template`, including action `Send Webhook Notification(#4610)`. Use `_id` as the template identifier. If the notice also includes `id`, the values must match. The receiver reads the current source row with archived records included. The notice can omit the current modification timestamp, approval status, variant IDs and media details because the receiver obtains them through JSON-2. An unavailable read produces HTTP 503 and leaves the existing catalogue projection intact.

A source-archived template is hidden. A source-active template requires the Studio publish flag and final approval to be listed. Published templates use the verified variant IDs and display names, website image attachments, category mapping, template rental rate and deposit. Zero prices do not imply a purchasable rental. The database transaction keeps the stable projection ID, retains stock and historical references, and rejects stale updates through the existing version ledger. A source record that cannot be read, including a possible hard delete, requires source reconciliation. New images use the existing local media path. Shared media delivery and variant-level custom fields remain separate release work.

Standard Odoo 19 Studio delivery sends JSON without an Authorization header and has a one-second response timeout. The receiver requires the existing bearer secret. For a live sender, use an approved authenticated sender or a relay that can validate the sender, acknowledge quickly and retry delivery with the bearer header. The API uses a separate read-only Odoo credential for reconciliation. [Odoo 19 webhook sender source](https://github.com/odoo/odoo/blob/19.0/odoo/addons/base/models/ir_actions.py#L954-L994)

The regression in `apps/api/tests/test_odoo_webhook.py` uses the provided template 795 payload and mocked Odoo JSON-2 responses. The screenshot’s dining template and variant illustrate the desired mapping independently of that payload. No live sender, stock, order, or deployment changes are part of this step.

The disposable run `1796709959520` passed 112 FastAPI tests and 31 Playwright journeys. The focused Odoo suite passed 18 tests and the separate legacy database suite passed 15. Build, lint, type checks, workspace unit tests, contract generation and documentation checks passed. To roll back the receiver code, revert the route handler, event resolver, generated FastAPI contract and related tests. The schema and existing projection IDs require no migration rollback.

#### Cassie Dining Table source verification · 2026-12-08

Authenticated JSON-2 reads verified database `lyor-life` and template `3619` on LYOR Life Odoo. The initial source read showed Draft with Publish to eCommerce off. The local replay and a subsequent source read observed Approved and Publish to eCommerce on at revision `2026-12-08T06:32:22Z`. The Odoo record is active, the Studio active flag is off, and the web category is Dining. The INR template sale price is ₹1, template monthly rent and deposit are ₹0, and the template website attachment relation is empty.

| Variant ID | Variant | Monthly rent | Deposit | Extra variant media records |
| --- | --- | --- | --- | --- |
| 30255 | 6 seater, Brown | ₹1,200 | ₹2,400 | 5 |
| 30256 | 6 seater, Green | ₹1,200 | ₹2,400 | 6 |
| 30257 | 8 seater, Brown | ₹0 | ₹0 | 2 |
| 30258 | 8 seater, Green | ₹0 | ₹0 | 4 |

The variant amounts come from `x_studio_variant_rental_subscription` and `x_studio_variant_security_deposit`. Extra variant images use `product.product.product_variant_image_ids` and point to `product.image`. The read verified the relations and amounts. The current website projection uses template-level amounts and template attachments, so projecting Cassie’s priced variants and their media requires additional mapping. The sender or relay test also remains open. No Odoo record was changed.

The actual-source replay used disposable PostgreSQL and a local ASGI client. An unsigned notification returned 401. The authenticated notification resolved the live source and imported `odoo-live-3619` with all four variant IDs. The duplicate returned `skipped` and the version ledger contained one row. Public product detail returned 200 in the disposable preview. The projection remained inactive for ordering and had zero stock. The resolver found zero template website images. The variant media check counted linked records without downloading their image bytes. Studio delivery to a deployed environment was outside this test.

For the local storefront, restarted FastAPI on port 4164 and synced template 3619 into the local catalogue. The webhook and product detail each returned HTTP 200. The Next.js rentals page rendered Cassie with four variants, unavailable ordering, and zero template images. The Cloud Run project lists the storefront in Taiwan and has no Cloud SQL instance listed. The hosted API and database rollout remain separate.

#### Durable catalogue galleries and variant data · 2026-12-08

Studio notices accept both numeric action IDs and `#NewId_4610`-style IDs. The receiver reads the current template rather than trusting the notice fields. An active template with `x_studio_publish_to_ecommerce` checked is synced. Final website approval remains the public display gate, and unchecking the field or archiving the template hides it. Studio Active still affects ordering separately from the public listing.

With `x_studio_variant` enabled, the resolver loads all active variants. It uses each variant’s Studio name, description, dimensions, rent and deposit, its main variant image, and linked `product.image` rows. An unchecked variant flag produces one base option when Odoo supplies an active variant. Template website attachments and standard product images are included, with the main template photo used when no template gallery is configured. The template card can use variant photos if the template has no photo.

Alembic revision `0007_odoo_images` adds `odoo_catalogue_images`. It stores raster bytes and MIME types by product and SHA-256 digest. Fetches validate product ownership, image format, bounded file and gallery sizes, and the template revision. The transaction commits the catalog projection, variant details, media and revision together. A failed fetch leaves the prior projection visible. A duplicate skips the write. Media-only changes reconcile at the same template timestamp when the current-source projection differs. The Next.js proxy streams images for public listings and unpublishing removes their public access.

Run `python -m app.integrations.odoo_reconcile --template-id 3619` with the FastAPI environment to reconcile one template. Omit the ID for one full reconciliation of published Odoo and previously tracked templates. The command supports a scheduled job for missed webhooks and edits made directly on variants or media. Live delivery still requires the authenticated Studio relay or a scheduler, the deployed FastAPI service, and migrated Cloud SQL. The API key belongs on the FastAPI service or reconciliation job.

The variant values are catalogue display data. Odoo checkout, authoritative stock allocation and native sender verification retain their separate release gates. For rollback, revert the code and keep populated media rows. The new migration blocks downgrade of a populated image table.

Disposable verification `1796715570357` passed 112 FastAPI tests and 31 Playwright journeys. The focused Odoo suite passed 18 tests, including a 20-image gallery, binary responses, a same-revision image update, duplicate handling, variant flag changes, and hiding an archived product. The separate legacy database suite passed 15 tests. Build, lint, type checks, unit tests, both contract generators and documentation checks passed after correcting a frontend variant typing error.

Applied the additive migration to the existing local demo database and reconciled eight live Odoo templates with read-only source calls. Three approved products became visible. Cassie uses 13 unique image blobs across its product and variant galleries. Chrome verified the listing card, switching between Cassie variants, image decoding, ₹1,200 rent and ₹2,400 deposit for the priced variant, and Rate on request for an unpriced variant. No Odoo record or hosted infrastructure changed.

#### Odoo web category projection · 2026-12-08

Odoo returned `Living` for Harnest Armchair (3597). The earlier mapper recognized `Living room` and fell back to `uncategorized` for `Living`, which the storefront displayed as Other. The resolver now maps both spellings to `living` and maps `Accessories` to `accessories`. Reconcile an existing listing by template ID to update its category at the same Odoo revision. A repeat reconciliation skips the unchanged projection.

Read-only Odoo calls confirmed that Nordic Bed, Harnest Armchair and Cassie Dining Table were all approved and published, so all three appear under All rentals. A single-template reconciliation updated Harnest in local PostgreSQL. The Living Room filter returned it through FastAPI and the Next.js page rendered it with HTTP 200. This correction adds no API contract or database schema changes. To roll back, restore the previous mapper and reconcile any affected template again.

The isolated Odoo suite passed 19 tests. A Linux FastAPI image passed its category smoke check and was published to the Taiwan Artifact Registry as `fastapi:odoo-category-20261208` with digest `sha256:379e9b061b74d708f8064561d53f0d09529dfb498e326efb6d4ee75c92bba925`. Cloud Run lists the web service only, and the project Cloud SQL inventory is empty. The hosted catalogue proxy returned HTTP 503. Serving and verifying the image still requires the approved staging database and FastAPI rollout in [Phase 06](phase-06-gcp-staging.md).

#### Publication and variant switches · 2026-12-09

The staging webhook reconciles Odoo's current template for both Studio notification formats. A template is public when the source is active, `x_studio_publish_to_ecommerce` is true and final website approval is `Approved`. An unchecked publish flag or withdrawn approval hides the product from catalogue and detail queries and revokes its image URLs. The existing publication gate keeps the five first-level-approved templates private even though their publish boxes are checked. The scheduled job reconciles previously tracked templates to process unpublishes as well as new publications.

For Odoo products, catalogue and detail responses include `variantsEnabled`. A checked `x_studio_variant` exposes active options and their media. The detail picker also displays a single enabled option. When unchecked, the API keeps the base option for existing consumers and the storefront hides the picker and variant photos while showing template photos. No schema migration was required. `ProductEvent` accepts `x_studio_variant` as an optional boolean for normalized notifications.

The isolated regressions cover publish off and back on at the same source timestamp, duplicate handling, base and variant image responses, and a single active variant. Passed 113 FastAPI tests, 31 Playwright journeys and three web unit tests. The staging API used the current Odoo values when a normalized payload sent stale flags. It returned 404 for a first-level-approved product, 401 for a missing webhook bearer, and 400 for availability interest without consent. A read-only source check confirmed template 795 is unpublished in Odoo and its staging product endpoint returned 404. Desktop and mobile Chrome checks verified a real variant image switch. See the [staging deployment and recurring sync](phase-06-gcp-staging.md#odoo-publication-and-variant-updates).

#### Odoo Active and storefront availability · 2026-12-09

The catalogue and detail APIs expose `catalogueActive` on Odoo products, reflecting `product.template.x_studio_active`. The home, catalogue and detail UI use it to show Available or Currently unavailable. An active product without confirmed checkout stock offers a delivery availability enquiry. Cart and checkout continue to validate `available` using stock and serviceability. Publication and final website approval still control whether the listing is visible.

The existing Odoo reconciliation updates the projected Active flag. No database migration is required. Regressions cover toggling the Active value while a listing stays published, displaying Available at zero checkout stock, and keeping checkout controls gated. The GitHub rollout smoke check also verifies the presence of the boolean on Odoo listings.

### Rental-only storefront and enquiry

1. Leave `STOREFRONT_BUY_ENABLED=false` in the Next.js runtime. The storefront hides Buy navigation and purchase options, redirects old buy collection URLs, and shows rentals for buy-mode product and search links. Customers with saved purchase lines can remove them explicitly.
2. Select a preferred rental term, variant and quantity on an active, published Odoo listing and add it as a guest. Cart eligibility uses the catalogue’s Active value and a valid variant. Inventory and pricing are confirmed by the LYOR team after the request. Inactive listings keep their notification or delivery availability action.
3. Submit the Odoo rental request from the cart with a contact number and delivery PIN. This guest flow is available while SMS verification is pending. The existing Figma sign-in dialog remains available for account access. FastAPI validates the current cart revision, product publication, activation and selected variants before sending the request.
4. Configure `LYOR_RENTAL_ENQUIRY_EMAIL`, `LYOR_RENTAL_ENQUIRY_FROM` and the Secret Manager-backed `LYOR_RENTAL_ENQUIRY_RESEND_KEY` on FastAPI. Use a verified sender address for Resend. FastAPI emails the products, variant names, quantities, preferred rental terms, number and PIN to the team mailbox. The customer sees a receipt after the provider accepts the email. The provider’s idempotency window covers retries with the same cart revision and contact details. The request does not create a reservation, payment or ERP order. [Resend email API](https://resend.com/docs/api-reference/emails/send-email)

This update adds `POST /api/v1/rental-enquiries` and requires no database migration. Staging deployment requires explicitly enabling `LYOR_STAGING_RENTAL_ENQUIRIES_ENABLED=true` on FastAPI. The staging proxy then allows cart writes for Odoo rentals and requests sent to the configured LYOR mailbox. To disable the staging pilot, set that flag to `false`. To restore previous behaviour locally, revert the matching frontend and API changes. Existing carts remain stored, and the regular demo checkout and email draft retain their existing configuration.

#### Incremental catalogue synchronization · 2026-12-12

The [incremental sync implementation](odoo-incremental-sync.md) introduces durable discovery checkpoints, per-product retries, image checksum reuse and conditional storefront detail validation. Migration `0008_odoo_incremental` adds the sync tables. Existing production-facing contracts use the same publication, stock, pricing, variant and consent rules. The feature is disabled until its staging prerequisites and rollout are approved.

Passed 113 FastAPI tests, 31 Playwright journeys and five web unit tests. Staging desktop and mobile checks matched the source flags. Odoo showed Active unchecked for Harnest Armchair and Cassie Dining Table. Nordic Bed had Active checked and Publish to eCommerce unchecked, and its staging detail API returned 404. See the [staging revisions](phase-06-gcp-staging.md#odoo-active-status-on-the-storefront).
