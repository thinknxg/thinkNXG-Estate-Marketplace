#!/usr/bin/env python3
"""DocType generator for the thinkNXG Estate Marketplace Connector (reuses the hub's field DSL)."""

import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("hubgen", os.path.join(HERE, "..", "..", "scripts", "generate_doctypes.py"))
hub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hub)
F, S, C, T, Sel, L, Chk, build = hub.F, hub.S, hub.C, hub.T, hub.Sel, hub.L, hub.Chk, hub.build

APP = "thinknxg_estate_connector"
MODULE, FOLDER = "Estate Marketplace Connector", "estate_marketplace_connector"
FULL = dict(read=1, write=1, create=1, delete=1, report=1, export=1, print=1, email=1, share=1)
READ = dict(read=1, report=1, export=1, print=1)
EDIT = dict(read=1, write=1, create=1, report=1, export=1, print=1)
MANAGERS = [dict(role="System Manager", **FULL), dict(role="RE Manager", **FULL)]
STAFF = MANAGERS + [dict(role="Property Manager", **EDIT), dict(role="Leasing Manager", **EDIT),
                    dict(role="RE Sales Manager", **EDIT), dict(role="RE Sales Agent", **READ)]

DOCTYPES = [
	dict(name="Marketplace Connector Settings", issingle=1, permissions=MANAGERS, fields=[
		T("Connection"),
		Chk("enabled", label="Enabled"),
		F("hub_url", label="Marketplace Address", description="e.g. https://market.thinknxg.com"),
		F("api_key", label="API Key"), F("api_secret", "Password", label="API Secret"),
		F("webhook_secret", "Password", label="Webhook Secret"), F("installation_id", label="Installation ID"),
		C(),
		Sel("lead_delivery", ["Push and Pull", "Push", "Pull"], description="Push: the marketplace sends each lead here "
		    "as it arrives. Pull: this site collects leads every 15 minutes."),
		F("connection_status", ro=True), F("last_handshake_on", "Datetime", ro=True),
		F("plan", ro=True), F("entitlements", "Code", opts="JSON", ro=True),
		T("Publishing Defaults"),
		Sel("default_transaction_type", ["Rent", "Sale", "Lease"]),
		L("default_currency", "Currency", description="Used when the company has no default currency."),
		Chk("auto_sync", label="Sync Changes Automatically", default=1,
		    description="Push price, availability and photo changes of published properties as they are saved."),
		Chk("hide_exact_location", default=1),
		C(),
		L("lead_source", "Lead Source RE", label="Lead Source for Marketplace Leads"),
		F("default_agent_name", label="Contact Person Name"), F("default_agent_email", label="Contact Person Email"),
		F("default_agent_phone", label="Contact Person Phone"),
		S("Category Mapping", description="Map ERP unit / property types to marketplace category slugs. "
		  "Built-in defaults cover the standard types."),
		F("category_map", "Table", opts="Marketplace Category Map"),
		S("Location Mapping", description="Optional. Map ERP city / area values to a marketplace location path "
		  "(e.g. oman/muscat/qurum). Unmapped places are sent as country, city and area."),
		F("location_map", "Table", opts="Marketplace Location Map"),
	]),
	dict(name="Marketplace Category Map", istable=1, editable_grid=1, fields=[
		F("erp_type", reqd=1, lv=True, label="ERP Type"), F("marketplace_category", reqd=1, lv=True,
		                                                     label="Marketplace Category (slug)")]),
	dict(name="Marketplace Location Map", istable=1, editable_grid=1, fields=[
		F("city", lv=True), F("area", lv=True), F("marketplace_location", reqd=1, lv=True,
		                                         label="Marketplace Location Path")]),
	dict(name="Marketplace Publication", autoname="format:MPUB-{#####}", track_changes=1,
	     title_field="title", show_title_field_in_link=1, permissions=STAFF, fields=[
		Sel("publish", ["Unit", "Property"], label="Publish a", reqd=1),
		L("unit", "Unit", depends_on="eval:doc.publish=='Unit'", lv=True),
		L("property", "Property", lv=True, sf=True),
		F("title", ro=True, lv=True),
		Sel("transaction_type", ["Rent", "Sale", "Lease"]),
		Chk("auto_sync", default=1),
		C(),
		Sel("status", ["Draft", "Queued", "Published", "Pending Review", "Not Published", "Unpublished", "Failed"],
		    ro=True, lv=True, sf=True),
		F("marketplace_listing", ro=True, lv=True), F("marketplace_url", ro=True, options="URL"),
		F("marketplace_status", ro=True), F("featured_level", "Int", ro=True),
		F("expires_on", "Date", ro=True),
		S("Overrides", collapsible=True, description="Leave blank to use the ERP record."),
		F("title_override"), F("price_override", "Currency", opts="currency"), L("currency", "Currency"),
		Sel("price_period", ["", "Per Year", "Per Month", "Total"]),
		F("category_override", label="Marketplace Category (slug)"),
		F("description_override", "Text Editor"),
		S("Sync"),
		F("last_synced_on", "Datetime", ro=True), F("last_payload_hash", ro=True, hidden=1),
		F("sync_attempts", "Int", ro=True), C(), F("last_error", "Small Text", ro=True),
		F("moderation_notes", "Small Text", ro=True), F("warnings", "Small Text", ro=True),
	]),
	dict(name="Marketplace Lead Link", autoname="hash", in_create=1, permissions=STAFF, fields=[
		F("lead_uid", unique=1, reqd=1, lv=True, label="Marketplace Lead UID"),
		L("re_lead", "RE Lead", lv=True), F("marketplace_lead", lv=True), F("marketplace_listing"),
		L("publication", "Marketplace Publication"), Sel("lead_type", ["Enquiry", "Viewing Request", "Callback",
		                                                               "More Information", "Rental Application"]),
		Chk("matched_existing", label="Added to an Existing Lead"),
	]),
	dict(name="Marketplace Connector Log", autoname="hash", in_create=1, sort_field="creation",
	     permissions=MANAGERS + [dict(role="Property Manager", **READ)], fields=[
		Sel("direction", ["Outbound", "Inbound"], lv=True), F("operation", lv=True),
		Sel("status", ["Success", "Failed", "Rejected", "Duplicate"], lv=True, sf=True),
		F("http_status", "Int", lv=True), L("publication", "Marketplace Publication"),
		F("nonce", unique=1, ro=True), C(), F("duration_ms", "Int"), F("message", "Small Text"),
		F("response", "Code", opts="JSON"),
	]),
]


def main():
	root = os.path.join(HERE, "..", APP, FOLDER, "doctype")
	os.makedirs(root, exist_ok=True)
	for init in (os.path.join(root, "__init__.py"), os.path.join(root, "..", "__init__.py")):
		open(init, "a").close()
	for d in DOCTYPES:
		d["module"] = MODULE
		d.setdefault("permissions", [])
		folder = os.path.join(root, hub.scrub(d["name"]))
		os.makedirs(folder, exist_ok=True)
		open(os.path.join(folder, "__init__.py"), "a").close()
		out = build(d)
		with open(os.path.join(folder, hub.scrub(d["name"]) + ".json"), "w") as fh:
			json.dump(out, fh, indent=1, sort_keys=True, ensure_ascii=False)
			fh.write("\n")
		py = os.path.join(folder, hub.scrub(d["name"]) + ".py")
		if not os.path.exists(py):
			with open(py, "w") as fh:
				fh.write(hub.CONTROLLER.format(cls=d["name"].replace(" ", "")))
	print(f"{len(DOCTYPES)} connector doctypes written")


if __name__ == "__main__":
	main()
