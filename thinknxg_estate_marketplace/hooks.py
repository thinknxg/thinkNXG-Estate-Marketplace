app_name = "thinknxg_estate_marketplace"
app_title = "thinkNXG Estate Marketplace"
app_publisher = "Kreatao"
app_description = "Global property buy, sell, rent and lease marketplace and SaaS platform on thinkNXG ERP"
app_email = "sales@kreatao.com"
app_license = "MIT"
app_logo_url = "/assets/thinknxg_estate_marketplace/images/marketplace_logo.svg"

required_apps = ["erpnext"]

after_install = "thinknxg_estate_marketplace.setup.install.after_install"
after_migrate = "thinknxg_estate_marketplace.setup.install.after_migrate"
before_uninstall = "thinknxg_estate_marketplace.setup.install.before_uninstall"

add_to_apps_screen = [
	{
		"name": "thinknxg_estate_marketplace",
		"logo": "/assets/thinknxg_estate_marketplace/images/marketplace_logo.svg",
		"title": "Estate Marketplace",
		"route": "/app/estate-marketplace",
		"has_permission": "thinknxg_estate_marketplace.services.accounts.is_staff",
	}
]

# Website users (buyers, tenants, publishers) land in their portal after login, not the desk.
role_home_page = {"Marketplace Member": "portal"}

MARKETPLACE_ROLES = ["Marketplace Manager", "Marketplace Moderator", "Marketplace Finance", "Marketplace Support",
                     "Marketplace Member"]

fixtures = [
	{"dt": "Role", "filters": [["name", "in", MARKETPLACE_ROLES]]},
]

# ----------------------------------------------------------------------------- website
# The marketplace normally owns the whole website of its site (a dedicated hub site). The home
# page is taken over only when Marketplace Settings asks for it; see setup.install.
website_context = {
	"favicon": "/assets/thinknxg_estate_marketplace/images/favicon.svg",
	"splash_image": "/assets/thinknxg_estate_marketplace/images/marketplace_logo.svg",
}

_SEARCH = "mp/search"
website_route_rules = [
	{"from_route": "/buy", "to_route": _SEARCH, "defaults": {"purpose": "buy"}},
	{"from_route": "/buy/<path:location>", "to_route": _SEARCH, "defaults": {"purpose": "buy"}},
	{"from_route": "/rent", "to_route": _SEARCH, "defaults": {"purpose": "rent"}},
	{"from_route": "/rent/<path:location>", "to_route": _SEARCH, "defaults": {"purpose": "rent"}},
	{"from_route": "/commercial", "to_route": _SEARCH, "defaults": {"purpose": "commercial"}},
	{"from_route": "/commercial/<path:location>", "to_route": _SEARCH, "defaults": {"purpose": "commercial"}},
	{"from_route": "/search", "to_route": _SEARCH, "defaults": {"purpose": "all"}},
	{"from_route": "/listing/<slug>", "to_route": "mp/listing"},
	{"from_route": "/new-projects", "to_route": "mp/projects"},
	{"from_route": "/project/<slug>", "to_route": "mp/project"},
	{"from_route": "/agents", "to_route": "mp/directory", "defaults": {"kind": "agents"}},
	{"from_route": "/agencies", "to_route": "mp/directory", "defaults": {"kind": "agencies"}},
	{"from_route": "/developers", "to_route": "mp/directory", "defaults": {"kind": "developers"}},
	{"from_route": "/agent/<slug>", "to_route": "mp/profile", "defaults": {"kind": "agent"}},
	{"from_route": "/agency/<slug>", "to_route": "mp/profile", "defaults": {"kind": "agency"}},
	{"from_route": "/developer/<slug>", "to_route": "mp/profile", "defaults": {"kind": "developer"}},
	{"from_route": "/compare", "to_route": "mp/compare"},
	{"from_route": "/pricing", "to_route": "mp/pricing"},
	{"from_route": "/list-your-property", "to_route": "mp/list_property"},
	{"from_route": "/about-us", "to_route": "mp/about"},
	{"from_route": "/contact-us", "to_route": "mp/contact"},
	{"from_route": "/register", "to_route": "mp/register"},
	{"from_route": "/portal", "to_route": "mp/portal"},
	{"from_route": "/portal/<path:section>", "to_route": "mp/portal"},
	{"from_route": "/checkout/return", "to_route": "mp/checkout_return"},
]

standard_portal_menu_items = [
	{"title": "My Marketplace", "route": "/portal", "role": "Marketplace Member"},
]

jinja = {
	"methods": [
		"thinknxg_estate_marketplace.services.i18n.format_price",
		"thinknxg_estate_marketplace.services.i18n.format_area",
		"thinknxg_estate_marketplace.services.i18n.listing_url",
		"thinknxg_estate_marketplace.services.i18n.thumb",
		"thinknxg_estate_marketplace.services.i18n.category_label",
	]
}

# ----------------------------------------------------------------------------- permissions
# Business users (owners, agents, agencies, developers, ERP customers) are website users. They get
# no DocType permissions at all: every portal action goes through whitelisted APIs that resolve
# the account from the session. The conditions below are defence in depth for desk users with
# limited roles and for any future role that is given DocType access.
_PERM = "thinknxg_estate_marketplace.services.permissions"
_ACCOUNT_SCOPED = [
	"Marketplace Property Listing", "Marketplace Lead", "Marketplace Viewing", "Marketplace Rental Application",
	"Marketplace Subscription", "Marketplace Order", "Marketplace Invoice", "Marketplace Payment",
	"Marketplace ERP Installation", "Marketplace Featured Credit Entry", "Marketplace Promotion",
	"Marketplace Agent", "Marketplace Agency Branch", "Marketplace Project", "Marketplace Verification Request",
	"Marketplace Sync Log", "Marketplace Webhook Delivery", "Marketplace API Usage", "Marketplace Listing Stat",
]
permission_query_conditions = {dt: f"{_PERM}.account_query" for dt in _ACCOUNT_SCOPED}
permission_query_conditions.update({
	"Marketplace Account": f"{_PERM}.account_doc_query",
	"Marketplace Wishlist": f"{_PERM}.own_user_query",
	"Marketplace Saved Search": f"{_PERM}.own_user_query",
	"Marketplace Recent View": f"{_PERM}.own_user_query",
})
has_permission = {dt: f"{_PERM}.has_permission" for dt in permission_query_conditions}

# Participant websites: hosts and /sites/<subdomain> are served before the regular website routing.
page_renderer = ["thinknxg_estate_marketplace.public_portal.renderer.PortalPageRenderer"]

# ----------------------------------------------------------------------------- events
_PP = "thinknxg_estate_marketplace.public_portal.services.listing_aggregator"
doc_events = {
	"Marketplace Property Listing": {
		"on_update": ["thinknxg_estate_marketplace.services.search.invalidate_cache", f"{_PP}.on_listing_change"],
		"on_trash": f"{_PP}.on_listing_change",
	},
	"Marketplace Project": {"on_update": f"{_PP}.on_listing_change", "on_trash": f"{_PP}.on_listing_change"},
	"Marketplace Agent": {"on_update": f"{_PP}.on_listing_change", "on_trash": f"{_PP}.on_listing_change"},
	"Marketplace Account": {"on_update": f"{_PP}.on_account_change"},
}

# ----------------------------------------------------------------------------- scheduler
_S = "thinknxg_estate_marketplace.services"
scheduler_events = {
	"cron": {
		# deliver leads to ERP installations, with backoff
		"*/2 * * * *": [f"{_S}.webhooks_out.process_due_deliveries"],
		# push buffered impression / view / click counters into Marketplace Listing Stat
		"*/10 * * * *": [f"{_S}.analytics.flush_counters",
		                 "thinknxg_estate_marketplace.public_portal.services.portal_analytics.flush_counters"],
		"*/15 * * * *": [f"{_S}.promotions.activate_and_expire"],
		"7 */3 * * *": ["thinknxg_estate_marketplace.public_portal.services.domain_router.monitor"],
	},
	"hourly": [
		f"{_S}.media.process_pending_images",
		f"{_S}.integrations.refresh_installation_health",
	],
	"daily": [
		f"{_S}.listings.expire_listings",
		f"{_S}.listings.send_expiry_notices",
		f"{_S}.subscriptions.run_daily_lifecycle",
		f"{_S}.saved_searches.send_alerts_daily",
		f"{_S}.search.refresh_price_base",
		f"{_S}.quality.rescan_recent",
	],
	"weekly": [
		f"{_S}.saved_searches.send_alerts_weekly",
		f"{_S}.maintenance.purge_old_logs",
		"thinknxg_estate_marketplace.public_portal.services.portal_analytics.purge_old",
	],
}

# ----------------------------------------------------------------------------- misc
ignore_links_on_delete = ["Marketplace Sync Log", "Marketplace Webhook Delivery", "Marketplace API Usage",
                          "Marketplace Listing Stat", "Marketplace Recent View"]

export_python_type_annotations = False
