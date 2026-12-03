"""Who a public website belongs to.

Every participant is a Marketplace Account; its type decides the kind of website. Agents are
Marketplace Agent rows of an account. Nothing is copied: the website stores only presentation
settings and points at the account (and, for agent websites, the agent).
"""

import re

import frappe
from frappe import _
from frappe.utils import cint, cstr

from thinknxg_estate_marketplace.services.accounts import slugify

WEBSITE_TYPE = {"Individual": "Agent", "Broker": "Agent", "Agency": "Agency", "Developer": "Developer",
                "ERP Customer": "ERP Customer"}
SOLO_ACCOUNTS = ("Individual", "Broker")  # an owner's own listings belong on the owner's agent website
SUBDOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def settings():
	return frappe.get_cached_doc("Public Portal Settings")


def website_type_for(account_type):
	return WEBSITE_TYPE.get(account_type)


def reserved():
	raw = settings().reserved_subdomains or ""
	return {x.strip().lower() for x in raw.splitlines() if x.strip()}


def valid_subdomain(value):
	value = cstr(value).strip().lower()
	return value if SUBDOMAIN_RE.match(value) and value not in reserved() else None


def unique_subdomain(base, exclude=None):
	base = (slugify(base, "site") or "site")[:50].strip("-") or "site"
	candidate, n = base, 1
	while (not valid_subdomain(candidate)
	       or frappe.db.exists("Participant Website", {"subdomain": candidate, "name": ["!=", exclude or ""]})
	       or frappe.db.exists("Public Portal Domain", {"domain": candidate + "." + (settings().root_domain or "")})):
		n += 1
		candidate = f"{base}-{n}"
	return candidate


def primary_agent(account):
	"""The agent profile that stands for the account owner (agent websites of Individual/Broker accounts)."""
	rows = frappe.get_all("Marketplace Agent", filters={"account": account, "is_active": 1}, pluck="name",
	                      order_by="creation asc", limit=1)
	return rows[0] if rows else None


def find(account, agent=None):
	filters = {"account": account}
	if agent:
		filters["agent"] = agent
	else:
		filters["agent"] = ["is", "not set"]
	return frappe.db.get_value("Participant Website", filters)


def ensure_website(account, agent=None):
	"""The account's website (or the given agent's), created as a Draft on first use."""
	acc = frappe.db.get_value(
		"Marketplace Account", account,
		["name", "account_name", "account_type", "slug", "logo", "cover_image", "about", "email", "phone",
		 "whatsapp", "address", "status"], as_dict=True)
	if not acc or acc.status != "Active":
		frappe.throw(_("This account cannot have a public website."), frappe.PermissionError)
	wtype = website_type_for(acc.account_type)
	if not wtype:
		frappe.throw(_("This account type cannot have a public website."), frappe.PermissionError)

	agent_row = None
	if wtype == "Agent":
		agent = agent or primary_agent(account)
		if not agent:
			frappe.throw(_("Add an agent profile before creating an agent website."))
	if agent:
		agent_row = frappe.db.get_value("Marketplace Agent", {"name": agent, "account": account, "is_active": 1},
		                                ["name", "full_name", "photo", "email", "phone", "whatsapp", "bio",
		                                 "designation", "slug"], as_dict=True)
		if not agent_row:
			frappe.throw(_("Agent not found."), frappe.DoesNotExistError)
		wtype = "Agent"

	existing = find(account, agent_row.name if agent_row else None)
	if existing:
		return frappe.get_doc("Participant Website", existing)

	title = agent_row.full_name if agent_row else acc.account_name
	theme = default_theme(wtype)
	doc = frappe.get_doc({
		"doctype": "Participant Website", "account": account, "agent": agent_row.name if agent_row else None,
		"website_type": wtype, "status": "Draft", "website_name": title,
		"subdomain": unique_subdomain((agent_row.slug if agent_row else None) or acc.slug or title),
		"theme": theme, "tagline": (agent_row.designation if agent_row else None),
		"logo": (agent_row.photo if agent_row else acc.logo), "banner_image": acc.cover_image,
		"about": (agent_row.bio if agent_row else acc.about),
		"contact_email": (agent_row.email if agent_row else None) or acc.email,
		"contact_phone": (agent_row.phone if agent_row else None) or acc.phone,
		"contact_whatsapp": (agent_row.whatsapp if agent_row else None) or acc.whatsapp,
		"contact_address": acc.address,
		"hero_heading": title,
	})
	if theme:
		t = frappe.db.get_value("Public Portal Theme", theme, ["default_primary", "default_secondary", "default_font"],
		                        as_dict=True)
		doc.primary_color, doc.secondary_color, doc.font_family = t.default_primary, t.default_secondary, t.default_font
	doc.insert(ignore_permissions=True)
	return doc


def default_theme(wtype):
	"""The free theme made for this kind of website; else the settings default; else a theme for every kind."""
	rows = frappe.get_all("Public Portal Theme", filters={"is_active": 1, "is_premium": 0, "website_type": wtype},
	                      pluck="name", order_by="creation asc", limit=1)
	if rows:
		return rows[0]
	pick = settings().default_theme
	if pick and frappe.db.get_value("Public Portal Theme", pick, "website_type") in ("All", wtype):
		return pick
	rows = frappe.get_all("Public Portal Theme", filters={"is_active": 1, "is_premium": 0, "website_type": "All"},
	                      pluck="name", order_by="creation asc", limit=1)
	return rows[0] if rows else None


def websites_of(account):
	return frappe.get_all("Participant Website", filters={"account": account},
	                      fields=["name", "website_name", "website_type", "status", "subdomain", "agent"],
	                      order_by="creation asc")


def context(site):
	"""Account and agent rows a website renders from."""
	acc = frappe.db.get_value(
		"Marketplace Account", site.account,
		["name", "account_name", "account_type", "slug", "logo", "cover_image", "about", "email", "phone", "whatsapp",
		 "website", "address", "license_number", "established_year", "verification_status", "status"], as_dict=True)
	agent = frappe.db.get_value(
		"Marketplace Agent", site.agent,
		["name", "full_name", "photo", "designation", "bio", "languages", "license_number", "years_experience",
		 "specialties", "email", "phone", "whatsapp", "verification_status", "slug", "is_active", "public_profile"],
		as_dict=True) if site.agent else None
	return acc, agent


def is_servable(site):
	"""A website is public only while it is Active and its account may still be shown."""
	if site.status != "Active":
		return False
	return bool(frappe.db.get_value("Marketplace Account", site.account, "status") == "Active")
