"""Website analytics for the participant (plan-gated)."""

import frappe
from frappe.utils import cint

from thinknxg_estate_marketplace.public_portal.api._common import own_website
from thinknxg_estate_marketplace.public_portal.services import features, portal_analytics


@frappe.whitelist()
def summary(website, days=30):
	site, _m = own_website(website)
	features.assert_feature(site, "analytics", "Website analytics")
	data = portal_analytics.summary(site.name, min(cint(days) or 30, 365))
	leads = frappe.db.sql("""SELECT portal_source, COUNT(*) FROM `tabMarketplace Lead`
		WHERE portal_website = %s AND creation >= DATE_SUB(NOW(), INTERVAL %s DAY) GROUP BY portal_source""",
	                      (site.name, data["days"]))
	data["enquiries_by_source"] = {k or "Other": v for k, v in leads}
	return data
