"""Hub-side steps of the cross-site end-to-end test (scripts/e2e/run.sh). Not a unit test module."""

import json

import frappe

STATE = "/tmp/mp_e2e_state.json"


def _state():
	try:
		return json.load(open(STATE))
	except FileNotFoundError:
		return {}


def _save(data):
	s = _state()
	s.update(data)
	json.dump(s, open(STATE, "w"), indent=1, default=str)


def setup(site_url="http://erp.test:8000"):
	from thinknxg_estate_marketplace.services import integrations
	account = frappe.db.get_value("Marketplace Account", {"account_name": "Muscat Property Management Co."})
	for name in frappe.get_all("Marketplace ERP Installation", filters={"account": account}, pluck="name"):
		integrations.set_status(name, "Revoked")  # also takes their listings off the website
	creds = integrations.create_installation(account, "E2E ERP", site_url)
	frappe.db.set_value("Marketplace Account", account, "is_trusted", 1)
	frappe.db.commit()
	_save({"creds": creds, "account": account})
	print(json.dumps({"installation": creds["installation"]}))


def listing_state():
	inst = _state()["creds"]["installation"]
	rows = frappe.get_all("Marketplace Property Listing", filters={"erp_installation": inst},
	                      fields=["name", "status", "is_public", "price", "currency", "source_key", "off_market_reason",
	                              "featured_level", "title", "route", "previous_listing"], order_by="creation asc")
	images = frappe.get_all("Marketplace Listing Image", filters={"parent": ["in", [r.name for r in rows] or ["-"]]},
	                        fields=["image", "source_url", "processing_status", "thumbnail"])
	print(json.dumps({"listings": rows, "images": images}, default=str))



def process_media():
	from thinknxg_estate_marketplace.services import media
	media.process_pending_images()
	frappe.db.commit()


def approve(listing):
	"""Moderator approves the listing (when the hub's moderation queue holds it)."""
	from thinknxg_estate_marketplace.services import listings
	doc = frappe.get_doc("Marketplace Property Listing", listing)
	if doc.status == "Pending Review":
		listings.approve(doc, "Administrator")
	frappe.db.commit()
	print(json.dumps({"status": doc.status, "suspicion": doc.suspicion_reasons}))


def approve_all():
	"""Approve every listing of the installation that waits in the moderation queue."""
	from thinknxg_estate_marketplace.services import listings
	inst = _state()["creds"]["installation"]
	done = []
	for name in frappe.get_all("Marketplace Property Listing", {"erp_installation": inst, "status": "Pending Review"},
	                           pluck="name"):
		listings.approve(frappe.get_doc("Marketplace Property Listing", name), "Administrator")
		done.append(name)
	frappe.db.commit()
	print(json.dumps({"approved": done}))


def enquire(listing):
	from thinknxg_estate_marketplace.services import leads
	lead = leads.create(listing=listing, full_name="Huda Al Kindi", email="huda.e2e@example.com",
	                    phone="+968 9912-3456", message="Can I view this on Saturday?", consent=1,
	                    lead_type="Viewing Request", preferred_date=frappe.utils.add_days(frappe.utils.nowdate(), 3))
	frappe.db.commit()
	_save({"lead": lead.name, "lead_uid": lead.lead_uid})
	print(json.dumps({"lead": lead.name, "erp_sync_status": lead.erp_sync_status}))


def deliver():
	from thinknxg_estate_marketplace.services import webhooks_out
	frappe.db.set_value("Marketplace Webhook Delivery", {"status": ["in", ("Pending", "Failed")]}, "next_attempt_on",
	                    frappe.utils.now_datetime())
	n = webhooks_out.process_due_deliveries()
	frappe.db.commit()
	print(json.dumps({"processed": n}))


def lead_state(lead=None):
	lead = lead or _state()["lead"]
	row = frappe.db.get_value("Marketplace Lead", lead, ["name", "erp_sync_status", "erp_reference"], as_dict=True)
	deliveries = frappe.get_all("Marketplace Webhook Delivery", filters={"reference_name": lead},
	                            fields=["status", "attempts", "last_response_code", "last_error"])
	print(json.dumps({"lead": row, "deliveries": deliveries}, default=str))


def redeliver():
	"""Force a second delivery of the same lead (simulates a retry after a timeout)."""
	from thinknxg_estate_marketplace.services import webhooks_out
	name = frappe.db.get_value("Marketplace Webhook Delivery", {"reference_name": _state()["lead"]})
	frappe.db.set_value("Marketplace Webhook Delivery", name, "status", "Pending")
	print(json.dumps({"result": webhooks_out.deliver(name)}))
	frappe.db.commit()


def set_delivery(mode):
	frappe.db.set_value("Marketplace ERP Installation", _state()["creds"]["installation"], "lead_delivery", mode)
	frappe.db.commit()


def sync_logs():
	rows = frappe.get_all("Marketplace Sync Log", filters={"installation": _state()["creds"]["installation"]},
	                      fields=["operation", "status", "http_status"], order_by="creation asc")
	print(json.dumps(rows))
