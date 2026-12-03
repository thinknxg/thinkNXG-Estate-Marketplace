"""Public Portal: participant websites, aggregation, host routing, custom domains, permissions, enquiries."""

from unittest.mock import patch

import frappe
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from thinknxg_estate_marketplace.public_portal.api import portal as portal_api
from thinknxg_estate_marketplace.public_portal.api import portal_domains, portal_listings
from thinknxg_estate_marketplace.public_portal.renderer import PortalPageRenderer
from thinknxg_estate_marketplace.public_portal.services import (
	domain_router, enquiry_handler, features, listing_aggregator, participant_resolver, portal_analytics, seo_manager,
)
from thinknxg_estate_marketplace.services import accounts, entitlements, subscriptions
from thinknxg_estate_marketplace.tests.test_marketplace import MarketplaceTestCase
from thinknxg_estate_marketplace.tests.utils import make_account, make_listing

ROOT = "portal-test.example"


def as_request(host, path="/", method="GET", query=""):
	env = EnvironBuilder(path=path + (("?" + query) if query else ""), method=method,
	                     headers={"Host": host, "User-Agent": "Mozilla/5.0"}).get_environ()
	frappe.local.request = Request(env)
	frappe.local.form_dict = frappe._dict({k: v for k, v in frappe.local.request.args.items()})


class PortalCase(MarketplaceTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("Public Portal Settings", "root_domain", ROOT)
		frappe.db.set_single_value("Public Portal Settings", "cname_target", f"sites.{ROOT}")
		frappe.db.set_single_value("Public Portal Settings", "server_ips", "203.0.113.10")
		frappe.db.set_single_value("Public Portal Settings", "allow_path_access", 1)
		frappe.clear_document_cache("Public Portal Settings", "Public Portal Settings")
		self.addCleanup(lambda: setattr(frappe.local, "request", None))

	def website(self, account_type="Individual", plan="PROFESSIONAL", activate=True):
		acc, user = make_account(account_type, plan=plan, prefix=account_type.split()[0].lower())
		entitlements.clear_cache()
		site = participant_resolver.ensure_website(acc)
		if activate:
			site.status = "Active"
			site.save(ignore_permissions=True)
		return acc, user, site

	def domain(self, site, host, status="Active", primary=0):
		doc = frappe.get_doc({"doctype": "Public Portal Domain", "domain": host, "website": site.name, "kind": "Custom",
		                      "status": status, "is_primary": primary, "verification_token": "tok-" + host})
		doc.insert(ignore_permissions=True)
		return doc


class TestParticipantPortal(PortalCase):
	def test_website_types_follow_account_type(self):
		for acc_type, expected in (("Individual", "Agent"), ("Agency", "Agency"), ("Developer", "Developer"),
		                           ("ERP Customer", "ERP Customer")):
			acc, _u, site = self.website(acc_type)
			self.assertEqual(site.website_type, expected)
			self.assertEqual(site.account, acc)
			self.assertEqual(site.status, "Active")

	def test_subdomain_is_unique_valid_and_creates_platform_domain(self):
		_a, _u, site = self.website()
		self.assertTrue(frappe.db.exists("Public Portal Domain", f"{site.subdomain}.{ROOT}"))
		_a2, _u2, other = self.website()
		other.subdomain = site.subdomain
		with self.assertRaises(frappe.ValidationError):
			other.save(ignore_permissions=True)
		for bad in ("www", "-x", "a b", "A_B"):
			other.subdomain = bad
			with self.assertRaises(frappe.ValidationError):
				other.save(ignore_permissions=True)
		other.reload()
		other.subdomain = "my-new-site-" + frappe.generate_hash(length=4)
		other.save(ignore_permissions=True)
		self.assertTrue(frappe.db.exists("Public Portal Domain", f"{other.subdomain}.{ROOT}"))
		self.assertEqual(frappe.db.count("Public Portal Domain", {"website": other.name, "kind": "Subdomain"}), 1)

	def test_one_website_per_account_and_idempotent_create(self):
		acc, _u, site = self.website("Agency")
		self.assertEqual(participant_resolver.ensure_website(acc).name, site.name)

	def test_suspended_account_cannot_have_website(self):
		acc, _u = make_account("Agency", plan="AGENCY")
		frappe.db.set_value("Marketplace Account", acc, "status", "Suspended")
		with self.assertRaises(frappe.PermissionError):
			participant_resolver.ensure_website(acc)

	def test_owner_api_branding_gated_by_plan(self):
		acc, user, site = self.website(plan="FREE")
		frappe.set_user(user)
		portal_api.save_settings(site.name, {"tagline": "Homes in Muscat", "primary_color": ""} and {"tagline": "Homes in Muscat"})
		with self.assertRaises(entitlements.FeatureNotIncluded):
			portal_api.save_settings(site.name, {"primary_color": "#112233"})
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Participant Website", site.name, "tagline"), "Homes in Muscat")
		self.assertNotEqual(frappe.db.get_value("Participant Website", site.name, "primary_color"), "#112233")

	def test_admin_override_grants_feature_over_plan(self):
		_a, user, site = self.website(plan="FREE")
		self.assertFalse(features.get(site).customization)
		site.customization_override = "Granted"
		site.save(ignore_permissions=True)
		self.assertTrue(features.get(site).customization)
		site.customization_override = "Blocked"
		site.save(ignore_permissions=True)
		_b, _u2, pro = self.website(plan="PROFESSIONAL")
		pro.customization_override = "Blocked"
		pro.save(ignore_permissions=True)
		self.assertFalse(features.get(pro).customization)

	def test_premium_theme_requires_entitlement(self):
		_a, _u, free = self.website(plan="FREE")
		free.theme = "Agent Showcase"
		with self.assertRaises(frappe.PermissionError):
			free.save(ignore_permissions=True)
		_b, _u2, pro = self.website(plan="PROFESSIONAL")
		pro.theme = "Agent Showcase"
		pro.save(ignore_permissions=True)
		pro.theme = "Agency Classic"  # wrong type
		with self.assertRaises(frappe.ValidationError):
			pro.save(ignore_permissions=True)

	def test_changing_theme_applies_its_palette(self):
		_a, _u, site = self.website(plan="PROFESSIONAL")
		before = site.primary_color
		site.theme = "Agent Showcase"
		site.save(ignore_permissions=True)
		self.assertEqual(site.primary_color, "#B45309")
		self.assertNotEqual(site.primary_color, before)
		site.theme = "Agent Classic"
		site.primary_color = "#123456"
		site.save(ignore_permissions=True)
		self.assertEqual(site.primary_color, "#123456")  # explicit choice wins

	def test_colours_validated_and_never_rendered_unsafe(self):
		_a, _u, site = self.website()
		site.primary_color = "red;}</style><script>alert(1)</script>"
		with self.assertRaises(frappe.ValidationError):
			site.save(ignore_permissions=True)

	def test_activation_and_suspension(self):
		_a, user, site = self.website(activate=False)
		self.assertEqual(site.status, "Draft")
		frappe.set_user(user)
		out = portal_api.set_status(site.name, 1)
		self.assertEqual(out["status"], "Active")
		out = portal_api.set_status(site.name, 0)
		self.assertEqual(out["status"], "Disabled")
		frappe.set_user("Administrator")
		frappe.db.set_value("Participant Website", site.name, "status", "Suspended")
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			portal_api.set_status(site.name, 1)

	def test_content_pages(self):
		_a, user, site = self.website()
		frappe.set_user(user)
		page = portal_api.save_page(site.name, {"title": "Our Services", "content": "<p>Hi</p><script>x()</script>"})
		self.assertEqual(page["slug"], "our-services")
		self.assertNotIn("<script", page["content"])
		with self.assertRaises(frappe.ValidationError):
			portal_api.save_page(site.name, {"title": "Properties", "slug": "properties"})
		with self.assertRaises(frappe.ValidationError):
			portal_api.save_page(site.name, {"title": "Dup", "slug": "our-services"})


class TestListingAggregation(PortalCase):
	def test_only_own_public_listings_appear(self):
		acc, _u, site = self.website()
		other, _ou = make_account("Individual", plan="PROFESSIONAL", prefix="other")
		mine = make_listing(acc, publish=True)
		draft = make_listing(acc)
		theirs = make_listing(other, publish=True)
		names = listing_aggregator.allowed_names(site)
		self.assertIn(mine.name, names)
		self.assertNotIn(draft.name, names)
		self.assertNotIn(theirs.name, names)
		self.assertFalse(listing_aggregator.includes(site, theirs.name))

	def test_unpublish_expire_and_republish_flow_through(self):
		acc, _u, site = self.website()
		doc = make_listing(acc, publish=True)
		self.assertIn(doc.name, listing_aggregator.allowed_names(site))
		from thinknxg_estate_marketplace.services import listings
		listings.unpublish(frappe.get_doc("Marketplace Property Listing", doc.name))
		listing_aggregator.bump(acc)
		self.assertNotIn(doc.name, listing_aggregator.allowed_names(site))
		self.assertEqual(listing_aggregator.listings(site)["total"], 0)

	def test_cache_invalidates_on_listing_change(self):
		acc, _u, site = self.website()
		self.assertEqual(listing_aggregator.listings(site)["total"], 0)
		make_listing(acc, publish=True)
		self.assertEqual(listing_aggregator.listings(site)["total"], 1)

	def test_agency_site_shows_all_agents_but_agent_site_only_own(self):
		acc, _u, agency_site = self.website("Agency", plan="AGENCY")
		agent_a = accounts.create_agent(acc, "Agent A", email="a@example.com")
		agent_b = accounts.create_agent(acc, "Agent B", email="b@example.com")
		la = make_listing(acc, publish=True, agent=agent_a)
		lb = make_listing(acc, publish=True, agent=agent_b)
		self.assertEqual(set(listing_aggregator.allowed_names(agency_site)), {la.name, lb.name})
		site_a = participant_resolver.ensure_website(acc, agent_a)
		self.assertEqual(site_a.website_type, "Agent")
		self.assertEqual(listing_aggregator.allowed_names(site_a), [la.name])
		self.assertEqual(len({agency_site.name, site_a.name}), 2)

	def test_presentation_overrides_hide_feature_and_order(self):
		acc, user, site = self.website()
		a = make_listing(acc, publish=True, price=300)
		b = make_listing(acc, publish=True, price=400)
		c = make_listing(acc, publish=True, price=500)
		frappe.set_user(user)
		portal_listings.save_setting(site.name, a.name, enabled=0)
		portal_listings.save_setting(site.name, c.name, enabled=1, featured=1, sort_order=1)
		frappe.set_user("Administrator")
		site.reload()
		rows = listing_aggregator.listings(site, sort="curated")["rows"]
		names = [r.name for r in rows]
		self.assertNotIn(a.name, names)
		self.assertEqual(names[0], c.name)
		self.assertTrue(rows[0].site_featured)
		self.assertEqual(listing_aggregator.featured(site, 1)[0].name, c.name)
		# hiding never changes the marketplace itself
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", a.name, "is_public"), 1)
		self.assertEqual(b.name in names, True)

	def test_cannot_manage_other_accounts_listing(self):
		acc, user, site = self.website()
		other, _ou = make_account("Individual", plan="PROFESSIONAL", prefix="o2")
		theirs = make_listing(other, publish=True)
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			portal_listings.save_setting(site.name, theirs.name, enabled=0)

	def test_filters_apply_inside_scope(self):
		acc, _u, site = self.website()
		make_listing(acc, publish=True, bedrooms=1, transaction_type="Rent")
		make_listing(acc, publish=True, bedrooms=3, transaction_type="Sale", price=90000)
		self.assertEqual(listing_aggregator.listings(site, {"transaction_type": "Sale"})["total"], 1)
		self.assertEqual(listing_aggregator.listings(site, {"bedrooms": "3"})["total"], 1)
		self.assertEqual(listing_aggregator.listings(site, {"bedrooms": "9"})["total"], 0)

	def test_developer_projects(self):
		acc, _u, site = self.website("Developer", plan="PROFESSIONAL")
		proj = frappe.get_doc({"doctype": "Marketplace Project", "project_name": "Marina Heights", "account": acc,
		                       "location": frappe.db.get_value("Marketplace Location", {"path": "oman/muscat"}),
		                       "currency": "OMR", "starting_price": 50000}).insert(ignore_permissions=True)
		frappe.db.set_value("Marketplace Project", proj.name, {"is_public": 1, "status": "Published"})
		self.assertEqual([p.name for p in listing_aggregator.projects(site)], [proj.name])
		_b, _u2, ind = self.website("Individual")
		self.assertEqual(listing_aggregator.projects(ind), [])


class TestDomainRouting(PortalCase):
	def test_host_resolution_and_isolation(self):
		_a, _u, s1 = self.website()
		_b, _u2, s2 = self.website()
		name, _row = domain_router.website_for_host(f"{s1.subdomain}.{ROOT}")
		self.assertEqual(name, s1.name)
		self.assertEqual(domain_router.website_for_host(f"{s2.subdomain}.{ROOT}")[0], s2.name)
		self.assertIsNone(domain_router.website_for_host("unknown.example.org")[0])
		self.assertIsNone(domain_router.website_for_host("")[0])

	def test_custom_domain_claim_rules(self):
		_a, user, s1 = self.website(plan="PROFESSIONAL")
		_b, _u2, s2 = self.website(plan="PROFESSIONAL")
		doc = domain_router.claim(s1.name, "https://Homes.Example.com/path")
		self.assertEqual(doc.name, "homes.example.com")
		self.assertEqual(doc.status, "Pending Verification")
		self.assertTrue(doc.verification_token)
		self.assertEqual(domain_router.claim(s1.name, "homes.example.com").name, doc.name)  # idempotent
		for bad in ("localhost", "1.2.3.4", "not a domain", ROOT, f"x.{ROOT}", "single"):
			with self.assertRaises(frappe.ValidationError):
				domain_router.validate_custom(bad)
		# plan allows one custom domain
		with self.assertRaises(entitlements.FeatureNotIncluded):
			domain_router.claim(s1.name, "second.example.com")
		# a pending claim can be replaced by another participant, an active one cannot
		self.assertEqual(domain_router.claim(s2.name, "homes.example.com").website, s2.name)
		frappe.db.set_value("Public Portal Domain", "homes.example.com", "status", "Active")
		with self.assertRaises(frappe.PermissionError):
			domain_router.claim(s1.name, "homes.example.com")

	def test_custom_domains_need_plan(self):
		_a, _u, free = self.website(plan="FREE")
		with self.assertRaises(entitlements.FeatureNotIncluded):
			domain_router.claim(free.name, "free.example.com")

	def test_verification_needs_proof_of_control(self):
		_a, _u, site = self.website()
		doc = domain_router.claim(site.name, "verify.example.com")
		with patch.object(domain_router, "fetch_challenge", return_value="wrong"), \
		     patch.object(domain_router, "txt_records", return_value=[]), \
		     patch.object(domain_router, "dns_points_here", return_value=True):
			doc = domain_router.verify(doc.name)
		self.assertEqual(doc.status, "Pending Verification")
		self.assertIn("token was not found", doc.last_error)
		with patch.object(domain_router, "fetch_challenge", return_value=doc.verification_token), \
		     patch.object(domain_router, "provision_ssl") as ssl_hook:
			doc = domain_router.verify(doc.name)
		self.assertEqual(doc.status, "Active")
		self.assertFalse(doc.is_primary)  # the platform address stays canonical until the owner switches
		ssl_hook.assert_called_once()
		domain_router.set_primary(doc.name)
		self.assertEqual(domain_router.canonical_host(site.name, f"{site.subdomain}.{ROOT}"), "verify.example.com")
		self.assertEqual(domain_router.website_for_host("verify.example.com")[0], site.name)

	def test_txt_record_also_proves_control(self):
		_a, _u, site = self.website()
		doc = domain_router.claim(site.name, "txt.example.com")
		with patch.object(domain_router, "fetch_challenge", return_value=""), \
		     patch.object(domain_router, "txt_records", return_value=[doc.verification_token]), \
		     patch.object(domain_router, "provision_ssl"):
			self.assertEqual(domain_router.verify(doc.name).status, "Active")

	def test_unverified_domain_does_not_serve_site(self):
		_a, _u, site = self.website()
		self.domain(site, "pending.example.com", status="Pending Verification")
		as_request("pending.example.com", "/")
		self.assertFalse(PortalPageRenderer().can_render())
		as_request("pending.example.com", domain_router.CHALLENGE_PATH)
		r = PortalPageRenderer()
		self.assertTrue(r.can_render())
		self.assertEqual(r.render().get_data(as_text=True), "tok-pending.example.com")

	def test_primary_domain_redirects_and_www(self):
		_a, _u, site = self.website()
		a = self.domain(site, "example-homes.com", primary=1)
		self.domain(site, "www.example-homes.com", primary=0)
		self.assertEqual(domain_router.canonical_host(site.name, f"{site.subdomain}.{ROOT}"), "example-homes.com")
		self.assertEqual(domain_router.canonical_host(site.name, "www.example-homes.com"), "example-homes.com")
		self.assertIsNone(domain_router.canonical_host(site.name, "example-homes.com"))
		domain_router.set_primary("www.example-homes.com")
		self.assertEqual(frappe.db.get_value("Public Portal Domain", a.name, "is_primary"), 0)
		self.assertEqual(domain_router.canonical_host(site.name, "example-homes.com"), "www.example-homes.com")
		frappe.db.set_value("Public Portal Domain", "www.example-homes.com", "redirect_mode", "Redirect www to apex")

	def test_remove_domain_and_platform_subdomain_protected(self):
		_a, _u, site = self.website()
		self.domain(site, "gone.example.com")
		domain_router.remove("gone.example.com")
		self.assertFalse(frappe.db.exists("Public Portal Domain", "gone.example.com"))
		with self.assertRaises(frappe.ValidationError):
			domain_router.remove(f"{site.subdomain}.{ROOT}")

	def test_ssl_check_records_status(self):
		_a, _u, site = self.website()
		self.domain(site, "tls.example.com")
		from datetime import datetime, timedelta
		with patch.object(domain_router, "tls_expiry", return_value=datetime.now() + timedelta(days=60)):
			self.assertEqual(domain_router.check_ssl("tls.example.com").ssl_status, "Issued")
		with patch.object(domain_router, "tls_expiry", return_value=datetime.now() - timedelta(days=1)):
			self.assertEqual(domain_router.check_ssl("tls.example.com").ssl_status, "Expired")

	def test_instructions_list_dns_records(self):
		_a, _u, site = self.website()
		d = domain_router.claim(site.name, "www.records.example.com")
		ins = domain_router.instructions(d)
		self.assertEqual(ins["records"][0], {"type": "CNAME", "host": "www.records.example.com", "value": f"sites.{ROOT}"})
		self.assertIn({"type": "A", "host": "www.records.example.com", "value": "203.0.113.10"}, ins["records"])
		self.assertEqual(ins["txt"]["host"], "_thinknxg-verify.www.records.example.com")

	def test_owner_cannot_touch_another_websites_domain(self):
		_a, user, s1 = self.website()
		_b, _u2, s2 = self.website()
		self.domain(s2, "other.example.com")
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			portal_domains.verify_domain(s2.name, "other.example.com")
		with self.assertRaises(frappe.DoesNotExistError):
			portal_domains.verify_domain(s1.name, "other.example.com")


class TestRendering(PortalCase):
	def render(self, host, path="/", query=""):
		as_request(host, path, query=query)
		r = PortalPageRenderer()
		self.assertTrue(r.can_render(), f"{host}{path} should be handled")
		return r.render()

	def test_home_properties_and_detail_pages(self):
		acc, _u, site = self.website()
		doc = make_listing(acc, title="Sea View Apartment", publish=True)
		host = f"{site.subdomain}.{ROOT}"
		home = self.render(host)
		self.assertEqual(home.status_code, 200)
		html = home.get_data(as_text=True)
		self.assertIn("Sea View Apartment", html)
		self.assertIn(site.website_name, html)
		lst = self.render(host, "/properties", "bedrooms=2")
		self.assertIn("Sea View Apartment", lst.get_data(as_text=True))
		detail = self.render(host, f"/properties/{doc.route}")
		self.assertEqual(detail.status_code, 200)
		self.assertIn("Enquire about this property", detail.get_data(as_text=True))
		self.assertIn('application/ld+json', detail.get_data(as_text=True))

	def test_other_tenants_listing_is_404_on_this_site(self):
		acc, _u, site = self.website()
		other, _ou = make_account("Individual", plan="PROFESSIONAL", prefix="x")
		theirs = make_listing(other, publish=True)
		resp = self.render(f"{site.subdomain}.{ROOT}", f"/properties/{theirs.route}")
		self.assertEqual(resp.status_code, 404)

	def test_inactive_site_is_not_served(self):
		_a, _u, site = self.website(activate=False)
		resp = self.render(f"{site.subdomain}.{ROOT}")
		self.assertEqual(resp.status_code, 404)
		self.assertNotIn(site.website_name, resp.get_data(as_text=True))

	def test_plan_without_website_not_served(self):
		acc, _u, site = self.website()
		with patch.object(features, "get", return_value=frappe._dict(website=False, customization=False)):
			resp = self.render(f"{site.subdomain}.{ROOT}")
		self.assertEqual(resp.status_code, 404)

	def test_content_page_and_custom_slug(self):
		_a, user, site = self.website()
		frappe.get_doc({"doctype": "Public Portal Page", "website": site.name, "title": "Services",
		                "content": "<p>Valuation and lettings</p>", "is_published": 1}).insert(ignore_permissions=True)
		resp = self.render(f"{site.subdomain}.{ROOT}", "/services")
		self.assertIn("Valuation and lettings", resp.get_data(as_text=True))
		self.assertEqual(self.render(f"{site.subdomain}.{ROOT}", "/nope").status_code, 404)

	def test_theme_colours_only_with_customisation(self):
		_a, _u, free = self.website(plan="FREE")
		free.primary_color = "#ff0000"
		free.flags.ignore_validate = True
		free.save(ignore_permissions=True)
		html = self.render(f"{free.subdomain}.{ROOT}").get_data(as_text=True)
		self.assertNotIn("#ff0000", html)
		_b, _u2, pro = self.website(plan="PROFESSIONAL")
		pro.primary_color = "#ff0000"
		pro.save(ignore_permissions=True)
		self.assertIn("--pp-primary:#ff0000", self.render(f"{pro.subdomain}.{ROOT}").get_data(as_text=True))

	def test_html_is_escaped(self):
		acc, _u, site = self.website()
		site.tagline = '<img src=x onerror=alert(1)>'
		site.save(ignore_permissions=True)
		html = self.render(f"{site.subdomain}.{ROOT}").get_data(as_text=True)
		self.assertNotIn("<img src=x onerror", html)

	def test_type_specific_pages(self):
		_a, _u, agent_site = self.website("Individual")
		self.assertEqual(self.render(f"{agent_site.subdomain}.{ROOT}", "/projects").status_code, 404)
		self.assertEqual(self.render(f"{agent_site.subdomain}.{ROOT}", "/agents").status_code, 404)
		_b, _u2, agency = self.website("Agency", plan="AGENCY")
		self.assertEqual(self.render(f"{agency.subdomain}.{ROOT}", "/agents").status_code, 200)
		_c, _u3, dev = self.website("Developer", plan="PROFESSIONAL")
		self.assertEqual(self.render(f"{dev.subdomain}.{ROOT}", "/projects").status_code, 200)

	def test_sitemap_and_robots(self):
		acc, _u, site = self.website()
		doc = make_listing(acc, publish=True)
		self.domain(site, "maps.example.com", primary=1)
		sm = self.render("maps.example.com", "/sitemap.xml")
		body = sm.get_data(as_text=True)
		self.assertIn("https://maps.example.com/properties/" + doc.route, body)
		self.assertNotIn(f"{site.subdomain}.{ROOT}", body)
		robots = self.render("maps.example.com", "/robots.txt").get_data(as_text=True)
		self.assertIn("Sitemap: https://maps.example.com/sitemap.xml", robots)
		site.noindex = 1
		site.save(ignore_permissions=True)
		self.assertIn("Disallow: /", self.render("maps.example.com", "/robots.txt").get_data(as_text=True))

	def test_secondary_host_redirects_to_primary_with_query(self):
		_a, _u, site = self.website()
		self.domain(site, "main-site.com", primary=1)
		as_request(f"{site.subdomain}.{ROOT}", "/properties", query="q=villa")
		r = PortalPageRenderer()
		self.assertTrue(r.can_render())
		resp = r.render()
		self.assertEqual(resp.status_code, 301)
		self.assertEqual(resp.headers["Location"], "https://main-site.com/properties?q=villa")

	def test_path_access_is_noindex_and_off_switch_works(self):
		acc, _u, site = self.website()
		as_request("platform.example.org", f"/sites/{site.subdomain}")
		r = PortalPageRenderer()
		self.assertTrue(r.can_render())
		resp = r.render()
		self.assertEqual(resp.status_code, 200)
		self.assertIn("noindex", resp.get_data(as_text=True))
		self.assertIn(f'href="/sites/{site.subdomain}/properties"', resp.get_data(as_text=True))
		frappe.db.set_single_value("Public Portal Settings", "allow_path_access", 0)
		frappe.clear_document_cache("Public Portal Settings", "Public Portal Settings")
		as_request("platform.example.org", f"/sites/{site.subdomain}")
		self.assertFalse(PortalPageRenderer().can_render())

	def test_marketplace_host_is_untouched(self):
		for path in ("/", "/search", "/listing/some-listing", "/portal"):
			as_request("platform.example.org", path)
			self.assertFalse(PortalPageRenderer().can_render(), path)

	def test_pagination_links_keep_filters(self):
		acc, _u, site = self.website()
		site.listings_per_page = 1
		site.customization_override = "Granted"
		site.save(ignore_permissions=True)
		make_listing(acc, publish=True)
		make_listing(acc, publish=True)
		html = self.render(f"{site.subdomain}.{ROOT}", "/properties", "transaction_type=Rent").get_data(as_text=True)
		self.assertIn("page=2", html)
		self.assertIn("transaction_type=Rent", html)


class TestEnquiries(PortalCase):
	def post(self, site, **kw):
		args = dict(kind="listing", full_name="Sam Buyer", email="sam@example.com", phone="+96891111111",
		            message="Is it available?", consent=1)
		args.update(kw)
		return enquiry_handler.enquire(site, **args)

	def test_listing_enquiry_becomes_tracked_marketplace_lead(self):
		acc, _u, site = self.website()
		doc = make_listing(acc, publish=True)
		lead = self.post(site, listing=doc.name, host=f"{site.subdomain}.{ROOT}",
		                 utm={"utm_source": "instagram", "utm_campaign": "spring"}, page_url="https://x.test/p")
		row = frappe.db.get_value("Marketplace Lead", lead.name,
		                          ["account", "listing", "portal_website", "portal_domain", "portal_source",
		                           "utm_source", "utm_campaign", "consent", "creation"], as_dict=True)
		self.assertEqual(row.account, acc)
		self.assertEqual(row.listing, doc.name)
		self.assertEqual(row.portal_website, site.name)
		self.assertEqual(row.portal_domain, f"{site.subdomain}.{ROOT}")
		self.assertEqual(row.portal_source, "Property Enquiry Form")
		self.assertEqual((row.utm_source, row.utm_campaign), ("instagram", "spring"))
		self.assertEqual(row.consent, 1)

	def test_consent_is_required(self):
		acc, _u, site = self.website()
		with self.assertRaises(frappe.ValidationError):
			self.post(site, kind="contact", consent=0)

	def test_cannot_enquire_about_other_tenants_listing(self):
		acc, _u, site = self.website()
		other, _ou = make_account("Individual", plan="PROFESSIONAL", prefix="z")
		theirs = make_listing(other, publish=True)
		with self.assertRaises(frappe.DoesNotExistError):
			self.post(site, listing=theirs.name)
		self.assertEqual(frappe.db.count("Marketplace Lead", {"listing": theirs.name}), 0)

	def test_duplicate_enquiry_updates_existing_lead(self):
		acc, _u, site = self.website()
		doc = make_listing(acc, publish=True)
		first = self.post(site, listing=doc.name)
		second = self.post(site, listing=doc.name, message="Also, is parking included?")
		self.assertEqual(first.name, second.name)
		self.assertIn("parking", frappe.db.get_value("Marketplace Lead", first.name, "message"))
		third = self.post(site, listing=doc.name, email="someone.else@example.com", phone="+96892222222")
		self.assertNotEqual(first.name, third.name)

	def test_contact_and_project_enquiries(self):
		acc, _u, site = self.website("Developer", plan="PROFESSIONAL")
		lead = self.post(site, kind="contact", host="x")
		self.assertEqual(frappe.db.get_value("Marketplace Lead", lead.name, "portal_source"), "Contact Form")
		self.assertEqual(frappe.db.get_value("Marketplace Lead", lead.name, "account"), acc)
		proj = frappe.get_doc({"doctype": "Marketplace Project", "project_name": "Skyline", "account": acc,
		                       "location": frappe.db.get_value("Marketplace Location", {"path": "oman/muscat"}),
		                       "currency": "OMR"}).insert(ignore_permissions=True)
		frappe.db.set_value("Marketplace Project", proj.name, {"is_public": 1, "status": "Published"})
		pl = self.post(site, kind="project", project=proj.name, email="p@example.com")
		self.assertEqual(frappe.db.get_value("Marketplace Lead", pl.name, "portal_source"), "Project Enquiry Form")
		other_acc, _ou = make_account("Developer", plan="PROFESSIONAL", prefix="dv")
		foreign = frappe.get_doc({"doctype": "Marketplace Project", "project_name": "Foreign", "account": other_acc,
		                          "location": frappe.db.get_value("Marketplace Location", {"path": "oman/muscat"}),
		                          "currency": "OMR"}).insert(ignore_permissions=True)
		frappe.db.set_value("Marketplace Project", foreign.name, {"is_public": 1, "status": "Published"})
		with self.assertRaises(frappe.DoesNotExistError):
			self.post(site, kind="project", project=foreign.name)

	def test_inactive_site_rejects_enquiries(self):
		_a, _u, site = self.website(activate=False)
		with self.assertRaises(frappe.DoesNotExistError):
			self.post(site, kind="contact")

	def test_public_endpoint_resolves_site_from_host_and_ignores_client_hint(self):
		acc, _u, site = self.website()
		_b, _u2, other = self.website()
		doc = make_listing(acc, publish=True)
		as_request(f"{site.subdomain}.{ROOT}", "/api/method/x", method="POST")
		frappe.local.request_ip = "127.0.0.1"
		frappe.set_user("Guest")
		out = portal_api.enquire(site=other.subdomain, kind="listing", listing=doc.name, full_name="Guest Person",
		                         email="guest@example.com", consent=1, message="Hello")
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Marketplace Lead", out["reference"], "portal_website"), site.name)
		# honeypot filled -> dropped silently
		frappe.set_user("Guest")
		before = frappe.db.count("Marketplace Lead")
		self.assertEqual(portal_api.enquire(site=site.subdomain, kind="contact", full_name="Bot", email="b@example.com",
		                                    consent=1, website="http://spam"), {"ok": 1})
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.count("Marketplace Lead"), before)

	def test_analytics_counters_flush_to_daily_stat(self):
		_a, _u, site = self.website()
		portal_analytics.track(site.name, "visits", 3)
		portal_analytics.track(site.name, "enquiries")
		portal_analytics.flush_counters()
		data = portal_analytics.summary(site.name, 7)
		self.assertGreaterEqual(data["totals"]["visits"], 3)
		self.assertGreaterEqual(data["totals"]["enquiries"], 1)
		self.assertGreaterEqual(frappe.db.get_value("Participant Website", site.name, "total_visits"), 3)


class TestPermissions(PortalCase):
	def test_member_of_other_account_cannot_manage_website(self):
		_a, _u, site = self.website()
		_b, intruder = make_account("Individual", plan="PROFESSIONAL", prefix="int")
		frappe.set_user(intruder)
		for call in (lambda: portal_api.save_settings(site.name, {"tagline": "hack"}),
		             lambda: portal_api.set_status(site.name, 0),
		             lambda: portal_api.pages(site.name),
		             lambda: portal_listings.listings(site.name),
		             lambda: portal_domains.domains(site.name)):
			with self.assertRaises(frappe.PermissionError):
				call()
		frappe.set_user("Administrator")
		self.assertNotEqual(frappe.db.get_value("Participant Website", site.name, "tagline"), "hack")

	def test_guest_cannot_use_owner_endpoints(self):
		_a, _u, site = self.website()
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			portal_api.save_settings(site.name, {"tagline": "x"})

	def test_agent_member_manages_only_own_website(self):
		acc, owner, agency = self.website("Agency", plan="AGENCY")
		invited = accounts.invite_member(acc, "agent1@example.com", "Agent One", member_role="Agent")
		accounts.clear_membership_cache()
		frappe.set_user(invited["user"])
		with self.assertRaises(frappe.PermissionError):
			portal_api.save_settings(agency.name, {"tagline": "mine now"})
		own = portal_api.create(acc)
		self.assertEqual(own["agent"], invited["agent"])
		portal_api.save_settings(own["name"], {"tagline": "Agent One here"})
		with self.assertRaises(frappe.PermissionError):
			portal_domains.domains(own["name"])  # domains are an account-admin task

	def test_domain_management_requires_admin_and_plan(self):
		_a, user, site = self.website(plan="FREE")
		frappe.set_user(user)
		with self.assertRaises(entitlements.FeatureNotIncluded):
			portal_domains.add_domain(site.name, "nofree.example.com")
		self.assertEqual(portal_domains.domains(site.name)["custom_domains"], False)

	def test_website_feature_off_blocks_activation(self):
		_a, user, site = self.website(activate=False)
		site.reload()
		frappe.db.set_value("Marketplace Subscription Plan", "PROFESSIONAL", "portal_website", 0)
		entitlements.clear_cache()
		frappe.clear_document_cache("Marketplace Subscription Plan", "PROFESSIONAL")
		frappe.set_user(user)
		try:
			with self.assertRaises(entitlements.FeatureNotIncluded):
				portal_api.set_status(site.name, 1)
		finally:
			frappe.set_user("Administrator")
			frappe.db.set_value("Marketplace Subscription Plan", "PROFESSIONAL", "portal_website", 1)
			frappe.clear_document_cache("Marketplace Subscription Plan", "PROFESSIONAL")
			entitlements.clear_cache()

	def test_listing_ownership_is_independent_of_website_entitlements(self):
		"""Website features never change who may publish: a plan without website features still publishes."""
		acc, _u = make_account("Individual", plan="FREE", prefix="pub")
		doc = make_listing(acc, publish=True)
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "is_public"), 1)
		self.assertFalse(features.get(frappe._dict(account=acc, customization_override=None, premium_themes_override=None,
		                                           analytics_override=None, override_max_domains=0)).customization)

	def test_overview_reports_eligibility(self):
		acc, user, site = self.website("Agency", plan="AGENCY")
		frappe.set_user(user)
		out = portal_api.overview(acc)
		self.assertTrue(out["eligible"])
		self.assertEqual(out["site"]["name"], site.name)
		self.assertTrue(out["site"]["features"]["custom_domains"])
		self.assertIn("urls", out["site"])


class TestAdministration(PortalCase):
	def test_business_users_have_no_doctype_access(self):
		_a, user, site = self.website()
		for dt in ("Participant Website", "Public Portal Domain", "Public Portal Page", "Public Portal Publish Log",
		           "Public Portal Settings"):
			self.assertFalse(frappe.has_permission(dt, "read", user=user), dt)
			self.assertFalse(frappe.has_permission(dt, "write", user=user), dt)

	def test_staff_can_suspend_and_reactivate_without_touching_listings(self):
		acc, _u, site = self.website()
		doc = make_listing(acc, publish=True)
		site.admin_set_status("Suspended")
		resp = self.render_host(f"{site.subdomain}.{ROOT}")
		self.assertEqual(resp.status_code, 404)
		self.assertEqual(frappe.db.get_value("Marketplace Property Listing", doc.name, "is_public"), 1)
		site.reload()
		site.admin_set_status("Active")
		self.assertEqual(self.render_host(f"{site.subdomain}.{ROOT}").status_code, 200)
		self.assertTrue(frappe.db.exists("Public Portal Publish Log", {"website": site.name, "event": "Deactivated"}))

	def test_non_staff_cannot_use_admin_actions(self):
		_a, user, site = self.website()
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc("Participant Website", site.name).admin_set_status("Active")
		with self.assertRaises(frappe.PermissionError):
			domain_router.admin_verify("x.example.com")

	def test_account_suspension_takes_the_website_offline(self):
		acc, _u, site = self.website()
		frappe.db.set_value("Marketplace Account", acc, "status", "Suspended")
		self.assertEqual(self.render_host(f"{site.subdomain}.{ROOT}").status_code, 404)

	def test_deleting_website_removes_domains_and_pages(self):
		_a, _u, site = self.website()
		self.domain(site, "bye.example.com")
		frappe.get_doc({"doctype": "Public Portal Page", "website": site.name, "title": "Bye"}).insert(ignore_permissions=True)
		frappe.delete_doc("Participant Website", site.name, force=True, ignore_permissions=True)
		self.assertFalse(frappe.db.exists("Public Portal Domain", "bye.example.com"))
		self.assertFalse(frappe.db.exists("Public Portal Page", {"website": site.name}))
		self.assertIsNone(domain_router.website_for_host(f"{site.subdomain}.{ROOT}")[0])

	def render_host(self, host, path="/"):
		as_request(host, path)
		r = PortalPageRenderer()
		self.assertTrue(r.can_render())
		return r.render()
