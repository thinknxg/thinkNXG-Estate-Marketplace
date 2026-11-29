"""Connector endpoints: the signed webhook the marketplace calls, and desk actions."""

import json
import time

import frappe
from frappe import _
from frappe.utils import cint, cstr, now_datetime

from thinknxg_estate_connector import client, leads, publisher, signing

DESK_ROLES = {"System Manager", "RE Manager", "Property Manager", "Leasing Manager", "RE Sales Manager"}


def _require_desk():
	if not DESK_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def receive():
	"""Webhook from the marketplace (lead.created, listing.status_changed). HMAC verified, idempotent."""
	req = frappe.request
	s = client.settings()
	secret = s.get_password("webhook_secret", raise_exception=False)
	headers = req.headers
	body = req.get_data()
	if not (cint(s.enabled) and secret and cstr(headers.get("X-TNXG-Key")) == cstr(s.installation_id)
	        and signing.verify(secret, headers.get("X-TNXG-Signature"), req.method, req.path,
	                           headers.get("X-TNXG-Timestamp"), cstr(headers.get("X-TNXG-Nonce")), body)):
		frappe.local.response.http_status_code = 401
		return {"ok": False}
	nonce = cstr(headers.get("X-TNXG-Nonce"))[:140]
	started = time.monotonic()
	frappe.set_user("Administrator")
	data = json.loads(body or b"{}")
	previous = frappe.db.get_value("Marketplace Connector Log", {"nonce": "in:" + nonce}, "response")
	if previous:
		return json.loads(previous)
	if data.get("event") == "lead.created":
		result = leads.intake(data)
	elif data.get("event") == "listing.status_changed":
		key = {"unit": data.get("source_name")} if data.get("source_doctype") == "Unit" else \
			{"property": data.get("source_name"), "publish": "Property"}
		pub = frappe.db.get_value("Marketplace Publication", key)
		if pub:
			status = {"Published": "Published", "Pending Review": "Pending Review"}.get(data.get("status"),
			                                                                             "Not Published")
			frappe.db.set_value("Marketplace Publication", pub, {"marketplace_status": data.get("status"),
			                                                     "status": status,
			                                                     "moderation_notes": data.get("notes"),
			                                                     "expires_on": data.get("expires_on") or None})
		result = {"publication": pub}
	else:
		result = {"ignored": data.get("event")}
	frappe.get_doc({"doctype": "Marketplace Connector Log", "direction": "Inbound", "operation": cstr(data.get("event")),
	                "status": "Success", "http_status": 200, "nonce": "in:" + nonce,
	                "duration_ms": int((time.monotonic() - started) * 1000),
	                "response": json.dumps(result, default=str)}).insert(ignore_permissions=True)
	if not frappe.flags.in_test:
		frappe.db.commit()
	return result


@frappe.whitelist(methods=["POST"])
def test_connection():
	_require_desk()
	s = client.settings()
	webhook = frappe.utils.get_url("/api/method/thinknxg_estate_connector.api.receive")
	res = client.call("handshake", {"webhook_url": webhook, "lead_delivery": s.lead_delivery or "Push and Pull"})
	s.db_set({"connection_status": _("Connected to {0}").format(res.get("account_name")),
	          "last_handshake_on": now_datetime(), "plan": (res.get("entitlements") or {}).get("plan_name"),
	          "entitlements": json.dumps(res.get("entitlements"), indent=1),
	          "installation_id": res.get("installation_id") or s.installation_id})
	return res


@frappe.whitelist(methods=["POST"])
def publish(doctype, name, transaction_type=None):
	_require_desk()
	pub = publisher.get_or_create(doctype, name, transaction_type)
	pub.db_set({"status": "Queued", "auto_sync": 1})
	result = publisher.sync(pub.name)
	return {"publication": pub.name, **(result or {})}


@frappe.whitelist(methods=["POST"])
def bulk_publish(doctype, names, transaction_type=None):
	_require_desk()
	names = frappe.parse_json(names) if isinstance(names, str) else names
	return publisher.bulk(names[:500], doctype, transaction_type)


@frappe.whitelist(methods=["POST"])
def unpublish(publication, reason="Withdrawn"):
	_require_desk()
	return publisher.unpublish(publication, reason)


@frappe.whitelist(methods=["POST"])
def feature(publication, package):
	_require_desk()
	return publisher.feature(publication, package)


@frappe.whitelist()
def publication_for(doctype, name):
	_require_desk()
	key = {"publish": "Unit", "unit": name} if doctype == "Unit" else {"publish": "Property", "property": name}
	pub = frappe.db.get_value("Marketplace Publication", key,
	                          ["name", "status", "marketplace_url", "marketplace_status", "featured_level",
	                           "last_error", "expires_on"], as_dict=True)
	ent = frappe.db.get_single_value("Marketplace Connector Settings", "entitlements")
	return {"publication": pub, "enabled": cint(frappe.db.get_single_value("Marketplace Connector Settings", "enabled")),
	        "entitlements": json.loads(ent) if ent else None}
