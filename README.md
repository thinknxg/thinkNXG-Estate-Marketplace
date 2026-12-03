# thinkNXG Estate Marketplace

A global property marketplace and SaaS platform for buying, selling, renting and leasing real estate,
built as an independent app on **thinkNXG Framework 16 / thinkNXG ERP 16**.

Owners, agents, agencies and developers register and publish directly. Customers running
**thinkNXG Estate ERP** publish their managed properties into the marketplace through a signed API,
and marketplace leads flow back into their Estate CRM.

| | |
|---|---|
| App name | `thinknxg_estate_marketplace` |
| Requires | thinkNXG Framework 16, thinkNXG ERP 16 (Python 3.14, MariaDB 10.6+, Redis, Node 24) |
| ERP side | Built into [thinkNXG Estate](https://github.com/thinknxg/thinkNXG-Estate) (`version-16`) as the *Estate Marketplace* module — nothing extra to install on the ERP site |
| Licence | MIT |

![Home](docs/screenshots/01-home.jpg)

## What it does

**Public marketplace** — Home, Buy, Rent, Commercial, New Projects, Agents, Agencies, Developers, Pricing,
List Your Property, About, Contact, Login/Register. Search by location hierarchy (country › state › city ›
area › community), category, transaction type, price (with currency normalisation), bedrooms, bathrooms,
areas, furnishing, completion status, amenities, features, verified/featured, availability date and publisher.
Grid, list and map views; sort by relevance, newest, price and popularity; autocomplete; similar and
recommended listings; recently viewed; comparison (up to four); saved properties; saved searches with
email/WhatsApp alerts. SEO-friendly URLs (`/rent/oman/muscat/qurum`, `/listing/<slug>`), JSON-LD,
Open Graph, canonical URLs, XML sitemap, robots rules, 410 for expired listings. English and Arabic (RTL).

**Listing pages** — gallery, video and virtual-tour links, floor plans, map, amenities, specifications,
publisher card with verification badge, contact reveal (call/WhatsApp, tracked), enquiry, viewing request,
rental application, share, save, compare, report, similar properties.

**Portals** (one `/portal`, sections depend on account type and plan) — buyer/tenant (saved, searches,
enquiries, viewings, applications, documents), owner, agent, agency (team, branches, lead distribution),
developer (projects, unit types, price lists), and thinkNXG ERP customer (installations, credentials,
sync log, API usage, webhook deliveries). Listings, leads, viewings, applications, analytics, verification,
promotions, billing and invoices.

**ERP publishing API** — HMAC-signed, versioned (`v1`), idempotent (nonce), rate-limited, quota-enforced.
Publish, bulk publish, update in place, unpublish, feature, status, lead pull/ack. Lead webhooks back to
the ERP with retries and a dead-letter state. The marketplace owns its listing records; ERP records are
never read directly or exposed.

**Monetisation** — configurable plans (free/paid, trials, monthly/quarterly/annual, country prices),
entitlements and quotas enforced server-side, featured credits ledger, promotion packages (featured,
premium, spotlight, top search, homepage, location, category, featured agent/agency/developer/project),
coupons, tax rules, orders, invoices, renewals, grace periods, Stripe and Razorpay adapters plus manual
bank transfer, optional posting of Sales Invoices into thinkNXG ERP.

**Administration** — workspace, moderation queue, verification requests, abuse reports, duplicate and
fraud signals, account status and plan overrides, credit grants, webhook and sync logs, five reports.

## Install

```bash
bench get-app https://github.com/thinknxg/thinkNXG-Estate-Marketplace.git --branch version-16
bench --site SITE install-app thinknxg_estate_marketplace
bench --site SITE migrate
bench build --app thinknxg_estate_marketplace
bench --site SITE compile-po-to-mo --app thinknxg_estate_marketplace   # Arabic
```

Optional demo data (clearly tagged, removable):

```bash
bench --site SITE execute thinknxg_estate_marketplace.setup.demo.load
bench --site SITE execute thinknxg_estate_marketplace.setup.demo.remove
```

On the thinkNXG Estate ERP site there is nothing extra to install: open **Marketplace Connector Settings** and connect — see [docs/INTEGRATION.md](docs/INTEGRATION.md).

## Documentation

| Guide | |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Source audit, reuse decisions, data model, services |
| [Installation](docs/INSTALLATION.md) | Prerequisites, install, first configuration |
| [Upgrade](docs/UPGRADE.md) | Updating, migrations, translations |
| [Deployment](docs/DEPLOYMENT.md) | Production setup, workers, scheduler, CDN, scaling |
| [API](docs/API.md) | ERP API v1, public, visitor, portal and billing endpoints |
| [Integration](docs/INTEGRATION.md) | Connecting thinkNXG Estate ERP, payload mapping, lead sync |
| [My Public Portal](docs/PUBLIC_PORTAL.md) | Participant websites, custom domains, enquiries, deployment (wildcard DNS, proxy, SSL) |
| [Subscriptions](docs/SUBSCRIPTIONS.md) | Plans, entitlements, credits, promotions, payments, tax |
| [Administration](docs/ADMINISTRATION.md) | Moderation, verification, fraud, accounts, reports |
| [Security](docs/SECURITY.md) | Isolation model, signing, secrets, files, payments |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Common problems and fixes |
| [Testing](docs/TESTING.md) | Test suites and recorded results |
| [Release notes](docs/RELEASE_NOTES.md) | |

## Tests

```bash
bench --site TEST_SITE run-tests --app thinknxg_estate_marketplace      # 65 integration + 5 unit
bench --site ERP_TEST_SITE run-tests --app thinknxg_estate --module thinknxg_estate.tests.test_marketplace_connector
```

Cross-site end-to-end and browser walkthroughs: [docs/TESTING.md](docs/TESTING.md).

## Relationship to thinkNXG Estate

thinkNXG Estate is the operational property-management ERP; this app is the discovery, advertising,
publishing and lead-generation platform. They are separate products joined by the publishing API.
This app does not depend on or import from thinkNXG Estate. The ERP half — publishing Properties and Units
and receiving leads into RE Lead — is the *Estate Marketplace* module of thinkNXG Estate itself.

---
thinkNXG · [thinknxg.com](https://thinknxg.com) · sales@kreatao.com
