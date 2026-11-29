# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class MarketplaceVerificationRequest(Document):
	@frappe.whitelist()
	def mp_decide(self, decision, notes=None):
		if not {"System Manager", "Marketplace Manager", "Marketplace Moderator"} & set(frappe.get_roles()):
			frappe.throw(_("Only marketplace moderators can do this."), frappe.PermissionError)
		from thinknxg_estate_marketplace.services import verification
		verification.decide(self.name, decision, notes)
		return True
