import frappe


def execute():
	"""Sites that existed before listing renewal fees: start the fee at the stock value and take the tax
	country from the default country, so renewals open checkout and orders carry the company's tax."""
	if not frappe.db.exists("Singles", {"doctype": "Marketplace Settings", "field": "listing_renewal_fee"}):
		frappe.db.set_single_value("Marketplace Settings", "listing_renewal_fee", 5)
	if not frappe.db.get_single_value("Marketplace Settings", "tax_country"):
		country = frappe.db.get_single_value("Marketplace Settings", "default_country")
		if country:
			frappe.db.set_single_value("Marketplace Settings", "tax_country", country)
