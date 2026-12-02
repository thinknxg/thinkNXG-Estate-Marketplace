"""Publishing thinkNXG Estate ERP properties into the marketplace.

The marketplace keeps its own listing record. An ERP property is identified by
`source_key = <installation_id>:<source doctype>:<source name>`, which is unique, so publishing
the same property twice updates one listing instead of creating a duplicate.

A listing that ended as Sold or Rented is Archived and is history: it is never reactivated. When the same
property is offered again (a new rental, a new sale) the archived listing gives up the source key
(`<key>#<listing>`) and a new listing is created for the new offer, linked to the old one through
`previous_listing`. Enquiries, views, promotions and analytics stay with the listing they belong to. The ERP's database
is never read and its records are never exposed: the connector sends a payload, the marketplace
validates it and owns the result.

Payload (API v1), all fields optional except those marked *:

    source*            {"doctype": "Unit", "name": "UNIT-00012"}
    transaction_type*  Sale | Rent | Lease          rental_term   Long Term | Short Term | ...
    category*          category slug or name        title*, description, translations[]
    price*, currency*, price_period, price_on_request, service_charge, deposit, cheques
    location*          {"path": "oman/muscat/al-khuwair"} or {"country", "state", "city", "area"}
    latitude, longitude, address, hide_exact_location
    bedrooms, bathrooms, built_up_area, plot_area, area_unit, furnishing, parking_spaces,
    floor_number, total_floors, year_built, completion_status, available_from, permit_number
    features           {"balcony": 1, "swimming_pool": 0, ...}
    amenities          ["Swimming Pool", "gym", ...]   (unknown names are reported, not fatal)
    images             [{"url", "caption", "is_cover"}]  downloaded by the marketplace
    video_urls[], virtual_tour_url
    agent              {"email", "full_name", "phone", "whatsapp"}  matched or created in the account
    available          false takes the listing off the website (off_market_reason: Sold | Rented)
    publish            true submits it for publishing (moderation rules apply)
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, getdate, now_datetime

from thinknxg_estate_marketplace.services import entitlements, listings
from thinknxg_estate_marketplace.services.accounts import slugify

DETAIL_FIELDS = ("rental_term", "price_period", "service_charge", "deposit", "cheques", "address", "bedrooms",
                 "bathrooms", "built_up_area", "plot_area", "area_unit", "furnishing", "parking_spaces",
                 "floor_number", "total_floors", "year_built", "completion_status", "permit_number", "view",
                 "ownership_type", "virtual_tour_url")
FEATURES = ("balcony", "swimming_pool", "garden", "pet_friendly", "maid_room", "study_room")


class PayloadError(frappe.ValidationError):
	http_status_code = 422


def source_key(inst, doctype, name):
	return f"{inst.installation_id}:{doctype}:{name}"


def _require(payload, *fields):
	missing = [f for f in fields if payload.get(f) in (None, "", [])]
	if missing:
		raise PayloadError(_("Missing required fields: {0}").format(", ".join(missing)))


def resolve_category(value):
	value = cstr(value).strip()
	if not value:
		raise PayloadError(_("category is required"))
	name = frappe.db.get_value("Marketplace Property Category", {"slug": slugify(value), "is_active": 1}) or \
		frappe.db.get_value("Marketplace Property Category", {"name": value, "is_active": 1})
	if not name:
		raise PayloadError(_("Unknown category '{0}'. Use one of: {1}").format(
			value, ", ".join(frappe.get_all("Marketplace Property Category", {"is_active": 1}, pluck="slug"))))
	return name


def resolve_location(loc, warnings):
	"""A location path, or a country/state/city/area chain; missing levels below the country are created
	when Marketplace Settings allows it."""
	from thinknxg_estate_marketplace.services.locations import ensure_location

	if isinstance(loc, str):
		loc = {"path": loc}
	loc = loc or {}
	if loc.get("path"):
		name = frappe.db.get_value("Marketplace Location", {"path": cstr(loc["path"]).strip("/").lower()})
		if name:
			return name
		if not loc.get("country"):
			raise PayloadError(_("Unknown location path '{0}'.").format(loc["path"]))
	country = cstr(loc.get("country")).strip()
	if not country:
		raise PayloadError(_("location needs a path or a country"))
	allow = cint(frappe.db.get_single_value("Marketplace Settings", "auto_create_locations"))
	chain = [(lvl, cstr(loc.get(key)).strip()) for lvl, key in (("State", "state"), ("City", "city"),
	                                                             ("Area", "area"), ("Community", "community"))]
	name, created = ensure_location(country, [(lvl, val) for lvl, val in chain if val], allow_create=allow)
	if not name:
		raise PayloadError(_("Country '{0}' is not offered on the marketplace.").format(country))
	if created:
		warnings.append(_("Created location {0}").format(" / ".join(created)))
	return name


def resolve_agent(account, data, warnings):
	if not data or not (data.get("email") or data.get("full_name")):
		return None
	email = cstr(data.get("email")).strip().lower()
	if email:
		existing = frappe.db.get_value("Marketplace Agent", {"account": account, "email": email})
		if existing:
			return existing
	try:
		from thinknxg_estate_marketplace.services.accounts import create_agent
		return create_agent(account, data.get("full_name") or email, email=email or None, phone=data.get("phone"),
		                    whatsapp=data.get("whatsapp"), designation=data.get("designation"))
	except entitlements.QuotaExceeded as e:
		warnings.append(cstr(e))
		return None


def resolve_amenities(values, warnings):
	out = []
	for value in values or []:
		value = cstr(value).strip()
		name = frappe.db.get_value("Marketplace Amenity", {"slug": slugify(value)}) or \
			frappe.db.get_value("Marketplace Amenity", value)
		if name:
			out.append(name)
		elif value:
			warnings.append(_("Unknown amenity '{0}' ignored").format(value))
	return list(dict.fromkeys(out))


def upsert(inst, payload):
	"""Create or update the marketplace listing for one ERP property. Returns a result dict."""
	warnings = []
	src = payload.get("source") or {}
	if not (src.get("doctype") and src.get("name")):
		raise PayloadError(_("source.doctype and source.name are required"))
	key = source_key(inst, cstr(src["doctype"])[:140], cstr(src["name"])[:140])
	digest = listings.payload_hash(payload)
	# the row lock serialises concurrent requests for one property: the second one sees the first one's result
	name = frappe.db.get_value("Marketplace Property Listing", {"source_key": key}, "name", for_update=True)
	doc = frappe.get_doc("Marketplace Property Listing", name) if name else None
	if doc and doc.account != inst.account:
		raise frappe.PermissionError(_("This listing belongs to another account."))
	available = payload.get("available", True) not in (False, 0, "0", "false")
	previous = None
	if doc and doc.status == "Archived":
		# Sold / Rented is the end of that listing. Still unavailable: nothing to do. Offered again: new listing.
		if not available:
			return _result(doc, created=False, changed=False, warnings=warnings)
		previous = retire(doc, key)
		doc = None
	if doc and doc.source_payload_hash == digest:
		return _result(doc, created=False, changed=False, warnings=warnings)

	if not doc and not available:
		return {"ok": True, "listing": None, "status": "Not Published", "created": False, "changed": False,
		        "warnings": [_("The property is not available, so nothing was published.")]}

	_require(payload, "transaction_type", "category", "title", "currency", "location")
	if payload["transaction_type"] not in ("Sale", "Rent", "Lease"):
		raise PayloadError(_("transaction_type must be Sale, Rent or Lease"))
	if not cint(payload.get("price_on_request")) and not flt(payload.get("price")):
		raise PayloadError(_("price is required unless price_on_request is set"))
	if not frappe.db.exists("Currency", payload["currency"]):
		raise PayloadError(_("Unknown currency {0}").format(payload["currency"]))

	created = not doc
	if created:
		doc = frappe.new_doc("Marketplace Property Listing")
		doc.update({"account": inst.account, "status": "Draft", "source_system": "thinkNXG Estate ERP",
		            "erp_installation": inst.name, "source_doctype": src["doctype"], "source_name": src["name"],
		            "source_key": key, "previous_listing": previous.name if previous else None})
	doc.title = cstr(payload["title"])[:160]
	doc.description = cstr(payload.get("description"))[:20000]
	doc.transaction_type = payload["transaction_type"]
	doc.category = resolve_category(payload["category"])
	doc.currency = payload["currency"]
	doc.price = flt(payload.get("price"))
	doc.price_on_request = 1 if cint(payload.get("price_on_request")) else 0
	doc.negotiable = 1 if cint(payload.get("negotiable")) else 0
	doc.location = resolve_location(payload["location"], warnings)
	if payload.get("latitude") is not None:
		doc.latitude, doc.longitude = flt(payload.get("latitude")), flt(payload.get("longitude"))
	if "hide_exact_location" in payload:
		doc.hide_exact_location = 1 if cint(payload["hide_exact_location"]) else 0
	for field in DETAIL_FIELDS:
		if field in payload:
			doc.set(field, payload[field])
	if payload.get("available_from"):
		doc.available_from = getdate(payload["available_from"])
	for field in FEATURES:
		if field in (payload.get("features") or {}):
			doc.set(field, 1 if cint(payload["features"][field]) else 0)
	doc.set("amenities", [{"amenity": a} for a in resolve_amenities(payload.get("amenities"), warnings)])
	if payload.get("translations") is not None:
		doc.set("translations", [{"language": t.get("language"), "title": cstr(t.get("title"))[:160],
		                          "description": cstr(t.get("description"))[:20000]}
		                         for t in payload["translations"] if frappe.db.exists("Language", t.get("language"))])
	if payload.get("video_urls") is not None:
		doc.video_urls = "\n".join(cstr(u) for u in payload["video_urls"] if cstr(u).startswith("https://"))
	_sync_images(doc, payload.get("images"), warnings)
	agent = resolve_agent(inst.account, payload.get("agent"), warnings)
	if agent:
		doc.agent = agent
	doc.sync_status = "In Sync"
	doc.last_synced_on = now_datetime()
	doc.source_payload_hash = digest
	doc.flags.ignore_permissions = True
	if created:
		doc.insert(ignore_permissions=True)
		if previous:
			previous.add_comment("Info", _("Offered again as {0}").format(doc.name))
			doc.add_comment("Info", _("New listing for a property that was {0} ({1})").format(
				(previous.off_market_reason or "off the market").lower(), previous.name))
	else:
		doc.save(ignore_permissions=True)

	if not available:
		reason = payload.get("off_market_reason") if payload.get("off_market_reason") in ("Sold", "Rented") \
			else "Source Unavailable"
		if doc.status in ("Published", "Pending Review"):
			listings.unpublish(doc, reason, _("Not available in the ERP"))
	elif cint(payload.get("publish", 1)) and doc.status in ("Draft", "Rejected", "Unpublished", "Expired"):
		if doc.status == "Rejected" and not created and not listings.content_changed(doc):
			warnings.append(_("Listing was rejected; change it before publishing again."))
		else:
			try:
				listings.submit(doc)
			except entitlements.QuotaExceeded as e:
				return _result(doc, created, True, warnings, error=cstr(e), error_code="quota_exceeded")
			except frappe.ValidationError as e:
				return _result(doc, created, True, warnings, error=cstr(e), error_code="not_publishable")
	elif doc.status == "Published" and doc.is_suspicious and listings.needs_review(doc):
		listings._set_status(doc, "Pending Review", _("Changed content needs review"))
	return _result(doc, created, True, warnings)


def retire(doc, key):
	"""Free the source key of an archived listing (kept as history) so the property can be listed again."""
	retired = f"{key[:110]}#{doc.name}"
	frappe.db.set_value("Marketplace Property Listing", doc.name, "source_key", retired, update_modified=False)
	doc.source_key = retired
	return doc


def _sync_images(doc, images, warnings):
	if images is None:
		return
	max_images = max(cint(entitlements.get(doc.account).max_media_per_listing), 1)
	if len(images) > max_images:
		warnings.append(_("Only the first {0} photos were kept (plan limit).").format(max_images))
		images = images[:max_images]
	wanted = [cstr(i.get("url")).strip() for i in images if cstr(i.get("url")).startswith(("https://", "http://"))]
	current = [r.source_url for r in doc.images or []]
	if wanted == current:
		for row, img in zip(doc.images, images):
			row.caption = cstr(img.get("caption"))[:140]
			row.is_cover = 1 if img.get("is_cover") else 0
		return
	existing = {r.source_url: r for r in doc.images or [] if r.source_url}
	rows = []
	for img in images:
		url = cstr(img.get("url")).strip()
		if not url.startswith(("https://", "http://")):
			continue
		old = existing.get(url)
		row = {"image": old.image if old else url, "source_url": url, "caption": cstr(img.get("caption"))[:140],
		       "is_cover": 1 if img.get("is_cover") else 0}
		if old:
			row.update(thumbnail=old.thumbnail, medium=old.medium, width=old.width, height=old.height, phash=old.phash,
			           processing_status=old.processing_status)
		else:
			row["processing_status"] = "Pending"
		rows.append(row)
	doc.set("images", rows)


def _result(doc, created, changed, warnings, error=None, error_code=None):
	return {
		"ok": error is None, "listing": doc.name, "status": doc.status, "is_public": cint(doc.is_public),
		"url": frappe.utils.get_url(f"/listing/{doc.route}") if doc.route else None, "created": created,
		"changed": changed, "featured_level": cint(doc.featured_level), "expires_on": cstr(doc.expires_on or "") or None,
		"moderation_notes": doc.moderation_notes, "warnings": warnings, "error": error, "error_code": error_code,
	}


def find(inst, doctype, name):
	listing = frappe.db.get_value("Marketplace Property Listing", {"source_key": source_key(inst, doctype, name)})
	if not listing:
		raise frappe.DoesNotExistError(_("No marketplace listing for {0} {1}.").format(doctype, name))
	return frappe.get_doc("Marketplace Property Listing", listing)


def unpublish(inst, doctype, name, reason=None):
	doc = find(inst, doctype, name)
	if doc.status in ("Published", "Pending Review"):
		listings.unpublish(doc, reason if reason in ("Sold", "Rented", "Withdrawn") else "Withdrawn",
		                   _("Unpublished from the ERP"))
	return _result(doc, False, True, [])


def feature(inst, doctype, name, package):
	doc = find(inst, doctype, name)
	from thinknxg_estate_marketplace.services import promotions
	promo = promotions.buy_with_credits(inst.account, "Marketplace Property Listing", doc.name, package)
	doc.reload()
	result = _result(doc, False, True, [])
	result["promotion"] = promo
	result["credits_left"] = entitlements.credit_balance(inst.account)
	return result


def status(inst, refs):
	"""The state of the installation's listings. A property that was listed more than once has one row per
	listing; `is_current` marks the one that owns the property today (the others are history)."""
	fields = ["name", "status", "is_public", "source_doctype", "source_name", "source_key", "route", "featured_level",
	          "expires_on", "moderation_notes", "off_market_reason", "previous_listing", "view_count", "lead_count"]
	refs = [r for r in refs or [] if r.get("doctype") and r.get("name")]
	if not refs:
		rows = frappe.get_all("Marketplace Property Listing", filters={"erp_installation": inst.name}, fields=fields,
		                      limit=1000, order_by="creation desc")
	else:
		conditions = [{"erp_installation": inst.name, "source_doctype": cstr(r["doctype"]), "source_name": cstr(r["name"])}
		              for r in refs[:200]]
		rows = []
		for cond in conditions:
			rows += frappe.get_all("Marketplace Property Listing", filters=cond, fields=fields, order_by="creation desc")
	for r in rows:
		r["is_current"] = 1 if r.pop("source_key") == source_key(inst, r["source_doctype"], r["source_name"]) else 0
		r["url"] = frappe.utils.get_url(f"/listing/{r.pop('route')}")
	return rows


def pending_leads(inst, limit=100):
	rows = frappe.get_all("Marketplace Lead", filters={"erp_installation": inst.name, "erp_sync_status": ["in", (
		"Pending", "Failed")]}, pluck="name", order_by="creation asc", limit=min(cint(limit) or 100, 500))
	from thinknxg_estate_marketplace.services.webhooks_out import lead_payload
	return [lead_payload(frappe.get_doc("Marketplace Lead", n)) for n in rows]


def ack_leads(inst, acks):
	done = 0
	for ack in acks or []:
		uid = cstr(ack.get("lead_uid"))
		lead = frappe.db.get_value("Marketplace Lead", {"lead_uid": uid, "erp_installation": inst.name})
		if lead:
			frappe.db.set_value("Marketplace Lead", lead, {"erp_sync_status": "Synced",
			                                               "erp_reference": cstr(ack.get("erp_lead"))[:140] or None,
			                                               "erp_synced_on": now_datetime()})
			done += 1
	return done
