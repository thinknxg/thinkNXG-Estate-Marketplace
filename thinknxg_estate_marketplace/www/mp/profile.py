"""Public profiles: /agent/<slug>, /agency/<slug>, /developer/<slug>"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_url

from thinknxg_estate_marketplace.services import search, seo
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1


def get_context(context):
	kind = cstr(frappe.form_dict.get("kind"))
	slug = cstr(frappe.form_dict.get("slug")).lower()
	site_context(context, active="agents" if kind == "agent" else ("developers" if kind == "developer" else "agencies"))
	page = max(cint(frappe.form_dict.get("page")) or 1, 1)
	if kind == "agent":
		row = frappe.db.get_value("Marketplace Agent", {"slug": slug, "is_active": 1, "public_profile": 1},
		                          ["name", "full_name", "photo", "designation", "bio", "languages", "license_number",
		                           "years_experience", "specialties", "verification_status", "account"], as_dict=True)
		if not row or frappe.db.get_value("Marketplace Account", row.account, "status") != "Active":
			raise frappe.DoesNotExistError
		acc = frappe.db.get_value("Marketplace Account", row.account, ["account_name", "slug", "logo", "account_type",
		                                                               "public_profile"], as_dict=True)
		context.profile = {"title": row.full_name, "image": row.photo, "subtitle": row.designation,
		                   "about": row.bio, "verified": row.verification_status == "Verified",
		                   "facts": [(_("Languages"), row.languages), (_("Experience"), _("{0} years").format(
			                   row.years_experience) if row.years_experience else None),
		                             (_("Licence"), row.license_number), (_("Specialties"), row.specialties)],
		                   "agency": acc if acc.public_profile and acc.account_type != "ERP Customer" else None}
		params = {"agent": row.name, "page": page, "sort": "newest"}
		context.agent_name, context.account_name = row.name, None
		json_type = "RealEstateAgent"
	else:
		types = ("Developer",) if kind == "developer" else ("Agency", "Broker", "Individual")
		row = frappe.db.get_value("Marketplace Account", {"slug": slug, "status": "Active", "public_profile": 1,
		                                                  "account_type": ["in", types]},
		                          ["name", "account_name", "logo", "cover_image", "about", "account_type",
		                           "verification_status", "license_number", "website", "established_year", "address"],
		                          as_dict=True)
		if not row:
			raise frappe.DoesNotExistError
		context.profile = {"title": row.account_name, "image": row.logo, "cover": row.cover_image,
		                   "subtitle": _(row.account_type), "about": row.about,
		                   "verified": row.verification_status == "Verified",
		                   "facts": [(_("Licence"), row.license_number), (_("Established"), row.established_year),
		                             (_("Website"), row.website), (_("Office"), row.address)]}
		context.agents = frappe.get_all("Marketplace Agent", filters={"account": row.name, "is_active": 1,
		                                                              "public_profile": 1},
		                                fields=["full_name", "slug", "photo", "designation", "verification_status"],
		                                limit=24)
		context.projects = frappe.get_all("Marketplace Project", filters={"account": row.name, "is_public": 1},
		                                  fields=["project_name", "route", "cover_image", "location_label",
		                                          "project_status"], limit=12) if kind == "developer" else []
		params = {"account": row.name, "page": page, "sort": "newest"}
		context.account_name, context.agent_name = row.name, None
		json_type = "Organization" if kind == "developer" else "RealEstateAgent"
	context.profile["facts"] = [(k, v) for k, v in context.profile["facts"] if v]
	context.profile["about"] = frappe.utils.sanitize_html(context.profile.get("about") or "")
	context.result = search.search(params)
	context.kind = kind
	url = f"/{kind}/{slug}"
	context.url = url
	seo.apply(context, context.profile["title"], context.profile.get("about") or context.profile["title"],
	          image=context.profile.get("image"), canonical=url, noindex=page > 1,
	          json_ld={"@context": "https://schema.org", "@type": json_type, "name": context.profile["title"],
	                   "url": get_url(url), "image": get_url(context.profile["image"]) if context.profile.get("image") else None})
	return context
