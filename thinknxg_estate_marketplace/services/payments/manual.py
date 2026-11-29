"""Manual payment (bank transfer, cheque, cash). The buyer sees the gateway's instructions and the
order reference; Marketplace Finance confirms receipt from the order form ("Confirm Payment")."""

import frappe
from frappe import _


def start(gateway, order, payment, return_url, cancel_url):
	payment.db_set("gateway_order_id", order.name)
	return {"instructions": gateway.instructions or _("Please transfer the amount and quote reference {0}.").format(
		order.name), "reference": order.name}


def confirm(gateway, payment, params):
	# the buyer cannot confirm a manual payment; finance does it in the desk
	return payment.status, None, {"reason": "awaiting confirmation by marketplace finance"}


def webhook(gateway, request):
	frappe.throw(_("Manual payments have no webhook."))
