"""Builds the marketplace listing payload (API v1) from thinkNXG Estate Property and Unit records.

Only the fields below leave the ERP. Tenants, leases, owners, finance and documents never do."""

import frappe
from frappe.utils import cstr, flt, get_url

UNIT_TYPE_CATEGORY = {
	"Studio": "studio", "1BR": "apartment", "2BR": "apartment", "3BR": "apartment", "4BR+": "apartment",
	"Penthouse": "penthouse", "Shop": "retail-shop", "Office": "office", "Warehouse": "warehouse",
}
PROPERTY_TYPE_CATEGORY = {
	"Apartment Building": "apartment", "Villa": "villa", "Villa Compound": "villa", "Commercial Tower": "office",
	"Mixed Use": "apartment", "Land": "residential-plot",
}
BEDROOMS = {"Studio": 0, "1BR": 1, "2BR": 2, "3BR": 3, "4BR+": 4}
AVAILABLE_UNIT = ("Vacant", "Reserved")


def category_for(erp_type, settings, override=None):
	if override:
		return override
	for row in settings.category_map or []:
		if row.erp_type == erp_type:
			return row.marketplace_category
	return UNIT_TYPE_CATEGORY.get(erp_type) or PROPERTY_TYPE_CATEGORY.get(erp_type) or "apartment"


def location_for(prop, settings):
	for row in settings.location_map or []:
		if (row.city or "") == (prop.city or "") and (not row.area or row.area == (prop.area or "")):
			return {"path": row.marketplace_location}
	return {"country": prop.country, "city": prop.city, "area": prop.area}


def _currency(prop, settings, pub):
	if pub.currency:
		return pub.currency
	if prop.company:
		cur = frappe.db.get_value("Company", prop.company, "default_currency")
		if cur:
			return cur
	return settings.default_currency or frappe.db.get_default("currency") or "USD"


def _absolute(url):
	url = cstr(url)
	if not url or url.startswith("/private/"):
		return None  # private files are never published
	return url if url.startswith(("http://", "https://")) else get_url(url)


def build(pub, settings=None):
	settings = settings or frappe.get_single("Marketplace Connector Settings")
	prop = frappe.get_doc("Property", pub.property)
	unit = frappe.get_doc("Unit", pub.unit) if pub.publish == "Unit" and pub.unit else None
	src = unit or prop
	erp_type = (unit.unit_type if unit else prop.property_type) or ""
	photos = frappe.get_all("Property Photo", filters={"parent": prop.name, "parenttype": "Property"},
	                        fields=["image", "caption", "unit", "is_cover"], order_by="is_cover desc, idx asc")
	if unit:
		mine = [p for p in photos if p.unit == unit.name]
		photos = mine + [p for p in photos if not p.unit]
	images = [{"url": u, "caption": cstr(p.caption)[:140], "is_cover": 1 if i == 0 else 0}
	          for i, (p, u) in enumerate((p, _absolute(p.image)) for p in photos) if u][:40]
	if not images and prop.cover_image and _absolute(prop.cover_image):
		images = [{"url": _absolute(prop.cover_image), "is_cover": 1}]
	if unit:
		available = unit.status in AVAILABLE_UNIT
		reason = "Rented" if unit.status == "Occupied" else None
		title = pub.title_override or unit.unit_title or f"{erp_type or 'Unit'} {unit.unit_no or ''} — {prop.property_name}"
	else:
		available = not prop.current_lease and prop.status in (None, "", "Active")
		reason = "Rented" if prop.current_lease else ("Sold" if prop.status == "Sold" else None)
		title = pub.title_override or prop.property_name
	price = flt(pub.price_override) or flt(src.annual_rent)
	period = pub.price_period or ("Total" if pub.transaction_type == "Sale" else "Per Year")
	description = pub.description_override or prop.notes or ""
	if len(frappe.utils.strip_html(description)) < 30:
		description = (f"<p>{title}. {prop.property_type or ''} in {prop.area or prop.city or ''}, "
		               f"{prop.city or ''}. Contact us to arrange a viewing.</p>" + description)
	bedrooms = unit.bedrooms if unit and unit.bedrooms is not None else (prop.bedrooms if not unit else None)
	if bedrooms in (None, 0) and erp_type in BEDROOMS:
		bedrooms = BEDROOMS[erp_type]
	payload = {
		"source": {"doctype": src.doctype, "name": src.name, "property": prop.name},
		"transaction_type": pub.transaction_type or settings.default_transaction_type or "Rent",
		"category": category_for(erp_type, settings, pub.category_override),
		"title": cstr(title)[:160], "description": description,
		"price": price, "currency": _currency(prop, settings, pub), "price_period": period,
		"price_on_request": 0 if price else 1,
		"location": location_for(prop, settings), "address": prop.address_line,
		"latitude": prop.latitude or None, "longitude": prop.longitude or None,
		"hide_exact_location": 1 if settings.hide_exact_location else 0,
		"bedrooms": bedrooms, "bathrooms": src.bathrooms, "built_up_area": src.area_sqm, "area_unit": "sqm",
		"furnishing": src.furnishing, "parking_spaces": src.parking_slots,
		"permit_number": prop.rera_permit or None,
		"completion_status": "Under Construction" if prop.status == "Under Development" else "Ready",
		"amenities": [a.amenity for a in prop.amenities or []],
		"images": images, "available": bool(available), "off_market_reason": reason, "publish": 1,
	}
	if settings.default_agent_email or settings.default_agent_name:
		payload["agent"] = {"email": settings.default_agent_email, "full_name": settings.default_agent_name,
		                    "phone": settings.default_agent_phone, "whatsapp": settings.default_agent_phone}
	return payload
