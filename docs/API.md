# API reference

All endpoints are Frappe whitelisted methods under `/api/method/<dotted.path>`.
Responses use Frappe's envelope: `{"message": …}`.

## 1. ERP publishing API — `v1`

Base: `/api/method/thinknxg_estate_marketplace.api.v1.erp.<endpoint>` · `POST` · JSON body.
Used by thinkNXG Estate's marketplace module; any system that can sign requests may use it.

### Authentication

| Header | |
|---|---|
| `X-TNXG-Key` | Installation API key |
| `X-TNXG-Timestamp` | Unix seconds. Outside ± *Signed Request Tolerance* (default 300 s) → 401 |
| `X-TNXG-Nonce` | Unique per request (≤ 140 chars). **Idempotency key**: repeating a nonce returns the first response with `"replayed": true` |
| `X-TNXG-Signature` | `hex(HMAC_SHA256(api_secret, canonical))` |

```
canonical = METHOD + "\n" + PATH + "\n" + TIMESTAMP + "\n" + NONCE + "\n" + hex(SHA256(raw body))
```

`PATH` excludes host and query string. Reference implementation: `thinknxg_estate_marketplace/utils/signing.py`
(thinkNXG Estate carries a copy; both apps test the same signature vector).

Optional per-installation IP allow-list. Rate limit: *API Requests per Minute per Installation*
(settings) and the plan's daily request quota.

### Response

Success: `{"message": {...}, "api_version": "1"}`.
Error: `{"error": {"code": "...", "message": "..."}, "api_version": "1"}` with HTTP status:

| HTTP | code | Meaning |
|---|---|---|
| 401 | `unauthorized` | Missing/unknown key, bad signature, stale timestamp |
| 402 | `plan_required` | Plan does not include the feature (ERP publishing, bulk publishing, a package) |
| 402 | `quota_exceeded` | Active-listing quota, photo limit, credits |
| 403 | `forbidden` | Installation suspended/revoked, account not active, IP not allowed, record of another account |
| 404 | `not_found` | Unknown listing/source |
| 422 | `invalid_payload` / `invalid` | Validation failed; message lists the problem |
| 429 | `rate_limited` | Per-minute limit or daily quota |
| 500 | `server_error` | Logged in Error Log |

Every call is recorded in **Marketplace Sync Log** (operation, status, duration, source, listing) and counted
in **Marketplace API Usage** (per installation per day).

### Endpoints

| Endpoint | Body | Returns |
|---|---|---|
| `handshake` | `{"webhook_url"?, "lead_delivery"?}` | installation, status `Active`, account, entitlements, categories, amenities, promotion packages |
| `upsert_listing` | listing payload | `{ok, listing, status, is_public, url, created, changed, featured_level, expires_on, moderation_notes, warnings, error, error_code}` |
| `bulk_upsert` | `{"items": [payload, …]}` (≤ *Max Items per Bulk Request*, plan needs bulk publishing) | `{results: [...], ok, failed}` |
| `unpublish` | `{"source": {"doctype", "name"}, "reason"?}` | listing status |
| `feature_listing` | `{"source": {...}, "package": "<Promotion Package>"}` | promotion, credits spent, featured level |
| `listing_status` | `{"sources": [{"doctype","name"}, …]}` | `{listings: [...]}`: every listing of each source (history included) with `status`, `is_current`, `off_market_reason`, `previous_listing`, `url` |
| `pull_leads` | `{"limit"?}` | `{leads: [...]}` not yet acknowledged |
| `ack_leads` | `{"acks": [{"lead_uid", "erp_lead"}]}` | `{acknowledged: n}` |

### Listing payload

```json
{
  "source": {"doctype": "Unit", "name": "UNIT-00012", "property": "PROP-0003"},
  "transaction_type": "Rent",
  "rental_term": "Long Term",
  "category": "apartment",
  "title": "Sea-view two bedroom apartment in Qurum",
  "description": "<p>…</p>",
  "price": 650, "currency": "OMR", "price_period": "Per Month",
  "location": {"path": "oman/muscat/qurum"},
  "latitude": 23.616, "longitude": 58.48, "hide_exact_location": 0,
  "bedrooms": 2, "bathrooms": 2, "built_up_area": 140, "area_unit": "sqm",
  "furnishing": "Semi Furnished", "parking_spaces": 1, "completion_status": "Ready",
  "features": {"balcony": 1, "swimming_pool": 1},
  "amenities": ["Swimming Pool", "Gym"],
  "images": [{"url": "https://erp.example.com/files/u12-1.jpg", "caption": "Living room", "is_cover": 1}],
  "video_urls": ["https://…"], "virtual_tour_url": "https://…",
  "agent": {"email": "leasing@example.com", "full_name": "Leasing Desk", "phone": "+968…"},
  "available": true, "publish": true
}
```

Required: `source`, `transaction_type`, `category`, `title`, `currency`, `location`, and `price` unless
`price_on_request`. `location` is a path or `{"country", "state", "city", "area"}` (missing locations are
created only when *Auto Create Locations* is on). `available: false` takes the listing off the site with
`off_market_reason` (Sold / Rented). Images are fetched by the marketplace (HTTPS, public hosts only,
size and type checked). Full field list: docstring of `services/erp_sync.py`.

### Webhooks to the ERP

`POST <installation webhook_url>` signed the same way with the **webhook secret**; `X-TNXG-Key` carries
the installation ID. Events:

```json
{"event": "lead.created", "lead_uid": "…", "marketplace_lead": "MLEAD-…", "lead_type": "Viewing Request",
 "message": "…", "preferred_date": "2026-12-03", "preferred_time": "17:00 - 19:00",
 "contact": {"full_name": "…", "email": "…", "phone": "…"},
 "listing": {"marketplace_listing": "…", "source_doctype": "Unit", "source_name": "…", "title": "…",
             "url": "…", "price": 650, "currency": "OMR"},
 "utm": {"source": null, "medium": null, "campaign": null}, "delivery_uid": "…"}

{"event": "listing.status_changed", "marketplace_listing": "…", "status": "Published",
 "previous_status": "Pending Review", "is_public": 1, "notes": null,
 "source_doctype": "Unit", "source_name": "…", "url": "…", "expires_on": "2027-01-28"}
```

A 2xx response marks the delivery delivered; anything else is retried with backoff.

## 2. Public API (guest)

`thinknxg_estate_marketplace.api.public.*` — returns only public listing fields (no owner contact data;
phone/WhatsApp are revealed through `reveal_contact`, which is rate-limited and tracked).

| Method | |
|---|---|
| `search_listings` (GET) | Filters as on `/search`: `purpose` (buy/rent/commercial/all), `transaction_type`, `rental_term`, `segment`, `location` (path), `country`, `category`, `q`, `min_price`/`max_price` with `currency` and `price_basis`, `bedrooms`, `bathrooms`, `min_area`/`max_area`, `area_unit`, `min_plot`, `furnishing`, `completion_status`, `amenities`, features (`balcony`, `swimming_pool`, `garden`, `pet_friendly`, …), `parking`, `verified`, `featured`, `available_by`, `account`, `agent`, `project`, `new_projects`, map bounds (`north`/`south`/`east`/`west`), `sort` (relevance/newest/price_asc/price_desc/popular/area_desc), `page`, `page_size` |
| `map_points`, `count`, `cards`, `compare` | Map pins, live counts, listing cards by name, comparison data |
| `autocomplete` | Locations, listings, projects, publishers |
| `locations` | Children of a location |
| `plans` | Public plans by audience |
| `enquire` | Enquiry / viewing request / call-back (honeypot + timing + rate limit; creates a Marketplace Lead) |
| `report` | Report a listing or agent |
| `track`, `ad_click`, `reveal_contact` | Analytics events |
| `set_language` | `en` / `ar` |

## 3. Visitor API (signed-in users)

`api.visitor.*`: `register`, `create_business_account`, `toggle_wishlist`, `wishlist`, `saved_ids`,
`save_search`, `my_searches`, `update_search`, `record_view`, `recent_views`, `history`, `apply_to_rent`,
`upload_application_document`, `withdraw_application`, `cancel_viewing`, `me`.

## 4. Portal API (account members)

`api.portal.*` — every call resolves the caller's membership and role in the account
(`account` argument, default: the user's first account) and checks ownership of each record:
listings (`my_listings`, `get_listing`, `save_listing`, `listing_action`, `upload_image`, `update_images`,
`upload_document`), leads (`my_leads`, `update_lead`, `assign_lead`), viewings, applications, profile,
team (`team`, `invite`, `remove_team_member`, `save_agent`, `save_branch`), projects, verification,
promotions (`promotion_options`, `promote_with_credits`), integrations (`integrations_overview`,
`create_installation`, `rotate_installation`, `revoke_installation`, `retry_deliveries`), analytics.

## 5. Billing API

`api.billing.*`: `public_plans`, `billing_overview`, `quote`, `checkout` (server-side pricing — client
amounts are ignored), `confirm_payment`, `pay_order`, `change_plan`, `cancel_subscription`,
`resume_subscription`, `invoice_html`.

Payment provider webhooks: `POST /api/method/thinknxg_estate_marketplace.api.webhooks.payment?gateway=<Payment Gateway name>`.
