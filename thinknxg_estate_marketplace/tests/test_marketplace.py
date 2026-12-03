"""Integration tests: accounts, entitlements, listings, moderation, search, isolation, leads.

bench --site TEST_SITE run-tests --app thinknxg_estate_marketplace
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from thinknxg_estate_marketplace.services import (
	accounts, entitlements, listings, quality, search, subscriptions, verification,
)
from thinknxg_estate_marketplace.tests.utils import location, make_account, make_listing


class MarketplaceTestCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.flags.mp_test_media_async = False
		accounts.clear_membership_cache()
		entitlements.clear_cache()

	def tearDown(self):
		frappe.set_user("Administrator")


class TestInstall(MarketplaceTestCase):
	def test_seed_data(self):
		self.assertTrue(frappe.db.exists("Marketplace Subscription Plan", "FREE"))
		self.assertEqual(frappe.db.get_single_value("Marketplace Settings", "free_plan"), "FREE")
		self.assertGreaterEqual(frappe.db.count("Marketplace Property Category"), 20)
		self.assertTrue(location("oman/muscat"))
		self.assertTrue(frappe.db.exists("Email Template", "Marketplace: New Enquiry"))
		self.assertTrue(frappe.db.exists("Workspace", "Estate Marketplace"))
		for role in ("Marketplace Manager", "Marketplace Moderator", "Marketplace Finance", "Marketplace Member"):
			self.assertTrue(frappe.db.exists("Role", role))

	def test_location_paths_skip_states(self):
		self.assertEqual(frappe.db.get_value("Marketplace Location", location("oman/muscat/qurum"), "display_path"),
		                 "Qurum, Muscat, Oman")


class TestAccounts(MarketplaceTestCase):
	def test_new_account_starts_on_free_plan(self):
		acc, user = make_account()
		ent = entitlements.get(acc)
		self.assertEqual(ent.plan, "FREE")
		self.assertEqual(ent.max_active_listings, 2)
		self.assertIn("Marketplace Member", frappe.get_roles(user))
		self.assertTrue(frappe.db.get_value("Marketplace Account", acc, "current_subscription"))
		# individuals get an agent profile so their listings have a contact person
		self.assertTrue(frappe.db.exists("Marketplace Agent", {"account": acc, "user": user}))

	def test_require_member_rejects_other_accounts(self):
		acc_a, _user_a = make_account(prefix="iso-a")
		_acc_b, user_b = make_account(prefix="iso-b")
		frappe.set_user(user_b)
		accounts.clear_membership_cache()
		with self.assertRaises(frappe.PermissionError):
			accounts.require_member(acc_a)

	def test_admin_override_and_block(self):
		acc, _user = make_account()
		frappe.db.set_value("Marketplace Account", acc, {"override_max_listings": 7})
		entitlements.clear_cache(acc)
		self.assertEqual(entitlements.get(acc).max_active_listings, 7)
		frappe.db.set_value("Marketplace Account", acc, {"publishing_permission": "Blocked"})
		entitlements.clear_cache(acc)
		with self.assertRaises(frappe.PermissionError):
			entitlements.assert_can_publish(acc)


class TestListings(MarketplaceTestCase):
	def test_normalisation_and_route(self):
		acc, _ = make_account()
		doc = make_listing(acc, price=600, currency="OMR", built_up_area=1000, area_unit="sqft")
		self.assertAlmostEqual(doc.area_sqm, 92.9, places=1)
		self.assertEqual(doc.country, "Oman")
		self.assertEqual(doc.city_name, "Muscat")
		self.assertEqual(doc.area_name, "Al Khuwair")
		rate = listings.exchange_rate("OMR")
		self.assertAlmostEqual(doc.price_base, round(600 * rate, 2))
		self.assertAlmostEqual(doc.annual_price_base, round(600 * rate * 12, 2), places=1)
		self.assertIn("for-rent", doc.route)
		self.assertEqual(doc.status, "Draft")
		self.assertFalse(doc.is_public)

	def test_status_cannot_be_edited_directly(self):
		acc, _ = make_account()
		doc = make_listing(acc)
		doc.status = "Published"
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_moderation_flow(self):
		acc, _ = make_account()
		doc = make_listing(acc)
		listings.submit(doc)
		self.assertEqual(doc.status, "Pending Review")
		self.assertFalse(doc.is_public)
		listings.reject(doc, "Administrator", "Photos are blurry")
		self.assertEqual(doc.status, "Rejected")
		listings.submit(doc)
		listings.approve(doc, "Administrator")
		doc.reload()
		self.assertEqual(doc.status, "Published")
		self.assertTrue(doc.is_public)
		self.assertEqual(str(doc.expires_on), add_days(nowdate(), 30))  # free plan duration

	def test_trusted_accounts_skip_moderation(self):
		acc, _ = make_account()
		frappe.db.set_value("Marketplace Account", acc, "is_trusted", 1)
		doc = make_listing(acc)
		listings.submit(doc)
		self.assertEqual(doc.status, "Published")

	def test_free_plan_quota_enforced(self):
		acc, _ = make_account()
		make_listing(acc, publish=True)
		make_listing(acc, publish=True)
		third = make_listing(acc)
		with self.assertRaises(entitlements.QuotaExceeded):
			listings.submit(third)
		self.assertEqual(entitlements.listing_quota(acc)["remaining"], 0)

	def test_expiry_and_renewal(self):
		acc, _ = make_account()
		doc = make_listing(acc, publish=True)
		frappe.db.set_value("Marketplace Property Listing", doc.name, "expires_on", add_days(nowdate(), -1))
		self.assertGreaterEqual(listings.expire_listings(), 1)
		doc.reload()
		self.assertEqual(doc.status, "Expired")
		self.assertFalse(doc.is_public)
		frappe.db.set_value("Marketplace Account", acc, "is_trusted", 1)
		frappe.db.set_single_value("Marketplace Settings", "listing_renewal_fee", 0)
		frappe.clear_document_cache("Marketplace Settings", "Marketplace Settings")
		listings.renew(doc)
		self.assertEqual(doc.status, "Published")
		self.assertEqual(str(doc.expires_on), add_days(nowdate(), 30))

	def test_suspending_account_hides_listings(self):
		acc, _ = make_account()
		doc = make_listing(acc, publish=True)
		frappe.get_doc("Marketplace Account", acc).mp_set_status("Suspended")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "is_public"), 0)
		frappe.get_doc("Marketplace Account", acc).mp_set_status("Active")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "is_public"), 1)

	def test_downgrade_unpublishes_over_quota(self):
		acc, _ = make_account(plan="STARTER")
		for _i in range(4):
			make_listing(acc, publish=True)
		self.assertEqual(entitlements.active_listing_count(acc), 4)
		subscriptions.start_free(acc)
		listings.enforce_quota(acc)
		self.assertEqual(entitlements.active_listing_count(acc), 2)
		self.assertEqual(frappe.db.count("Marketplace Property Listing",
		                                 {"account": acc, "off_market_reason": "Quota Exceeded"}), 2)


class TestSearch(MarketplaceTestCase):
	def test_filters_location_subtree_price_and_privacy(self):
		acc, _ = make_account(plan="PROFESSIONAL")
		a = make_listing(acc, title="Sea view apartment in Qurum test", path="oman/muscat/qurum", price=700,
		                 bedrooms=3, publish=True)
		b = make_listing(acc, title="Garden villa in Al Mouj for sale", category="Villa", transaction_type="Sale",
		                 path="oman/muscat/al-mouj", price=250000, bedrooms=4, publish=True)
		draft = make_listing(acc, title="Hidden draft apartment in Qurum", path="oman/muscat/qurum")
		r = search.backend().search({"location": "oman/muscat", "purpose": "rent"})
		names = [x.name for x in r["rows"]]
		self.assertIn(a.name, names)
		self.assertNotIn(b.name, names)  # sale
		self.assertNotIn(draft.name, names)  # never public
		r = search.backend().search({"location": "oman/muscat/qurum", "bedrooms": "3+"})
		self.assertIn(a.name, [x.name for x in r["rows"]])
		# price filter given in USD matches an OMR-priced listing
		usd = 700 * listings.exchange_rate("OMR")
		r = search.backend().search({"location": "oman/muscat/qurum", "min_price": usd - 5, "max_price": usd + 5})
		self.assertIn(a.name, [x.name for x in r["rows"]])
		r = search.backend().search({"location": "oman/muscat", "purpose": "buy", "category": "villa"})
		self.assertEqual([x.name for x in r["rows"] if x.name == b.name], [b.name])
		self.assertEqual(search.backend().search({"location": "nowhere/at-all"})["total"], 0)

	def test_featured_listing_ranks_first(self):
		acc, _ = make_account(plan="PROFESSIONAL")
		plain = make_listing(acc, title="Plain apartment for ranking test", path="oman/muscat/ruwi", publish=True)
		star = make_listing(acc, title="Promoted apartment for ranking test", path="oman/muscat/ruwi", publish=True)
		from thinknxg_estate_marketplace.services import promotions
		entitlements.add_credits(acc, 5, "Admin Grant")
		promotions.buy_with_credits(acc, "Marketplace Property Listing", star.name, "Premium Listing - 30 Days")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", star.name, "featured_level"), 2)
		rows = search.backend().search({"location": "oman/muscat/ruwi"})["rows"]
		order = [r.name for r in rows]
		self.assertLess(order.index(star.name), order.index(plain.name))

	def test_autocomplete(self):
		out = search.autocomplete("Khuw")
		self.assertTrue(any(o["value"] == "oman/muscat/al-khuwair" for o in out))


class TestPortalIsolation(MarketplaceTestCase):
	def test_portal_apis_never_cross_accounts(self):
		from thinknxg_estate_marketplace.api import portal
		acc_a, _user_a = make_account(prefix="own-a")
		_acc_b, user_b = make_account(prefix="own-b")
		listing_a = make_listing(acc_a)
		frappe.set_user(user_b)
		accounts.clear_membership_cache()
		with self.assertRaises(frappe.DoesNotExistError):
			portal.get_listing(listing_a.name)
		with self.assertRaises(frappe.DoesNotExistError):
			portal.save_listing({"title": "Hijacked listing title here"}, name=listing_a.name)
		with self.assertRaises(frappe.PermissionError):
			portal.my_listings(account=acc_a)
		self.assertNotIn(listing_a.name, [r.name for r in portal.my_listings()])
		# a website user has no DocType access at all
		self.assertFalse(frappe.has_permission("Marketplace Property Listing", "read", listing_a.name, user=user_b))

	def test_portal_writes_only_whitelisted_fields(self):
		from thinknxg_estate_marketplace.api import portal
		acc, user = make_account(prefix="wl")
		frappe.set_user(user)
		accounts.clear_membership_cache()
		out = portal.save_listing({
			"title": "Portal created apartment listing", "transaction_type": "Rent", "category": "Apartment",
			"price": 450, "currency": "OMR", "location": location(), "bedrooms": 1,
			"status": "Published", "is_public": 1, "featured_level": 3, "account": "MPA-99999",
		})
		doc = frappe.get_doc("Marketplace Property Listing", out["name"])
		self.assertEqual(doc.status, "Draft")
		self.assertEqual(doc.featured_level, 0)
		self.assertEqual(doc.account, acc)
		self.assertFalse(doc.is_public)


class TestLeads(MarketplaceTestCase):
	def test_enquiry_and_viewing_request(self):
		from thinknxg_estate_marketplace.api import public
		acc, _ = make_account()
		doc = make_listing(acc, publish=True)
		frappe.set_user("Guest")
		res = public.enquire(listing=doc.name, lead_type="Viewing Request", full_name="Sara Visitor",
		                     email="sara@example.com", phone="+96899112233", message="Is parking included?",
		                     preferred_date=add_days(nowdate(), 3), preferred_time="11:00 - 13:00", consent=1)
		frappe.set_user("Administrator")
		lead = frappe.get_doc("Marketplace Lead", res["reference"])
		self.assertEqual(lead.account, acc)
		self.assertTrue(lead.lead_uid)
		self.assertEqual(lead.erp_sync_status, "Not Applicable")
		self.assertTrue(frappe.db.exists("Marketplace Viewing", {"lead": lead.name, "status": "Requested"}))

	def test_free_plan_masks_contact_details(self):
		from thinknxg_estate_marketplace.services import leads
		acc, user = make_account()
		doc = make_listing(acc, publish=True)
		leads.create(listing=doc.name, full_name="Masked Person", email="masked.person@example.com",
		             phone="+96899887766", consent=1)
		frappe.set_user(user)
		accounts.clear_membership_cache()
		member = accounts.require_member()
		row = leads.account_leads(acc, member)[0]
		self.assertTrue(row["contact_limited"])
		self.assertNotIn("masked.person", row["email"])
		self.assertNotEqual(row["phone"], "+96899887766")

	def test_honeypot_and_closed_listing(self):
		from thinknxg_estate_marketplace.api import public
		acc, _ = make_account()
		doc = make_listing(acc)
		before = frappe.db.count("Marketplace Lead")
		self.assertEqual(public.enquire(listing=doc.name, full_name="Bot", email="bot@example.com", consent=1,
		                                website="http://spam"), {"ok": True})
		self.assertEqual(frappe.db.count("Marketplace Lead"), before)
		with self.assertRaises(frappe.DoesNotExistError):
			public.enquire(listing=doc.name, full_name="Real", email="real@example.com", consent=1)


class TestTrust(MarketplaceTestCase):
	def test_scam_phrase_flags_listing(self):
		acc, _ = make_account()
		frappe.db.set_value("Marketplace Account", acc, "is_trusted", 1)
		doc = make_listing(acc, description="Lovely flat. Please wire the deposit before viewing, owner abroad.")
		self.assertTrue(doc.is_suspicious)
		listings.submit(doc)
		self.assertEqual(doc.status, "Pending Review")  # suspicious listings always wait for review

	def test_duplicate_detection_across_publishers(self):
		acc_a, _ = make_account(plan="PROFESSIONAL")
		acc_b, _ = make_account(plan="PROFESSIONAL")
		first = make_listing(acc_a, title="Duplicate check apartment one", path="oman/muscat/bausher",
		                     latitude=23.5612, longitude=58.4011, floor_number=4, publish=True)
		second = make_listing(acc_b, title="Duplicate check apartment two", path="oman/muscat/bausher",
		                      latitude=23.5613, longitude=58.4012, floor_number=4)
		self.assertEqual(second.duplicate_of, first.name)
		self.assertTrue(second.is_suspicious)

	def test_verification_badge_only_after_approval(self):
		acc, _ = make_account(account_type="Agency")
		doc = make_listing(acc, publish=True)
		req = verification.submit(acc, "Marketplace Account", acc, [{"document_type": "Trade Licence",
		                                                              "attachment": "/private/files/x.pdf"}])
		self.assertEqual(frappe.db.get_value("Marketplace Account", acc, "verification_status"), "Pending")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "is_verified"), 0)
		verification.decide(req, "Approved")
		self.assertEqual(frappe.db.get_value("Marketplace Account", acc, "verification_status"), "Verified")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "is_verified"), 1)

	def test_reports_auto_suspend(self):
		from thinknxg_estate_marketplace.api import public
		frappe.db.set_single_value("Marketplace Settings", "auto_suspend_report_count", 2)
		acc, _ = make_account()
		doc = make_listing(acc, publish=True)
		for i in range(2):
			frappe.local.request_ip = f"10.0.0.{i + 1}"
			public.report(listing=doc.name, reason="Fraud or Scam", details="Asked for money first")
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "status"), "Suspended")
		frappe.db.set_single_value("Marketplace Settings", "auto_suspend_report_count", 5)

	def test_quality_fingerprint_stable(self):
		acc, _ = make_account()
		doc = make_listing(acc)
		self.assertEqual(quality.fingerprint(doc), doc.fingerprint)


class TestListingPage(MarketplaceTestCase):
	"""The detail page renders the similar-properties cards through a macro that calls the Jinja
	`category_label`; a page variable of the same name once shadowed it and every listing that had
	similar properties answered 500."""

	def render(self, route):
		from frappe.website.serve import get_response
		frappe.form_dict.slug = route
		from werkzeug.test import EnvironBuilder
		from werkzeug.wrappers import Request
		frappe.local.request = Request(EnvironBuilder(path=f"/listing/{route}").get_environ())
		response = get_response(f"listing/{route}")
		return response.status_code, response.get_data(as_text=True)

	def test_listing_with_similar_properties_renders(self):
		acc, _ = make_account()
		first = make_listing(acc, title="Two bedroom apartment near the park A", publish=True)
		make_listing(acc, title="Two bedroom apartment near the park B", publish=True)
		from thinknxg_estate_marketplace.services import search
		self.assertTrue(search.similar(first.name, 6), "fixture must produce similar properties")
		status, html = self.render(first.route)
		self.assertEqual(status, 200)
		self.assertIn("Similar properties", html)
		self.assertIn('class="mp-card"', html)  # at least one similar-property card was built
		self.assertIn(frappe.db.get_value("Marketplace Property Listing", first.name, "category"), html)
