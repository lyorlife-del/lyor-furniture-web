# Product catalogue architecture

| Record | Owning system | Use |
| --- | --- | --- |
| Product template | Odoo | Product family, name, category and shared information |
| Product variant | Odoo | Stock-bearing item, attributes, barcode if used and Internal Reference |
| Product mapping | LYOR integration | Source, Odoo company, template ID and variant ID associated with a marketplace listing |
| Listing presentation | LYOR | Approved title, description, category, images and publication decision |

Use the source, company and variant ID as the integration identity. Use the approved Internal Reference as the commercial SKU. Verify its uniqueness across the scoped catalogue and preserve identifiers across product edits. A template can appear as one listing with choices or as separate listings after the catalogue owner confirms the presentation and compatibility with the existing LYOR variant contract.

Reuse the selected template and variant records. Keep the raw photos in ignored local storage during review. Copy approved images to the preview asset path and use Google Cloud Storage when the media deployment is approved. Check photo readability and product match, especially for variants with shared photos.

Publishing in LYOR requires a product mapping, approved media, an approved rental rate and a city mapping. Record the publication decision in LYOR. Configure Odoo eCommerce publication separately if that channel enters scope.

[Odoo product variants](https://www.odoo.com/documentation/19.0/applications/sales/sales/products_prices/products/variants.html)

## LYOR Life storefront projection

The local FastAPI projection uses one listing per Odoo template and keeps the numeric Odoo variant IDs as customer-selectable options. Odoo owns the Studio publish, final approval and active flags for these listings. The publish flag and final approval govern listing visibility. Active, published Odoo rentals in the cart city can be added with a valid variant before stock is integrated. The guest pilot emails a request to LYOR for availability, term, price and delivery confirmation. Commercial checkout still requires verified inventory and tax calculation. An inactive listing can retain a saved cart reference and offer product-specific notification consent.

FastAPI versions the PostgreSQL projection by Odoo `write_date` to skip replayed and stale updates. The projection retains sale price, monthly rental rate and security deposit as separate INR amounts. It keeps source tax IDs and verified tax metadata for reconciliation. Public media uses staged copies of approved Odoo website attachments so visitors can load them without an Odoo login. See the [Phase 05 local verification](../../implementation/phase-05-integrations.md#versioned-publication-and-availability--2026-12-01).

### Incremental catalogue projection

The private scheduler endpoint discovers templates, variants, gallery images and linked attachments by timestamp and record ID. It groups timestamps exposed at second precision and pages each group by ID. Each stream has a durable window and a ten-minute overlap. The same PostgreSQL transaction records the observations, queues affected templates and advances the checkpoint. The daily full audit covers records that vanish without a `write_date` change.

Cloud Tasks calls the private worker endpoint on the existing FastAPI service. PostgreSQL owns retries, delivery identity and the lease that fences writes. The worker fetches current source data again, checks source revisions, and stages changed image bytes in bounded transactions. Promotion compares the normalized projection and reuses verified checksums or references to existing blobs. The catalogue and media routes continue to determine access using the current published listing. Consent, quote, cart, checkout and stock semantics use the existing contracts.

The Next.js detail cache revalidates anonymous Odoo product representations with an ETag. FastAPI checks publication before returning a validator. Personalized queries and catalogue lists continue to read current data. The [implementation and staging runbook](../../implementation/odoo-incremental-sync.md) covers deployment and recovery.
