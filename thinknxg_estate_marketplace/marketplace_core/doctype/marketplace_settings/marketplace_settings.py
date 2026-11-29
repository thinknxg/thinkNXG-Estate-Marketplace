# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt


class MarketplaceSettings(Document):
	def validate(self):
		for row in self.exchange_rates or []:
			if flt(row.rate_to_base) <= 0:
				frappe.throw(_("Exchange rate for {0} must be greater than zero.").format(row.currency))
		if self.free_plan and not cint(frappe.db.get_value("Marketplace Subscription Plan", self.free_plan, "is_free")):
			frappe.throw(_("The free plan must be a plan marked Is Free."))

	def on_update(self):
		from thinknxg_estate_marketplace.services import search
		from thinknxg_estate_marketplace.setup.install import apply_website_settings
		frappe.clear_cache()
		search.invalidate_cache()
		apply_website_settings()
