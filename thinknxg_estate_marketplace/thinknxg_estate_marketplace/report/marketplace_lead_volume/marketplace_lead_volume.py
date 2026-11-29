import frappe
from frappe import _
from frappe.utils import add_days, nowdate


def execute(filters=None):
	f = frappe._dict(filters or {})
	start = f.from_date or add_days(nowdate(), -30)
	rows = frappe.db.sql("""SELECT DATE(l.creation) day, a.account_name account, l.lead_type, COUNT(*) leads,
		SUM(l.status = 'Won') won, SUM(l.erp_sync_status = 'Synced') erp_synced, SUM(l.erp_sync_status = 'Failed') erp_failed
		FROM `tabMarketplace Lead` l JOIN `tabMarketplace Account` a ON a.name = l.account
		WHERE DATE(l.creation) >= %s GROUP BY day, account, l.lead_type ORDER BY day DESC""", start, as_dict=True)
	cols = [("day", _("Date"), "Date", 100), ("account", _("Publisher"), "Data", 200), ("lead_type", _("Type"), "Data", 130),
	        ("leads", _("Leads"), "Int", 80), ("won", _("Won"), "Int", 70), ("erp_synced", _("Sent to ERP"), "Int", 100),
	        ("erp_failed", _("ERP delivery failed"), "Int", 130)]
	return [{"fieldname": a, "label": b, "fieldtype": c, "width": d} for a, b, c, d in cols], rows
