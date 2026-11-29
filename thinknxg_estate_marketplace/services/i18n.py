"""Formatting and language helpers for the website (also exposed to Jinja)."""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, fmt_money

PERIOD_SUFFIX = {"Per Year": "yearly", "Per Month": "monthly", "Per Week": "weekly", "Per Night": "nightly"}
RTL_LANGUAGES = {"ar", "he", "fa", "ur"}


def lang():
	return (getattr(frappe.local, "lang", None) or "en").split("-")[0]


def is_rtl():
	return lang() in RTL_LANGUAGES


def enabled_languages():
	raw = frappe.db.get_single_value("Marketplace Settings", "enabled_languages") or "en\nar"
	codes = [c.strip() for c in raw.splitlines() if c.strip()]
	names = dict(frappe.get_all("Language", filters={"name": ["in", codes]}, fields=["name", "language_name"],
	                            as_list=True))
	return [{"code": c, "name": names.get(c, c)} for c in codes]


def currency_precision(currency):
	if currency in ("OMR", "KWD", "BHD", "JOD", "TND", "LYD", "IQD"):
		return 3
	if currency in ("JPY", "KRW", "VND", "CLP", "ISK", "UGX", "XAF", "XOF"):
		return 0
	return 2


def format_price(amount, currency=None, period=None, on_request=False, compact=False):
	if cint(on_request):
		return _("Price on request")
	amount = flt(amount)
	if compact and amount >= 1_000_000:
		text = f"{currency or ''} {amount / 1_000_000:.2f}".rstrip("0").rstrip(".") + "M"
	elif compact and amount >= 100_000:
		text = f"{currency or ''} {amount / 1000:.0f}K"
	else:
		precision = currency_precision(currency)
		text = fmt_money(amount, precision=0 if amount == int(amount) else precision, currency=currency)
	suffix = PERIOD_SUFFIX.get(period)
	return f"{text.strip()} / {_(suffix)}" if suffix else text.strip()


def format_area(sqm, unit="sqm"):
	if not flt(sqm):
		return ""
	if unit == "sqft":
		return f"{flt(sqm) / 0.09290304:,.0f} {_('sq ft')}"
	return f"{flt(sqm):,.0f} {_('sqm')}"


def listing_url(route):
	return f"/listing/{route}" if route else "/search"


def thumb(url, size="thumb"):
	return url or "/assets/thinknxg_estate_marketplace/images/placeholder.svg"


def localised(doc, field):
	"""A listing field in the visitor's language when a translation row exists."""
	current = lang()
	for row in doc.get("translations") or []:
		if (row.language or "").split("-")[0] == current and row.get(field):
			return row.get(field)
	return doc.get(field)


def location_name(row):
	if lang() == "ar" and row.get("location_name_ar"):
		return row.location_name_ar
	return row.get("location_name")


def category_label(name):
	if lang() == "ar":
		ar = frappe.db.get_value("Marketplace Property Category", name, "category_name_ar")
		if ar:
			return ar
	return _(cstr(name))
