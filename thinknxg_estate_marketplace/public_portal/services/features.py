"""What a participant website may use, from the subscription plan plus administrator overrides.

Kept apart from listing ownership and publishing permission: nothing here changes which listings
are public, only which website features (activation, domains, premium themes, branding, analytics)
a participant may use.
"""

import frappe
from frappe.utils import cint

from thinknxg_estate_marketplace.services import entitlements

TRI = {"Granted": 1, "Blocked": 0}


def _flag(site, plan_value, override_field):
	override = site.get(override_field) or "Plan Default"
	return TRI[override] if override in TRI else cint(plan_value)


def get(site):
	"""Feature flags and limits of a Participant Website (a document)."""
	ent = entitlements.get(site.account)
	allowed = cint(ent.get("portal_website")) and ent.account_status == "Active"
	max_domains = cint(site.override_max_domains) or cint(ent.get("portal_max_domains"))
	return frappe._dict(
		website=bool(allowed),
		customization=bool(allowed and _flag(site, ent.get("portal_customization"), "customization_override")),
		premium_themes=bool(allowed and _flag(site, ent.get("portal_premium_themes"), "premium_themes_override")),
		analytics=bool(allowed and _flag(site, ent.get("portal_analytics"), "analytics_override")),
		max_domains=max_domains if allowed else 0,
		custom_domains=bool(allowed and max_domains > 0),
		plan=ent.get("plan_name"),
	)


def assert_feature(site, feature, label=None):
	from frappe import _
	if not get(site).get(feature):
		frappe.throw(_("{0} is not included in your subscription.").format(label or feature.replace("_", " ").title()),
		             entitlements.FeatureNotIncluded)
