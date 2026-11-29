"""Marketplace accounts and membership.

A Marketplace Account is the unit of ownership, billing and data isolation: an individual owner,
an agency, a developer, a broker or a thinkNXG Estate ERP customer. Users belong to accounts
through the Members table with one of three roles:

- Admin: everything, including billing, team and integrations;
- Agent: listings and leads (only their own leads when the account distributes leads);
- Viewer: read-only.

Every portal API resolves the account from the session with `require_member`, never from a value
the client sends without checking membership.
"""

import re

import frappe
from frappe import _
from frappe.utils import cint, cstr, random_string, validate_email_address

from thinknxg_estate_marketplace.utils import request_cache

STAFF_ROLES = frozenset({"System Manager", "Marketplace Manager", "Marketplace Moderator", "Marketplace Finance",
                         "Marketplace Support"})
MEMBER_ROLE = "Marketplace Member"
WRITE_ROLES = ("Admin", "Agent")


def is_staff(user=None):
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	if user == "Guest":
		return False
	return bool(STAFF_ROLES & set(frappe.get_roles(user)))


def is_manager(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or bool({"System Manager", "Marketplace Manager"} & set(frappe.get_roles(user)))


def memberships(user=None):
	"""[{account, member_role, agent, account_type, status, account_name}] for the user, cached per request."""
	user = user or frappe.session.user
	if user == "Guest":
		return []
	cache = request_cache.store("memberships")
	if user not in cache:
		cache[user] = frappe.db.sql(
			"""SELECT m.parent AS account, m.member_role, m.agent, a.account_type, a.status, a.account_name
			FROM `tabMarketplace Account Member` m
			JOIN `tabMarketplace Account` a ON a.name = m.parent
			WHERE m.parenttype = 'Marketplace Account' AND m.user = %s AND a.status != 'Closed'
			ORDER BY a.creation ASC""",
			user, as_dict=True)
	return cache[user]


def clear_membership_cache():
	request_cache.clear("memberships")


def account_names(user=None):
	return [m.account for m in memberships(user)]


def require_member(account=None, roles=WRITE_ROLES, allow_suspended=False):
	"""The membership row of the current user for `account` (or their first account), or raise.

	roles: member roles allowed for this action. Staff are not members; staff tools use desk forms.
	"""
	rows = memberships()
	if not rows:
		frappe.throw(_("Create a business account to use this feature."), frappe.PermissionError)
	if account:
		row = next((m for m in rows if m.account == account), None)
		if not row:
			frappe.throw(_("You are not a member of this account."), frappe.PermissionError)
	else:
		row = rows[0]
	if roles and row.member_role not in roles:
		frappe.throw(_("Your role in this account does not allow this action."), frappe.PermissionError)
	if row.status == "Suspended" and not allow_suspended:
		frappe.throw(_("This account is suspended. Please contact marketplace support."), frappe.PermissionError)
	return row


def slugify(text, fallback="item"):
	text = cstr(text).strip().lower()
	text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
	text = re.sub(r"[\s_-]+", "-", text).strip("-")
	return text[:80] or fallback


def unique_slug(doctype, base, fieldname="slug", exclude=None):
	base = slugify(base)
	slug, n = base, 1
	while True:
		filters = {fieldname: slug}
		if exclude:
			filters["name"] = ["!=", exclude]
		if not frappe.db.exists(doctype, filters):
			return slug
		n += 1
		slug = f"{base}-{n}"


def ensure_website_user(email, full_name=None, send_welcome=True):
	"""Return the user for `email`, creating a website user (who sets a password from the welcome
	email) if needed."""
	email = cstr(email).strip().lower()
	if not validate_email_address(email):
		frappe.throw(_("Please enter a valid email address."))
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		first, _sep, last = cstr(full_name or email.split("@")[0]).strip().partition(" ")
		user = frappe.get_doc({
			"doctype": "User", "email": email, "first_name": first[:140] or email, "last_name": last[:140],
			"user_type": "Website User", "send_welcome_email": 1 if send_welcome else 0,
		})
		user.flags.ignore_permissions = True
		user.insert(ignore_permissions=True)
	if MEMBER_ROLE not in frappe.get_roles(user.name):
		user.add_roles(MEMBER_ROLE)
	return user.name


def create_account(user, account_name, account_type, country=None, phone=None, email=None, **extra):
	"""Create an account owned by `user` and start it on the free plan."""
	if account_type not in ("Individual", "Agency", "Developer", "ERP Customer", "Broker"):
		frappe.throw(_("Choose a valid account type."))
	account_name = frappe.utils.strip_html(cstr(account_name)).strip()[:140]
	if not account_name:
		frappe.throw(_("Account name is required."))
	allowed = {"whatsapp", "website", "registration_number", "license_number", "about", "location",
	           "billing_name", "billing_address", "billing_tax_id", "tax_id"}
	doc = frappe.get_doc({
		"doctype": "Marketplace Account", "account_name": account_name, "account_type": account_type,
		"primary_user": user, "email": email or user, "phone": phone, "country": country,
		"status": "Active", "verification_status": "Unverified",
		"members": [{"user": user, "member_role": "Admin"}],
		**{k: v for k, v in extra.items() if k in allowed and v},
	})
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	if MEMBER_ROLE not in frappe.get_roles(user):
		frappe.get_doc("User", user).add_roles(MEMBER_ROLE)
	if account_type in ("Individual", "Broker"):
		# an individual publisher is also their own agent, so their listings show a contact person
		agent = create_agent(doc.name, full_name=frappe.db.get_value("User", user, "full_name") or account_name,
		                     user=user, email=email or user, phone=phone, check_quota=False)
		doc.reload()
		doc.members[0].agent = agent
		doc.save(ignore_permissions=True)
	from thinknxg_estate_marketplace.services import subscriptions
	subscriptions.start_free(doc.name)
	clear_membership_cache()
	return doc.name


def create_agent(account, full_name, user=None, email=None, phone=None, whatsapp=None, designation=None,
                 branch=None, check_quota=True):
	if check_quota:
		from thinknxg_estate_marketplace.services import entitlements
		ent = entitlements.get(account)
		used = frappe.db.count("Marketplace Agent", {"account": account, "is_active": 1})
		if used >= max(cint(ent.max_agents), 1):
			raise entitlements.QuotaExceeded(
				_("Your plan allows {0} active agents. Upgrade to add more.").format(max(cint(ent.max_agents), 1)))
	if branch and frappe.db.get_value("Marketplace Agency Branch", branch, "account") != account:
		frappe.throw(_("That branch belongs to another account."), frappe.PermissionError)
	agent = frappe.get_doc({
		"doctype": "Marketplace Agent", "account": account, "full_name": cstr(full_name).strip()[:140],
		"user": user, "email": email, "phone": phone, "whatsapp": whatsapp or phone, "designation": designation,
		"branch": branch, "is_active": 1, "verification_status": "Unverified",
	})
	agent.insert(ignore_permissions=True)
	return agent.name


def invite_member(account, email, full_name, member_role="Agent", phone=None, designation=None, branch=None):
	"""Add a team member (creating their website user and agent profile). Admins only, quota checked."""
	if member_role not in ("Admin", "Agent", "Viewer"):
		frappe.throw(_("Choose a valid team role."))
	from thinknxg_estate_marketplace.services import entitlements
	ent = entitlements.get(account)
	if not ent.team_management and member_role != "Viewer":
		raise entitlements.QuotaExceeded(_("Team management is not included in your plan."))
	user = ensure_website_user(email, full_name)
	doc = frappe.get_doc("Marketplace Account", account)
	if any(m.user == user for m in doc.members):
		frappe.throw(_("{0} is already a member of this account.").format(email))
	agent = None
	if member_role in ("Admin", "Agent"):
		agent = frappe.db.get_value("Marketplace Agent", {"account": account, "user": user}) or create_agent(
			account, full_name, user=user, email=user, phone=phone, designation=designation, branch=branch)
	doc.append("members", {"user": user, "member_role": member_role, "agent": agent})
	doc.save(ignore_permissions=True)
	clear_membership_cache()
	return {"user": user, "agent": agent}


def remove_member(account, user):
	doc = frappe.get_doc("Marketplace Account", account)
	if user == doc.primary_user:
		frappe.throw(_("The account owner cannot be removed."))
	for row in list(doc.members):
		if row.user == user:
			if row.agent:
				frappe.db.set_value("Marketplace Agent", row.agent, "is_active", 0)
			doc.remove(row)
	doc.save(ignore_permissions=True)
	clear_membership_cache()


def new_secret(length=40):
	return random_string(length)
