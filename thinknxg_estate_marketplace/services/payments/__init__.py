"""Payment gateway adapters.

Each provider module exposes:

    start(gateway, order, payment, return_url, cancel_url) -> dict
        what the browser needs: {"redirect": url} or {"razorpay": {...checkout options}} or
        {"instructions": html} for manual payments
    confirm(gateway, payment, params) -> (status, gateway_payment_id, detail)
        verify a return / client callback with the provider (never trust the redirect alone)
    webhook(gateway, request) -> list[(gateway_order_id, status, gateway_payment_id, event_id)]
        verify the provider signature and translate the event

Add a provider by writing a module with those three functions and listing it in PROVIDERS.
Credentials live in Marketplace Payment Gateway (Password fields, encrypted at rest).
"""

import json

import frappe
from frappe import _
from frappe.utils import cstr, now_datetime

from thinknxg_estate_marketplace.services import orders

PROVIDERS = {
	"Manual": "thinknxg_estate_marketplace.services.payments.manual",
	"Stripe": "thinknxg_estate_marketplace.services.payments.stripe",
	"Razorpay": "thinknxg_estate_marketplace.services.payments.razorpay",
}

ZERO_DECIMAL = {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND", "VUV", "XAF",
                "XOF", "XPF"}
THREE_DECIMAL = {"BHD", "JOD", "KWD", "OMR", "TND"}


def minor_units(amount, currency):
	"""Integer amount in the currency's smallest unit, rounded half up.

	Three-decimal currencies (OMR, KWD, BHD, JOD, TND) are rounded to two decimals first, because
	Stripe requires their minor-unit amounts to end in 0."""
	from decimal import ROUND_HALF_UP, Decimal

	cur = cstr(currency).upper()
	value = Decimal(str(amount))
	if cur in ZERO_DECIMAL:
		return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
	cents = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
	return int(cents * (1000 if cur in THREE_DECIMAL else 100))


def provider(gateway_doc):
	return frappe.get_module(PROVIDERS[gateway_doc.provider])


def available_gateways(currency, country=None):
	out = []
	for g in frappe.get_all("Marketplace Payment Gateway", filters={"is_enabled": 1},
	                        fields=["name", "provider", "supported_currencies", "countries", "is_test_mode"],
	                        order_by="sort_order asc"):
		currencies = {c.strip().upper() for c in cstr(g.supported_currencies).splitlines() if c.strip()}
		countries = {c.strip() for c in cstr(g.countries).splitlines() if c.strip()}
		if currencies and cstr(currency).upper() not in currencies:
			continue
		if countries and country not in countries:
			continue
		out.append({"name": g.name, "provider": g.provider, "test_mode": g.is_test_mode})
	return out


def start_payment(order_name, gateway_name, return_url, cancel_url):
	order = frappe.get_doc("Marketplace Order", order_name)
	if order.status not in ("Pending Payment", "Failed"):
		frappe.throw(_("Order {0} is {1}.").format(order.name, order.status))
	gateway = frappe.get_doc("Marketplace Payment Gateway", gateway_name)
	if not gateway.is_enabled:
		frappe.throw(_("This payment method is not available."))
	allowed = [g["name"] for g in available_gateways(order.currency, order.country)]
	if gateway.name not in allowed:
		frappe.throw(_("This payment method does not accept {0}.").format(order.currency))
	payment = frappe.get_doc({
		"doctype": "Marketplace Payment", "order": order.name, "account": order.account, "gateway": gateway.name,
		"provider": gateway.provider, "amount": order.grand_total, "currency": order.currency, "status": "Initiated",
	})
	payment.insert(ignore_permissions=True)
	order.db_set({"gateway": gateway.name, "payment": payment.name, "status": "Pending Payment"})
	result = provider(gateway).start(gateway, order, payment, return_url, cancel_url)
	payment.reload()
	return {"payment": payment.name, "order": order.name, **result}


def confirm(payment_name, params):
	payment = frappe.get_doc("Marketplace Payment", payment_name)
	if payment.status == "Succeeded":
		return {"status": "Succeeded", "order": payment.order}
	gateway = frappe.get_doc("Marketplace Payment Gateway", payment.gateway)
	status, gateway_payment_id, detail = provider(gateway).confirm(gateway, payment, params or {})
	apply(payment, status, gateway_payment_id, detail, via="return")
	return {"status": status, "order": payment.order}


def apply(payment, status, gateway_payment_id=None, detail=None, via=None, event_id=None):
	"""Single place where a provider result changes a payment and its order."""
	if payment.status == "Succeeded":
		return
	updates = {"status": status, "gateway_response": json.dumps(_safe(detail), default=str)[:60000]}
	if gateway_payment_id:
		updates["gateway_payment_id"] = gateway_payment_id
	if event_id:
		updates["webhook_event_id"] = event_id
	if status == "Succeeded":
		updates.update(verified=1, verified_on=now_datetime(), verified_via=via)
	elif status == "Failed":
		updates["failure_reason"] = cstr((detail or {}).get("reason") if isinstance(detail, dict) else detail)[:500]
	payment.db_set(updates)
	if status == "Succeeded":
		orders.mark_paid(payment.order, payment=payment.name, via=f"{payment.provider} ({via})")
	elif status == "Failed":
		orders.mark_failed(payment.order, updates.get("failure_reason"))


def _safe(detail):
	"""Drop anything that looks like card or secret data before storing a provider response."""
	if not isinstance(detail, dict):
		return detail
	blocked = {"card", "payment_method_details", "client_secret", "source", "customer_details", "bank_account",
	           "vpa", "email", "contact"}
	return {k: (_safe(v) if isinstance(v, dict) else v) for k, v in detail.items() if k not in blocked}
