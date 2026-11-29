"""/mp-sitemap.xml — sitemap index when the marketplace is large, else one urlset. ?page=n for parts."""

import frappe
from frappe.utils import cint, get_url

from thinknxg_estate_marketplace.services import seo

no_cache = 1
base_template_path = "www/mp-sitemap.xml"


def get_context(context):
	page = cint(frappe.form_dict.get("page"))
	pages = seo.listing_pages()
	frappe.local.response["content_type"] = "application/xml"
	if not page and pages > 1:
		return {"index": [get_url(f"/mp-sitemap.xml?page={i}") for i in range(1, pages + 1)], "links": []}
	return {"index": None, "links": seo.sitemap_entries(page or 1)}
