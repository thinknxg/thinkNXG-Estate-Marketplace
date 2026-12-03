"""Signed-in portal for buyers, tenants and every kind of publisher: /portal/<section>."""

import frappe
from frappe import _
from frappe.utils import cstr

from thinknxg_estate_marketplace.services import seo
from thinknxg_estate_marketplace.services.accounts import memberships
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1


def get_context(context):
	site_context(context)
	if frappe.session.user == "Guest":
		path = "/portal/" + cstr(frappe.form_dict.get("section") or "")
		frappe.local.flags.redirect_location = "/login?redirect-to=" + frappe.utils.quote(path)
		raise frappe.Redirect
	context.section = cstr(frappe.form_dict.get("section") or "overview").strip("/") or "overview"
	context.memberships = memberships()
	context.portal_t = {
		"overview": _("Overview"), "saved": _("Saved properties"), "searches": _("Saved searches"),
		"history": _("Enquiries and viewings"), "recent": _("Recently viewed"), "listings": _("My listings"),
		"leads": _("Leads"), "viewings": _("Viewings"), "applications": _("Rental applications"),
		"analytics": _("Analytics"), "promote": _("Promote"), "billing": _("Plan and billing"),
		"team": _("Team"), "projects": _("Projects"), "verification": _("Verification"),
		"integrations": _("ERP integration"), "publicportal": _("My Public Portal"), "profile": _("Business profile"), "business": _("Start publishing"),
		"apply": _("Rental application"),
	}
	seo.apply(context, _("My account"), noindex=True)
	return context
