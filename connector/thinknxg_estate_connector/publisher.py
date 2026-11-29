"""Publishing Units and Properties to the marketplace, and keeping them in sync."""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import cint, cstr, now_datetime

from thinknxg_estate_connector import client, payload

ACTIVE = ("Queued", "Published", "Pending Review", "Not Published", "Failed")


def get_or_create(doctype, name, transaction_type=None):
	if doctype not in ("Unit", "Property"):
		frappe.throw(_("Only Units and Properties can be published."))
	if doctype == "Unit":
		prop = frappe.db.get_value("Unit", name, "property")
		existing = frappe.db.get_value("Marketplace Publication", {"publish": "Unit", "unit": name})
	else:
		prop = name
		existing = frappe.db.get_value("Marketplace Publication", {"publish": "Property", "property": name})
	if existing:
		pub = frappe.get_doc("Marketplace Publication", existing)
		if transaction_type and pub.transaction_type != transaction_type:
			pub.transaction_type = transaction_type
			pub.save(ignore_permissions=True)
		return pub
	s = client.settings()
	pub = frappe.get_doc({
		"doctype": "Marketplace Publication", "publish": doctype, "unit": name if doctype == "Unit" else None,
		"property": prop, "transaction_type": transaction_type or s.default_transaction_type or "Rent",
		"auto_sync": 1, "status": "Draft",
	})
	pub.insert(ignore_permissions=True)
	return pub


def payload_hash(data):
	return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def sync(publication):
	pub = frappe.get_doc("Marketplace Publication", publication) if isinstance(publication, str) else publication
	s = client.settings()
	if not cint(s.enabled):
		frappe.throw(_("Enable the marketplace connector first."))
	data = payload.build(pub, s)
	digest = payload_hash(data)
	updates = {"title": data["title"], "last_synced_on": now_datetime()}
	try:
		# the nonce ties the request to its content: retries of the same content are idempotent
		result = client.call("upsert_listing", data, nonce=f"{pub.name}:{digest[:24]}", publication=pub.name)
	except client.HubError as e:
		updates.update(status="Failed", last_error=cstr(e)[:1000], sync_attempts=cint(pub.sync_attempts) + 1)
		pub.db_set(updates)
		return {"ok": False, "error": cstr(e), "code": e.code}
	status = {"Published": "Published", "Pending Review": "Pending Review", "Draft": "Not Published",
	          "Rejected": "Not Published", "Unpublished": "Unpublished", "Archived": "Unpublished",
	          "Expired": "Not Published", "Suspended": "Not Published"}.get(result.get("status"), "Not Published")
	if result.get("listing") is None:
		status = "Not Published"
	updates.update(status=status, marketplace_listing=result.get("listing"), marketplace_url=result.get("url"),
	               marketplace_status=result.get("status"), featured_level=cint(result.get("featured_level")),
	               expires_on=result.get("expires_on"), last_payload_hash=digest, sync_attempts=0,
	               last_error=result.get("error"), moderation_notes=result.get("moderation_notes"),
	               warnings="\n".join(result.get("warnings") or []) or None)
	pub.db_set(updates)
	return result


def unpublish(publication, reason="Withdrawn"):
	pub = frappe.get_doc("Marketplace Publication", publication)
	src = {"doctype": pub.publish, "name": pub.unit if pub.publish == "Unit" else pub.property}
	result = client.call("unpublish", {"source": src, "reason": reason}, publication=pub.name)
	pub.db_set({"status": "Unpublished", "marketplace_status": result.get("status"), "auto_sync": 0})
	return result


def feature(publication, package):
	pub = frappe.get_doc("Marketplace Publication", publication)
	src = {"doctype": pub.publish, "name": pub.unit if pub.publish == "Unit" else pub.property}
	result = client.call("feature_listing", {"source": src, "package": package}, publication=pub.name)
	pub.db_set({"featured_level": cint(result.get("featured_level"))})
	return result


def bulk(names, doctype="Unit", transaction_type=None):
	"""Publish many records in one signed bulk request (needs a plan with bulk publishing)."""
	pubs = [get_or_create(doctype, n, transaction_type) for n in names]
	s = client.settings()
	items = [payload.build(p, s) for p in pubs]
	out = []
	for start in range(0, len(items), 100):
		res = client.call("bulk_upsert", {"items": items[start:start + 100]})
		for pub, r in zip(pubs[start:start + 100], res.get("results") or []):
			if r.get("ok") or r.get("listing"):
				pub.db_set({"status": "Published" if r.get("status") == "Published" else (
					"Pending Review" if r.get("status") == "Pending Review" else "Not Published"),
					"marketplace_listing": r.get("listing"), "marketplace_url": r.get("url"),
					"marketplace_status": r.get("status"), "last_synced_on": now_datetime(),
					"last_error": r.get("error")})
			else:
				pub.db_set({"status": "Failed", "last_error": cstr(r.get("error"))[:1000]})
			out.append({"publication": pub.name, **r})
	return out


def on_source_update(doc, method=None):
	"""Unit / Property saved: re-sync its publications in the background."""
	if not cint(frappe.db.get_single_value("Marketplace Connector Settings", "enabled")) or \
			not cint(frappe.db.get_single_value("Marketplace Connector Settings", "auto_sync")):
		return
	filters = {"unit": doc.name} if doc.doctype == "Unit" else {"property": doc.name}
	for name in frappe.get_all("Marketplace Publication", filters={**filters, "auto_sync": 1,
	                                                               "status": ["in", ACTIVE]}, pluck="name"):
		frappe.enqueue("thinknxg_estate_connector.publisher.sync", queue="short", publication=name,
		               job_id=f"mp_pub_{name}", deduplicate=True, enqueue_after_commit=True)


def retry_failed():
	for name in frappe.get_all("Marketplace Publication", filters={"status": "Failed", "sync_attempts": ["<", 10],
	                                                               "auto_sync": 1}, pluck="name", limit=200):
		sync(name)
		frappe.db.commit()


def refresh_statuses():
	if not cint(frappe.db.get_single_value("Marketplace Connector Settings", "enabled")):
		return
	try:
		res = client.call("listing_status", {"sources": []})
	except client.HubError:
		return
	for row in res.get("listings") or []:
		filters = {"unit": row["source_name"]} if row["source_doctype"] == "Unit" else \
			{"property": row["source_name"], "publish": "Property"}
		pub = frappe.db.get_value("Marketplace Publication", filters)
		if pub:
			frappe.db.set_value("Marketplace Publication", pub, {"marketplace_status": row["status"],
			                                                     "featured_level": cint(row.get("featured_level")),
			                                                     "expires_on": row.get("expires_on")})
	frappe.db.commit()
