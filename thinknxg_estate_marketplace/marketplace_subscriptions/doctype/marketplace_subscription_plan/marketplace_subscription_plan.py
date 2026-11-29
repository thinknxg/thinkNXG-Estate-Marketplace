# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt


class MarketplaceSubscriptionPlan(Document):
	def validate(self):
		self.plan_code = (self.plan_code or "").strip().upper().replace(" ", "_")
		if cint(self.is_free):
			self.price_monthly = self.price_quarterly = self.price_annual = 0
		elif not any(flt(self.get(f)) for f in ("price_monthly", "price_quarterly", "price_annual")) \
				and not self.country_prices:
			frappe.throw(_("Give a paid plan at least one price, or tick Is Free."))
		for field in ("max_active_listings", "max_agents", "api_requests_per_day", "featured_credits_per_cycle"):
			if cint(self.get(field)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(self.meta.get_label(field)))
		if cint(self.priority_boost) > 10:
			self.priority_boost = 10

	def on_update(self):
		from thinknxg_estate_marketplace.services.entitlements import clear_cache
		clear_cache()
