"""Saved searches and new-match alerts (email and, where configured, WhatsApp)."""

import json
from urllib.parse import urlencode

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe import _
from frappe.utils import cint, cstr, get_url, now_datetime

from thinknxg_estate_marketplace.services import search
from thinknxg_estate_marketplace.services.i18n import format_price

ALLOWED_KEYS = ("purpose", "q", "location", "country", "category", "transaction_type", "rental_term", "min_price",
                "max_price", "currency", "bedrooms", "bathrooms", "min_area", "max_area", "furnishing",
                "completion_status", "verified", "featured", "amenities", "parking", "balcony", "swimming_pool",
                "garden", "pet_friendly", "sort", "segment", "new_projects")
MAX_PER_USER = 25


def clean_params(params):
	params = frappe.parse_json(params) if isinstance(params, str) else dict(params or {})
	return {k: cstr(v)[:200] for k, v in params.items() if k in ALLOWED_KEYS and v not in (None, "")}


def summary(params):
	parts = [params.get("purpose", "").title(), params.get("category", ""), params.get("location", "").replace("/", " › ")]
	if params.get("bedrooms"):
		parts.append(_("{0} beds").format(params["bedrooms"]))
	if params.get("max_price"):
		parts.append(_("up to {0}").format(params["max_price"]))
	return " · ".join(p for p in parts if p) or _("All properties")


def save(user, name, params, frequency="Daily", channel="Email", whatsapp_number=None):
	params = clean_params(params)
	if frappe.db.count("Marketplace Saved Search", {"user": user}) >= MAX_PER_USER:
		frappe.throw(_("You can keep up to {0} saved searches.").format(MAX_PER_USER))
	doc = frappe.get_doc({
		"doctype": "Marketplace Saved Search", "user": user, "search_name": cstr(name).strip()[:140] or summary(params),
		"params": json.dumps(params), "summary": summary(params),
		"frequency": frequency if frequency in ("Daily", "Weekly") else "Daily",
		"channel": channel if channel in ("Email", "WhatsApp", "Email and WhatsApp") else "Email",
		"whatsapp_number": cstr(whatsapp_number)[:30] or None, "is_active": 1, "last_checked_on": now_datetime(),
	})
	doc.insert(ignore_permissions=True)
	return doc.name


def search_url(params):
	purpose = params.get("purpose") or "search"
	path = {"buy": "/buy", "rent": "/rent", "commercial": "/commercial"}.get(purpose, "/search")
	query = {k: v for k, v in params.items() if k not in ("purpose", "location")}
	if params.get("location"):
		path += "/" + params["location"]
	return get_url(path + ("?" + urlencode(query) if query else ""))


def run_alert(doc):
	params = json.loads(doc.params or "{}")
	since = doc.last_checked_on or doc.creation
	rows = frappe.db.sql("""SELECT name FROM `tabMarketplace Property Listing` WHERE is_public = 1
		AND published_on > %s LIMIT 2000""", since, pluck=True)
	matches = []
	if rows:
		result = search.backend().search({**params, "page_size": 20, "sort": "newest"})
		fresh = set(rows)
		matches = [r for r in result["rows"] if r.name in fresh]
	frappe.db.set_value("Marketplace Saved Search", doc.name,
	                    {"last_checked_on": now_datetime(), "last_match_count": len(matches)}, update_modified=False)
	if not matches:
		return 0
	from thinknxg_estate_marketplace.services import notifications
	ctx = {"count": len(matches), "search_name": doc.search_name, "search_url": search_url(params),
	       "listings": [{"title": m.title, "url": get_url(f"/listing/{m.route}"),
	                     "price": format_price(m.price, m.currency, m.price_period, m.price_on_request)}
	                    for m in matches[:10]]}
	wa = None
	s = frappe.get_cached_doc("Marketplace Settings")
	if doc.channel in ("WhatsApp", "Email and WhatsApp") and doc.whatsapp_number and s.whatsapp_template_search_alert:
		wa = (doc.whatsapp_number, s.whatsapp_template_search_alert, [str(len(matches)), doc.search_name,
		                                                              search_url(params)])
	recipients = [doc.user] if doc.channel in ("Email", "Email and WhatsApp") else []
	notifications.notify("Search Alert", recipients, ctx, whatsapp=wa)
	frappe.db.set_value("Marketplace Saved Search", doc.name, "last_notified_on", now_datetime(),
	                    update_modified=False)
	return len(matches)


def _send(frequency):
	sent = 0
	for name in frappe.get_all("Marketplace Saved Search", filters={"is_active": 1, "frequency": frequency},
	                           pluck="name"):
		try:
			sent += 1 if run_alert(frappe.get_doc("Marketplace Saved Search", name)) else 0
			db_commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title="Marketplace: saved search alert failed", message=name)
	return sent


def send_alerts_daily():
	return _send("Daily")


def send_alerts_weekly():
	return _send("Weekly")
