# Product Intelligence & Local Discovery

## Purpose

Kidareh is a local-first physical-store discovery marketplace. This feature adds a canonical product layer without turning the product into an online checkout or delivery platform.

## Data model

- `catalog_products` is the curated, shared identity of a product/model/variant.
- `listings` remains the seller-owned offer: price, stock state, quantity, location and description.
- `listing_product_matches` links one seller listing to one canonical product.
- Seller-submitted matches remain `pending`; only platform-reviewed `approved` matches are included in public comparisons.

This separation prevents similarly named listings from being silently treated as identical products.

## API

- `GET /api/catalog/products?q=&category=&city=&limit=`: search active canonical products and summarize approved offers.
- `GET /api/catalog/products/{id}/offers?lat=&lon=&radius_km=&sort=`: list approved in-person offers with price, seller-reported availability, freshness, store address/hours and computed distance.
- `GET /api/catalog/listings/{listing_id}/match`: show the listing owner's current match and review state.
- `GET /compare`: buyer-facing catalog search and physical-store comparison page.
- `GET /admin/catalog`: platform admin screen for canonical product creation and match review.
- Seller dashboard cards provide a product-match submission workflow.
- `POST /api/catalog/products`: platform super-admin creates a canonical product.
- `POST /api/catalog/listings/{listing_id}/match`: listing owner submits a product match for review.
- `GET /api/admin/catalog/matches`: platform super-admin reviews pending matches.
- `PATCH /api/admin/catalog/matches/{match_id}`: platform super-admin approves or rejects a match.

## Ranking and freshness

Offer sorting is explicit and reproducible:
- `price`: lowest price first.
- `distance`: nearest store first (when coordinates are supplied).
- `freshness`: newest seller price update first.
- `stock`: newest seller inventory update first.
- `recommended`: seller-reported in-stock status, inventory freshness, price freshness, distance and then price.

Price and inventory freshness are tracked independently. Each is reported as `fresh` (up to 24 hours), `recent` (up to 7 days), `stale` (older) or `unknown`. Updating quantity refreshes inventory freshness without falsely refreshing the price timestamp. Freshness is not proof that the item is still physically available: seller-entered availability remains a claim; a future verification workflow should add check-in events and penalties for repeatedly inaccurate stock.

## Safety and scope

- Public comparisons include only approved product matches, in-person stores and listings not marked out of stock.
- A seller can only submit a match for a listing owned by their account or store.
- Match submissions are moderated before they influence public comparison.
- No payment, checkout, delivery or completed-sale claim is added.
- Distance uses straight-line Haversine distance, not road travel time.
- Public endpoints intentionally do not expose seller phone numbers; use existing contact and messaging flows.

## Operational requirements

Migration `0007_product_intelligence` is PostgreSQL-only. Run the normal Alembic migration process on a verified Preview database before Production. Do not run schema migrations against Production until Preview/Production database separation and backup/restore rehearsal are confirmed.

## Next product steps

1. Build the seller UI to select a canonical product and submit a match.
2. Build the admin review UI for the pending match queue.
3. Add a buyer-facing comparison section on product pages.
4. Add periodic seller stock confirmation and stale-offer demotion.
5. Measure no-result searches, offer freshness, contact starts and seller update retention before scaling cities.
