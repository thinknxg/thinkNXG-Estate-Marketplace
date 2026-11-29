"""New projects: /new-projects"""

import frappe
from frappe import _
from frappe.utils import cint, cstr

from thinknxg_estate_marketplace.services import seo
from thinknxg_estate_marketplace.services.search import resolve_location
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1
PAGE = 18


def get_context(context):
	site_context(context, active="projects")
	fd = frappe.form_dict
	loc = resolve_location(fd.get("location")) if fd.get("location") else None
	conds, values = ["p.is_public = 1"], {}
	if loc:
		conds.append("p.location IN (SELECT name FROM `tabMarketplace Location` WHERE lft >= %(l)s AND rgt <= %(r)s)")
		values.update(l=loc.lft, r=loc.rgt)
	if fd.get("status") in ("Upcoming", "Launched", "Under Construction", "Completed"):
		conds.append("p.project_status = %(s)s")
		values["s"] = fd.status
	page = max(cint(fd.get("page")) or 1, 1)
	where = " AND ".join(conds)
	context.projects = frappe.db.sql(f"""SELECT p.name, p.project_name, p.route, p.cover_image, p.location_label,
		p.starting_price, p.currency, p.project_status, p.handover_date, a.account_name developer, a.slug developer_slug
		FROM `tabMarketplace Project` p JOIN `tabMarketplace Account` a ON a.name = p.account
		WHERE {where} ORDER BY (p.featured_until > NOW()) DESC, p.modified DESC LIMIT {PAGE} OFFSET {(page - 1) * PAGE}""",
	                                 values, as_dict=True)
	total = frappe.db.sql(f"SELECT COUNT(*) FROM `tabMarketplace Project` p WHERE {where}", values)[0][0]
	context.page, context.pages, context.total = page, max(1, -(-total // PAGE)), total
	context.location = loc
	context.status = cstr(fd.get("status"))
	title = _("New projects and off-plan properties") + (f" — {loc.location_name}" if loc else "")
	seo.apply(context, title, _("Explore new developments, payment plans and handover dates from verified developers."),
	          canonical="/new-projects", noindex=bool(fd.get("status")))
	context.heading = title
	return context
