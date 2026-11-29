"""Listing quality and fraud signals: duplicates, duplicate photos, scam phrases, price anomalies.

Signals never delete anything. A suspicious listing goes to the moderation queue instead of
straight to the website (see listings.needs_review) and the reasons are shown to moderators.
"""

import re

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe import _
from frappe.utils import add_days, cint, cstr, flt, nowdate, strip_html

PRICE_FLOOR_RATIO = 0.25  # under a quarter of the local median is suspicious
MIN_SAMPLE = 8            # listings needed before the median means anything


def normalise_text(text):
	return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", strip_html(cstr(text)).lower(), flags=re.UNICODE)).strip()


def fingerprint(doc):
	"""Same property published twice, whoever publishes it.

	- with its own map pin: same pin (about 100 m), deal, category, bedrooms, size band and floor;
	- with an advertising permit: same permit and deal;
	- otherwise: same place, deal and title (a straight repost).
	Coordinates copied from the location (no pin of its own) are not precise enough to compare:
	every flat in a tower would match."""
	loc = frappe.db.get_value("Marketplace Location", doc.location, ["latitude", "longitude"], as_dict=True) or {}
	own_pin = doc.latitude and doc.longitude and (
		round(flt(doc.latitude), 5) != round(flt(loc.get("latitude")), 5)
		or round(flt(doc.longitude), 5) != round(flt(loc.get("longitude")), 5))
	if own_pin:
		size = int(flt(doc.area_sqm) // 5) if doc.area_sqm else ""
		parts = ("pin", doc.transaction_type, doc.category, cint(doc.bedrooms),
		         f"{round(flt(doc.latitude), 3)}:{round(flt(doc.longitude), 3)}", size, doc.floor_number or "")
	elif doc.permit_number:
		parts = ("permit", doc.transaction_type, normalise_text(doc.permit_number))
	else:
		parts = ("title", doc.transaction_type, doc.location or "", normalise_text(doc.title)[:80])
	return "|".join(str(p) for p in parts)


def assess(doc):
	s = frappe.get_cached_doc("Marketplace Settings")
	reasons = []
	doc.fingerprint = fingerprint(doc)
	doc.duplicate_of = None
	if cint(s.duplicate_detection):
		dup = frappe.db.get_value("Marketplace Property Listing",
		                          {"fingerprint": doc.fingerprint, "name": ["!=", doc.name or ""],
		                           "status": ["in", ("Published", "Pending Review")]},
		                          ["name", "account"], as_dict=True)
		if dup:
			doc.duplicate_of = dup.name
			reasons.append(_("Looks like listing {0}{1}.").format(
				dup.name, "" if dup.account == doc.account else _(" from another publisher")))
	text = normalise_text(f"{doc.title} {doc.description}")
	for phrase in cstr(s.suspicious_keywords).splitlines():
		phrase = normalise_text(phrase)
		if phrase and phrase in text:
			reasons.append(_("Contains a phrase often used in scams: \"{0}\".").format(phrase))
	anomaly = price_anomaly(doc)
	if anomaly:
		reasons.append(anomaly)
	if cint(s.image_duplicate_detection):
		reasons.extend(duplicate_photo_reasons(doc))
	doc.is_suspicious = 1 if reasons else 0
	doc.suspicion_reasons = "\n".join(reasons)


def price_anomaly(doc):
	if not flt(doc.annual_price_base) or not doc.city_name:
		return None
	rows = frappe.db.sql("""SELECT annual_price_base FROM `tabMarketplace Property Listing`
		WHERE is_public = 1 AND city_name = %s AND category = %s AND transaction_type = %s
		AND annual_price_base > 0 AND name != %s ORDER BY annual_price_base LIMIT 500""",
	                     (doc.city_name, doc.category, doc.transaction_type, doc.name or ""))
	if len(rows) < MIN_SAMPLE:
		return None
	median = rows[len(rows) // 2][0]
	if flt(doc.annual_price_base) < median * PRICE_FLOOR_RATIO:
		return _("Price is far below similar listings in {0}.").format(doc.city_name)
	return None


def duplicate_photo_reasons(doc):
	hashes = [i.phash for i in doc.images or [] if i.phash]
	if not hashes:
		return []
	rows = frappe.db.sql("""SELECT DISTINCT l.name, l.account FROM `tabMarketplace Listing Image` i
		JOIN `tabMarketplace Property Listing` l ON l.name = i.parent
		WHERE i.parenttype = 'Marketplace Property Listing' AND i.phash IN %(h)s
		AND l.name != %(me)s AND l.account != %(acc)s AND l.status IN ('Published', 'Pending Review') LIMIT 5""",
	                     {"h": hashes, "me": doc.name or "", "acc": doc.account}, as_dict=True)
	return [_("Uses the same photo as listing {0} from another publisher.").format(r.name) for r in rows]


def hamming(a, b):
	return bin(int(a, 16) ^ int(b, 16)).count("1")


def record_report(listing):
	"""After a report: count open reports and take the listing down at the threshold."""
	count = frappe.db.count("Marketplace Listing Report", {"listing": listing, "status": ["in", ("Open",
	                                                                                            "Under Review")]})
	frappe.db.set_value("Marketplace Property Listing", listing, "open_report_count", count, update_modified=False)
	threshold = cint(frappe.db.get_single_value("Marketplace Settings", "auto_suspend_report_count"))
	if threshold and count >= threshold:
		doc = frappe.get_doc("Marketplace Property Listing", listing)
		if doc.status == "Published":
			from thinknxg_estate_marketplace.services import listings
			listings.suspend(doc, "Administrator", _("Taken down automatically after {0} reports.").format(count))


def rescan_recent():
	"""Daily: re-assess listings changed in the last two days (prices and photo hashes settle later)."""
	names = frappe.get_all("Marketplace Property Listing",
	                       filters={"modified": [">=", add_days(nowdate(), -2)],
	                                "status": ["in", ("Published", "Pending Review")]}, pluck="name", limit=5000)
	for name in names:
		doc = frappe.get_doc("Marketplace Property Listing", name)
		before = doc.is_suspicious
		assess(doc)
		if doc.is_suspicious != before or doc.is_suspicious:
			frappe.db.set_value("Marketplace Property Listing", name,
			                    {"is_suspicious": doc.is_suspicious, "suspicion_reasons": doc.suspicion_reasons,
			                     "duplicate_of": doc.duplicate_of}, update_modified=False)
	db_commit()
