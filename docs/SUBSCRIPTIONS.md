# Subscriptions, credits, promotions and payments

Everything commercial is data in DocTypes. Nothing about prices, quotas or features is hard-coded, and
every check happens on the server.

## Plans (`Marketplace Subscription Plan`)

| Group | Fields |
|---|---|
| Identity | Plan Name, Plan Code, Audience (Any / Individual / Agent / Broker / Agency / Developer / ERP Customer), Description, Highlight Label, Is Active, Shown on Pricing Page, Sort Order |
| Price | Is Free, Trial Days, Currency, Price Monthly / Quarterly / Annual; **Country Prices** child table (country, currency, prices) overrides per buyer country |
| Listings | Unlimited Listings, Max Active Listings, Listing Duration Days, Max Photos per Listing, Priority Boost, Featured Credits per Cycle |
| Leads & analytics | Lead Visibility (Limited / Full), Analytics Level (Basic / Standard / Advanced) |
| Teams | Max Agents, Max Branches, Team Management, Round-Robin Lead Distribution, Agent Profile Promotion |
| ERP & API | thinkNXG Estate ERP Publishing, API Access, Bulk Publish, Max ERP Installations, API Requests per Day, Minimum Sync Interval, Max Connected Agencies |
| Marketing | Features (bullet list for the pricing page) |

Seeded plans (prices in USD — edit before launch): **Free**, **Starter**, **Professional**, **Agency**,
**Enterprise**, **ERP Connect**, **ERP Connect Plus**. The free plan used for accounts without a paid
subscription is chosen in *Marketplace Settings → Free Plan*.

## Entitlements

`services/entitlements.get(account)` combines, in order:

1. The live subscription's plan (Active, Trial, Grace or Past Due), else the free plan.
2. Account overrides set by staff: Max Listings, Featured Credits, API Requests, Max Agents, Max
   Installations (0 = use the plan).
3. **Publishing Permission**: *Plan Default*, *Granted* (enables ERP publishing and API access even on
   plans without it) or *Blocked* (no publishing at all).
4. Account status (only Active accounts can publish).

Enforced at: listing submit/publish/renew (active-listing quota), photo upload (per-listing limit),
team invites and agents (max agents), branches, ERP installations, bulk publishing, every ERP API call
(feature + daily quota + per-minute rate), promotions (credits / package), saved-search limit, lead contact
visibility (Limited hides contact details in the portal). Violations raise `QuotaExceeded` or
`FeatureNotIncluded` (HTTP 402 on the API, a clear message in the portal).

## Subscription lifecycle (`Marketplace Subscription`)

Trial → Active → (renewal) → Grace / Past Due → Ended, or Cancelled at period end. Daily job
`subscriptions.run_daily_lifecycle`:

* reminders *Renewal Notice Days* before the period end;
* at period end: cancel if `cancel_at_period_end` or no auto-renew; apply a scheduled downgrade; otherwise
  create a **renewal order** and move to **Grace** for *Grace Period (days)*;
* a renewal not paid by the end of grace ends the subscription: the account falls back to the free plan
  and the lowest-ranked listings above the new quota are unpublished with reason *Quota Exceeded*
  (they can be republished after an upgrade);
* expired featured credits are written off.

Upgrades take effect on payment; downgrades are scheduled for the period end. Upgrades are charged the full
price of the new plan (no proration).

## Featured credits

`Marketplace Featured Credit Entry` is a ledger: grants (plan cycle, credit pack purchase, admin grant)
with expiry dates, and spends. Spends consume the oldest unexpired grants first. Staff can grant credits
from the Account form (*Grant featured credits*).

## Promotions

`Marketplace Promotion Package`: placement, duration (days), currency + price **and/or** credits cost.
Placements: Featured Listing, Premium Listing, Spotlight Listing, Top Search Placement, Homepage Featured,
Location Promotion, Category Promotion, Featured Agent, Featured Agency, Featured Developer, Featured Project.
Thirteen packages are seeded with 7-, 15- and 30-day durations; add 60-day or any custom duration as a new package.

A `Marketplace Promotion` is bought with credits (portal or ERP API) or paid through an order. It is
activated and expired every 15 minutes; the listing's `featured_level` and `top_search_until` mirror the
active promotions, so search ranking uses indexed columns. Impressions, clicks and leads per promotion are
recorded (report *Promotion Performance*). Homepage and featured slots rotate among active promotions.

Campaigns (`Marketplace Campaign`) and banner advertisements (`Marketplace Advertisement`: Home Banner,
Search Results Banner, Listing Sidebar; target country/category; dates) are managed by staff.

## Orders, coupons, tax, invoices

* `checkout` / `quote` price every item on the server from the plan, package or credit pack — amounts sent
  by the browser are ignored.
* **Coupons**: percentage or fixed amount, currency, applies to (Everything / Subscriptions / Promotions / Credit
  Packs, optionally one specific plan), validity dates, max redemptions, max per account.
* **Tax rules** (`Marketplace Tax Rule`): per country, label and rate; *reverse charge for business*
  (no tax when a business buyer provides a tax ID). Seeded examples (Oman 5% VAT, UAE 5% VAT, Saudi Arabia 15% VAT, Bahrain 10% VAT,
  India 18% GST, United Kingdom 20% VAT) — **verify with your tax adviser**.
* Paid orders are fulfilled once (row lock + status check): subscriptions start/extend, credits are granted,
  promotions activate. A **Marketplace Invoice** is issued (series `MINV-.YYYY.-.#####`, seller details from
  settings, printable from the portal).
* Optional: *Post Paid Invoices to thinkNXG ERP* creates a submitted Sales Invoice in the configured company
  using the configured income item.

## Payment gateways (`Marketplace Payment Gateway`)

| Provider | Flow | Verification |
|---|---|---|
| Manual | Order stays *Pending Payment*; instructions with the order reference are shown; Finance confirms (*Confirm payment received*) | Staff action, role Marketplace Finance |
| Stripe | Checkout Session; buyer redirected; return page confirms with the Session API | Session `payment_status == paid`; webhook `Stripe-Signature` (HMAC of `t.payload`, tolerance) |
| Razorpay | Order + Checkout; client returns `payment_id`/`signature` | HMAC(`order_id|payment_id`, key secret); webhook `X-Razorpay-Signature` |

Keys and webhook secrets are Password fields (encrypted at rest); never in code or `site_config`.
Each gateway lists supported currencies and countries; checkout offers only gateways that accept the order
currency. Amounts are converted to minor units with half-up rounding (three-decimal currencies such as OMR
are sent in thousandths, rounded to tens as Stripe requires).

Webhook URL to configure at the provider:
`https://<site>/api/method/thinknxg_estate_marketplace.api.webhooks.payment?gateway=<Gateway Name>`

Add a provider by writing a module with `start`, `confirm` and `webhook` in `services/payments/` and
registering it in `PROVIDERS`.

## Reports

*Marketplace Revenue* (MRR/ARR, by item type and month), *Listings by Country*, *Lead Volume*,
*Promotion Performance*, *ERP Integration Health*; plus workspace number cards.
