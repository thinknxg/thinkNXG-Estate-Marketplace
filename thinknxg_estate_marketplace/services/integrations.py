"""thinkNXG Estate ERP installations: credentials, request authentication, quotas and health."""

import secrets
import uuid

import frappe
from frappe import _
from frappe.utils import cint, cstr, now_datetime, nowdate

from thinknxg_estate_marketplace.services import entitlements
from thinknxg_estate_marketplace.utils import signing

CONNECTOR_WEBHOOK_PATH = "/api/method/thinknxg_estate.marketplace.api.receive"


class AuthError(frappe.AuthenticationError):
	http_status_code = 401


class RateLimited(frappe.ValidationError):
	http_status_code = 429


def normalise_site_url(url):
	url = cstr(url).strip().rstrip("/")
	if not url.startswith(("https://", "http://")):
		frappe.throw(_("Enter the full address of the ERP site, starting with https://"))
	if url.startswith("http://") and not frappe.conf.get("allow_http_erp_sites"):
		frappe.throw(_("The ERP site must use https://"))
	return url


def create_installation(account, label, site_url, lead_delivery="Push and Pull"):
	ent = entitlements.assert_feature(account, "erp_integration", _("thinkNXG Estate ERP publishing"))
	used = frappe.db.count("Marketplace ERP Installation", {"account": account, "status": ["in", ("Pending", "Active")]})
	if used >= max(cint(ent.max_erp_installations), 1):
		raise entitlements.QuotaExceeded(
			_("Your plan allows {0} connected ERP installations.").format(max(cint(ent.max_erp_installations), 1)))
	site_url = normalise_site_url(site_url)
	if lead_delivery not in ("Push", "Pull", "Push and Pull"):
		lead_delivery = "Push and Pull"
	key, secret, hook_secret = "mpk_" + secrets.token_hex(16), secrets.token_urlsafe(36), secrets.token_urlsafe(36)
	doc = frappe.get_doc({
		"doctype": "Marketplace ERP Installation", "installation_label": cstr(label).strip()[:140] or site_url,
		"account": account, "site_url": site_url, "installation_id": str(uuid.uuid4()), "api_key": key,
		"api_secret": secret, "webhook_secret": hook_secret, "status": "Pending", "health": "Unknown",
		"lead_delivery": lead_delivery, "webhook_url": site_url + CONNECTOR_WEBHOOK_PATH,
		"key_generated_on": now_datetime(),
	})
	doc.insert(ignore_permissions=True)
	return credentials(doc, secret, hook_secret)


def credentials(doc, secret, hook_secret):
	"""Shown once: the secrets are stored encrypted and never returned again."""
	return {"installation": doc.name, "installation_id": doc.installation_id, "api_key": doc.api_key,
	        "api_secret": secret, "webhook_secret": hook_secret,
	        "hub_url": frappe.utils.get_url(), "webhook_url": doc.webhook_url}


def rotate(installation):
	doc = frappe.get_doc("Marketplace ERP Installation", installation)
	if doc.status == "Revoked":
		frappe.throw(_("A revoked installation cannot be reactivated. Create a new one."))
	secret, hook_secret = secrets.token_urlsafe(36), secrets.token_urlsafe(36)
	doc.api_key = "mpk_" + secrets.token_hex(16)
	doc.api_secret, doc.webhook_secret = secret, hook_secret
	doc.key_generated_on = now_datetime()
	doc.status = "Pending"
	doc.save(ignore_permissions=True)
	return credentials(doc, secret, hook_secret)


def set_status(installation, status):
	if status not in ("Active", "Suspended", "Revoked"):
		frappe.throw(_("Unknown status."))
	frappe.db.set_value("Marketplace ERP Installation", installation, "status", status)
	if status == "Revoked":
		# a revoked connection can no longer keep its listings up to date: take them off the website
		from thinknxg_estate_marketplace.services import listings
		for name in frappe.get_all("Marketplace Property Listing",
		                           filters={"erp_installation": installation,
		                                    "status": ["in", ("Published", "Pending Review")]}, pluck="name"):
			listings.unpublish(frappe.get_doc("Marketplace Property Listing", name), "Source Unavailable",
			                   _("ERP installation revoked"))


# ----------------------------------------------------------------------------- request authentication
def authenticate(operation, require_publishing=False):
	"""Authenticate the current signed request. Returns the installation document."""
	req = frappe.request
	headers = req.headers
	key = cstr(headers.get("X-TNXG-Key")).strip()
	if not key:
		raise AuthError(_("Missing X-TNXG-Key header."))
	name = frappe.db.get_value("Marketplace ERP Installation", {"api_key": key}, "name")
	if not name:
		raise AuthError(_("Unknown API key."))
	inst = frappe.get_doc("Marketplace ERP Installation", name)
	if inst.status in ("Suspended", "Revoked"):
		raise frappe.PermissionError(_("This installation is {0}.").format(inst.status.lower()))
	if inst.allowed_ips:
		allowed = {ip.strip() for ip in inst.allowed_ips.splitlines() if ip.strip()}
		if frappe.local.request_ip not in allowed:
			raise frappe.PermissionError(_("Requests from {0} are not allowed.").format(frappe.local.request_ip))
	tolerance = cint(frappe.db.get_single_value("Marketplace Settings", "api_timestamp_tolerance")) or 300
	ok = signing.verify(inst.get_password("api_secret"), headers.get("X-TNXG-Signature"), req.method, req.path,
	                    headers.get("X-TNXG-Timestamp"), cstr(headers.get("X-TNXG-Nonce")), req.get_data(),
	                    tolerance=tolerance)
	if not ok:
		count_usage(inst, rejected=True)
		raise AuthError(_("Invalid signature or expired timestamp."))
	_rate_limit(inst)
	ent = entitlements.get(inst.account)
	if ent.account_status != "Active":
		raise frappe.PermissionError(_("The marketplace account is not active."))
	if require_publishing and not cint(ent.erp_integration):
		raise entitlements.FeatureNotIncluded(
			_("The account's plan does not include thinkNXG Estate ERP publishing. Upgrade to publish."))
	daily = cint(ent.api_requests_per_day)
	used = count_usage(inst)
	if daily and used > daily:
		raise RateLimited(_("Daily API quota of {0} requests reached.").format(daily))
	updates = {"last_seen_on": now_datetime()}
	version = cstr(headers.get("X-TNXG-Connector-Version"))[:40]
	if version:
		updates["connector_version"] = version
	if inst.status == "Pending" and operation == "Handshake":
		updates["status"] = "Active"
	elif inst.status == "Pending":
		raise frappe.PermissionError(_("Run the connection test (handshake) from the ERP first."))
	frappe.db.set_value("Marketplace ERP Installation", inst.name, updates, update_modified=False)
	inst.update(updates)
	return inst


def _rate_limit(inst):
	per_minute = cint(frappe.db.get_single_value("Marketplace Settings", "rate_limit_per_minute")) or 120
	key = frappe.cache.make_key(f"mp_rl:{inst.name}:{now_datetime():%Y%m%d%H%M}")
	import redis
	count = redis.Redis.incr(frappe.cache, key)
	if count == 1:
		redis.Redis.expire(frappe.cache, key, 70)
	if count > per_minute:
		raise RateLimited(_("Too many requests. Limit is {0} per minute.").format(per_minute))


def count_usage(inst, rejected=False):
	"""Increment today's API usage row (upsert) and return today's request count."""
	frappe.db.sql("""INSERT INTO `tabMarketplace API Usage`
		(name, creation, modified, owner, modified_by, docstatus, installation, account, usage_date, requests, rejected)
		VALUES (%(name)s, NOW(), NOW(), 'Administrator', 'Administrator', 0, %(inst)s, %(acc)s, %(day)s, %(r)s, %(x)s)
		ON DUPLICATE KEY UPDATE modified = NOW(), requests = requests + VALUES(requests),
		rejected = rejected + VALUES(rejected)""",
	              {"name": frappe.generate_hash(length=12), "inst": inst.name, "acc": inst.account, "day": nowdate(),
	               "r": 0 if rejected else 1, "x": 1 if rejected else 0})
	return cint(frappe.db.get_value("Marketplace API Usage", {"installation": inst.name, "usage_date": nowdate()},
	                                "requests"))


def record_health(installation, ok, error=None):
	if ok:
		frappe.db.set_value("Marketplace ERP Installation", installation,
		                    {"consecutive_failures": 0, "health": "Healthy", "last_error": None}, update_modified=False)
		return
	failures = cint(frappe.db.get_value("Marketplace ERP Installation", installation, "consecutive_failures")) + 1
	health = "Failing" if failures >= 5 else "Degraded"
	frappe.db.set_value("Marketplace ERP Installation", installation,
	                    {"consecutive_failures": failures, "health": health, "last_error": cstr(error)[:1000]},
	                    update_modified=False)
	if failures == 5:
		from thinknxg_estate_marketplace.services import notifications
		inst = frappe.db.get_value("Marketplace ERP Installation", installation, ["account", "installation_label"],
		                           as_dict=True)
		emails, users = notifications.account_contacts(inst.account)
		notifications.notify("ERP Sync Failed", emails, {"installation": inst.installation_label, "error": error},
		                     users=users, reference=("Marketplace ERP Installation", installation))


def refresh_installation_health():
	"""Hourly: installations that stopped calling in for a day are Degraded."""
	stale = frappe.db.sql("""SELECT name FROM `tabMarketplace ERP Installation`
		WHERE status = 'Active' AND (last_seen_on IS NULL OR last_seen_on < DATE_SUB(NOW(), INTERVAL 1 DAY))
		AND health = 'Healthy'""", pluck=True)
	for name in stale:
		frappe.db.set_value("Marketplace ERP Installation", name, "health", "Degraded", update_modified=False)


def log(inst, operation, status, http_status=200, message=None, response=None, idempotency_key=None,
        source_doctype=None, source_name=None, listing=None, duration_ms=None):
	try:
		frappe.get_doc({
			"doctype": "Marketplace Sync Log", "installation": inst.name if inst else None,
			"account": inst.account if inst else None, "operation": operation, "status": status,
			"http_status": http_status, "message": cstr(message)[:2000] if message else None,
			"response": frappe.as_json(response)[:60000] if response is not None else None,
			"idempotency_key": idempotency_key or None, "source_doctype": source_doctype, "source_name": source_name,
			"listing": listing, "duration_ms": duration_ms, "request_ip": getattr(frappe.local, "request_ip", None),
		}).insert(ignore_permissions=True)
	except frappe.UniqueValidationError:
		pass


def installation_overview(account):
	rows = frappe.get_all("Marketplace ERP Installation", filters={"account": account},
	                      fields=["name", "installation_label", "site_url", "status", "health", "last_seen_on",
	                              "connector_version", "lead_delivery", "api_key", "last_error", "installation_id",
	                              "creation"], order_by="creation desc")
	for r in rows:
		r["published"] = frappe.db.count("Marketplace Property Listing", {"erp_installation": r.name, "is_public": 1})
		r["listings"] = frappe.db.count("Marketplace Property Listing", {"erp_installation": r.name})
		r["requests_today"] = cint(frappe.db.get_value("Marketplace API Usage",
		                                               {"installation": r.name, "usage_date": nowdate()}, "requests"))
		r["pending_leads"] = frappe.db.count("Marketplace Lead", {"erp_installation": r.name, "erp_sync_status": "Pending"})
		r["failed_deliveries"] = frappe.db.count("Marketplace Webhook Delivery",
		                                         {"installation": r.name, "status": ["in", ("Failed", "Dead")]})
		r["api_key"] = r.api_key[:8] + "…" if r.api_key else None
	return rows
