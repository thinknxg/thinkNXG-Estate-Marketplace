app_name = "thinknxg_estate_connector"
app_title = "thinkNXG Estate Marketplace Connector"
app_publisher = "Kreatao"
app_description = "Publish thinkNXG Estate properties to thinkNXG Estate Marketplace and receive marketplace leads"
app_email = "sales@kreatao.com"
app_license = "MIT"

required_apps = ["thinknxg_estate"]

after_install = "thinknxg_estate_connector.setup.after_install"
after_migrate = "thinknxg_estate_connector.setup.after_install"

doctype_js = {
	"Property": "public/js/property_marketplace.js",
	"Unit": "public/js/property_marketplace.js",
}

doctype_list_js = {
	"Property": "public/js/marketplace_list.js",
	"Unit": "public/js/marketplace_list.js",
}

doc_events = {
	"Unit": {"on_update": "thinknxg_estate_connector.publisher.on_source_update"},
	"Property": {"on_update": "thinknxg_estate_connector.publisher.on_source_update"},
}

scheduler_events = {
	"cron": {"*/15 * * * *": ["thinknxg_estate_connector.leads.pull"]},
	"hourly": ["thinknxg_estate_connector.publisher.retry_failed"],
	"daily": ["thinknxg_estate_connector.publisher.refresh_statuses"],
}
