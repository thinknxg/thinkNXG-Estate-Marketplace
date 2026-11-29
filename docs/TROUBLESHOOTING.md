# Troubleshooting

| Problem | Cause / fix |
|---|---|
| Home page shows the standard website, not the marketplace | Tick *Use the Marketplace as the Website Home Page* in Marketplace Settings, or open `/marketplace`. Clear website cache. |
| Registered users land on Desk / "Not permitted" | They should land on `/portal`. Run `bench --site SITE migrate` (sets `role_home_page`) and `bench restart`. |
| Arabic shows English text | `bench --site SITE compile-po-to-mo --app thinknxg_estate_marketplace`, clear cache, restart. Check *Enabled Languages* includes `ar`. Listing titles/descriptions are publisher content and appear as entered unless a translation is supplied. |
| No emails | No default outgoing Email Account: emails are skipped (in-app notifications still created). Configure one; check Email Queue. |
| Listings never leave *Pending Review* | Moderation required and the account not trusted/verified: approve in the queue, or adjust *Auto-approve*. |
| "Your plan allows N active listings" | Quota reached: upgrade, unpublish, or staff override on the account. |
| Photos stay as placeholders | Workers not running (image processing is a background job), or remote URLs not reachable / private hosts refused. See Error Log "Marketplace: image". |
| Map is blank | Tile server blocked or not set; check *Map Tile Url* and the browser console. |
| Prices filter oddly across currencies | Exchange rates missing or zero in settings; the daily job recomputes price bases (or run `services.search.refresh_price_base`). |
| Search results stale after an edit | Cache is invalidated on listing update; if you edited via SQL, run `bench --site SITE clear-cache`. |
| ERP: 401 unauthorized | Wrong key/secret, clock skew beyond tolerance (sync NTP), proxy altering the path. |
| ERP: 402 | Plan lacks ERP publishing/bulk, or quota/credits exhausted (message says which). |
| ERP: 429 | Rate limit per minute or daily quota; spread bulk publishing or raise limits for the account. |
| Leads not reaching the ERP | Installation health; Webhook Deliveries (Dead → retry from portal); ERP must be reachable over HTTPS; use Pull mode behind firewalls. |
| Duplicate RE Leads | Should not happen (UID link + contact match). Check that leads were not created manually; see Marketplace Lead Link. |
| Payment succeeded at the provider but order still pending | Webhook not configured or secret wrong; the return page also confirms — ask the buyer to reopen it, or check Marketplace Payment for the gateway reference and Error Log. |
| Enquiry form says "Too many requests" | Per-IP rate limit (anti-spam). Normal for repeated tests from one IP; it resets within the hour. |
| Expired listing URL returns 410 | Intended: tells search engines the page is gone. Renewing republishes it at the same URL. |
