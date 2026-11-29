"""Verification of accounts, agents and listings.

The publisher submits documents (stored as private files); a moderator approves or rejects.
Badges appear only after approval: the verification fields are read-only and set here.
Automated checks run at submission and are shown to the moderator; they never approve anything
on their own.
"""

from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils import cstr, now_datetime

PARTIES = ("Marketplace Account", "Marketplace Agent", "Marketplace Property Listing")


def _party_account(party_type, party):
	if party_type == "Marketplace Account":
		return party
	return frappe.db.get_value(party_type, party, "account")


def automated_checks(party_type, party):
	checks = []
	if party_type == "Marketplace Account":
		acc = frappe.db.get_value("Marketplace Account", party,
		                          ["account_type", "registration_number", "license_number", "email", "website",
		                           "phone"], as_dict=True)
		checks.append(("Registration number given", bool(acc.registration_number) or acc.account_type == "Individual"))
		if acc.account_type in ("Agency", "Broker"):
			checks.append(("Brokerage licence given", bool(acc.license_number)))
		if acc.website and acc.email and "@" in acc.email:
			domain = urlparse(acc.website if "://" in acc.website else "https://" + acc.website).hostname or ""
			checks.append(("Email domain matches website", acc.email.split("@")[1].lower() in domain.lower()))
		checks.append(("Phone number given", bool(acc.phone)))
	elif party_type == "Marketplace Agent":
		agent = frappe.db.get_value("Marketplace Agent", party, ["license_number", "photo", "phone"], as_dict=True)
		checks += [("Licence number given", bool(agent.license_number)), ("Photo given", bool(agent.photo)),
		           ("Phone given", bool(agent.phone))]
	else:
		l = frappe.db.get_value("Marketplace Property Listing", party, ["permit_number", "is_suspicious", "duplicate_of"],
		                        as_dict=True)
		checks += [("Advertising permit given", bool(l.permit_number)), ("No fraud signals", not l.is_suspicious),
		           ("Not a duplicate", not l.duplicate_of)]
	return "\n".join(f"{'PASS' if ok else 'CHECK'} · {label}" for label, ok in checks)


def submit(account, party_type, party, documents, notes=None, user=None):
	if party_type not in PARTIES:
		frappe.throw(_("Unknown verification type."))
	if _party_account(party_type, party) != account:
		frappe.throw(_("You can only verify your own records."), frappe.PermissionError)
	if not documents:
		frappe.throw(_("Attach at least one document."))
	if frappe.db.exists("Marketplace Verification Request", {"party_type": party_type, "party": party,
	                                                         "status": ["in", ("Pending",
	                                                                           "More Information Required")]}):
		frappe.throw(_("A verification request is already open for this record."))
	req = frappe.get_doc({
		"doctype": "Marketplace Verification Request", "party_type": party_type, "party": party, "account": account,
		"status": "Pending", "submitted_by": user or frappe.session.user, "submitted_on": now_datetime(),
		"documents": documents, "applicant_notes": cstr(notes)[:1000],
		"automated_checks": automated_checks(party_type, party),
	})
	req.insert(ignore_permissions=True)
	_set_party(party_type, party, "Pending")
	return req.name


def _set_party(party_type, party, status):
	if party_type == "Marketplace Property Listing":
		frappe.db.set_value(party_type, party, {"verification_status": status,
		                                        "is_verified": 1 if status == "Verified" else 0})
	elif party_type == "Marketplace Account":
		values = {"verification_status": status}
		if status == "Verified":
			values.update(verified_on=now_datetime(), verified_by=frappe.session.user)
		frappe.db.set_value(party_type, party, values)
	else:
		frappe.db.set_value(party_type, party, "verification_status", status)


def decide(request, decision, notes=None, reviewer=None):
	if decision not in ("Approved", "Rejected", "More Information Required"):
		frappe.throw(_("Unknown decision."))
	req = frappe.get_doc("Marketplace Verification Request", request)
	if req.status not in ("Pending", "More Information Required"):
		frappe.throw(_("This request was already decided."))
	if decision != "Approved" and not cstr(notes).strip():
		frappe.throw(_("Explain what is missing or why it was rejected."))
	req.status = decision
	req.reviewer_notes = notes
	req.reviewed_by = reviewer or frappe.session.user
	req.reviewed_on = now_datetime()
	req.save(ignore_permissions=True)
	party_status = {"Approved": "Verified", "Rejected": "Rejected", "More Information Required": "Pending"}[decision]
	_set_party(req.party_type, req.party, party_status)
	if req.party_type == "Marketplace Account" and decision == "Approved":
		# verified accounts' listings show the badge
		frappe.db.sql("""UPDATE `tabMarketplace Property Listing` SET is_verified = 1, verification_status = 'Verified'
			WHERE account = %s AND verification_status != 'Rejected'""", req.party)
	from thinknxg_estate_marketplace.services import notifications, search
	search.invalidate_cache()
	emails, users = notifications.account_contacts(req.account)
	notifications.notify("Verification Decision", emails, {"status": decision.lower(), "party": req.party,
	                                                       "notes": notes or ""},
	                     users=users, reference=(req.doctype, req.name))
	return req
