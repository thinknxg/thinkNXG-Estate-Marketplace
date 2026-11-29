#!/usr/bin/env python3
"""Browser walk-through of the public marketplace and the portal (Playwright, Chromium).

    python3 scripts/browser/walkthrough.py http://market.test:8000 out/ demo.agency@example.com 'password'

Checks that each step renders its key element, records JavaScript errors and failed requests,
and saves desktop and mobile screenshots. Exit code is non-zero when any step fails.
"""

import json
import sys

from playwright.sync_api import sync_playwright

BASE, OUT = sys.argv[1].rstrip("/"), sys.argv[2]
USER, PASSWORD = (sys.argv[3], sys.argv[4]) if len(sys.argv) > 4 else (None, None)
results, errors = [], []


def step(name, fn):
	try:
		fn()
		results.append((name, "pass", ""))
	except Exception as e:  # noqa: BLE001 - report every failure
		results.append((name, "FAIL", str(e)[:300]))


BLANK_TILE = bytes.fromhex(
	"89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c636060606000000005"
	"0001a5f645400000000049454e44ae426082")


def offline_tiles(context):
	"""Map tiles come from an external tile server; the test serves blank tiles instead so it
	does not depend on outside network access."""
	context.route("**/{tile.openstreetmap.org,*.tile.openstreetmap.org}/**",
	              lambda route: route.fulfill(status=200, content_type="image/png", body=BLANK_TILE))


def watch(page):
	page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
	page.on("console", lambda m: m.type == "error" and "favicon" not in m.text and errors.append(f"{page.url}: {m.text}"))


with sync_playwright() as p:
	browser = p.chromium.launch()
	desk = browser.new_context(viewport={"width": 1440, "height": 900})
	offline_tiles(desk)
	page = desk.new_page()
	watch(page)

	def home():
		page.goto(BASE + "/", wait_until="networkidle")
		assert page.locator(".mp-hero h1").is_visible()
		assert page.locator(".mp-card").count() >= 4, "featured / recent cards missing"
		page.screenshot(path=f"{OUT}/01-home.png", full_page=True)

	def autocomplete_and_search():
		page.goto(BASE + "/", wait_until="networkidle")
		page.click(".mp-tab[data-purpose=rent]")
		page.fill("#hero-q", "Muscat")
		page.wait_for_selector(".mp-ac-list.is-open .mp-ac-item[data-i]")
		page.click(".mp-ac-list .mp-ac-item[data-i='0']")
		page.click(".mp-searchbox button[type=submit]")
		page.wait_for_url("**/rent/oman/muscat**")
		assert page.locator(".mp-results-head h1").inner_text().lower().startswith("properties for rent in muscat")
		assert page.locator(".mp-card").count() >= 3
		page.screenshot(path=f"{OUT}/02-search-rent-muscat.png", full_page=True)

	def filters():
		page.goto(BASE + "/rent/oman/muscat", wait_until="networkidle")
		page.click("[data-mp-seg=bedrooms] button[data-v='2']")
		page.wait_for_url("**bedrooms=2**")
		titles = page.locator(".mp-card").count()
		assert titles >= 1
		page.select_option("[data-mp-sort]", "price_desc")
		page.wait_for_url("**sort=price_desc**")

	def list_and_map():
		page.goto(BASE + "/buy?view=list", wait_until="networkidle")
		assert page.locator(".mp-results.is-list").count() == 1
		page.goto(BASE + "/search?view=map", wait_until="networkidle")
		page.wait_for_selector(".mp-pin", timeout=15000)
		assert page.locator(".mp-pin").count() >= 5
		page.screenshot(path=f"{OUT}/03-map-search.png")

	def detail():
		page.goto(BASE + "/rent/oman/muscat", wait_until="networkidle")
		href = page.locator(".mp-card .mp-card-link").first.get_attribute("href")
		page.goto(BASE + href, wait_until="networkidle")
		assert page.locator(".mp-detail-head h1").is_visible()
		assert page.locator("script[type='application/ld+json']").count() >= 1
		page.click(".mp-gallery a[data-index='0']")
		assert page.locator("#mp-lightbox.is-open").is_visible()
		page.keyboard.press("Escape")
		page.screenshot(path=f"{OUT}/04-listing-detail.png", full_page=True)

	def enquiry():
		page.wait_for_timeout(3200)  # the form's time trap
		form = page.locator("[data-mp-enquiry]").first
		form.locator("[name=full_name]").fill("Browser Test Visitor")
		form.locator("[name=email]").fill("browser.visitor@example.com")
		form.locator("[name=phone]").fill("+96899001122")
		form.locator("[name=message]").fill("Is the apartment available next month?")
		form.locator("[name=consent]").check()
		form.locator("button[type=submit]").click()
		page.wait_for_selector("[data-mp-result].ok", timeout=10000)

	def viewing():
		page.click("[data-mp-leadtab='Viewing Request']")
		page.wait_for_timeout(3200)
		form = page.locator("[data-mp-enquiry]").first
		form.locator("[name=full_name]").fill("Viewing Tester")
		form.locator("[name=email]").fill("viewing.tester@example.com")
		form.locator("[name=preferred_date]").fill("2030-01-15")
		form.locator("[name=consent]").check()
		form.locator("button[type=submit]").click()
		page.wait_for_selector("[data-mp-result].ok", timeout=10000)

	def compare():
		page.goto(BASE + "/buy", wait_until="networkidle")
		for i in range(2):
			page.locator("[data-mp-compare]").nth(i).click()
		assert page.locator("#mp-tray.is-open").is_visible()
		page.click("#mp-tray-go")
		page.wait_for_selector(".mp-compare-table")
		page.screenshot(path=f"{OUT}/05-compare.png", full_page=True)

	def pages():
		for path, sel in (("/pricing", ".mp-plan"), ("/new-projects", ".mp-card"), ("/agencies", ".mp-profilecard"),
		                  ("/agents", ".mp-profilecard"), ("/list-your-property", ".mp-step"), ("/register", "[data-mp-register]")):
			page.goto(BASE + path, wait_until="networkidle")
			assert page.locator(sel).count() >= 1, path
		page.goto(BASE + "/pricing", wait_until="networkidle")
		page.screenshot(path=f"{OUT}/06-pricing.png", full_page=True)
		page.goto(BASE + "/new-projects", wait_until="networkidle")
		page.click(".mp-card")
		page.wait_for_selector(".mp-detail-head h1")
		page.screenshot(path=f"{OUT}/07-project.png", full_page=True)
		page.goto(BASE + "/agencies", wait_until="networkidle")
		page.click(".mp-profilecard")
		page.wait_for_selector(".mp-pagehead h1")
		page.screenshot(path=f"{OUT}/08-agency-profile.png", full_page=True)

	def arabic():
		ar = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ar")
		offline_tiles(ar)
		ar.add_cookies([{"name": "preferred_language", "value": "ar", "url": BASE}])
		pg = ar.new_page()
		watch(pg)
		pg.goto(BASE + "/", wait_until="networkidle")
		assert pg.locator("html").get_attribute("dir") == "rtl", "RTL not applied"
		pg.screenshot(path=f"{OUT}/09-home-arabic-rtl.png", full_page=True)
		ar.close()

	def mobile():
		mob = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
		                          device_scale_factor=2)
		offline_tiles(mob)
		pg = mob.new_page()
		watch(pg)
		pg.goto(BASE + "/", wait_until="networkidle")
		pg.screenshot(path=f"{OUT}/10-mobile-home.png", full_page=True)
		pg.goto(BASE + "/rent/oman/muscat", wait_until="networkidle")
		pg.click("[data-mp-filters-open]")
		assert pg.locator("#mp-filters.is-open").is_visible()
		pg.screenshot(path=f"{OUT}/11-mobile-filters.png")
		pg.click("[data-mp-filters-close]")
		href = pg.locator(".mp-card .mp-card-link").first.get_attribute("href")
		pg.goto(BASE + href, wait_until="networkidle")
		assert pg.locator(".mp-mobilebar").is_visible()
		pg.screenshot(path=f"{OUT}/12-mobile-listing.png", full_page=True)
		width = pg.evaluate("document.documentElement.scrollWidth")
		assert width <= 392, f"horizontal overflow on mobile ({width}px)"
		mob.close()

	def portal():
		if not USER:
			return
		page.goto(BASE + "/login", wait_until="networkidle")
		page.fill("#login_email", USER)
		page.fill("#login_password", PASSWORD)
		page.press("#login_password", "Enter")
		page.wait_for_timeout(2500)
		for section, sel in (("overview", ".mp-kpis"), ("listings", ".mp-table"), ("leads", ".mp-main h1"),
		                     ("analytics", ".mp-kpis"), ("promote", "[data-promo]"), ("billing", ".mp-plans"),
		                     ("team", "[data-invite]"), ("integrations", ".mp-main h1"), ("profile", "[data-prof]")):
			page.goto(BASE + "/portal/" + section, wait_until="networkidle")
			page.wait_for_selector(sel, timeout=15000)
			page.screenshot(path=f"{OUT}/portal-{section}.png", full_page=True)
		page.goto(BASE + "/portal/listings/new", wait_until="networkidle")
		page.wait_for_selector("[data-lf]")
		page.screenshot(path=f"{OUT}/portal-listing-form.png", full_page=True)
		# wishlist round trip as a signed-in user
		page.goto(BASE + "/buy", wait_until="networkidle")
		heart = page.locator("[data-mp-save]").first
		if "is-on" not in (heart.get_attribute("class") or ""):
			heart.click()
			page.wait_for_function("document.querySelector('[data-mp-save]').classList.contains('is-on')")
		page.goto(BASE + "/portal/saved", wait_until="networkidle")
		page.wait_for_selector(".mp-card")

	for name, fn in (("home", home), ("autocomplete and search", autocomplete_and_search), ("filters and sort", filters),
	                 ("list and map views", list_and_map), ("listing detail and gallery", detail), ("enquiry", enquiry),
	                 ("viewing request", viewing), ("compare", compare), ("content pages", pages),
	                 ("Arabic RTL", arabic), ("mobile", mobile), ("portal", portal)):
		step(name, fn)
	browser.close()

ok = all(r[1] == "pass" for r in results)
for r in results:
	print(f"{r[1]:5} {r[0]}" + (f"  — {r[2]}" if r[2] else ""))
print(f"JavaScript errors: {len(errors)}")
for e in errors[:20]:
	print("  ", e)
with open(f"{OUT}/results.json", "w") as fh:
	json.dump({"steps": results, "js_errors": errors}, fh, indent=1)
sys.exit(0 if ok and not errors else 1)
