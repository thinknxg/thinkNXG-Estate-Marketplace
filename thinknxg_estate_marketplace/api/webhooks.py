"""Payment provider webhooks.

    POST /api/method/thinknxg_estate_marketplace.api.webhooks.payment?gateway=<Marketplace Payment Gateway>

The provider signature is verified by the gateway adapter before anything changes. Events are
de-duplicated on the provider event id (unique on Marketplace Payment.webhook_event_id) and order
fulfilment is idempotent, so replays and out-of-order deliveries are harmless.
"""

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe.utils import cstr

from thinknxg_estate_marketplace.services import payments


@frappe.whitelist(allow_guest=True, methods=["POST"])
def payment(gateway=None):
	gateway = cstr(gateway or frappe.form_dict.get("gateway"))
	doc = frappe.db.exists("Marketplace Payment Gateway", {"name": gateway, "is_enabled": 1})
	if not doc:
		frappe.local.response.http_status_code = 404
		return {"ok": False}
	gw = frappe.get_doc("Marketplace Payment Gateway", gateway)
	try:
		events = payments.provider(gw).webhook(gw, frappe.request)
	except frappe.AuthenticationError:
		frappe.local.response.http_status_code = 401
		return {"ok": False}
	frappe.set_user("Administrator")
	handled = 0
	for gateway_order_id, status, gateway_payment_id, event_id in events:
		if event_id and frappe.db.exists("Marketplace Payment", {"webhook_event_id": event_id}):
			continue
		name = frappe.db.get_value("Marketplace Payment", {"gateway_order_id": gateway_order_id, "gateway": gw.name})
		if not name:
			continue
		pay = frappe.get_doc("Marketplace Payment", name)
		payments.apply(pay, status, gateway_payment_id, {"event": event_id}, via="webhook", event_id=event_id)
		handled += 1
	db_commit()
	return {"ok": True, "handled": handled}
