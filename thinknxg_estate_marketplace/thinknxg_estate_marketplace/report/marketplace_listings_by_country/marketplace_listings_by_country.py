import frappe
from frappe import _


def execute(filters=None):
	rows = frappe.db.sql("""SELECT country, city_name city,
		SUM(is_public) live, SUM(status = 'Pending Review') pending, SUM(transaction_type = 'Sale') for_sale,
		SUM(transaction_type != 'Sale') for_rent, SUM(featured_level > 0 AND is_public) featured,
		COUNT(DISTINCT account) publishers, SUM(view_count) views, SUM(lead_count) leads
		FROM `tabMarketplace Property Listing` GROUP BY country, city_name ORDER BY live DESC""", as_dict=True)
	cols = [("country", _("Country"), "Link", "Country", 130), ("city", _("City"), "Data", None, 130),
	        ("live", _("Live"), "Int", None, 80), ("pending", _("Pending"), "Int", None, 80),
	        ("for_sale", _("For sale"), "Int", None, 80), ("for_rent", _("For rent / lease"), "Int", None, 110),
	        ("featured", _("Featured"), "Int", None, 80), ("publishers", _("Publishers"), "Int", None, 90),
	        ("views", _("Views"), "Int", None, 90), ("leads", _("Leads"), "Int", None, 80)]
	columns = [{"fieldname": f, "label": l, "fieldtype": t, "options": o, "width": w} for f, l, t, o, w in cols]
	chart = {"data": {"labels": [r.country or "-" for r in rows[:12]], "datasets": [{"name": _("Live"),
	         "values": [r.live for r in rows[:12]]}]}, "type": "bar"}
	return columns, rows, None, chart
