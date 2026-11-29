# Deployment

## Production bench

Standard thinkNXG production setup (`bench setup production <user>`): nginx + supervisor (or systemd),
gunicorn web workers, background workers (`short`, `default`, `long`), scheduler, socketio, Redis cache and
queue. The marketplace needs no extra services.

```bash
bench --site market.example.com enable-scheduler
bench --site market.example.com set-maintenance-mode off
bench setup lets-encrypt market.example.com      # HTTPS is required for payment and ERP webhooks
```

Checklist:

- [ ] Scheduler enabled and workers running (webhook delivery, image processing, expiry, renewals, alerts depend on them).
- [ ] Default outgoing Email Account configured.
- [ ] Payment gateways configured with **live** keys and webhook secrets; webhook URLs registered at the provider.
- [ ] Marketplace Settings reviewed: seller details, tax rules, exchange rates, plan prices, map tiles.
- [ ] `host_name` set in site_config to the public URL (used for absolute links in emails, sitemaps, webhooks).
- [ ] *Ask Search Engines Not to Index* **off** on production, **on** on staging.
- [ ] Demo data not loaded (or removed).
- [ ] Translations compiled (`bench --site SITE compile-po-to-mo --app thinknxg_estate_marketplace`).
- [ ] Backups scheduled (`bench --site SITE backup --with-files`, off-site copies).

## Sizing and scaling

* **Web**: gunicorn workers ≈ 2 × CPU + 1. Search pages are cached in Redis; cache hit rate rises with traffic.
* **Workers**: at least 2 `short`/`default` workers; scale the `long` queue for bulk ERP publishing
  (image downloads). Workers are stateless and can run on separate hosts sharing Redis and the DB.
* **Database**: listing search uses indexed columns (`is_public`, location `lft/rgt`, category, purpose,
  `price_base`, `published_on`, `featured_level`); keep `innodb_buffer_pool_size` large enough for the
  listing and location tables. Counters are batched, so page views do not write to MariaDB.
* **Redis cache**: holds search pages, counters and rate-limit buckets; give it enough memory
  (`maxmemory-policy allkeys-lru` is fine for the cache instance, **not** for the queue instance).
* **Search engine**: for very large catalogues, implement a backend class with the same interface as
  `services.search.SQLSearchBackend` (e.g. OpenSearch) and set `"marketplace_search_backend": "dotted.path.Class"`
  in `site_config.json`.

## Media and CDN

Photos are stored as Frappe files with WebP thumbnails (`/files/...`). Put a CDN in front of `/files/`
and `/assets/` (long cache headers; file names are unique). For object storage, use a Frappe S3-compatible
file storage app; the marketplace only stores and reads File URLs.

## Maps

Set *Map Tile Url* and *Map Attribution* in settings to a tile provider you are licensed to use
(the default is the public OpenStreetMap tile server, which is not meant for heavy production traffic).

## Multiple countries

One marketplace site serves all countries: locations, currencies, tax rules, country plan prices and
languages are data. Country landing pages are `/buy/<country>`, `/rent/<country>`.

## ERP sites

Each customer ERP site needs outbound HTTPS to the marketplace. Inbound HTTPS from the marketplace is needed
only for push lead delivery; otherwise use *Pull* mode.

## Monitoring

* Error Log (titles start with "Marketplace").
* *ERP Integration Health* report; installations in Failing health; Dead webhook deliveries.
* Scheduled Job Log for the jobs listed in [ADMINISTRATION.md](ADMINISTRATION.md).
* Number cards on the workspace.
