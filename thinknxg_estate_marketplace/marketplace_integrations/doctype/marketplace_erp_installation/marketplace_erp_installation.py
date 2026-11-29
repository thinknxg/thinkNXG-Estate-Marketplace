# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class MarketplaceERPInstallation(Document):
	def validate(self):
		if self.is_new() and not self.installation_id:
			frappe.throw(_("Create ERP installations from the account's portal (or the integration API), "
			               "so that credentials are generated securely."))

	@frappe.whitelist()
	def mp_set_status(self, status):
		if not {"System Manager", "Marketplace Manager"} & set(frappe.get_roles()):
			frappe.throw(_("Not permitted"), frappe.PermissionError)
		from thinknxg_estate_marketplace.services import integrations
		integrations.set_status(self.name, status)
		return status
