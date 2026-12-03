"""Marketplace listing lifecycle.

    Draft --submit--> Pending Review --approve--> Published --expire--> Expired
                   \\-(no moderation / trusted)-> Published        \\--renew--> Published
    Published --unpublish--> Unpublished --resubmit--> Pending Review / Published
    Pending Review --reject--> Rejected --resubmit--> Pending Review
    any --suspend (moderator)--> Suspended --reinstate--> Published
    any --archive--> Archived (sold, rented, withdrawn)

The `status` field is read-only on the form and changes only here (flags.mp_status_change).
`is_public` is derived: Published, not past expiry, and the publishing account is Active.
Historical leads, stats and promotions are never deleted when a listing leaves the website.
"""

import hashlib
import json
import re

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe import _
from frappe.utils import (
	add_days, cint, cstr, flt, getdate, now_datetime, nowdate, strip_html,
)

from thinknxg_estate_marketplace.services import entitlements
from thinknxg_estate_marketplace.services.accounts import slugify, unique_slug

SQFT_TO_SQM = 0.09290304
PERIOD_TO_YEAR = {"Total": None, "Per Year": 1, "Per Month": 12, "Per Week": 52, "Per Night": 365}
CONTENT_FIELDS = ("title", "description", "category", "location", "transaction_type")


def settings():
	return frappe.get_cached_doc("Marketplace Settings")


# ----------------------------------------------------------------------------- validation (controller)
def validate(doc):
	"""Called from the DocType controller's validate()."""
	if doc.status and not doc.is_new() and doc.has_value_changed("status") and not doc.flags.mp_status_change:
		frappe.throw(_("Use the publishing actions to change a listing's status."))
	doc.title = strip_html(cstr(doc.title)).strip()
	if len(doc.title) < 10:
		frappe.throw(_("Give the listing a descriptive title (at least 10 characters)."))
	_validate_ownership(doc)
	_validate_category(doc)
	_normalise_numbers(doc)
	_derive_location(doc)
	_normalise_price(doc)
	_validate_media(doc)
	_set_cover(doc)
	if not doc.route:
		doc.route = unique_slug("Marketplace Property Listing", _route_base(doc), "route", exclude=doc.name)
	if not doc.source_system:
		doc.source_system = "Marketplace"
	from thinknxg_estate_marketplace.services import quality
	quality.assess(doc)
	set_public_flag(doc)


def _route_base(doc):
	purpose = "for-sale" if doc.transaction_type == "Sale" else "for-rent"
	beds = f"{doc.bedrooms}-bed-" if cint(doc.bedrooms) else ""
	cat = slugify(frappe.db.get_value("Marketplace Property Category", doc.category, "slug") or doc.category)
	place = slugify(doc.area_name or doc.city_name or "")
	ref = slugify(doc.name or frappe.generate_hash(length=6))
	return "-".join(p for p in (beds + cat, purpose, place, ref) if p)


def _validate_ownership(doc):
	if not doc.account:
		frappe.throw(_("A listing must belong to an account."))
	if doc.agent and frappe.db.get_value("Marketplace Agent", doc.agent, "account") != doc.account:
		frappe.throw(_("The agent belongs to another account."), frappe.PermissionError)
	if doc.branch and frappe.db.get_value("Marketplace Agency Branch", doc.branch, "account") != doc.account:
		frappe.throw(_("The branch belongs to another account."), frappe.PermissionError)
	if doc.project and frappe.db.get_value("Marketplace Project", doc.project, "account") != doc.account:
		frappe.throw(_("The project belongs to another developer."), frappe.PermissionError)
	if not doc.agent:
		doc.agent = frappe.db.get_value("Marketplace Agent", {"account": doc.account, "is_active": 1}, "name",
		                                order_by="creation asc")


def _validate_category(doc):
	cat = frappe.db.get_value("Marketplace Property Category", doc.category, ["is_active", "segment", "has_bedrooms"],
	                          as_dict=True)
	if not cat or not cat.is_active:
		frappe.throw(_("Choose an active property category."))
	doc.segment = cat.segment
	if not cat.has_bedrooms:
		doc.bedrooms = 0
	if doc.transaction_type == "Sale":
		doc.rental_term = ""
	elif not doc.rental_term:
		doc.rental_term = "Long Term"


def _normalise_numbers(doc):
	for field in ("bedrooms", "bathrooms", "parking_spaces", "floor_number", "total_floors", "cheques"):
		if cint(doc.get(field)) < 0:
			frappe.throw(_("{0} cannot be negative.").format(doc.meta.get_label(field)))
	if doc.year_built and not (1800 <= cint(doc.year_built) <= getdate().year + 10):
		frappe.throw(_("Year built looks wrong."))
	factor = SQFT_TO_SQM if doc.area_unit == "sqft" else 1
	doc.area_sqm = round(flt(doc.built_up_area) * factor, 2) if doc.built_up_area else 0
	doc.plot_area_sqm = round(flt(doc.plot_area) * factor, 2) if doc.plot_area else 0
	if flt(doc.built_up_area) < 0 or flt(doc.plot_area) < 0:
		frappe.throw(_("Areas cannot be negative."))


def _derive_location(doc):
	loc = frappe.db.get_value("Marketplace Location", doc.location,
	                          ["lft", "rgt", "country", "location_type", "latitude", "longitude"], as_dict=True)
	if not loc:
		frappe.throw(_("Choose a valid location."))
	chain = frappe.db.sql("""SELECT location_name, location_type FROM `tabMarketplace Location`
		WHERE lft <= %s AND rgt >= %s ORDER BY lft DESC""", (loc.lft, loc.rgt), as_dict=True)
	doc.country = loc.country
	doc.location_label = ", ".join(c.location_name for c in chain if c.location_type != "State")
	doc.city_name = next((c.location_name for c in chain if c.location_type == "City"), None)
	doc.area_name = next((c.location_name for c in chain if c.location_type in ("Area", "Community",
	                                                                          "Neighborhood")), None)
	if not (doc.latitude or doc.longitude) and (loc.latitude or loc.longitude):
		doc.latitude, doc.longitude = loc.latitude, loc.longitude
	if doc.latitude and not -90 <= flt(doc.latitude) <= 90 or doc.longitude and not -180 <= flt(doc.longitude) <= 180:
		frappe.throw(_("Latitude or longitude is out of range."))


def exchange_rate(currency):
	"""Value of one unit of `currency` in the base currency (1 when unknown, logged)."""
	base = settings().base_currency
	if not currency or currency == base:
		return 1.0
	for row in settings().exchange_rates or []:
		if row.currency == currency and flt(row.rate_to_base):
			return flt(row.rate_to_base)
	if frappe.db.exists("DocType", "Currency Exchange"):
		rate = frappe.db.get_value("Currency Exchange", {"from_currency": currency, "to_currency": base},
		                           "exchange_rate", order_by="date desc")
		if flt(rate):
			return flt(rate)
	return 0.0


def _normalise_price(doc):
	if flt(doc.price) < 0:
		frappe.throw(_("Price cannot be negative."))
	if not doc.price_on_request and not flt(doc.price):
		frappe.throw(_("Enter a price, or tick Price on Request."))
	if doc.transaction_type == "Sale":
		doc.price_period = "Total"
	elif doc.price_period in (None, "", "Total"):
		doc.price_period = "Per Year" if doc.rental_term in ("Long Term", "") else "Per Month"
	rate = exchange_rate(doc.currency)
	doc.price_base = round(flt(doc.price) * rate, 2) if rate else 0
	multiplier = PERIOD_TO_YEAR.get(doc.price_period)
	doc.annual_price_base = round(doc.price_base * multiplier, 2) if multiplier else doc.price_base


def _validate_media(doc):
	ent = entitlements.get(doc.account)
	limit = max(cint(ent.max_media_per_listing), 1)
	if len(doc.images or []) > limit:
		frappe.throw(_("Your plan allows {0} photos per listing.").format(limit))
	links = [l.strip() for l in cstr(doc.video_urls).splitlines() if l.strip()]
	max_links = cint(settings().max_video_links) or 5
	if len(links) > max_links:
		frappe.throw(_("Add at most {0} video links.").format(max_links))
	for link in links + ([doc.virtual_tour_url] if doc.virtual_tour_url else []):
		if not re.match(r"^https://", link):
			frappe.throw(_("Video and virtual tour links must start with https://"))
	doc.video_urls = "\n".join(links)
	for row in doc.images or []:
		if row.is_new() or not row.processing_status:
			row.processing_status = "Pending"


def _set_cover(doc):
	images = doc.images or []
	cover = next((i for i in images if i.is_cover), images[0] if images else None)
	for i in images:
		i.is_cover = 1 if i is cover else 0
	doc.cover_image = (cover.thumbnail or cover.image) if cover else None


def set_public_flag(doc):
	account_active = frappe.db.get_value("Marketplace Account", doc.account, "status") == "Active"
	not_expired = not doc.expires_on or getdate(doc.expires_on) >= getdate()
	doc.is_public = 1 if (doc.status == "Published" and not_expired and account_active) else 0


# ----------------------------------------------------------------------------- transitions
def _set_status(doc, status, note=None, save=True):
	doc.flags.mp_status_change = True
	old = doc.status
	doc.status = status
	if note:
		doc.moderation_notes = cstr(note)[:1000]
	if save:
		doc.save(ignore_permissions=True)
		if old != status:
			doc.add_comment("Info", _("Status: {0} → {1}{2}").format(old, status, f" ({note})" if note else ""))
			_on_status_change(doc, old)
	return doc


def _on_status_change(doc, old):
	from thinknxg_estate_marketplace.services import notifications, search
	search.invalidate_cache()
	if doc.status in ("Published", "Rejected", "Suspended", "Expired"):
		notifications.listing_status_changed(doc, old)
	if doc.erp_installation:
		from thinknxg_estate_marketplace.services import webhooks_out
		webhooks_out.queue_listing_status(doc, old)


def needs_review(doc):
	s = settings()
	if not cint(s.require_moderation):
		return False
	acc = frappe.db.get_value("Marketplace Account", doc.account, ["is_trusted", "verification_status"], as_dict=True)
	if cint(s.auto_approve_trusted) and (acc.is_trusted or acc.verification_status == "Verified"):
		return bool(doc.is_suspicious)
	return True


def submit(doc):
	"""Owner action: send a Draft / Rejected / Unpublished / Expired listing to the website."""
	if doc.status not in ("Draft", "Rejected", "Unpublished", "Expired", "Pending Review"):
		frappe.throw(_("A {0} listing cannot be submitted.").format(doc.status))
	if not doc.images:
		frappe.throw(_("Add at least one photo before publishing."))
	if strip_html(cstr(doc.description)).strip().__len__() < 30:
		frappe.throw(_("Add a description of at least 30 characters before publishing."))
	entitlements.assert_can_publish(doc.account, listing=doc.name)
	doc.submitted_on = now_datetime()
	doc.off_market_reason = ""
	if needs_review(doc):
		return _set_status(doc, "Pending Review")
	return publish(doc, reviewer=None)


def publish(doc, reviewer=None, note=None):
	ent = entitlements.assert_can_publish(doc.account, listing=doc.name)
	days = cint(ent.listing_duration_days) or cint(settings().default_listing_days) or 60
	if not doc.published_on:
		doc.published_on = now_datetime()
	if not doc.expires_on or getdate(doc.expires_on) < getdate():
		doc.expires_on = add_days(nowdate(), days)
	if reviewer:
		doc.reviewed_by, doc.reviewed_on = reviewer, now_datetime()
	from thinknxg_estate_marketplace.services import promotions
	doc.rank_score = promotions.rank_score(doc, ent)
	return _set_status(doc, "Published", note)


def approve(doc, reviewer, note=None):
	if doc.status not in ("Pending Review", "Suspended", "Rejected"):
		frappe.throw(_("Only listings waiting for review, rejected or suspended can be approved."))
	return publish(doc, reviewer=reviewer, note=note)


def reject(doc, reviewer, reason):
	if not cstr(reason).strip():
		frappe.throw(_("Give a reason so the publisher can fix the listing."))
	doc.reviewed_by, doc.reviewed_on = reviewer, now_datetime()
	return _set_status(doc, "Rejected", reason)


def suspend(doc, reviewer, reason):
	if not cstr(reason).strip():
		frappe.throw(_("Give a reason for suspending the listing."))
	doc.reviewed_by, doc.reviewed_on = reviewer, now_datetime()
	return _set_status(doc, "Suspended", reason)


def unpublish(doc, reason="Withdrawn", note=None):
	if doc.status == "Suspended":
		frappe.throw(_("Suspended listings are handled by the marketplace team."))
	doc.off_market_reason = reason if reason in ("Sold", "Rented", "Withdrawn", "Quota Exceeded",
	                                             "Source Unavailable") else "Withdrawn"
	target = "Archived" if doc.off_market_reason in ("Sold", "Rented") else "Unpublished"
	return _set_status(doc, target, note)


def renewal_fee():
	"""(fee, currency) charged to renew one listing; a fee of 0 means renewals are free."""
	s = settings()
	return flt(s.listing_renewal_fee), s.base_currency


def renew_paid(name, order):
	"""Renew after the renewal order was paid. Safe to call again for the same order."""
	doc = frappe.get_doc("Marketplace Property Listing", name)
	if cstr(doc.last_renewal_order) == order:
		return doc.name
	renew(doc, paid=True)
	frappe.db.set_value("Marketplace Property Listing", doc.name, "last_renewal_order", order, update_modified=False)
	return doc.name


def renew(doc, paid=False):
	"""Extend a published or expired listing by the plan's listing duration.

	When the marketplace charges a renewal fee the extension is applied only after the order is paid
	(`paid=True`, from order fulfilment); the portal sends the owner to checkout instead.
	"""
	if not paid and renewal_fee()[0] > 0:
		frappe.throw(_("Renewing this listing requires payment. Use the Renew button to pay."))
	if doc.status not in ("Published", "Expired"):
		frappe.throw(_("Only published or expired listings can be renewed."))
	ent = entitlements.assert_can_publish(doc.account, listing=doc.name)
	days = cint(ent.listing_duration_days) or cint(settings().default_listing_days) or 60
	start = max(getdate(doc.expires_on or nowdate()), getdate())
	doc.expires_on = add_days(start, days)
	doc.last_renewed_on = nowdate()
	if doc.status == "Expired":
		if needs_review(doc):
			return _set_status(doc, "Pending Review", _("Renewed"))
		return _set_status(doc, "Published", _("Renewed"))
	doc.save(ignore_permissions=True)
	return doc


def content_changed(doc):
	return any(doc.has_value_changed(f) for f in CONTENT_FIELDS)


# ----------------------------------------------------------------------------- scheduled
def expire_listings():
	names = frappe.get_all("Marketplace Property Listing",
	                       filters={"status": "Published", "expires_on": ["<", nowdate()]}, pluck="name")
	for name in names:
		doc = frappe.get_doc("Marketplace Property Listing", name)
		_set_status(doc, "Expired", _("Listing period ended"))
		db_commit()
	return len(names)


def send_expiry_notices():
	days = cint(settings().expiry_notice_days) or 7
	target = add_days(nowdate(), days)
	from thinknxg_estate_marketplace.services import notifications
	for row in frappe.get_all("Marketplace Property Listing",
	                          filters={"status": "Published", "expires_on": target},
	                          fields=["name", "title", "account", "expires_on", "route"]):
		notifications.listing_expiring(row)


def refresh_public_flags(account):
	"""Recompute is_public for every listing of an account (after suspension or reinstatement)."""
	status = frappe.db.get_value("Marketplace Account", account, "status")
	frappe.db.sql("""UPDATE `tabMarketplace Property Listing`
		SET is_public = IF(status = 'Published' AND %(active)s AND (expires_on IS NULL OR expires_on >= CURDATE()), 1, 0)
		WHERE account = %(account)s""", {"active": 1 if status == "Active" else 0, "account": account})
	from thinknxg_estate_marketplace.services import search
	search.invalidate_cache()


def enforce_quota(account):
	"""After a downgrade or lapse: unpublish the lowest-ranked listings above the new quota."""
	ent = entitlements.get(account, use_cache=False)
	if ent.unlimited_listings:
		return []
	limit = cint(ent.max_active_listings)
	live = frappe.get_all("Marketplace Property Listing",
	                      filters={"account": account, "status": ["in", entitlements.QUOTA_STATUSES]},
	                      fields=["name"], order_by="featured_level desc, rank_score desc, published_on desc")
	removed = []
	for row in live[limit:]:
		doc = frappe.get_doc("Marketplace Property Listing", row.name)
		unpublish(doc, "Quota Exceeded", _("Plan limit of {0} active listings").format(limit))
		removed.append(row.name)
	return removed


def payload_hash(data):
	return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
