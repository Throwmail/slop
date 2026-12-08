# Budget Bulk GR

A public, no-install comparison site for Sklavenitis, Lidl and AB. Rank foods by protein per euro and calories per euro, group equivalent foods, and inspect evidence.

## Website
https://throwmail.github.io/slop/

## Architecture
- `main`: code, UI, reviewed label evidence registry.
- `data`: persistent generated SQLite master database, compact Open Food Facts index (once imported), validated products.json.
- Refresh Budget Bulk data: scheduled daily prices and refresh after successful nutrition import; manual runs are price-only.
- Import Greek nutrition index: scheduled monthly, manually runnable, also started on creation; downloads the complete export locally, extracts candidates and commits the compact index. Both state writers share a concurrency group.
- Publish Budget Bulk website: reads the validated data branch and deploys a static site. No external nutrition queries.
- Failed data refreshes do not replace the site. No user data or secrets are stored.

## Source feasibility audit (2026-12-08)
| Source | Finding | Status |
| --- | --- | --- |
| [PosoKanei archive](https://github.com/spyrosavl/posokanei) | Last inspected snapshot 2026-11-18: 10,334 product codes. Records include shop price, timestamp, weight unit, category IDs, photo URL. Previous build found no exposed source barcodes. | Working fallback, stale; not complete retailer catalogues |
| [PosoKanei](https://posokanei.gov.gr/) | Public-facing barcode search and undocumented underlying endpoints reported by third-party clients. Bulk access/redistribution conditions and actual live response not verified. Catalogue cap requires category pagination. | Investigate permission and low-volume access before bulk ingestion |
| [Open Food Facts](https://world.openfoodfacts.org/data) | Bulk CSV available, no dedicated Greece export according to OFF help. Local scan extracts Greece-tagged, Greek-script and Greek-prefix candidates, not an exhaustive Greek market catalogue. | Import implementation added; first import not verified |
| [Sklavenitis](https://www.sklavenitis.gr/) | Online product catalogue, some structured nutrition tables and package photos. | Bulk discovery, permissions, extraction and coverage not yet validated |
| [AB](https://www.ab.gr/) | Online catalogue, pricing may vary by postcode/fulfilment. | Adapter and access not yet validated |
| [Lidl](https://www.lidl-hellas.gr/) | Public weekly promotions; no confirmed complete Greek grocery catalogue. | Adapter and access not yet validated |
| Manufacturer sites and labels | Evidence may include nutrition, package weight, serving basis and barcode. | Reviewed label registry works in code; automatic extraction not built |

Do not bypass site access restrictions. Verify source terms, permitted reuse, location-specific pricing and data freshness before enabling new bulk sources. The archive describes its price data as belonging to the original providers; redistribution permission has not been independently established. Open Food Facts data is ODbL 1.0; retain attribution and make derivative database data available under the applicable license. Images remain external evidence links; do not republish without permission.

## Next gates
1. Confirm first daily refresh and Pages deployment succeed.
2. Run nutrition import once; inspect actual record counts, matches and runtime. Never claim a successful match from the presence of a name alone.
3. Audit food classification, package/drained weights, multipacks, per-100g/per-100ml basis, and price/date plausibility with real samples.
4. Establish permitted direct retailer sources; discover full available catalogues, ingest explicit shop/region/offer conditions.
5. Extract structured nutrition tables, store exact product/evidence pairs; review photos and OCR separately before accepting values.
6. Measure coverage per retailer and add verified-vs-estimated ranking filters, richer price history and basket tools.

## Reviewed labels
Use reviewed_labels.json keyed by source product ID. Entry must include exact product_name, basis (100g or 100ml), protein, kcal, HTTPS source_url, reviewed=true. Do not mark unreviewed OCR as verified. Retain the original evidence.

## Tests
Run `python pipeline.py test`. Daily pipeline also checks SQLite integrity, nonempty ranked output and coverage regressions before publishing. Initial tests are limited and not an end-to-end accuracy guarantee.

## Attribution
Price source: PosoKanei and its public archive, with original provider attribution. Nutrition source: Open Food Facts ([ODbL](https://opendatacommons.org/licenses/odbl/1-0/)) or explicitly labeled generic estimates/reviewed evidence. No guarantee of stock, local prices, offers or comprehensive catalogues.
