"""Listing management of a website: presentation only (show/hide, feature, order).

Ownership, approval, expiry and publication stay in the marketplace; nothing here can publish a listing."""

import frappe
from frappe import _
from frappe.utils import cint

from thinknxg_estate_marketplace.public_portal.api._common import own_website
from thinknxg_estate_marketplace.public_portal.services import listing_aggregator


def _scope_rows(site, start=0, limit=50):
	clause, values = listing_aggregator.scope_clause(site)
	return frappe.db.sql(f"""SELECT l.name, l.title, l.status, l.is_public, l.transaction_type, l.price, l.currency,
		l.cover_image, l.route, l.location_label FROM `tabMarketplace Property Listing` l WHERE {clause}
		ORDER BY l.is_public DESC, l.modified DESC LIMIT %(limit)s OFFSET %(start)s""",
	                     {**values, "limit": min(cint(limit) or 50, 100), "start": cint(start)}, as_dict=True)


@frappe.whitelist()
def listings(website, start=0, limit=50):
	site, _m = own_website(website)
	ov = listing_aggregator.overrides(site)
	rows = _scope_rows(site, start, limit)
	for r in rows:
		o = ov.get(r.name)
		r["enabled"] = cint(o.enabled) if o else 1
		r["featured"] = cint(o.featured) if o else 0
		r["sort_order"] = cint(o.sort_order) if o else 0
		r["shown"] = bool(cint(r.is_public) and r["enabled"])
	return {"rows": rows, "live": listing_aggregator.counts(site)}


@frappe.whitelist()
def save_setting(website, listing, enabled=1, featured=0, sort_order=0):
	site, _m = own_website(website)
	clause, values = listing_aggregator.scope_clause(site)
	if not frappe.db.sql(f"SELECT 1 FROM `tabMarketplace Property Listing` l WHERE l.name = %(n)s AND {clause}",
	                     {**values, "n": listing}):
		frappe.throw(_("This listing is not part of your website."), frappe.PermissionError)
	row = next((r for r in site.listing_settings if r.listing == listing), None)
	if not row:
		row = site.append("listing_settings", {"listing": listing})
	row.enabled, row.featured, row.sort_order = cint(enabled), cint(featured), cint(sort_order)
	if cint(row.enabled) and not cint(row.featured) and not cint(row.sort_order):
		site.remove(row)  # back to the default presentation
	site.save(ignore_permissions=True)
	return {"ok": 1}
