"""Property detail page: /listing/<slug>."""

import re

import frappe
from frappe import _
from frappe.utils import cstr, get_url

from thinknxg_estate_marketplace.services import i18n, promotions, search, seo
from thinknxg_estate_marketplace.services.accounts import account_names, is_staff
from thinknxg_estate_marketplace.services.locations import breadcrumbs
from thinknxg_estate_marketplace.services.site import account_card, site_context

no_cache = 1
GONE = ("Expired", "Unpublished", "Archived", "Suspended")


def embed_url(link):
	link = cstr(link).strip()
	m = re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/embed/)([\w-]{6,})", link)
	if m:
		return f"https://www.youtube-nocookie.com/embed/{m.group(1)}"
	m = re.search(r"vimeo\.com/(\d+)", link)
	if m:
		return f"https://player.vimeo.com/video/{m.group(1)}"
	return None


def get_context(context):
	site_context(context)
	slug = cstr(frappe.form_dict.get("slug")).strip().lower()
	name = frappe.db.get_value("Marketplace Property Listing", {"route": slug})
	if not name:
		raise frappe.DoesNotExistError
	doc = frappe.get_doc("Marketplace Property Listing", name)
	owner_view = frappe.session.user != "Guest" and (doc.account in account_names() or is_staff())
	if not doc.is_public:
		if doc.status in GONE and not owner_view:
			context.gone = True
			context.http_status_code = 410
			context.doc = frappe._dict(title=doc.title, location_label=doc.location_label, route=doc.route)
			context.similar = search.similar(doc.name, 8) or search.cards(frappe.get_all(
				"Marketplace Property Listing", filters={"is_public": 1, "city_name": doc.city_name}, pluck="name", limit=8))
			seo.apply(context, _("No longer available: {0}").format(doc.title), noindex=True)
			return context
		if not owner_view:
			raise frappe.DoesNotExistError
		context.preview = doc.status
	context.gone = False
	context.doc = doc
	context.title_text = i18n.localised(doc, "title")
	context.description_html = frappe.utils.sanitize_html(i18n.localised(doc, "description") or "")
	images = [i.medium or i.image for i in doc.images]
	context.images = images
	context.thumbs = [i.thumbnail or i.image for i in doc.images]
	context.captions = [i.caption or "" for i in doc.images]
	context.videos = [u for u in (embed_url(l) for l in cstr(doc.video_urls).splitlines()) if u]
	context.amenities = [a.amenity for a in doc.amenities]
	attr_labels = {a.name: (a.label_ar if i18n.lang() == "ar" and a.label_ar else a.label)
	               for a in frappe.get_all("Marketplace Listing Attribute", fields=["name", "label", "label_ar"])}
	context.attributes = [(attr_labels.get(a.attribute, a.attribute), a.value) for a in doc.attributes if a.value]
	acc = frappe.db.get_value("Marketplace Account", doc.account,
	                          ["name", "account_name", "account_type", "logo", "slug", "verification_status",
	                           "public_profile"], as_dict=True)
	context.publisher = account_card(acc)
	context.publisher_public = acc.public_profile and acc.account_type != "ERP Customer"
	context.agent = frappe.db.get_value("Marketplace Agent", doc.agent,
	                                    ["name", "full_name", "photo", "designation", "slug", "verification_status",
	                                     "languages", "public_profile"], as_dict=True) if doc.agent else None
	context.project = frappe.db.get_value("Marketplace Project", {"name": doc.project, "is_public": 1},
	                                      ["project_name", "route"], as_dict=True) if doc.project else None
	context.category_name = i18n.category_label(doc.category)  # not "category_label": that would shadow the Jinja function the card macro calls
	context.similar = search.similar(doc.name, 6)
	context.ad = promotions.active_ad("Listing Sidebar", doc.country)
	context.saved = bool(frappe.session.user != "Guest" and frappe.db.exists(
		"Marketplace Wishlist", {"user": frappe.session.user, "listing": doc.name}))
	if doc.latitude and doc.longitude:
		precise = not doc.hide_exact_location
		context.geo = {"lat": doc.latitude if precise else round(doc.latitude, 2),
		               "lng": doc.longitude if precise else round(doc.longitude, 2), "precise": precise}
	purpose = "buy" if doc.transaction_type == "Sale" else "rent"
	if doc.segment in ("Commercial", "Hospitality"):
		purpose = "commercial"
	crumbs = [{"label": _("Home"), "url": "/"}, {"label": _(purpose.title()), "url": f"/{purpose}"}]
	for b in breadcrumbs(doc.location):
		if b.location_type != "State":
			crumbs.append({"label": i18n.location_name(b), "url": f"/{purpose}/{b.path}"})
	crumbs.append({"label": doc.name, "url": f"/listing/{doc.route}"})
	context.crumbs = crumbs
	url = get_url(f"/listing/{doc.route}")
	context.share_url = url
	price = i18n.format_price(doc.price, doc.currency, doc.price_period, doc.price_on_request)
	seo.apply(context, doc.meta_title or f"{context.title_text} — {price}",
	          doc.meta_description or f"{price}. {doc.location_label}. {frappe.utils.strip_html(doc.description or '')}",
	          image=images[0] if images else None, canonical=f"/listing/{doc.route}", og_type="product",
	          noindex=bool(context.get("preview")), json_ld=seo.listing_json_ld(doc, url, images), breadcrumbs=crumbs)
	context.price_text = price
	return context
