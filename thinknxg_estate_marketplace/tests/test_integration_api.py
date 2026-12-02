"""Integration tests: thinkNXG Estate ERP publishing API (signed requests), idempotency, quotas,
lead webhooks and the pull API.

The endpoints are called in-process with real werkzeug requests carrying real HMAC signatures."""

import json
import time
import uuid
from unittest.mock import patch

import frappe
from frappe.utils import add_days, nowdate
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from thinknxg_estate_marketplace.api.v1 import erp
from thinknxg_estate_marketplace.services import entitlements, integrations, leads, webhooks_out
from thinknxg_estate_marketplace.tests.test_marketplace import MarketplaceTestCase
from thinknxg_estate_marketplace.tests.utils import FakeResponse, make_account
from thinknxg_estate_marketplace.utils import signing


def call(endpoint, creds, body, nonce=None, secret=None, timestamp=None, key=None):
	data = json.dumps(body).encode()
	path = f"/api/method/thinknxg_estate_marketplace.api.v1.erp.{endpoint}"
	headers = signing.signed_headers(key or creds["api_key"], secret or creds["api_secret"], "POST",
	                                 "https://hub.test" + path, data, nonce=nonce, now=timestamp)
	env = EnvironBuilder(path=path, method="POST", data=data, headers=headers).get_environ()
	frappe.local.request = Request(env)
	frappe.local.request_ip = "203.0.113.10"
	frappe.local.response = frappe._dict()
	returned = getattr(erp, endpoint)()
	status = frappe.local.response.get("http_status_code", 200)
	out = {k: v for k, v in frappe.local.response.items() if k in ("error", "api_version", "replayed")}
	if returned is not None:
		out["message"] = returned
	frappe.set_user("Administrator")
	return status, out


def payload(name="UNIT-T1", **overrides):
	tag = frappe.flags.mp_test_tag or ""
	base = {
		"source": {"doctype": "Unit", "name": name},
		"transaction_type": "Rent", "category": "apartment", "title": f"Two bedroom apartment in Al Khuwair ({name} {tag})",
		"description": "<p>Freshly painted two bedroom apartment with covered parking and a gym.</p>",
		"price": 480, "currency": "OMR", "price_period": "Per Month",
		"location": {"country": "Oman", "city": "Muscat", "area": "Al Khuwair"},
		"bedrooms": 2, "bathrooms": 2, "built_up_area": 130, "area_unit": "sqm", "furnishing": "Semi Furnished",
		"amenities": ["Gym", "Covered Parking", "Unknown Thing"],
		"images": [{"url": "https://erp.example.com/files/unit-t1-a.jpg", "is_cover": 1}],
		"agent": {"email": "erp.agent@example.com", "full_name": "ERP Agent", "phone": "+96890011223"},
		"available": True, "publish": True,
	}
	base.update(overrides)
	return base


class ERPCase(MarketplaceTestCase):
	def setUp(self):
		super().setUp()
		frappe.flags.mp_test_tag = frappe.generate_hash(length=6)
		self.account, self.user = make_account("ERP Customer", plan="ERP_CONNECT", prefix="erp")
		frappe.db.set_value("Marketplace Account", self.account, "is_trusted", 1)
		self.creds = integrations.create_installation(self.account, "Test ERP", "https://erp.example.com")
		status, out = call("handshake", self.creds, {"webhook_url": "https://erp.example.com/api/method/"
		                                                            "thinknxg_estate.marketplace.api.receive"})
		self.assertEqual(status, 200, out)
		self.inst = frappe.get_doc("Marketplace ERP Installation", self.creds["installation"])


class TestERPAuth(ERPCase):
	def test_handshake_activates_and_reports_entitlements(self):
		self.assertEqual(self.inst.status, "Active")
		self.assertEqual(self.inst.health, "Unknown")
		status, out = call("handshake", self.creds, {})
		ent = out["message"]["entitlements"]
		self.assertEqual(ent["plan"], "ERP_CONNECT")
		self.assertTrue(ent["erp_integration"])
		self.assertTrue(any(c["slug"] == "apartment" for c in out["message"]["categories"]))

	def test_bad_signature_and_stale_timestamp_rejected(self):
		status, out = call("handshake", self.creds, {}, secret="wrong-secret")
		self.assertEqual(status, 401)
		self.assertEqual(out["error"]["code"], "unauthorized")
		status, _out = call("handshake", self.creds, {}, timestamp=time.time() - 3600)
		self.assertEqual(status, 401)
		status, _out = call("handshake", self.creds, {}, key="mpk_doesnotexist")
		self.assertEqual(status, 401)

	def test_free_plan_cannot_connect_or_publish(self):
		acc, _ = make_account("ERP Customer", prefix="erpfree")
		with self.assertRaises(entitlements.FeatureNotIncluded):
			integrations.create_installation(acc, "Free ERP", "https://free.example.com")

	def test_revoked_installation_refused(self):
		integrations.set_status(self.inst.name, "Revoked")
		status, out = call("handshake", self.creds, {})
		self.assertEqual(status, 403)

	def test_secrets_are_encrypted_and_not_listed(self):
		raw = frappe.db.get_value("Marketplace ERP Installation", self.inst.name, "api_secret")
		self.assertNotEqual(raw, self.creds["api_secret"])
		overview = integrations.installation_overview(self.account)[0]
		self.assertNotIn("api_secret", overview)
		self.assertTrue(overview["api_key"].endswith("…"))


class TestERPPublishing(ERPCase):
	def test_upsert_is_idempotent_and_updates_in_place(self):
		status, out = call("upsert_listing", self.creds, payload())
		self.assertEqual(status, 200, out)
		res = out["message"]
		self.assertTrue(res["created"])
		self.assertEqual(res["status"], "Published")
		self.assertIn("Unknown amenity 'Unknown Thing' ignored", res["warnings"])
		listing = frappe.get_doc("Marketplace Property Listing", res["listing"])
		self.assertEqual(listing.erp_installation, self.inst.name)
		self.assertEqual(listing.source_key, f"{self.inst.installation_id}:Unit:UNIT-T1")
		self.assertEqual(listing.images[0].source_url, "https://erp.example.com/files/unit-t1-a.jpg")
		self.assertTrue(frappe.db.exists("Marketplace Agent", {"account": self.account,
		                                                       "email": "erp.agent@example.com"}))
		# identical payload: nothing changes
		_s, out2 = call("upsert_listing", self.creds, payload())
		self.assertFalse(out2["message"]["changed"])
		# price change: same listing, updated
		_s, out3 = call("upsert_listing", self.creds, payload(price=500))
		self.assertEqual(out3["message"]["listing"], res["listing"])
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", res["listing"], "price"), 500)
		self.assertEqual(frappe.db.count("Marketplace Property Listing", {"erp_installation": self.inst.name}), 1)

	def test_unavailable_property_comes_off_the_website(self):
		_s, out = call("upsert_listing", self.creds, payload("UNIT-T2"))
		name = out["message"]["listing"]
		_s, out = call("upsert_listing", self.creds, payload("UNIT-T2", available=False, off_market_reason="Rented"))
		doc = frappe.get_doc("Marketplace Property Listing", name)
		self.assertEqual(doc.status, "Archived")
		self.assertEqual(doc.off_market_reason, "Rented")
		self.assertFalse(doc.is_public)

	def test_unpublish_endpoint_and_missing_source(self):
		call("upsert_listing", self.creds, payload("UNIT-T3"))
		status, out = call("unpublish", self.creds, {"source": {"doctype": "Unit", "name": "UNIT-T3"},
		                                             "reason": "Withdrawn"})
		self.assertEqual(out["message"]["status"], "Unpublished")
		status, out = call("unpublish", self.creds, {"source": {"doctype": "Unit", "name": "NOPE"}})
		self.assertEqual(status, 404)

	def test_invalid_payload_returns_422(self):
		status, out = call("upsert_listing", self.creds, payload("UNIT-T4", category="spaceship"))
		self.assertEqual(status, 422)
		self.assertIn("Unknown category", out["error"]["message"])
		status, out = call("upsert_listing", self.creds, {"source": {"doctype": "Unit"}})
		self.assertEqual(status, 422)

	def test_nonce_replay_returns_first_response(self):
		nonce = str(uuid.uuid4())
		_s, first = call("upsert_listing", self.creds, payload("UNIT-T5"), nonce=nonce)
		status, again = call("upsert_listing", self.creds, payload("UNIT-T5", price=999), nonce=nonce)
		self.assertEqual(status, 200)
		self.assertTrue(again.get("replayed"))
		self.assertEqual(again["message"]["listing"], first["message"]["listing"])
		self.assertNotEqual(frappe.db.get_value("Marketplace Property Listing", first["message"]["listing"], "price"),
		                    999)

	def test_quota_exceeded_returns_402_and_keeps_draft(self):
		frappe.db.set_value("Marketplace Account", self.account, "override_max_listings", 1)
		entitlements.clear_cache(self.account)
		call("upsert_listing", self.creds, payload("UNIT-Q1"))
		status, out = call("upsert_listing", self.creds, payload("UNIT-Q2", title="Second property over the quota"))
		self.assertEqual(status, 402)
		self.assertEqual(out["message"]["error_code"], "quota_exceeded")
		self.assertEqual(out["message"]["status"], "Draft")

	def test_bulk_upsert_needs_plan_feature_and_isolates_failures(self):
		items = [payload("UNIT-B1"), payload("UNIT-B2", category="spaceship"), payload("UNIT-B3")]
		status, out = call("bulk_upsert", self.creds, {"items": items})
		self.assertEqual(status, 200, out)
		self.assertEqual(out["message"]["ok"], 2)
		self.assertEqual(out["message"]["failed"], 1)

	def test_feature_with_credits(self):
		_s, out = call("upsert_listing", self.creds, payload("UNIT-F1"))
		credits = entitlements.credit_balance(self.account)
		self.assertGreaterEqual(credits, 10)  # ERP Connect grants 10 a month
		status, out = call("feature_listing", self.creds, {"source": {"doctype": "Unit", "name": "UNIT-F1"},
		                                                   "package": "Featured Listing - 7 Days"})
		self.assertEqual(status, 200, out)
		self.assertEqual(out["message"]["featured_level"], 1)
		self.assertEqual(out["message"]["credits_left"], credits - 1)

	def test_status_endpoint(self):
		call("upsert_listing", self.creds, payload("UNIT-S1"))
		_s, out = call("listing_status", self.creds, {"sources": [{"doctype": "Unit", "name": "UNIT-S1"}]})
		self.assertEqual(len(out["message"]["listings"]), 1)
		self.assertEqual(out["message"]["listings"][0]["status"], "Published")

	def test_sync_log_and_usage_recorded(self):
		call("upsert_listing", self.creds, payload("UNIT-L1"))
		self.assertTrue(frappe.db.exists("Marketplace Sync Log", {"installation": self.inst.name,
		                                                          "operation": "Upsert", "status": "Success"}))
		self.assertGreaterEqual(frappe.db.get_value("Marketplace API Usage", {"installation": self.inst.name,
		                                                                      "usage_date": nowdate()}, "requests"), 2)

	def test_cannot_touch_another_installations_listing(self):
		other_acc, _ = make_account("ERP Customer", plan="ERP_CONNECT", prefix="erp2")
		other = integrations.create_installation(other_acc, "Other ERP", "https://other.example.com")
		call("handshake", other, {})
		_s, mine = call("upsert_listing", self.creds, payload("UNIT-X1"))
		_s, theirs = call("upsert_listing", other, payload("UNIT-X1"))
		self.assertNotEqual(mine["message"]["listing"], theirs["message"]["listing"])
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", theirs["message"]["listing"], "account"),
		                 other_acc)


class TestLeadDelivery(ERPCase):
	def _lead(self, source="UNIT-W1"):
		_s, out = call("upsert_listing", self.creds, payload(source))
		return leads.create(listing=out["message"]["listing"], full_name="Omar Buyer", email="omar@example.com",
		                    phone="+96891234567", message="Is it available next month?", consent=1)

	def test_webhook_is_signed_and_marks_lead_synced(self):
		lead = self._lead()
		self.assertEqual(lead.erp_sync_status, "Pending")
		delivery = frappe.get_doc("Marketplace Webhook Delivery", {"reference_name": lead.name})
		captured = {}

		def fake_post(url, data=None, headers=None, timeout=None):
			captured.update(url=url, data=data, headers=headers)
			return FakeResponse(200, {"message": {"erp_lead": "RELD-2026-00001"}})

		with patch("requests.post", fake_post):
			self.assertEqual(webhooks_out.deliver(delivery.name), "Delivered")
		path = "/api/method/thinknxg_estate.marketplace.api.receive"
		self.assertTrue(signing.verify(self.creds["webhook_secret"], captured["headers"]["X-TNXG-Signature"], "POST",
		                               path, captured["headers"]["X-TNXG-Timestamp"], captured["headers"]["X-TNXG-Nonce"],
		                               captured["data"]))
		body = json.loads(captured["data"])
		self.assertEqual(body["lead_uid"], lead.lead_uid)
		self.assertEqual(body["listing"]["source_name"], "UNIT-W1")
		lead.reload()
		self.assertEqual(lead.erp_sync_status, "Synced")
		self.assertEqual(lead.erp_reference, "RELD-2026-00001")

	def test_failed_delivery_backs_off_then_dies(self):
		lead = self._lead("UNIT-W2")
		delivery = frappe.get_value("Marketplace Webhook Delivery", {"reference_name": lead.name})
		frappe.db.set_single_value("Marketplace Settings", "webhook_max_attempts", 2)
		with patch("requests.post", lambda *a, **k: FakeResponse(500, {"error": "down"})):
			self.assertEqual(webhooks_out.deliver(delivery), "Failed")
			frappe.db.set_value("Marketplace Webhook Delivery", delivery, "next_attempt_on", add_days(nowdate(), -1))
			webhooks_out.deliver(delivery)
		doc = frappe.get_doc("Marketplace Webhook Delivery", delivery)
		self.assertEqual(doc.status, "Dead")
		self.assertEqual(frappe.db.get_value("Marketplace Lead", lead.name, "erp_sync_status"), "Failed")
		self.assertEqual(frappe.db.get_value("Marketplace ERP Installation", self.inst.name, "health"), "Degraded")
		frappe.db.set_single_value("Marketplace Settings", "webhook_max_attempts", 8)

	def test_pull_and_ack(self):
		lead = self._lead("UNIT-P1")
		_s, out = call("pull_leads", self.creds, {"limit": 50})
		uids = [l["lead_uid"] for l in out["message"]["leads"]]
		self.assertIn(lead.lead_uid, uids)
		_s, out = call("ack_leads", self.creds, {"acks": [{"lead_uid": lead.lead_uid, "erp_lead": "RELD-X"}]})
		self.assertEqual(out["message"]["acknowledged"], 1)
		_s, out = call("pull_leads", self.creds, {})
		self.assertNotIn(lead.lead_uid, [l["lead_uid"] for l in out["message"]["leads"]])


class TestRepublication(ERPCase):
	"""A property that was Rented or Sold and is then offered again gets its own, new listing."""

	def _publish(self, name, **kw):
		_s, out = call("upsert_listing", self.creds, payload(name, **kw))
		return out["message"]

	def _off_market(self, name, reason, **kw):
		return self._publish(name, available=False, off_market_reason=reason, **kw)

	def test_rented_then_new_rental_creates_new_published_listing(self):
		first = self._publish("UNIT-R1")
		old = first["listing"]
		self.assertEqual(first["status"], "Published")
		# an enquiry and some views on the first rental
		lead = leads.create(listing=old, full_name="Omar Buyer", email="omar@example.com", phone="+96891234567",
		                    message="Is it available?", consent=1)
		frappe.db.set_value("Marketplace Property Listing", old, "view_count", 17)
		self.assertEqual(self._off_market("UNIT-R1", "Rented")["status"], "Archived")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", old, "status"), "Archived")

		again = self._publish("UNIT-R1", price=520)
		self.assertTrue(again["created"], again)
		self.assertNotEqual(again["listing"], old)
		self.assertEqual(again["status"], "Published")
		self.assertTrue(again["is_public"])
		# the first rental is intact: archived, same price, its views and its lead
		o = frappe.db.get_value("Marketplace Property Listing", old,
		                        ["status", "price", "view_count", "off_market_reason", "is_public"], as_dict=True)
		self.assertEqual((o.status, o.price, o.view_count, o.off_market_reason, o.is_public), ("Archived", 480, 17,
		                                                                                      "Rented", 0))
		self.assertEqual(frappe.db.get_value("Marketplace Lead", lead.name, "listing"), old)
		self.assertEqual(frappe.db.count("Marketplace Property Listing", {"erp_installation": self.inst.name}), 2)
		# the current listing owns the source key; the old one keeps a distinct archived key
		key = f"{self.inst.installation_id}:Unit:UNIT-R1"
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", {"source_key": key}), again["listing"])
		self.assertNotEqual(frappe.db.get_value("Marketplace Property Listing", old, "source_key"), key)

	def test_sold_then_new_sale_creates_new_published_listing(self):
		first = self._publish("UNIT-R2", transaction_type="Sale", price=250000, price_period=None)
		self.assertEqual(self._off_market("UNIT-R2", "Sold", transaction_type="Sale", price=250000,
		                                  price_period=None)["status"], "Archived")
		again = self._publish("UNIT-R2", transaction_type="Sale", price=265000, price_period=None)
		self.assertTrue(again["created"])
		self.assertNotEqual(again["listing"], first["listing"])
		self.assertEqual(again["status"], "Published")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", first["listing"], "status"), "Archived")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", first["listing"], "price"), 250000)

	def test_repeated_publish_does_not_duplicate(self):
		self._publish("UNIT-R3")
		self._off_market("UNIT-R3", "Rented")
		a = self._publish("UNIT-R3", price=530)
		b = self._publish("UNIT-R3", price=530)          # same content again
		c = self._publish("UNIT-R3", price=530)
		self.assertEqual({a["listing"], b["listing"], c["listing"]}, {a["listing"]})
		self.assertFalse(b["changed"])
		self.assertEqual(frappe.db.count("Marketplace Property Listing", {"erp_installation": self.inst.name}), 2)

	def test_second_cycle_archives_again_and_history_stays(self):
		l1 = self._publish("UNIT-R4")["listing"]
		self._off_market("UNIT-R4", "Rented")
		l2 = self._publish("UNIT-R4", price=500)["listing"]
		self._off_market("UNIT-R4", "Rented")
		l3 = self._publish("UNIT-R4", price=510)["listing"]
		self.assertEqual(len({l1, l2, l3}), 3)
		self.assertEqual([frappe.db.get_value("Marketplace Property Listing", n, "status") for n in (l1, l2, l3)],
		                 ["Archived", "Archived", "Published"])
		self.assertEqual(len({frappe.db.get_value("Marketplace Property Listing", n, "source_key")
		                      for n in (l1, l2, l3)}), 3)

	def test_unavailable_property_does_not_create_a_listing_when_archived(self):
		self._publish("UNIT-R5")
		self._off_market("UNIT-R5", "Sold")
		out = self._off_market("UNIT-R5", "Sold")        # still unavailable: nothing new
		self.assertFalse(out.get("created"))
		self.assertEqual(frappe.db.count("Marketplace Property Listing", {"erp_installation": self.inst.name}), 1)

	def test_status_endpoint_lists_every_cycle_with_the_current_one_marked(self):
		l1 = self._publish("UNIT-R6")["listing"]
		self._off_market("UNIT-R6", "Rented")
		l2 = self._publish("UNIT-R6", price=505)["listing"]
		_s, out = call("listing_status", self.creds, {"sources": [{"doctype": "Unit", "name": "UNIT-R6"}]})
		rows = {r["name"]: r for r in out["message"]["listings"]}
		self.assertEqual(set(rows), {l1, l2})
		self.assertEqual(rows[l2]["is_current"], 1)
		self.assertEqual(rows[l1]["is_current"], 0)
		self.assertEqual((rows[l1]["status"], rows[l2]["status"]), ("Archived", "Published"))

	def test_identical_content_after_explicit_rented_unpublish_still_gets_a_new_listing(self):
		first = self._publish("UNIT-R7")
		status, out = call("unpublish", self.creds, {"source": {"doctype": "Unit", "name": "UNIT-R7"}, "reason": "Rented"})
		self.assertEqual(out["message"]["status"], "Archived")
		again = self._publish("UNIT-R7")      # byte-identical payload to the first publication
		self.assertTrue(again["created"])
		self.assertNotEqual(again["listing"], first["listing"])
		self.assertEqual(again["status"], "Published")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", again["listing"], "previous_listing"),
		                 first["listing"])
