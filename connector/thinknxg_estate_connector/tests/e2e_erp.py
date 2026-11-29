"""ERP-side steps of the cross-site end-to-end test (scripts/e2e/run.sh). Not a unit test module."""

import io
import json

import frappe

STATE = "/tmp/mp_e2e_state.json"


def _state():
	return json.load(open(STATE))


def setup(hub_url="http://market.test:8000"):
	creds = _state()["creds"]
	if not frappe.db.exists("Company", "E2E Estates LLC"):
		frappe.get_doc({"doctype": "Company", "company_name": "E2E Estates LLC", "abbr": "E2E", "country": "Oman",
		                "default_currency": "OMR"}).insert(ignore_permissions=True)
	s = frappe.get_single("Marketplace Connector Settings")
	s.update({"enabled": 1, "hub_url": hub_url, "api_key": creds["api_key"], "api_secret": creds["api_secret"],
	          "webhook_secret": creds["webhook_secret"], "installation_id": creds["installation_id"],
	          "lead_delivery": "Push and Pull", "default_transaction_type": "Rent", "default_currency": "OMR",
	          "default_agent_name": "Leasing Desk", "default_agent_email": "leasing.e2e@example.com",
	          "default_agent_phone": "+96890001111"})
	s.save(ignore_permissions=True)
	frappe.db.commit()
	from thinknxg_estate_connector import api
	res = api.test_connection()
	frappe.db.commit()
	print(json.dumps({"connected": res.get("account_name"), "plan": res["entitlements"]["plan_name"]}))


def make_unit(rent=7800):
	from PIL import Image
	if frappe.db.exists("Property", {"property_name": "E2E Tower"}):
		prop = frappe.get_doc("Property", {"property_name": "E2E Tower"})
	else:
		prop = frappe.get_doc({"doctype": "Property", "property_name": "E2E Tower", "property_type": "Apartment Building",
		                       "ownership_type": "Company", "country": "Oman", "company": "E2E Estates LLC",
		                       "city": "Muscat", "area": "Qurum", "latitude": 23.6171, "longitude": 58.4869,
		                       "notes": "<p>Sea-facing tower in Qurum with gym, pool and covered parking.</p>"})
		prop.insert(ignore_permissions=True)
		buf = io.BytesIO()
		Image.new("RGB", (800, 600), (40, 90, 150)).save(buf, "JPEG")
		f = frappe.get_doc({"doctype": "File", "file_name": "e2e-tower.jpg", "content": buf.getvalue(), "is_private": 0,
		                    "attached_to_doctype": "Property", "attached_to_name": prop.name}).insert(ignore_permissions=True)
		prop.append("photos", {"image": f.file_url, "caption": "Front", "is_cover": 1})
		prop.save(ignore_permissions=True)
	unit = frappe.db.get_value("Unit", {"property": prop.name, "unit_no": "E2E-UNIT-1"})
	if not unit:
		unit = frappe.get_doc({"doctype": "Unit", "property": prop.name, "unit_no": "E2E-UNIT-1",
		                       "unit_title": "Two bedroom sea-view apartment, E2E Tower", "unit_type": "2BR",
		                       "bedrooms": 2, "bathrooms": 2, "area_sqm": 128, "status": "Vacant",
		                       "furnishing": "Semi Furnished", "parking_slots": 1,
		                       "charges": [{"charge_type": "Rent", "description": "Rent", "amount": rent,
		                                    "frequency": "Annual"}]}).insert(ignore_permissions=True).name
	else:  # re-runs: start from an available unit again
		frappe.db.set_value("Unit", unit, "status", "Vacant", update_modified=False)
	frappe.db.commit()
	print(json.dumps({"property": prop.name, "unit": unit,
	                  "annual_rent": frappe.db.get_value("Unit", unit, "annual_rent")}))



def publish():
	from thinknxg_estate_connector import api
	unit = frappe.db.get_value("Unit", {"unit_no": "E2E-UNIT-1"})
	res = api.publish("Unit", unit, "Rent")
	frappe.db.commit()
	print(json.dumps({k: res.get(k) for k in ("publication", "status", "listing", "created", "warnings", "error")}))


def change_rent(amount=None):
	unit = frappe.get_doc("Unit", {"unit_no": "E2E-UNIT-1"})
	amount = amount or (unit.annual_rent or 7800) + 600
	for row in unit.charges:
		if row.charge_type == "Rent":
			row.amount = amount
	unit.save(ignore_permissions=True)
	from thinknxg_estate_connector import publisher
	pub = frappe.db.get_value("Marketplace Publication", {"unit": unit.name})
	res = publisher.sync(pub)
	frappe.db.commit()
	print(json.dumps({"annual_rent": unit.annual_rent, "status": res.get("status"), "changed": res.get("changed"),
	                  "listing": res.get("listing")}))


def set_occupied():
	unit = frappe.get_doc("Unit", {"unit_no": "E2E-UNIT-1"})
	frappe.db.set_value("Unit", unit.name, "status", "Occupied")
	from thinknxg_estate_connector import publisher
	res = publisher.sync(frappe.db.get_value("Marketplace Publication", {"unit": unit.name}))
	frappe.db.commit()
	print(json.dumps({"status": res.get("status"), "is_public": res.get("is_public")}))


def feature():
	from thinknxg_estate_connector import api
	pub = frappe.db.get_value("Marketplace Publication", {"unit": frappe.db.get_value("Unit", {"unit_no": "E2E-UNIT-1"})})
	res = api.feature(pub, "Featured Listing - 7 Days")
	frappe.db.commit()
	print(json.dumps({"featured_level": res.get("featured_level"), "credits_left": res.get("credits_left")}))


def leads_state():
	links = frappe.get_all("Marketplace Lead Link", fields=["lead_uid", "re_lead", "matched_existing"])
	leads = frappe.get_all("RE Lead", filters={"marketplace_lead_uid": ["is", "set"]},
	                       fields=["name", "full_name", "mobile", "email", "unit_of_interest", "source",
	                               "marketplace_lead_uid"])
	print(json.dumps({"links": links, "re_leads": leads}, default=str))


def pull():
	from thinknxg_estate_connector import leads
	n = leads.pull()
	frappe.db.commit()
	print(json.dumps({"pulled": n}))


def publication_state():
	print(json.dumps(frappe.get_all("Marketplace Publication", fields=["name", "status", "marketplace_listing",
	                                                                   "marketplace_status", "featured_level",
	                                                                   "last_error", "warnings"]), default=str))


def complete_setup():
	"""Run the ERPNext setup wizard once on a fresh test site (creates the company and accounts)."""
	if frappe.db.get_single_value("System Settings", "setup_complete"):
		print(json.dumps({"setup": "already complete"}))
		return
	from frappe.desk.page.setup_wizard.setup_wizard import setup_complete
	setup_complete({"language": "English", "country": "Oman", "timezone": "Asia/Muscat", "currency": "OMR",
	                "company_name": "E2E Estates LLC", "company_abbr": "E2E", "chart_of_accounts": "Standard",
	                "fy_start_date": "2026-01-01", "fy_end_date": "2026-12-31", "full_name": "E2E Admin",
	                "email": "e2e.admin@example.com", "password": "E2e#admin2026", "setup_demo": 0})
	frappe.db.commit()
	print(json.dumps({"setup": "done", "company": frappe.db.get_value("Company", {}, "name")}))
