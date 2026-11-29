# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class MarketplaceOrder(Document):
	@frappe.whitelist()
	def mp_confirm_manual_payment(self, reference=None):
		"""Finance confirms that a bank transfer / manual payment was received."""
		if not {"System Manager", "Marketplace Manager", "Marketplace Finance"} & set(frappe.get_roles()):
			frappe.throw(_("Only marketplace finance can confirm payments."), frappe.PermissionError)
		if self.status != "Pending Payment":
			frappe.throw(_("Only orders waiting for payment can be confirmed."))
		from thinknxg_estate_marketplace.services import payments
		payment = frappe.get_doc("Marketplace Payment", self.payment) if self.payment else frappe.get_doc({
			"doctype": "Marketplace Payment", "order": self.name, "account": self.account, "gateway": self.gateway,
			"provider": "Manual", "amount": self.grand_total, "currency": self.currency, "status": "Initiated",
		}).insert(ignore_permissions=True)
		payments.apply(payment, "Succeeded", reference, {"confirmed_by": frappe.session.user, "reference": reference},
		               via="finance confirmation")
		return True

	@frappe.whitelist()
	def mp_cancel(self):
		if not {"System Manager", "Marketplace Manager", "Marketplace Finance"} & set(frappe.get_roles()):
			frappe.throw(_("Not permitted"), frappe.PermissionError)
		if self.status == "Paid":
			frappe.throw(_("Paid orders cannot be cancelled here."))
		self.db_set("status", "Cancelled")
		return True
