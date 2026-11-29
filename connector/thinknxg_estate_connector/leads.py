"""Marketplace leads into the thinkNXG Estate CRM (RE Lead).

Every lead carries a UID. A Marketplace Lead Link row (unique on the UID) makes intake idempotent,
whether the lead arrives by webhook, by pull, or both. A lead from someone already in the CRM
(same mobile or email) is added to their existing RE Lead as a comment instead of creating a
second lead, so the enquiry history stays in one place."""

import re

import frappe
from frappe import _
from frappe.utils import cint, cstr

from thinknxg_estate_connector import client


def _mobile(phone):
	phone = cstr(phone).strip()
	digits = re.sub(r"\D", "", phone)
	if not 7 <= len(digits) <= 15:
		return None
	return ("+" if phone.startswith("+") else "") + digits


def intake(data):
	uid = cstr(data.get("lead_uid"))
	if not uid:
		frappe.throw(_("Lead UID missing."))
	link = frappe.db.get_value("Marketplace Lead Link", {"lead_uid": uid}, ["re_lead"], as_dict=True)
	if link:
		return {"erp_lead": link.re_lead, "duplicate": True}
	contact = data.get("contact") or {}
	listing = data.get("listing") or {}
	mobile, email = _mobile(contact.get("phone")), cstr(contact.get("email")).strip().lower() or None
	unit = listing.get("source_name") if listing.get("source_doctype") == "Unit" and \
		frappe.db.exists("Unit", listing.get("source_name")) else None
	pub = None
	if listing.get("source_doctype") and listing.get("source_name"):
		key = {"unit": listing["source_name"]} if listing["source_doctype"] == "Unit" else \
			{"property": listing["source_name"], "publish": "Property"}
		pub = frappe.db.get_value("Marketplace Publication", key, ["name", "transaction_type"], as_dict=True)
	note = "\n".join(filter(None, [
		_("Marketplace {0}: {1}").format(data.get("lead_type") or "Enquiry", listing.get("title") or ""),
		cstr(data.get("message")),
		_("Preferred viewing: {0} {1}").format(data.get("preferred_date"), data.get("preferred_time") or "")
		if data.get("preferred_date") else None,
		listing.get("url"),
	]))
	existing = None
	if mobile:
		existing = frappe.db.get_value("RE Lead", {"mobile": mobile, "status": ["not in", ("Disqualified",)]})
	if not existing and email:
		existing = frappe.db.get_value("RE Lead", {"email": email, "status": ["not in", ("Disqualified",)]})
	if existing:
		lead = frappe.get_doc("RE Lead", existing)
		lead.add_comment("Comment", note)
		if unit and not lead.unit_of_interest:
			lead.db_set("unit_of_interest", unit)
		lead.db_set({"marketplace_lead_uid": uid, "marketplace_listing_url": listing.get("url")})
		matched = 1
	else:
		if not (mobile or email):
			frappe.throw(_("The marketplace lead has no usable phone or email."))
		s = client.settings()
		lead = frappe.get_doc({
			"doctype": "RE Lead", "full_name": cstr(contact.get("full_name"))[:140] or _("Marketplace visitor"),
			"mobile": mobile, "email": email, "status": "New", "request_source": "Portal",
			"source": s.lead_source if s.lead_source and frappe.db.exists("Lead Source RE", s.lead_source) else None,
			"interest_type": "Buy" if pub and pub.transaction_type == "Sale" else "Rent",
			"unit_of_interest": unit, "notes": note[:2000], "marketplace_lead_uid": uid,
			"marketplace_listing_url": listing.get("url"),
		})
		lead.insert(ignore_permissions=True)
		matched = 0
	frappe.get_doc({"doctype": "Marketplace Lead Link", "lead_uid": uid, "re_lead": lead.name,
	                "marketplace_lead": data.get("marketplace_lead"),
	                "marketplace_listing": listing.get("marketplace_listing"),
	                "publication": pub.name if pub else None, "lead_type": data.get("lead_type"),
	                "matched_existing": matched}).insert(ignore_permissions=True)
	return {"erp_lead": lead.name, "duplicate": False, "matched_existing": bool(matched)}


def pull():
	"""Scheduled: collect leads the webhook did not deliver, then acknowledge them."""
	s = client.settings()
	if not cint(s.enabled) or s.lead_delivery == "Push":
		return 0
	try:
		res = client.call("pull_leads", {"limit": 100})
	except client.HubError:
		return 0
	acks = []
	for data in res.get("leads") or []:
		try:
			out = intake(data)
			acks.append({"lead_uid": data["lead_uid"], "erp_lead": out["erp_lead"]})
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title="Marketplace connector: lead intake failed", message=cstr(data.get("lead_uid")))
	if acks:
		client.call("ack_leads", {"acks": acks})
	return len(acks)
