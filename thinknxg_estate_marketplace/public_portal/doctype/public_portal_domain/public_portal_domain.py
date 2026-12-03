# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from thinknxg_estate_marketplace.public_portal.services import domain_router, listing_aggregator


class PublicPortalDomain(Document):
	def validate(self):
		self.domain = domain_router.normalize(self.domain)
		if self.kind == "Custom" and self.is_new():
			self.domain = domain_router.validate_custom(self.domain)
		if self.is_primary and self.status != "Active":
			frappe.throw(_("Only a verified domain can be the primary domain."))

	def on_update(self):
		if self.is_primary:
			domain_router.ensure_single_primary(self.website, self.name)
		self.clear_cache()

	def on_trash(self):
		self.clear_cache()

	def clear_cache(self):
		domain_router.clear_host_cache(self.domain)
		account = frappe.db.get_value("Participant Website", self.website, "account")
		listing_aggregator.bump(account)
