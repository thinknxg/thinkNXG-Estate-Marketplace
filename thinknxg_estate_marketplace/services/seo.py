"""SEO: page metadata, Open Graph, canonical URLs, schema.org JSON-LD, sitemap entries, robots.txt."""

import json

import frappe
from frappe.utils import cstr, get_url, strip_html

ROBOTS = """User-agent: *
Disallow: /app
Disallow: /api/
Disallow: /portal
Disallow: /checkout
Disallow: /compare
Disallow: /register
Disallow: /login
Disallow: /*?*sort=
Sitemap: {url}/mp-sitemap.xml
"""


def settings():
	return frappe.get_cached_doc("Marketplace Settings")


def title(text):
	suffix = settings().title_suffix
	return f"{text} | {suffix}" if suffix and suffix not in cstr(text) else cstr(text)


def describe(text, limit=158):
	text = " ".join(strip_html(cstr(text)).split())
	return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def apply(context, page_title, description=None, image=None, canonical=None, noindex=False, og_type="website",
          json_ld=None, breadcrumbs=None):
	s = settings()
	context.title = title(page_title)
	description = describe(description or s.default_meta_description)
	canonical = get_url(canonical) if canonical else None
	image = get_url(image) if image and image.startswith("/") else (image or (get_url(s.og_image) if s.og_image else None))
	meta = {"description": description, "og:title": page_title, "og:description": description, "og:type": og_type,
	        "og:site_name": s.marketplace_name, "twitter:card": "summary_large_image"}
	if image:
		meta["og:image"] = image
		meta["twitter:image"] = image
	if canonical:
		meta["og:url"] = canonical
	context.metatags = meta
	context.mp_canonical = canonical
	context.mp_noindex = noindex or bool(s.noindex_site)
	blocks = []
	if json_ld:
		blocks.append(json_ld)
	if breadcrumbs:
		blocks.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
			{"@type": "ListItem", "position": i + 1, "name": b["label"], "item": get_url(b["url"])}
			for i, b in enumerate(breadcrumbs)]})
	context.mp_json_ld = [json.dumps(b, ensure_ascii=False, default=str).replace("</", "<\\/") for b in blocks]
	context.mp_breadcrumbs = breadcrumbs or []


def listing_json_ld(doc, url, images):
	offer = {"@type": "Offer", "priceCurrency": doc.currency, "availability": "https://schema.org/InStock",
	         "url": url}
	if not doc.price_on_request:
		offer["price"] = doc.price
	data = {
		"@context": "https://schema.org", "@type": "RealEstateListing", "name": doc.title, "url": url,
		"description": describe(doc.description, 500), "datePosted": cstr(doc.published_on or "")[:10],
		"image": [get_url(i) if i.startswith("/") else i for i in images[:8]],
		"offers": offer,
		"about": {
			"@type": "Accommodation" if doc.segment == "Residential" else "Place",
			"name": doc.title, "numberOfRooms": doc.bedrooms or None, "numberOfBathroomsTotal": doc.bathrooms or None,
			"floorSize": {"@type": "QuantitativeValue", "value": doc.area_sqm, "unitCode": "MTK"} if doc.area_sqm else None,
			"address": {"@type": "PostalAddress", "addressLocality": doc.city_name, "addressRegion": doc.area_name,
			            "addressCountry": doc.country},
		},
	}
	if doc.latitude and not doc.hide_exact_location:
		data["about"]["geo"] = {"@type": "GeoCoordinates", "latitude": doc.latitude, "longitude": doc.longitude}
	data["about"] = {k: v for k, v in data["about"].items() if v not in (None, "")}
	return data


def organisation_json_ld(acc, url):
	kind = "RealEstateAgent" if acc.account_type in ("Agency", "Broker", "Individual") else "Organization"
	return {"@context": "https://schema.org", "@type": kind, "name": acc.account_name, "url": url,
	        "logo": get_url(acc.logo) if acc.logo else None, "telephone": acc.phone or None,
	        "description": describe(acc.about, 300)}


def sitemap_entries(page=1, per_page=40000):
	"""Public URLs for the marketplace sitemap (paged: sitemap index + one file per 40,000 URLs)."""
	start = (max(page, 1) - 1) * per_page
	out = []
	if page == 1:
		for path in ("/", "/buy", "/rent", "/commercial", "/new-projects", "/agents", "/agencies", "/developers",
		             "/pricing", "/list-your-property", "/about-us", "/contact-us"):
			out.append({"loc": get_url(path), "lastmod": None})
		for loc in frappe.get_all("Marketplace Location", filters={"location_type": ["in", ("Country", "City",
		                                                                                    "Area")]},
		                          fields=["path", "modified"], limit=5000):
			for purpose in ("buy", "rent"):
				out.append({"loc": get_url(f"/{purpose}/{loc.path}"), "lastmod": loc.modified})
		for acc in frappe.get_all("Marketplace Account", filters={"status": "Active", "public_profile": 1,
		                                                          "account_type": ["in", ("Agency", "Developer",
		                                                                                  "Broker")]},
		                          fields=["slug", "account_type", "modified"], limit=20000):
			prefix = "developer" if acc.account_type == "Developer" else "agency"
			out.append({"loc": get_url(f"/{prefix}/{acc.slug}"), "lastmod": acc.modified})
		for agent in frappe.get_all("Marketplace Agent", filters={"is_active": 1, "public_profile": 1},
		                            fields=["slug", "modified"], limit=20000):
			out.append({"loc": get_url(f"/agent/{agent.slug}"), "lastmod": agent.modified})
		for proj in frappe.get_all("Marketplace Project", filters={"is_public": 1}, fields=["route", "modified"],
		                           limit=20000):
			out.append({"loc": get_url(f"/project/{proj.route}"), "lastmod": proj.modified})
	for row in frappe.db.sql("""SELECT route, modified FROM `tabMarketplace Property Listing` WHERE is_public = 1
		ORDER BY published_on DESC LIMIT %s OFFSET %s""", (per_page, start), as_dict=True):
		out.append({"loc": get_url(f"/listing/{row.route}"), "lastmod": row.modified})
	return out


def listing_pages(per_page=40000):
	count = frappe.db.count("Marketplace Property Listing", {"is_public": 1})
	return max(1, -(-count // per_page))


def apply_robots():
	ws = frappe.get_single("Website Settings")
	ws.robots_txt = ROBOTS.format(url=get_url())
	ws.flags.ignore_permissions = True
	ws.save(ignore_permissions=True)
