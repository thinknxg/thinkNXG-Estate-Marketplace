"""Demo data for evaluation sites (never run on production).

    bench --site SITE execute thinknxg_estate_marketplace.setup.demo.load

Creates an agency, a developer with a project, an individual owner, an ERP customer account,
agents, about thirty listings across several countries with generated illustrative photos,
promotions and verification. Everything is tagged "[Demo]" in internal notes and can be removed
with `thinknxg_estate_marketplace.setup.demo.remove`.
"""

import io
import random

import frappe
from frappe.utils import add_days, nowdate

from thinknxg_estate_marketplace.services import accounts, entitlements, listings, promotions, subscriptions

TAG = "[Demo]"

PALETTES = [((126, 182, 230), (247, 214, 170)), ((90, 140, 200), (250, 200, 160)), ((60, 90, 150), (240, 150, 110)),
            ((150, 200, 235), (235, 240, 245)), ((40, 60, 110), (230, 120, 90))]


def photo(seed, kind="tower"):
	"""An illustrative property image: sky gradient, sun, buildings with lit windows, palms."""
	from PIL import Image, ImageDraw, ImageFilter
	rnd = random.Random(seed)
	w, h = 1280, 860
	top, bottom = PALETTES[seed % len(PALETTES)]
	img = Image.new("RGB", (w, h))
	d = ImageDraw.Draw(img)
	for y in range(h):
		t = y / h
		d.line([(0, y), (w, y)], fill=tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3)))
	d.ellipse([w * .72, h * .12, w * .72 + 120, h * .12 + 120], fill=(255, 236, 196))
	ground = int(h * .78)
	for _i in range(rnd.randint(3, 6)):
		bw = rnd.randint(140, 300)
		bx = rnd.randint(-40, w - 100)
		bh = rnd.randint(200, 520) if kind == "tower" else rnd.randint(140, 240)
		shade = rnd.randint(40, 90)
		d.rectangle([bx, ground - bh, bx + bw, ground], fill=(shade, shade + 15, shade + 40))
		for wy in range(ground - bh + 20, ground - 20, 34):
			for wx in range(bx + 16, bx + bw - 20, 30):
				lit = rnd.random() > .45
				d.rectangle([wx, wy, wx + 14, wy + 20], fill=(255, 214, 140) if lit else (shade + 30, shade + 45, shade + 80))
	if kind == "villa":
		vx, vy = int(w * .25), ground - 230
		d.rectangle([vx, vy, vx + 620, ground], fill=(244, 236, 222))
		d.polygon([(vx - 30, vy), (vx + 310, vy - 120), (vx + 650, vy)], fill=(176, 108, 74))
		for i in range(4):
			d.rectangle([vx + 50 + i * 145, vy + 50, vx + 140 + i * 145, vy + 150], fill=(120, 170, 200))
		d.rectangle([vx + 280, ground - 110, vx + 340, ground], fill=(110, 80, 60))
	d.rectangle([0, ground, w, h], fill=(214, 200, 170) if kind == "villa" else (90, 110, 120))
	for px in (rnd.randint(30, 200), rnd.randint(w - 260, w - 60)):
		d.line([(px, ground), (px + 12, ground - 200)], fill=(92, 70, 50), width=12)
		for a in range(6):
			d.ellipse([px - 70 + a * 8, ground - 230 + a * 3, px + 90 - a * 8, ground - 180 + a * 2], fill=(46, 120, 80))
	img = img.filter(ImageFilter.GaussianBlur(.6))
	buf = io.BytesIO()
	img.save(buf, "JPEG", quality=82)
	return buf.getvalue()


def _user(email, name):
	return accounts.ensure_website_user(email, name, send_welcome=False)


def _account(email, name, kind, plan=None, verified=False, about=None, phone="+96890000000"):
	existing = frappe.db.get_value("Marketplace Account", {"account_name": name})
	if existing:
		return existing
	user = _user(email, name)
	acc = accounts.create_account(user, name, kind, country="Oman", phone=phone, email=email)
	frappe.db.set_value("Marketplace Account", acc, {"about": about or f"<p>{name} — {TAG}</p>",
	                                                 "internal_notes": TAG, "whatsapp": phone, "website": "https://thinknxg.com"})
	if plan:
		subscriptions.activate(acc, plan, "Annual", price=0, allow_trial=False)
	if verified:
		frappe.db.set_value("Marketplace Account", acc, {"verification_status": "Verified", "is_trusted": 1})
	return acc


def _attach(doc, seed, kind, n=4):
	from thinknxg_estate_marketplace.services.media import save_upload
	for i in range(n):
		url = save_upload(doc.doctype, doc.name, photo(seed * 10 + i, kind), f"demo-{doc.name}-{i}.jpg")
		doc.append("images", {"image": url, "processing_status": "Pending", "is_cover": 1 if i == 0 else 0})


LISTINGS = [
	# title, category, txn, path, beds, baths, area, price, currency, period, lat, lng, kind
	("Sea-view two bedroom apartment in Qurum", "Apartment", "Rent", "oman/muscat/qurum", 2, 2, 135, 650, "OMR", "Per Month", 23.6170, 58.4860, "tower"),
	("Modern studio near the Al Khuwair business district", "Studio", "Rent", "oman/muscat/al-khuwair", 0, 1, 48, 260, "OMR", "Per Month", 23.5960, 58.4380, "tower"),
	("Family villa with private pool in Al Mouj", "Villa", "Sale", "oman/muscat/al-mouj", 4, 5, 420, 310000, "OMR", "Total", 23.6335, 58.2790, "villa"),
	("Three bedroom townhouse with garden in Madinat Al Sultan Qaboos", "Townhouse", "Rent", "oman/muscat/madinat-al-sultan-qaboos", 3, 3, 240, 900, "OMR", "Per Month", 23.6012, 58.4012, "villa"),
	("Grade A office floor in Al Khuwair", "Office", "Lease", "oman/muscat/al-khuwair", 0, 2, 520, 4200, "OMR", "Per Month", 23.5933, 58.4301, "tower"),
	("Retail shop on a busy Ruwi high street", "Retail Shop", "Rent", "oman/muscat/ruwi", 0, 1, 85, 700, "OMR", "Per Month", 23.5880, 58.5440, "tower"),
	("Penthouse with panoramic sea views, Al Mouj", "Penthouse", "Sale", "oman/muscat/al-mouj", 3, 4, 310, 245000, "OMR", "Total", 23.6312, 58.2861, "tower"),
	("Warehouse with loading bay near Bausher", "Warehouse", "Lease", "oman/muscat/bausher", 0, 1, 1800, 2100, "OMR", "Per Month", 23.5620, 58.4033, "tower"),
	("Residential plot in Seeb, ready to build", "Residential Plot", "Sale", "oman/seeb", 0, 0, 0, 42000, "OMR", "Total", 23.6702, 58.1903, "villa"),
	("Furnished one bedroom in Al Ghubrah", "Apartment", "Rent", "oman/muscat/al-ghubrah", 1, 1, 78, 380, "OMR", "Per Month", 23.5915, 58.3920, "tower"),
	("Short-stay apartment by Salalah beach", "Apartment", "Rent", "oman/salalah", 2, 2, 110, 45, "OMR", "Per Night", 17.0151, 54.0924, "tower"),
	("Marina-view one bedroom in Dubai Marina", "Apartment", "Rent", "united-arab-emirates/dubai/dubai-marina", 1, 2, 82, 115000, "AED", "Per Year", 25.0805, 55.1403, "tower"),
	("Downtown Dubai two bedroom with Burj views", "Apartment", "Sale", "united-arab-emirates/dubai/downtown-dubai", 2, 3, 128, 3450000, "AED", "Total", 25.1972, 55.2744, "tower"),
	("Signature villa on Palm Jumeirah", "Villa", "Sale", "united-arab-emirates/dubai/palm-jumeirah", 5, 6, 650, 24500000, "AED", "Total", 25.1124, 55.1390, "villa"),
	("Business Bay office with canal view", "Office", "Lease", "united-arab-emirates/dubai/business-bay", 0, 2, 210, 260000, "AED", "Per Year", 25.1850, 55.2650, "tower"),
	("JVC townhouse, three bedrooms and a maid's room", "Townhouse", "Rent", "united-arab-emirates/dubai/jumeirah-village-circle", 3, 4, 220, 165000, "AED", "Per Year", 25.0606, 55.2097, "villa"),
	("Al Reem Island apartment with sea view", "Apartment", "Rent", "united-arab-emirates/abu-dhabi/al-reem-island", 2, 3, 120, 120000, "AED", "Per Year", 24.4990, 54.4060, "tower"),
	("Olaya high-rise apartment, two bedrooms", "Apartment", "Rent", "saudi-arabia/riyadh/al-olaya", 2, 2, 140, 85000, "SAR", "Per Year", 24.6907, 46.6851, "tower"),
	("Al Malqa family villa", "Villa", "Sale", "saudi-arabia/riyadh/al-malqa", 5, 6, 480, 3900000, "SAR", "Total", 24.8100, 46.6100, "villa"),
	("Sea-facing three bedroom in Bandra West", "Apartment", "Sale", "india/mumbai/bandra-west", 3, 3, 150, 68000000, "INR", "Total", 19.0596, 72.8295, "tower"),
	("Two bedroom flat in Powai with lake view", "Apartment", "Rent", "india/mumbai/powai", 2, 2, 95, 65000, "INR", "Per Month", 19.1176, 72.9060, "tower"),
	("Co-working desks in Koramangala", "Co-working Space", "Rent", "india/bengaluru/koramangala", 0, 2, 400, 12000, "INR", "Per Month", 12.9352, 77.6245, "tower"),
	("Whitefield independent house with garden", "Independent House", "Sale", "india/bengaluru/whitefield", 4, 4, 280, 32000000, "INR", "Total", 12.9698, 77.7500, "villa"),
	("Canary Wharf one bedroom apartment", "Apartment", "Rent", "united-kingdom/london/canary-wharf", 1, 1, 52, 2600, "GBP", "Per Month", 51.5054, -0.0235, "tower"),
	("Kensington period townhouse", "Townhouse", "Sale", "united-kingdom/london/kensington", 4, 3, 230, 3850000, "GBP", "Total", 51.4991, -0.1938, "villa"),
]


def load():
	frappe.flags.in_demo = True
	agency = _account("demo.agency@example.com", "Gulf Horizon Realty", "Agency", plan="AGENCY", verified=True,
	                  about="<p>Gulf Horizon Realty markets homes and commercial space across Oman and the UAE.</p>")
	developer = _account("demo.developer@example.com", "Azure Coast Developments", "Developer", plan="ENTERPRISE",
	                     verified=True, about="<p>Waterfront communities with resort-style amenities.</p>")
	owner = _account("demo.owner@example.com", "Salim Al Harthy", "Individual",
	                 about="<p>Private owner letting a family apartment.</p>")
	erp = _account("demo.erp@example.com", "Muscat Property Management Co.", "ERP Customer", plan="ERP_CONNECT",
	               verified=True)
	frappe.db.set_value("Marketplace Account", owner, "is_trusted", 1)
	agents = []
	for name, title in (("Aisha Al Balushi", "Senior Property Consultant"), ("Rahul Menon", "Leasing Manager"),
	                    ("Fatma Al Lawati", "Commercial Specialist")):
		existing = frappe.db.get_value("Marketplace Agent", {"account": agency, "full_name": name})
		if not existing:
			existing = accounts.invite_member(agency, f"demo.{name.split()[0].lower()}@example.com", name, "Agent",
			                                  phone="+968900001" + str(len(agents)), designation=title)["agent"]
			frappe.db.set_value("Marketplace Agent", existing, {"verification_status": "Verified",
			                                                    "languages": "English, Arabic",
			                                                    "years_experience": 6 + len(agents)})
		agents.append(existing)
	frappe.db.set_single_value("Marketplace Settings", "require_moderation", 0)
	frappe.clear_document_cache("Marketplace Settings", "Marketplace Settings")
	amenities = frappe.get_all("Marketplace Amenity", pluck="name")
	created = []
	for i, (title, cat, txn, path, beds, baths, area, price, cur, period, lat, lng, kind) in enumerate(LISTINGS):
		if frappe.db.exists("Marketplace Property Listing", {"title": title}):
			continue
		loc = frappe.db.get_value("Marketplace Location", {"path": path})
		if not loc:
			continue
		acc = owner if i == 9 else (erp if i in (3, 5) else agency)
		doc = frappe.get_doc({
			"doctype": "Marketplace Property Listing", "account": acc, "agent": agents[i % 3] if acc == agency else None,
			"status": "Draft", "title": title, "category": cat, "transaction_type": txn,
			"rental_term": "Short Term" if period == "Per Night" else "", "price": price, "currency": cur,
			"price_period": period, "location": loc, "latitude": lat, "longitude": lng, "hide_exact_location": i % 2,
			"bedrooms": beds, "bathrooms": baths, "built_up_area": area or None, "plot_area": 600 if kind == "villa" else None,
			"area_unit": "sqm", "furnishing": ["Unfurnished", "Semi Furnished", "Fully Furnished"][i % 3],
			"parking_spaces": 1 + i % 3, "completion_status": "Off-Plan" if i == 6 else "Ready",
			"balcony": i % 2, "swimming_pool": 1 if kind == "villa" or i % 3 == 0 else 0, "garden": 1 if kind == "villa" else 0,
			"pet_friendly": i % 4 == 0, "service_charge": round(price * .02, 2) if txn == "Sale" else 0,
			"description": f"<p>{title}. Bright, well maintained and close to schools, shopping and main roads. "
			               f"Viewings can be arranged at short notice.</p><p>{TAG}</p>",
			"amenities": [{"amenity": a} for a in random.Random(i).sample(amenities, 6)],
			"translations": [{"language": "ar", "title": f"عقار مميز — {title}"}] if i % 4 == 0 else [],
		})
		doc.insert(ignore_permissions=True)
		_attach(doc, i + 1, kind)
		doc.save(ignore_permissions=True)
		entitlements.clear_cache(acc)
		listings.submit(doc)
		created.append(doc.name)
	frappe.db.set_single_value("Marketplace Settings", "require_moderation", 1)
	frappe.clear_document_cache("Marketplace Settings", "Marketplace Settings")
	from thinknxg_estate_marketplace.services import media
	for name in created:
		media.process_listing(name)
	# a pending listing for the moderation queue
	if not frappe.db.exists("Marketplace Property Listing", {"title": "Garden apartment awaiting review in Qurum"}):
		doc = frappe.get_doc({"doctype": "Marketplace Property Listing", "account": owner, "status": "Draft",
		                      "title": "Garden apartment awaiting review in Qurum", "category": "Apartment",
		                      "transaction_type": "Rent", "price": 520, "currency": "OMR", "price_period": "Per Month",
		                      "location": frappe.db.get_value("Marketplace Location", {"path": "oman/muscat/qurum"}),
		                      "bedrooms": 2, "bathrooms": 2, "built_up_area": 120,
		                      "description": f"<p>Ground floor apartment with a small garden. {TAG}</p>"})
		doc.insert(ignore_permissions=True)
		frappe.db.set_value("Marketplace Account", owner, "is_trusted", 0)
	# project
	if not frappe.db.exists("Marketplace Project", {"project_name": "Azure Bay Residences"}):
		proj = frappe.get_doc({
			"doctype": "Marketplace Project", "project_name": "Azure Bay Residences", "account": developer,
			"project_status": "Under Construction", "status": "Published",
			"location": frappe.db.get_value("Marketplace Location", {"path": "oman/muscat/al-mouj"}),
			"starting_price": 98000, "currency": "OMR", "launch_date": add_days(nowdate(), -90),
			"handover_date": add_days(nowdate(), 540), "total_units": 220, "available_units": 64,
			"payment_plan": "10% on booking\n50% during construction\n40% on handover",
			"description": f"<p>A waterfront community of apartments and townhouses with a beach club. {TAG}</p>",
			"unit_types": [{"category": "Apartment", "bedrooms": 1, "area_from": 70, "area_to": 85, "price_from": 98000,
			                "available_units": 30},
			               {"category": "Apartment", "bedrooms": 2, "area_from": 110, "area_to": 135, "price_from": 145000,
			                "available_units": 22},
			               {"category": "Townhouse", "bedrooms": 3, "area_from": 210, "area_to": 240, "price_from": 260000,
			                "available_units": 12}],
		})
		proj.insert(ignore_permissions=True)
		_attach(proj, 99, "tower", 3)
		proj.save(ignore_permissions=True)
		media.process_listing(proj.name, "Marketplace Project")
	# promotions
	agency_listings = frappe.get_all("Marketplace Property Listing", filters={"account": agency, "is_public": 1},
	                                 pluck="name", order_by="creation asc")
	entitlements.add_credits(agency, 40, "Admin Grant", remarks=TAG)
	for name, package in zip(agency_listings, ("Spotlight Listing - 7 Days", "Homepage Featured - 7 Days",
	                                           "Premium Listing - 30 Days", "Featured Listing - 30 Days",
	                                           "Homepage Featured - 7 Days", "Featured Listing - 15 Days")):
		if not frappe.db.exists("Marketplace Promotion", {"subject": name, "status": "Active"}):
			promotions.buy_with_credits(agency, "Marketplace Property Listing", name, package)
	promotions.buy_with_credits(agency, "Marketplace Account", agency, "Featured Agency - 30 Days")
	frappe.db.commit()
	frappe.cache.delete_value("mp_home_sections")
	from thinknxg_estate_marketplace.services import search
	search.invalidate_cache()
	return {"listings": len(created)}


def remove():
	"""Delete demo records (listings, projects, accounts tagged [Demo])."""
	frappe.flags.mp_allow_delete = True
	accs = frappe.get_all("Marketplace Account", filters={"internal_notes": ["like", f"%{TAG}%"]}, pluck="name")
	for dt in ("Marketplace Promotion", "Marketplace Featured Credit Entry", "Marketplace Lead", "Marketplace Viewing",
	           "Marketplace Listing Stat", "Marketplace Property Listing", "Marketplace Project", "Marketplace Agent",
	           "Marketplace Subscription", "Marketplace Order", "Marketplace Invoice"):
		for name in frappe.get_all(dt, filters={"account": ["in", accs or ["-"]]}, pluck="name"):
			frappe.delete_doc(dt, name, force=True, ignore_permissions=True)
	for acc in accs:
		frappe.delete_doc("Marketplace Account", acc, force=True, ignore_permissions=True)
	frappe.db.commit()
