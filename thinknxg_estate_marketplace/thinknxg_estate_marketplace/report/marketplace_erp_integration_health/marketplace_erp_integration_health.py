import frappe
from frappe import _
from frappe.utils import nowdate


def execute(filters=None):
	rows = frappe.db.sql("""SELECT i.name, i.installation_label, a.account_name account, i.site_url, i.status, i.health,
		i.last_seen_on, i.connector_version, i.consecutive_failures,
		(SELECT COUNT(*) FROM `tabMarketplace Property Listing` l WHERE l.erp_installation = i.name AND l.is_public = 1) live,
		(SELECT COALESCE(SUM(requests), 0) FROM `tabMarketplace API Usage` u WHERE u.installation = i.name AND u.usage_date = %s) requests_today,
		(SELECT COUNT(*) FROM `tabMarketplace Lead` d WHERE d.erp_installation = i.name AND d.erp_sync_status = 'Pending') leads_waiting,
		(SELECT COUNT(*) FROM `tabMarketplace Webhook Delivery` w WHERE w.installation = i.name AND w.status IN ('Failed', 'Dead')) failed
		FROM `tabMarketplace ERP Installation` i JOIN `tabMarketplace Account` a ON a.name = i.account
		ORDER BY FIELD(i.health, 'Failing', 'Degraded', 'Unknown', 'Healthy'), i.last_seen_on DESC""", nowdate(), as_dict=True)
	cols = [("name", _("Installation"), "Link", "Marketplace ERP Installation", 110), ("installation_label", _("Label"), "Data", None, 150),
	        ("account", _("Account"), "Data", None, 170), ("site_url", _("ERP site"), "Data", None, 180),
	        ("status", _("Status"), "Data", None, 80), ("health", _("Health"), "Data", None, 80),
	        ("last_seen_on", _("Last seen"), "Datetime", None, 140), ("connector_version", _("Connector"), "Data", None, 80),
	        ("live", _("Live listings"), "Int", None, 90), ("requests_today", _("Requests today"), "Int", None, 110),
	        ("leads_waiting", _("Leads waiting"), "Int", None, 100), ("failed", _("Failed deliveries"), "Int", None, 110),
	        ("consecutive_failures", _("Failures in a row"), "Int", None, 110)]
	return [{"fieldname": a, "label": b, "fieldtype": c, "options": d, "width": e} for a, b, c, d, e in cols], rows
