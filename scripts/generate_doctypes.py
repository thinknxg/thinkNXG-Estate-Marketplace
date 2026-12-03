#!/usr/bin/env python3
"""DocType generator for thinkNXG Estate Marketplace.

The schema of every DocType lives in this file. Running it rewrites the DocType JSON files and
creates a controller stub only where none exists, so hand-written controllers are never touched.

    python3 scripts/generate_doctypes.py

The committed JSON is what Frappe installs; re-run this script after changing the schema and
commit both. `tests/unit/test_schema.py` fails when the two drift apart.
"""

import json
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
APP = "thinknxg_estate_marketplace"
MODIFIED = "2026-11-29 12:00:00.000000"

MODULES = {
	"Marketplace Core": "marketplace_core",
	"Marketplace Accounts": "marketplace_accounts",
	"Marketplace Subscriptions": "marketplace_subscriptions",
	"Marketplace Leads": "marketplace_leads",
	"Marketplace Integrations": "marketplace_integrations",
	"Public Portal": "public_portal",
}

# ----------------------------------------------------------------------------- roles
MGR, MOD, FIN, SUP = "Marketplace Manager", "Marketplace Moderator", "Marketplace Finance", "Marketplace Support"
FULL = dict(read=1, write=1, create=1, delete=1, report=1, export=1, print=1, email=1, share=1)
EDIT = dict(read=1, write=1, report=1, export=1, print=1, email=1)
READ = dict(read=1, report=1, export=1, print=1)


def perms(**roles):
	"""perms(manager=FULL, moderator=EDIT, ...) -> Frappe permission rows. System Manager always full."""
	names = {"manager": MGR, "moderator": MOD, "finance": FIN, "support": SUP}
	rows = [dict(role="System Manager", **FULL)]
	for key, value in roles.items():
		rows.append(dict(role=names[key], **value))
	return rows


ADMIN_ONLY = perms(manager=FULL)
CATALOG = perms(manager=FULL, moderator=EDIT, support=READ)
MODERATED = perms(manager=FULL, moderator=EDIT, support=READ, finance=READ)
BILLING = perms(manager=FULL, finance=FULL, support=READ)
LOGS = perms(manager=FULL, support=READ, moderator=READ)


# ----------------------------------------------------------------------------- field DSL
def F(fieldname, fieldtype="Data", label=None, **kw):
	label = label if label is not None else fieldname.replace("_", " ").title()
	field = {"fieldname": fieldname, "fieldtype": fieldtype, "label": label}
	for key, value in kw.items():
		if key == "opts":
			field["options"] = "\n".join(value) if isinstance(value, (list, tuple)) else value
		elif key == "ro":
			field["read_only"] = 1 if value else 0
		elif key == "lv":
			field["in_list_view"] = 1 if value else 0
		elif key == "sf":
			field["in_standard_filter"] = 1 if value else 0
		elif key == "idx":
			field["search_index"] = 1 if value else 0
		elif isinstance(value, bool):
			field[key] = 1 if value else 0
		else:
			field[key] = value
	return field


def S(label=None, name=None, collapsible=False, **kw):
	name = name or "sb_" + re.sub(r"[^a-z0-9]+", "_", (label or "section").lower()).strip("_")
	return F(name, "Section Break", label or "", collapsible=collapsible, **kw)


_cb = [0]


def C():
	_cb[0] += 1
	return F(f"cb_{_cb[0]}", "Column Break", "")


def T(label):
	return F("tab_" + re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_"), "Tab Break", label)


def Sel(fieldname, options, label=None, default=None, **kw):
	if default is None and options and options[0] != "":
		default = options[0]
	if default is not None:
		kw["default"] = default
	return F(fieldname, "Select", label, opts=options, **kw)


def L(fieldname, doctype, label=None, **kw):
	return F(fieldname, "Link", label, opts=doctype, **kw)


def Chk(fieldname, label=None, default=0, **kw):
	return F(fieldname, "Check", label, default=str(default), **kw)


def Cur(fieldname, label=None, currency_field="currency", **kw):
	return F(fieldname, "Currency", label, opts=currency_field, **kw)


# ----------------------------------------------------------------------------- shared option lists
TRANSACTION_TYPES = ["Sale", "Rent", "Lease"]
RENTAL_TERMS = ["", "Long Term", "Short Term", "Vacation", "Co-Living", "Shared Accommodation"]
SEGMENTS = ["Residential", "Commercial", "Land", "Hospitality"]
LISTING_STATUS = ["Draft", "Pending Review", "Published", "Rejected", "Suspended", "Unpublished", "Expired",
                  "Archived"]
VERIFICATION = ["Unverified", "Pending", "Verified", "Rejected"]
PLACEMENTS = ["Featured Listing", "Premium Listing", "Spotlight Listing", "Top Search Placement",
              "Homepage Featured", "Location Promotion", "Category Promotion", "Featured Agent",
              "Featured Agency", "Featured Developer", "Featured Project"]
ACCOUNT_TYPES = ["Individual", "Agency", "Developer", "ERP Customer", "Broker"]
CYCLES = ["Monthly", "Quarterly", "Annual"]
TIME_SLOTS = ["", "09:00 - 11:00", "11:00 - 13:00", "13:00 - 15:00", "15:00 - 17:00", "17:00 - 19:00",
              "19:00 - 21:00"]

DOCTYPES = []


def doctype(name, module, fields, permissions=None, **kw):
	DOCTYPES.append(dict(name=name, module=module, fields=fields, permissions=permissions or [], **kw))


def child(name, module, fields, **kw):
	doctype(name, module, fields, istable=1, editable_grid=1, **kw)


CORE, ACC, SUB, LEADS, INTEG = (
	"Marketplace Core", "Marketplace Accounts", "Marketplace Subscriptions", "Marketplace Leads",
	"Marketplace Integrations")

# ============================================================================= Marketplace Core
doctype("Marketplace Settings", CORE, issingle=1, permissions=perms(manager=FULL), fields=[
	T("General"),
	F("marketplace_name", default="thinkNXG Estate Marketplace", reqd=1),
	F("tagline", default="Find your next property, anywhere."),
	L("base_currency", "Currency", default="USD", reqd=1,
	  description="Prices in other currencies are converted to this currency for price filters and sorting."),
	L("default_country", "Country"),
	L("tax_country", "Country", label="Tax Country",
	  description="Country of the company that sells plans, promotions and renewals. Its tax rule is charged on every order. "
	              "Leave empty to use the Default Country."),
	Sel("tax_basis", ["Marketplace company country", "Buyer account country"], default="Marketplace company country",
	    label="Charge Tax By",
	    description="Marketplace company country: every order carries the tax of the Tax Country (for example VAT 5%). "
	                "Buyer account country: the tax rule of the buyer's own country."),
	C(),
	F("enabled_languages", "Small Text", default="en\nar", description="Language codes offered on the website, one per line."),
	F("support_email", options="Email"), F("sales_email", options="Email"),
	F("contact_phone"), F("contact_whatsapp", label="Contact WhatsApp"),
	S("Branding"),
	F("logo", "Attach Image"), F("og_image", "Attach Image", label="Default Social Image"),
	C(),
	F("footer_note", "Small Text"),
	Chk("use_as_home_page", default=1, label="Use the Marketplace as the Website Home Page"),
	T("Listings"),
	Chk("require_moderation", default=1, description="New and materially changed listings wait for review."),
	Chk("auto_approve_trusted", label="Auto-approve Trusted or Verified Accounts", default=1),
	F("default_listing_days", "Int", default="60", label="Default Listing Duration (days)"),
	F("expiry_notice_days", "Int", default="7"),
	C(),
	F("max_image_mb", "Int", default="10", label="Max Image Size (MB)"),
	F("max_video_links", "Int", default="5"),
	Chk("duplicate_detection", default=1),
	Chk("image_duplicate_detection", default=1),
	Chk("auto_create_locations", default=1,
	    description="Create missing cities and areas (under an existing country) when an ERP publishes a property."),
	S("Fraud Signals", collapsible=True),
	F("suspicious_keywords", "Small Text",
	  default="western union\nwire the deposit\nsend deposit before viewing\ngift card\ncrypto only",
	  description="One phrase per line. Listings that contain one are flagged for review."),
	F("auto_suspend_report_count", "Int", default="5",
	  description="Listings with this many open reports are taken off the website until reviewed. 0 disables."),
	T("Subscriptions"),
	L("free_plan", "Marketplace Subscription Plan",
	  description="Plan every new account starts on, and the fallback when a paid plan lapses."),
	F("listing_renewal_fee", "Currency", default="5", opts="base_currency",
	  description="Charged in the base currency each time a published or expired listing is renewed, before tax. "
	              "0 renews listings without payment."),
	F("grace_days", "Int", default="7", label="Grace Period (days)"),
	F("renewal_notice_days", "Int", default="7"),
	C(),
	F("invoice_prefix", default="MINV-"),
	Chk("post_invoices_to_erpnext", label="Post Paid Invoices to thinkNXG ERP"),
	L("erpnext_company", "Company", label="ERP Company", depends_on="post_invoices_to_erpnext"),
	L("erpnext_item", "Item", label="ERP Income Item", depends_on="post_invoices_to_erpnext"),
	S("Seller Details on Invoices"),
	F("seller_name"), F("seller_tax_id", label="Seller Tax ID"),
	C(), F("seller_address", "Small Text"),
	S("Exchange Rates"),
	F("exchange_rates", "Table", opts="Marketplace Exchange Rate",
	  description="Rate = value of one unit of the currency in the base currency."),
	T("Map and SEO"),
	F("map_tile_url", default="https://tile.openstreetmap.org/{z}/{x}/{y}.png"),
	F("map_attribution", default="&copy; OpenStreetMap contributors"),
	F("default_latitude", "Float", default="23.588"), F("default_longitude", "Float", default="58.3829"),
	F("default_zoom", "Int", default="11"),
	C(),
	F("title_suffix", label="Page Title Suffix", default="thinkNXG Estate Marketplace"),
	F("default_meta_description", "Small Text",
	  default="Buy, rent and lease homes, offices and land from verified owners, agents, agencies and developers."),
	Chk("noindex_site", label="Ask Search Engines Not to Index (staging sites)"),
	T("Messaging"),
	Chk("whatsapp_enabled", label="Send WhatsApp Notifications"),
	F("whatsapp_api_version", default="v21.0", label="WhatsApp Cloud API Version"),
	F("whatsapp_phone_number_id", label="WhatsApp Phone Number ID"),
	F("whatsapp_access_token", "Password", label="WhatsApp Access Token"),
	C(),
	F("whatsapp_template_new_lead", label="Template: New Lead", default="mp_new_lead"),
	F("whatsapp_template_search_alert", label="Template: Search Alert", default="mp_search_alert"),
	F("whatsapp_language", default="en"),
	Chk("sms_enabled", label="Send SMS (uses SMS Settings)"),
	T("Integrations"),
	F("api_timestamp_tolerance", "Int", default="300", label="Signed Request Tolerance (seconds)"),
	F("webhook_max_attempts", "Int", default="8"),
	F("webhook_timeout", "Int", default="15", label="Webhook Timeout (seconds)"),
	C(),
	F("max_bulk_items", "Int", default="200", label="Max Items per Bulk Request"),
	F("rate_limit_per_minute", "Int", default="120", label="API Requests per Minute per Installation"),
])

child("Marketplace Exchange Rate", CORE, [
	L("currency", "Currency", reqd=1, lv=True), F("rate_to_base", "Float", reqd=1, lv=True, precision="9"),
])

doctype("Marketplace Location", CORE, is_tree=1, nsm_parent_field="parent_marketplace_location",
        title_field="location_name", show_title_field_in_link=1, search_fields="location_name,location_type,country",
        permissions=CATALOG, fields=[
	F("location_name", reqd=1, lv=True, idx=True),
	Sel("location_type", ["Country", "State", "City", "Area", "Community", "Neighborhood"], lv=True, sf=True),
	L("country", "Country", sf=True, idx=True),
	L("parent_marketplace_location", "Marketplace Location", label="Parent Location"),
	Chk("is_group", label="Is Group", default=1),
	C(),
	F("slug", ro=True, description="Set from the name."),
	F("path", ro=True, unique=1, description="URL path of this place, e.g. oman/muscat/al-khuwair."),
	F("display_path", ro=True),
	Chk("is_popular", sf=True),
	F("sort_order", "Int"),
	S("Map and Landing Page"),
	F("latitude", "Float", precision="7"), F("longitude", "Float", precision="7"),
	C(), F("image", "Attach Image"), F("description", "Small Text"),
	F("location_name_ar", label="Name (Arabic)"),
	F("lft", "Int", hidden=1, ro=True, idx=True), F("rgt", "Int", hidden=1, ro=True, idx=True),
	F("old_parent", "Link", opts="Marketplace Location", hidden=1, ro=True),
])

doctype("Marketplace Property Category", CORE, autoname="field:category_name", permissions=CATALOG,
        sort_field="sort_order", sort_order="ASC", fields=[
	F("category_name", reqd=1, unique=1, lv=True),
	Sel("segment", SEGMENTS, lv=True, sf=True),
	F("slug", unique=1, reqd=1),
	F("icon", default="building"),
	C(),
	F("sort_order", "Int", lv=True),
	Chk("is_active", default=1, lv=True),
	Chk("has_bedrooms", default=1),
	F("category_name_ar", label="Name (Arabic)"),
	F("description", "Small Text"),
])

doctype("Marketplace Amenity", CORE, autoname="field:amenity_name", permissions=CATALOG, fields=[
	F("amenity_name", reqd=1, unique=1, lv=True),
	Sel("amenity_group", ["Building", "Unit", "Community", "Outdoor", "Security", "Wellness", "Business", "Other"],
	    lv=True, sf=True),
	F("slug", unique=1),
	C(), F("icon", default="check"), Chk("is_filter", label="Show as Search Filter", default=1),
	F("sort_order", "Int"), F("amenity_name_ar", label="Name (Arabic)"),
])

doctype("Marketplace Listing Attribute", CORE, autoname="field:attribute_name", permissions=CATALOG, fields=[
	F("attribute_name", reqd=1, unique=1, lv=True, description="Internal key, e.g. ejari_registered."),
	F("label", reqd=1, lv=True), F("label_ar", label="Label (Arabic)"),
	Sel("data_type", ["Data", "Int", "Float", "Check", "Select"], lv=True),
	F("options", "Small Text", depends_on="eval:doc.data_type=='Select'", description="One option per line."),
	C(),
	L("country", "Country", lv=True, description="Leave blank to offer it in every country."),
	L("category", "Marketplace Property Category", description="Leave blank for every category."),
	Chk("is_required"), Chk("is_filterable"), F("sort_order", "Int"),
])

for name, fields in (
	("Marketplace Listing Image", [
		F("image", "Attach Image", reqd=1, lv=True), F("caption", lv=True), Chk("is_cover", lv=True),
		F("source_url", "Small Text", ro=True, description="Original address of an image synchronised from an ERP."),
		F("thumbnail", ro=True), F("medium", ro=True), F("width", "Int", ro=True), F("height", "Int", ro=True),
		F("phash", label="Perceptual Hash", ro=True),
		Sel("processing_status", ["Pending", "Done", "Failed"], ro=True)]),
	("Marketplace Listing Floor Plan", [F("title", lv=True), F("image", "Attach Image", reqd=1, lv=True)]),
	("Marketplace Listing Document", [
		Sel("document_type", ["Title Deed", "Permit", "Authorization Letter", "Brochure", "Other"], lv=True),
		F("attachment", "Attach", reqd=1, lv=True), F("notes")]),
	("Marketplace Listing Amenity", [L("amenity", "Marketplace Amenity", reqd=1, lv=True)]),
	("Marketplace Listing Attribute Value", [
		L("attribute", "Marketplace Listing Attribute", reqd=1, lv=True), F("value", lv=True)]),
	("Marketplace Listing Translation", [
		L("language", "Language", reqd=1, lv=True), F("title", lv=True), F("description", "Text Editor"),
		F("meta_description", "Small Text")]),
):
	child(name, CORE, fields)

doctype("Marketplace Property Listing", CORE, autoname="format:MP-{#######}", title_field="title",
        show_title_field_in_link=1, search_fields="title,location_label,status", track_changes=1,
        sort_field="modified", image_field="cover_image", permissions=MODERATED, fields=[
	T("Overview"),
	F("title", reqd=1, lv=True, length=160),
	Sel("status", LISTING_STATUS, lv=True, sf=True, idx=True, ro=True, allow_on_submit=0,
	    description="Changed through the publishing actions, never by editing the field."),
	Chk("is_public", ro=True, idx=True, description="On the public website right now."),
	Sel("transaction_type", TRANSACTION_TYPES, reqd=1, lv=True, sf=True, idx=True),
	Sel("rental_term", RENTAL_TERMS, depends_on="eval:doc.transaction_type!='Sale'"),
	C(),
	L("category", "Marketplace Property Category", reqd=1, sf=True, idx=True),
	F("segment", ro=True, fetch_from="category.segment", idx=True),
	Sel("completion_status", ["Ready", "Under Construction", "Off-Plan"], idx=True),
	F("handover_date", "Date", depends_on="eval:doc.completion_status!='Ready'"),
	F("available_from", "Date"),
	S("Publisher"),
	L("account", "Marketplace Account", reqd=1, sf=True, idx=True),
	L("agent", "Marketplace Agent", idx=True),
	C(),
	L("branch", "Marketplace Agency Branch"),
	L("project", "Marketplace Project", idx=True),
	S("Price"),
	Cur("price", reqd=0), L("currency", "Currency", reqd=1),
	Sel("price_period", ["Total", "Per Year", "Per Month", "Per Week", "Per Night"]),
	Chk("price_on_request"), Chk("negotiable"),
	C(),
	F("price_base", "Float", label="Price in Base Currency", ro=True, idx=True),
	F("annual_price_base", "Float", label="Yearly Price in Base Currency", ro=True,
	  description="Rents normalised to a year so monthly and yearly rents sort together."),
	Cur("service_charge"), Cur("deposit", label="Security Deposit"),
	F("cheques", "Int", label="Number of Cheques / Payments"),
	T("Location"),
	L("location", "Marketplace Location", reqd=1, idx=True),
	F("location_label", ro=True, lv=True),
	L("country", "Country", ro=True, sf=True, idx=True),
	F("city_name", ro=True, idx=True), F("area_name", ro=True),
	C(),
	F("address", "Small Text"), Chk("hide_exact_location", default=1,
	                                 description="Show an approximate area on the map instead of the exact pin."),
	F("latitude", "Float", precision="7", idx=True), F("longitude", "Float", precision="7", idx=True),
	T("Details"),
	F("bedrooms", "Int", idx=True), F("bathrooms", "Int"),
	F("built_up_area", "Float"), F("plot_area", "Float"),
	Sel("area_unit", ["sqm", "sqft"], label="Area Unit"),
	F("area_sqm", "Float", label="Built-up Area (sqm)", ro=True, idx=True),
	F("plot_area_sqm", "Float", label="Plot Area (sqm)", ro=True),
	C(),
	Sel("furnishing", ["", "Unfurnished", "Semi Furnished", "Fully Furnished"], idx=True),
	F("parking_spaces", "Int"), F("floor_number", "Int"), F("total_floors", "Int"), F("year_built", "Int"),
	Sel("ownership_type", ["", "Freehold", "Leasehold", "Usufruct", "Other"]),
	F("view", label="View"), F("permit_number", label="Advertising Permit / Licence Number"),
	S("Features"),
	Chk("balcony"), Chk("swimming_pool"), C(), Chk("garden"), Chk("pet_friendly"), C(),
	Chk("maid_room"), Chk("study_room"),
	S("Amenities and Attributes"),
	F("amenities", "Table MultiSelect", opts="Marketplace Listing Amenity"),
	F("attributes", "Table", opts="Marketplace Listing Attribute Value"),
	T("Description and Media"),
	F("description", "Text Editor"),
	F("translations", "Table", opts="Marketplace Listing Translation"),
	S("Media"),
	F("images", "Table", opts="Marketplace Listing Image"),
	F("cover_image", "Attach Image", ro=True),
	F("video_urls", "Small Text", label="Video Links", description="YouTube or Vimeo links, one per line."),
	F("virtual_tour_url", label="Virtual Tour Link"),
	F("floor_plans", "Table", opts="Marketplace Listing Floor Plan"),
	F("documents", "Table", opts="Marketplace Listing Document",
	  description="Private. Seen only by moderators and the publishing account."),
	T("Publishing"),
	F("published_on", "Datetime", ro=True, idx=True), F("expires_on", "Date", ro=True, idx=True),
	F("last_renewed_on", "Date", ro=True), F("last_renewal_order", ro=True),
	Sel("off_market_reason", ["", "Sold", "Rented", "Withdrawn", "Quota Exceeded", "Source Unavailable"], ro=True),
	Sel("verification_status", VERIFICATION, ro=True), Chk("is_verified", ro=True, idx=True),
	C(),
	F("moderation_notes", "Small Text", ro=True), F("submitted_on", "Datetime", ro=True),
	F("reviewed_by", "Link", opts="User", ro=True), F("reviewed_on", "Datetime", ro=True),
	S("Promotion"),
	F("featured_level", "Int", ro=True, idx=True,
	  description="0 standard, 1 featured, 2 premium, 3 spotlight. Set by active promotions."),
	F("featured_until", "Datetime", ro=True), F("top_search_until", "Datetime", ro=True),
	C(), F("rank_score", "Float", ro=True, idx=True),
	S("Source System"),
	Sel("source_system", ["Marketplace", "thinkNXG Estate ERP", "API"], ro=True, sf=True),
	L("erp_installation", "Marketplace ERP Installation", ro=True, idx=True),
	F("source_doctype", ro=True), F("source_name", ro=True),
	C(),
	F("source_key", ro=True, unique=1, description="installation:doctype:name for the current listing of a property. "
	  "An archived (Sold or Rented) listing keeps a distinct key so the property can be listed again."),
	L("previous_listing", "Marketplace Property Listing", ro=True,
	  description="The earlier, archived listing of the same property."),
	Sel("sync_status", ["Not Applicable", "In Sync", "Pending", "Failed"], ro=True),
	F("last_synced_on", "Datetime", ro=True), F("source_payload_hash", ro=True),
	S("Quality and Trust", collapsible=True),
	F("fingerprint", ro=True, idx=True), L("duplicate_of", "Marketplace Property Listing", ro=True),
	Chk("is_suspicious", ro=True, sf=True), F("suspicion_reasons", "Small Text", ro=True),
	C(), F("open_report_count", "Int", ro=True),
	S("SEO", collapsible=True),
	F("route", unique=1, ro=True), F("meta_title"), F("meta_description", "Small Text"),
	S("Counters", collapsible=True),
	F("view_count", "Int", ro=True), F("lead_count", "Int", ro=True), C(),
	F("wishlist_count", "Int", ro=True), F("impression_count", "Int", ro=True),
])

doctype("Marketplace Project", CORE, autoname="format:MPJ-{#####}", title_field="project_name",
        show_title_field_in_link=1, track_changes=1, permissions=MODERATED, image_field="cover_image", fields=[
	F("project_name", reqd=1, lv=True),
	L("account", "Marketplace Account", reqd=1, label="Developer", sf=True),
	Sel("project_status", ["Upcoming", "Launched", "Under Construction", "Completed"], lv=True, sf=True),
	Sel("status", ["Draft", "Pending Review", "Published", "Rejected", "Suspended"], lv=True, ro=True),
	Chk("is_public", ro=True, idx=True),
	C(),
	L("location", "Marketplace Location", reqd=1), F("location_label", ro=True), L("country", "Country", ro=True),
	F("latitude", "Float", precision="7"), F("longitude", "Float", precision="7"),
	S("Commercials"),
	Cur("starting_price"), L("currency", "Currency", reqd=1),
	F("launch_date", "Date"), F("handover_date", "Date"),
	C(), F("payment_plan", "Small Text"), F("total_units", "Int"), F("available_units", "Int"),
	S("Content"),
	F("description", "Text Editor"), F("cover_image", "Attach Image", ro=True),
	F("images", "Table", opts="Marketplace Listing Image"),
	F("unit_types", "Table", opts="Marketplace Project Unit Type"),
	F("amenities", "Table MultiSelect", opts="Marketplace Listing Amenity"),
	F("brochure", "Attach"), F("video_urls", "Small Text", label="Video Links"),
	S("Promotion and SEO", collapsible=True),
	F("featured_until", "Datetime", ro=True), F("route", unique=1, ro=True),
	F("meta_title"), F("meta_description", "Small Text"), F("moderation_notes", "Small Text", ro=True),
])

child("Marketplace Project Unit Type", CORE, [
	L("category", "Marketplace Property Category", lv=True), F("bedrooms", "Int", lv=True),
	F("area_from", "Float", label="Area From (sqm)", lv=True), F("area_to", "Float", label="Area To (sqm)"),
	F("price_from", "Float", lv=True), F("available_units", "Int", lv=True),
])

doctype("Marketplace Wishlist", CORE, autoname="hash", permissions=LOGS, fields=[
	L("user", "User", reqd=1, lv=True, idx=True), L("listing", "Marketplace Property Listing", reqd=1, lv=True, idx=True),
])

doctype("Marketplace Saved Search", CORE, autoname="hash", title_field="search_name", permissions=LOGS, fields=[
	L("user", "User", reqd=1, lv=True, idx=True), F("search_name", reqd=1, lv=True),
	F("params", "Code", opts="JSON", reqd=1), F("summary", "Small Text", ro=True),
	C(),
	Sel("frequency", ["Daily", "Weekly"], lv=True), Sel("channel", ["Email", "WhatsApp", "Email and WhatsApp"]),
	F("whatsapp_number", label="WhatsApp Number"), Chk("is_active", default=1, lv=True),
	F("last_checked_on", "Datetime", ro=True), F("last_notified_on", "Datetime", ro=True),
	F("last_match_count", "Int", ro=True),
])

doctype("Marketplace Listing Report", CORE, autoname="format:MPR-{#####}", track_changes=1, permissions=MODERATED,
        fields=[
	Sel("report_type", ["Listing", "Agent", "Account"], lv=True),
	L("listing", "Marketplace Property Listing", lv=True, idx=True), L("agent", "Marketplace Agent"),
	L("account", "Marketplace Account", idx=True),
	Sel("reason", ["Fraud or Scam", "Incorrect Information", "Duplicate Listing", "Already Sold or Rented",
	               "Wrong Price", "Wrong Location", "Offensive Content", "Unresponsive Agent", "Other"], lv=True,
	    sf=True),
	F("details", "Small Text"),
	C(),
	Sel("status", ["Open", "Under Review", "Action Taken", "Dismissed"], lv=True, sf=True, idx=True),
	L("reporter_user", "User", ro=True), F("reporter_email", options="Email"), F("ip_hash", ro=True, hidden=1),
	F("resolution", "Small Text"), L("resolved_by", "User", ro=True),
])

doctype("Marketplace Listing Stat", CORE, autoname="hash", permissions=LOGS, in_create=1, fields=[
	L("listing", "Marketplace Property Listing", reqd=1, lv=True, idx=True), F("stat_date", "Date", reqd=1, lv=True, idx=True),
	L("account", "Marketplace Account", idx=True),
	C(),
	F("impressions", "Int", lv=True), F("views", "Int", lv=True), F("contact_clicks", "Int"),
	F("call_clicks", "Int"), F("whatsapp_clicks", "Int", label="WhatsApp Clicks"), F("wishlist_adds", "Int"),
	F("shares", "Int"), F("leads", "Int", lv=True),
])

doctype("Marketplace Recent View", CORE, autoname="hash", permissions=LOGS, in_create=1, fields=[
	L("user", "User", reqd=1, idx=True), L("listing", "Marketplace Property Listing", reqd=1),
	F("viewed_on", "Datetime", idx=True),
])

doctype("Marketplace Advertisement", CORE, autoname="format:MPAD-{#####}", title_field="ad_title",
        permissions=perms(manager=FULL, finance=EDIT, moderator=READ), fields=[
	F("ad_title", reqd=1, lv=True), L("account", "Marketplace Account"), L("campaign", "Marketplace Campaign"),
	Sel("slot", ["Home Banner", "Search Results Banner", "Listing Sidebar"], lv=True, sf=True),
	F("image", "Attach Image", reqd=1), F("image_mobile", "Attach Image"),
	F("link_url", reqd=1), F("alt_text"),
	C(),
	Sel("status", ["Scheduled", "Active", "Paused", "Ended"], lv=True),
	F("start_on", "Datetime", reqd=1), F("end_on", "Datetime", reqd=1),
	L("target_country", "Country"), L("target_location", "Marketplace Location"),
	F("weight", "Int", default="1"), F("impressions", "Int", ro=True), F("clicks", "Int", ro=True),
])

doctype("Marketplace Campaign", CORE, autoname="format:MPC-{#####}", title_field="campaign_name",
        permissions=perms(manager=FULL, finance=EDIT, moderator=READ), fields=[
	F("campaign_name", reqd=1, lv=True), L("account", "Marketplace Account", lv=True),
	Sel("status", ["Planned", "Running", "Completed", "Cancelled"], lv=True),
	C(), F("start_date", "Date"), F("end_date", "Date"), Cur("budget"), L("currency", "Currency"),
	F("notes", "Small Text"),
])

# ============================================================================= Accounts
child("Marketplace Account Member", ACC, [
	L("user", "User", reqd=1, lv=True), Sel("member_role", ["Admin", "Agent", "Viewer"], lv=True),
	L("agent", "Marketplace Agent", lv=True),
])

doctype("Marketplace Account", ACC, autoname="format:MPA-{#####}", title_field="account_name",
        show_title_field_in_link=1, search_fields="account_name,account_type,email", track_changes=1,
        image_field="logo", permissions=perms(manager=FULL, moderator=EDIT, finance=READ, support=READ), fields=[
	F("account_name", reqd=1, lv=True),
	Sel("account_type", ACCOUNT_TYPES, reqd=1, lv=True, sf=True),
	Sel("status", ["Active", "Suspended", "Closed"], lv=True, sf=True, idx=True),
	F("slug", unique=1, ro=True),
	C(),
	L("primary_user", "User", reqd=1), F("email", options="Email"), F("phone"), F("whatsapp", label="WhatsApp"),
	F("website"),
	S("Public Profile"),
	F("logo", "Attach Image"), F("cover_image", "Attach Image"), F("about", "Text Editor"),
	C(), L("country", "Country", sf=True), L("location", "Marketplace Location"), F("address", "Small Text"),
	Chk("public_profile", default=1),
	S("Business Registration"),
	F("registration_number", label="Commercial Registration Number"), F("license_number", label="Brokerage / RERA Licence"),
	C(), F("tax_id", label="Tax ID"), F("established_year", "Int"),
	S("Verification and Trust"),
	Sel("verification_status", VERIFICATION, lv=True, sf=True, ro=True),
	F("verified_on", "Datetime", ro=True), L("verified_by", "User", ro=True),
	C(),
	Chk("is_trusted", description="Listings from trusted accounts skip moderation (when enabled in settings)."),
	F("featured_until", "Datetime", ro=True),
	S("Team"),
	F("members", "Table", opts="Marketplace Account Member"),
	T("Subscription"),
	L("current_subscription", "Marketplace Subscription", ro=True),
	L("current_plan", "Marketplace Subscription Plan", ro=True),
	Sel("publishing_permission", ["Plan Default", "Granted", "Blocked"],
	    description="Granted lets the account publish even without a plan that allows it. Blocked stops all publishing."),
	S("Quota Overrides", collapsible=True,
	  description="Set by an administrator. Blank uses the plan's value."),
	F("override_max_listings", "Int", label="Max Active Listings"), F("override_featured_credits", "Int",
	                                                                   label="Featured Credits per Cycle"),
	C(), F("override_api_requests", "Int", label="API Requests per Day"), F("override_max_agents", "Int", label="Max Agents"),
	F("override_max_installations", "Int", label="Max ERP Installations"),
	S("Billing Details"),
	F("billing_name"), F("billing_email", options="Email"), C(), F("billing_address", "Small Text"),
	F("billing_tax_id", label="Billing Tax ID"),
	S("Notes", collapsible=True), F("internal_notes", "Small Text"),
])

doctype("Marketplace Agent", ACC, autoname="format:MPAG-{#####}", title_field="full_name",
        show_title_field_in_link=1, image_field="photo", search_fields="full_name,account,email",
        permissions=perms(manager=FULL, moderator=EDIT, support=READ), fields=[
	F("full_name", reqd=1, lv=True),
	L("account", "Marketplace Account", reqd=1, lv=True, sf=True, idx=True),
	L("user", "User", idx=True), F("slug", unique=1, ro=True),
	Chk("is_active", default=1, lv=True), Chk("public_profile", default=1),
	C(),
	F("photo", "Attach Image"), F("designation"), F("email", options="Email"), F("phone"),
	F("whatsapp", label="WhatsApp"), L("branch", "Marketplace Agency Branch"),
	S("Professional Profile"),
	F("languages", description="Comma separated, e.g. English, Arabic, Hindi"),
	F("license_number", label="Broker Licence Number"), F("years_experience", "Int"),
	C(), F("specialties", "Small Text"), F("bio", "Text Editor"),
	S("Trust and Promotion"),
	Sel("verification_status", VERIFICATION, ro=True, lv=True), F("featured_until", "Datetime", ro=True),
	F("in_lead_rotation", "Check", default="1", label="Receives Round-Robin Leads"),
	F("last_lead_assigned_on", "Datetime", ro=True),
])

doctype("Marketplace Agency Branch", ACC, autoname="format:MPB-{#####}", title_field="branch_name",
        show_title_field_in_link=1, permissions=perms(manager=FULL, moderator=EDIT, support=READ), fields=[
	F("branch_name", reqd=1, lv=True), L("account", "Marketplace Account", reqd=1, lv=True, idx=True),
	Chk("is_head_office"),
	C(), L("location", "Marketplace Location"), F("address", "Small Text"), F("phone"), F("email", options="Email"),
])

child("Marketplace Verification Document", ACC, [
	Sel("document_type", ["Trade Licence", "Brokerage Licence", "ID Document", "Title Deed", "Advertising Permit",
	                      "Authorization Letter", "Proof of Address", "Employment Letter", "Bank Statement", "Other"],
	    lv=True),
	F("attachment", "Attach", reqd=1, lv=True), F("notes"),
])

doctype("Marketplace Verification Request", ACC, autoname="format:MPV-{#####}", track_changes=1,
        permissions=perms(manager=FULL, moderator=EDIT, support=READ), fields=[
	Sel("party_type", ["Marketplace Account", "Marketplace Agent", "Marketplace Property Listing"], reqd=1, lv=True),
	F("party", "Dynamic Link", opts="party_type", reqd=1, lv=True),
	L("account", "Marketplace Account", reqd=1, idx=True),
	Sel("status", ["Pending", "Approved", "Rejected", "More Information Required"], lv=True, sf=True, ro=True),
	C(),
	L("submitted_by", "User", ro=True), F("submitted_on", "Datetime", ro=True),
	L("reviewed_by", "User", ro=True), F("reviewed_on", "Datetime", ro=True),
	S("Documents"),
	F("documents", "Table", opts="Marketplace Verification Document"),
	F("applicant_notes", "Small Text"),
	S("Review"),
	F("automated_checks", "Small Text", ro=True), F("reviewer_notes", "Small Text"),
])

# ============================================================================= Subscriptions
child("Marketplace Plan Feature", SUB, [F("feature", reqd=1, lv=True), F("feature_ar", label="Feature (Arabic)")])
child("Marketplace Plan Price", SUB, [
	L("country", "Country", lv=True), L("currency", "Currency", reqd=1, lv=True),
	Sel("billing_cycle", CYCLES, lv=True), F("price", "Float", reqd=1, lv=True),
])

doctype("Marketplace Subscription Plan", SUB, autoname="field:plan_code", title_field="plan_name",
        show_title_field_in_link=1, sort_field="sort_order", sort_order="ASC",
        permissions=perms(manager=FULL, finance=EDIT, support=READ, moderator=READ), fields=[
	F("plan_name", reqd=1, lv=True), F("plan_code", reqd=1, unique=1, description="Short code, e.g. AGENCY."),
	Sel("audience", ["Any"] + ACCOUNT_TYPES + ["Agent"], lv=True, sf=True),
	F("description", "Small Text"), F("highlight_label", description="Badge on the pricing page, e.g. Most popular."),
	C(),
	Chk("is_active", default=1, lv=True), Chk("is_public", default=1, label="Shown on Pricing Page"),
	Chk("is_free", lv=True), F("sort_order", "Int"), F("trial_days", "Int"),
	S("Pricing"),
	L("currency", "Currency", reqd=1),
	F("price_monthly", "Currency", opts="currency"), F("price_quarterly", "Currency", opts="currency"),
	F("price_annual", "Currency", opts="currency"),
	C(),
	F("country_prices", "Table", opts="Marketplace Plan Price",
	  description="Prices for particular countries or currencies. They take precedence over the prices on the left."),
	T("Entitlements"),
	S("Listings"),
	Chk("unlimited_listings"),
	F("max_active_listings", "Int", default="1", depends_on="eval:!doc.unlimited_listings"),
	F("listing_duration_days", "Int", default="30"),
	F("max_media_per_listing", "Int", default="10", label="Max Photos per Listing"),
	C(),
	F("featured_credits_per_cycle", "Int"), F("priority_boost", "Int", description="Ranking weight, 0 to 10."),
	Sel("lead_visibility", ["Limited", "Full"],
	    description="Limited hides the enquirer's contact details until the account upgrades."),
	Sel("analytics_level", ["Basic", "Standard", "Advanced"]),
	S("Team"),
	F("max_agents", "Int", default="1"), F("max_branches", "Int"),
	C(), Chk("team_management"), Chk("lead_distribution", label="Round-Robin Lead Distribution"),
	Chk("agent_profile_promotion"),
	S("Integration"),
	Chk("erp_integration", label="thinkNXG Estate ERP Publishing"), Chk("api_access"), Chk("bulk_publish"),
	C(),
	F("max_erp_installations", "Int", label="Max ERP Installations"),
	F("api_requests_per_day", "Int", default="0"),
	F("sync_interval_minutes", "Int", default="60", label="Minimum Sync Interval (minutes)"),
	F("max_connected_agencies", "Int"),
	S("Public Portal"),
	Chk("portal_website", label="Public Portal Website",
	    description="The participant can activate a branded public website on a thinkNXG subdomain."),
	Chk("portal_customization", label="Website Branding and Pages",
	    description="Colours, fonts, hero text, social links and custom pages."),
	Chk("portal_premium_themes", label="Premium Themes"), Chk("portal_analytics", label="Website Analytics"),
	C(),
	F("portal_max_domains", "Int", label="Custom Domains", default="0",
	  description="Own domains that can point at the website. 0 = subdomain only."),
	T("Marketing"),
	F("features", "Table", opts="Marketplace Plan Feature"),
])

doctype("Marketplace Subscription", SUB, autoname="format:MPS-{#####}", track_changes=1,
        permissions=perms(manager=FULL, finance=FULL, support=READ), fields=[
	L("account", "Marketplace Account", reqd=1, lv=True, sf=True, idx=True),
	L("plan", "Marketplace Subscription Plan", reqd=1, lv=True, sf=True),
	Sel("status", ["Trial", "Active", "Past Due", "Grace", "Cancelled", "Expired", "Superseded"], lv=True, sf=True,
	    idx=True),
	Sel("billing_cycle", ["Free"] + CYCLES),
	C(),
	L("currency", "Currency"), F("price", "Currency", opts="currency"),
	Chk("auto_renew", default=1), Chk("cancel_at_period_end"),
	S("Dates"),
	F("start_date", "Date", reqd=1), F("trial_end", "Date"),
	F("current_period_start", "Date"), F("current_period_end", "Date", idx=True, lv=True),
	C(), F("grace_until", "Date"), F("cancelled_on", "Datetime"), F("ended_on", "Date"),
	S("Plan Change"),
	L("scheduled_plan", "Marketplace Subscription Plan", label="Change to Plan at Period End"),
	Sel("scheduled_cycle", [""] + CYCLES), L("previous_subscription", "Marketplace Subscription", ro=True),
	C(), L("last_order", "Marketplace Order", ro=True), F("renewal_count", "Int", ro=True),
	F("notes", "Small Text"),
])

doctype("Marketplace Featured Credit Entry", SUB, autoname="format:MPFC-{######}", in_create=1,
        permissions=perms(manager=FULL, finance=FULL, support=READ), fields=[
	L("account", "Marketplace Account", reqd=1, lv=True, sf=True, idx=True),
	F("posting_date", "Datetime", reqd=1, lv=True),
	F("credits", "Int", reqd=1, lv=True, description="Positive adds credits, negative spends them."),
	Sel("entry_type", ["Plan Grant", "Purchase", "Admin Grant", "Spend", "Refund", "Expiry"], lv=True, sf=True),
	C(),
	L("reference_doctype", "DocType"), F("reference_name", "Dynamic Link", opts="reference_doctype"),
	F("expires_on", "Date"), F("remarks", "Small Text"),
	Chk("expiry_processed", hidden=1, ro=True),
])

doctype("Marketplace Promotion Package", SUB, autoname="field:package_name", sort_field="sort_order",
        sort_order="ASC", permissions=perms(manager=FULL, finance=EDIT, support=READ, moderator=READ), fields=[
	F("package_name", reqd=1, unique=1, lv=True),
	Sel("placement", PLACEMENTS, lv=True, sf=True),
	F("duration_days", "Int", reqd=1, lv=True, default="7"),
	C(),
	L("currency", "Currency", reqd=1), F("price", "Currency", opts="currency", lv=True),
	F("credits_cost", "Int", lv=True, description="Credits needed instead of paying. 0 means credits cannot be used."),
	Chk("is_active", default=1), F("sort_order", "Int"), F("description", "Small Text"),
])

doctype("Marketplace Credit Pack", SUB, autoname="field:pack_name",
        permissions=perms(manager=FULL, finance=EDIT, support=READ), fields=[
	F("pack_name", reqd=1, unique=1, lv=True), F("credits", "Int", reqd=1, lv=True),
	C(), L("currency", "Currency", reqd=1), F("price", "Currency", opts="currency", lv=True), Chk("is_active", default=1),
])

doctype("Marketplace Promotion", SUB, autoname="format:MPP-{######}", track_changes=1,
        permissions=perms(manager=FULL, finance=EDIT, moderator=EDIT, support=READ), fields=[
	Sel("subject_type", ["Marketplace Property Listing", "Marketplace Agent", "Marketplace Account",
	                     "Marketplace Project"], reqd=1),
	F("subject", "Dynamic Link", opts="subject_type", reqd=1, lv=True),
	L("account", "Marketplace Account", reqd=1, lv=True, idx=True),
	Sel("placement", PLACEMENTS, lv=True, sf=True, idx=True),
	L("package", "Marketplace Promotion Package"),
	C(),
	Sel("status", ["Scheduled", "Active", "Expired", "Cancelled"], lv=True, sf=True, idx=True, ro=True),
	F("start_on", "Datetime", reqd=1), F("end_on", "Datetime", reqd=1, idx=True),
	L("target_location", "Marketplace Location"), L("target_category", "Marketplace Property Category"),
	S("Funding"),
	Sel("funded_by", ["Credits", "Payment", "Administrator"]), F("credits_used", "Int", ro=True),
	L("order", "Marketplace Order", ro=True), L("campaign", "Marketplace Campaign"),
	C(),
	F("impressions", "Int", ro=True), F("clicks", "Int", ro=True), F("leads", "Int", ro=True),
])

doctype("Marketplace Coupon", SUB, autoname="field:coupon_code",
        permissions=perms(manager=FULL, finance=FULL, support=READ), fields=[
	F("coupon_code", reqd=1, unique=1, lv=True), F("description"),
	Sel("discount_type", ["Percentage", "Fixed Amount"], lv=True), F("discount_value", "Float", reqd=1, lv=True),
	L("currency", "Currency", depends_on="eval:doc.discount_type=='Fixed Amount'"),
	C(),
	Sel("applies_to", ["Everything", "Subscriptions", "Promotions", "Credit Packs"]),
	L("plan", "Marketplace Subscription Plan", description="Limit to one plan (optional)."),
	F("valid_from", "Date"), F("valid_upto", "Date"),
	F("max_redemptions", "Int", description="0 = no limit"), F("max_per_account", "Int", default="1"),
	F("redemptions", "Int", ro=True), Chk("is_active", default=1),
])

doctype("Marketplace Payment Gateway", SUB, autoname="field:gateway_name",
        permissions=perms(manager=FULL, finance=EDIT), fields=[
	F("gateway_name", reqd=1, unique=1, lv=True),
	Sel("provider", ["Manual", "Stripe", "Razorpay"], lv=True, reqd=1),
	Chk("is_enabled", lv=True), Chk("is_test_mode", default=1), F("sort_order", "Int"),
	C(),
	F("publishable_key", label="Publishable / Key ID", depends_on="eval:doc.provider!='Manual'"),
	F("secret_key", "Password", label="Secret Key", depends_on="eval:doc.provider!='Manual'"),
	F("webhook_secret", "Password", depends_on="eval:doc.provider!='Manual'"),
	S("Availability"),
	F("supported_currencies", "Small Text", description="Currency codes, one per line. Blank = any."),
	F("countries", "Small Text", description="Country names, one per line. Blank = any."),
	C(), F("instructions", "Text Editor", label="Payment Instructions",
	       description="Shown to the buyer for manual payments (bank transfer details)."),
])

child("Marketplace Order Item", SUB, [
	Sel("item_type", ["Subscription Plan", "Promotion Package", "Credit Pack", "Listing Renewal"], lv=True),
	F("description", lv=True), L("plan", "Marketplace Subscription Plan"), Sel("billing_cycle", [""] + CYCLES),
	L("package", "Marketplace Promotion Package"), L("credit_pack", "Marketplace Credit Pack"),
	F("subject_type"), F("subject"), L("target_location", "Marketplace Location"),
	L("target_category", "Marketplace Property Category"),
	F("qty", "Int", default="1", lv=True), F("rate", "Float", lv=True), F("amount", "Float", lv=True),
])

doctype("Marketplace Order", SUB, autoname="format:MPO-{YYYY}-{######}", track_changes=1,
        permissions=perms(manager=FULL, finance=FULL, support=READ), fields=[
	L("account", "Marketplace Account", reqd=1, lv=True, sf=True, idx=True),
	Sel("order_type", ["Subscription", "Promotion", "Credits", "Renewal"], lv=True, sf=True),
	Sel("status", ["Draft", "Pending Payment", "Paid", "Failed", "Cancelled", "Refunded"], lv=True, sf=True,
	    idx=True, ro=True),
	L("country", "Country"),
	C(),
	L("currency", "Currency", reqd=1), L("gateway", "Marketplace Payment Gateway"),
	L("payment", "Marketplace Payment", ro=True), L("invoice", "Marketplace Invoice", ro=True),
	F("paid_on", "Datetime", ro=True), Chk("fulfilled", ro=True),
	S("Items"), F("items", "Table", opts="Marketplace Order Item", reqd=1),
	S("Totals"),
	F("subtotal", "Currency", opts="currency", ro=True), L("coupon", "Marketplace Coupon"),
	F("discount_amount", "Currency", opts="currency", ro=True),
	C(),
	F("tax_label", ro=True), F("tax_rate", "Percent", ro=True), F("tax_amount", "Currency", opts="currency", ro=True),
	F("grand_total", "Currency", opts="currency", ro=True, lv=True),
	S("Log", collapsible=True), F("fulfillment_log", "Small Text", ro=True), L("created_by", "User", ro=True),
])

doctype("Marketplace Payment", SUB, autoname="format:MPPAY-{######}", track_changes=1, in_create=1,
        permissions=perms(manager=FULL, finance=FULL, support=READ), fields=[
	L("order", "Marketplace Order", reqd=1, lv=True, idx=True), L("account", "Marketplace Account", idx=True),
	L("gateway", "Marketplace Payment Gateway", lv=True), F("provider", ro=True),
	Sel("status", ["Initiated", "Succeeded", "Failed", "Cancelled", "Refunded"], lv=True, sf=True),
	C(),
	F("amount", "Currency", opts="currency", lv=True), L("currency", "Currency"),
	F("gateway_order_id", ro=True, idx=True, label="Gateway Order / Session ID"),
	F("gateway_payment_id", ro=True, idx=True, label="Gateway Payment ID"),
	F("checkout_url", "Small Text", ro=True),
	S("Verification"),
	Chk("verified", ro=True), F("verified_on", "Datetime", ro=True), F("verified_via", ro=True),
	F("failure_reason", "Small Text", ro=True), F("webhook_event_id", ro=True, unique=1),
	F("gateway_response", "Code", opts="JSON", ro=True),
])

child("Marketplace Invoice Item", SUB, [
	F("description", reqd=1, lv=True), F("qty", "Int", default="1", lv=True), F("rate", "Float", lv=True),
	F("amount", "Float", lv=True),
])

doctype("Marketplace Invoice", SUB, autoname="naming_series:", track_changes=1, in_create=1,
        permissions=perms(manager=FULL, finance=FULL, support=READ), fields=[
	Sel("naming_series", ["MINV-.YYYY.-.#####"], label="Series"),
	L("account", "Marketplace Account", reqd=1, lv=True, sf=True, idx=True), L("order", "Marketplace Order", idx=True),
	F("invoice_date", "Date", reqd=1, lv=True),
	Sel("status", ["Paid", "Unpaid", "Cancelled", "Refunded"], lv=True, sf=True),
	C(),
	L("currency", "Currency", reqd=1), L("sales_invoice", "Sales Invoice", ro=True, label="ERP Sales Invoice"),
	S("Bill To"),
	F("billing_name"), F("billing_email", options="Email"), C(), F("billing_address", "Small Text"),
	F("billing_tax_id", label="Tax ID"),
	S("Items"), F("items", "Table", opts="Marketplace Invoice Item"),
	S("Totals"),
	F("subtotal", "Currency", opts="currency"), F("discount_amount", "Currency", opts="currency"),
	C(), F("tax_label"), F("tax_rate", "Percent"), F("tax_amount", "Currency", opts="currency"),
	F("grand_total", "Currency", opts="currency", lv=True),
	S("Seller", collapsible=True),
	F("seller_name"), F("seller_tax_id"), C(), F("seller_address", "Small Text"),
])

doctype("Marketplace Tax Rule", SUB, autoname="field:country", permissions=perms(manager=FULL, finance=FULL), fields=[
	L("country", "Country", reqd=1, unique=1, lv=True), F("tax_label", default="VAT", lv=True),
	F("rate", "Percent", reqd=1, lv=True),
	C(), Chk("reverse_charge_for_business",
	          description="Charge no tax when the buyer gives a tax ID (B2B reverse charge)."),
])

# ============================================================================= Leads
doctype("Marketplace Lead", LEADS, autoname="format:MPLD-{YYYY}-{######}", title_field="full_name",
        track_changes=1, search_fields="full_name,email,phone,listing",
        permissions=perms(manager=FULL, moderator=READ, support=EDIT), fields=[
	F("lead_uid", unique=1, ro=True, label="Lead UID"),
	Sel("lead_type", ["Enquiry", "Viewing Request", "Callback", "More Information", "Rental Application"], lv=True,
	    sf=True),
	Sel("status", ["New", "Contacted", "Qualified", "Viewing Scheduled", "Negotiation", "Won", "Lost", "Spam"],
	    lv=True, sf=True, idx=True),
	L("listing", "Marketplace Property Listing", lv=True, idx=True), L("project", "Marketplace Project"),
	C(),
	L("account", "Marketplace Account", reqd=1, sf=True, idx=True), L("agent", "Marketplace Agent", idx=True),
	L("user", "User", ro=True, idx=True),
	S("Contact"),
	F("full_name", reqd=1, lv=True), F("email", options="Email"), F("phone"),
	C(), F("message", "Small Text"), F("preferred_date", "Date"), Sel("preferred_time", TIME_SLOTS),
	Chk("consent", label="Agreed to be Contacted"),
	S("Source", collapsible=True),
	Sel("source_channel", ["Website", "WhatsApp", "Phone", "API"]),
	L("portal_website", "Participant Website", ro=True, idx=True, label="Public Portal Website"),
	F("portal_domain", ro=True, label="Public Portal Domain"),
	Sel("portal_source", ["", "Property Enquiry Form", "Project Enquiry Form", "Contact Form", "Viewing Request",
	                      "WhatsApp", "Phone"], ro=True, label="Public Portal Source"), F("utm_source"), F("utm_medium"),
	F("utm_campaign"), C(), F("ip_hash", hidden=1, ro=True), F("page_url", "Small Text", ro=True),
	S("ERP Synchronization"),
	L("erp_installation", "Marketplace ERP Installation", ro=True, idx=True),
	Sel("erp_sync_status", ["Not Applicable", "Pending", "Synced", "Failed"], ro=True, sf=True, idx=True),
	C(), F("erp_reference", ro=True, label="ERP Lead"), F("erp_synced_on", "Datetime", ro=True),
	S("Notes"), F("notes", "Small Text"),
])

doctype("Marketplace Viewing", LEADS, autoname="format:MPVW-{######}", track_changes=1,
        permissions=perms(manager=FULL, support=EDIT, moderator=READ), fields=[
	L("lead", "Marketplace Lead", reqd=1, lv=True, idx=True), L("listing", "Marketplace Property Listing", lv=True),
	L("account", "Marketplace Account", reqd=1, idx=True), L("agent", "Marketplace Agent"),
	L("user", "User", idx=True),
	C(),
	F("scheduled_on", "Datetime", lv=True), F("duration_minutes", "Int", default="30"),
	Sel("mode", ["In Person", "Video Call"]),
	Sel("status", ["Requested", "Confirmed", "Rescheduled", "Completed", "Cancelled", "No Show"], lv=True, sf=True),
	F("notes", "Small Text"), F("feedback", "Small Text"),
])

doctype("Marketplace Rental Application", LEADS, autoname="format:MPRA-{######}", track_changes=1,
        permissions=perms(manager=FULL, support=EDIT), fields=[
	L("listing", "Marketplace Property Listing", reqd=1, lv=True), L("account", "Marketplace Account", reqd=1, idx=True),
	L("lead", "Marketplace Lead"), L("applicant_user", "User", reqd=1, idx=True),
	Sel("status", ["Submitted", "Under Review", "Approved", "Rejected", "Withdrawn"], lv=True, sf=True),
	C(),
	F("full_name", reqd=1, lv=True), F("email", options="Email"), F("phone"),
	F("occupation"), F("employer"),
	S("Tenancy"),
	F("move_in_date", "Date"), F("lease_term_months", "Int", default="12"), F("occupants", "Int", default="1"),
	C(), Chk("has_pets"), F("message", "Small Text"),
	S("Documents"), F("documents", "Table", opts="Marketplace Verification Document"),
	S("Decision"), F("decision_notes", "Small Text"),
])

# ============================================================================= Integrations
doctype("Marketplace ERP Installation", INTEG, autoname="format:MPI-{#####}", title_field="installation_label",
        show_title_field_in_link=1, track_changes=1, permissions=perms(manager=FULL, support=READ), fields=[
	F("installation_label", reqd=1, lv=True),
	L("account", "Marketplace Account", reqd=1, lv=True, idx=True),
	Sel("status", ["Pending", "Active", "Suspended", "Revoked"], lv=True, sf=True, ro=True),
	F("site_url", reqd=1, label="ERP Site URL"),
	C(),
	F("installation_id", unique=1, ro=True, label="Installation ID"),
	F("api_key", unique=1, ro=True, label="API Key"),
	F("api_secret", "Password", ro=True, label="API Secret"),
	F("key_generated_on", "Datetime", ro=True),
	S("Lead Delivery"),
	Sel("lead_delivery", ["Push", "Pull", "Push and Pull"]),
	F("webhook_url", description="Set automatically to the connector's lead endpoint on the ERP site."),
	F("webhook_secret", "Password", ro=True),
	S("Health"),
	Sel("health", ["Unknown", "Healthy", "Degraded", "Failing"], lv=True, ro=True),
	F("last_seen_on", "Datetime", ro=True), F("connector_version", ro=True),
	C(), F("consecutive_failures", "Int", ro=True), F("last_error", "Small Text", ro=True),
	F("allowed_ips", "Small Text", label="Allowed IP Addresses", description="Optional. One per line; blank allows any."),
])

doctype("Marketplace Sync Log", INTEG, autoname="hash", in_create=1, sort_field="creation",
        permissions=LOGS, fields=[
	L("installation", "Marketplace ERP Installation", lv=True, sf=True, idx=True),
	L("account", "Marketplace Account", idx=True),
	Sel("operation", ["Handshake", "Upsert", "Bulk Upsert", "Unpublish", "Feature", "Status", "Pull Leads",
	                  "Ack Leads", "Lead Webhook", "Other"], lv=True, sf=True),
	Sel("status", ["Success", "Failed", "Rejected", "Duplicate", "Queued"], lv=True, sf=True),
	F("idempotency_key", unique=1, ro=True),
	C(),
	F("source_doctype"), F("source_name"), L("listing", "Marketplace Property Listing"),
	F("http_status", "Int"), F("duration_ms", "Int"), F("request_ip"),
	S("Detail"), F("message", "Small Text"), F("response", "Code", opts="JSON"),
])

doctype("Marketplace Webhook Delivery", INTEG, autoname="hash", in_create=1, sort_field="creation",
        permissions=LOGS, fields=[
	L("installation", "Marketplace ERP Installation", reqd=1, lv=True, sf=True, idx=True),
	Sel("event", ["lead.created", "lead.updated", "listing.status_changed"], lv=True),
	F("delivery_uid", unique=1, ro=True),
	L("reference_doctype", "DocType"), F("reference_name", "Dynamic Link", opts="reference_doctype"),
	C(),
	Sel("status", ["Pending", "Delivered", "Failed", "Dead"], lv=True, sf=True, idx=True),
	F("attempts", "Int"), F("next_attempt_on", "Datetime", idx=True), F("delivered_on", "Datetime"),
	F("last_response_code", "Int"),
	S("Payload"), F("payload", "Code", opts="JSON"), F("last_error", "Small Text"),
])

doctype("Marketplace API Usage", INTEG, autoname="hash", in_create=1, permissions=LOGS, fields=[
	L("installation", "Marketplace ERP Installation", reqd=1, lv=True, idx=True),
	L("account", "Marketplace Account", idx=True), F("usage_date", "Date", reqd=1, lv=True, idx=True),
	C(), F("requests", "Int", lv=True), F("rejected", "Int", lv=True),
])


# ----------------------------------------------------------------------------- writer
def scrub(name):
	return name.lower().replace(" ", "_").replace("-", "_")


# ----------------------------------------------------------------------------- Public Portal
PORTAL = "Public Portal"
PORTAL_TYPES = ["Agent", "Agency", "Developer", "ERP Customer"]
PORTAL_FONTS = ["Modern Sans", "Classic Serif", "Humanist Sans"]
PORTAL_PERMS = perms(manager=FULL, support=READ, moderator=READ)

doctype("Public Portal Theme", PORTAL, autoname="field:theme_name", permissions=perms(manager=FULL, support=READ),
        fields=[
	F("theme_name", reqd=1, unique=1, lv=True),
	Sel("website_type", ["All"] + PORTAL_TYPES, lv=True, sf=True),
	Sel("layout", ["Showcase", "Classic", "Minimal"], lv=True),
	Chk("is_premium", lv=True), Chk("is_active", default=1, lv=True),
	C(),
	F("default_primary", "Color"), F("default_secondary", "Color"), Sel("default_font", PORTAL_FONTS),
	F("preview_image", "Attach Image"), F("description", "Small Text"),
])

child("Public Portal Listing Setting", PORTAL, [
	L("listing", "Marketplace Property Listing", reqd=1, lv=True),
	Chk("enabled", default=1, lv=True), Chk("featured", lv=True), F("sort_order", "Int", lv=True),
])

doctype("Participant Website", PORTAL, autoname="format:PW-{#####}", title_field="website_name", track_changes=1,
        search_fields="website_name,subdomain,account", permissions=PORTAL_PERMS, fields=[
	L("account", "Marketplace Account", reqd=1, lv=True, sf=True, idx=True),
	Sel("website_type", PORTAL_TYPES, lv=True, sf=True, ro=True),
	L("agent", "Marketplace Agent", idx=True,
	  description="Agent websites show this agent's listings. Leave empty for agency, developer and ERP websites."),
	Sel("status", ["Draft", "Active", "Suspended", "Disabled"], lv=True, sf=True, idx=True),
	C(),
	F("website_name", reqd=1, lv=True), F("subdomain", reqd=1, unique=1, idx=True, lv=True,
	                                       description="Lower case letters, digits and hyphens."),
	F("tagline"), L("theme", "Public Portal Theme"),
	S("Branding"),
	F("logo", "Attach Image"), F("favicon", "Attach Image"), F("banner_image", "Attach Image"),
	C(),
	F("primary_color", "Color"), F("secondary_color", "Color"), Sel("font_family", [""] + PORTAL_FONTS),
	S("Content"),
	F("hero_heading"), F("hero_subheading", "Small Text"), F("about", "Text Editor"),
	C(),
	F("contact_email", options="Email"), F("contact_phone"), F("contact_whatsapp"), F("contact_address", "Small Text"),
	S("Social Links", collapsible=True),
	F("facebook_url"), F("instagram_url"), F("x_url", label="X (Twitter) URL"),
	C(),
	F("linkedin_url"), F("youtube_url"),
	S("Display"),
	Sel("listing_layout", ["Grid", "List"]), F("listings_per_page", "Int", default="12"),
	Sel("default_sort", ["Curated", "Newest", "Price: Low to High", "Price: High to Low"]),
	C(),
	Chk("show_search", default=1), Chk("show_featured", default=1), Chk("show_projects", default=1),
	Chk("show_agents", default=1), F("featured_limit", "Int", default="6"),
	T("SEO"),
	F("seo_title"), F("seo_description", "Small Text"), F("seo_keywords"), F("og_image", "Attach Image"),
	Chk("noindex", label="Ask search engines not to index this website"),
	F("robots_txt", "Small Text", description="Leave empty for the standard robots.txt."),
	T("Listings"),
	F("listing_settings", "Table", opts="Public Portal Listing Setting",
	  description="Presentation only. Ownership, approval and publication always come from the marketplace."),
	T("Administration"),
	F("override_max_domains", "Int", description="0 = use the subscription plan."),
	Sel("customization_override", ["Plan Default", "Granted", "Blocked"]),
	Sel("premium_themes_override", ["Plan Default", "Granted", "Blocked"]),
	Sel("analytics_override", ["Plan Default", "Granted", "Blocked"]),
	C(),
	F("activated_on", "Datetime", ro=True), F("cache_version", "Int", ro=True, default="0"),
	F("total_visits", "Int", ro=True), F("total_property_views", "Int", ro=True), F("total_enquiries", "Int", ro=True),
	F("admin_notes", "Small Text"),
])

doctype("Public Portal Domain", PORTAL, autoname="field:domain", track_changes=1, permissions=PORTAL_PERMS, fields=[
	F("domain", reqd=1, unique=1, lv=True), L("website", "Participant Website", reqd=1, lv=True, sf=True, idx=True),
	Sel("kind", ["Subdomain", "Custom"], lv=True, ro=True),
	Sel("status", ["Pending Verification", "Active", "Failed", "Disabled"], lv=True, sf=True, idx=True),
	Chk("is_primary", lv=True),
	C(),
	Sel("redirect_mode", ["None", "Redirect www to apex", "Redirect apex to www"]),
	F("verification_token", ro=True), F("verified_on", "Datetime", ro=True), F("last_checked_on", "Datetime", ro=True),
	F("last_error", "Small Text", ro=True),
	S("SSL"),
	Sel("ssl_status", ["Not Required", "Pending", "Issued", "Failed", "Expired", "Unknown"], lv=True, sf=True),
	F("ssl_expires_on", "Datetime", ro=True), F("ssl_checked_on", "Datetime", ro=True),
])

doctype("Public Portal Page", PORTAL, autoname="format:PPG-{#####}", title_field="title", permissions=PORTAL_PERMS,
        fields=[
	L("website", "Participant Website", reqd=1, lv=True, sf=True, idx=True),
	Sel("page_type", ["About", "Contact", "Services", "Team", "Privacy Policy", "Terms and Conditions", "Custom"],
	    lv=True, sf=True),
	F("title", reqd=1, lv=True), F("slug", idx=True, lv=True),
	C(),
	Chk("is_published", default=1, lv=True), Chk("show_in_menu", default=1), F("sort_order", "Int"),
	F("meta_description", "Small Text"),
	F("content", "Text Editor"),
])

doctype("Public Portal Publish Log", PORTAL, autoname="format:PPL-{YYYY}-{#######}", sort_field="creation",
        permissions=perms(manager=FULL, support=READ), fields=[
	L("website", "Participant Website", lv=True, sf=True, idx=True),
	Sel("event", ["Website", "Activated", "Deactivated", "Listing Added", "Listing Updated", "Listing Removed", "Domain",
	              "Cache", "Render", "Enquiry", "Aggregation"], lv=True, sf=True),
	Sel("status", ["Success", "Failed", "Info"], lv=True, sf=True),
	F("reference_doctype"), F("reference_name"), F("message", "Small Text", lv=True),
])

doctype("Public Portal Daily Stat", PORTAL, autoname="hash", permissions=perms(manager=FULL, support=READ), fields=[
	L("website", "Participant Website", reqd=1, lv=True, idx=True), F("stat_date", "Date", reqd=1, lv=True, idx=True),
	C(),
	F("visits", "Int", lv=True), F("property_views", "Int", lv=True), F("project_views", "Int"),
	F("searches", "Int"), F("enquiries", "Int", lv=True), F("contact_clicks", "Int"),
])

doctype("Public Portal Settings", PORTAL, issingle=1, permissions=perms(manager=FULL, support=READ), fields=[
	F("root_domain", description="Participant subdomains are created under this domain, e.g. thinknxg.estate."),
	F("cname_target", description="Host name customers point their CNAME record at, e.g. sites.thinknxg.estate."),
	F("server_ips", "Small Text", description="IPv4 addresses for A records, one per line."),
	L("default_theme", "Public Portal Theme"),
	C(),
	F("reserved_subdomains", "Small Text",
	  default="www\napi\napp\nadmin\nmail\nsites\nportal\nsupport\nshop\nblog\nhelp\nstatic\nassets\ncdn"),
	Chk("allow_path_access", default=1,
	    description="Also serve each website at /sites/<subdomain> (preview and fallback; never indexed)."),
	F("cache_ttl_seconds", "Int", default="300"), F("analytics_retention_days", "Int", default="400"),
	S("SSL and domain monitoring"),
	Sel("ssl_mode", ["Managed by hosting", "Webhook", "Manual"],
	    description="Managed by hosting: the platform (reverse proxy, thinkNXG Cloud) issues and renews certificates. "
	                "Webhook: the URL below is called when a custom domain is verified."),
	F("ssl_webhook_url"), Chk("monitor_ssl", default=1, label="Check certificates on a schedule"),
	C(),
	F("domain_check_interval_hours", "Int", default="6"), F("ssl_expiry_warning_days", "Int", default="14"),
])


def build(d):
	fields = []
	for i, f in enumerate(d["fields"]):
		f = dict(f)
		fields.append(f)
	out = {
		"actions": [], "allow_rename": 0, "creation": MODIFIED, "doctype": "DocType", "engine": "InnoDB",
		"field_order": [f["fieldname"] for f in fields], "fields": fields, "index_web_pages_for_search": 0,
		"links": [], "modified": MODIFIED, "modified_by": "Administrator", "module": d["module"],
		"name": d["name"], "owner": "Administrator", "permissions": d["permissions"],
		"sort_field": d.get("sort_field", "creation"), "sort_order": d.get("sort_order", "DESC"), "states": [],
		"row_format": "Dynamic",
	}
	for key in ("autoname", "istable", "issingle", "editable_grid", "is_tree", "nsm_parent_field", "title_field",
	            "show_title_field_in_link", "search_fields", "track_changes", "image_field", "in_create"):
		if key in d:
			out[key] = d[key]
	if d.get("istable"):
		out["permissions"] = []
	if "autoname" in d and d["autoname"].startswith("field:"):
		out["naming_rule"] = "By fieldname"
	elif "autoname" in d and d["autoname"].startswith("format:"):
		out["naming_rule"] = "Expression"
	elif d.get("autoname") == "hash":
		out["naming_rule"] = "Random"
	elif d.get("autoname") == "naming_series:":
		out["naming_rule"] = "By \"Naming Series\" field"
	return out


CONTROLLER = '''# Copyright (c) 2026, Kreatao and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class {cls}(Document):
	pass
'''


def main():
	seen = set()
	for d in DOCTYPES:
		if d["name"] in seen:
			sys.exit(f"duplicate doctype {d['name']}")
		seen.add(d["name"])
		names = [f["fieldname"] for f in d["fields"]]
		dupes = {n for n in names if names.count(n) > 1}
		if dupes:
			sys.exit(f"{d['name']}: duplicate fields {dupes}")
		folder = os.path.join(ROOT, APP, MODULES[d["module"]], "doctype", scrub(d["name"]))
		os.makedirs(folder, exist_ok=True)
		for init in (os.path.join(folder, "__init__.py"), os.path.join(folder, "..", "__init__.py"),
		             os.path.join(folder, "..", "..", "__init__.py")):
			if not os.path.exists(init):
				open(init, "w").close()
		with open(os.path.join(folder, scrub(d["name"]) + ".json"), "w") as fh:
			json.dump(build(d), fh, indent=1, sort_keys=True, ensure_ascii=False)
			fh.write("\n")
		py = os.path.join(folder, scrub(d["name"]) + ".py")
		if not os.path.exists(py):
			with open(py, "w") as fh:
				fh.write(CONTROLLER.format(cls=d["name"].replace(" ", "")))
	print(f"{len(DOCTYPES)} doctypes written")


if __name__ == "__main__":
	main()
