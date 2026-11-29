"""Return page after a hosted checkout. The payment is confirmed with the provider on the server."""

import frappe
from frappe import _
from frappe.utils import cstr

from thinknxg_estate_marketplace.services import payments, seo
from thinknxg_estate_marketplace.services.accounts import account_names
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1


def get_context(context):
	site_context(context)
	seo.apply(context, _("Payment"), noindex=True)
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/portal/billing"
		raise frappe.Redirect
	payment = cstr(frappe.form_dict.get("payment"))
	row = frappe.db.get_value("Marketplace Payment", payment, ["account", "order", "status"], as_dict=True)
	if not row or row.account not in account_names():
		raise frappe.DoesNotExistError
	params = {k: v for k, v in frappe.form_dict.items() if k.startswith(("razorpay_", "session_id"))}
	try:
		result = payments.confirm(payment, params)
		frappe.db.commit()
	except Exception:
		frappe.log_error(title="Marketplace: payment confirmation failed")
		result = {"status": "Initiated", "order": row.order}
	context.status = result["status"]
	context.order = result["order"]
	return context
