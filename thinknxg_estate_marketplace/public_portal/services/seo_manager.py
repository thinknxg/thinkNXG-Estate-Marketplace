"""Per-website SEO: canonical host, meta tags, structured data, sitemap.xml and robots.txt."""

import json
from xml.sax.saxutils import escape

import frappe
from frappe.utils import cint, cstr, strip_html

from thinknxg_estate_marketplace.public_portal.services import listing_aggregator, participant_resolver as resolver

DEFAULT_ROBOTS = "User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /enquire\nSitemap: {base}/sitemap.xml\n"
NOINDEX_ROBOTS = "User-agent: *\nDisallow: /\n"
SITEMAP_CAP = 5000


def scheme_for(host):
	host = cstr(host).lower()
	if host.endswith((".test", ".localhost", ".local")) or host.startswith("localhost") or host.split(":")[0].replace(".", "").isdigit():
		return getattr(getattr(frappe.local, "request", None), "scheme", None) or "http"
	return "https"


def primary_host(site, fallback=None):
	row = frappe.db.get_value("Public Portal Domain", {"website": site.name, "status": "Active", "is_primary": 1}, "name")
	return row or fallback


def base_url(site, request_host=None):
	host = primary_host(site, request_host)
	return f"{scheme_for(host)}://{host}" if host else ""


def is_indexable(site, request_host=None, via_path=False):
	"""Free path access and secondary hosts never compete with the canonical site."""
	if cint(site.noindex) or via_path:
		return False
	return True


def describe(text, limit=158):
	text = " ".join(strip_html(cstr(text)).split())
	return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def page_meta(site, title, description=None, image=None, path="/", base="", indexable=True, og_type="website",
              json_ld=None):
	full_title = f"{title} | {site.website_name}" if title and title != site.website_name else (
		site.seo_title or site.website_name)
	desc = describe(description or site.seo_description or site.tagline or site.about or site.website_name)
	img = image or site.og_image or site.banner_image or site.logo
	if img and img.startswith("/"):
		img = base + img
	canonical = base + (path if path != "/" else "/") if base else None
	return frappe._dict(title=full_title, description=desc, image=img, canonical=canonical,
	                    robots=None if indexable else "noindex, nofollow", og_type=og_type,
	                    json_ld=[json.dumps(j, ensure_ascii=False, default=str).replace("</", "<\\/")
	                             for j in (json_ld or []) if j])


def organisation_ld(site, base):
	kind = {"Agent": "RealEstateAgent", "Agency": "RealEstateAgent", "Developer": "Organization",
	        "ERP Customer": "RealEstateAgent"}.get(site.website_type, "Organization")
	d = {"@context": "https://schema.org", "@type": kind, "name": site.website_name, "url": base + "/"}
	if site.logo:
		d["logo"] = base + site.logo if site.logo.startswith("/") else site.logo
	if site.contact_phone:
		d["telephone"] = site.contact_phone
	if site.contact_email:
		d["email"] = site.contact_email
	if site.contact_address:
		d["address"] = site.contact_address
	same = [u for u in (site.facebook_url, site.instagram_url, site.x_url, site.linkedin_url, site.youtube_url) if u]
	if same:
		d["sameAs"] = same
	return d


def listing_ld(row, url, image):
	d = {"@context": "https://schema.org", "@type": "Offer" if not row.price_on_request else "Residence",
	     "url": url, "name": row.title}
	if image:
		d["image"] = image
	if not cint(row.price_on_request) and row.price:
		d["price"] = row.price
		d["priceCurrency"] = row.currency
	return d


def robots(site, base):
	if cint(site.noindex):
		return NOINDEX_ROBOTS
	custom = cstr(site.robots_txt).strip()
	if custom:
		return custom + "\n"
	return DEFAULT_ROBOTS.format(base=base)


def sitemap(site, base):
	urls = [("/", None), ("/properties", None), ("/contact", None)]
	if cint(site.show_projects) and site.website_type in ("Developer", "ERP Customer", "Agency"):
		urls.append(("/projects", None))
		urls += [(f"/projects/{p.route}", p.modified) for p in listing_aggregator.projects(site, 200) if p.route]
	if cint(site.show_agents) and site.website_type in ("Agency", "ERP Customer"):
		urls.append(("/agents", None))
	for p in frappe.get_all("Public Portal Page", filters={"website": site.name, "is_published": 1},
	                        fields=["slug", "modified"]):
		urls.append((f"/{p.slug}", p.modified))
	names = listing_aggregator.allowed_names(site)[:SITEMAP_CAP]
	if names:
		for r in frappe.db.sql("SELECT route, modified FROM `tabMarketplace Property Listing` WHERE name IN %s",
		                       (tuple(names),), as_dict=True):
			if r.route:
				urls.append((f"/properties/{r.route}", r.modified))
	out = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
	for path, mod in urls:
		out.append(f"<url><loc>{escape(base + path)}</loc>" + (f"<lastmod>{str(mod)[:10]}</lastmod>" if mod else "")
		           + "</url>")
	out.append("</urlset>")
	return "\n".join(out)
