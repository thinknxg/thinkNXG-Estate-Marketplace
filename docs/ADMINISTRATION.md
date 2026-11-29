# Administration

Staff work in Desk → **Marketplace** workspace (number cards: pending review, open reports, verification
requests, active listings, paid subscriptions, failing installations, …).

## Roles

| Role | Can |
|---|---|
| Marketplace Manager | Everything: settings, plans, packages, coupons, tax, locations, categories, accounts, overrides, installations |
| Marketplace Moderator | Listing moderation, reports, verification requests, account suspension |
| Marketplace Finance | Orders, payments (confirm manual payments, cancel), invoices, subscriptions, credit grants |
| Marketplace Support | Read accounts, listings, leads, logs; help publishers |
| Marketplace Member | Website role given to every registered user; no Desk access, no DocType permissions — everything goes through the portal APIs |

System Manager keeps full access. Website users opening `/app` are sent to `/portal`.

## Configuration

* **Marketplace Settings** — branding, languages, moderation rules (*Require Moderation*, *Auto-approve
  Trusted or Verified Accounts*), listing duration and expiry notices, image limits, duplicate and
  image-duplicate detection, suspicious keywords, auto-suspend threshold, free plan, grace days, invoice
  seller details, ERP posting, exchange rates, map tiles, SEO defaults (title suffix, meta description,
  *noindex* for staging), WhatsApp / SMS, API tolerance, webhook attempts/timeout, bulk size, rate limit.
* **Locations** — tree Country › State › City › Area › Community, with Arabic names, coordinates, slug
  (URL path skips the State level: `/rent/oman/muscat/qurum`), featured flag and image for the home page.
* **Property Categories** (segment Residential/Commercial/Land, bedroom relevance, icon, Arabic name),
  **Amenities**, **Listing Attributes** (extra configurable attributes per category).
* **Exchange Rates** (child table in settings, refreshed into listing price bases daily).
* **Email Templates** named `Marketplace: <Event>` (created on install, editable) for: New Enquiry,
  New Viewing Request, Enquiry Received, Property Approved, Property Rejected, Property Suspended,
  Listing Expiring, Listing Expired, Subscription Expiring, Subscription Changed, Payment Successful,
  Payment Failed, Featured Placement Activated, New Lead Assigned, ERP Sync Failed, ERP Sync Completed,
  Search Alert, Verification Decision, Team Invitation. The same events create in-app notifications;
  new leads and search alerts can also go by WhatsApp (Cloud API templates) and SMS.

## Listing moderation

Queue: *Marketplace Property Listing* filtered by status **Pending Review** (sorted by suspicion).
The form shows completeness, fraud signals (`suspicion_reasons`), duplicates and reports.

| Action (form buttons) | Effect |
|---|---|
| Approve | Publishes, sets expiry from the plan's listing duration, notifies the publisher (and ERP) |
| Reject | Requires a reason; publisher sees it in the portal; can edit and resubmit |
| Suspend | Requires a reason; off the site immediately; only staff can reinstate |
| Reprocess photos | Re-download/re-thumbnail and re-hash images |

Listings from verified or trusted accounts are auto-approved when *Auto-approve* is on and no fraud signal
fires. Changes to a published listing that alter price, title, description, location or photos send it back
to review when moderation is required ("Changed content needs review").

**Fraud and quality signals**: duplicate fingerprint (same pin/permit/title in another account), same photo
(perceptual hash) as another publisher's listing, scam phrases (configurable list), price far below
similar listings in the area, incomplete content. Reports (`Marketplace Listing Report`) from visitors are
queued; at *Auto Suspend Report Count* open reports the listing is taken down automatically.

## Accounts

`Marketplace Account` (Individual — owners, buyers and tenants; Broker — independent agents; Agency; Developer; ERP Customer):

* **Set status** Active / Suspended / Closed (suspension unpublishes listings and blocks publishing).
* **Assign plan** (with or without payment — e.g. enterprise contracts), **grant featured credits**.
* Overrides: max listings, featured credits, API requests per day, max agents, max installations.
* **Publishing Permission**: Plan Default / Granted / Blocked.
* Members and roles inside the account (Admin, Agent, Viewer), branches, agents.

## Verification

Publishers submit a **Verification Request** from the portal for the account (owner, agent, agency,
developer) or a listing, with private documents (ID, trade licence, brokerage licence, title deed,
authorization letter, …). Moderators **Approve**, **Reject** or **Ask for more information** with notes.
Approval sets the verified flag and badge; badges are never shown without an approved request. Documents
stay private files, readable only by staff and the submitting account.

## Integrations

* **ERP Installations** — status (Pending, Active, Suspended, Revoked), health, last seen, webhook URL,
  lead delivery mode, allowed IPs, usage. Suspend/revoke from the form.
* **Sync Log** — every API call; **Webhook Deliveries** — Pending / Delivered / Failed / Dead with retry;
  **API Usage** — per installation per day (requests, rejected, publishes, leads).

## Billing

Orders (Draft, Pending Payment, Paid, Failed, Cancelled, Refunded), Payments, Invoices, Subscriptions, Coupons,
Credit Packs, Promotion Packages, Promotions, Tax Rules, Payment Gateways. Finance confirms manual payments
from the Order form (*Confirm payment received*). See [SUBSCRIPTIONS.md](SUBSCRIPTIONS.md).

## Reports

Marketplace Revenue, Listings by Country, Lead Volume, Promotion Performance, ERP Integration Health.

## Scheduled jobs

| When | Job |
|---|---|
| every 2 min | Deliver due webhooks (backoff) |
| every 10 min | Flush analytics counters |
| every 15 min | Activate / expire promotions |
| hourly | Process pending images; installation health |
| daily | Expire listings, expiry notices, subscription lifecycle, saved-search alerts (daily), price base refresh, quality rescan |
| weekly | Saved-search alerts (weekly), purge old logs |

The scheduler and background workers must be running in production (see [DEPLOYMENT.md](DEPLOYMENT.md)).
