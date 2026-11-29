"""Signed webhooks from the marketplace to thinkNXG Estate ERP installations.

A delivery row is written in the same transaction as the event (outbox pattern), then a
scheduled job (every 2 minutes, plus an immediate attempt after commit) POSTs it with an HMAC
signature. Failures retry with backoff; after the last attempt the row is marked Dead and the
lead stays available through the pull API. The receiver de-duplicates on `delivery_uid` and the
lead UID, so a retry after a timeout never creates a second CRM lead.
"""

import json
import uuid

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe.utils import add_to_date, cint, cstr, now_datetime

from thinknxg_estate_marketplace.utils import signing

BACKOFF_MINUTES = [1, 2, 5, 15, 30, 60, 180, 360, 720, 1440]


def lead_payload(lead):
	listing = frappe.db.get_value("Marketplace Property Listing", lead.listing,
	                              ["name", "title", "route", "source_doctype", "source_name", "price", "currency"],
	                              as_dict=True) if lead.listing else {}
	return {
		"event": "lead.created", "lead_uid": lead.lead_uid, "marketplace_lead": lead.name,
		"lead_type": lead.lead_type, "status": lead.status, "created": str(lead.creation),
		"contact": {"full_name": lead.full_name, "email": lead.email, "phone": lead.phone},
		"message": lead.message, "preferred_date": str(lead.preferred_date) if lead.preferred_date else None,
		"preferred_time": lead.preferred_time,
		"listing": {"marketplace_listing": listing.get("name"), "title": listing.get("title"),
		            "url": frappe.utils.get_url(f"/listing/{listing.get('route')}") if listing else None,
		            "source_doctype": listing.get("source_doctype"), "source_name": listing.get("source_name"),
		            "price": listing.get("price"), "currency": listing.get("currency")},
		"utm": {"source": lead.utm_source, "medium": lead.utm_medium, "campaign": lead.utm_campaign},
	}


def queue_lead(lead):
	inst = frappe.db.get_value("Marketplace ERP Installation", lead.erp_installation,
	                           ["name", "status", "lead_delivery", "webhook_url"], as_dict=True)
	if not inst or inst.status != "Active" or inst.lead_delivery == "Pull" or not inst.webhook_url:
		return None
	return _queue(inst.name, "lead.created", "Marketplace Lead", lead.name, lead_payload(lead))


def queue_listing_status(listing, old_status):
	inst = frappe.db.get_value("Marketplace ERP Installation", listing.erp_installation,
	                           ["name", "status", "webhook_url"], as_dict=True)
	if not inst or inst.status != "Active" or not inst.webhook_url:
		return None
	payload = {"event": "listing.status_changed", "marketplace_listing": listing.name, "status": listing.status,
	           "previous_status": old_status, "is_public": listing.is_public, "notes": listing.moderation_notes,
	           "source_doctype": listing.source_doctype, "source_name": listing.source_name,
	           "url": frappe.utils.get_url(f"/listing/{listing.route}"), "expires_on": str(listing.expires_on or "")}
	return _queue(inst.name, "listing.status_changed", listing.doctype, listing.name, payload)


def _queue(installation, event, ref_doctype, ref_name, payload):
	uid = str(uuid.uuid4())
	payload["delivery_uid"] = uid
	doc = frappe.get_doc({
		"doctype": "Marketplace Webhook Delivery", "installation": installation, "event": event,
		"delivery_uid": uid, "reference_doctype": ref_doctype, "reference_name": ref_name,
		"payload": json.dumps(payload, default=str), "status": "Pending", "attempts": 0,
		"next_attempt_on": now_datetime(),
	})
	doc.insert(ignore_permissions=True)
	if not frappe.flags.in_test:
		frappe.enqueue(deliver, queue="short", delivery=doc.name, enqueue_after_commit=True)
	return doc.name


def process_due_deliveries(limit=200):
	names = frappe.get_all("Marketplace Webhook Delivery",
	                       filters={"status": ["in", ("Pending", "Failed")], "next_attempt_on": ["<=", now_datetime()]},
	                       pluck="name", order_by="next_attempt_on asc", limit=limit)
	for name in names:
		deliver(name)
	return len(names)


def deliver(delivery):
	import requests

	doc = frappe.get_doc("Marketplace Webhook Delivery", delivery)
	if doc.status in ("Delivered", "Dead"):
		return doc.status
	inst = frappe.get_doc("Marketplace ERP Installation", doc.installation)
	if inst.status != "Active" or not inst.webhook_url:
		doc.db_set({"status": "Failed", "last_error": "Installation not active or no webhook URL",
		            "next_attempt_on": add_to_date(now_datetime(), hours=6)})
		return doc.status
	settings = frappe.get_cached_doc("Marketplace Settings")
	secret = inst.get_password("webhook_secret")
	body = doc.payload.encode()
	headers = signing.signed_headers(inst.installation_id, secret, "POST", inst.webhook_url, body, nonce=doc.delivery_uid)
	headers["X-TNXG-Event"] = doc.event
	attempts = cint(doc.attempts) + 1
	try:
		r = requests.post(inst.webhook_url, data=body, headers=headers, timeout=cint(settings.webhook_timeout) or 15)
		code = r.status_code
		ok = 200 <= code < 300
		error = None if ok else cstr(r.text)[:1000]
		response = r.json() if ok and r.headers.get("content-type", "").startswith("application/json") else {}
	except Exception as e:
		ok, code, error, response = False, 0, cstr(e)[:1000], {}
	if ok:
		doc.db_set({"status": "Delivered", "attempts": attempts, "delivered_on": now_datetime(),
		            "last_response_code": code, "last_error": None})
		_after_delivery(doc, response.get("message", response) if isinstance(response, dict) else {})
		from thinknxg_estate_marketplace.services import integrations
		integrations.record_health(inst.name, ok=True)
	else:
		max_attempts = cint(settings.webhook_max_attempts) or 8
		dead = attempts >= max_attempts
		delay = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
		doc.db_set({"status": "Dead" if dead else "Failed", "attempts": attempts, "last_response_code": code,
		            "last_error": error, "next_attempt_on": add_to_date(now_datetime(), minutes=delay)})
		if doc.reference_doctype == "Marketplace Lead" and dead:
			frappe.db.set_value("Marketplace Lead", doc.reference_name, "erp_sync_status", "Failed")
		from thinknxg_estate_marketplace.services import integrations
		integrations.record_health(inst.name, ok=False, error=error)
	db_commit()
	return "Delivered" if ok else ("Dead" if not ok and doc.status == "Dead" else "Failed")


def _after_delivery(doc, response):
	if doc.reference_doctype == "Marketplace Lead":
		ref = cstr((response or {}).get("erp_lead") or (response or {}).get("reference"))[:140] or None
		frappe.db.set_value("Marketplace Lead", doc.reference_name,
		                    {"erp_sync_status": "Synced", "erp_reference": ref, "erp_synced_on": now_datetime()},
		                    update_modified=False)


def retry(delivery):
	frappe.db.set_value("Marketplace Webhook Delivery", delivery,
	                    {"status": "Pending", "next_attempt_on": now_datetime()})
	return deliver(delivery)
