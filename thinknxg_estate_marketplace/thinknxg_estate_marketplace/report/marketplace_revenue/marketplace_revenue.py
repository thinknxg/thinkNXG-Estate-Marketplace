import frappe
from frappe import _
from frappe.utils import add_months, nowdate


def execute(filters=None):
	f = frappe._dict(filters or {})
	start, end = f.from_date or add_months(nowdate(), -12), f.to_date or nowdate()
	rows = frappe.db.sql("""SELECT DATE_FORMAT(paid_on, '%%Y-%%m') month, order_type, currency,
		COUNT(*) orders, SUM(subtotal - discount_amount) net, SUM(tax_amount) tax, SUM(grand_total) total
		FROM `tabMarketplace Order` WHERE status = 'Paid' AND DATE(paid_on) BETWEEN %s AND %s
		GROUP BY month, order_type, currency ORDER BY month DESC, order_type""", (start, end), as_dict=True)
	from thinknxg_estate_marketplace.services.analytics import marketplace_kpis
	k = marketplace_kpis()
	columns = [
		{"fieldname": "month", "label": _("Month"), "fieldtype": "Data", "width": 90},
		{"fieldname": "order_type", "label": _("Type"), "fieldtype": "Data", "width": 120},
		{"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "width": 80},
		{"fieldname": "orders", "label": _("Orders"), "fieldtype": "Int", "width": 80},
		{"fieldname": "net", "label": _("Net"), "fieldtype": "Currency", "options": "currency", "width": 120},
		{"fieldname": "tax", "label": _("Tax"), "fieldtype": "Currency", "options": "currency", "width": 110},
		{"fieldname": "total", "label": _("Total"), "fieldtype": "Currency", "options": "currency", "width": 120},
	]
	summary = [
		{"label": _("MRR ({0})").format(k["base_currency"]), "value": k["mrr"], "indicator": "Green"},
		{"label": _("ARR ({0})").format(k["base_currency"]), "value": k["arr"], "indicator": "Green"},
		{"label": _("Paid subscriptions"), "value": k["paid_subscriptions"], "indicator": "Blue"},
		{"label": _("Free accounts"), "value": k["free_subscriptions"], "indicator": "Grey"},
		{"label": _("Free to paid"), "value": f"{k['conversion_rate']}%", "indicator": "Blue"},
		{"label": _("Featured revenue, 30 days"), "value": k["featured_revenue_30d"], "indicator": "Orange"},
	]
	return columns, rows, None, None, summary
