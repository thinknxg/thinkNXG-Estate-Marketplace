# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, cstr, strip_html

from thinknxg_estate_marketplace.services.accounts import unique_slug


class MarketplaceAccount(Document):
	def validate(self):
		self.account_name = strip_html(cstr(self.account_name)).strip()
		if not self.slug:
			self.slug = unique_slug("Marketplace Account", self.account_name, exclude=self.name)
		users = [m.user for m in self.members or []]
		if len(users) != len(set(users)):
			frappe.throw(_("A user can be listed only once in the team."))
		if self.primary_user and self.primary_user not in users:
			self.append("members", {"user": self.primary_user, "member_role": "Admin"})
		if not any(m.member_role == "Admin" for m in self.members or []):
			frappe.throw(_("An account needs at least one Admin."))
		for m in self.members or []:
			if m.agent and frappe.db.get_value("Marketplace Agent", m.agent, "account") not in (None, self.name):
				frappe.throw(_("Agent {0} belongs to another account.").format(m.agent))

	def on_update(self):
		from thinknxg_estate_marketplace.services.accounts import clear_membership_cache
		from thinknxg_estate_marketplace.services.entitlements import clear_cache
		clear_membership_cache()
		clear_cache(self.name)
		if self.has_value_changed("status"):
			from thinknxg_estate_marketplace.services.listings import refresh_public_flags
			refresh_public_flags(self.name)
			frappe.db.sql("""UPDATE `tabMarketplace Project` SET is_public = IF(status = 'Published' AND %s, 1, 0)
				WHERE account = %s""", (1 if self.status == "Active" else 0, self.name))

	def _require(self, roles):
		if not set(roles) & set(frappe.get_roles()):
			frappe.throw(_("Not permitted"), frappe.PermissionError)

	@frappe.whitelist()
	def mp_grant_credits(self, credits, remarks=None, expires_on=None):
		self._require({"System Manager", "Marketplace Manager", "Marketplace Finance"})
		from thinknxg_estate_marketplace.services import entitlements
		return entitlements.add_credits(self.name, cint(credits), "Admin Grant", remarks=remarks,
		                                expires_on=expires_on or None)

	@frappe.whitelist()
	def mp_assign_plan(self, plan, billing_cycle="Monthly"):
		"""Administrator override: put the account on a plan without payment (e.g. an enterprise contract)."""
		self._require({"System Manager", "Marketplace Manager"})
		from thinknxg_estate_marketplace.services import subscriptions
		return subscriptions.activate(self.name, plan, billing_cycle, price=0, allow_trial=False)

	@frappe.whitelist()
	def mp_set_status(self, status):
		self._require({"System Manager", "Marketplace Manager", "Marketplace Moderator"})
		if status not in ("Active", "Suspended", "Closed"):
			frappe.throw(_("Unknown status."))
		self.status = status
		self.save()
		return self.status
