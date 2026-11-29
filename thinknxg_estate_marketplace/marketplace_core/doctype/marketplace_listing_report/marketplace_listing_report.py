# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class MarketplaceListingReport(Document):
	def validate(self):
		if self.has_value_changed("status") and self.status in ("Action Taken", "Dismissed"):
			self.resolved_by = frappe.session.user

	def on_update(self):
		if self.listing:
			from thinknxg_estate_marketplace.services import quality
			quality.record_report(self.listing)
