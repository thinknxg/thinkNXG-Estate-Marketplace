"""Location tree helpers (Country > State > City > Area > Community > Neighborhood)."""

import frappe

from thinknxg_estate_marketplace.services.accounts import slugify


def country_location(country):
	return frappe.db.get_value("Marketplace Location", {"location_type": "Country", "country": country}) or \
		frappe.db.get_value("Marketplace Location", {"location_type": "Country", "location_name": country})


def ensure_location(country, chain, allow_create=True):
	"""Walk a chain of (type, name) under a country, creating missing levels when allowed.

	Returns (location name or None, [names created])."""
	parent = country_location(country)
	if not parent:
		return None, []
	created = []
	for level, name in chain:
		existing = find_below(parent, name)
		if not existing:
			if not allow_create:
				return parent, created
			doc = frappe.get_doc({"doctype": "Marketplace Location", "location_name": name, "location_type": level,
			                      "parent_marketplace_location": parent, "is_group": 1})
			doc.insert(ignore_permissions=True)
			existing = doc.name
			created.append(name)
		parent = existing
	return parent, created


def find_below(parent, name):
	"""A place called `name` anywhere under `parent` (the shallowest match wins), so a city can be
	found whether or not the caller names the state it sits in."""
	row = frappe.db.get_value("Marketplace Location", parent, ["lft", "rgt"], as_dict=True)
	if not row:
		return None
	match = frappe.db.sql("""SELECT name FROM `tabMarketplace Location`
		WHERE lft > %(l)s AND rgt < %(r)s AND (location_name = %(n)s OR slug = %(s)s OR location_name_ar = %(n)s)
		ORDER BY rgt - lft DESC LIMIT 1""", {"l": row.lft, "r": row.rgt, "n": name, "s": slugify(name)})
	return match[0][0] if match else None


def children(parent=None, popular=False, limit=50):
	filters = {"parent_marketplace_location": parent or ""}
	if popular:
		filters = {"is_popular": 1}
	return frappe.get_all("Marketplace Location", filters=filters,
	                      fields=["name", "location_name", "location_name_ar", "path", "location_type", "image",
	                              "latitude", "longitude", "display_path"],
	                      order_by="sort_order asc, location_name asc", limit=limit)


def breadcrumbs(location):
	row = frappe.db.get_value("Marketplace Location", location, ["lft", "rgt"], as_dict=True)
	if not row:
		return []
	return frappe.db.sql("""SELECT name, location_name, location_name_ar, path, location_type
		FROM `tabMarketplace Location` WHERE lft <= %s AND rgt >= %s ORDER BY lft""", (row.lft, row.rgt), as_dict=True)


def listing_counts(locations):
	"""Public listing counts for a set of locations (each including its sub-locations)."""
	out = {}
	for loc in locations:
		row = frappe.db.get_value("Marketplace Location", loc, ["lft", "rgt"], as_dict=True)
		if row:
			out[loc] = frappe.db.sql("""SELECT COUNT(*) FROM `tabMarketplace Property Listing` l
				JOIN `tabMarketplace Location` m ON m.name = l.location
				WHERE l.is_public = 1 AND m.lft >= %s AND m.rgt <= %s""", (row.lft, row.rgt))[0][0]
	return out
