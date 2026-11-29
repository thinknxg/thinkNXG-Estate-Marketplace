"""Connector intake tests: webhook signature checks, idempotent lead intake and duplicate-contact matching.

    bench --site <erp-site> run-tests --app thinknxg_estate_connector
"""

import json
import time
import uuid

import frappe
from frappe.tests import IntegrationTestCase
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from thinknxg_estate_connector import api, leads, signing

PATH = "/api/method/thinknxg_estate_connector.api.receive"


class TestConnectorIntake(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		s = frappe.get_single("Marketplace Connector Settings")
		self._saved = (s.enabled, s.installation_id)
		self.secret = "test-webhook-secret-" + uuid.uuid4().hex
		self.installation = "TEST-INST-" + uuid.uuid4().hex[:6]
		frappe.db.set_single_value("Marketplace Connector Settings", {"enabled": 1, "installation_id": self.installation})
		from frappe.utils.password import set_encrypted_password

		set_encrypted_password("Marketplace Connector Settings", "Marketplace Connector Settings", self.secret,
		                       "webhook_secret")

	def tearDown(self):
		frappe.local.request = None
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def deliver(self, payload, secret=None, nonce=None, key=None, ts=None):
		body = json.dumps(payload).encode()
		ts = ts or int(time.time())
		nonce = nonce or uuid.uuid4().hex
		sig = signing.sign(secret or self.secret, "POST", PATH, ts, nonce, body)
		env = EnvironBuilder(method="POST", path=PATH, data=body, headers={
			"Content-Type": "application/json", "X-TNXG-Key": key or self.installation,
			"X-TNXG-Timestamp": str(ts), "X-TNXG-Nonce": nonce, "X-TNXG-Signature": sig}).get_environ()
		frappe.local.request = Request(env)
		frappe.local.response = frappe._dict()
		result = api.receive()
		return frappe.local.response.get("http_status_code", 200), result

	def lead_payload(self, uid=None, phone=None, email=None):
		return {"event": "lead.created", "lead_uid": uid or uuid.uuid4().hex, "lead_type": "Enquiry",
		        "message": "Is it still available?",
		        "contact": {"full_name": "Test Visitor", "phone": phone or "+9689" + str(uuid.uuid4().int)[:7],
		                    "email": email or f"{uuid.uuid4().hex[:8]}@example.com"},
		        "listing": {"title": "Test listing", "url": "https://market.example/listing/test"}}

	def test_bad_signature_is_refused(self):
		status, result = self.deliver(self.lead_payload(), secret="wrong")
		self.assertEqual(status, 401)
		self.assertFalse(result["ok"])

	def test_wrong_installation_is_refused(self):
		status, _ = self.deliver(self.lead_payload(), key="SOMEONE-ELSE")
		self.assertEqual(status, 401)

	def test_stale_timestamp_is_refused(self):
		status, _ = self.deliver(self.lead_payload(), ts=int(time.time()) - 3600)
		self.assertEqual(status, 401)

	def test_lead_created_once(self):
		payload = self.lead_payload()
		status, first = self.deliver(payload)
		self.assertEqual(status, 200)
		self.assertFalse(first["duplicate"])
		self.assertTrue(frappe.db.exists("RE Lead", first["erp_lead"]))
		# same lead, new delivery (new nonce): the Lead Link makes it idempotent
		_, second = self.deliver(payload)
		self.assertTrue(second["duplicate"])
		self.assertEqual(second["erp_lead"], first["erp_lead"])
		self.assertEqual(frappe.db.count("RE Lead", {"marketplace_lead_uid": payload["lead_uid"]}), 1)

	def test_replayed_nonce_returns_first_response(self):
		payload = self.lead_payload()
		nonce = uuid.uuid4().hex
		_, first = self.deliver(payload, nonce=nonce)
		_, again = self.deliver(payload, nonce=nonce)
		self.assertEqual(again, json.loads(json.dumps(first, default=str)))

	def test_existing_contact_is_matched(self):
		phone = "+9689" + str(uuid.uuid4().int)[:7]
		first = leads.intake(self.lead_payload(phone=phone))
		second = leads.intake(self.lead_payload(phone=phone))
		self.assertFalse(first["matched_existing"])
		self.assertTrue(second["matched_existing"])
		self.assertEqual(second["erp_lead"], first["erp_lead"])

	def test_lead_without_contact_is_rejected(self):
		payload = self.lead_payload()
		payload["contact"] = {"full_name": "No contact", "phone": "12", "email": ""}
		self.assertRaises(frappe.ValidationError, leads.intake, payload)
