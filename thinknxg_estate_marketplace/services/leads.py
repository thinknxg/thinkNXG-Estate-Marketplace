"""Marketplace leads: enquiries, viewing requests, callbacks and rental applications.

Every lead belongs to the account that published the listing. When the listing came from a
thinkNXG Estate ERP installation, the lead is queued for delivery to that ERP (signed webhook with
retries) and can also be pulled by the connector; the lead UID makes delivery idempotent on both
sides.
"""

import hashlib
import uuid

import frappe
from frappe import _
from frappe.utils import cint, cstr, getdate, now_datetime, nowdate, strip_html, validate_email_address

from thinknxg_estate_marketplace.services import analytics, entitlements

LEAD_TYPES = ("Enquiry", "Viewing Request", "Callback", "More Information", "Rental Application")
TIME_SLOTS = ("09:00 - 11:00", "11:00 - 13:00", "13:00 - 15:00", "15:00 - 17:00", "17:00 - 19:00", "19:00 - 21:00")


def ip_hash():
	ip = getattr(frappe.local, "request_ip", None) or ""
	return hashlib.sha256(f"{ip}|{frappe.local.site}".encode()).hexdigest()[:32] if ip else None


def clean_contact(full_name, email, phone):
	full_name = strip_html(cstr(full_name)).strip()[:140]
	email = cstr(email).strip().lower()[:140]
	phone = cstr(phone).strip()[:30]
	if not full_name:
		frappe.throw(_("Please enter your name."))
	if email and not validate_email_address(email):
		frappe.throw(_("Please enter a valid email address."))
	if phone:
		digits = phone.lstrip("+").replace(" ", "").replace("-", "")
		if not (digits.isdigit() and 7 <= len(digits) <= 15):
			frappe.throw(_("Please enter a valid phone number."))
	if not (email or phone):
		frappe.throw(_("Please give an email address or a phone number."))
	return full_name, email or None, phone or None


def create(listing=None, project=None, agent=None, account=None, lead_type="Enquiry", full_name=None, email=None,
           phone=None, message=None, preferred_date=None, preferred_time=None, consent=0, utm=None, page_url=None,
           user=None, source_channel="Website"):
	if lead_type not in LEAD_TYPES:
		lead_type = "Enquiry"
	user = user or (frappe.session.user if frappe.session.user != "Guest" else None)
	full_name, email, phone = clean_contact(full_name, email, phone)
	listing_doc = None
	if listing:
		listing_doc = frappe.get_doc("Marketplace Property Listing", listing)
		if not listing_doc.is_public:
			frappe.throw(_("This property is no longer available."), frappe.DoesNotExistError)
		account, agent = listing_doc.account, listing_doc.agent
		project = project or listing_doc.project
	elif project:
		proj = frappe.db.get_value("Marketplace Project", {"name": project, "is_public": 1}, ["account"], as_dict=True)
		if not proj:
			frappe.throw(_("This project is no longer available."), frappe.DoesNotExistError)
		account = proj.account
	elif agent:
		row = frappe.db.get_value("Marketplace Agent", {"name": agent, "is_active": 1, "public_profile": 1},
		                          ["account"], as_dict=True)
		if not row:
			frappe.throw(_("This agent is not available."), frappe.DoesNotExistError)
		account = row.account
	elif account:
		if not frappe.db.exists("Marketplace Account", {"name": account, "status": "Active", "public_profile": 1}):
			frappe.throw(_("This publisher is not available."), frappe.DoesNotExistError)
	else:
		frappe.throw(_("Choose a property, project, agent or publisher to contact."))

	if preferred_date and getdate(preferred_date) < getdate(nowdate()):
		frappe.throw(_("Choose a viewing date from today onwards."))
	if preferred_time and preferred_time not in TIME_SLOTS:
		preferred_time = None
	ent = entitlements.get(account)
	if cint(ent.lead_distribution) and (not listing_doc or not listing_doc.agent):
		agent = next_agent(account) or agent

	utm = utm or {}
	lead = frappe.get_doc({
		"doctype": "Marketplace Lead", "lead_uid": str(uuid.uuid4()), "lead_type": lead_type, "status": "New",
		"listing": listing, "project": project, "account": account, "agent": agent, "user": user,
		"full_name": full_name, "email": email, "phone": phone,
		"message": strip_html(cstr(message)).strip()[:2000], "preferred_date": preferred_date,
		"preferred_time": preferred_time, "consent": 1 if cint(consent) else 0, "source_channel": source_channel,
		"utm_source": cstr(utm.get("utm_source"))[:140], "utm_medium": cstr(utm.get("utm_medium"))[:140],
		"utm_campaign": cstr(utm.get("utm_campaign"))[:140], "ip_hash": ip_hash(), "page_url": cstr(page_url)[:500],
		"erp_installation": listing_doc.erp_installation if listing_doc else None,
		"erp_sync_status": "Pending" if listing_doc and listing_doc.erp_installation else "Not Applicable",
	})
	lead.insert(ignore_permissions=True)
	if lead_type == "Viewing Request":
		frappe.get_doc({
			"doctype": "Marketplace Viewing", "lead": lead.name, "listing": listing, "account": account,
			"agent": agent, "user": user, "status": "Requested",
			"scheduled_on": f"{preferred_date} {(preferred_time or '10:00')[:5]}:00" if preferred_date else None,
			"mode": "In Person",
		}).insert(ignore_permissions=True)
	if listing:
		analytics.track(listing, "leads")
	if agent:
		frappe.db.set_value("Marketplace Agent", agent, "last_lead_assigned_on", now_datetime(), update_modified=False)
	if lead.erp_installation:
		from thinknxg_estate_marketplace.services import webhooks_out
		webhooks_out.queue_lead(lead)
	frappe.enqueue(_notify, queue="short", lead=lead.name, enqueue_after_commit=True,
	               now=frappe.flags.in_test)
	return lead


def _notify(lead):
	doc = frappe.get_doc("Marketplace Lead", lead)
	listing = frappe.get_doc("Marketplace Property Listing", doc.listing) if doc.listing else None
	from thinknxg_estate_marketplace.services import notifications
	notifications.new_lead(doc, listing)


def next_agent(account):
	"""Round robin over active agents of the account who take rotation leads (least recently assigned first)."""
	rows = frappe.get_all("Marketplace Agent", filters={"account": account, "is_active": 1, "in_lead_rotation": 1},
	                      fields=["name", "last_lead_assigned_on"], order_by="last_lead_assigned_on asc, creation asc",
	                      limit=1)
	return rows[0].name if rows else None


def visible_contact(lead_row, ent):
	"""Plans with limited lead visibility see the enquiry but only part of the contact details."""
	if ent.lead_visibility == "Full":
		return lead_row
	row = dict(lead_row)
	if row.get("email"):
		name, _sep, domain = row["email"].partition("@")
		row["email"] = f"{name[:2]}***@{domain}"
	if row.get("phone"):
		row["phone"] = row["phone"][:4] + "*" * max(len(row["phone"]) - 6, 3) + row["phone"][-2:]
	row["contact_limited"] = True
	return row


LEAD_FIELDS = ["name", "lead_uid", "lead_type", "status", "listing", "project", "agent", "full_name", "email", "phone",
               "message", "preferred_date", "preferred_time", "creation", "erp_sync_status", "erp_reference",
               "source_channel", "notes"]


def account_leads(account, member, status=None, limit=100, start=0):
	filters = {"account": account}
	if status:
		filters["status"] = status
	ent = entitlements.get(account)
	# agents of an account that distributes leads see their own leads; admins and viewers see all
	if member.member_role == "Agent" and cint(ent.lead_distribution) and member.agent:
		filters["agent"] = member.agent
	rows = frappe.get_all("Marketplace Lead", filters=filters, fields=LEAD_FIELDS, order_by="creation desc",
	                      limit=min(cint(limit) or 100, 500), start=cint(start))
	titles = dict(frappe.get_all("Marketplace Property Listing",
	                             filters={"name": ["in", [r.listing for r in rows if r.listing] or ["-"]]},
	                             fields=["name", "title"], as_list=True))
	out = []
	for r in rows:
		r["listing_title"] = titles.get(r.listing)
		out.append(visible_contact(r, ent))
	return out


def update_status(lead, status, notes=None, member=None):
	doc = frappe.get_doc("Marketplace Lead", lead)
	if status not in ("New", "Contacted", "Qualified", "Viewing Scheduled", "Negotiation", "Won", "Lost", "Spam"):
		frappe.throw(_("Unknown lead status."))
	doc.status = status
	if notes:
		doc.notes = (cstr(doc.notes) + "\n" if doc.notes else "") + f"[{now_datetime():%Y-%m-%d %H:%M}] {strip_html(notes)[:1000]}"
	doc.save(ignore_permissions=True)
	return doc


def visitor_history(user):
	leads = frappe.get_all("Marketplace Lead", filters={"user": user},
	                       fields=["name", "lead_type", "status", "listing", "project", "creation", "message"],
	                       order_by="creation desc", limit=200)
	viewings = frappe.get_all("Marketplace Viewing", filters={"user": user},
	                          fields=["name", "lead", "listing", "scheduled_on", "status", "mode"],
	                          order_by="creation desc", limit=200)
	apps = frappe.get_all("Marketplace Rental Application", filters={"applicant_user": user},
	                      fields=["name", "listing", "status", "move_in_date", "creation"], order_by="creation desc")
	names = {r.listing for r in leads + viewings + apps if r.listing}
	info = {r.name: r for r in frappe.get_all("Marketplace Property Listing", filters={"name": ["in", list(names) or ["-"]]},
	                                          fields=["name", "title", "route", "is_public"])}
	for r in leads + viewings + apps:
		l = info.get(r.listing)
		r["listing_title"] = l.title if l else None
		r["listing_route"] = l.route if l and l.is_public else None
	return {"leads": leads, "viewings": viewings, "applications": apps}


def submit_rental_application(listing, user, data, files=None):
	l = frappe.db.get_value("Marketplace Property Listing", {"name": listing, "is_public": 1},
	                        ["name", "account", "transaction_type", "title"], as_dict=True)
	if not l:
		frappe.throw(_("This property is no longer available."), frappe.DoesNotExistError)
	if l.transaction_type == "Sale":
		frappe.throw(_("Rental applications are for properties to rent or lease."))
	if frappe.db.exists("Marketplace Rental Application", {"listing": listing, "applicant_user": user,
	                                                       "status": ["in", ("Submitted", "Under Review")]}):
		frappe.throw(_("You already have an open application for this property."))
	full_name, email, phone = clean_contact(data.get("full_name"), data.get("email") or user, data.get("phone"))
	lead = create(listing=listing, lead_type="Rental Application", full_name=full_name, email=email, phone=phone,
	              message=data.get("message"), consent=1, user=user)
	app = frappe.get_doc({
		"doctype": "Marketplace Rental Application", "listing": listing, "account": l.account, "lead": lead.name,
		"applicant_user": user, "status": "Submitted", "full_name": full_name, "email": email, "phone": phone,
		"occupation": cstr(data.get("occupation"))[:140], "employer": cstr(data.get("employer"))[:140],
		"move_in_date": data.get("move_in_date") or None, "lease_term_months": cint(data.get("lease_term_months")) or 12,
		"occupants": cint(data.get("occupants")) or 1, "has_pets": 1 if cint(data.get("has_pets")) else 0,
		"message": strip_html(cstr(data.get("message")))[:2000],
	})
	app.insert(ignore_permissions=True)
	return app
