# Security

## Isolation model

* Every business record carries an `account` (listing, agent, branch, project, lead, viewing, application,
  order, invoice, subscription, promotion, credit entry, installation, logs).
* Website users get **no DocType permissions**. The portal and visitor APIs resolve the caller's membership
  (`accounts.require_member`) and role in the account, and check that every record touched belongs to that
  account (and, for agents, to them). Passing another account's name returns *not permitted*.
* `permission_query_conditions` and `has_permission` hooks on all account-scoped DocTypes add a second
  layer: a non-staff user who reaches Desk or a generic API still only sees their accounts' rows; wishlists,
  saved searches and recent views are limited to their own user.
* ERP installations act only for their own account; an upsert for a source key owned by another
  installation or account is refused.
* Integration tests cover cross-account access (listings, leads, installations, documents).

## Public data

Public endpoints and pages read only listings with `is_public = 1` and an explicit list of public fields.
Owner and agent phone numbers are not embedded in pages; *Call* / *WhatsApp* reveal them through a
rate-limited, logged endpoint. Lead contact details in the portal follow the plan's lead visibility.
Internal fields (source key, payload hash, fingerprints, suspicion reasons, ranking) are stripped from portal
responses. Portal, checkout and API paths are `noindex` and excluded from the sitemap and robots.

## Secrets

* API secrets, webhook secrets, payment gateway keys, WhatsApp tokens are Frappe **Password** fields
  (encrypted with the site's `encryption_key`). Installation secrets are displayed **once** at creation or
  rotation and never returned again.
* No credentials in the repository, fixtures or `site_config` defaults. `.gitignore` excludes site configs
  and environment files.

## Signed requests

HMAC-SHA256 over method, path, timestamp, nonce and body hash; constant-time comparison; timestamp
tolerance; nonce-based replay protection (a replayed nonce returns the stored response, it does not execute
again); per-installation rate limit and daily quota; optional IP allow-list; suspended/revoked installations
refused. The same scheme secures marketplace → ERP webhooks with a separate secret.
ERP site URLs must be `https://` (`allow_http_erp_sites` in site_config for local testing only).

## Files

* Listing photos are public files (they are meant to be public); originals are re-encoded on thumbnailing.
* Verification documents, listing documents marked private, and rental-application documents are
  **private files** attached to their record; Frappe serves them only to users with permission on the
  parent record (staff and the owning account).
* Uploads are checked for type (image/PDF), size (*Max Image Size*), and decoded as images before use.
* Remote image download (ERP payloads) refuses private, loopback, link-local and reserved addresses,
  including after redirects (SSRF protection), with size and time limits
  (`allow_private_image_hosts` exists for local testing only).
* thinkNXG Estate never sends `/private/` files to the marketplace.

## Web forms and abuse

Frappe CSRF protection applies to all session POSTs. Guest forms (enquiry, report, register) have a
honeypot field, a minimum fill time and per-IP rate limits; registration and password reset use Frappe's
standard flows. HTML in listing descriptions and profiles is sanitised server-side.

## Payments

Amounts are always computed on the server. A payment is marked succeeded only after verification with the
provider (Stripe Session lookup, Razorpay signature) or a verified webhook (signature + tolerance), never from
a browser redirect alone. Fulfilment locks the order row, so double webhooks or retries cannot grant twice.
Manual payments require the Marketplace Finance role.

## Audit

Listing status changes, moderation decisions, account status and plan changes, credit grants and verification
decisions are tracked (`track_changes`, comments, ledger entries). API calls are in the Sync Log, webhook
attempts in Webhook Deliveries, payments in Marketplace Payment with gateway references.

## Reporting a vulnerability

Email sales@kreatao.com with details; please do not open a public issue.
