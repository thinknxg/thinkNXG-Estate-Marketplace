# Installation

## Prerequisites

* thinkNXG Framework 16 and thinkNXG ERP 16 bench (Python 3.14, Node 24, MariaDB 10.6+ with
  `utf8mb4`, Redis 6+), bench 5.x.
* A site dedicated to the marketplace is recommended (it can share a bench with other sites).
* Python packages are installed by bench from `pyproject.toml` (Pillow is used for thumbnails and
  image hashing; it ships with the framework).

## Install the marketplace

```bash
cd ~/frappe-bench
bench get-app https://github.com/thinknxg/thinkNXG-Estate-Marketplace.git --branch version-16
bench new-site market.example.com --install-app erpnext          # if the site does not exist yet
bench --site market.example.com install-app thinknxg_estate_marketplace
bench --site market.example.com migrate
bench build --app thinknxg_estate_marketplace
bench --site market.example.com compile-po-to-mo --app thinknxg_estate_marketplace
bench --site market.example.com enable-scheduler
```

`install-app` creates the roles, a workspace with number cards, and seed data: 20 property categories,
24 amenities, a starter location tree (Oman, UAE, Saudi Arabia, India, United Kingdom), seven
subscription plans, thirteen promotion packages, three credit packs, sample tax rules and approximate
exchange rates. **Review all seeded prices, tax rules and exchange rates before going live** — they are
starting points, not recommendations.

## First configuration (Desk → Marketplace workspace)

1. **Marketplace Settings** — name, tagline, base currency, default country, enabled languages, contacts,
   logo/social image, moderation rules, listing duration, map tile URL and attribution, SEO defaults,
   invoice seller details, WhatsApp/SMS, API tolerance and limits.
   Tick *Use the Marketplace as the Website Home Page* to serve it at `/`.
2. **Email Account** — configure a default outgoing account; without it, emails are skipped and only in-app
   notifications are created.
3. **Marketplace Payment Gateway** — add Manual (bank transfer instructions), Stripe and/or Razorpay with
   keys and webhook secrets (stored encrypted). See [SUBSCRIPTIONS.md](SUBSCRIPTIONS.md).
4. **Locations, categories, amenities** — extend the seeded trees for your markets; set Arabic names.
5. **Plans, packages, credit packs, coupons, tax rules** — adjust to your commercial model.
6. **Staff users** — give Marketplace Manager / Moderator / Finance / Support roles.

## Demo data (optional)

```bash
bench --site SITE execute thinknxg_estate_marketplace.setup.demo.load     # accounts, 18 listings, project, leads
bench --site SITE execute thinknxg_estate_marketplace.setup.demo.remove
```

Demo records are tagged `[Demo]` and use `example.com` addresses. Do not load demo data on production.

## ERP side (thinkNXG Estate site)

Publishing is built into **thinkNXG Estate** (`version-16`) as the *Estate Marketplace* module, so there is no
separate app to install. Update Estate as usual (`git pull`, `bench --site erp.example.com migrate`,
`bench build --app thinknxg_estate`), then follow [INTEGRATION.md](INTEGRATION.md) to connect.

Sites that ran the earlier standalone `thinknxg_estate_connector` app: remove that app from the bench
(`bench --site erp.example.com remove-from-installed-apps thinknxg_estate_connector`, delete it from
`sites/apps.txt` and `apps/`) **without** `uninstall-app`, then migrate. The Estate patch
`v1_4.adopt_marketplace_connector` moves its DocTypes, settings, publications and lead links into the module.

## Uninstall

`bench --site SITE uninstall-app thinknxg_estate_marketplace` removes the app's DocTypes and data.
Take a backup first; invoices and leads are business records.
