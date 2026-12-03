"""Page renderer for participant websites (registered under the `page_renderer` hook).

A request belongs to a website when its host is an Active Public Portal Domain (platform subdomain or
verified custom domain), or when the path is /sites/<subdomain>/... and path access is enabled.
Everything else falls through to the normal marketplace/website routing.
"""

import re
from urllib.parse import urlencode

import frappe
from frappe.utils import cint, cstr, sanitize_html
from frappe.website.page_renderers.base_renderer import BaseRenderer

from thinknxg_estate_marketplace.public_portal.services import (
	domain_router, features, listing_aggregator, participant_resolver, portal_analytics, seo_manager,
)
from thinknxg_estate_marketplace.services.accounts import slugify
from thinknxg_estate_marketplace.services.site import asset_version

HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
FONTS = {
	"Modern Sans": 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
	"Classic Serif": 'Georgia, "Times New Roman", Times, serif',
	"Humanist Sans": '"Segoe UI", "Trebuchet MS", Candara, Verdana, sans-serif',
}
BOTS = re.compile(r"bot|crawl|spider|slurp|preview|monitor|curl|wget|python-requests", re.I)
FILTERS = ("q", "transaction_type", "category", "bedrooms", "min_price", "max_price", "agent", "project")
TYPE_PAGES = {"projects": ("Developer", "ERP Customer", "Agency"), "agents": ("Agency", "ERP Customer")}


class PortalPageRenderer(BaseRenderer):
	def __init__(self, path=None, http_status_code=None):
		super().__init__(path, http_status_code)
		self.site = None
		self.prefix = ""
		self.rest = ""
		self.host = ""
		self.via_path = False
		self.challenge = None

	# ------------------------------------------------------------------ routing
	def can_render(self):
		req = frappe.local.request
		path = cstr(req.path)
		host = domain_router.request_host()
		self.host = host
		name, row = domain_router.website_for_host(host)
		if name:
			self.site = frappe.get_doc("Participant Website", name)
			self.rest = path.strip("/")
			return True
		if row and row.status in ("Pending Verification", "Failed") and path == domain_router.CHALLENGE_PATH:
			self.challenge = frappe.db.get_value("Public Portal Domain", row.name, "verification_token")
			return True
		hit = domain_router.path_site(path)
		if hit:
			self.site = frappe.get_doc("Participant Website", hit[0])
			self.prefix, self.rest, self.via_path = hit[1], hit[2], True
			return True
		return False

	# ------------------------------------------------------------------ dispatch
	def render(self):
		if self.challenge:
			return self._text(self.challenge)
		site = self.site
		if not participant_resolver.is_servable(site):
			return self._html(self._template("unavailable", self._context("Not available")), 404)
		if not features.get(site).website:
			return self._html(self._template("unavailable", self._context("Not available")), 404)

		if not self.via_path:
			target = domain_router.canonical_host(site.name, self.host)
			if target and target != self.host:
				return self._redirect(target)

		rest = self.rest.strip("/")
		query = frappe.local.form_dict
		try:
			if rest == "sitemap.xml":
				return self._text(seo_manager.sitemap(site, self._base()), "application/xml")
			if rest == "robots.txt":
				body = seo_manager.robots(site, self._base())
				if self.via_path:
					body = seo_manager.NOINDEX_ROBOTS
				return self._text(body)
			parts = rest.split("/") if rest else []
			if not parts:
				return self.home()
			head = parts[0]
			if head == "properties":
				return self.property(parts[1]) if len(parts) > 1 else self.properties(query)
			if head in TYPE_PAGES:
				if site.website_type not in TYPE_PAGES[head]:
					return self.not_found()
				if head == "projects":
					return self.project(parts[1]) if len(parts) > 1 else self.projects()
				return self.agents(parts[1] if len(parts) > 1 else None)
			if head == "contact" and len(parts) == 1:
				return self.contact()
			page = frappe.db.get_value("Public Portal Page", {"website": site.name, "slug": head, "is_published": 1},
			                           ["title", "content", "meta_description", "page_type"], as_dict=True)
			if page and len(parts) == 1:
				return self.page(page)
			if head == "about" and len(parts) == 1:
				return self.page(frappe._dict(title="About", content=site.about, meta_description=None,
				                              page_type="About"))
		except frappe.DoesNotExistError:
			pass
		return self.not_found()

	# ------------------------------------------------------------------ pages
	def home(self):
		site = self.site
		ctx = self._context(site.seo_title or site.website_name, description=site.seo_description, home=True)
		ctx.featured = listing_aggregator.featured(site) if cint(site.show_featured) else []
		ctx.latest = [] if ctx.featured else listing_aggregator.listings(site, page=1, page_size=6)["rows"]
		ctx.projects = listing_aggregator.projects(site, 6)
		ctx.agents = listing_aggregator.agents(site, 8)
		ctx.facets = listing_aggregator.facets(site)
		ctx.total = listing_aggregator.counts(site)
		ctx.meta.json_ld = [self._ld(seo_manager.organisation_ld(site, self._base()))]
		self._track("visits")
		return self._html(self._template("home", ctx))

	def properties(self, query):
		site = self.site
		filters = {k: query.get(k) for k in FILTERS if query.get(k)}
		page = max(cint(query.get("page")), 1)
		result = listing_aggregator.listings(site, filters, page=page, sort=self._sort(query.get("sort")))
		ctx = self._context("Properties", description=f"Properties from {site.website_name}", path="/properties")
		ctx.update(result=result, filters=filters, facets=listing_aggregator.facets(site), page=page,
		           sort=cstr(query.get("sort")))
		def link(n):
			keep = {k: v for k, v in {**filters, "sort": cstr(query.get("sort")), "page": n}.items() if v}
			return "?" + urlencode(keep)
		ctx.pager = {"prev": link(page - 1) if page > 1 else None,
		             "next": link(page + 1) if page < result["pages"] else None}
		if filters or page > 1:
			ctx.meta.robots = "noindex, follow"  # filtered views never compete with the main listing page
		self._track("visits")
		if filters:
			self._track("searches")
		return self._html(self._template("properties", ctx))

	def property(self, slug):
		site = self.site
		name = frappe.db.get_value("Marketplace Property Listing", {"route": cstr(slug).lower()})
		if not name or not listing_aggregator.includes(site, name):
			raise frappe.DoesNotExistError
		doc = frappe.get_doc("Marketplace Property Listing", name)
		images = [i.medium or i.image for i in doc.images]
		cover = images[0] if images else doc.cover_image
		path = f"/properties/{doc.route}"
		ctx = self._context(doc.title, description=doc.description, image=cover, path=path, og_type="article")
		agent = frappe.db.get_value("Marketplace Agent", doc.agent, ["name", "full_name", "photo", "phone", "whatsapp",
		                                                              "email", "designation"], as_dict=True) if doc.agent else None
		ctx.update(doc=doc, images=images, description_html=sanitize_html(doc.description or ""),
		           listing_agent=agent, amenities=[a.amenity for a in doc.amenities],
		           related=listing_aggregator.listings(site, {}, page=1, page_size=4)["rows"])
		ctx.related = [r for r in ctx.related if r.name != doc.name][:3]
		ctx.meta.json_ld = [self._ld(seo_manager.listing_ld(doc, self._base() + path, cover and (
			self._base() + cover if cover.startswith("/") else cover)))]
		self._track("property_views")
		from thinknxg_estate_marketplace.services import analytics
		analytics.track(doc.name, "views")
		return self._html(self._template("property", ctx))

	def projects(self):
		ctx = self._context("Projects", description=f"Projects by {self.site.website_name}", path="/projects")
		ctx.projects = listing_aggregator.projects(self.site)
		self._track("visits")
		return self._html(self._template("projects", ctx))

	def project(self, slug):
		site = self.site
		name = frappe.db.get_value("Marketplace Project", {"route": cstr(slug).lower(), "account": site.account,
		                                                   "is_public": 1})
		if not name or site.website_type not in TYPE_PAGES["projects"]:
			raise frappe.DoesNotExistError
		doc = frappe.get_doc("Marketplace Project", name)
		images = [i.medium or i.image for i in doc.images]
		ctx = self._context(doc.project_name, description=doc.meta_description or doc.description,
		                    image=images[0] if images else doc.cover_image, path=f"/projects/{doc.route}")
		ctx.update(doc=doc, images=images, description_html=sanitize_html(doc.description or ""),
		           units=listing_aggregator.listings(site, {"project": doc.name}, page=1, page_size=12)["rows"])
		self._track("project_views")
		return self._html(self._template("project", ctx))

	def agents(self, slug=None):
		site = self.site
		ctx = self._context("Our team", description=f"The team at {site.website_name}", path="/agents")
		rows = listing_aggregator.agents(site)
		if slug:
			rows = [a for a in rows if a.slug == cstr(slug).lower()]
			if not rows:
				raise frappe.DoesNotExistError
			ctx.listings = listing_aggregator.listings(site, {"agent": rows[0].name}, page=1, page_size=12)["rows"]
			ctx.meta.title = f"{rows[0].full_name} | {site.website_name}"
			ctx.meta.canonical = self._base() + f"/agents/{rows[0].slug}"
		ctx.agents = rows
		ctx.single = bool(slug)
		self._track("visits")
		return self._html(self._template("agents", ctx))

	def contact(self):
		ctx = self._context("Contact", description=f"Contact {self.site.website_name}", path="/contact")
		self._track("visits")
		return self._html(self._template("contact", ctx))

	def page(self, page):
		ctx = self._context(page.title, description=page.meta_description or page.content,
		                    path="/" + (slugify(page.title) if not self.rest else self.rest.strip("/")))
		ctx.page = frappe._dict(title=page.title, content=sanitize_html(page.content or ""))
		self._track("visits")
		return self._html(self._template("page", ctx))

	def not_found(self):
		return self._html(self._template("notfound", self._context("Page not found")), 404)

	# ------------------------------------------------------------------ helpers
	def _sort(self, value):
		return {"newest": "newest", "price_asc": "price_asc", "price_desc": "price_desc"}.get(cstr(value))

	def _base(self):
		return seo_manager.base_url(self.site, self.host) if not self.via_path else (
			f"{seo_manager.scheme_for(self.host)}://{self.host}{self.prefix}")

	def _ld(self, data):
		import json
		return json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")

	def _theme(self):
		site = self.site
		theme = frappe.db.get_value("Public Portal Theme", site.theme, ["layout", "default_primary", "default_secondary",
		                                                                  "default_font"], as_dict=True) if site.theme else None
		theme = theme or frappe._dict(layout="Minimal", default_primary="#0F766E", default_secondary="#0F172A",
		                              default_font="Modern Sans")
		custom = features.get(site).customization
		primary = site.primary_color if custom and HEX.match(cstr(site.primary_color)) else theme.default_primary
		secondary = site.secondary_color if custom and HEX.match(cstr(site.secondary_color)) else theme.default_secondary
		font = site.font_family if custom and site.font_family in FONTS else theme.default_font
		return frappe._dict(layout=(theme.layout or "Minimal").lower(), primary=primary if HEX.match(cstr(primary)) else "#0F766E",
		                    secondary=secondary if HEX.match(cstr(secondary)) else "#0F172A",
		                    font=FONTS.get(font, FONTS["Modern Sans"]), customised=bool(custom))

	def _menu(self):
		site = self.site
		items = [("Home", "/"), ("Properties", "/properties")]
		if site.website_type in TYPE_PAGES["projects"] and cint(site.show_projects):
			items.append(("Projects", "/projects"))
		if site.website_type in TYPE_PAGES["agents"] and cint(site.show_agents):
			items.append(("Team", "/agents"))
		items.append(("About", "/about"))
		for p in frappe.get_all("Public Portal Page", filters={"website": site.name, "is_published": 1, "show_in_menu": 1},
		                        fields=["title", "slug"], order_by="sort_order asc, creation asc"):
			if p.slug != "about":
				items.append((p.title, "/" + p.slug))
		items.append(("Contact", "/contact"))
		return [{"label": t, "url": self.prefix + u} for t, u in items]

	def _context(self, title, description=None, image=None, path="/", og_type="website", home=False):
		site = self.site
		customised = features.get(site).customization
		acc, agent = participant_resolver.context(site)
		base = self._base()
		meta = seo_manager.page_meta(site, title, description, image, self.prefix and (path) or path, base,
		                             indexable=seo_manager.is_indexable(site, self.host, self.via_path), og_type=og_type)
		if self.via_path:
			meta.canonical = seo_manager.base_url(site, None) + path if seo_manager.primary_host(site) else None
		wa = re.sub(r"\D", "", cstr(site.contact_whatsapp))
		return frappe._dict(asset_v=asset_version(),
			site=site, acc=acc, agent=agent, prefix=self.prefix, base=base, meta=meta, theme=self._theme(),
			menu=self._menu(), whatsapp=wa, about_html=sanitize_html(site.about or ""),
			hero_heading=(site.hero_heading if customised and site.hero_heading else site.website_name),
			hero_subheading=(site.hero_subheading if customised and site.hero_subheading else site.tagline),
			layout_list=(site.listing_layout == "List" and customised), host=self.host, home=home,
			verified=(acc.verification_status == "Verified") if acc else False,
			socials=[(n, u) for n, u in (("Facebook", site.facebook_url), ("Instagram", site.instagram_url),
			                             ("X", site.x_url), ("LinkedIn", site.linkedin_url),
			                             ("YouTube", site.youtube_url)) if u and re.match(r"^https?://", cstr(u))],
			path=path, year=frappe.utils.getdate().year, lang=(frappe.local.lang or "en").split("-")[0],
		)

	def _template(self, name, ctx):
		return frappe.render_template(f"templates/portal/{name}.html", ctx)

	def _track(self, event):
		if BOTS.search(cstr(frappe.local.request.headers.get("User-Agent"))):
			return
		portal_analytics.track(self.site.name, event)
		if event in ("property_views", "project_views"):
			portal_analytics.track(self.site.name, "visits")

	def _html(self, html, status=200):
		return self.build_response(html, status, {"Cache-Control": "no-cache", "X-Robots-Tag":
		                                           "noindex" if self.via_path else "all"})

	def _text(self, body, mime="text/plain"):
		from werkzeug.wrappers import Response
		resp = Response(body, mimetype=mime)
		resp.headers["Cache-Control"] = "no-cache"
		return resp

	def _redirect(self, target_host):
		from werkzeug.wrappers import Response
		req = frappe.local.request
		url = f"{seo_manager.scheme_for(target_host)}://{target_host}{req.path}"
		if req.query_string:
			url += "?" + req.query_string.decode()
		resp = Response("", status=301)
		resp.headers["Location"] = url
		return resp
