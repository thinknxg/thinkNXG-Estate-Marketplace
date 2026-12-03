"""My Public Portal: overview, branding, content pages and activation (owner side),
plus the guest endpoints used by the websites themselves (enquiries and contact clicks).

Owner endpoints resolve the account from the session (never trust a client-supplied account), re-check that the
website belongs to it, and gate customisation on the subscription (Public Portal features). Guest endpoints
resolve the website from the request host, never from a client-supplied website id.
"""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, get_url

from thinknxg_estate_marketplace.public_portal.api._common import member_for, own_website
from thinknxg_estate_marketplace.public_portal.services import (
	domain_router, enquiry_handler, features, listing_aggregator, participant_resolver, portal_analytics, seo_manager,
)
from thinknxg_estate_marketplace.services import entitlements

BASIC_FIELDS = ("website_name", "subdomain", "tagline", "logo", "about", "contact_email", "contact_phone",
                "contact_whatsapp", "contact_address", "facebook_url", "instagram_url", "x_url", "linkedin_url",
                "youtube_url", "theme", "seo_title", "seo_description", "noindex")
CUSTOM_FIELDS = ("primary_color", "secondary_color", "font_family", "favicon", "banner_image", "hero_heading",
                 "hero_subheading", "listing_layout", "listings_per_page", "default_sort", "show_search",
                 "show_featured", "show_projects", "show_agents", "featured_limit", "og_image", "seo_keywords",
                 "robots_txt")
PAGE_FIELDS = ("page_type", "title", "slug", "content", "is_published", "show_in_menu", "sort_order",
               "meta_description")


def _json(value):
	return frappe.parse_json(value) if isinstance(value, str) else (value or {})


def site_urls(site):
	s = participant_resolver.settings()
	rows = frappe.get_all("Public Portal Domain", filters={"website": site.name},
	                      fields=["name", "kind", "status", "is_primary"], order_by="is_primary desc, creation asc")
	primary = next((r.name for r in rows if r.status == "Active" and cint(r.is_primary)), None)
	preview = f"{get_url()}/sites/{site.subdomain}" if cint(s.allow_path_access) else None
	return {"primary": f"{seo_manager.scheme_for(primary)}://{primary}" if primary else None, "preview": preview}


def describe(site):
	f = features.get(site)
	data = {k: site.get(k) for k in BASIC_FIELDS + CUSTOM_FIELDS}
	data.update(name=site.name, status=site.status, website_type=site.website_type, agent=site.agent,
	            account=site.account, activated_on=site.activated_on,
	            total_visits=site.total_visits, total_enquiries=site.total_enquiries,
	            urls=site_urls(site), features={k: f[k] for k in ("website", "customization", "premium_themes",
	                                                             "analytics", "max_domains", "custom_domains", "plan")},
	            live_listings=listing_aggregator.counts(site) if site.status == "Active" else None)
	return data


# ----------------------------------------------------------------------------- owner endpoints
@frappe.whitelist()
def overview(account=None, website=None):
	member = member_for(account)
	acc = frappe.db.get_value("Marketplace Account", member.account, ["account_type", "status"], as_dict=True)
	wtype = participant_resolver.website_type_for(acc.account_type)
	rows = participant_resolver.websites_of(member.account)
	if member.member_role == "Agent":
		rows = [r for r in rows if r.agent and r.agent == member.agent]
	ent = entitlements.get(member.account)
	out = {"eligible": bool(wtype and acc.status == "Active" and cint(ent.get("portal_website"))),
	       "website_type": wtype, "websites": rows, "can_create": member.member_role == "Admin",
	       "root_domain": participant_resolver.settings().root_domain, "site": None}
	pick = website or (rows[0].name if rows else None)
	if pick:
		site, _m = own_website(pick, member.account)
		out["site"] = describe(site)
		out["themes"] = themes(site.name)
	return out


@frappe.whitelist()
def create(account=None, agent=None):
	"""Create (or return) the participant's website. Agency/developer/ERP accounts get one company website;
	their agents may have personal websites."""
	member = member_for(account)
	if member.member_role == "Agent":
		agent = member.agent  # an agent can only create their own
	elif member.member_role != "Admin":
		frappe.throw(_("Your role in this account does not allow this action."), frappe.PermissionError)
	ent = entitlements.get(member.account)
	if not cint(ent.get("portal_website")):
		frappe.throw(_("Public websites are not included in your subscription."), entitlements.FeatureNotIncluded)
	site = participant_resolver.ensure_website(member.account, agent)
	return describe(site)


@frappe.whitelist()
def themes(website):
	site, _m = own_website(website)
	f = features.get(site)
	rows = frappe.get_all("Public Portal Theme", filters={"is_active": 1, "website_type": ["in", [site.website_type, "All"]]},
	                      fields=["name", "theme_name", "layout", "is_premium", "default_primary", "default_secondary",
	                              "default_font", "preview_image", "description"], order_by="is_premium asc, theme_name asc")
	for r in rows:
		r["locked"] = bool(cint(r.is_premium) and not f.premium_themes)
	return rows


@frappe.whitelist()
def save_settings(website, values=None):
	site, _m = own_website(website)
	f = features.get(site)
	values = _json(values)
	allowed = set(BASIC_FIELDS)
	if f.customization:
		allowed |= set(CUSTOM_FIELDS)
	blocked = [k for k in values if k in CUSTOM_FIELDS and k not in allowed]
	if blocked:
		raise entitlements.FeatureNotIncluded(_("Branding and appearance controls are not included in your subscription."))
	changed = False
	for k, v in values.items():
		if k in allowed and site.get(k) != v:
			site.set(k, v)
			changed = True
	if changed:
		site.save(ignore_permissions=True)
	return describe(site)


@frappe.whitelist()
def set_status(website, active):
	site, _m = own_website(website, admin=True)
	if cint(active):
		if site.status == "Suspended":
			frappe.throw(_("This website has been suspended. Please contact marketplace support."), frappe.PermissionError)
		features.assert_feature(site, "website", _("Public website"))
		site.status = "Active"
		event = "Activated"
	else:
		if site.status == "Suspended":
			frappe.throw(_("This website has been suspended. Please contact marketplace support."), frappe.PermissionError)
		site.status = "Disabled"
		event = "Deactivated"
	site.save(ignore_permissions=True)
	site.log(event)
	return describe(site)


# ----------------------------------------------------------------------------- content pages
@frappe.whitelist()
def pages(website):
	site, _m = own_website(website)
	return frappe.get_all("Public Portal Page", filters={"website": site.name},
	                      fields=["name", *PAGE_FIELDS], order_by="sort_order asc, creation asc")


@frappe.whitelist()
def save_page(website, values=None, name=None):
	site, _m = own_website(website)
	features.assert_feature(site, "customization", _("Content pages"))
	values = {k: v for k, v in _json(values).items() if k in PAGE_FIELDS}
	if name:
		doc = frappe.get_doc("Public Portal Page", name)
		if doc.website != site.name:
			frappe.throw(_("Not found"), frappe.DoesNotExistError)
		doc.update(values)
	else:
		if frappe.db.count("Public Portal Page", {"website": site.name}) >= 25:
			frappe.throw(_("You can have up to 25 content pages."))
		doc = frappe.get_doc({"doctype": "Public Portal Page", "website": site.name, **values})
	doc.save(ignore_permissions=True)
	return doc.as_dict()


@frappe.whitelist()
def delete_page(website, name):
	site, _m = own_website(website)
	doc = frappe.get_doc("Public Portal Page", name)
	if doc.website != site.name:
		frappe.throw(_("Not found"), frappe.DoesNotExistError)
	frappe.delete_doc("Public Portal Page", name, ignore_permissions=True)
	return {"ok": 1}


# ----------------------------------------------------------------------------- guest endpoints
def _site_from_request(hint):
	site, host, via_path = domain_router.site_for_request(hint=hint)
	if not site or site.status != "Active":
		frappe.throw(_("This website is not available."), frappe.DoesNotExistError)
	return site, host


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=12, seconds=300)
def enquire(site=None, kind="contact", full_name=None, email=None, phone=None, message=None, listing=None,
            project=None, agent=None, consent=0, website=None, page_url=None, preferred_date=None, utm=None):
	"""Public enquiry form. `website` is a honeypot (bots fill it); `site` is only a hint for /sites/<subdomain>
	preview access and is ignored when the request host identifies the website."""
	if cstr(website).strip():
		return {"ok": 1}  # silently drop bot submissions
	ws, host = _site_from_request(site)
	lead = enquiry_handler.enquire(
		ws, cstr(kind), full_name, email, phone, message, listing=listing or None, project=project or None,
		agent=agent or None, consent=consent, host=host, utm=_json(utm), page_url=page_url,
		preferred_date=preferred_date or None)
	return {"ok": 1, "reference": lead.name}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60)
def track_contact(site=None, kind=None, listing=None):
	try:
		ws, _host = _site_from_request(site)
	except frappe.DoesNotExistError:
		return {"ok": 0}
	if kind in ("whatsapp", "phone", "brochure"):
		portal_analytics.track(ws.name, "contact_clicks")
		if listing and listing_aggregator.includes(ws, listing):
			from thinknxg_estate_marketplace.services import analytics
			analytics.track(listing, "whatsapp_clicks" if kind == "whatsapp" else "call_clicks")
	return {"ok": 1}


@frappe.whitelist(methods=["POST"])
def upload_image(website, field="logo"):
	"""Logo, favicon, banner and social image of a website (stored against the website, public)."""
	site, _m = own_website(website)
	if field not in ("logo", "favicon", "banner_image", "og_image"):
		frappe.throw(_("Not permitted"))
	if field != "logo":
		features.assert_feature(site, "customization", _("Custom branding"))
	upload = frappe.request.files.get("file")
	if not upload:
		frappe.throw(_("Choose an image."))
	from thinknxg_estate_marketplace.services import media
	url = media.save_upload("Participant Website", site.name, upload.stream.read(), upload.filename)
	frappe.db.set_value("Participant Website", site.name, field, url)
	listing_aggregator.bump(site.account)
	return {"ok": True, "url": url}
