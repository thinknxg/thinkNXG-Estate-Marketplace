import frappe
from frappe import _

from thinknxg_estate_marketplace.services import seo
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1


def get_context(context):
	site_context(context)
	if frappe.session.user != "Guest":
		frappe.local.flags.redirect_location = "/portal"
		raise frappe.Redirect
	context.countries = frappe.get_all("Marketplace Location", filters={"location_type": "Country"},
	                                   fields=["country", "location_name"], order_by="location_name asc")
	context.preset = frappe.form_dict.get("type") or ""
	context.plan = frappe.form_dict.get("plan") or ""
	seo.apply(context, _("Create your account"), noindex=True)
	return context
