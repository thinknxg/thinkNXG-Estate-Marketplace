"""Razorpay Standard Checkout through Razorpay's REST API.

start   -> POST /v1/orders, return the options for checkout.js (key id, order id, amount)
confirm -> verify razorpay_signature = HMAC_SHA256(key secret, "order_id|payment_id"), then fetch the
           payment and require status "captured" (or "authorized" when auto-capture is pending)
webhook -> verify X-Razorpay-Signature = HMAC_SHA256(webhook secret, raw body); handle payment.captured,
           order.paid and payment.failed
"""

import hashlib
import hmac
import json

import frappe
from frappe import _
from frappe.utils import cstr

API = "https://api.razorpay.com/v1"


def _auth(gateway):
	secret = gateway.get_password("secret_key", raise_exception=False)
	if not (gateway.publishable_key and secret):
		frappe.throw(_("Razorpay key ID and secret are not configured."))
	return gateway.publishable_key, secret


def _request(gateway, method, path, payload=None):
	import requests
	r = requests.request(method, f"{API}{path}", json=payload, auth=_auth(gateway), timeout=30)
	if r.status_code >= 400:
		frappe.log_error(title="Razorpay API error", message=cstr(r.text)[:2000])
		frappe.throw(_("The payment provider refused the request. Please try again or use another method."))
	return r.json()


def start(gateway, order, payment, return_url, cancel_url):
	from thinknxg_estate_marketplace.services.payments import minor_units
	amount = minor_units(order.grand_total, order.currency)
	rp_order = _request(gateway, "POST", "/orders", {"amount": amount, "currency": order.currency.upper(),
	                                                 "receipt": order.name, "notes": {"payment": payment.name}})
	payment.db_set("gateway_order_id", rp_order["id"])
	name = frappe.db.get_single_value("Marketplace Settings", "marketplace_name")
	return {"razorpay": {"key": gateway.publishable_key, "order_id": rp_order["id"], "amount": amount,
	                     "currency": order.currency.upper(), "name": name, "description": order.name,
	                     "callback_payment": payment.name}}


def signature_ok(secret, order_id, payment_id, signature):
	expected = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
	return hmac.compare_digest(expected, cstr(signature))


def confirm(gateway, payment, params):
	_key, secret = _auth(gateway)
	payment_id = cstr(params.get("razorpay_payment_id"))
	if not signature_ok(secret, payment.gateway_order_id, payment_id, params.get("razorpay_signature")):
		return "Failed", None, {"reason": "signature mismatch"}
	rp = _request(gateway, "GET", f"/payments/{payment_id}")
	if rp.get("order_id") != payment.gateway_order_id:
		return "Failed", None, {"reason": "payment belongs to another order"}
	if rp.get("status") in ("captured", "authorized"):
		return "Succeeded", payment_id, {"status": rp.get("status"), "method": rp.get("method")}
	return "Failed", payment_id, {"reason": rp.get("error_description") or rp.get("status")}


def webhook(gateway, request):
	body = request.get_data()
	secret = gateway.get_password("webhook_secret", raise_exception=False)
	expected = hmac.new(cstr(secret).encode(), body, hashlib.sha256).hexdigest() if secret else ""
	if not secret or not hmac.compare_digest(expected, cstr(request.headers.get("X-Razorpay-Signature"))):
		raise frappe.AuthenticationError("Invalid Razorpay signature")
	event = json.loads(body)
	kind = event.get("event")
	entity = ((event.get("payload") or {}).get("payment") or {}).get("entity") or {}
	status = {"payment.captured": "Succeeded", "order.paid": "Succeeded", "payment.failed": "Failed"}.get(kind)
	if not status:
		return []
	event_id = request.headers.get("X-Razorpay-Event-Id") or f"{kind}:{entity.get('id')}"
	return [(entity.get("order_id"), status, entity.get("id"), event_id)]
