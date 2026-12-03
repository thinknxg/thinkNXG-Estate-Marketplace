"""Install, migrate and uninstall hooks."""

import json

import frappe
from frappe.utils import cint

from thinknxg_estate_marketplace.setup import seeds

ROLES = {
	"Marketplace Manager": 1, "Marketplace Moderator": 1, "Marketplace Finance": 1, "Marketplace Support": 1,
	"Marketplace Member": 0,
}


def after_install():
	setup()
	seed()
	frappe.db.commit()


def after_migrate():
	setup()
	# only fill gaps on migrate; never re-create records an administrator deleted
	if not frappe.db.count("Marketplace Property Category"):
		seed()


def before_uninstall():
	ws = frappe.get_single("Website Settings")
	if ws.home_page in ("marketplace", "mp/home"):
		ws.home_page = ""
		ws.save(ignore_permissions=True)


def setup():
	make_roles()
	from thinknxg_estate_marketplace.services import analytics, notifications
	analytics.ensure_indexes()
	notifications.ensure_templates()
	make_workspace()
	apply_website_settings()


def make_roles():
	for role, desk in ROLES.items():
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": desk}).insert(ignore_permissions=True)


def apply_website_settings():
	from thinknxg_estate_marketplace.services import seo
	s = frappe.get_single("Marketplace Settings")
	ws = frappe.get_single("Website Settings")
	changed = False
	if cint(s.use_as_home_page) and ws.home_page != "marketplace":
		ws.home_page = "marketplace"
		changed = True
	elif not cint(s.use_as_home_page) and ws.home_page == "marketplace":
		ws.home_page = ""
		changed = True
	if not ws.robots_txt or "mp-sitemap.xml" not in ws.robots_txt:
		ws.robots_txt = seo.ROBOTS.format(url=frappe.utils.get_url())
		changed = True
	if changed:
		ws.flags.ignore_permissions = True
		ws.save(ignore_permissions=True)


# ----------------------------------------------------------------------------- seed data
def seed():
	seed_catalog()
	seed_locations()
	seed_plans()
	seed_packages()
	seed_settings()
	seed_portal()


def seed_catalog():
	for i, (name, segment, slug, icon, beds, ar) in enumerate(seeds.CATEGORIES):
		if not frappe.db.exists("Marketplace Property Category", name):
			frappe.get_doc({"doctype": "Marketplace Property Category", "category_name": name, "segment": segment,
			                "slug": slug, "icon": icon, "has_bedrooms": beds, "category_name_ar": ar,
			                "sort_order": i + 1, "is_active": 1}).insert(ignore_permissions=True)
	for i, (name, group, icon, ar) in enumerate(seeds.AMENITIES):
		if not frappe.db.exists("Marketplace Amenity", name):
			frappe.get_doc({"doctype": "Marketplace Amenity", "amenity_name": name, "amenity_group": group,
			                "icon": icon, "amenity_name_ar": ar, "sort_order": i + 1,
			                "is_filter": 1 if i < 12 else 0}).insert(ignore_permissions=True)


def seed_locations():
	def add(parent, rows):
		for i, (kind, name, ar, lat, lng, popular, kids) in enumerate(rows):
			existing = frappe.db.get_value("Marketplace Location",
			                               {"parent_marketplace_location": parent, "location_name": name})
			if not existing:
				doc = frappe.get_doc({"doctype": "Marketplace Location", "location_name": name, "location_type": kind,
				                      "parent_marketplace_location": parent, "location_name_ar": ar,
				                      "latitude": lat, "longitude": lng, "is_popular": popular, "sort_order": i,
				                      "is_group": 1})
				doc.insert(ignore_permissions=True)
				existing = doc.name
			add(existing, kids)

	for country, ar, lat, lng, children in seeds.LOCATIONS:
		if not frappe.db.exists("Country", country):
			continue
		root = frappe.db.get_value("Marketplace Location", {"location_type": "Country", "country": country})
		if not root:
			doc = frappe.get_doc({"doctype": "Marketplace Location", "location_name": country,
			                      "location_type": "Country", "country": country, "location_name_ar": ar,
			                      "latitude": lat, "longitude": lng, "is_group": 1})
			doc.insert(ignore_permissions=True)
			root = doc.name
		add(root, children)


def seed_portal():
	"""Themes and defaults of the Public Portal. Fills gaps only; never recreates what an administrator removed."""
	for name, wtype, layout, premium, primary, secondary, font, desc in seeds.PORTAL_THEMES:
		if frappe.db.exists("Public Portal Theme", name):
			continue
		frappe.get_doc({"doctype": "Public Portal Theme", "theme_name": name, "website_type": wtype, "layout": layout,
		                "is_premium": premium, "is_active": 1, "default_primary": primary,
		                "default_secondary": secondary, "default_font": font, "description": desc}
		               ).insert(ignore_permissions=True)
	s = frappe.get_single("Public Portal Settings")
	if not s.default_theme and frappe.db.exists("Public Portal Theme", "Minimal"):
		s.default_theme = "Minimal"
		s.save(ignore_permissions=True)


def seed_plans():
	for code, name, audience, sort, monthly, quarterly, annual, trial, highlight, ent, features in seeds.PLANS:
		if frappe.db.exists("Marketplace Subscription Plan", code):
			continue
		doc = frappe.get_doc({
			"doctype": "Marketplace Subscription Plan", "plan_code": code, "plan_name": name, "audience": audience,
			"sort_order": sort, "currency": "USD", "price_monthly": monthly, "price_quarterly": quarterly,
			"price_annual": annual, "trial_days": trial, "highlight_label": highlight, "is_active": 1, "is_public": 1,
			"features": [{"feature": f} for f in features], **ent, **seeds.PORTAL_PLAN.get(code, {}),
		})
		doc.insert(ignore_permissions=True)


def seed_packages():
	for i, (name, placement, days, price, credits) in enumerate(seeds.PACKAGES):
		if not frappe.db.exists("Marketplace Promotion Package", name):
			frappe.get_doc({"doctype": "Marketplace Promotion Package", "package_name": name, "placement": placement,
			                "duration_days": days, "price": price, "currency": "USD", "credits_cost": credits,
			                "is_active": 1, "sort_order": i + 1}).insert(ignore_permissions=True)
	for name, credits, price in seeds.CREDIT_PACKS:
		if not frappe.db.exists("Marketplace Credit Pack", name):
			frappe.get_doc({"doctype": "Marketplace Credit Pack", "pack_name": name, "credits": credits,
			                "price": price, "currency": "USD", "is_active": 1}).insert(ignore_permissions=True)
	for country, label, rate in seeds.TAX_RULES:
		if frappe.db.exists("Country", country) and not frappe.db.exists("Marketplace Tax Rule", country):
			frappe.get_doc({"doctype": "Marketplace Tax Rule", "country": country, "tax_label": label, "rate": rate,
			                "reverse_charge_for_business": 0}).insert(ignore_permissions=True)
	if not frappe.db.exists("Marketplace Payment Gateway", "Bank Transfer"):
		frappe.get_doc({"doctype": "Marketplace Payment Gateway", "gateway_name": "Bank Transfer", "provider": "Manual",
		                "is_enabled": 0, "is_test_mode": 0, "sort_order": 99,
		                "instructions": "<p>Transfer the order total to the marketplace bank account and quote the "
		                                "order number. Your plan is activated when the payment is confirmed.</p>"}
		               ).insert(ignore_permissions=True)


def seed_settings():
	s = frappe.get_single("Marketplace Settings")
	if not s.free_plan and frappe.db.exists("Marketplace Subscription Plan", "FREE"):
		s.free_plan = "FREE"
	if not s.exchange_rates:
		for currency, rate in seeds.EXCHANGE_RATES:
			if frappe.db.exists("Currency", currency):
				s.append("exchange_rates", {"currency": currency, "rate_to_base": rate})
	for currency in ("USD", "OMR", "AED", "SAR", "INR", "GBP", "EUR", "BHD", "QAR", "KWD"):
		if frappe.db.exists("Currency", currency):
			frappe.db.set_value("Currency", currency, "enabled", 1)
	s.flags.ignore_permissions = True
	s.save(ignore_permissions=True)


# ----------------------------------------------------------------------------- desk workspace
NUMBER_CARDS = [
	("MP Live Listings", "Marketplace Property Listing", [["is_public", "=", 1]], "Count"),
	("MP Pending Review", "Marketplace Property Listing", [["status", "=", "Pending Review"]], "Count"),
	("MP Suspicious Listings", "Marketplace Property Listing", [["is_suspicious", "=", 1],
	                                                           ["status", "in", ["Published", "Pending Review"]]], "Count"),
	("MP Active Accounts", "Marketplace Account", [["status", "=", "Active"]], "Count"),
	("MP Paid Subscriptions", "Marketplace Subscription", [["status", "in", ["Active", "Grace", "Past Due"]],
	                                                       ["billing_cycle", "!=", "Free"]], "Count"),
	("MP New Leads", "Marketplace Lead", [["status", "=", "New"]], "Count"),
	("MP Open Reports", "Marketplace Listing Report", [["status", "in", ["Open", "Under Review"]]], "Count"),
	("MP Pending Verifications", "Marketplace Verification Request", [["status", "=", "Pending"]], "Count"),
	("MP ERP Installations", "Marketplace ERP Installation", [["status", "=", "Active"]], "Count"),
	("MP Failed Lead Deliveries", "Marketplace Webhook Delivery", [["status", "in", ["Failed", "Dead"]]], "Count"),
	("MP Live Websites", "Participant Website", [["status", "=", "Active"]], "Count"),
	("MP Domains Needing Attention", "Public Portal Domain", [["status", "in", ["Pending Verification", "Failed"]]],
	 "Count"),
]

LINK_GROUPS = [
	("Listings and Moderation", ["Marketplace Property Listing", "Marketplace Project", "Marketplace Listing Report",
	                             "Marketplace Verification Request"]),
	("Accounts", ["Marketplace Account", "Marketplace Agent", "Marketplace Agency Branch"]),
	("Leads", ["Marketplace Lead", "Marketplace Viewing", "Marketplace Rental Application"]),
	("Monetisation", ["Marketplace Subscription Plan", "Marketplace Subscription", "Marketplace Order",
	                  "Marketplace Payment", "Marketplace Invoice", "Marketplace Coupon", "Marketplace Tax Rule",
	                  "Marketplace Payment Gateway"]),
	("Advertising", ["Marketplace Promotion", "Marketplace Promotion Package", "Marketplace Credit Pack",
	                 "Marketplace Featured Credit Entry", "Marketplace Campaign", "Marketplace Advertisement"]),
	("ERP Integrations", ["Marketplace ERP Installation", "Marketplace Sync Log", "Marketplace Webhook Delivery",
	                      "Marketplace API Usage"]),
	("Public Portal", ["Participant Website", "Public Portal Domain", "Public Portal Theme", "Public Portal Page",
	                   "Public Portal Publish Log", "Public Portal Daily Stat", "Public Portal Settings"]),
	("Catalogue", ["Marketplace Location", "Marketplace Property Category", "Marketplace Amenity",
	               "Marketplace Listing Attribute", "Marketplace Settings"]),
]

REPORTS = ["Marketplace Revenue", "Marketplace Listings by Country", "Marketplace Lead Volume",
           "Marketplace Promotion Performance", "Marketplace ERP Integration Health"]


def make_workspace():
	module = "thinkNXG Estate Marketplace"
	cards = []
	for key, doctype, filters, fn in NUMBER_CARDS:
		label = "Marketplace " + key.replace("MP ", "")
		name = frappe.db.get_value("Number Card", {"label": label, "document_type": doctype})
		if not name:
			name = frappe.get_doc({"doctype": "Number Card", "label": label, "document_type": doctype,
			                       "function": fn, "filters_json": json.dumps(filters), "is_public": 1,
			                       "module": module, "is_standard": 0, "show_percentage_stats": 0,
			                       "type": "Document Type"}).insert(ignore_permissions=True).name
		cards.append((name, label.replace("Marketplace ", "")))
	name = "Estate Marketplace"
	ws = frappe.get_doc("Workspace", name) if frappe.db.exists("Workspace", name) else frappe.new_doc("Workspace")
	ws.update({"name": name, "label": name, "title": name, "module": module, "public": 1, "icon": "building",
	           "app": "thinknxg_estate_marketplace", "type": "Workspace", "sequence_id": 50})
	ws.set("number_cards", [{"number_card_name": name, "label": label} for name, label in cards])
	ws.set("shortcuts", [
		{"type": "DocType", "link_to": "Marketplace Property Listing", "label": "Moderation Queue",
		 "stats_filter": json.dumps([["status", "=", "Pending Review"]])},
		{"type": "DocType", "link_to": "Marketplace Account", "label": "Accounts"},
		{"type": "DocType", "link_to": "Marketplace Lead", "label": "Leads"},
		{"type": "DocType", "link_to": "Marketplace Order", "label": "Orders"},
		{"type": "URL", "url": "/", "label": "Open Marketplace"},
	])
	links = []
	for group, doctypes in LINK_GROUPS:
		links.append({"type": "Card Break", "label": group, "link_count": len(doctypes)})
		links += [{"type": "Link", "label": d.replace("Marketplace ", ""), "link_to": d, "link_type": "DocType"}
		          for d in doctypes]
	present = [r for r in REPORTS if frappe.db.exists("Report", r)]
	if present:
		links.append({"type": "Card Break", "label": "Reports", "link_count": len(present)})
		links += [{"type": "Link", "label": r.replace("Marketplace ", ""), "link_to": r, "link_type": "Report",
		           "is_query_report": 1} for r in present]
	ws.set("links", links)
	content = [{"id": "mp-h", "type": "header", "data": {"text": "<span class=\"h4\"><b>Estate Marketplace</b></span>",
	                                                     "col": 12}}]
	content += [{"id": f"mp-n{i}", "type": "number_card", "data": {"number_card_name": name, "col": 3}}
	            for i, (name, _label) in enumerate(cards)]
	content += [{"id": "mp-s", "type": "header", "data": {"text": "<span class=\"h5\">Shortcuts</span>", "col": 12}}]
	content += [{"id": f"mp-sc{i}", "type": "shortcut", "data": {"shortcut_name": s.label, "col": 3}}
	            for i, s in enumerate(ws.shortcuts)]
	content += [{"id": f"mp-c{i}", "type": "card", "data": {"card_name": g, "col": 4}}
	            for i, (g, _d) in enumerate(LINK_GROUPS + ([("Reports", None)] if present else []))]
	ws.content = json.dumps(content)
	ws.set("roles", [{"role": r} for r in ("System Manager", "Marketplace Manager", "Marketplace Moderator",
	                                        "Marketplace Finance", "Marketplace Support")])
	ws.flags.ignore_permissions = True
	ws.save(ignore_permissions=True) if not ws.is_new() else ws.insert(ignore_permissions=True)
