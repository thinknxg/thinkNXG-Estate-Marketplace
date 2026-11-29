"""Row-level permission hooks (defence in depth).

Marketplace staff (Manager, Moderator, Finance, Support) are governed by their role permissions.
Anyone else who somehow holds DocType access sees only rows of accounts they belong to, or their
own wishlist / saved searches / recent views.
"""

import frappe

from thinknxg_estate_marketplace.services.accounts import account_names, is_staff


def _in(values):
	if not values:
		return "('')"
	return "(" + ", ".join(frappe.db.escape(v) for v in values) + ")"


def account_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_staff(user):
		return ""
	return f"`tab{doctype}`.`account` in {_in(account_names(user))}"


def account_doc_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_staff(user):
		return ""
	return f"`tabMarketplace Account`.`name` in {_in(account_names(user))}"


def own_user_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_staff(user):
		return ""
	return f"`tab{doctype}`.`user` = {frappe.db.escape(user)}"


def has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if is_staff(user):
		return None  # role permissions decide
	if doc.doctype == "Marketplace Account":
		return doc.name in account_names(user)
	if doc.meta.has_field("account"):
		return doc.get("account") in account_names(user)
	if doc.meta.has_field("user"):
		return doc.get("user") == user
	return False
