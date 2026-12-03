"""Business portal APIs for owners, agents, agencies, developers and ERP customers.

Every function starts with accounts.require_member(), which resolves the account from the session
and checks the member role. Records are always re-checked to belong to that account before they
are read or changed. Only whitelisted fields can be written from the portal.
"""


import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr

from thinknxg_estate_marketplace.services import (
	accounts, analytics, entitlements, integrations, leads, listings, media, promotions, verification,
)

LISTING_EDITABLE = (
	"title", "transaction_type", "rental_term", "category", "completion_status", "handover_date", "available_from",
	"agent", "branch", "project", "price", "currency", "price_period", "price_on_request", "negotiable",
	"service_charge", "deposit", "cheques", "location", "address", "hide_exact_location", "latitude", "longitude",
	"bedrooms", "bathrooms", "built_up_area", "plot_area", "area_unit", "furnishing", "parking_spaces",
	"floor_number", "total_floors", "year_built", "ownership_type", "view", "permit_number", "balcony",
	"swimming_pool", "garden", "pet_friendly", "maid_room", "study_room", "description", "video_urls",
	"virtual_tour_url", "meta_title", "meta_description",
)
ACCOUNT_EDITABLE = ("account_name", "email", "phone", "whatsapp", "website", "about", "country", "location", "address",
                    "registration_number", "license_number", "tax_id", "established_year", "public_profile",
                    "billing_name", "billing_email", "billing_address", "billing_tax_id")
AGENT_EDITABLE = ("full_name", "designation", "email", "phone", "whatsapp", "languages", "license_number",
                  "years_experience", "specialties", "bio", "branch", "public_profile", "in_lead_rotation")
PROJECT_EDITABLE = ("project_name", "project_status", "location", "latitude", "longitude", "starting_price",
                    "currency", "launch_date", "handover_date", "payment_plan", "total_units", "available_units",
                    "description", "video_urls", "meta_title", "meta_description")


def _json(value):
	return frappe.parse_json(value) if isinstance(value, str) else (value or {})


def _own(doctype, name, member):
	doc = frappe.get_doc(doctype, name)
	if doc.get("account") != member.account:
		frappe.throw(_("Not found"), frappe.DoesNotExistError)
	return doc


def _agent_scope(member, doc):
	"""Agents edit only listings assigned to them; admins edit all of the account's listings."""
	if member.member_role == "Agent" and member.agent and doc.agent and doc.agent != member.agent:
		frappe.throw(_("This listing is assigned to another agent."), frappe.PermissionError)


# ----------------------------------------------------------------------------- overview
@frappe.whitelist()
def context(account=None):
	"""Everything the portal shell needs: the user's accounts and the active account's plan."""
	rows = accounts.memberships()
	if not rows:
		return {"accounts": [], "account": None}
	member = accounts.require_member(account, roles=None, allow_suspended=True)
	acc = frappe.db.get_value("Marketplace Account", member.account,
	                          ["name", "account_name", "account_type", "status", "verification_status", "slug", "logo",
	                           "is_trusted"], as_dict=True)
	return {"accounts": rows, "account": acc, "member_role": member.member_role, "agent": member.agent,
	        "entitlements": entitlements.snapshot(member.account),
	        "counts": {
		        "listings": frappe.db.count("Marketplace Property Listing", {"account": member.account}),
		        "live": frappe.db.count("Marketplace Property Listing", {"account": member.account, "is_public": 1}),
		        "pending": frappe.db.count("Marketplace Property Listing", {"account": member.account,
		                                                                    "status": "Pending Review"}),
		        "new_leads": frappe.db.count("Marketplace Lead", {"account": member.account, "status": "New"}),
		        "viewings": frappe.db.count("Marketplace Viewing", {"account": member.account, "status": "Requested"}),
	        }}


@frappe.whitelist()
def analytics_summary(account=None, days=30):
	member = accounts.require_member(account, roles=None)
	data = analytics.account_summary(member.account, min(cint(days) or 30, 365))
	if entitlements.get(member.account).analytics_level == "Basic":
		data["top"] = data["top"][:5]
		data["limited"] = True
	if member.member_role == "Admin" and entitlements.get(member.account).team_management:
		data["agents"] = analytics.agent_performance(member.account, days)
	return data


# ----------------------------------------------------------------------------- listings
@frappe.whitelist()
def my_listings(account=None, status=None, q=None, start=0):
	member = accounts.require_member(account, roles=None)
	filters = [["account", "=", member.account]]
	if status:
		filters.append(["status", "=", status])
	if q:
		filters.append(["title", "like", f"%{cstr(q)[:60]}%"])
	if member.member_role == "Agent" and member.agent:
		filters.append(["agent", "=", member.agent])
	return frappe.get_all("Marketplace Property Listing", filters=filters,
	                      fields=["name", "title", "status", "is_public", "transaction_type", "price", "currency",
	                              "price_period", "location_label", "cover_image", "expires_on", "featured_level",
	                              "featured_until", "view_count", "lead_count", "route", "moderation_notes",
	                              "source_system", "is_suspicious", "off_market_reason", "modified"],
	                      order_by="modified desc", limit=100, start=cint(start))


@frappe.whitelist()
def get_listing(name, account=None):
	member = accounts.require_member(account, roles=None)
	doc = _own("Marketplace Property Listing", name, member)
	data = doc.as_dict(no_default_fields=True)
	for private in ("source_key", "source_payload_hash", "fingerprint", "suspicion_reasons", "rank_score"):
		data.pop(private, None)
	data["name"] = doc.name
	data["amenity_list"] = [a.amenity for a in doc.amenities]
	return data


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def save_listing(data, account=None, name=None):
	member = accounts.require_member(account)
	data = _json(data)
	if name:
		doc = _own("Marketplace Property Listing", name, member)
		_agent_scope(member, doc)
		if doc.status == "Suspended":
			frappe.throw(_("Suspended listings are handled by the marketplace team."))
		if doc.source_system == "thinkNXG Estate ERP":
			frappe.throw(_("This listing is managed from your thinkNXG Estate ERP. Edit the property there."))
	else:
		doc = frappe.new_doc("Marketplace Property Listing")
		doc.account = member.account
		doc.status = "Draft"
		doc.source_system = "Marketplace"
		if member.member_role == "Agent" and member.agent:
			doc.agent = member.agent
	for field in LISTING_EDITABLE:
		if field in data:
			doc.set(field, data[field])
	if "amenities" in data:
		doc.set("amenities", [{"amenity": a} for a in data["amenities"] or []
		                      if frappe.db.exists("Marketplace Amenity", a)])
	if "translations" in data:
		doc.set("translations", [{"language": t.get("language"), "title": t.get("title"),
		                          "description": t.get("description")} for t in data["translations"] or []
		                         if frappe.db.exists("Language", t.get("language"))])
	was_published = doc.status == "Published"
	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True) if name else doc.insert(ignore_permissions=True)
	if was_published and doc.is_suspicious and listings.needs_review(doc):
		listings._set_status(doc, "Pending Review", _("Changed content needs review"))
	return {"name": doc.name, "status": doc.status}


@frappe.whitelist(methods=["POST"])
def listing_action(name, action, account=None, reason=None):
	member = accounts.require_member(account)
	doc = _own("Marketplace Property Listing", name, member)
	_agent_scope(member, doc)
	if action == "submit":
		listings.submit(doc)
	elif action == "unpublish":
		listings.unpublish(doc, reason or "Withdrawn")
	elif action == "renew":
		fee, currency = listings.renewal_fee()
		if fee > 0:
			# A paid renewal: the browser opens checkout with this item; the listing is extended only
			# once the order is paid.
			return {"name": doc.name, "status": doc.status, "expires_on": doc.expires_on, "payment_required": True,
			        "items": [{"item_type": "Listing Renewal", "subject_type": "Marketplace Property Listing",
			                   "subject": doc.name}]}
		listings.renew(doc)
	elif action == "mark_sold":
		listings.unpublish(doc, "Sold")
	elif action == "mark_rented":
		listings.unpublish(doc, "Rented")
	elif action == "delete":
		if doc.status not in ("Draft", "Rejected"):
			frappe.throw(_("Only drafts and rejected listings can be deleted."))
		frappe.delete_doc("Marketplace Property Listing", doc.name, ignore_permissions=True)
		return {"deleted": True}
	else:
		frappe.throw(_("Unknown action."))
	return {"name": doc.name, "status": doc.status, "expires_on": doc.expires_on}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=300, seconds=3600)
def upload_image(listing, account=None, caption=None, doctype="Marketplace Property Listing"):
	member = accounts.require_member(account)
	if doctype not in ("Marketplace Property Listing", "Marketplace Project"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	doc = _own(doctype, listing, member)
	if doctype == "Marketplace Property Listing":
		_agent_scope(member, doc)
	limit = max(cint(entitlements.get(member.account).max_media_per_listing), 1)
	if len(doc.images) >= limit:
		raise entitlements.QuotaExceeded(_("Your plan allows {0} photos per listing.").format(limit))
	upload = frappe.request.files.get("file")
	if not upload:
		frappe.throw(_("Choose an image."))
	url = media.save_upload(doctype, doc.name, upload.stream.read(), upload.filename, kind="image")
	doc.append("images", {"image": url, "caption": cstr(caption)[:140], "processing_status": "Pending",
	                      "is_cover": 0 if doc.images else 1})
	doc.save(ignore_permissions=True)
	return {"ok": True, "image": url, "count": len(doc.images)}


@frappe.whitelist(methods=["POST"])
def update_images(listing, order, account=None, cover=None, doctype="Marketplace Property Listing"):
	"""order: list of image row names to keep, in display order. Rows not listed are removed."""
	member = accounts.require_member(account)
	if doctype not in ("Marketplace Property Listing", "Marketplace Project"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	doc = _own(doctype, listing, member)
	order = _json(order) if isinstance(order, str) else order
	rows = {r.name: r for r in doc.images}
	kept = [rows[n] for n in order if n in rows]
	for i, row in enumerate(kept, 1):
		row.idx = i
		row.is_cover = 1 if (cover == row.name or (not cover and i == 1)) else 0
	doc.set("images", kept)
	doc.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def upload_document(listing, document_type="Other", account=None):
	member = accounts.require_member(account)
	doc = _own("Marketplace Property Listing", listing, member)
	upload = frappe.request.files.get("file")
	if not upload:
		frappe.throw(_("Choose a file."))
	url = media.save_upload(doc.doctype, doc.name, upload.stream.read(), upload.filename, kind="document", private=True)
	doc.append("documents", {"document_type": document_type, "attachment": url})
	doc.save(ignore_permissions=True)
	return {"ok": True}


# ----------------------------------------------------------------------------- leads
@frappe.whitelist()
def my_leads(account=None, status=None, start=0):
	member = accounts.require_member(account, roles=None)
	return leads.account_leads(member.account, member, status=status, start=start)


@frappe.whitelist(methods=["POST"])
def update_lead(name, status, notes=None, account=None):
	member = accounts.require_member(account)
	doc = _own("Marketplace Lead", name, member)
	if member.member_role == "Agent" and member.agent and doc.agent and doc.agent != member.agent:
		frappe.throw(_("This lead is assigned to another agent."), frappe.PermissionError)
	leads.update_status(doc.name, status, notes)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def assign_lead(name, agent, account=None):
	member = accounts.require_member(account, roles=("Admin",))
	doc = _own("Marketplace Lead", name, member)
	if frappe.db.get_value("Marketplace Agent", agent, "account") != member.account:
		frappe.throw(_("That agent belongs to another account."), frappe.PermissionError)
	doc.agent = agent
	doc.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist()
def my_viewings(account=None):
	member = accounts.require_member(account, roles=None)
	filters = {"account": member.account}
	if member.member_role == "Agent" and member.agent:
		filters["agent"] = member.agent
	return frappe.get_all("Marketplace Viewing", filters=filters,
	                      fields=["name", "lead", "listing", "scheduled_on", "status", "mode", "agent", "notes"],
	                      order_by="scheduled_on desc", limit=200)


@frappe.whitelist(methods=["POST"])
def update_viewing(name, status=None, scheduled_on=None, notes=None, account=None):
	member = accounts.require_member(account)
	doc = _own("Marketplace Viewing", name, member)
	if status in ("Confirmed", "Rescheduled", "Completed", "Cancelled", "No Show"):
		doc.status = status
	if scheduled_on:
		doc.scheduled_on = scheduled_on
		doc.status = "Rescheduled" if doc.status == "Requested" and status is None else doc.status
	if notes:
		doc.notes = cstr(notes)[:1000]
	doc.save(ignore_permissions=True)
	if doc.status == "Confirmed":
		leads.update_status(doc.lead, "Viewing Scheduled")
	return {"ok": True}


@frappe.whitelist()
def my_applications(account=None):
	member = accounts.require_member(account, roles=None)
	return frappe.get_all("Marketplace Rental Application", filters={"account": member.account},
	                      fields=["name", "listing", "full_name", "email", "phone", "status", "move_in_date",
	                              "lease_term_months", "occupants", "creation"], order_by="creation desc", limit=200)


@frappe.whitelist(methods=["POST"])
def decide_application(name, status, notes=None, account=None):
	member = accounts.require_member(account)
	doc = _own("Marketplace Rental Application", name, member)
	if status not in ("Under Review", "Approved", "Rejected"):
		frappe.throw(_("Unknown status."))
	doc.status = status
	doc.decision_notes = cstr(notes)[:1000]
	doc.save(ignore_permissions=True)
	return {"ok": True}


# ----------------------------------------------------------------------------- profile, team, branches
@frappe.whitelist()
def profile(account=None):
	member = accounts.require_member(account, roles=None, allow_suspended=True)
	doc = frappe.get_doc("Marketplace Account", member.account)
	data = {f: doc.get(f) for f in ACCOUNT_EDITABLE + ("name", "account_type", "slug", "logo", "cover_image",
	                                                   "verification_status", "status")}
	data["members"] = [{"user": m.user, "member_role": m.member_role, "agent": m.agent,
	                    "full_name": frappe.db.get_value("User", m.user, "full_name")} for m in doc.members]
	return data


@frappe.whitelist(methods=["POST"])
def update_profile(data, account=None):
	member = accounts.require_member(account, roles=("Admin",), allow_suspended=True)
	doc = frappe.get_doc("Marketplace Account", member.account)
	data = _json(data)
	for field in ACCOUNT_EDITABLE:
		if field in data:
			doc.set(field, data[field])
	doc.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def upload_logo(account=None, field="logo"):
	member = accounts.require_member(account, roles=("Admin",))
	if field not in ("logo", "cover_image"):
		frappe.throw(_("Not permitted"))
	upload = frappe.request.files.get("file")
	if not upload:
		frappe.throw(_("Choose an image."))
	url = media.save_upload("Marketplace Account", member.account, upload.stream.read(), upload.filename)
	frappe.db.set_value("Marketplace Account", member.account, field, url)
	return {"ok": True, "url": url}


@frappe.whitelist()
def team(account=None):
	member = accounts.require_member(account, roles=None)
	agents = frappe.get_all("Marketplace Agent", filters={"account": member.account},
	                        fields=["name", "full_name", "email", "phone", "designation", "is_active", "branch",
	                                "verification_status", "user", "slug", "in_lead_rotation"])
	branches = frappe.get_all("Marketplace Agency Branch", filters={"account": member.account},
	                          fields=["name", "branch_name", "location", "address", "phone", "is_head_office"])
	return {"agents": agents, "branches": branches}


@frappe.whitelist(methods=["POST"])
def invite(email, full_name, member_role="Agent", phone=None, designation=None, branch=None, account=None):
	member = accounts.require_member(account, roles=("Admin",))
	result = accounts.invite_member(member.account, email, full_name, member_role, phone, designation, branch)
	from thinknxg_estate_marketplace.services import notifications
	notifications.notify("Team Invitation", [result["user"]], {
		"account": frappe.db.get_value("Marketplace Account", member.account, "account_name"),
		"inviter": frappe.db.get_value("User", frappe.session.user, "full_name"), "role": member_role})
	return result


@frappe.whitelist(methods=["POST"])
def remove_team_member(user, account=None):
	member = accounts.require_member(account, roles=("Admin",))
	accounts.remove_member(member.account, user)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def save_agent(name, data, account=None):
	member = accounts.require_member(account)
	doc = _own("Marketplace Agent", name, member)
	if member.member_role == "Agent" and member.agent != doc.name:
		frappe.throw(_("You can edit only your own profile."), frappe.PermissionError)
	data = _json(data)
	for field in AGENT_EDITABLE:
		if field in data:
			doc.set(field, data[field])
	doc.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def save_branch(data, name=None, account=None):
	member = accounts.require_member(account, roles=("Admin",))
	data = _json(data)
	ent = entitlements.get(member.account)
	if name:
		doc = _own("Marketplace Agency Branch", name, member)
	else:
		if frappe.db.count("Marketplace Agency Branch", {"account": member.account}) >= cint(ent.max_branches):
			raise entitlements.QuotaExceeded(_("Your plan allows {0} branches.").format(cint(ent.max_branches)))
		doc = frappe.new_doc("Marketplace Agency Branch")
		doc.account = member.account
	for field in ("branch_name", "location", "address", "phone", "email", "is_head_office"):
		if field in data:
			doc.set(field, data[field])
	doc.save(ignore_permissions=True) if name else doc.insert(ignore_permissions=True)
	return {"name": doc.name}


# ----------------------------------------------------------------------------- developer projects
@frappe.whitelist()
def my_projects(account=None):
	member = accounts.require_member(account, roles=None)
	return frappe.get_all("Marketplace Project", filters={"account": member.account},
	                      fields=["name", "project_name", "status", "project_status", "location_label", "cover_image",
	                              "starting_price", "currency", "route", "is_public", "moderation_notes"],
	                      order_by="modified desc")


@frappe.whitelist()
def get_project(name, account=None):
	member = accounts.require_member(account, roles=None)
	doc = _own("Marketplace Project", name, member)
	data = doc.as_dict(no_default_fields=True)
	data["name"] = doc.name
	return data


@frappe.whitelist(methods=["POST"])
def save_project(data, name=None, account=None, submit=0):
	member = accounts.require_member(account)
	if member.account_type != "Developer":
		frappe.throw(_("Projects are for developer accounts."))
	data = _json(data)
	if name:
		doc = _own("Marketplace Project", name, member)
	else:
		doc = frappe.new_doc("Marketplace Project")
		doc.account = member.account
		doc.status = "Draft"
	for field in PROJECT_EDITABLE:
		if field in data:
			doc.set(field, data[field])
	if "unit_types" in data:
		doc.set("unit_types", [{k: u.get(k) for k in ("category", "bedrooms", "area_from", "area_to", "price_from",
		                                               "available_units")} for u in data["unit_types"] or []])
	if "amenities" in data:
		doc.set("amenities", [{"amenity": a} for a in data["amenities"] or [] if frappe.db.exists("Marketplace Amenity", a)])
	if cint(submit) and doc.status in ("Draft", "Rejected"):
		doc.status = "Pending Review"
	doc.save(ignore_permissions=True) if name else doc.insert(ignore_permissions=True)
	return {"name": doc.name, "status": doc.status}


# ----------------------------------------------------------------------------- verification
@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def upload_verification_document(account=None):
	"""Upload one private document; returns its URL to include in submit_verification."""
	member = accounts.require_member(account, roles=("Admin", "Agent"))
	upload = frappe.request.files.get("file")
	if not upload:
		frappe.throw(_("Choose a file."))
	url = media.save_upload("Marketplace Account", member.account, upload.stream.read(), upload.filename,
	                        kind="document", private=True)
	return {"url": url}


@frappe.whitelist(methods=["POST"])
def submit_verification(party_type, party, documents, notes=None, account=None):
	member = accounts.require_member(account, roles=("Admin", "Agent"))
	docs = _json(documents) if isinstance(documents, str) else documents
	clean = []
	for d in docs or []:
		url = cstr(d.get("attachment"))
		f = frappe.db.get_value("File", {"file_url": url}, ["attached_to_doctype", "attached_to_name", "is_private"],
		                        as_dict=True)
		if not f or f.attached_to_name != member.account or not f.is_private:
			frappe.throw(_("Upload the documents from this portal first."))
		clean.append({"document_type": d.get("document_type") or "Other", "attachment": url,
		              "notes": cstr(d.get("notes"))[:140]})
	return {"request": verification.submit(member.account, party_type, party, clean, notes)}


@frappe.whitelist()
def my_verifications(account=None):
	member = accounts.require_member(account, roles=None)
	return frappe.get_all("Marketplace Verification Request", filters={"account": member.account},
	                      fields=["name", "party_type", "party", "status", "submitted_on", "reviewer_notes"],
	                      order_by="creation desc")


# ----------------------------------------------------------------------------- promotions and credits
@frappe.whitelist()
def promotion_options(account=None):
	member = accounts.require_member(account, roles=None)
	return {
		"packages": frappe.get_all("Marketplace Promotion Package", filters={"is_active": 1},
		                           fields=["name", "package_name", "placement", "duration_days", "price", "currency",
		                                   "credits_cost", "description"], order_by="sort_order asc"),
		"credit_packs": frappe.get_all("Marketplace Credit Pack", filters={"is_active": 1},
		                               fields=["name", "pack_name", "credits", "price", "currency"]),
		"credits": entitlements.credit_balance(member.account),
		"promotions": promotions.promotion_stats(member.account),
		"ledger": frappe.get_all("Marketplace Featured Credit Entry", filters={"account": member.account},
		                         fields=["posting_date", "credits", "entry_type", "remarks", "expires_on"],
		                         order_by="posting_date desc", limit=50),
	}


@frappe.whitelist(methods=["POST"])
def promote_with_credits(subject_type, subject, package, account=None, target_location=None, target_category=None):
	member = accounts.require_member(account)
	name = promotions.buy_with_credits(member.account, subject_type, subject, package, target_location, target_category)
	return {"promotion": name, "credits": entitlements.credit_balance(member.account)}


# ----------------------------------------------------------------------------- ERP integrations
@frappe.whitelist()
def integrations_overview(account=None):
	member = accounts.require_member(account, roles=None)
	ent = entitlements.snapshot(member.account)
	logs = frappe.get_all("Marketplace Sync Log", filters={"account": member.account},
	                      fields=["creation", "installation", "operation", "status", "http_status", "message",
	                              "source_doctype", "source_name", "listing", "duration_ms"],
	                      order_by="creation desc", limit=100)
	usage = frappe.get_all("Marketplace API Usage", filters={"account": member.account},
	                       fields=["installation", "usage_date", "requests", "rejected"], order_by="usage_date desc",
	                       limit=60)
	return {"installations": integrations.installation_overview(member.account), "entitlements": ent, "logs": logs,
	        "usage": usage}


@frappe.whitelist(methods=["POST"])
def create_installation(label, site_url, lead_delivery="Push and Pull", account=None):
	member = accounts.require_member(account, roles=("Admin",))
	return integrations.create_installation(member.account, label, site_url, lead_delivery)


@frappe.whitelist(methods=["POST"])
def rotate_installation(installation, account=None):
	member = accounts.require_member(account, roles=("Admin",))
	_own("Marketplace ERP Installation", installation, member)
	return integrations.rotate(installation)


@frappe.whitelist(methods=["POST"])
def revoke_installation(installation, account=None):
	member = accounts.require_member(account, roles=("Admin",))
	_own("Marketplace ERP Installation", installation, member)
	integrations.set_status(installation, "Revoked")
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def retry_deliveries(installation, account=None):
	member = accounts.require_member(account, roles=("Admin",))
	_own("Marketplace ERP Installation", installation, member)
	from thinknxg_estate_marketplace.services import webhooks_out
	names = frappe.get_all("Marketplace Webhook Delivery",
	                       filters={"installation": installation, "status": ["in", ("Failed", "Dead")]},
	                       pluck="name", limit=100)
	return {"results": [webhooks_out.retry(n) for n in names]}


@frappe.whitelist()
def form_options():
	"""Lists the listing form needs (categories, amenities, currencies, languages)."""
	from thinknxg_estate_marketplace.services.i18n import enabled_languages
	return {
		"categories": frappe.get_all("Marketplace Property Category", filters={"is_active": 1},
		                             fields=["name", "segment", "has_bedrooms", "category_name_ar"],
		                             order_by="sort_order asc"),
		"amenities": frappe.get_all("Marketplace Amenity", fields=["name", "amenity_group", "amenity_name_ar"],
		                            order_by="sort_order asc"),
		"currencies": frappe.get_all("Currency", filters={"enabled": 1}, pluck="name", order_by="name asc"),
		"languages": enabled_languages(),
		"countries": frappe.get_all("Marketplace Location", filters={"location_type": "Country"},
		                            fields=["name", "location_name", "country"]),
	}


@frappe.whitelist()
def location_search(term):
	term = cstr(term)[:60]
	return frappe.db.sql("""SELECT name, display_path, location_type FROM `tabMarketplace Location`
		WHERE location_type != 'State' AND (location_name LIKE %(t)s OR display_path LIKE %(t)s)
		ORDER BY (location_name LIKE %(p)s) DESC, rgt - lft DESC LIMIT 15""", {"t": f"%{term}%", "p": f"{term}%"},
	                     as_dict=True)
