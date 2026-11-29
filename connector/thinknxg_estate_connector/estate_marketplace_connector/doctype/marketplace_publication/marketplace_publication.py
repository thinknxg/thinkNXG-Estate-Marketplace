# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class MarketplacePublication(Document):
	def validate(self):
		if self.publish == "Unit":
			if not self.unit:
				frappe.throw(_("Choose the unit to publish."))
			self.property = frappe.db.get_value("Unit", self.unit, "property")
		if not self.property:
			frappe.throw(_("Choose the property."))
		key = {"publish": "Unit", "unit": self.unit} if self.publish == "Unit" else \
			{"publish": "Property", "property": self.property}
		other = frappe.db.get_value("Marketplace Publication", {**key, "name": ["!=", self.name]})
		if other:
			frappe.throw(_("This record is already published by {0}.").format(other))
		if not self.status:
			self.status = "Draft"
