# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from thinknxg_estate_marketplace.services import listings


class MarketplacePropertyListing(Document):
	def validate(self):
		listings.validate(self)

	def on_update(self):
		if any(i.processing_status == "Pending" for i in self.images or []):
			from thinknxg_estate_marketplace.services import media
			media.queue(self.name)

	def on_trash(self):
		if self.status not in ("Draft", "Rejected") and not (frappe.flags.in_test or frappe.flags.mp_allow_delete):
			frappe.throw(_("Published listings keep their history. Archive or unpublish instead of deleting."))

	# ---------------------------------------------------------------- moderation (desk)
	def _require_moderator(self):
		if not {"System Manager", "Marketplace Manager", "Marketplace Moderator"} & set(frappe.get_roles()):
			frappe.throw(_("Only marketplace moderators can do this."), frappe.PermissionError)

	@frappe.whitelist()
	def mp_approve(self, note=None):
		self._require_moderator()
		listings.approve(self, frappe.session.user, note)
		return self.status

	@frappe.whitelist()
	def mp_reject(self, reason=None):
		self._require_moderator()
		listings.reject(self, frappe.session.user, reason)
		return self.status

	@frappe.whitelist()
	def mp_suspend(self, reason=None):
		self._require_moderator()
		listings.suspend(self, frappe.session.user, reason)
		return self.status

	@frappe.whitelist()
	def mp_reprocess_media(self):
		self._require_moderator()
		for row in self.images:
			row.processing_status = "Pending"
		self.db_update_all()
		from thinknxg_estate_marketplace.services import media
		media.process_listing(self.name)
		return True
