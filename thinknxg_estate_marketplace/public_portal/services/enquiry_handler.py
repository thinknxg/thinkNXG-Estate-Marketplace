"""Enquiries from a participant website become ordinary Marketplace Leads of that participant.

The website, domain, source and campaign are stored on the lead, so the existing lead pipeline (agent
assignment, notifications, ERP CRM delivery for ERP-sourced listings) is reused unchanged.
Tenant isolation: a website can only receive enquiries about its own participant's listings/projects/agents.
Duplicates: the same person asking about the same subject within a day updates one lead.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, now_datetime

from thinknxg_estate_marketplace.public_portal.services import listing_aggregator, portal_analytics
from thinknxg_estate_marketplace.services import leads

SOURCES = {"listing": "Property Enquiry Form", "project": "Project Enquiry Form", "contact": "Contact Form",
           "viewing": "Viewing Request", "whatsapp": "WhatsApp", "phone": "Phone"}


def _existing(site, email, phone, listing, project):
	filters = {"account": site.account, "portal_website": site.name,
	           "creation": [">=", add_to_date(now_datetime(), hours=-24)]}
	if listing:
		filters["listing"] = listing
	elif project:
		filters["project"] = project
	rows = frappe.get_all("Marketplace Lead", filters=filters, fields=["name", "email", "phone"], limit=50)
	for r in rows:
		if (email and r.email and r.email.lower() == email.lower()) or (phone and r.phone and r.phone == phone):
			return r.name
	return None


def enquire(site, kind, full_name, email=None, phone=None, message=None, listing=None, project=None, agent=None,
            consent=0, host=None, utm=None, page_url=None, preferred_date=None, preferred_time=None):
	if kind not in SOURCES:
		kind = "contact"
	if not cint(consent):
		frappe.throw(_("Please agree to be contacted so the team can reply to you."))
	if site.status != "Active":
		frappe.throw(_("This website is not available."), frappe.DoesNotExistError)

	if listing and not listing_aggregator.includes(site, listing):
		frappe.throw(_("This property is not available."), frappe.DoesNotExistError)
	if project and not frappe.db.exists("Marketplace Project", {"name": project, "account": site.account, "is_public": 1}):
		frappe.throw(_("This project is not available."), frappe.DoesNotExistError)
	if agent and not frappe.db.exists("Marketplace Agent", {"name": agent, "account": site.account, "is_active": 1}):
		agent = None

	lead_type = "Viewing Request" if (kind == "viewing" and listing) else "Enquiry"
	full_name, email, phone = leads.clean_contact(full_name, email, phone)

	dup = _existing(site, email, phone, listing, project)
	if dup:
		note = cstr(message).strip()
		if note:
			current = frappe.db.get_value("Marketplace Lead", dup, "message") or ""
			frappe.db.set_value("Marketplace Lead", dup, "message", (current + "\n---\n" + note)[:2000],
			                    update_modified=True)
		return frappe.get_doc("Marketplace Lead", dup)

	utm = utm or {}
	lead = leads.create(
		listing=listing, project=None if listing else project,
		agent=agent or site.agent or None, account=None if (listing or project) else site.account,
		lead_type=lead_type, full_name=full_name, email=email, phone=phone, message=message, consent=consent,
		utm=utm, page_url=page_url, preferred_date=preferred_date, preferred_time=preferred_time,
		source_channel="Website")
	# the lead belongs to the website's participant even if the subject row says otherwise
	if lead.account != site.account:
		frappe.throw(_("This enquiry cannot be accepted."), frappe.PermissionError)
	frappe.db.set_value("Marketplace Lead", lead.name, {
		"portal_website": site.name, "portal_domain": cstr(host)[:140] or None, "portal_source": SOURCES[kind],
	}, update_modified=False)
	portal_analytics.track(site.name, "enquiries")
	site.log("Enquiry", message=f"{SOURCES[kind]} -> {lead.name}")
	return lead
