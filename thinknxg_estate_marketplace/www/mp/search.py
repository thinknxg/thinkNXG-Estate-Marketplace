"""Search results and location / category landing pages:
/buy, /rent, /commercial, /search and /<purpose>/<country>/<city>/<area>."""

from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.utils import cint, cstr

from thinknxg_estate_marketplace.services import i18n, promotions, search, seo
from thinknxg_estate_marketplace.services.locations import breadcrumbs
from thinknxg_estate_marketplace.services.saved_searches import ALLOWED_KEYS
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1
INDEXABLE = {"purpose", "location", "category", "page"}
PURPOSE_LABEL = {"buy": "for sale", "rent": "for rent", "commercial": "commercial", "all": ""}


def get_context(context):
	fd = frappe.form_dict
	purpose = cstr(fd.get("purpose") or "all")
	if purpose not in PURPOSE_LABEL:
		purpose = "all"
	site_context(context, active=purpose if purpose != "all" else None)
	params = {k: cstr(fd.get(k)) for k in ALLOWED_KEYS if fd.get(k) not in (None, "")}
	params["purpose"] = purpose
	if fd.get("location"):
		params["location"] = cstr(fd.location).strip("/").lower()
	for k in ("page", "north", "south", "east", "west", "account", "agent", "project"):
		if fd.get(k):
			params[k] = cstr(fd.get(k))
	# a free-text query that names a place becomes a location filter
	if params.get("q") and not params.get("location"):
		loc = frappe.db.get_value("Marketplace Location", {"location_name": params["q"]}, "path")
		if loc:
			params["location"] = loc
			params.pop("q")
	result = search.search(params)
	loc = result.get("location")
	if params.get("location") and not loc:
		context.http_status_code = 404
	context.result = result
	context.params = params
	context.view = "map" if fd.get("view") == "map" else ("list" if fd.get("view") == "list" else "grid")
	context.categories = frappe.get_all("Marketplace Property Category", filters={"is_active": 1},
	                                    fields=["name", "slug", "segment", "has_bedrooms"], order_by="sort_order asc")
	context.amenities = frappe.get_all("Marketplace Amenity", filters={"is_filter": 1}, fields=["name", "slug"],
	                                   order_by="sort_order asc")
	context.sorts = [("relevance", _("Recommended")), ("newest", _("Newest")), ("price_asc", _("Price: low to high")),
	                 ("price_desc", _("Price: high to low")), ("popular", _("Most viewed")), ("area_desc", _("Largest"))]
	context.saved = set()
	if frappe.session.user != "Guest":
		context.saved = set(frappe.get_all("Marketplace Wishlist", filters={"user": frappe.session.user}, pluck="listing"))
	context.ad = promotions.active_ad("Search Results Banner", loc.country if loc else None)
	context.children = []
	if loc:
		context.children = frappe.db.sql("""SELECT location_name, location_name_ar, path FROM `tabMarketplace Location`
			WHERE parent_marketplace_location = %s OR parent_marketplace_location IN
			(SELECT name FROM `tabMarketplace Location` WHERE parent_marketplace_location = %s AND location_type = 'State')
			ORDER BY sort_order, location_name LIMIT 24""", (loc.name, loc.name), as_dict=True)

	# heading, breadcrumbs and SEO
	cat = next((c for c in context.categories if c.slug == params.get("category")), None)
	kind = i18n.category_label(cat.name) if cat else _("Properties")
	where = i18n.location_name(loc) if loc else None
	label = _(PURPOSE_LABEL[purpose]) if PURPOSE_LABEL[purpose] else ""
	if purpose == "commercial":
		heading = _("Commercial properties") + (f" ({kind})" if cat else "")
	else:
		heading = f"{kind} {label}".strip()
	if where:
		heading = _("{0} in {1}").format(heading, where)
	context.heading = heading
	base_path = {"buy": "/buy", "rent": "/rent", "commercial": "/commercial"}.get(purpose, "/search")
	crumbs = [{"label": _("Home"), "url": "/"}]
	if purpose != "all":
		crumbs.append({"label": _(purpose.title()), "url": base_path})
	if loc:
		for b in breadcrumbs(loc.name):
			if b.location_type != "State":
				crumbs.append({"label": i18n.location_name(b), "url": f"{base_path}/{b.path}"})
	context.base_path = base_path + (f"/{loc.path}" if loc else "")
	query = {k: v for k, v in params.items() if k not in ("purpose", "location", "page")}
	context.query_string = urlencode(query)
	context.page_base = context.base_path + ("?" + context.query_string if context.query_string else "")
	page = cint(params.get("page")) or 1
	canonical = context.base_path + (f"?category={params['category']}" if params.get("category") else "")
	if page > 1:
		canonical += ("&" if "?" in canonical else "?") + f"page={page}"
	noindex = bool(set(params) - INDEXABLE) or result["total"] == 0
	description = (loc.description if loc and loc.description else
	               _("{0} listings. Compare prices, photos and locations, and contact verified agents and owners.")
	               .format(result["total"]) + " " + heading + ".")
	seo.apply(context, heading, description, canonical=canonical, noindex=noindex, breadcrumbs=crumbs,
	          image=(result["rows"][0].cover_image if result["rows"] else None))
	context.crumbs = crumbs
	context.location = loc
	return context
