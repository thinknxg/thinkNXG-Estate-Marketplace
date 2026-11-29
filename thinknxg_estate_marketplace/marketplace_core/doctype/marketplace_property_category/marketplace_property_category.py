# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from thinknxg_estate_marketplace.services.accounts import slugify


class MarketplacePropertyCategory(Document):
	def validate(self):
		self.slug = slugify(self.slug or self.category_name)
