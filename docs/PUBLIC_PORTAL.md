# My Public Portal — a website for every participant

Every eligible participant (Individual agent, Agency, Developer, thinkNXG Estate ERP customer) gets a branded,
dedicated public website on a platform subdomain (for example `john.thinknxg.estate`) and, on plans that include it,
on their own domain. The website is a *view* over the marketplace: there is no second listing database.

## 1. Architecture assessment (what the repository already provided)

| Need | Existing building block reused |
|---|---|
| Participant identity | `Marketplace Account` (type, members, status), `Marketplace Agent`, `Marketplace Project` |
| Listing data and visibility | `Marketplace Property Listing` (`is_public`, route, featured level, ERP source) |
| Search | `services.search` SQL backend (`build()` filters, cards, cache) |
| Leads and CRM | `services.leads.create`, `Marketplace Lead`, ERP lead delivery (webhooks_out) |
| Entitlements | `services.entitlements` (plan + admin override), `Marketplace Subscription Plan` |
| Dashboard | `/portal/<section>` shell (`portal.js` SECTIONS) |
| Analytics | Redis counters + scheduled flush pattern from `services.analytics` |
| Routing hook | Frappe `page_renderer` hook |

Gaps this module fills: host-based tenant routing, per-participant presentation settings, themes, custom-domain
claim/verification/SSL monitoring, a public enquiry endpoint that is bound to a website, per-website SEO and analytics.

## 2. Module layout (`thinknxg_estate_marketplace/public_portal/`)

```
doctype/   Participant Website, Public Portal Theme, Public Portal Domain, Public Portal Page,
           Public Portal Publish Log, Public Portal Daily Stat, Public Portal Settings (+ child Listing Setting)
services/  participant_resolver  who a website belongs to, creation, theme defaults
           listing_aggregator    scope + presentation overrides + cache versioning
           domain_router         host lookup, claim, verification, SSL checks, canonical host
           seo_manager           canonical, meta, JSON-LD, sitemap.xml, robots.txt
           enquiry_handler       enquiry -> Marketplace Lead (tracked, de-duplicated, consent)
           portal_analytics      Redis counters -> Public Portal Daily Stat
           features              entitlements of a website (plan + override)
api/       portal.py (overview, create, settings, status, pages, uploads, guest enquire/track_contact)
           portal_listings.py, portal_domains.py, portal_analytics.py; api/public_portal.py exposes them to the dashboard
renderer.py   PortalPageRenderer (page_renderer hook)
templates/portal/*.html, public/css/portal.css, public/js/portal_site.js
```

## 3. How it works

**Website types.** Account type decides the type: Individual/Broker → *Agent*, Agency → *Agency*,
Developer → *Developer*, ERP Customer → *ERP Customer*. Agency/ERP accounts can also give each agent a personal
*Agent* website (`create` with the agent). One website per account (or per agent).

**Listing aggregation.** A website shows the participant's listings straight from `Marketplace Property Listing`:

* scope: `account` (agent websites: that agent; a solo owner's website also includes listings without an agent);
* visibility: `is_public = 1`, so publish, update, unpublish, expiry and featured status reflect automatically;
* presentation overrides per website (`Public Portal Listing Setting`: show/hide, feature, order) never change
  ownership, approval or publication;
* the allowed-name set is also the tenant-isolation test for detail pages and enquiries;
* results are cached per website; the cache key carries a per-account version bumped by `doc_events` on listing,
  project, agent, account and website changes (plus a 120 s TTL as a safety net for changes made by raw SQL).

**Routing.** `PortalPageRenderer.can_render()` claims a request when its host is an *Active* `Public Portal Domain`
or the path is `/sites/<subdomain>/…` (path access, noindex, can be switched off). Everything else falls through to the
normal marketplace routing, so the marketplace itself is unchanged. URLs: `/`, `/properties`, `/properties/<slug>`,
`/projects`, `/projects/<slug>` (developer/agency/ERP), `/agents`, `/agents/<slug>` (agency/ERP), `/about`, `/contact`,
custom pages `/<slug>`, `/sitemap.xml`, `/robots.txt`.

**Entitlements (separate from listing rights).** Plan fields `portal_website`, `portal_customization`,
`portal_premium_themes`, `portal_analytics`, `portal_max_domains` with per-website admin overrides
(*Plan Default / Granted / Blocked*, `override_max_domains`). They only govern website features. A participant whose plan
has no website features still publishes listings exactly as before. Customisation is enforced on save **and** on render
(an old colour value is ignored once the plan no longer includes customisation).

**Custom domains.**

1. Owner adds a domain (checked: valid hostname, not an IP, not the platform's own domain, plan limit).
2. The platform shows the DNS records (CNAME to `cname_target`, A to `server_ips`) and a verification token.
3. Verification needs **proof of control**: the token served at `/.well-known/thinknxg-portal-verification` on that host, or a
   TXT record `_thinknxg-verify.<domain>`. Merely pointing DNS here proves nothing.
4. Active domains cannot be taken over. A pending/failed claim can be replaced by another participant, because only the
   real DNS owner can finish verification.
5. Primary domain, www ↔ apex redirect mode, secondary domains redirect to the primary (301, query preserved).
6. SSL: status is read with a TLS handshake (`Issued / Expired / Failed`), re-checked on a schedule and logged; issuance
   itself is performed by the hosting layer (see below), optionally triggered through a webhook when a domain verifies.

**Enquiries.** The form posts to `…public_portal.api.portal.enquire`, a rate-limited guest endpoint. The website is
resolved from the **request host**, never from a client-supplied id (a `site` hint is only used for `/sites/<subdomain>`
preview access). The enquiry becomes an ordinary `Marketplace Lead` of the participant with `portal_website`,
`portal_domain`, `portal_source` (Property/Project Enquiry Form, Contact Form, Viewing Request, WhatsApp, Phone), UTM
source/medium/campaign, page URL and timestamp. Consent is required. The same person asking about the same subject within
24 hours updates one lead instead of creating another. ERP-sourced listings continue through the existing ERP lead
delivery. Honeypot and rate limiting protect the endpoint.

**Admin (desk).** *Estate Marketplace* workspace → *Public Portal*: Participant Website (Activate/Suspend/Disable,
clear cache, jump to domains/enquiries/publish log), Public Portal Domain (verify now, check SSL), Theme, Page, Publish Log,
Daily Stat, Settings (root domain, DNS targets, reserved subdomains, default theme, SSL mode, monitoring).
Number cards: live websites, domains needing attention.

## 4. Deployment

1. `bench --site <site> migrate` (adds the DocTypes, seeds nine stock themes and plan entitlements through the
   `enable_public_portal` patch). Existing plans get: Free = website, Starter = + branding and analytics,
   Professional = + premium themes and 1 domain, Agency = 3 domains, Enterprise = 10 domains (edit in *Marketplace Subscription Plan*).
2. **DNS.** Point a wildcard record `*.thinknxg.estate` at the platform, and a name such as `sites.thinknxg.estate`
   (the CNAME target customers use). Enter both and the A-record IPs in **Public Portal Settings**.
3. **Reverse proxy.** The proxy must send the original `Host` header to Frappe, and the Frappe site must answer for any
   host. In a multitenant bench use `bench setup add-domain <domain> --site <site>` for custom domains, or run a single
   default site (`bench use`/`default_site`) with `host_name` and let the proxy forward unknown hosts to it.
   Behind a proxy set `X-Forwarded-Proto` so redirects and canonical URLs use `https`.
4. **Certificates.** A wildcard certificate covers the platform subdomains. For custom domains use your hosting layer's
   automatic certificates (thinkNXG Cloud, Caddy on-demand TLS, or certbot with the proxy). Set *SSL mode* to
   *Managed by hosting*, or *Webhook* and give the URL that issues the certificate when a domain is verified (payload:
   `{"event": "domain_verified", "domain", "website"}`). The platform monitors expiry and logs problems; it does not itself
   obtain certificates.
5. Scheduler must be running (analytics flush every 10 minutes, domain/SSL monitor every 3 hours).
6. Optional: `pip install dnspython` enables TXT-record verification (HTTP-token verification works without it).

## 5. Security notes

* Tenant isolation by construction: scope clause on every listing query, detail pages and enquiries re-check membership of
  the website's allowed set; leads are accepted only for the website's own account (checked after creation too).
* Owner APIs resolve the account from the session and re-check that the website belongs to it; agents manage only their
  own website; domains are an account-admin task. Business users have no DocType permission on any portal DocType.
* All values rendered into CSS are validated hex colours; rich text is sanitised on save and again on render;
  Jinja auto-escaping is on for everything else.
* Verification fetches go through an SSRF guard (public addresses only, no redirects).
* Nothing in the website exposes ERP credentials, KYC or private documents: only public listing fields are queried.

## 6. Limitations

* Certificate *issuance* depends on the hosting layer; this module verifies, monitors, logs and can call a webhook.
* DNS/wildcard/proxy configuration is a deployment step and is not performed by the app.
* Website analytics count visits per request (bots filtered by user agent); they are not a replacement for a web analytics suite.
* Listing detail pages on a website are intentionally lighter than the marketplace's own page (no map, no mortgage tools).
* Theme previews are descriptions with a colour chip; screenshots are not generated.
