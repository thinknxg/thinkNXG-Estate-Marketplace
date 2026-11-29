import frappe
from frappe import _


def execute(filters=None):
	rows = frappe.db.sql("""SELECT p.name, p.placement, p.subject, a.account_name account, p.status, p.start_on, p.end_on,
		p.funded_by, p.credits_used, p.impressions, p.clicks, p.leads,
		ROUND(100 * p.clicks / NULLIF(p.impressions, 0), 2) ctr, ROUND(100 * p.leads / NULLIF(p.clicks, 0), 2) cvr
		FROM `tabMarketplace Promotion` p JOIN `tabMarketplace Account` a ON a.name = p.account
		ORDER BY p.start_on DESC LIMIT 2000""", as_dict=True)
	cols = [("name", _("Promotion"), "Link", "Marketplace Promotion", 120), ("placement", _("Placement"), "Data", None, 150),
	        ("subject", _("Promoted"), "Data", None, 120), ("account", _("Account"), "Data", None, 170),
	        ("status", _("Status"), "Data", None, 80), ("start_on", _("From"), "Datetime", None, 140),
	        ("end_on", _("Until"), "Datetime", None, 140), ("funded_by", _("Paid by"), "Data", None, 90),
	        ("credits_used", _("Credits"), "Int", None, 70), ("impressions", _("Impressions"), "Int", None, 100),
	        ("clicks", _("Views"), "Int", None, 70), ("leads", _("Leads"), "Int", None, 70),
	        ("ctr", _("View rate %"), "Float", None, 90), ("cvr", _("Lead rate %"), "Float", None, 90)]
	return [{"fieldname": a, "label": b, "fieldtype": c, "options": d, "width": e} for a, b, c, d, e in cols], rows
