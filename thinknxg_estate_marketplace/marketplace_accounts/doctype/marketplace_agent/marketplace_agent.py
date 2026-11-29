# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import cstr, strip_html

from thinknxg_estate_marketplace.services.accounts import unique_slug


class MarketplaceAgent(Document):
	def validate(self):
		self.full_name = strip_html(cstr(self.full_name)).strip()
		if not self.slug:
			self.slug = unique_slug("Marketplace Agent", self.full_name, exclude=self.name)
		if self.email:
			self.email = self.email.strip().lower()
