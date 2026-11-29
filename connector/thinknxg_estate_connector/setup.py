"""Install: custom fields on RE Lead (owned by thinkNXG Estate, added here as Custom Fields so the
Estate app itself is not modified) and the marketplace lead source."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

SOURCE = "thinkNXG Marketplace"


def after_install():
	create_custom_fields({
		"RE Lead": [
			{"fieldname": "marketplace_section", "fieldtype": "Section Break", "label": "Marketplace",
			 "insert_after": "notes", "collapsible": 1},
			{"fieldname": "marketplace_lead_uid", "fieldtype": "Data", "label": "Marketplace Lead UID",
			 "insert_after": "marketplace_section", "read_only": 1, "search_index": 1},
			{"fieldname": "marketplace_listing_url", "fieldtype": "Data", "label": "Marketplace Listing",
			 "insert_after": "marketplace_lead_uid", "read_only": 1, "options": "URL"},
		],
	}, update=True)
	if frappe.db.exists("DocType", "Lead Source RE") and not frappe.db.exists("Lead Source RE", SOURCE):
		frappe.get_doc({"doctype": "Lead Source RE", "source_name": SOURCE}).insert(ignore_permissions=True)
	s = frappe.get_single("Marketplace Connector Settings")
	if not s.lead_source and frappe.db.exists("Lead Source RE", SOURCE):
		s.lead_source = SOURCE
		s.flags.ignore_permissions = True
		s.save(ignore_permissions=True)
