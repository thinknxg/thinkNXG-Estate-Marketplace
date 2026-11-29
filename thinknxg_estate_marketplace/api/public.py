"""Guest-facing APIs of the public marketplace. Read-only except enquiries, reports and tracking,
all rate limited. Nothing here returns unpublished data, private documents or contact details
beyond what the listing page shows."""

import time

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr

from thinknxg_estate_marketplace.services import analytics, leads, search
from thinknxg_estate_marketplace.services.leads import ip_hash

MIN_FORM_SECONDS = 3
TRACKABLE = ("views", "contact_clicks", "call_clicks", "whatsapp_clicks", "shares")


def _params():
	return {k: v for k, v in frappe.form_dict.items() if k not in ("cmd",)}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=240, seconds=60)
def search_listings(**kwargs):
	result = search.search(_params())
	result.pop("location", None)
	return result


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def map_points(**kwargs):
	return search.map_points(_params())


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=300, seconds=60)
def autocomplete(term=None, **kwargs):
	return search.autocomplete(term)


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def count(**kwargs):
	return {"count": search.backend().count(_params())}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def cards(names=None):
	"""Card data for listing names kept in the browser (recently viewed, compare)."""
	names = [n for n in cstr(names).split(",") if n][:30]
	return search.cards(names)


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=60, seconds=60)
def compare(names=None):
	names = [n for n in cstr(names).split(",") if n][:4]
	if not names:
		return []
	fields = ["name", "title", "route", "price", "currency", "price_period", "price_on_request", "transaction_type",
	          "category", "location_label", "bedrooms", "bathrooms", "area_sqm", "plot_area_sqm", "furnishing",
	          "parking_spaces", "completion_status", "available_from", "service_charge", "floor_number",
	          "year_built", "balcony", "swimming_pool", "garden", "pet_friendly", "is_verified", "cover_image",
	          "account"]
	rows = frappe.get_all("Marketplace Property Listing", filters={"name": ["in", names], "is_public": 1},
	                      fields=fields)
	amen = frappe.get_all("Marketplace Listing Amenity", filters={"parent": ["in", names],
	                                                              "parenttype": "Marketplace Property Listing"},
	                      fields=["parent", "amenity"])
	for r in rows:
		r["amenities"] = [a.amenity for a in amen if a.parent == r.name]
		r["publisher"] = frappe.db.get_value("Marketplace Account", r.account, "account_name")
		r.pop("account")
	return sorted(rows, key=lambda r: names.index(r.name))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=300, seconds=60)
def track(listing=None, event=None):
	if event in TRACKABLE and listing and frappe.db.exists("Marketplace Property Listing",
	                                                       {"name": listing, "is_public": 1}):
		analytics.track(listing, event)
	return {"ok": True}


def _bot_check(website=None, form_ts=None):
	"""Honeypot field and time trap: bots fill hidden fields and submit instantly."""
	if website:
		return True
	try:
		if form_ts and time.time() - float(form_ts) < MIN_FORM_SECONDS:
			return True
	except (TypeError, ValueError):
		pass
	return False


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=8, seconds=3600)
def enquire(listing=None, project=None, agent=None, account=None, lead_type="Enquiry", full_name=None, email=None,
            phone=None, message=None, preferred_date=None, preferred_time=None, consent=0, website=None, form_ts=None,
            utm_source=None, utm_medium=None, utm_campaign=None, page_url=None):
	if _bot_check(website, form_ts):
		return {"ok": True}
	if not cint(consent):
		frappe.throw(_("Please agree to be contacted about this property."))
	lead = leads.create(listing=listing, project=project, agent=agent, account=account, lead_type=lead_type,
	                    full_name=full_name, email=email, phone=phone, message=message,
	                    preferred_date=preferred_date or None, preferred_time=preferred_time, consent=consent,
	                    utm={"utm_source": utm_source, "utm_medium": utm_medium, "utm_campaign": utm_campaign},
	                    page_url=page_url)
	return {"ok": True, "reference": lead.name}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=3600)
def report(listing=None, agent=None, reason=None, details=None, email=None, website=None, form_ts=None):
	if _bot_check(website, form_ts):
		return {"ok": True}
	reasons = frappe.get_meta("Marketplace Listing Report").get_field("reason").options.split("\n")
	if reason not in reasons:
		frappe.throw(_("Choose a reason."))
	row = None
	if listing:
		row = frappe.db.get_value("Marketplace Property Listing", {"name": listing, "is_public": 1},
		                          ["name", "account"], as_dict=True)
		if not row:
			frappe.throw(_("This property is no longer available."), frappe.DoesNotExistError)
	elif agent:
		row = frappe.db.get_value("Marketplace Agent", {"name": agent, "is_active": 1}, ["name", "account"], as_dict=True)
		if not row:
			frappe.throw(_("This agent is not available."), frappe.DoesNotExistError)
	else:
		frappe.throw(_("Choose what to report."))
	ip = ip_hash()
	if ip and frappe.db.exists("Marketplace Listing Report", {"listing": listing or "", "agent": agent or "",
	                                                          "ip_hash": ip, "status": "Open"}):
		return {"ok": True}
	doc = frappe.get_doc({
		"doctype": "Marketplace Listing Report", "report_type": "Listing" if listing else "Agent", "listing": listing,
		"agent": agent, "account": row.account, "reason": reason,
		"details": frappe.utils.strip_html(cstr(details))[:2000], "status": "Open",
		"reporter_user": frappe.session.user if frappe.session.user != "Guest" else None,
		"reporter_email": cstr(email)[:140] if email and frappe.utils.validate_email_address(email) else None,
		"ip_hash": ip,
	})
	doc.insert(ignore_permissions=True)
	return {"ok": True, "reference": doc.name}


@frappe.whitelist(allow_guest=True, methods=["GET"])
def locations(parent=None):
	from thinknxg_estate_marketplace.services.locations import children
	return children(parent)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60)
def set_language(lang=None):
	from thinknxg_estate_marketplace.services.i18n import enabled_languages
	if lang not in [l["code"] for l in enabled_languages()]:
		frappe.throw(_("Language not available."))
	frappe.local.cookie_manager.set_cookie("preferred_language", lang)
	if frappe.session.user != "Guest":
		frappe.db.set_value("User", frappe.session.user, "language", lang)
	return {"ok": True}


@frappe.whitelist(allow_guest=True, methods=["GET"])
def plans(audience=None):
	from thinknxg_estate_marketplace.api.billing import public_plans
	return public_plans(audience)


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def ad_click(ad=None):
	row = frappe.db.get_value("Marketplace Advertisement", {"name": ad, "status": ["in", ("Active", "Scheduled")]},
	                          ["name", "link_url"], as_dict=True)
	target = row.link_url if row and cstr(row.link_url).startswith(("https://", "http://", "/")) else "/"
	if row:
		frappe.db.sql("UPDATE `tabMarketplace Advertisement` SET clicks = clicks + 1 WHERE name = %s", row.name)
	frappe.local.response["type"] = "redirect"
	frappe.local.response["location"] = target


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=600)
def reveal_contact(listing=None, agent=None, channel="call"):
	"""Phone / WhatsApp of the listing's contact, revealed on request (keeps numbers away from scrapers)."""
	if listing:
		row = frappe.db.get_value("Marketplace Property Listing", {"name": listing, "is_public": 1},
		                          ["name", "agent", "account"], as_dict=True)
		if not row:
			frappe.throw(_("This property is no longer available."), frappe.DoesNotExistError)
		agent_name, account = row.agent, row.account
		analytics.track(listing, "whatsapp_clicks" if channel == "whatsapp" else "call_clicks")
	elif agent:
		agent_name = agent
		account = frappe.db.get_value("Marketplace Agent", {"name": agent, "is_active": 1, "public_profile": 1},
		                              "account")
		if not account:
			frappe.throw(_("This agent is not available."), frappe.DoesNotExistError)
	else:
		frappe.throw(_("Nothing to reveal."))
	a = frappe.db.get_value("Marketplace Agent", agent_name, ["phone", "whatsapp"], as_dict=True) if agent_name else None
	acc = frappe.db.get_value("Marketplace Account", account, ["phone", "whatsapp"], as_dict=True)
	phone = (a.phone if a else None) or acc.phone
	whatsapp = (a.whatsapp if a else None) or acc.whatsapp or phone
	digits = "".join(ch for ch in cstr(whatsapp) if ch.isdigit())
	return {"phone": phone, "whatsapp": whatsapp, "whatsapp_link": f"https://wa.me/{digits}" if digits else None}
