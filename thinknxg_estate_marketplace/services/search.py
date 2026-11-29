"""Property search.

Search runs through a backend object so an external engine (OpenSearch, Meilisearch, Typesense)
can replace the database later without touching pages or APIs: set `marketplace_search_backend`
in site_config to the dotted path of a class with the same `search`, `map_points` and `count`
methods. The default backend queries MariaDB directly:

- only `is_public = 1` rows are ever read, so the public site cannot surface drafts, expired,
  suspended or private records;
- location filters use the nested-set range of the location tree (one indexed range scan for
  "everything in Muscat", however deep the tree);
- prices are compared in the base currency (`price_base`, rents also normalised per year in
  `annual_price_base`), so listings priced in different currencies filter and sort together;
- results are cached for a minute per parameter set; any listing change bumps the cache version.
"""

import hashlib
import json

import frappe
from frappe.utils import cint, cstr, flt, getdate, now_datetime

from thinknxg_estate_marketplace.services.listings import SQFT_TO_SQM, exchange_rate

PAGE_SIZE = 24
MAX_PAGE_SIZE = 60
MAX_PAGE = 200
MAP_LIMIT = 500
CACHE_TTL = 60

CARD_FIELDS = ("name", "title", "route", "transaction_type", "rental_term", "price", "currency", "price_period",
               "price_on_request", "location_label", "city_name", "area_name", "bedrooms", "bathrooms", "area_sqm",
               "plot_area_sqm", "category", "segment", "cover_image", "featured_level", "is_verified", "account",
               "agent", "latitude", "longitude", "hide_exact_location", "published_on", "completion_status",
               "furnishing", "project", "top_search_until")

SORTS = {
	"relevance": "(l.top_search_until > NOW()) DESC, promo_boost DESC, l.featured_level DESC, l.rank_score DESC, "
	             "l.published_on DESC",
	"newest": "l.published_on DESC",
	"price_asc": "l.price_on_request ASC, l.annual_price_base ASC",
	"price_desc": "l.price_on_request ASC, l.annual_price_base DESC",
	"popular": "l.view_count DESC, l.lead_count DESC, l.published_on DESC",
	"area_desc": "l.area_sqm DESC",
}

PURPOSES = {
	"buy": {"transaction_type": ("Sale",), "segment": ("Residential", "Land")},
	"rent": {"transaction_type": ("Rent", "Lease"), "segment": ("Residential",)},
	"commercial": {"segment": ("Commercial", "Hospitality", "Land")},
	"all": {},
}

BOOL_FEATURES = ("balcony", "swimming_pool", "garden", "pet_friendly", "maid_room", "study_room")


def _csv(value, limit=25):
	if isinstance(value, (list, tuple)):
		items = value
	else:
		items = cstr(value).split(",")
	return [cstr(i).strip() for i in items if cstr(i).strip()][:limit]


def resolve_location(value):
	"""A location given as a URL path ('oman/muscat'), a name, or a docname -> row with lft/rgt."""
	value = cstr(value).strip().strip("/").lower()
	if not value:
		return None
	row = frappe.db.get_value("Marketplace Location", {"path": value},
	                          ["name", "lft", "rgt", "location_name", "path", "location_type", "latitude", "longitude",
	                           "country", "display_path", "description", "image"], as_dict=True)
	if not row:
		row = frappe.db.get_value("Marketplace Location", value,
		                          ["name", "lft", "rgt", "location_name", "path", "location_type", "latitude",
		                           "longitude", "country", "display_path", "description", "image"], as_dict=True)
	return row


class SQLSearchBackend:
	def build(self, params):
		p = frappe._dict(params or {})
		where, values = ["l.is_public = 1"], {}

		purpose = PURPOSES.get(cstr(p.purpose) or "all", {})
		txn = _csv(p.transaction_type)
		if txn:
			where.append("l.transaction_type IN %(txn)s")
			values["txn"] = tuple(t for t in txn if t in ("Sale", "Rent", "Lease")) or ("-",)
		elif purpose.get("transaction_type"):
			where.append("l.transaction_type IN %(txn)s")
			values["txn"] = purpose["transaction_type"]
		segment = _csv(p.segment)
		if segment or purpose.get("segment"):
			where.append("l.segment IN %(seg)s")
			values["seg"] = tuple(segment) if segment else purpose["segment"]
		if p.rental_term:
			where.append("l.rental_term IN %(term)s")
			values["term"] = tuple(_csv(p.rental_term))

		loc = resolve_location(p.location) if p.location else None
		if p.location and not loc:
			where.append("1 = 0")
		if loc:
			where.append("""l.location IN (SELECT name FROM `tabMarketplace Location`
				WHERE lft >= %(loc_lft)s AND rgt <= %(loc_rgt)s)""")
			values.update(loc_lft=loc.lft, loc_rgt=loc.rgt)
		if p.country:
			where.append("l.country = %(country)s")
			values["country"] = p.country

		cats = _csv(p.category)
		if cats:
			names = frappe.get_all("Marketplace Property Category",
			                       filters=[["is_active", "=", 1], ["slug", "in", cats]], pluck="name") + \
				[c for c in cats if frappe.db.exists("Marketplace Property Category", c)]
			where.append("l.category IN %(cats)s")
			values["cats"] = tuple(set(names)) or ("-",)

		q = cstr(p.q).strip()[:100]
		if q:
			where.append("(l.title LIKE %(q)s OR l.location_label LIKE %(q)s OR l.name = %(qexact)s)")
			values.update(q=f"%{q}%", qexact=q.upper())

		self._price(p, where, values)
		beds = cstr(p.bedrooms).lower()
		if beds == "studio" or beds == "0":
			where.append("l.bedrooms = 0")
		elif beds.endswith("+") and cint(beds[:-1]):
			where.append("l.bedrooms >= %(beds)s")
			values["beds"] = cint(beds[:-1])
		elif cint(beds):
			bed_list = [cint(b) for b in _csv(p.bedrooms) if cint(b)]
			where.append("l.bedrooms IN %(bedlist)s")
			values["bedlist"] = tuple(bed_list)
		if cint(p.bathrooms):
			where.append("l.bathrooms >= %(baths)s")
			values["baths"] = cint(p.bathrooms)
		factor = SQFT_TO_SQM if p.area_unit == "sqft" else 1
		if flt(p.min_area):
			where.append("l.area_sqm >= %(min_area)s")
			values["min_area"] = flt(p.min_area) * factor
		if flt(p.max_area):
			where.append("l.area_sqm <= %(max_area)s")
			values["max_area"] = flt(p.max_area) * factor
		if flt(p.min_plot):
			where.append("l.plot_area_sqm >= %(min_plot)s")
			values["min_plot"] = flt(p.min_plot) * factor
		furn = _csv(p.furnishing)
		if furn:
			where.append("l.furnishing IN %(furn)s")
			values["furn"] = tuple(furn)
		comp = _csv(p.completion_status)
		if comp:
			where.append("l.completion_status IN %(comp)s")
			values["comp"] = tuple(comp)
		if cint(p.verified):
			where.append("l.is_verified = 1")
		if cint(p.featured):
			where.append("l.featured_level > 0")
		if cint(p.parking):
			where.append("l.parking_spaces > 0")
		for feature in BOOL_FEATURES:
			if cint(p.get(feature)):
				where.append(f"l.{feature} = 1")
		if p.available_by:
			where.append("(l.available_from IS NULL OR l.available_from <= %(avail)s)")
			values["avail"] = getdate(p.available_by)
		if p.account:
			where.append("l.account = %(account)s")
			values["account"] = p.account
		if p.agent:
			where.append("l.agent = %(agent)s")
			values["agent"] = p.agent
		if p.project:
			where.append("l.project = %(project)s")
			values["project"] = p.project
		if cint(p.new_projects):
			where.append("(l.project IS NOT NULL AND l.project != '' OR l.completion_status != 'Ready')")
		amenities = _csv(p.amenities)
		if amenities:
			names = frappe.get_all("Marketplace Amenity", filters={"slug": ["in", amenities]}, pluck="name") or \
				amenities
			where.append("""(SELECT COUNT(DISTINCT a.amenity) FROM `tabMarketplace Listing Amenity` a
				WHERE a.parent = l.name AND a.parenttype = 'Marketplace Property Listing'
				AND a.amenity IN %(amen)s) = %(amen_n)s""")
			values.update(amen=tuple(names), amen_n=len(set(names)))
		if all(p.get(k) not in (None, "") for k in ("north", "south", "east", "west")):
			where.append("l.latitude BETWEEN %(s)s AND %(n)s AND l.longitude BETWEEN %(w)s AND %(e)s")
			values.update(s=flt(p.south), n=flt(p.north), w=flt(p.west), e=flt(p.east))
		if p.exclude:
			where.append("l.name NOT IN %(exclude)s")
			values["exclude"] = tuple(_csv(p.exclude))

		promo = "0"
		if loc or cats:
			# Location / Category Promotion: boosted when the searched place or category is the target
			conds = []
			if loc:
				conds.append("""(pr.placement = 'Location Promotion' AND pr.target_location IN
					(SELECT name FROM `tabMarketplace Location` WHERE lft <= %(loc_lft)s AND rgt >= %(loc_rgt)s))""")
			if cats:
				conds.append("(pr.placement = 'Category Promotion' AND pr.target_category IN %(cats)s)")
			promo = f"""EXISTS(SELECT 1 FROM `tabMarketplace Promotion` pr WHERE pr.subject = l.name
				AND pr.subject_type = 'Marketplace Property Listing' AND pr.status = 'Active' AND ({' OR '.join(conds)}))"""
		return " AND ".join(where), values, promo, loc

	def _price(self, p, where, values):
		currency = p.currency
		rate = exchange_rate(currency) if currency else 1.0
		rate = rate or 1.0
		field = "l.annual_price_base" if (p.price_basis == "yearly") else "l.price_base"
		if flt(p.min_price):
			where.append(f"{field} >= %(min_price)s")
			values["min_price"] = flt(p.min_price) * rate
		if flt(p.max_price):
			where.append(f"{field} <= %(max_price)s AND l.price_on_request = 0")
			values["max_price"] = flt(p.max_price) * rate

	def search(self, params):
		where, values, promo, loc = self.build(params)
		p = frappe._dict(params or {})
		page = min(max(cint(p.page) or 1, 1), MAX_PAGE)
		size = min(max(cint(p.page_size) or PAGE_SIZE, 1), MAX_PAGE_SIZE)
		order = SORTS.get(cstr(p.sort), SORTS["relevance"])
		cols = ", ".join(f"l.`{c}`" for c in CARD_FIELDS)
		rows = frappe.db.sql(f"""SELECT {cols}, {promo} AS promo_boost
			FROM `tabMarketplace Property Listing` l WHERE {where}
			ORDER BY {order}, l.name DESC LIMIT %(limit)s OFFSET %(offset)s""",
		                     {**values, "limit": size, "offset": (page - 1) * size}, as_dict=True)
		total = frappe.db.sql(f"SELECT COUNT(*) FROM `tabMarketplace Property Listing` l WHERE {where}", values)[0][0]
		return {"rows": rows, "total": total, "page": page, "page_size": size,
		        "pages": max(1, -(-total // size)), "location": loc}

	def count(self, params):
		where, values, _promo, _loc = self.build(params)
		return frappe.db.sql(f"SELECT COUNT(*) FROM `tabMarketplace Property Listing` l WHERE {where}", values)[0][0]

	def map_points(self, params):
		where, values, _promo, _loc = self.build(params)
		return frappe.db.sql(f"""SELECT l.name, l.title, l.route, l.price, l.currency, l.price_period,
			l.price_on_request, l.latitude, l.longitude, l.hide_exact_location, l.cover_image, l.bedrooms,
			l.transaction_type, l.featured_level
			FROM `tabMarketplace Property Listing` l
			WHERE {where} AND l.latitude IS NOT NULL AND l.latitude != 0
			ORDER BY l.featured_level DESC, l.rank_score DESC LIMIT {MAP_LIMIT}""", values, as_dict=True)


def backend():
	path = frappe.conf.get("marketplace_search_backend")
	if path:
		return frappe.get_attr(path)()
	return SQLSearchBackend()


# ----------------------------------------------------------------------------- public helpers
def _cache_key(kind, params):
	version = frappe.cache.get_value("mp_search_version") or 0
	raw = json.dumps({k: params[k] for k in sorted(params) if params[k] not in (None, "")}, default=str)
	return f"mp_search:{kind}:{version}:{hashlib.md5(raw.encode()).hexdigest()}"


def invalidate_cache(doc=None, method=None):
	frappe.cache.set_value("mp_search_version", (frappe.cache.get_value("mp_search_version") or 0) + 1)


def search(params, use_cache=True):
	params = {k: v for k, v in dict(params or {}).items() if k not in ("cmd", "_")}
	key = _cache_key("list", params)
	result = frappe.cache.get_value(key) if use_cache else None
	if result is None:
		result = backend().search(params)
		decorate(result["rows"])
		frappe.cache.set_value(key, result, expires_in_sec=CACHE_TTL)
	from thinknxg_estate_marketplace.services import analytics
	analytics.track_many([r["name"] for r in result["rows"]], "impressions")
	return result


def map_points(params):
	key = _cache_key("map", params)
	points = frappe.cache.get_value(key)
	if points is None:
		points = backend().map_points(params)
		for pt in points:
			if pt.hide_exact_location:
				pt.latitude, pt.longitude = round(flt(pt.latitude), 2), round(flt(pt.longitude), 2)
			pt.pop("hide_exact_location", None)
		frappe.cache.set_value(key, points, expires_in_sec=CACHE_TTL)
	return points


def decorate(rows):
	"""Attach publisher names, logos and photo counts in three queries (no N+1)."""
	if not rows:
		return rows
	accounts = {r.account for r in rows}
	agents = {r.agent for r in rows if r.agent}
	names = [r.name for r in rows]
	acc = {a.name: a for a in frappe.get_all(
		"Marketplace Account", filters={"name": ["in", list(accounts)]},
		fields=["name", "account_name", "logo", "account_type", "slug", "verification_status"])}
	agt = {a.name: a for a in frappe.get_all(
		"Marketplace Agent", filters={"name": ["in", list(agents) or ["-"]]},
		fields=["name", "full_name", "photo", "slug", "verification_status"])}
	counts = dict(frappe.db.sql("""SELECT parent, COUNT(*) FROM `tabMarketplace Listing Image`
		WHERE parenttype = 'Marketplace Property Listing' AND parent IN %s GROUP BY parent""", (tuple(names),)))
	now = now_datetime()
	for r in rows:
		a = acc.get(r.account) or {}
		g = agt.get(r.agent) or {}
		r["publisher"] = {"name": a.get("account_name"), "logo": a.get("logo"), "type": a.get("account_type"),
		                  "slug": a.get("slug"), "verified": a.get("verification_status") == "Verified"}
		r["agent_info"] = {"name": g.get("full_name"), "photo": g.get("photo"), "slug": g.get("slug")} if g else None
		r["photo_count"] = counts.get(r.name, 0)
		r["is_top"] = bool(r.get("top_search_until") and r["top_search_until"] > now)
		if r.hide_exact_location:
			r["latitude"], r["longitude"] = round(flt(r.latitude), 2), round(flt(r.longitude), 2)
		for private in ("top_search_until", "hide_exact_location", "promo_boost"):
			r.pop(private, None)
	return rows


def cards(names):
	"""Card rows for given listing names, in that order, public only."""
	if not names:
		return []
	cols = ", ".join(f"`{c}`" for c in CARD_FIELDS)
	rows = frappe.db.sql(f"""SELECT {cols} FROM `tabMarketplace Property Listing`
		WHERE name IN %s AND is_public = 1""", (tuple(names),), as_dict=True)
	order = {n: i for i, n in enumerate(names)}
	rows.sort(key=lambda r: order.get(r.name, 0))
	return decorate(rows)


def similar(listing, limit=6):
	doc = frappe.db.get_value("Marketplace Property Listing", listing,
	                          ["name", "category", "transaction_type", "city_name", "annual_price_base", "bedrooms",
	                           "country"], as_dict=True)
	if not doc:
		return []
	price = flt(doc.annual_price_base)
	names = frappe.db.sql("""SELECT name FROM `tabMarketplace Property Listing`
		WHERE is_public = 1 AND name != %(name)s AND category = %(cat)s AND transaction_type = %(txn)s
		AND country = %(country)s AND (%(price)s = 0 OR annual_price_base BETWEEN %(lo)s AND %(hi)s)
		ORDER BY (city_name = %(city)s) DESC, ABS(bedrooms - %(beds)s) ASC, featured_level DESC, rank_score DESC
		LIMIT %(limit)s""",
	                      {"name": doc.name, "cat": doc.category, "txn": doc.transaction_type, "country": doc.country,
	                       "price": price, "lo": price * 0.6, "hi": price * 1.4, "city": doc.city_name or "",
	                       "beds": cint(doc.bedrooms), "limit": limit}, pluck=True)
	return cards(names)


def recommended(user=None, limit=8):
	"""For a signed-in visitor: the category, deal and city they look at most. Otherwise popular."""
	user = user or frappe.session.user
	if user != "Guest":
		pref = frappe.db.sql("""SELECT l.category, l.transaction_type, l.city_name, COUNT(*) n
			FROM (SELECT listing FROM `tabMarketplace Recent View` WHERE user = %(u)s
			      UNION ALL SELECT listing FROM `tabMarketplace Wishlist` WHERE user = %(u)s) v
			JOIN `tabMarketplace Property Listing` l ON l.name = v.listing
			GROUP BY l.category, l.transaction_type, l.city_name ORDER BY n DESC LIMIT 1""", {"u": user}, as_dict=True)
		if pref:
			seen = frappe.get_all("Marketplace Recent View", filters={"user": user}, pluck="listing", limit=200)
			names = frappe.db.sql("""SELECT name FROM `tabMarketplace Property Listing`
				WHERE is_public = 1 AND category = %s AND transaction_type = %s AND city_name = %s
				AND name NOT IN %s ORDER BY featured_level DESC, rank_score DESC LIMIT %s""",
			                      (pref[0].category, pref[0].transaction_type, pref[0].city_name or "",
			                       tuple(seen) or ("-",), limit), pluck=True)
			if names:
				return cards(names)
	names = frappe.db.sql("""SELECT name FROM `tabMarketplace Property Listing` WHERE is_public = 1
		ORDER BY view_count DESC, rank_score DESC LIMIT %s""", limit, pluck=True)
	return cards(names)


def autocomplete(term, limit=8):
	term = cstr(term).strip()[:60]
	if len(term) < 2:
		return []
	like = f"%{term}%"
	out = [{"type": "location", "label": r.display_path or r.location_name, "value": r.path, "kind": r.location_type}
	       for r in frappe.db.sql("""SELECT location_name, display_path, path, location_type
		FROM `tabMarketplace Location` WHERE (location_name LIKE %(l)s OR location_name_ar LIKE %(l)s)
		ORDER BY (location_name LIKE %(p)s) DESC, is_popular DESC, rgt - lft DESC LIMIT %(n)s""",
	                              {"l": like, "p": f"{term}%", "n": limit}, as_dict=True)]
	out += [{"type": "project", "label": r.project_name, "value": r.route}
	        for r in frappe.get_all("Marketplace Project", filters={"is_public": 1, "project_name": ["like", like]},
	                                fields=["project_name", "route"], limit=4)]
	out += [{"type": "account", "label": r.account_name, "value": r.slug, "kind": r.account_type}
	        for r in frappe.get_all("Marketplace Account",
	                                filters={"status": "Active", "public_profile": 1, "account_name": ["like", like],
	                                         "account_type": ["in", ("Agency", "Developer", "Broker")]},
	                                fields=["account_name", "slug", "account_type"], limit=4)]
	return out


def refresh_price_base():
	"""Daily: re-apply exchange rates to every listing priced outside the base currency."""
	base = frappe.db.get_single_value("Marketplace Settings", "base_currency")
	currencies = frappe.db.sql("""SELECT DISTINCT currency FROM `tabMarketplace Property Listing`
		WHERE currency != %s""", base, pluck=True)
	for cur in currencies:
		rate = exchange_rate(cur)
		if not rate:
			continue
		frappe.db.sql("""UPDATE `tabMarketplace Property Listing`
			SET price_base = ROUND(price * %(r)s, 2),
			    annual_price_base = ROUND(price * %(r)s * CASE price_period WHEN 'Per Month' THEN 12
			        WHEN 'Per Week' THEN 52 WHEN 'Per Night' THEN 365 ELSE 1 END, 2)
			WHERE currency = %(c)s""", {"r": rate, "c": cur})
	invalidate_cache()
