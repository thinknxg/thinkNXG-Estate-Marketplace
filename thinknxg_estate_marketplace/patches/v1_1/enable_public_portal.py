import frappe

from thinknxg_estate_marketplace.setup import install, seeds


def execute():
	"""Give existing plans their Public Portal entitlements (only where never set) and seed the stock themes."""
	for code, vals in seeds.PORTAL_PLAN.items():
		if frappe.db.exists("Marketplace Subscription Plan", code) and not frappe.db.get_value(
				"Marketplace Subscription Plan", code, "portal_website"):
			for k, v in vals.items():
				frappe.db.set_value("Marketplace Subscription Plan", code, k, v)
	install.seed_portal()
