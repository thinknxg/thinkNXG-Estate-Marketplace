"""Context shared by every public marketplace page."""

import frappe
from frappe import _
from frappe.utils import cint

from thinknxg_estate_marketplace.services import i18n

NAV = [
	("/", "Home", "home"),
	("/buy", "Buy", "buy"),
	("/rent", "Rent", "rent"),
	("/commercial", "Commercial", "commercial"),
	("/new-projects", "New Projects", "projects"),
	("/agents", "Agents", "agents"),
	("/agencies", "Agencies", "agencies"),
	("/developers", "Developers", "developers"),
	("/pricing", "Pricing", "pricing"),
]


_ASSET_V = {}


def asset_version():
	"""Cache-busting token that changes whenever a shipped CSS/JS file changes (file size + mtime)."""
	import os
	root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "public")
	sig = []
	for sub in ("css", "js"):
		d = os.path.join(root, sub)
		if os.path.isdir(d):
			for n in sorted(os.listdir(d)):
				try:
					st = os.stat(os.path.join(d, n))
					sig.append((n, st.st_size, int(st.st_mtime)))
				except OSError:
					pass
	key = hash(tuple(sig))
	if _ASSET_V.get("key") != key:
		import hashlib
		_ASSET_V.update(key=key, v=hashlib.md5(repr(sig).encode()).hexdigest()[:10])
	return _ASSET_V["v"]


def site_context(context, active=None):
	context.asset_v = asset_version()
	s = frappe.get_cached_doc("Marketplace Settings")
	user = frappe.session.user
	context.no_cache = 1
	context.no_breadcrumbs = 1
	context.show_sidebar = 0
	context.body_class = "mp-body"
	context.favicon = "/assets/thinknxg_estate_marketplace/images/favicon.svg"
	memberships = []
	if user != "Guest":
		from thinknxg_estate_marketplace.services.accounts import memberships as _m
		memberships = _m(user)
	context.mp = frappe._dict(
		name=s.marketplace_name or "thinkNXG Estate Marketplace", tagline=s.tagline,
		logo=s.logo or "/assets/thinknxg_estate_marketplace/images/marketplace_logo.svg",
		nav=[{"url": u, "label": _(l), "key": k} for u, l, k in NAV], active=active,
		lang=i18n.lang(), rtl=i18n.is_rtl(), languages=i18n.enabled_languages(),
		user=None if user == "Guest" else {"email": user, "name": frappe.db.get_value("User", user, "full_name")},
		is_member=bool(memberships), base_currency=s.base_currency,
		map=dict(tiles=s.map_tile_url, attribution=s.map_attribution, lat=s.default_latitude, lng=s.default_longitude,
		         zoom=cint(s.default_zoom) or 11),
		support_email=s.support_email, sales_email=s.sales_email, phone=s.contact_phone,
		whatsapp=s.contact_whatsapp, footer_note=s.footer_note, noindex=cint(s.noindex_site),
		currencies=[r.currency for r in s.exchange_rates or []] + [s.base_currency],
	)
	context.mp_t = {
		"signin": _("Please sign in to save properties."), "saved": _("Saved"), "removed": _("Removed"),
		"error": _("Something went wrong. Please try again."), "compareMax": _("You can compare up to four properties."),
		"copied": _("Link copied"), "sent": _("Thank you. Your message was sent."), "noResults": _("No matches"),
		"searchSaved": _("Search saved. We will email you new matches."), "reported": _("Thank you, our team will review it."),
		"loading": _("Loading…"), "compare": _("Compare"), "viewDetails": _("View details"),
	}
	return context


def account_card(acc):
	return {"name": acc.account_name, "slug": acc.slug, "logo": acc.logo, "type": acc.account_type,
	        "verified": acc.verification_status == "Verified",
	        "url": f"/{'developer' if acc.account_type == 'Developer' else 'agency'}/{acc.slug}"}
