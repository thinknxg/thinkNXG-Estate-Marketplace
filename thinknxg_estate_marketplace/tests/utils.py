"""Test fixtures shared by the marketplace test modules."""

import frappe
from frappe.utils import random_string

def png(seed=0, size=64):
	"""A small, distinct PNG (different seeds give different perceptual hashes)."""
	import io
	import random

	from PIL import Image
	rnd = random.Random(seed)
	img = Image.new("RGB", (size, size))
	img.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(size * size)])
	buf = io.BytesIO()
	img.save(buf, "PNG")
	return buf.getvalue()


def make_user(prefix="mp"):
	email = f"{prefix}.{random_string(8).lower()}@example.com"
	from thinknxg_estate_marketplace.services.accounts import ensure_website_user
	return ensure_website_user(email, f"{prefix.title()} Tester", send_welcome=False)


def make_account(account_type="Individual", plan=None, prefix="acc"):
	from thinknxg_estate_marketplace.services import accounts, subscriptions
	user = make_user(prefix)
	name = accounts.create_account(user, f"{prefix.title()} {random_string(5)}", account_type, country="Oman",
	                               phone="+96890000000", email=user)
	if plan:
		subscriptions.activate(name, plan, "Monthly", price=0, allow_trial=False)
	accounts.clear_membership_cache()
	return name, user


def location(path="oman/muscat/al-khuwair"):
	return frappe.db.get_value("Marketplace Location", {"path": path})


def attach_image(doc, seed=0):
	from thinknxg_estate_marketplace.services.media import save_upload
	url = save_upload(doc.doctype, doc.name, png(seed), f"photo{seed}.png")
	doc.append("images", {"image": url, "processing_status": "Pending"})
	return url


def make_listing(account, title=None, price=500, currency="OMR", transaction_type="Rent", category="Apartment",
                 path="oman/muscat/al-khuwair", bedrooms=2, publish=False, image_seed=None, **extra):
	doc = frappe.get_doc({
		"doctype": "Marketplace Property Listing", "account": account, "status": "Draft",
		"title": title or f"Bright {bedrooms} bedroom apartment {random_string(4)}", "transaction_type": transaction_type,
		"category": category, "price": price, "currency": currency,
		"price_period": "Per Month" if transaction_type != "Sale" else "Total", "location": location(path),
		"bedrooms": bedrooms, "bathrooms": 2, "built_up_area": 120, "area_unit": "sqm",
		"description": "A well kept apartment close to shops, schools and the beach. Ready to move in.",
		**extra,
	})
	doc.insert(ignore_permissions=True)
	attach_image(doc, seed=image_seed if image_seed is not None else abs(hash(doc.name)) % 100000)
	doc.save(ignore_permissions=True)
	if publish:
		from thinknxg_estate_marketplace.services import listings
		frappe.db.set_single_value("Marketplace Settings", "require_moderation", 0)
		frappe.clear_document_cache("Marketplace Settings", "Marketplace Settings")
		listings.submit(doc)
		frappe.db.set_single_value("Marketplace Settings", "require_moderation", 1)
		frappe.clear_document_cache("Marketplace Settings", "Marketplace Settings")
	return doc


class FakeResponse:
	def __init__(self, status=200, body=None, headers=None):
		self.status_code = status
		self._body = body or {}
		self.headers = headers or {"content-type": "application/json"}
		self.text = frappe.as_json(self._body)

	def json(self):
		return self._body
