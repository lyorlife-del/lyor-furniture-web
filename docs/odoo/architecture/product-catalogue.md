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

The local FastAPI projection uses one listing per Odoo template and keeps the numeric Odoo variant IDs as customer-selectable options. Odoo owns the Studio publish, final approval and active flags for these listings. The publish flag and final approval govern listing visibility. The active flag, stock and the selected delivery location govern cart and checkout availability. An unavailable listing can retain a saved cart reference. A visible unavailable listing can capture product-specific notification consent.

FastAPI versions the PostgreSQL projection by Odoo `write_date` to skip replayed and stale updates. The projection retains sale price, monthly rental rate and security deposit as separate INR amounts. It keeps source tax IDs and verified tax metadata for reconciliation. Public media uses staged copies of approved Odoo website attachments so visitors can load them without an Odoo login. See the [Phase 05 local verification](../../implementation/phase-05-integrations.md#versioned-publication-and-availability--2026-12-01).
