# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr, strip_html

from thinknxg_estate_marketplace.services.accounts import unique_slug


class MarketplaceProject(Document):
	def validate(self):
		if frappe.db.get_value("Marketplace Account", self.account, "account_type") != "Developer":
			frappe.throw(_("Projects belong to developer accounts."))
		loc = frappe.db.get_value("Marketplace Location", self.location, ["display_path", "country", "latitude",
		                                                                   "longitude"], as_dict=True)
		if not loc:
			frappe.throw(_("Choose a valid location."))
		self.location_label, self.country = loc.display_path, loc.country
		if not (self.latitude or self.longitude):
			self.latitude, self.longitude = loc.latitude, loc.longitude
		self.project_name = strip_html(cstr(self.project_name)).strip()
		if not self.route:
			self.route = unique_slug("Marketplace Project", f"{self.project_name} {loc.display_path.split(',')[0]}",
			                         "route", exclude=self.name)
		if not self.status:
			self.status = "Draft"
		cover = next((i for i in self.images or [] if i.is_cover), (self.images or [None])[0])
		self.cover_image = (cover.thumbnail or cover.image) if cover else None
		for row in self.images or []:
			if not row.processing_status:
				row.processing_status = "Pending"
		self.is_public = 1 if self.status == "Published" and frappe.db.get_value(
			"Marketplace Account", self.account, "status") == "Active" else 0

	def on_update(self):
		if any(i.processing_status == "Pending" for i in self.images or []):
			from thinknxg_estate_marketplace.services import media
			media.queue(self.name, "Marketplace Project")

	@frappe.whitelist()
	def mp_set_status(self, status, note=None):
		if not {"System Manager", "Marketplace Manager", "Marketplace Moderator"} & set(frappe.get_roles()):
			frappe.throw(_("Only marketplace moderators can do this."), frappe.PermissionError)
		if status not in ("Published", "Rejected", "Suspended"):
			frappe.throw(_("Unknown status."))
		self.status = status
		self.moderation_notes = note
		self.save()
		return self.status
