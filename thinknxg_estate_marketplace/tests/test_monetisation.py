"""Integration tests: plans, orders, coupons, tax, payments (Stripe / Razorpay verification),
subscription lifecycle, featured credits and promotions."""

import hashlib
import hmac
import json
import time
from unittest.mock import patch

import frappe
from frappe.utils import add_days, getdate, nowdate
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from thinknxg_estate_marketplace.services import (
	entitlements, listings, orders, payments, promotions, subscriptions,
)
from thinknxg_estate_marketplace.services.payments import razorpay as rzp
from thinknxg_estate_marketplace.services.payments import stripe as stp
from thinknxg_estate_marketplace.tests.test_marketplace import MarketplaceTestCase
from thinknxg_estate_marketplace.tests.utils import FakeResponse, make_account, make_listing


def gateway(provider, name=None):
	name = name or f"Test {provider}"
	if not frappe.db.exists("Marketplace Payment Gateway", name):
		frappe.get_doc({"doctype": "Marketplace Payment Gateway", "gateway_name": name, "provider": provider,
		                "is_enabled": 1, "is_test_mode": 1, "publishable_key": "pk_test_1",
		                "secret_key": "sk_test_secret", "webhook_secret": "whsec_test"}).insert()
	return name


class TestOrders(MarketplaceTestCase):
	def test_plan_order_tax_and_coupon(self):
		acc, _ = make_account()
		frappe.get_doc({"doctype": "Marketplace Coupon", "coupon_code": "LAUNCH20", "discount_type": "Percentage",
		                "discount_value": 20, "applies_to": "Subscriptions", "is_active": 1,
		                "max_per_account": 1}).insert()
		name = orders.create_order(acc, [{"item_type": "Subscription Plan", "plan": "STARTER",
		                                  "billing_cycle": "Monthly"}], coupon="LAUNCH20")
		order = frappe.get_doc("Marketplace Order", name)
		self.assertEqual(order.subtotal, 19)
		self.assertAlmostEqual(order.discount_amount, 3.8)
		self.assertEqual(order.tax_rate, 5)  # Oman VAT seed
		self.assertAlmostEqual(order.tax_amount, round((19 - 3.8) * 0.05, 2))
		self.assertAlmostEqual(order.grand_total, round(19 - 3.8 + (19 - 3.8) * 0.05, 2))
		self.assertEqual(order.status, "Pending Payment")

	def test_country_price_takes_precedence(self):
		plan = frappe.get_doc("Marketplace Subscription Plan", "PROFESSIONAL")
		plan.append("country_prices", {"country": "Oman", "currency": "OMR", "billing_cycle": "Monthly", "price": 18})
		plan.save()
		acc, _ = make_account()
		order = frappe.get_doc("Marketplace Order", orders.create_order(
			acc, [{"item_type": "Subscription Plan", "plan": "PROFESSIONAL", "billing_cycle": "Monthly"}]))
		self.assertEqual((order.currency, order.subtotal), ("OMR", 18))

	def test_mark_paid_activates_once_and_invoices(self):
		acc, _ = make_account()
		name = orders.create_order(acc, [{"item_type": "Subscription Plan", "plan": "PROFESSIONAL",
		                                  "billing_cycle": "Annual"}])
		orders.mark_paid(name, via="test")
		orders.mark_paid(name, via="test again")
		self.assertEqual(frappe.db.count("Marketplace Subscription", {"account": acc, "plan": "PROFESSIONAL"}), 1)
		self.assertEqual(entitlements.get(acc, use_cache=False).plan, "PROFESSIONAL")
		sub = subscriptions.current(acc)
		self.assertEqual(getdate(sub.current_period_end), getdate(frappe.utils.add_months(nowdate(), 12)))
		self.assertEqual(entitlements.credit_balance(acc), 8)
		order = frappe.get_doc("Marketplace Order", name)
		self.assertTrue(order.invoice)
		self.assertEqual(frappe.db.get_value("Marketplace Invoice", order.invoice, "grand_total"), order.grand_total)
		self.assertEqual(frappe.db.get_value("Marketplace Subscription", {"account": acc, "plan": "FREE"}, "status"),
		                 "Superseded")

	def test_audience_restriction(self):
		acc, _ = make_account("Individual")
		with self.assertRaises(frappe.ValidationError):
			orders.create_order(acc, [{"item_type": "Subscription Plan", "plan": "ERP_CONNECT",
			                           "billing_cycle": "Monthly"}])

	def test_credit_pack_order(self):
		acc, _ = make_account()
		name = orders.create_order(acc, [{"item_type": "Credit Pack", "credit_pack": "20 Featured Credits"}])
		orders.mark_paid(name)
		self.assertEqual(entitlements.credit_balance(acc), 20)


class TestLifecycle(MarketplaceTestCase):
	def test_unpaid_renewal_goes_to_grace_then_free(self):
		acc, _ = make_account(plan="STARTER")
		for _i in range(3):
			make_listing(acc, publish=True)
		sub = subscriptions.current(acc)
		frappe.db.set_value("Marketplace Subscription", sub.name, "current_period_end", add_days(nowdate(), -1))
		subscriptions.run_daily_lifecycle()
		self.assertEqual(frappe.db.get_value("Marketplace Subscription", sub.name, "status"), "Grace")
		renewal = frappe.db.get_value("Marketplace Subscription", sub.name, "last_order")
		self.assertEqual(frappe.db.get_value("Marketplace Order", renewal, "order_type"), "Renewal")
		# grace runs out
		frappe.db.set_value("Marketplace Subscription", sub.name, "grace_until", add_days(nowdate(), -1))
		subscriptions.run_daily_lifecycle()
		self.assertEqual(frappe.db.get_value("Marketplace Subscription", sub.name, "status"), "Expired")
		self.assertEqual(entitlements.get(acc, use_cache=False).plan, "FREE")
		self.assertEqual(entitlements.active_listing_count(acc), 2)

	def test_paying_renewal_extends_period(self):
		acc, _ = make_account(plan="STARTER")
		sub = subscriptions.current(acc)
		end = add_days(nowdate(), -1)
		frappe.db.set_value("Marketplace Subscription", sub.name, "current_period_end", end)
		subscriptions.run_daily_lifecycle()
		order = frappe.db.get_value("Marketplace Subscription", sub.name, "last_order")
		orders.mark_paid(order)
		doc = frappe.get_doc("Marketplace Subscription", sub.name)
		self.assertEqual(doc.status, "Active")
		self.assertEqual(doc.renewal_count, 1)
		self.assertGreater(getdate(doc.current_period_end), getdate(nowdate()))

	def test_cancel_at_period_end(self):
		acc, _ = make_account(plan="STARTER")
		subscriptions.cancel(acc)
		sub = subscriptions.current(acc)
		frappe.db.set_value("Marketplace Subscription", sub.name, "current_period_end", add_days(nowdate(), -1))
		subscriptions.run_daily_lifecycle()
		self.assertEqual(entitlements.get(acc, use_cache=False).plan, "FREE")

	def test_trial_is_granted_once(self):
		acc, _ = make_account()
		subscriptions.activate(acc, "PROFESSIONAL", "Monthly")
		self.assertEqual(subscriptions.current(acc).status, "Trial")
		subscriptions.start_free(acc)
		subscriptions.activate(acc, "PROFESSIONAL", "Monthly", price=49)
		self.assertEqual(subscriptions.current(acc).status, "Active")


class TestCredits(MarketplaceTestCase):
	def test_spend_and_insufficient(self):
		acc, _ = make_account(plan="PROFESSIONAL")
		doc = make_listing(acc, publish=True)
		start = entitlements.credit_balance(acc)
		promotions.buy_with_credits(acc, "Marketplace Property Listing", doc.name, "Spotlight Listing - 7 Days")
		self.assertEqual(entitlements.credit_balance(acc), start - 4)
		frappe.db.sql("DELETE FROM `tabMarketplace Featured Credit Entry` WHERE account = %s", acc)
		with self.assertRaises(entitlements.QuotaExceeded):
			promotions.buy_with_credits(acc, "Marketplace Property Listing", doc.name, "Spotlight Listing - 7 Days")

	def test_unspent_plan_credits_expire_fifo(self):
		acc, _ = make_account()
		entitlements.add_credits(acc, 5, "Plan Grant", expires_on=add_days(nowdate(), -1))
		entitlements.add_credits(acc, 5, "Purchase")
		entitlements.add_credits(acc, -3, "Spend")  # consumes the expiring grant first
		entitlements.expire_credits()
		self.assertEqual(entitlements.credit_balance(acc), 5)
		entitlements.expire_credits()  # idempotent
		self.assertEqual(entitlements.credit_balance(acc), 5)

	def test_cannot_promote_others_or_unpublished(self):
		acc, _ = make_account(plan="PROFESSIONAL")
		other, _ = make_account(plan="PROFESSIONAL")
		mine = make_listing(acc)
		theirs = make_listing(other, publish=True)
		with self.assertRaises(frappe.PermissionError):
			promotions.buy_with_credits(acc, "Marketplace Property Listing", theirs.name, "Featured Listing - 7 Days")
		with self.assertRaises(frappe.ValidationError):
			promotions.buy_with_credits(acc, "Marketplace Property Listing", mine.name, "Featured Listing - 7 Days")

	def test_promotion_expiry_clears_featured_level(self):
		acc, _ = make_account(plan="PROFESSIONAL")
		doc = make_listing(acc, publish=True)
		promo = promotions.buy_with_credits(acc, "Marketplace Property Listing", doc.name, "Featured Listing - 7 Days")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "featured_level"), 1)
		frappe.db.set_value("Marketplace Promotion", promo, "end_on", add_days(nowdate(), -1))
		promotions.activate_and_expire()
		self.assertEqual(frappe.db.get_value("Marketplace Promotion", promo, "status"), "Expired")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "featured_level"), 0)


class TestPaymentProviders(MarketplaceTestCase):
	def test_minor_units(self):
		self.assertEqual(payments.minor_units(12.5, "USD"), 1250)
		self.assertEqual(payments.minor_units(1000, "JPY"), 1000)
		self.assertEqual(payments.minor_units(10.505, "OMR"), 10510)

	def test_stripe_signature(self):
		body = b'{"id":"evt_1"}'
		ts = int(time.time())
		sig = hmac.new(b"whsec_test", f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
		self.assertTrue(stp.verify_signature(body, f"t={ts},v1={sig}", "whsec_test"))
		self.assertFalse(stp.verify_signature(body, f"t={ts},v1={sig}", "other"))
		self.assertFalse(stp.verify_signature(body, f"t={ts - 4000},v1={sig}", "whsec_test"))

	def test_stripe_checkout_and_webhook_fulfil(self):
		acc, _ = make_account()
		gw = gateway("Stripe")
		order = orders.create_order(acc, [{"item_type": "Credit Pack", "credit_pack": "5 Featured Credits"}])
		session_id = "cs_test_" + frappe.generate_hash(length=8)
		with patch("requests.request", lambda *a, **k: FakeResponse(200, {"id": session_id,
		                                                                  "url": "https://checkout.stripe.com/x"})):
			result = payments.start_payment(order, gw, "https://hub.test/checkout/return", "https://hub.test/portal")
		self.assertEqual(result["redirect"], "https://checkout.stripe.com/x")
		event = json.dumps({"id": "evt_" + session_id, "type": "checkout.session.completed",
		                    "data": {"object": {"id": session_id, "payment_status": "paid",
		                                        "payment_intent": "pi_1"}}}).encode()
		ts = int(time.time())
		sig = hmac.new(b"whsec_test", f"{ts}.".encode() + event, hashlib.sha256).hexdigest()
		env = EnvironBuilder(path="/api/method/thinknxg_estate_marketplace.api.webhooks.payment", method="POST",
		                     data=event, headers={"Stripe-Signature": f"t={ts},v1={sig}"}).get_environ()
		frappe.local.request = Request(env)
		frappe.local.response = frappe._dict()
		from thinknxg_estate_marketplace.api import webhooks
		self.assertEqual(webhooks.payment(gateway=gw)["handled"], 1)
		self.assertEqual(webhooks.payment(gateway=gw)["handled"], 0)  # replay ignored
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Marketplace Order", order, "status"), "Paid")
		self.assertEqual(entitlements.credit_balance(acc), 5)

	def test_stripe_webhook_bad_signature(self):
		gw = gateway("Stripe")
		env = EnvironBuilder(path="/", method="POST", data=b"{}", headers={"Stripe-Signature": "t=1,v1=bad"}).get_environ()
		frappe.local.request = Request(env)
		frappe.local.response = frappe._dict()
		from thinknxg_estate_marketplace.api import webhooks
		self.assertEqual(webhooks.payment(gateway=gw), {"ok": False})
		self.assertEqual(frappe.local.response.http_status_code, 401)

	def test_razorpay_confirm_checks_signature(self):
		acc, _ = make_account()
		gw = gateway("Razorpay")
		order = orders.create_order(acc, [{"item_type": "Credit Pack", "credit_pack": "5 Featured Credits"}])
		rp_order = "order_" + frappe.generate_hash(length=8)
		with patch("requests.request", lambda *a, **k: FakeResponse(200, {"id": rp_order})):
			result = payments.start_payment(order, gw, "https://hub.test/r", "https://hub.test/c")
		payment = result["payment"]
		bad = payments.confirm(payment, {"razorpay_payment_id": "pay_1", "razorpay_signature": "forged"})
		self.assertEqual(bad["status"], "Failed")
		frappe.db.set_value("Marketplace Order", order, "status", "Pending Payment")
		frappe.db.set_value("Marketplace Payment", payment, "status", "Initiated")
		good_sig = hmac.new(b"sk_test_secret", f"{rp_order}|pay_2".encode(), hashlib.sha256).hexdigest()
		self.assertTrue(rzp.signature_ok("sk_test_secret", rp_order, "pay_2", good_sig))
		with patch("requests.request", lambda *a, **k: FakeResponse(200, {"order_id": rp_order,
		                                                                  "status": "captured"})):
			ok = payments.confirm(payment, {"razorpay_payment_id": "pay_2", "razorpay_signature": good_sig})
		self.assertEqual(ok["status"], "Succeeded")
		self.assertEqual(frappe.db.get_value("Marketplace Order", order, "status"), "Paid")

	def test_zero_total_order_is_paid_immediately(self):
		acc, _ = make_account()
		frappe.get_doc({"doctype": "Marketplace Coupon", "coupon_code": "FREEPACK", "discount_type": "Percentage",
		                "discount_value": 100, "applies_to": "Everything", "is_active": 1}).insert()
		order = orders.create_order(acc, [{"item_type": "Credit Pack", "credit_pack": "5 Featured Credits"}],
		                            coupon="FREEPACK")
		self.assertEqual(frappe.db.get_value("Marketplace Order", order, "status"), "Paid")
		self.assertEqual(entitlements.credit_balance(acc), 5)

	def test_manual_confirmation_by_finance(self):
		acc, _ = make_account()
		order = orders.create_order(acc, [{"item_type": "Credit Pack", "credit_pack": "5 Featured Credits"}])
		frappe.get_doc("Marketplace Order", order).mp_confirm_manual_payment(reference="BANK-123")
		self.assertEqual(frappe.db.get_value("Marketplace Order", order, "status"), "Paid")
