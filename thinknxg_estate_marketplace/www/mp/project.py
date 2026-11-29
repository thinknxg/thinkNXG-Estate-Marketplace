"""Project page: /project/<slug>"""

import frappe
from frappe.utils import cstr, get_url

from thinknxg_estate_marketplace.services import search, seo
from thinknxg_estate_marketplace.services.site import account_card, site_context
from thinknxg_estate_marketplace.www.mp.listing import embed_url

no_cache = 1


def get_context(context):
	site_context(context, active="projects")
	name = frappe.db.get_value("Marketplace Project", {"route": cstr(frappe.form_dict.get("slug")).lower(), "is_public": 1})
	if not name:
		raise frappe.DoesNotExistError
	doc = frappe.get_doc("Marketplace Project", name)
	context.doc = doc
	context.images = [i.medium or i.image for i in doc.images]
	context.videos = [u for u in (embed_url(l) for l in cstr(doc.video_urls).splitlines()) if u]
	acc = frappe.db.get_value("Marketplace Account", doc.account, ["account_name", "slug", "logo", "account_type",
	                                                               "verification_status"], as_dict=True)
	context.developer = account_card(acc)
	names = frappe.get_all("Marketplace Property Listing", filters={"project": doc.name, "is_public": 1}, pluck="name",
	                       limit=24)
	context.units = search.cards(names)
	context.description_html = frappe.utils.sanitize_html(doc.description or "")
	seo.apply(context, f"{doc.project_name} — {doc.location_label}", doc.meta_description or doc.description,
	          image=context.images[0] if context.images else None, canonical=f"/project/{doc.route}",
	          json_ld={"@context": "https://schema.org", "@type": "Residence", "name": doc.project_name,
	                   "url": get_url(f"/project/{doc.route}"), "address": doc.location_label})
	return context
