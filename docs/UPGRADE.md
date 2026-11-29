# Upgrade

```bash
bench --site SITE backup --with-files
cd apps/thinknxg_estate_marketplace && git pull origin version-16 && cd ../..
bench --site SITE migrate
bench build --app thinknxg_estate_marketplace
bench --site SITE compile-po-to-mo --app thinknxg_estate_marketplace
bench --site SITE clear-cache && bench --site SITE clear-website-cache
bench restart
```

`migrate` syncs DocTypes, runs patches from `patches.txt` and `after_migrate`, which re-creates missing
roles, email templates and workspace items and adds the sitemap to robots rules, **without overwriting**
records you edited. Seed data (categories, plans, packages…) is inserted only on a site that has none, so
deleted or edited seed records are never brought back.

Update the connector on every ERP site the same way (`git pull` in the source clone, `migrate`, `build`).
The ERP API is versioned (module `api.v1`, `api_version` in every response); within v1, changes are additive (new optional fields), so an older
connector keeps working with a newer marketplace.

## For developers

* DocType JSON is generated: edit `scripts/generate_doctypes.py` (or `connector/scripts/generate_doctypes.py`),
  run it, commit both the script and the JSON. The unit test `TestSchemaDrift` fails otherwise.
* Translations: run `python3 scripts/extract_strings.py` after changing user-facing strings; it refreshes
  `locale/main.pot` and `locale/ar.po` (keeping existing translations). Add Arabic in
  `scripts/ar_translations.py` or edit `ar.po` directly.
* Data migrations go into `thinknxg_estate_marketplace/patches/` and `patches.txt`.
