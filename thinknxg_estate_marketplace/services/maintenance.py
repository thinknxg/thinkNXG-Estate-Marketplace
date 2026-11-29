"""Housekeeping: keep log tables bounded."""

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe.utils import add_days, nowdate

RETENTION = {
	"Marketplace Sync Log": 90,
	"Marketplace Recent View": 180,
	"Marketplace API Usage": 400,
}


def purge_old_logs():
	for doctype, days in RETENTION.items():
		frappe.db.sql(f"DELETE FROM `tab{doctype}` WHERE creation < %s", add_days(nowdate(), -days))
	frappe.db.sql("""DELETE FROM `tabMarketplace Webhook Delivery` WHERE status = 'Delivered'
		AND creation < %s""", add_days(nowdate(), -30))
	db_commit()
