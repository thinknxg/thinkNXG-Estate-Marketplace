# Testing

All results below were produced on a local bench (thinkNXG Framework 16 / thinkNXG ERP 16, Python 3.14,
MariaDB 10.11) with three sites: `hub.test` (tests), `market.test` (marketplace + demo data) and `erp.test`
(thinkNXG Estate with its Estate Marketplace module). Raw outputs are in [`test-results/`](test-results/).

## Suites

| Suite | Command | Result |
|---|---|---|
| Marketplace integration tests (146, of which 63 for My Public Portal in `tests/test_public_portal.py`) | `bench --site hub.test run-tests --app thinknxg_estate_marketplace` | **146 passed** — [hub-tests.log](test-results/hub-tests.log) |
| Unit tests, no DB (5): shared signing vector, schema drift, minor units | same command (or `python -m unittest discover -s thinknxg_estate_marketplace/tests/unit -t .`) | **5 passed** |
| ERP side, in thinkNXG Estate (8): signature vector, webhook auth, idempotent lead intake, contact matching | `bench --site erp.test run-tests --app thinknxg_estate` (full Estate suite) | **139 passed, 9 skipped** — [estate-tests.log](test-results/estate-tests.log) |
| Cross-site E2E (18 steps, real HTTP between two sites) | `scripts/e2e/run.sh market.test erp.test http://market.test:8000 http://erp.test:8000` | **all steps completed** — [e2e-cross-site.log](test-results/e2e-cross-site.log) |
| Browser walkthrough (Playwright, Chromium) | `python3 scripts/browser/walkthrough.py http://market.test:8000 out/ USER PASS` | **12/12 steps passed, 0 JavaScript errors** — [browser-walkthrough.json](test-results/browser-walkthrough.json) |

## What the integration tests cover

* **My Public Portal** (`tests/test_public_portal.py`): website type per account type; subdomain uniqueness, reserved
  words and managed platform domain; plan gating of branding, premium themes, domains and analytics, and admin
  overrides; only the participant's own public listings aggregate (draft, unpublished and other tenants' listings never
  appear); publish/unpublish and cache invalidation; agency vs agent scope; hide/feature/order overrides without
  touching the marketplace; custom-domain claim rules (plan limit, no platform domains, no takeover of active
  domains), proof-of-control verification (HTTP token, TXT), primary/www redirects, SSL status; host routing,
  404 for other tenants' listings, inactive/suspended/plan-less sites, sitemap and robots, noindex path access,
  HTML escaping and CSS injection guard; enquiries become tracked leads (website, domain, source, UTM, consent),
  duplicate handling, cross-tenant enquiry refusal, host-resolved endpoint and honeypot; analytics flush; permission
  isolation for members, agents and guests; staff suspend/reactivate.

* **Install**: seed data, location paths.
* **Accounts & isolation**: free plan on signup, admin overrides and blocking, `require_member` rejects other
  accounts, portal APIs never cross accounts, portal writes only whitelisted fields.
* **Listings**: free quota, moderation flow, trusted auto-approve, status not editable directly, expiry and
  renewal, downgrade unpublishes over quota, suspended account hides listings, price normalisation and routes.
* **Search**: location subtree, price, privacy of non-public listings, featured ranking, autocomplete.
* **Trust**: duplicate detection across publishers, fingerprint stability, scam phrases, report auto-suspend,
  verification badge only after approval.
* **Leads**: enquiry and viewing request, free-plan contact masking, honeypot and closed listings.
* **ERP API**: bad signature and stale timestamp, free plan cannot connect, handshake entitlements, revoked
  installation, secrets encrypted and not listed, idempotent upsert updating in place, nonce replay, 402 quota
  (listing kept as draft), 422 invalid payload, bulk needs plan feature and isolates failures, cannot touch
  another installation's listing, unavailable property comes off the site, unpublish, status, feature with
  credits, sync log and usage.
* **Lead delivery**: signed webhook marks lead synced, backoff then Dead, pull and ack.
* **Monetisation**: plan order with tax and coupon, country prices, audience restriction, credit packs,
  pay-once activation and invoicing, zero-total orders, trial once, cancel at period end, renewal extends period,
  unpaid renewal → grace → free, FIFO credit expiry, promotion expiry, promotion ownership.
* **Payments**: Stripe Checkout + webhook fulfilment and signature checks, Razorpay signature, manual confirmation
  by Finance only, minor-unit rounding. Provider HTTP calls are **mocked** in tests.

## E2E steps

Create installation on the hub → ERP handshake → create Property and Unit on the ERP → publish → listing on hub
→ moderation → photo pulled from the ERP and thumbnailed → rent changed on the ERP, synced in place → publish again
(no duplicate) → feature with credits → visitor enquiry on the hub → webhook delivered → RE Lead created on the
ERP with unit of interest and source → redelivery is idempotent → pull mode lead matched to existing RE Lead →
unit set Occupied → listing archived as *Rented* → publication status updated on the ERP → sync log.

## Browser walkthrough

Home; autocomplete and search; filters and sort; list and map views; listing detail and gallery; enquiry;
viewing request; compare; content pages (pricing, new projects and a project page, agencies and an agency profile); Arabic RTL; mobile
(390 px: home, filters, listing); portal (overview, listings, listing form, leads, analytics, promote, billing,
team, integrations, profile). Screenshots: [`screenshots/`](screenshots/).

## Not covered by automated tests

* Live Stripe, Razorpay, WhatsApp Cloud API and SMS calls (adapters are tested against mocked responses).
* Map tiles (the test environment had no access to the public tile server; markers and map logic were exercised).
* Load testing at production scale.
* Estate's list-view bulk action in a browser (verified that the script is attached to the Unit and
  Property list views; the underlying `bulk_upsert` endpoint is covered by integration tests).
