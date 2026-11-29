"""Directories: /agents, /agencies, /developers"""

import frappe
from frappe import _
from frappe.utils import cint, cstr

from thinknxg_estate_marketplace.services import seo
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1
PAGE = 24
KINDS = {"agents": ("Agents", "agents"), "agencies": ("Agencies", "agencies"), "developers": ("Developers", "developers")}


def get_context(context):
	kind = cstr(frappe.form_dict.get("kind")) if frappe.form_dict.get("kind") in KINDS else "agencies"
	site_context(context, active=KINDS[kind][1])
	q = cstr(frappe.form_dict.get("q")).strip()[:60]
	page = max(cint(frappe.form_dict.get("page")) or 1, 1)
	values = {"q": f"%{q}%", "limit": PAGE, "offset": (page - 1) * PAGE}
	if kind == "agents":
		where = "a.is_active = 1 AND a.public_profile = 1 AND m.status = 'Active'" + (" AND a.full_name LIKE %(q)s" if q else "")
		rows = frappe.db.sql(f"""SELECT a.full_name name, a.slug, a.photo logo, a.designation, a.verification_status,
			a.languages, m.account_name, (SELECT COUNT(*) FROM `tabMarketplace Property Listing` l
			WHERE l.agent = a.name AND l.is_public = 1) listings, a.featured_until
			FROM `tabMarketplace Agent` a JOIN `tabMarketplace Account` m ON m.name = a.account WHERE {where}
			ORDER BY (a.featured_until > NOW()) DESC, (a.verification_status = 'Verified') DESC, listings DESC
			LIMIT %(limit)s OFFSET %(offset)s""", values, as_dict=True)
		total = frappe.db.sql(f"""SELECT COUNT(*) FROM `tabMarketplace Agent` a JOIN `tabMarketplace Account` m
			ON m.name = a.account WHERE {where}""", values)[0][0]
		for r in rows:
			r["url"] = f"/agent/{r.slug}"
			r["subtitle"] = " · ".join(filter(None, [r.designation, r.account_name, _("{0} listings").format(r.listings)]))
	else:
		types = ("Developer",) if kind == "developers" else ("Agency", "Broker")
		values["types"] = types
		where = "status = 'Active' AND public_profile = 1 AND account_type IN %(types)s" + (" AND account_name LIKE %(q)s" if q else "")
		rows = frappe.db.sql(f"""SELECT account_name name, slug, logo, account_type, verification_status, featured_until,
			(SELECT COUNT(*) FROM `tabMarketplace Property Listing` l WHERE l.account = a.name AND l.is_public = 1) listings,
			(SELECT COUNT(*) FROM `tabMarketplace Agent` g WHERE g.account = a.name AND g.is_active = 1) agents
			FROM `tabMarketplace Account` a WHERE {where}
			ORDER BY (featured_until > NOW()) DESC, (verification_status = 'Verified') DESC, listings DESC
			LIMIT %(limit)s OFFSET %(offset)s""", values, as_dict=True)
		total = frappe.db.sql(f"SELECT COUNT(*) FROM `tabMarketplace Account` a WHERE {where}", values)[0][0]
		for r in rows:
			r["url"] = f"/{'developer' if r.account_type == 'Developer' else 'agency'}/{r.slug}"
			r["subtitle"] = _("{0} listings · {1} agents").format(r.listings, r.agents)
	for r in rows:
		r["verified"] = r.verification_status == "Verified"
		r["featured"] = bool(r.featured_until and r.featured_until > frappe.utils.now_datetime())
	context.rows, context.total, context.page, context.pages = rows, total, page, max(1, -(-total // PAGE))
	context.kind, context.q = kind, q
	context.heading = _(KINDS[kind][0])
	seo.apply(context, _("Real estate {0}").format(context.heading.lower()) if kind != "developers" else _("Property developers"),
	          _("Find verified real estate professionals and see their live listings."), canonical=f"/{kind}",
	          noindex=bool(q) or page > 1)
	return context
