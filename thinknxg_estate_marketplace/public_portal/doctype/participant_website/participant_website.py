# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

from thinknxg_estate_marketplace.public_portal.services import features, listing_aggregator, participant_resolver

COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


class ParticipantWebsite(Document):
	def validate(self):
		self.set_type()
		self.check_subdomain()
		self.check_colors()
		self.check_theme()
		self.check_listing_settings()
		self.check_agent()
		if self.status == "Active" and not self.activated_on:
			self.activated_on = now_datetime()

	def set_type(self):
		acc_type = frappe.db.get_value("Marketplace Account", self.account, "account_type")
		wtype = participant_resolver.website_type_for(acc_type)
		if not wtype:
			frappe.throw(_("This account type cannot have a public website."))
		self.website_type = "Agent" if self.agent else wtype

	def check_subdomain(self):
		self.subdomain = (self.subdomain or "").strip().lower()
		if not participant_resolver.valid_subdomain(self.subdomain):
			frappe.throw(_("Subdomain must be 1-63 letters, numbers or hyphens and cannot be a reserved word."))
		if frappe.db.exists("Participant Website", {"subdomain": self.subdomain, "name": ["!=", self.name]}):
			frappe.throw(_("The subdomain {0} is already taken.").format(self.subdomain))
		root = participant_resolver.settings().root_domain
		if root:
			host = f"{self.subdomain}.{root}"
			taken = frappe.db.get_value("Public Portal Domain", {"domain": host}, "website")
			if taken and taken != self.name:
				frappe.throw(_("The address {0} is already in use.").format(host))

	def check_colors(self):
		for f in ("primary_color", "secondary_color"):
			v = self.get(f)
			if v and not COLOR_RE.match(v):
				frappe.throw(_("{0} must be a hex colour such as #0F766E.").format(self.meta.get_label(f)))

	def check_theme(self):
		if not self.theme:
			return
		t = frappe.db.get_value("Public Portal Theme", self.theme, ["website_type", "is_active", "is_premium",
		                                                              "default_primary", "default_secondary", "default_font"],
		                        as_dict=True)
		if not t or not t.is_active:
			frappe.throw(_("This theme is not available."))
		if t.website_type not in ("All", self.website_type):
			frappe.throw(_("This theme is not designed for {0} websites.").format(self.website_type))
		old = self.get_doc_before_save()
		if old and old.theme != self.theme and old.primary_color == self.primary_color \
				and old.secondary_color == self.secondary_color and old.font_family == self.font_family:
			# a new theme brings its own palette unless the colours were changed in the same save
			self.primary_color, self.secondary_color, self.font_family = (
				t.default_primary, t.default_secondary, t.default_font)
		if t.is_premium and (not old or old.theme != self.theme) and not frappe.flags.in_patch:
			if not features.get(self).premium_themes:
				frappe.throw(_("Premium themes are not included in the current plan."), frappe.PermissionError)

	def check_listing_settings(self):
		seen = set()
		for row in self.listing_settings or []:
			if row.listing in seen:
				frappe.throw(_("Row {0}: listing {1} appears twice.").format(row.idx, row.listing))
			seen.add(row.listing)
			owner = frappe.db.get_value("Marketplace Property Listing", row.listing, "account")
			if owner != self.account:
				frappe.throw(_("Row {0}: listing {1} does not belong to this account.").format(row.idx, row.listing))

	def check_agent(self):
		if self.agent and frappe.db.get_value("Marketplace Agent", self.agent, "account") != self.account:
			frappe.throw(_("The agent does not belong to this account."))

	def on_update(self):
		self.sync_managed_domain()
		self.log("Website")
		listing_aggregator.on_website_change(self)

	def sync_managed_domain(self):
		root = participant_resolver.settings().root_domain
		if not root:
			return
		host = f"{self.subdomain}.{root}"
		current = frappe.db.get_value("Public Portal Domain", {"website": self.name, "kind": "Subdomain"}, "name")
		if current == host:
			return
		if current:
			frappe.delete_doc("Public Portal Domain", current, ignore_permissions=True, force=True)
		frappe.get_doc({"doctype": "Public Portal Domain", "domain": host, "website": self.name, "kind": "Subdomain",
		                "status": "Active", "is_primary": 0 if self.has_primary_custom() else 1,
		                "verified_on": now_datetime(), "ssl_status": "Not Required"}).insert(ignore_permissions=True)

	def has_primary_custom(self):
		return bool(frappe.db.exists("Public Portal Domain",
		                             {"website": self.name, "kind": "Custom", "is_primary": 1, "status": "Active"}))

	def on_trash(self):
		for d in frappe.get_all("Public Portal Domain", filters={"website": self.name}, pluck="name"):
			frappe.delete_doc("Public Portal Domain", d, ignore_permissions=True, force=True)
		for p in frappe.get_all("Public Portal Page", filters={"website": self.name}, pluck="name"):
			frappe.delete_doc("Public Portal Page", p, ignore_permissions=True, force=True)
		# keep the enquiries (they belong to the participant); only the website attribution goes
		frappe.db.set_value("Marketplace Lead", {"portal_website": self.name}, "portal_website", None,
		                    update_modified=False)
		frappe.db.delete("Public Portal Daily Stat", {"website": self.name})
		frappe.db.delete("Public Portal Publish Log", {"website": self.name})
		listing_aggregator.on_website_change(self)

	def log(self, event, status="Success", message=None):
		try:
			frappe.get_doc({"doctype": "Public Portal Publish Log", "website": self.name, "event": event,
			                "status": status, "message": message}).insert(ignore_permissions=True)
		except Exception:
			frappe.log_error(title="Portal publish log")


	# ---------------------------------------------------------------- administrator actions
	@frappe.whitelist()
	def admin_set_status(self, status):
		"""Activate, suspend or disable a website. Staff only; separate from listing moderation."""
		frappe.only_for(("Marketplace Manager", "System Manager"))
		if status not in ("Active", "Suspended", "Disabled", "Draft"):
			frappe.throw(_("Choose a valid status."))
		if status == "Active":
			features.assert_feature(self, "website", _("Public website"))
		self.status = status
		self.save()
		self.log({"Active": "Activated"}.get(status, "Deactivated"), message=f"Set to {status} by {frappe.session.user}")
		return self.status

	@frappe.whitelist()
	def clear_website_cache(self):
		frappe.only_for(("Marketplace Manager", "System Manager"))
		listing_aggregator.bump(self.account)
		self.log("Cache", message="Cache cleared")
		return True
