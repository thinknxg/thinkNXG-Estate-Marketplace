"""Featured placements and advertising.

A Marketplace Promotion puts a listing, agent, agency/developer account or project into a paid
placement for a period. It is bought with featured credits (from the plan or a credit pack) or
paid for through an order. The scheduler activates and expires promotions every 15 minutes and
mirrors the effect onto the promoted record (featured_level, featured_until, top_search_until),
which is what search ordering and the homepage read.
"""

import random

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, get_datetime, now_datetime

from thinknxg_estate_marketplace.services import entitlements

LISTING_LEVEL = {"Featured Listing": 1, "Homepage Featured": 1, "Location Promotion": 1, "Category Promotion": 1,
                 "Premium Listing": 2, "Spotlight Listing": 3}
SUBJECT_FOR = {
	"Featured Listing": "Marketplace Property Listing", "Premium Listing": "Marketplace Property Listing",
	"Spotlight Listing": "Marketplace Property Listing", "Top Search Placement": "Marketplace Property Listing",
	"Homepage Featured": "Marketplace Property Listing", "Location Promotion": "Marketplace Property Listing",
	"Category Promotion": "Marketplace Property Listing", "Featured Agent": "Marketplace Agent",
	"Featured Agency": "Marketplace Account", "Featured Developer": "Marketplace Account",
	"Featured Project": "Marketplace Project",
}


def rank_score(doc, ent=None):
	"""Organic ranking: plan priority, verification, photos, completeness, freshness."""
	ent = ent or entitlements.get(doc.account)
	score = cint(ent.priority_boost) * 2
	score += 3 if doc.is_verified else 0
	score += min(len(doc.images or []), 10) * 0.5
	score += 1 if doc.latitude and doc.longitude else 0
	score += 1 if doc.video_urls or doc.virtual_tour_url else 0
	score += 1 if doc.floor_plans else 0
	age = date_diff(now_datetime(), get_datetime(doc.published_on or now_datetime()))
	score += max(0, 5 - age / 6)  # fades over a month
	return round(score, 2)


def _check_subject(account, subject_type, subject, placement):
	expected = SUBJECT_FOR.get(placement)
	if expected != subject_type:
		frappe.throw(_("{0} is for a {1}.").format(placement, frappe._(expected)))
	owner = account if subject_type == "Marketplace Account" and subject == account else \
		frappe.db.get_value(subject_type, subject, "account")
	if owner != account:
		frappe.throw(_("You can only promote your own records."), frappe.PermissionError)
	if subject_type == "Marketplace Property Listing":
		if frappe.db.get_value(subject_type, subject, "status") != "Published":
			frappe.throw(_("Only published listings can be promoted."))
	if placement == "Featured Developer" and frappe.db.get_value("Marketplace Account", account,
	                                                             "account_type") != "Developer":
		frappe.throw(_("Featured Developer is for developer accounts."))
	if placement == "Featured Agency" and frappe.db.get_value("Marketplace Account", account,
	                                                          "account_type") not in ("Agency", "Broker"):
		frappe.throw(_("Featured Agency is for agency accounts."))


def create(account, subject_type, subject, package, funded_by, order=None, target_location=None,
           target_category=None, start_on=None, campaign=None):
	pkg = frappe.get_doc("Marketplace Promotion Package", package)
	if not pkg.is_active:
		frappe.throw(_("This promotion package is no longer offered."))
	_check_subject(account, subject_type, subject, pkg.placement)
	if pkg.placement == "Location Promotion" and not target_location:
		frappe.throw(_("Choose the location to promote in."))
	if pkg.placement == "Category Promotion" and not target_category:
		frappe.throw(_("Choose the category to promote in."))
	start = get_datetime(start_on) if start_on else now_datetime()
	# stacking: a second promotion of the same placement starts when the current one ends
	current_end = frappe.db.sql("""SELECT MAX(end_on) FROM `tabMarketplace Promotion`
		WHERE subject_type = %s AND subject = %s AND placement = %s AND status IN ('Active', 'Scheduled')""",
	                            (subject_type, subject, pkg.placement))[0][0]
	if current_end and get_datetime(current_end) > start:
		start = get_datetime(current_end)
	promo = frappe.get_doc({
		"doctype": "Marketplace Promotion", "subject_type": subject_type, "subject": subject, "account": account,
		"placement": pkg.placement, "package": pkg.name, "start_on": start,
		"end_on": add_days(start, cint(pkg.duration_days)), "status": "Scheduled", "funded_by": funded_by,
		"order": order, "target_location": target_location, "target_category": target_category,
		"campaign": campaign,
	})
	promo.insert(ignore_permissions=True)
	if funded_by == "Credits":
		if not cint(pkg.credits_cost):
			frappe.throw(_("This package cannot be bought with credits."))
		entitlements.spend_credits(account, pkg.credits_cost, "Marketplace Promotion", promo.name,
		                           remarks=f"{pkg.placement} · {subject}")
		promo.db_set("credits_used", cint(pkg.credits_cost))
	activate_and_expire(only=promo.name)
	return promo.name


def buy_with_credits(account, subject_type, subject, package, target_location=None, target_category=None):
	return create(account, subject_type, subject, package, "Credits", target_location=target_location,
	              target_category=target_category)


def cancel(promotion, refund=True):
	promo = frappe.get_doc("Marketplace Promotion", promotion)
	if promo.status not in ("Scheduled", "Active"):
		return promo
	if refund and promo.credits_used and promo.status == "Scheduled":
		entitlements.add_credits(promo.account, promo.credits_used, "Refund", "Marketplace Promotion", promo.name)
	promo.db_set("status", "Cancelled")
	_apply(promo.subject_type, promo.subject)
	return promo


def activate_and_expire(only=None):
	now = now_datetime()
	filters = {"status": ["in", ("Scheduled", "Active")]}
	if only:
		filters["name"] = only
	touched = set()
	for p in frappe.get_all("Marketplace Promotion", filters=filters,
	                        fields=["name", "status", "start_on", "end_on", "subject_type", "subject"]):
		new = p.status
		if get_datetime(p.end_on) <= now:
			new = "Expired"
		elif get_datetime(p.start_on) <= now:
			new = "Active"
		if new != p.status:
			frappe.db.set_value("Marketplace Promotion", p.name, "status", new)
			touched.add((p.subject_type, p.subject))
		elif only:
			touched.add((p.subject_type, p.subject))
	for subject_type, subject in touched:
		_apply(subject_type, subject)
	if touched:
		from thinknxg_estate_marketplace.services import search
		search.invalidate_cache()
		frappe.cache.delete_value("mp_home_featured")
	return len(touched)


def _apply(subject_type, subject):
	"""Mirror active promotions onto the promoted record."""
	active = frappe.get_all("Marketplace Promotion",
	                        filters={"subject_type": subject_type, "subject": subject, "status": "Active"},
	                        fields=["placement", "end_on"])
	if subject_type == "Marketplace Property Listing":
		level = max([LISTING_LEVEL.get(a.placement, 0) for a in active] or [0])
		featured_until = max([a.end_on for a in active if a.placement in LISTING_LEVEL] or [None], key=_dt)
		top_until = max([a.end_on for a in active if a.placement == "Top Search Placement"] or [None], key=_dt)
		frappe.db.set_value(subject_type, subject, {"featured_level": level, "featured_until": featured_until,
		                                            "top_search_until": top_until}, update_modified=False)
	elif frappe.get_meta(subject_type).has_field("featured_until"):
		until = max([a.end_on for a in active] or [None], key=_dt)
		frappe.db.set_value(subject_type, subject, "featured_until", until, update_modified=False)


def _dt(value):
	return get_datetime(value) if value else get_datetime("1900-01-01")


def homepage_featured(limit=8):
	"""Weighted rotation of Homepage Featured and Spotlight listings (Spotlight weighs 3x), cached 5 min."""
	cached = frappe.cache.get_value("mp_home_featured")
	if cached is None:
		cached = frappe.db.sql("""SELECT p.subject AS listing, p.name AS promotion, p.placement
			FROM `tabMarketplace Promotion` p
			JOIN `tabMarketplace Property Listing` l ON l.name = p.subject
			WHERE p.status = 'Active' AND p.subject_type = 'Marketplace Property Listing'
			AND p.placement IN ('Homepage Featured', 'Spotlight Listing', 'Premium Listing') AND l.is_public = 1
			LIMIT 200""", as_dict=True)
		frappe.cache.set_value("mp_home_featured", cached, expires_in_sec=300)
	pool = list(cached)
	picked = []
	while pool and len(picked) < limit:
		weights = [3 if p["placement"] == "Spotlight Listing" else 1 for p in pool]
		choice = random.choices(pool, weights=weights, k=1)[0]
		pool.remove(choice)
		if choice["listing"] not in [p["listing"] for p in picked]:
			picked.append(choice)
	return picked


def featured_profiles(placement, limit=8):
	doctype = SUBJECT_FOR[placement]
	return frappe.db.sql(f"""SELECT DISTINCT subject FROM `tabMarketplace Promotion`
		WHERE status = 'Active' AND placement = %s AND subject_type = %s LIMIT %s""",
	                     (placement, doctype, limit), pluck=True)


def active_ad(slot, country=None):
	now = now_datetime()
	ads = frappe.get_all("Marketplace Advertisement",
	                     filters={"slot": slot, "status": ["in", ("Active", "Scheduled")], "start_on": ["<=", now],
	                              "end_on": [">=", now]},
	                     fields=["name", "ad_title", "image", "image_mobile", "link_url", "alt_text", "weight",
	                             "target_country"], limit=50)
	ads = [a for a in ads if not a.target_country or a.target_country == country]
	if not ads:
		return None
	ad = random.choices(ads, weights=[max(cint(a.weight), 1) for a in ads], k=1)[0]
	frappe.db.sql("UPDATE `tabMarketplace Advertisement` SET impressions = impressions + 1 WHERE name = %s", ad.name)
	return ad


def promotion_stats(account):
	return frappe.get_all("Marketplace Promotion", filters={"account": account},
	                      fields=["name", "subject_type", "subject", "placement", "status", "start_on", "end_on",
	                              "impressions", "clicks", "leads", "credits_used", "funded_by"],
	                      order_by="creation desc", limit=200)


def price_of(package):
	pkg = frappe.db.get_value("Marketplace Promotion Package", package, ["price", "currency", "credits_cost"],
	                          as_dict=True)
	return flt(pkg.price), pkg.currency, cint(pkg.credits_cost)
