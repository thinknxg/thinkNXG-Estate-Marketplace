"""A website's listings are a *view* over Marketplace Property Listing, never a copy.

Scope comes from the participant (account, plus agent for agent websites); visibility comes from the
marketplace itself (`is_public`), so publish, update, unpublish, expiry and featuring flow through with
no sync step. The website only stores presentation overrides (enabled / featured / order).
Results are cached per website against a version that doc events bump.
"""

import hashlib
import json

import frappe
from frappe.utils import cint, cstr

from thinknxg_estate_marketplace.public_portal.services import participant_resolver as resolver
from thinknxg_estate_marketplace.services import search

CACHE_TTL = 120
SCOPE_CAP = 3000
SORT_MAP = {"Newest": "newest", "Price: Low to High": "price_asc", "Price: High to Low": "price_desc"}
FILTER_KEYS = ("q", "transaction_type", "category", "bedrooms", "bathrooms", "min_price", "max_price", "location",
               "furnishing", "completion_status", "min_area", "max_area", "currency", "purpose", "project", "agent")


# ----------------------------------------------------------------------------- versioning
def _ver_key(account):
	return f"pp_ver:{account}"


def version(account):
	return frappe.cache.get_value(_ver_key(account)) or 0


def bump(account):
	if account:
		frappe.cache.set_value(_ver_key(account), version(account) + 1)


def on_listing_change(doc, method=None):
	bump(doc.get("account"))


def on_account_change(doc, method=None):
	bump(doc.name if doc.doctype == "Marketplace Account" else doc.get("account"))


def on_website_change(doc, method=None):
	bump(doc.account)


# ----------------------------------------------------------------------------- scope
def scope_clause(site):
	"""SQL fragment + values restricting the marketplace to this participant (tenant isolation)."""
	values = {"pp_account": site.account}
	if site.agent:
		solo = frappe.db.get_value("Marketplace Account", site.account, "account_type") in resolver.SOLO_ACCOUNTS
		if solo and resolver.primary_agent(site.account) == site.agent:
			values["pp_agent"] = site.agent
			return "(l.account = %(pp_account)s AND (l.agent = %(pp_agent)s OR l.agent IS NULL OR l.agent = ''))", values
		values["pp_agent"] = site.agent
		return "(l.account = %(pp_account)s AND l.agent = %(pp_agent)s)", values
	return "l.account = %(pp_account)s", values


def overrides(site):
	return {r.listing: r for r in (site.get("listing_settings") or [])}


def scope_names(site, filters=None):
	"""All public listings of the participant matching the visitor's filters, in marketplace relevance order."""
	filters = {k: v for k, v in (filters or {}).items() if k in FILTER_KEYS and v not in (None, "")}
	where, values, promo, _loc = search.backend().build(filters)
	clause, scope_values = scope_clause(site)
	order = search.SORTS.get(cstr(filters.get("sort")) or "relevance", search.SORTS["relevance"])
	rows = frappe.db.sql(f"""SELECT l.name, {promo} AS promo_boost, l.featured_level
		FROM `tabMarketplace Property Listing` l WHERE {where} AND {clause}
		ORDER BY {order}, l.name DESC LIMIT {SCOPE_CAP}""", {**values, **scope_values}, as_dict=True)
	return rows


def allowed_names(site):
	"""Names of every public listing this website may show (no filters, overrides applied)."""
	ov = overrides(site)
	return [r.name for r in scope_names(site) if cint((ov.get(r.name) or {}).get("enabled", 1))]


def includes(site, listing):
	"""Tenant isolation test: may this website show this listing?"""
	return listing in set(allowed_names(site))


# ----------------------------------------------------------------------------- listing pages
def _order(site, rows, sort):
	"""Curated order: website-featured first, then manual order, then marketplace relevance."""
	ov = overrides(site)
	rows = [r for r in rows if cint((ov.get(r.name) or {}).get("enabled", 1))]
	if sort != "curated":
		return rows
	def key(r):
		o = ov.get(r.name) or {}
		order = cint(o.get("sort_order")) or 10**6
		return (0 if cint(o.get("featured")) else 1, order)
	return sorted(rows, key=key)  # stable: ties keep marketplace relevance order


def listings(site, filters=None, page=1, page_size=None, sort=None):
	filters = {k: v for k, v in (filters or {}).items() if k in FILTER_KEYS and v not in (None, "")}
	size = min(max(cint(page_size) or cint(site.listings_per_page) or 12, 1), 48)
	page = max(cint(page), 1)
	sort = sort or SORT_MAP.get(site.default_sort, "curated")
	key = _key(site, "list", {**filters, "page": page, "size": size, "sort": sort})
	hit = frappe.cache.get_value(key)
	if hit is not None:
		return hit
	rows = scope_names(site, {**filters, **({"sort": sort} if sort != "curated" else {})})
	rows = _order(site, rows, sort)
	total = len(rows)
	chunk = [r.name for r in rows[(page - 1) * size: page * size]]
	cards = search.cards(chunk)
	ov = overrides(site)
	for c in cards:
		c["site_featured"] = bool(cint((ov.get(c.name) or {}).get("featured")))
	out = {"rows": cards, "total": total, "page": page, "page_size": size, "pages": max(1, -(-total // size))}
	frappe.cache.set_value(key, out, expires_in_sec=CACHE_TTL)
	return out


def featured(site, limit=None):
	limit = cint(limit) or cint(site.featured_limit) or 6
	key = _key(site, "featured", {"limit": limit})
	hit = frappe.cache.get_value(key)
	if hit is not None:
		return hit
	ov = overrides(site)
	rows = [r for r in scope_names(site) if cint((ov.get(r.name) or {}).get("enabled", 1))]
	manual = [r.name for r in rows if cint((ov.get(r.name) or {}).get("featured"))]
	auto = [r.name for r in rows if r.name not in manual and cint(r.featured_level) > 0]
	rest = [r.name for r in rows if r.name not in manual and r.name not in auto]
	out = search.cards((manual + auto + rest)[:limit])
	frappe.cache.set_value(key, out, expires_in_sec=CACHE_TTL)
	return out


def counts(site):
	rows = scope_names(site)
	ov = overrides(site)
	return len([r for r in rows if cint((ov.get(r.name) or {}).get("enabled", 1))])


def listing_detail(site, listing_name):
	"""A single listing as this website may show it, or None (other tenants' listings never leak)."""
	if not includes(site, listing_name):
		return None
	return listing_name


def facets(site):
	"""Transaction types / categories present in the participant's inventory for the search bar."""
	key = _key(site, "facets", {})
	hit = frappe.cache.get_value(key)
	if hit is not None:
		return hit
	names = allowed_names(site)
	out = {"transaction_types": [], "categories": []}
	if names:
		out["transaction_types"] = [r[0] for r in frappe.db.sql(
			"SELECT DISTINCT transaction_type FROM `tabMarketplace Property Listing` WHERE name IN %s", (tuple(names),))
			if r[0]]
		out["categories"] = frappe.db.sql(
			"""SELECT DISTINCT c.slug, c.category_name FROM `tabMarketplace Property Listing` l
			JOIN `tabMarketplace Property Category` c ON c.name = l.category
			WHERE l.name IN %s ORDER BY c.category_name""", (tuple(names),), as_dict=True)
	frappe.cache.set_value(key, out, expires_in_sec=CACHE_TTL)
	return out


# ----------------------------------------------------------------------------- projects / agents
def projects(site, limit=48):
	if site.website_type not in ("Developer", "ERP Customer", "Agency") or not cint(site.show_projects):
		return []
	return frappe.get_all("Marketplace Project", filters={"account": site.account, "is_public": 1},
	                      fields=["name", "project_name", "route", "cover_image", "location_label", "project_status",
	                              "handover_date", "starting_price", "currency", "available_units", "modified"],
	                      order_by="modified desc", limit=limit)


def agents(site, limit=60):
	if site.website_type not in ("Agency", "ERP Customer") or not cint(site.show_agents):
		return []
	return frappe.get_all("Marketplace Agent", filters={"account": site.account, "is_active": 1, "public_profile": 1},
	                      fields=["name", "full_name", "photo", "designation", "slug", "languages", "phone", "whatsapp",
	                              "email", "verification_status"], order_by="full_name asc", limit=limit)


def _key(site, kind, params):
	raw = json.dumps(params, sort_keys=True, default=str)
	return f"pp:{site.name}:{version(site.account)}:{site.modified}:{kind}:{hashlib.md5(raw.encode()).hexdigest()}"
