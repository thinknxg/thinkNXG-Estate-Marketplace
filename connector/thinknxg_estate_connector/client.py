"""Signed HTTP client for the marketplace API (v1)."""

import json
import time
import uuid

import frappe
from frappe import _
from frappe.utils import cstr

from thinknxg_estate_connector import __version__, signing

BASE = "/api/method/thinknxg_estate_marketplace.api.v1.erp."
TIMEOUT = 30


class HubError(Exception):
	def __init__(self, status, code, message, body=None):
		super().__init__(message)
		self.status, self.code, self.body = status, code, body or {}


def settings():
	return frappe.get_single("Marketplace Connector Settings")


def call(endpoint, body=None, nonce=None, publication=None):
	"""POST a signed request; returns the `message` of the response or raises HubError."""
	import requests

	s = settings()
	if not (s.hub_url and s.api_key):
		raise HubError(0, "not_configured", _("Enter the marketplace address and API keys first."))
	secret = s.get_password("api_secret", raise_exception=False)
	if not secret:
		raise HubError(0, "not_configured", _("The API secret is missing."))
	url = s.hub_url.rstrip("/") + BASE + endpoint
	data = json.dumps(body or {}, default=str).encode()
	nonce = nonce or str(uuid.uuid4())
	headers = signing.signed_headers(s.api_key, secret, "POST", url, data, nonce=nonce)
	headers["X-TNXG-Connector-Version"] = __version__
	started = time.monotonic()
	try:
		r = requests.post(url, data=data, headers=headers, timeout=TIMEOUT)
		status = r.status_code
		try:
			payload = r.json()
		except ValueError:
			payload = {"error": {"code": "bad_response", "message": cstr(r.text)[:500]}}
	except requests.RequestException as e:
		_log(endpoint, "Failed", 0, publication, nonce, started, cstr(e))
		raise HubError(0, "network", _("Could not reach the marketplace: {0}").format(cstr(e)[:200])) from e
	ok = 200 <= status < 300
	err = payload.get("error") or {}
	message = payload.get("message")
	if status == 402 and isinstance(message, dict):
		# quota exceeded on upsert still returns the listing result
		_log(endpoint, "Rejected", status, publication, nonce, started, message.get("error"), payload)
		return message
	_log(endpoint, "Success" if ok else "Failed", status, publication, nonce, started,
	     None if ok else err.get("message"), payload)
	if not ok:
		raise HubError(status, err.get("code") or "error", err.get("message") or _("Marketplace error {0}").format(status),
		               payload)
	return message


def _log(endpoint, status, http_status, publication, nonce, started, message=None, response=None):
	try:
		frappe.get_doc({
			"doctype": "Marketplace Connector Log", "direction": "Outbound", "operation": endpoint, "status": status,
			"http_status": http_status, "publication": publication, "nonce": nonce,
			"duration_ms": int((time.monotonic() - started) * 1000), "message": cstr(message)[:2000] if message else None,
			"response": json.dumps(response, default=str)[:60000] if response is not None else None,
		}).insert(ignore_permissions=True)
	except Exception:
		pass
