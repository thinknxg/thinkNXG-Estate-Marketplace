# thinkNXG Estate ERP integration

The ERP side lives in thinkNXG Estate as the *Estate Marketplace* module (`thinknxg_estate/marketplace/`,
DocTypes in `thinknxg_estate/estate_marketplace/`). "Connector" below means that module.

Customers running **thinkNXG Estate ERP** publish their Units and Properties to the marketplace the way they
would publish to a portal feed, and receive marketplace leads in their Estate CRM.

## How it works

1. The customer has a marketplace account (any business type) on a plan that includes
   *thinkNXG Estate ERP Publishing* — or a staff-granted publishing permission.
2. In the marketplace **portal → Integrations**, they create an *ERP installation* (label + ERP site URL,
   `https://` required). The portal shows the **installation ID, API key, API secret and webhook secret
   once**; secrets are stored encrypted and never shown again (use *Rotate credentials* to replace them).
3. On the ERP site (thinkNXG Estate, *Estate Marketplace* module — built in, nothing to install) the
   **Marketplace Connector Settings** are filled in.
   *Test connection* performs a signed handshake: the installation becomes **Active**, the marketplace
   records the ERP webhook URL and returns the account's entitlements (shown in the settings).
4. On a Property or Unit form: **Marketplace → Publish for rent / Publish for sale / Sync now / Feature /
   Unpublish**. On the Property and Unit lists: *Actions → Publish to marketplace* (bulk; plan must include
   bulk publishing). Each published record gets a **Marketplace Publication** row (status, listing link,
   moderation notes, last error, overrides).
5. The marketplace validates the payload, creates or updates **its own listing** (unique source key), applies
   quotas and moderation, downloads the photos, and returns the listing status and URL.
6. When the source changes (`on_update` of Unit/Property with *auto sync*), the connector re-sends the
   payload if its hash changed. Price, details and photos update in place — no duplicate listing.
   A unit that becomes Occupied takes the listing off the website and **archives** it (*Rented*, or *Sold* for a
   sale offer); a sold property → *Sold*.
   **Offering the property again** (a new rental, a new sale) starts a **new listing**: an archived listing is
   history and is never reactivated. It keeps its enquiries, views, promotions and analytics, and the new
   listing links back to it (*Previous Listing*). Repeated publish clicks never create a second new listing.
   The ERP shows the status the marketplace reports for each listing, and keeps one *Marketplace Publication*
   per listing, so every earlier offer stays visible on the Property or Unit.
7. Enquiries, viewing requests and rental applications on ERP listings become **Marketplace Leads**, are
   delivered to the ERP by signed webhook (`lead.created`) and become **RE Leads**.
   If webhooks cannot reach the ERP (firewall), the connector pulls leads every 15 minutes and acknowledges them.

## Connector settings (ERP site)

| Field | |
|---|---|
| Enabled, Marketplace URL | e.g. `https://market.example.com` |
| API Key, API Secret, Webhook Secret, Installation ID | from the portal (secrets are Password fields) |
| Lead Delivery | Push, Pull, or Push and Pull |
| Default Transaction Type, Default Currency | used when a publication does not set them (currency falls back to the company currency) |
| Auto Sync | re-publish automatically when a published Unit/Property changes |
| Hide Exact Location | publish the area only, not the pin |
| Lead Source | `Lead Source RE` to set on created leads (installed as "thinkNXG Marketplace") |
| Default agent name / email / phone | contact shown on listings; matched to or created as an agent in the marketplace account |
| Category Map | ERP unit/property type → marketplace category slug |
| Location Map | ERP city (+ area) → marketplace location path |

## Payload mapping (connector → API v1)

| Marketplace field | Source |
|---|---|
| `source` | `{"doctype": "Unit" \| "Property", "name": …, "property": …}` |
| `transaction_type` | Publication → settings default (Sale / Rent / Lease) |
| `category` | Publication override → Category Map → built-in map (Studio, 1BR…4BR+, Penthouse, Shop, Office, Warehouse, Villa, Land …) |
| `title`, `description` | Publication overrides → Unit title / Property name, Property notes (a short description is generated when too short) |
| `price`, `currency`, `price_period` | Publication override → Unit/Property `annual_rent`; Per Year for rent, Total for sale |
| `location` | Location Map → `{country, city, area}` of the Property |
| `latitude`, `longitude`, `address` | Property |
| `bedrooms`, `bathrooms`, `built_up_area` (sqm), `furnishing`, `parking_spaces` | Unit (or Property) |
| `permit_number` | Property `rera_permit` |
| `completion_status` | Under Construction when the Property is Under Development, else Ready |
| `amenities` | Property amenities (names; unknown names are reported as warnings) |
| `images` | Property Photos for the unit plus property-level photos (max 40). **Private files are never sent.** |
| `available`, `off_market_reason` | Unit status Vacant/Reserved → available; Occupied → Rented; Property with a current lease → Rented; Sold → Sold |
| `agent` | Connector default agent |

Tenants, leases, owners, KYC documents, finance and private files never leave the ERP.

## Lead synchronisation

* Every marketplace lead has a UID. The connector stores a **Marketplace Lead Link** (unique on UID), so a
  lead delivered twice (webhook retry, webhook + pull) creates one RE Lead.
* A lead whose mobile or email matches an open RE Lead is added to that lead as a comment instead of
  creating a second one (`matched_existing`).
* The RE Lead gets `unit_of_interest` (for Unit listings), the lead source, interest type (Buy for sale
  listings, Rent otherwise), the enquiry text, preferred viewing date and the listing URL, plus the custom
  fields `marketplace_lead_uid` and `marketplace_listing_url`.
* Webhook deliveries are an outbox on the marketplace (`Marketplace Webhook Delivery`): retried with
  exponential backoff every 2 minutes up to *Webhook Max Attempts*, then **Dead** (visible and retryable
  in the portal). Installation health (Healthy / Degraded / Failing) is computed hourly.
* Status changes (approved, rejected with notes, expired, suspended) are pushed as `listing.status_changed`
  and shown on the Publication.

## Revoking

Revoking an installation (portal or desk) unpublishes its listings with reason *Source Unavailable* and
rejects further requests. Leads and history are kept. A revoked installation cannot be reactivated; create a new one.

## Troubleshooting

| Symptom | Check |
|---|---|
| `401 unauthorized` | API key/secret pasted correctly; server clocks within *Signed Request Tolerance* (default 300 s); a proxy is not rewriting the path |
| `402 plan_required` / `quota_exceeded` | Plan lacks ERP publishing / bulk publishing, or the active-listing quota is used up |
| `422 invalid_payload` | `last_error` on the Publication lists missing fields (category, location, price) — fix mapping or overrides |
| `429 rate_limited` | Per-installation per-minute limit; bulk requests count once |
| Photos missing | Photos must be public files reachable from the marketplace over HTTPS |
| No leads arriving | Installation health, Webhook Deliveries (Dead?), ERP firewall; switch to *Push and Pull* |
