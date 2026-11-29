"""Stripe Checkout (hosted payment page) through Stripe's REST API.

start   -> POST /v1/checkout/sessions, redirect the buyer to session.url
confirm -> GET  /v1/checkout/sessions/{id}; paid only when payment_status == "paid"
webhook -> verify Stripe-Signature (t=..., v1=HMAC_SHA256(webhook secret, "t.payload")), handle
           checkout.session.completed / async_payment_succeeded / async_payment_failed / expired
"""

import hashlib
import hmac
import json
import time

import frappe
from frappe import _
from frappe.utils import cstr

API = "https://api.stripe.com/v1"
TOLERANCE = 300


def _secret(gateway):
	key = gateway.get_password("secret_key", raise_exception=False)
	if not key:
		frappe.throw(_("Stripe secret key is not configured."))
	return key


def _request(gateway, method, path, data=None):
	import requests
	r = requests.request(method, f"{API}{path}", data=data, auth=(_secret(gateway), ""), timeout=30)
	if r.status_code >= 400:
		frappe.log_error(title="Stripe API error", message=cstr(r.text)[:2000])
		frappe.throw(_("The payment provider refused the request. Please try again or use another method."))
	return r.json()


def session_params(order, payment, return_url, cancel_url):
	from thinknxg_estate_marketplace.services.payments import minor_units
	sep = "&" if "?" in return_url else "?"
	return {
		"mode": "payment",
		"success_url": f"{return_url}{sep}payment={payment.name}&session_id={{CHECKOUT_SESSION_ID}}",
		"cancel_url": cancel_url,
		"client_reference_id": order.name,
		"metadata[order]": order.name, "metadata[payment]": payment.name,
		"line_items[0][quantity]": 1,
		"line_items[0][price_data][currency]": order.currency.lower(),
		"line_items[0][price_data][unit_amount]": minor_units(order.grand_total, order.currency),
		"line_items[0][price_data][product_data][name]": _("Marketplace order {0}").format(order.name),
	}


def start(gateway, order, payment, return_url, cancel_url):
	session = _request(gateway, "POST", "/checkout/sessions", session_params(order, payment, return_url, cancel_url))
	payment.db_set({"gateway_order_id": session["id"], "checkout_url": session.get("url")})
	return {"redirect": session.get("url")}


def confirm(gateway, payment, params):
	session = _request(gateway, "GET", f"/checkout/sessions/{payment.gateway_order_id}")
	if session.get("payment_status") == "paid":
		return "Succeeded", cstr(session.get("payment_intent")), session
	if session.get("status") == "expired":
		return "Failed", None, {"reason": "checkout expired"}
	return "Initiated", None, session


def verify_signature(payload, header, secret, now=None):
	parts = {}
	for item in cstr(header).split(","):
		k, _sep, v = item.strip().partition("=")
		parts.setdefault(k, []).append(v)
	try:
		ts = int(parts.get("t", ["0"])[0])
	except ValueError:
		return False
	if abs(int(now or time.time()) - ts) > TOLERANCE:
		return False
	signed = f"{ts}.".encode() + (payload if isinstance(payload, bytes) else payload.encode())
	expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
	return any(hmac.compare_digest(expected, sig) for sig in parts.get("v1", []))


def webhook(gateway, request):
	payload = request.get_data()
	secret = gateway.get_password("webhook_secret", raise_exception=False)
	if not secret or not verify_signature(payload, request.headers.get("Stripe-Signature"), secret):
		raise frappe.AuthenticationError("Invalid Stripe signature")
	event = json.loads(payload)
	obj = (event.get("data") or {}).get("object") or {}
	kind = event.get("type")
	status = {
		"checkout.session.completed": "Succeeded" if obj.get("payment_status") == "paid" else None,
		"checkout.session.async_payment_succeeded": "Succeeded",
		"checkout.session.async_payment_failed": "Failed",
		"checkout.session.expired": "Failed",
	}.get(kind)
	if not status:
		return []
	return [(obj.get("id"), status, cstr(obj.get("payment_intent")), event.get("id"))]
