# Release notes

## 1.1.0 — My Public Portal

* **My Public Portal**: every eligible participant (agent, agency, developer, ERP customer) gets a dedicated website on a
  platform subdomain or a verified custom domain, fed automatically from their marketplace listings (no second listing
  database), with themes, branding, content pages, SEO (canonical, Open Graph, JSON-LD, sitemap, robots), tracked
  enquiries into the existing lead pipeline, analytics and an admin console. See [PUBLIC_PORTAL.md](PUBLIC_PORTAL.md).
* New plan entitlements: website, branding, premium themes, analytics, number of custom domains.
* Fix: the listing/analytics Redis counter flush failed on frameworks whose `make_key` returns bytes.

## 1.0.0 — first release (branch version-16)

### Marketplace
* Public portal: home, buy, rent, commercial, new projects, agents, agencies, developers, pricing, list your
  property, about, contact, register; listing, project and publisher pages; comparison.
* Search with location hierarchy, 30+ filters, grid/list/map, sorting, autocomplete, similar and recommended
  listings, recently viewed, saved properties, saved searches with email/WhatsApp alerts.
* SEO: clean URLs, titles, descriptions, Open Graph, canonical, JSON-LD (RealEstateListing, RealEstateAgent/Organization,
  BreadcrumbList), XML sitemap, robots rules, 410 for expired listings, noindex for private and thin pages.
* English and Arabic with RTL layout; gettext catalogues (`locale/`).

### Portals
* Buyer/tenant, owner, agent, agency, developer and thinkNXG ERP customer sections in one portal, driven by
  account type, member role and plan.

### Integration
* Signed, idempotent, rate-limited ERP API v1 with sync logs and usage analytics.
* ERP side built into thinkNXG Estate (*Estate Marketplace* module): Property/Unit publishing (single and bulk),
  auto-sync, featuring, status feedback, lead intake into RE Lead (webhook and pull).

### Monetisation
* Plans, entitlements, quotas, trials, renewals, grace, downgrades; featured credits ledger; 11 promotion
  placements; coupons; tax rules; invoices; Stripe, Razorpay and manual payments; optional thinkNXG ERP
  Sales Invoice posting.

### Administration and trust
* Moderation, verification with private documents, reports with auto-suspend, duplicate/photo/scam/price
  signals, account controls, logs, five reports, workspace.

### Listing page
* Fixed a 500 on `/listing/<slug>` for any listing that had similar properties: the page variable `category_label`
  shadowed the Jinja function of the same name that the property-card macro calls. The page variable is now
  `category_name`, and a test renders a listing with similar properties.

### Portal: Promote, Renew and tax
* **Promote** on My listings opens the Promote page with that listing selected (the router no longer treats
  `promote?listing=…` as an unknown section).
* **Renew** opens checkout when Marketplace Settings > Subscriptions > *Listing Renewal Fee* is above 0; the
  listing is extended only after the order is paid, once per order (a fee of 0 renews without payment).
  Existing sites get a fee of 5 (base currency) from the `v1_1` patch; change it in Settings.
* **Tax** now follows the company that runs the marketplace: Settings > General > *Tax Country* (falls back to
  *Default Country*), for example Oman VAT 5%, on every order. *Charge Tax By* can switch back to the buyer's
  own country. Reverse charge applies only to buyers outside the Tax Country. Set the Tax Country after upgrading.

### Republishing
* A property that was Rented or Sold and is offered again gets a **new listing**; the archived listing stays as
  history with its enquiries, views and analytics (`previous_listing` links them). Status calls list every
  listing of a source and mark the current one (`is_current`).

### Known limitations
* Renewals are paid through a payment link (no stored cards / automatic charging).
* Plan upgrades are charged at the full price of the new plan (no proration).
* Push notifications to mobile devices are not included (email, WhatsApp, SMS and in-app are).
* The default search backend is SQL; an external search engine can be plugged in but none is bundled.
* Seeded exchange rates, prices and tax rules are starting values to review, not live data; exchange rates
  are maintained manually in settings.
* Arabic covers the public site, portal labels, statuses and messages (≈760 strings); a few staff-only
  Desk messages remain in English. Publisher content appears as entered.
