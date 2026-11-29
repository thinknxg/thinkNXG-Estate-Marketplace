# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils.nestedset import NestedSet

from thinknxg_estate_marketplace.services.accounts import slugify


class MarketplaceLocation(NestedSet):
	nsm_parent_field = "parent_marketplace_location"

	def autoname(self):
		self.slug = slugify(self.location_name)
		self.name = self._path().replace("/", "-")

	def _path(self):
		"""URL path: State levels are skipped for places under them (oman/muscat, not oman/muscat-governorate/muscat)."""
		if not self.parent_marketplace_location:
			return self.slug
		parent = frappe.db.get_value("Marketplace Location", self.parent_marketplace_location,
		                             ["path", "location_type", "parent_marketplace_location"], as_dict=True)
		if parent.location_type == "State" and self.location_type != "State":
			base = frappe.db.get_value("Marketplace Location", parent.parent_marketplace_location, "path")
		else:
			base = parent.path
		return f"{base}/{self.slug}" if base else self.slug

	def validate(self):
		self.location_name = (self.location_name or "").strip()
		self.slug = slugify(self.location_name)
		parent = frappe.db.get_value("Marketplace Location", self.parent_marketplace_location,
		                             ["path", "display_path", "country", "location_type"], as_dict=True) \
			if self.parent_marketplace_location else None
		if self.location_type == "Country":
			if parent:
				frappe.throw(_("A country cannot sit under another location."))
			if not self.country:
				frappe.throw(_("Choose the country."))
		elif not parent:
			frappe.throw(_("Choose the parent location (every place sits under a country)."))
		if parent:
			self.country = parent.country
		self.path = self._path()
		names = [self.location_name]
		if parent and parent.location_type != "State":
			names.append(parent.display_path)
		elif parent:
			grand = frappe.db.get_value("Marketplace Location", self.parent_marketplace_location,
			                            "parent_marketplace_location")
			names.append(frappe.db.get_value("Marketplace Location", grand, "display_path") or parent.display_path)
		self.display_path = ", ".join(n for n in names if n)
		other = frappe.db.get_value("Marketplace Location", {"path": self.path, "name": ["!=", self.name]})
		if other:
			frappe.throw(_("{0} already exists here ({1}).").format(self.location_name, other))

	def on_update(self):
		super().on_update()
		if self.has_value_changed("path") and not self.is_new():
			for child in frappe.get_all("Marketplace Location", filters={"parent_marketplace_location": self.name},
			                            pluck="name"):
				frappe.get_doc("Marketplace Location", child).save(ignore_permissions=True)
