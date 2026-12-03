"""Shared checks for the owner-facing Public Portal APIs."""

import frappe
from frappe import _

from thinknxg_estate_marketplace.services import accounts

ADMIN = ("Admin",)


def member_for(account=None, admin=False):
	return accounts.require_member(account, roles=ADMIN if admin else accounts.WRITE_ROLES)


def own_website(website, account=None, admin=False):
	"""Participant Website the current member may manage, or raise. Agents see only their own website."""
	site = frappe.get_doc("Participant Website", website)
	member = member_for(account or site.account, admin=admin)
	if site.account != member.account:
		frappe.throw(_("Not found"), frappe.DoesNotExistError)
	if member.member_role == "Agent" and (not site.agent or site.agent != member.agent):
		frappe.throw(_("You can only manage your own website."), frappe.PermissionError)
	return site, member
