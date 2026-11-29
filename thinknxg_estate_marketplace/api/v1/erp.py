"""thinkNXG Estate ERP integration API, version 1.

Base path: /api/method/thinknxg_estate_marketplace.api.v1.erp.<endpoint>   (POST, JSON body)

Every call is signed (see utils/signing.py). Responses are JSON:

    {"message": {...}}                         on success
    {"error": {"code", "message"}}             with HTTP 400/401/402/403/404/409/422/429/500

Idempotency: send X-TNXG-Nonce. A repeated nonce returns the stored response of the first call
with "replayed": true, so a retry after a network timeout is always safe.
"""

import json
import time
from functools import wraps

import frappe
from frappe import _
from frappe.utils import cint, cstr

from thinknxg_estate_marketplace.services import entitlements, erp_sync, integrations, promotions

API_VERSION = "1"

ERROR_CODES = {
	integrations.AuthError: (401, "unauthorized"),
	frappe.AuthenticationError: (401, "unauthorized"),
	entitlements.QuotaExceeded: (402, "quota_exceeded"),
	entitlements.FeatureNotIncluded: (402, "plan_required"),
	frappe.PermissionError: (403, "forbidden"),
	frappe.DoesNotExistError: (404, "not_found"),
	integrations.RateLimited: (429, "rate_limited"),
	erp_sync.PayloadError: (422, "invalid_payload"),
	frappe.ValidationError: (422, "invalid"),
}


def _respond(status, body):
	"""Frappe already wraps a return value in {"message": ...}; other keys (error, api_version,
	replayed) are put on the response itself so clients read them at the top level."""
	frappe.local.response.http_status_code = status
	for key, value in body.items():
		if key != "message":
			frappe.local.response[key] = value
	return body.get("message")


def _error(exc):
	for cls, (status, code) in ERROR_CODES.items():
		if isinstance(exc, cls):
			message = cstr(exc) or code
			return status, {"error": {"code": code, "message": frappe.utils.strip_html(message)[:1000]}}
	frappe.log_error(title="Marketplace ERP API error")
	return 500, {"error": {"code": "server_error", "message": _("Unexpected error. It has been logged.")}}


def _body():
	raw = frappe.request.get_data() or b"{}"
	try:
		data = json.loads(raw)
	except ValueError as e:
		raise erp_sync.PayloadError(_("Body is not valid JSON.")) from e
	if not isinstance(data, dict):
		raise erp_sync.PayloadError(_("Body must be a JSON object."))
	return data


def signed(operation, publishing=False, idempotent=True):
	def decorator(fn):
		@wraps(fn)
		def wrapper(*args, **kwargs):
			started = time.monotonic()
			inst = None
			in_test = frappe.flags.in_test
			if in_test:
				frappe.db.savepoint("mp_erp_api")
			nonce = cstr(frappe.request.headers.get("X-TNXG-Nonce"))[:140] if frappe.request else ""
			try:
				if not frappe.request or frappe.request.method != "POST":
					raise frappe.ValidationError(_("Use POST."))
				inst = integrations.authenticate(operation, require_publishing=publishing)
				frappe.set_user("Administrator")  # signed system call; every service checks the installation's account
				if idempotent and nonce:
					previous = frappe.db.get_value("Marketplace Sync Log",
					                               {"idempotency_key": f"{inst.name}:{nonce}"},
					                               ["response", "http_status"], as_dict=True)
					if previous and previous.response:
						body = json.loads(previous.response)
						body["replayed"] = True
						return _respond(previous.http_status or 200, body)
				result = fn(inst, _body())
				body = {"message": result, "api_version": API_VERSION}
				status = 200
				if isinstance(result, dict) and result.get("error_code") == "quota_exceeded":
					status = 402
				integrations.log(inst, operation, "Success" if status == 200 else "Rejected", status,
				                 response=body, idempotency_key=f"{inst.name}:{nonce}" if nonce and idempotent else None,
				                 listing=result.get("listing") if isinstance(result, dict) else None,
				                 source_doctype=_source(result, "source_doctype"), source_name=_source(result, "source_name"),
				                 duration_ms=int((time.monotonic() - started) * 1000))
				_commit(in_test)
				return _respond(status, body)
			except Exception as exc:
				frappe.db.rollback(save_point="mp_erp_api") if in_test else frappe.db.rollback()
				status, body = _error(exc)
				if inst:
					integrations.log(inst, operation, "Failed" if status >= 500 else "Rejected", status,
					                 message=body["error"]["message"],
					                 duration_ms=int((time.monotonic() - started) * 1000))
					_commit(in_test)
				return _respond(status, body)

		return wrapper

	return decorator


def _commit(in_test):
	if not in_test:
		frappe.db.commit()


def _source(result, key):
	return result.get(key) if isinstance(result, dict) else None


# ----------------------------------------------------------------------------- endpoints
@frappe.whitelist(allow_guest=True, methods=["POST"])
@signed("Handshake", idempotent=False)
def handshake(inst, body):
	"""Connection test. Activates a new installation and returns what the plan allows."""
	if body.get("webhook_url"):
		url = cstr(body["webhook_url"]).strip()
		if url.startswith(inst.site_url.rstrip("/") + "/"):
			frappe.db.set_value("Marketplace ERP Installation", inst.name, "webhook_url", url)
	if body.get("lead_delivery") in ("Push", "Pull", "Push and Pull"):
		frappe.db.set_value("Marketplace ERP Installation", inst.name, "lead_delivery", body["lead_delivery"])
	first = not frappe.db.exists("Marketplace Sync Log", {"installation": inst.name, "operation": "Handshake",
	                                                      "status": "Success"})
	if first:
		from thinknxg_estate_marketplace.services import notifications
		emails, users = notifications.account_contacts(inst.account)
		notifications.notify("ERP Sync Completed", emails, {"installation": inst.installation_label}, users=users)
	ent = entitlements.snapshot(inst.account)
	return {
		"installation": inst.name, "installation_id": inst.installation_id, "status": "Active",
		"account": inst.account, "account_name": frappe.db.get_value("Marketplace Account", inst.account, "account_name"),
		"entitlements": ent,
		"categories": frappe.get_all("Marketplace Property Category", filters={"is_active": 1},
		                             fields=["slug", "category_name", "segment"], order_by="sort_order asc"),
		"amenities": frappe.get_all("Marketplace Amenity", fields=["slug", "amenity_name"], order_by="sort_order asc"),
		"packages": frappe.get_all("Marketplace Promotion Package",
		                           filters={"is_active": 1, "placement": ["in", [
			                           p for p, s in promotions.SUBJECT_FOR.items() if s == "Marketplace Property Listing"]]},
		                           fields=["package_name", "placement", "duration_days", "credits_cost"]),
		"hub_url": frappe.utils.get_url(),
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@signed("Upsert", publishing=True)
def upsert_listing(inst, body):
	"""Create or update one listing. Body: the listing payload (see services/erp_sync.py)."""
	result = erp_sync.upsert(inst, body)
	result["source_doctype"] = (body.get("source") or {}).get("doctype")
	result["source_name"] = (body.get("source") or {}).get("name")
	return result


@frappe.whitelist(allow_guest=True, methods=["POST"])
@signed("Bulk Upsert", publishing=True)
def bulk_upsert(inst, body):
	"""Body: {"items": [payload, ...]}. Requires a plan with bulk publishing. Each item succeeds or fails alone."""
	entitlements.assert_feature(inst.account, "bulk_publish", _("Bulk publishing"))
	items = body.get("items") or []
	limit = cint(frappe.db.get_single_value("Marketplace Settings", "max_bulk_items")) or 200
	if len(items) > limit:
		raise erp_sync.PayloadError(_("Send at most {0} items per request.").format(limit))
	results = []
	for payload in items:
		savepoint = "mp_bulk_item"
		frappe.db.savepoint(savepoint)
		try:
			r = erp_sync.upsert(inst, payload)
		except Exception as exc:
			frappe.db.rollback(save_point=savepoint)
			status, err = _error(exc)
			r = {"ok": False, "error": err["error"]["message"], "error_code": err["error"]["code"], "http_status": status}
		r["source"] = payload.get("source")
		results.append(r)
	return {"results": results, "ok": sum(1 for r in results if r.get("ok")),
	        "failed": sum(1 for r in results if not r.get("ok"))}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@signed("Unpublish", publishing=False)
def unpublish(inst, body):
	"""Body: {"source": {"doctype", "name"}, "reason": "Sold|Rented|Withdrawn"}"""
	src = body.get("source") or {}
	result = erp_sync.unpublish(inst, src.get("doctype"), src.get("name"), body.get("reason"))
	result.update(source_doctype=src.get("doctype"), source_name=src.get("name"))
	return result


@frappe.whitelist(allow_guest=True, methods=["POST"])
@signed("Feature", publishing=True)
def feature_listing(inst, body):
	"""Body: {"source": {...}, "package": "<Marketplace Promotion Package>"}. Paid with featured credits."""
	src = body.get("source") or {}
	if not body.get("package"):
		raise erp_sync.PayloadError(_("package is required"))
	result = erp_sync.feature(inst, src.get("doctype"), src.get("name"), body["package"])
	result.update(source_doctype=src.get("doctype"), source_name=src.get("name"))
	return result


@frappe.whitelist(allow_guest=True, methods=["POST"])
@signed("Status", idempotent=False)
def listing_status(inst, body):
	"""Body: {"sources": [{"doctype", "name"}, ...]} (empty = every listing of this installation)."""
	return {"listings": erp_sync.status(inst, body.get("sources")),
	        "entitlements": entitlements.snapshot(inst.account)}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@signed("Pull Leads", idempotent=False)
def pull_leads(inst, body):
	"""Leads not yet acknowledged by this ERP. Body: {"limit": 100}"""
	return {"leads": erp_sync.pending_leads(inst, body.get("limit"))}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@signed("Ack Leads")
def ack_leads(inst, body):
	"""Body: {"acks": [{"lead_uid", "erp_lead"}, ...]}"""
	return {"acknowledged": erp_sync.ack_leads(inst, body.get("acks"))}
