# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime


class MarketplacePromotion(Document):
	def validate(self):
		if get_datetime(self.end_on) <= get_datetime(self.start_on):
			frappe.throw(_("The promotion must end after it starts."))
		if not self.status:
			self.status = "Scheduled"

	def after_insert(self):
		if self.funded_by == "Administrator":
			from thinknxg_estate_marketplace.services import promotions
			promotions.activate_and_expire(only=self.name)

	@frappe.whitelist()
	def mp_cancel(self):
		if not {"System Manager", "Marketplace Manager", "Marketplace Finance"} & set(frappe.get_roles()):
			frappe.throw(_("Not permitted"), frappe.PermissionError)
		from thinknxg_estate_marketplace.services import promotions
		promotions.cancel(self.name)
		return True
