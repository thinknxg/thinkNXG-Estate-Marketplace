# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class MarketplaceWebhookDelivery(Document):
	@frappe.whitelist()
	def mp_retry(self):
		if not {"System Manager", "Marketplace Manager", "Marketplace Support"} & set(frappe.get_roles()):
			frappe.throw(_("Not permitted"), frappe.PermissionError)
		from thinknxg_estate_marketplace.services import webhooks_out
		return webhooks_out.retry(self.name)
