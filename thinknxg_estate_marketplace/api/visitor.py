"""Signed-in visitor features: registration, wishlist, saved searches, recently viewed, history,
rental applications. Every function acts on the session user only."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, now_datetime

from thinknxg_estate_marketplace.services import accounts, analytics, leads, saved_searches, search


def _user():
	if frappe.session.user == "Guest":
		frappe.throw(_("Please sign in."), frappe.PermissionError)
	return frappe.session.user


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=3600)
def register(email=None, full_name=None, phone=None, account_type=None, account_name=None, country=None,
             website=None, form_ts=None, consent=0):
	"""Create a website user (password set from the welcome email) and, for publishers, an account
	on the free plan. Existing users are told to sign in instead (no account enumeration beyond that)."""
	from thinknxg_estate_marketplace.api.public import _bot_check
	if _bot_check(website, form_ts):
		return {"ok": True}
	if not cint(consent):
		frappe.throw(_("Please accept the terms to register."))
	if frappe.session.user != "Guest":
		frappe.throw(_("You are already signed in."))
	email = cstr(email).strip().lower()
	if frappe.db.exists("User", email):
		return {"ok": True, "message": _("If this email is new, check your inbox to set your password. "
		                                  "Already registered? Sign in or reset your password.")}
	user = accounts.ensure_website_user(email, full_name, send_welcome=True)
	if phone:
		frappe.db.set_value("User", user, "mobile_no", cstr(phone)[:30])
	if account_type and account_type != "Buyer":
		frappe.set_user(user)
		try:
			accounts.create_account(user, account_name or full_name, account_type, country=country or None,
			                        phone=phone, email=email)
		finally:
			frappe.set_user("Guest")
	return {"ok": True, "message": _("If this email is new, check your inbox to set your password. "
	                                  "Already registered? Sign in or reset your password.")}


@frappe.whitelist(methods=["POST"])
def create_business_account(account_type, account_name, country=None, phone=None, website=None,
                            registration_number=None, license_number=None):
	user = _user()
	if account_type not in ("Individual", "Agency", "Developer", "ERP Customer", "Broker"):
		frappe.throw(_("Choose a valid account type."))
	if len(accounts.memberships(user)) >= 5:
		frappe.throw(_("You already belong to five accounts."))
	name = accounts.create_account(user, account_name, account_type, country=country or None, phone=phone,
	                               website=website, registration_number=registration_number,
	                               license_number=license_number)
	return {"account": name}


@frappe.whitelist(methods=["POST"])
def toggle_wishlist(listing):
	user = _user()
	existing = frappe.db.get_value("Marketplace Wishlist", {"user": user, "listing": listing})
	if existing:
		frappe.delete_doc("Marketplace Wishlist", existing, ignore_permissions=True)
		return {"saved": False}
	if not frappe.db.exists("Marketplace Property Listing", {"name": listing, "is_public": 1}):
		frappe.throw(_("This property is no longer available."), frappe.DoesNotExistError)
	if frappe.db.count("Marketplace Wishlist", {"user": user}) >= 500:
		frappe.throw(_("Your saved list is full."))
	frappe.get_doc({"doctype": "Marketplace Wishlist", "user": user, "listing": listing}).insert(ignore_permissions=True)
	analytics.track(listing, "wishlist_adds")
	return {"saved": True}


@frappe.whitelist()
def wishlist():
	user = _user()
	names = frappe.get_all("Marketplace Wishlist", filters={"user": user}, pluck="listing", order_by="creation desc")
	live = search.cards(names)
	gone = [n for n in names if n not in {r.name for r in live}]
	return {"listings": live, "unavailable": len(gone)}


@frappe.whitelist()
def saved_ids():
	if frappe.session.user == "Guest":
		return []
	return frappe.get_all("Marketplace Wishlist", filters={"user": frappe.session.user}, pluck="listing")


@frappe.whitelist(methods=["POST"])
def save_search(params, name=None, frequency="Daily", channel="Email", whatsapp_number=None):
	return {"name": saved_searches.save(_user(), name, params, frequency, channel, whatsapp_number)}


@frappe.whitelist()
def my_searches():
	return frappe.get_all("Marketplace Saved Search", filters={"user": _user()},
	                      fields=["name", "search_name", "summary", "params", "frequency", "channel", "is_active",
	                              "last_notified_on", "last_match_count"], order_by="creation desc")


@frappe.whitelist(methods=["POST"])
def update_search(name, is_active=None, frequency=None, delete=0):
	doc = frappe.get_doc("Marketplace Saved Search", name)
	if doc.user != _user():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	if cint(delete):
		frappe.delete_doc("Marketplace Saved Search", name, ignore_permissions=True)
		return {"deleted": True}
	if is_active is not None:
		doc.is_active = 1 if cint(is_active) else 0
	if frequency in ("Daily", "Weekly"):
		doc.frequency = frequency
	doc.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def record_view(listing):
	if frappe.session.user == "Guest":
		return {"ok": True}
	user = frappe.session.user
	if not frappe.db.exists("Marketplace Property Listing", {"name": listing, "is_public": 1}):
		return {"ok": False}
	existing = frappe.db.get_value("Marketplace Recent View", {"user": user, "listing": listing})
	if existing:
		frappe.db.set_value("Marketplace Recent View", existing, "viewed_on", now_datetime(), update_modified=False)
	else:
		frappe.get_doc({"doctype": "Marketplace Recent View", "user": user, "listing": listing,
		                "viewed_on": now_datetime()}).insert(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist()
def recent_views():
	names = frappe.get_all("Marketplace Recent View", filters={"user": _user()}, pluck="listing",
	                       order_by="viewed_on desc", limit=24)
	return search.cards(names)


@frappe.whitelist()
def history():
	return leads.visitor_history(_user())


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=3600)
def apply_to_rent(listing, **data):
	app = leads.submit_rental_application(listing, _user(), frappe._dict(data))
	return {"application": app.name}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=3600)
def upload_application_document(application, document_type="Other"):
	user = _user()
	app = frappe.get_doc("Marketplace Rental Application", application)
	if app.applicant_user != user or app.status not in ("Submitted", "Under Review"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	if len(app.documents) >= 10:
		frappe.throw(_("You can attach up to 10 documents."))
	upload = frappe.request.files.get("file")
	if not upload:
		frappe.throw(_("Choose a file."))
	from thinknxg_estate_marketplace.services.media import save_upload
	url = save_upload(app.doctype, app.name, upload.stream.read(), upload.filename, kind="document", private=True)
	app.append("documents", {"document_type": document_type, "attachment": url})
	app.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def withdraw_application(application):
	app = frappe.get_doc("Marketplace Rental Application", application)
	if app.applicant_user != _user():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	app.status = "Withdrawn"
	app.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def cancel_viewing(viewing):
	v = frappe.get_doc("Marketplace Viewing", viewing)
	if v.user != _user():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	v.status = "Cancelled"
	v.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist()
def me():
	user = frappe.session.user
	if user == "Guest":
		return {"user": None}
	return {"user": user, "full_name": frappe.db.get_value("User", user, "full_name"),
	        "accounts": accounts.memberships(user)}
