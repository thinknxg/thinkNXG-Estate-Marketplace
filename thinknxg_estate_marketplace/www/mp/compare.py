import frappe
from frappe import _
from frappe.utils import cstr

from thinknxg_estate_marketplace.api.public import compare
from thinknxg_estate_marketplace.services import seo
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1


def get_context(context):
	site_context(context)
	context.rows = compare(cstr(frappe.form_dict.get("l")))
	seo.apply(context, _("Compare properties"), noindex=True)
	return context
