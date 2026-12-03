"""Subscription entitlements, enforced on the server.

`get(account)` returns what an account may do right now: the plan of its live subscription (or the
free plan when it has none), with administrator overrides and publishing permission applied.
Every write path that consumes a quota (publishing, renewing, adding agents, connecting an ERP,
API calls, spending credits) calls into this module. Nothing here trusts the client.
"""

import frappe
from frappe import _

from thinknxg_estate_marketplace.utils import request_cache
from frappe.utils import cint, getdate, nowdate

LIVE_SUBSCRIPTION = ("Trial", "Active", "Past Due", "Grace")
QUOTA_STATUSES = ("Published", "Pending Review")

PLAN_FIELDS = (
	"plan_name", "is_free", "unlimited_listings", "max_active_listings", "listing_duration_days",
	"max_media_per_listing", "featured_credits_per_cycle", "priority_boost", "lead_visibility", "analytics_level",
	"max_agents", "max_branches", "team_management", "lead_distribution", "agent_profile_promotion",
	"erp_integration", "api_access", "bulk_publish", "max_erp_installations", "api_requests_per_day",
	"sync_interval_minutes", "max_connected_agencies", "portal_website", "portal_customization",
	"portal_premium_themes", "portal_analytics", "portal_max_domains",
)

NO_PLAN = frappe._dict(
	plan=None, plan_name=None, is_free=1, unlimited_listings=0, max_active_listings=0, listing_duration_days=30,
	max_media_per_listing=5, featured_credits_per_cycle=0, priority_boost=0, lead_visibility="Limited",
	analytics_level="Basic", max_agents=1, max_branches=0, team_management=0, lead_distribution=0,
	agent_profile_promotion=0, erp_integration=0, api_access=0, bulk_publish=0, max_erp_installations=0,
	api_requests_per_day=0, sync_interval_minutes=60, max_connected_agencies=0, portal_website=0, portal_customization=0,
	portal_premium_themes=0, portal_analytics=0, portal_max_domains=0,
)


class QuotaExceeded(frappe.ValidationError):
	http_status_code = 402


class FeatureNotIncluded(frappe.PermissionError):
	http_status_code = 402


def live_subscription(account):
	"""The account's subscription that is currently in force, or None."""
	rows = frappe.get_all(
		"Marketplace Subscription",
		filters={"account": account, "status": ["in", LIVE_SUBSCRIPTION]},
		fields=["name", "plan", "status", "current_period_end", "grace_until", "billing_cycle"],
		order_by="creation desc", limit=1)
	return rows[0] if rows else None


def get(account, use_cache=True):
	"""Entitlements of an account as a frappe._dict."""
	cache = request_cache.store("entitlements")
	if use_cache and account in cache:
		return cache[account]

	acc = frappe.db.get_value(
		"Marketplace Account", account,
		["status", "publishing_permission", "override_max_listings", "override_featured_credits",
		 "override_api_requests", "override_max_agents", "override_max_installations", "account_type"],
		as_dict=True)
	if not acc:
		frappe.throw(_("Account {0} not found.").format(account), frappe.DoesNotExistError)

	sub = live_subscription(account)
	plan_name = sub.plan if sub else frappe.db.get_single_value("Marketplace Settings", "free_plan")
	ent = frappe._dict(NO_PLAN)
	if plan_name:
		plan = frappe.db.get_value("Marketplace Subscription Plan", plan_name, PLAN_FIELDS, as_dict=True)
		if plan:
			ent.update(plan)
			ent.plan = plan_name
	ent.subscription = sub.name if sub else None
	ent.subscription_status = sub.status if sub else None
	ent.account_status = acc.status
	ent.account_type = acc.account_type

	# administrator overrides (0 = use the plan)
	for override, field in (("override_max_listings", "max_active_listings"),
	                        ("override_featured_credits", "featured_credits_per_cycle"),
	                        ("override_api_requests", "api_requests_per_day"),
	                        ("override_max_agents", "max_agents"),
	                        ("override_max_installations", "max_erp_installations")):
		if cint(acc.get(override)) > 0:
			ent[field] = cint(acc.get(override))
			if field == "max_active_listings":
				ent.unlimited_listings = 0

	ent.publishing_permission = acc.publishing_permission or "Plan Default"
	if ent.publishing_permission == "Granted":
		ent.erp_integration = 1
		ent.api_access = 1
		ent.max_erp_installations = max(cint(ent.max_erp_installations), 1)
		ent.api_requests_per_day = max(cint(ent.api_requests_per_day), 1000)
	ent.can_publish = acc.status == "Active" and ent.publishing_permission != "Blocked"
	cache[account] = ent
	return ent


def clear_cache(account=None):
	cache = request_cache.store("entitlements")
	if account:
		cache.pop(account, None)
	else:
		cache.clear()


def active_listing_count(account, exclude=None):
	filters = {"account": account, "status": ["in", QUOTA_STATUSES]}
	if exclude:
		filters["name"] = ["!=", exclude]
	return frappe.db.count("Marketplace Property Listing", filters)


def listing_quota(account):
	ent = get(account)
	used = active_listing_count(account)
	limit = None if ent.unlimited_listings else cint(ent.max_active_listings)
	return {"used": used, "limit": limit, "remaining": None if limit is None else max(limit - used, 0)}


def assert_can_publish(account, listing=None):
	"""Raise unless the account may put one more listing (or `listing`) live."""
	ent = get(account)
	if ent.account_status != "Active":
		frappe.throw(_("This account is suspended, so its listings cannot be published."), frappe.PermissionError)
	if ent.publishing_permission == "Blocked":
		frappe.throw(_("Publishing has been disabled for this account. Please contact marketplace support."),
		             frappe.PermissionError)
	if ent.unlimited_listings:
		return ent
	used = active_listing_count(account, exclude=listing)
	if used >= cint(ent.max_active_listings):
		raise QuotaExceeded(
			_("Your plan allows {0} active listings and you have {1}. Upgrade your plan or unpublish a listing.")
			.format(cint(ent.max_active_listings), used))
	return ent


def assert_feature(account, feature, label=None):
	ent = get(account)
	if not cint(ent.get(feature)):
		raise FeatureNotIncluded(
			_("{0} is not included in your current plan.").format(label or feature.replace("_", " ").title()))
	return ent


def credit_balance(account):
	return cint(frappe.db.sql(
		"SELECT COALESCE(SUM(credits), 0) FROM `tabMarketplace Featured Credit Entry` WHERE account = %s",
		account)[0][0])


def add_credits(account, credits, entry_type, reference_doctype=None, reference_name=None, expires_on=None,
                remarks=None):
	if not cint(credits):
		return None
	entry = frappe.get_doc({
		"doctype": "Marketplace Featured Credit Entry", "account": account, "credits": cint(credits),
		"entry_type": entry_type, "posting_date": frappe.utils.now_datetime(),
		"reference_doctype": reference_doctype, "reference_name": reference_name, "expires_on": expires_on,
		"remarks": remarks,
	})
	entry.insert(ignore_permissions=True)
	return entry.name


def spend_credits(account, credits, reference_doctype, reference_name, remarks=None):
	"""Spend credits atomically (the account row is locked so two requests cannot overspend)."""
	credits = cint(credits)
	if credits <= 0:
		frappe.throw(_("Nothing to spend."))
	frappe.db.sql("SELECT name FROM `tabMarketplace Account` WHERE name = %s FOR UPDATE", account)
	balance = credit_balance(account)
	if balance < credits:
		raise QuotaExceeded(_("This needs {0} featured credits and you have {1}.").format(credits, balance))
	return add_credits(account, -credits, "Spend", reference_doctype, reference_name, remarks=remarks)


def expire_credits(today=None):
	"""Post an Expiry entry for the unspent part of every grant that expired.

	Spends consume the earliest-expiring credits first (grants without an expiry last), so the
	unspent part of a grant is what remains after earlier grants absorbed the spends."""
	today = getdate(today or nowdate())
	accounts = frappe.get_all("Marketplace Featured Credit Entry",
	                          filters={"credits": [">", 0], "expires_on": ["<", today], "expiry_processed": 0},
	                          pluck="account", distinct=True)
	for account in accounts:
		frappe.db.sql("SELECT name FROM `tabMarketplace Account` WHERE name = %s FOR UPDATE", account)
		entries = frappe.get_all("Marketplace Featured Credit Entry", filters={"account": account},
		                         fields=["name", "credits", "expires_on", "expiry_processed", "entry_type"],
		                         order_by="posting_date asc")
		consumed = -sum(e.credits for e in entries if e.credits < 0 and e.entry_type != "Expiry")
		expired_already = -sum(e.credits for e in entries if e.entry_type == "Expiry")
		consumed += expired_already
		grants = sorted([e for e in entries if e.credits > 0],
		                key=lambda e: (e.expires_on is None, e.expires_on or today))
		for g in grants:
			take = min(g.credits, consumed)
			consumed -= take
			remaining = g.credits - take
			if g.expires_on and getdate(g.expires_on) < today and not g.expiry_processed:
				if remaining > 0:
					add_credits(account, -remaining, "Expiry", "Marketplace Featured Credit Entry", g.name,
					            remarks=_("Unused credits expired"))
					consumed += remaining  # the expiry absorbed them; later grants are unaffected
				frappe.db.set_value("Marketplace Featured Credit Entry", g.name, "expiry_processed", 1)


def snapshot(account):
	"""What the portal shows about the plan (safe to send to the client)."""
	ent = get(account)
	quota = listing_quota(account)
	return {
		"plan": ent.plan, "plan_name": ent.plan_name, "is_free": cint(ent.is_free),
		"subscription": ent.subscription, "subscription_status": ent.subscription_status,
		"listings": quota, "featured_credits": credit_balance(account),
		"listing_duration_days": cint(ent.listing_duration_days), "max_media_per_listing": cint(ent.max_media_per_listing),
		"max_agents": cint(ent.max_agents), "team_management": cint(ent.team_management),
		"lead_visibility": ent.lead_visibility, "analytics_level": ent.analytics_level,
		"erp_integration": cint(ent.erp_integration), "api_access": cint(ent.api_access),
		"bulk_publish": cint(ent.bulk_publish), "max_erp_installations": cint(ent.max_erp_installations),
		"api_requests_per_day": cint(ent.api_requests_per_day), "sync_interval_minutes": cint(ent.sync_interval_minutes),
		"lead_distribution": cint(ent.lead_distribution), "can_publish": bool(ent.can_publish),
		"publishing_permission": ent.publishing_permission,
	}
