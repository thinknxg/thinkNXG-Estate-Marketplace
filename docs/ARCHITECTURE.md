# Architecture

## 1. Source audit (thinkNXG Estate, `version-16`)

thinkNXG Estate (`thinknxg_estate`) was cloned and read before design: README, `docs/INTEGRATION_REPORT.md`,
`API.md`, `ADMINISTRATION.md`, `DEPLOYMENT.md`, `LOAD_TEST.md`, plus the DocTypes and services.
It is an operational property-management ERP for a single operator (or a small group of companies):

| Area | Source DocTypes (selection) |
|---|---|
| Portfolio | Property, Unit, Property Photo, Property Document, Property Amenity, Amenity, Property Owner, Property Settings |
| Leasing | Lease Contract, Lease Charge, Rent Schedule, Rent Installment, Post Dated Cheque, Security Deposit, Tenant, Tenant KYC Document |
| CRM | RE Lead, RE Deal, RE Agent, Lead Source RE, Site Visit, Site Visit Booking, Reservation, Commission Slab/Entry, lead scoring |
| Website | Listing, Listing Photo, Listing Inquiry, Property Enquiry, Property Wishlist, Saved Search, portal themes |
| Feeds | Listing Feed Settings (Bayut / Property Finder XML feeds) |
| Portals | Owner and tenant portals, service requests, announcements, owner statements |
| Messaging | WhatsApp settings/templates/logs, voice CRM, AI settings |

### What the marketplace reuses, and how

| Concept in Estate | Decision |
|---|---|
| Property / Unit records | **Not copied.** The connector reads them on the ERP site and sends a payload; the marketplace keeps its own `Marketplace Property Listing` with a source key. |
| Listing / Listing Photo (single-operator website listing) | Model reused as a pattern (photos as child table, cover, captions) but rebuilt for multi-tenant ownership, moderation, expiry and promotion. |
| Bayut / Property Finder feed publishing | The marketplace offers the same "publish to portal" experience, but via a signed push API with immediate validation instead of a polled XML feed. |
| RE Lead, Lead Source RE | **Reused on the ERP side.** Marketplace leads become `RE Lead` rows (source "thinkNXG Marketplace", unit of interest set), deduplicated by phone/email. |
| Property Wishlist, Saved Search | Same concepts, rebuilt for anonymous-to-registered visitors across many publishers, with alert frequency and channel. |
| Site Visit Booking | Mapped to `Marketplace Viewing` (marketplace side) and a comment/lead note on the ERP side. |
| Amenity, unit types, furnishing, statuses | Vocabulary aligned so the connector maps without translation tables; categories mapped via a configurable table. |
| WhatsApp Cloud API usage | Same approach (template messages via Graph API), separate settings in the marketplace. |
| Roles | Estate roles untouched. The marketplace adds Marketplace Manager / Moderator / Finance / Support / Member. |

Nothing in the source repository was modified. The marketplace app has no import dependency on
`thinknxg_estate`; the ERP half is the *Estate Marketplace* module inside thinkNXG Estate, which works with
Estate's own DocTypes.

### What was missing for a marketplace

Multi-tenant accounts and teams, publisher verification, moderation and fraud controls, search over
hundreds of thousands of listings across countries/currencies, monetisation (plans, quotas, credits,
promotions, payments, invoices), a public API for third-party ERPs, lead routing back to many ERPs,
SEO at scale and an RTL/Arabic public site. These were built new.

## 2. Two apps, two sites

```
 thinkNXG Estate ERP site                                  Marketplace site
 ┌───────────────────────────────┐   signed HTTPS (v1)    ┌────────────────────────────────────┐
 │ thinknxg_estate (unchanged)   │ ─────────────────────▶ │ thinknxg_estate_marketplace         │
 │  └ Estate Marketplace module  │  publish / unpublish   │  ERP Installation ─▶ Listing        │
 │  · Publication per Unit/Prop  │  feature / status      │  moderation · search · SEO          │
 │  · Lead Link (idempotency)    │ ◀───────────────────── │  Lead ─▶ Webhook Delivery (outbox)  │
 │  · RE Lead (+3 custom fields) │  lead.created webhook  │  pull_leads / ack_leads fallback    │
 └───────────────────────────────┘   or pull + ack        └────────────────────────────────────┘
```

## 3. Modules and DocTypes (51 here, plus 6 in Estate's marketplace module)

| Module | DocTypes |
|---|---|
| Marketplace Core | Settings, Location (tree), Property Category, Amenity, Listing Attribute (+ Value), Property Listing (+ Image, Document, Floor Plan, Amenity, Translation), Project (+ Unit Type), Listing Report, Listing Stat, Wishlist, Saved Search, Recent View, Exchange Rate, Campaign, Advertisement |
| Marketplace Accounts | Account (+ Member), Agent, Agency Branch, Verification Request (+ Document) |
| Marketplace Leads | Lead, Viewing, Rental Application |
| Marketplace Subscriptions | Subscription Plan (+ Feature, Price), Subscription, Order (+ Item), Payment, Payment Gateway, Invoice (+ Item), Coupon, Tax Rule, Credit Pack, Featured Credit Entry, Promotion Package, Promotion |
| Marketplace Integrations | ERP Installation, Sync Log, Webhook Delivery, API Usage |

The prompt's suggested list (Owner, Agency, Developer, ERP Customer…) is covered by **one
`Marketplace Account` with an account type** (Individual for owners/buyers/tenants, Broker, Agency, Developer, ERP Customer)
plus members, agents and branches. One owner model means one isolation rule, one entitlement path and
one billing path for every kind of publisher.

DocType JSON is generated from `scripts/generate_doctypes.py` (a small DSL); a unit test fails if the
JSON on disk drifts from the generator. Controllers are hand-written.

## 4. Services (`thinknxg_estate_marketplace/services/`)

| Service | Responsibility |
|---|---|
| `accounts`, `permissions` | Membership, roles in an account, staff check, permission query conditions |
| `entitlements` | Resolve plan + overrides + publishing permission → limits; `QuotaExceeded` / `FeatureNotIncluded` (HTTP 402) |
| `listings` | Lifecycle (Draft → Pending Review → Published → Expired/Archived/Suspended/Rejected), quota checks, expiry |
| `quality` | Completeness, duplicate fingerprint, scam phrases, price anomaly, perceptual image hash, auto-suspend on reports |
| `search` | Pluggable backend (`marketplace_search_backend`), SQL default, cached result pages with a version key |
| `locations` | Nested-set hierarchy, URL paths, breadcrumbs, counts |
| `erp_sync`, `integrations`, `webhooks_out` | Payload validation/upsert, authentication, rate limits, usage, outbox deliveries |
| `leads`, `notifications`, `messaging` | Lead capture, routing (round-robin), email / in-app / WhatsApp / SMS |
| `subscriptions`, `orders`, `payments/*` | Plans, lifecycle, server-side pricing, coupons, tax, fulfilment, invoices, gateways |
| `promotions` | Credit ledger (FIFO expiry), promotion activation/expiry, placement mirroring onto listings |
| `analytics` | Redis counters flushed into daily `Listing Stat` rows |
| `media`, `verification`, `saved_searches`, `seo`, `i18n`, `site`, `maintenance` | As named |

## 5. Listing ownership and the source key

ERP listings carry `source_key = <installation>:<doctype>:<name>` (unique index). Re-publishing updates the
current listing of that property; changing the source unit's availability takes it off the site with an
`off_market_reason`. A *Sold* or *Rented* listing is **Archived**, which is final: when the property is offered
again the archived listing gives up the source key (it becomes `<key>#<listing>`), a new listing is created and
linked to it through `previous_listing`, and everything that belongs to the old listing (leads, views, promotions,
analytics, comments) stays with it. The row lock on the current key serialises concurrent requests, and the unique
index guarantees one current listing per property;
revoking an installation unpublishes its listings ("Source Unavailable"). Leads, viewings, stats and
invoices are never deleted with a listing; published listings cannot be deleted at all (archive instead).

## 6. Search and scale

* Public visibility is a single indexed flag (`is_public`) maintained by the lifecycle, so every public
  query is `is_public = 1 AND …` on indexed columns (location lft/rgt subtree, category, purpose, price base).
* Prices are normalised into `price_base` / `annual_price_base` in the base currency using the exchange
  rate table (refreshed daily), so cross-currency price filters and sorts stay index-friendly.
* Result pages are cached in Redis keyed by parameters and a global version that bumps on listing change.
* Counters (impressions, views, clicks) are buffered in Redis and flushed every 10 minutes with
  `INSERT … ON DUPLICATE KEY UPDATE`; nothing writes to the DB per page view.
* `marketplace_search_backend` in `site_config.json` can point to another class with the same interface
  (e.g. OpenSearch/Meilisearch) without touching pages or APIs.
* Images are downloaded and thumbnailed (WebP) in background jobs; `/files/` URLs are CDN-friendly.

## 7. Website

`www/` pages with `website_route_rules`: `/buy|/rent|/commercial[/<location path>]`, `/search`,
`/listing/<slug>`, `/new-projects`, `/project/<slug>`, `/agents|/agencies|/developers`,
`/agent|agency|developer/<slug>`, `/compare`, `/pricing`, `/list-your-property`, `/about-us`, `/contact-us`,
`/register`, `/portal[/<section>]`, `/checkout/return`, `/mp-sitemap.xml`. A shared base template, Jinja
macros, one stylesheet (navy / teal / gold design system) and plain JavaScript (no build step beyond
`bench build`). Leaflet is vendored for maps; the tile server is configurable.
