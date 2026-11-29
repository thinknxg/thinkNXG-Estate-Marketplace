"""Marketplace home page (set as the website home page on install)."""

import frappe
from frappe import _

from thinknxg_estate_marketplace.services import promotions, search, seo
from thinknxg_estate_marketplace.services.locations import listing_counts
from thinknxg_estate_marketplace.services.site import account_card, site_context

no_cache = 1


def get_context(context):
	site_context(context, active="home")
	cache = frappe.cache.get_value("mp_home_sections")
	if cache is None:
		cache = sections()
		frappe.cache.set_value("mp_home_sections", cache, expires_in_sec=300)
	context.update(cache)
	featured = [p["listing"] for p in promotions.homepage_featured(8)]
	context.featured = search.cards(featured)
	if len(context.featured) < 4:
		extra = frappe.get_all("Marketplace Property Listing", filters={"is_public": 1, "featured_level": [">", 0],
		                                                                "name": ["not in", featured or ["-"]]},
		                       pluck="name", order_by="featured_level desc, rank_score desc", limit=8 - len(featured))
		context.featured += search.cards(extra)
	context.ad = promotions.active_ad("Home Banner")
	context.saved = set()
	if frappe.session.user != "Guest":
		context.saved = set(frappe.get_all("Marketplace Wishlist", filters={"user": frappe.session.user}, pluck="listing"))
	seo.apply(context, context.mp.name + " — " + _("Buy, rent and lease property"),
	          canonical="/", json_ld={"@context": "https://schema.org", "@type": "WebSite", "name": context.mp.name,
	                                  "url": frappe.utils.get_url(), "potentialAction": {
		                                  "@type": "SearchAction", "target": frappe.utils.get_url("/search?q={q}"),
		                                  "query-input": "required name=q"}})
	return context


def sections():
	popular = frappe.get_all("Marketplace Location", filters={"is_popular": 1},
	                         fields=["name", "location_name", "location_name_ar", "path", "image", "display_path",
	                                 "location_type"], order_by="sort_order asc, location_name asc", limit=12)
	counts = listing_counts([p.name for p in popular])
	for p in popular:
		p["count"] = counts.get(p.name, 0)
	popular.sort(key=lambda p: -p["count"])
	cats = frappe.db.sql("""SELECT c.name, c.slug, c.icon, c.segment, c.category_name_ar,
		(SELECT COUNT(*) FROM `tabMarketplace Property Listing` l WHERE l.category = c.name AND l.is_public = 1) n
		FROM `tabMarketplace Property Category` c WHERE c.is_active = 1 ORDER BY c.sort_order""", as_dict=True)
	premium = frappe.get_all("Marketplace Property Listing", filters={"is_public": 1, "featured_level": [">=", 2]},
	                         pluck="name", order_by="rank_score desc", limit=6)
	recent = frappe.get_all("Marketplace Property Listing", filters={"is_public": 1}, pluck="name",
	                        order_by="published_on desc", limit=8)
	projects = frappe.get_all("Marketplace Project", filters={"is_public": 1},
	                          fields=["name", "project_name", "route", "cover_image", "location_label", "starting_price",
	                                  "currency", "project_status", "featured_until", "account"],
	                          order_by="featured_until desc, modified desc", limit=6)
	featured_agencies = promotions.featured_profiles("Featured Agency", 8) + \
		promotions.featured_profiles("Featured Developer", 4)
	agencies = frappe.get_all("Marketplace Account",
	                          filters={"status": "Active", "public_profile": 1,
	                                   "account_type": ["in", ("Agency", "Developer", "Broker")]},
	                          fields=["name", "account_name", "slug", "logo", "account_type", "verification_status",
	                                  "featured_until"], order_by="featured_until desc, verification_status desc", limit=40)
	agencies.sort(key=lambda a: (a.name not in featured_agencies, a.verification_status != "Verified"))
	featured_agents = promotions.featured_profiles("Featured Agent", 8)
	agents = frappe.db.sql("""SELECT a.name, a.full_name, a.slug, a.photo, a.designation, a.verification_status,
		m.account_name, (SELECT COUNT(*) FROM `tabMarketplace Property Listing` l WHERE l.agent = a.name
		AND l.is_public = 1) listings
		FROM `tabMarketplace Agent` a JOIN `tabMarketplace Account` m ON m.name = a.account
		WHERE a.is_active = 1 AND a.public_profile = 1 AND m.status = 'Active'
		ORDER BY (a.featured_until > NOW()) DESC, listings DESC LIMIT 8""", as_dict=True)
	stats = {
		"listings": frappe.db.count("Marketplace Property Listing", {"is_public": 1}),
		"publishers": frappe.db.count("Marketplace Account", {"status": "Active"}),
		"cities": frappe.db.sql("""SELECT COUNT(DISTINCT city_name) FROM `tabMarketplace Property Listing`
			WHERE is_public = 1""")[0][0],
		"countries": frappe.db.sql("""SELECT COUNT(DISTINCT country) FROM `tabMarketplace Property Listing`
			WHERE is_public = 1""")[0][0],
	}
	from thinknxg_estate_marketplace.api.billing import public_plans
	return {
		"popular": popular, "categories": cats, "premium": search.cards(premium), "recent": search.cards(recent),
		"projects": projects, "agencies": [account_card(a) for a in agencies[:8]], "agents": agents,
		"featured_agent_names": featured_agents, "stats": stats, "plans": public_plans("web")[:4],
	}
