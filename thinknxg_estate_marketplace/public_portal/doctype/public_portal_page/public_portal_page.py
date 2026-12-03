# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils.html_utils import clean_html

from thinknxg_estate_marketplace.public_portal.services import listing_aggregator
from thinknxg_estate_marketplace.services.accounts import slugify

RESERVED_SLUGS = {"properties", "projects", "agents", "contact", "sitemap.xml", "robots.txt", "api", "assets",
                  "files", "private", "app", "login", "sites", "enquire"}


class PublicPortalPage(Document):
	def validate(self):
		self.slug = slugify(self.slug or self.title, "page")
		if self.slug in RESERVED_SLUGS:
			frappe.throw(_("The address /{0} is reserved. Choose another slug.").format(self.slug))
		if frappe.db.exists("Public Portal Page", {"website": self.website, "slug": self.slug,
		                                           "name": ["!=", self.name]}):
			frappe.throw(_("Another page already uses /{0}.").format(self.slug))
		self.content = clean_html(self.content or "")

	def on_update(self):
		self.bump()

	def on_trash(self):
		self.bump()

	def bump(self):
		listing_aggregator.bump(frappe.db.get_value("Participant Website", self.website, "account"))
