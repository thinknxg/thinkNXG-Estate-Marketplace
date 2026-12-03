"""Orders, pricing, coupons, tax, fulfilment and invoices.

An order is priced entirely on the server from plan / package / credit-pack records; the client
only says what it wants. Fulfilment is idempotent: the order row is locked and `fulfilled` is
checked, so a payment webhook and the buyer's return redirect arriving together activate the
subscription once.
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, getdate, now_datetime, nowdate

from thinknxg_estate_marketplace.services import entitlements
from thinknxg_estate_marketplace.services.i18n import currency_precision


def _round(value, currency):
	return round(flt(value), currency_precision(currency))


def price_items(account, items, currency=None):
	country = frappe.db.get_value("Marketplace Account", account, "country")
	priced, order_currency = [], currency
	for item in items or []:
		kind = item.get("item_type")
		row = {"item_type": kind, "qty": max(cint(item.get("qty")) or 1, 1)}
		if kind == "Subscription Plan":
			from thinknxg_estate_marketplace.services.subscriptions import plan_price
			plan = frappe.get_cached_doc("Marketplace Subscription Plan", item.get("plan"))
			if not plan.is_active:
				frappe.throw(_("This plan is no longer offered."))
			_check_audience(account, plan)
			cycle = item.get("billing_cycle") or "Monthly"
			rate, cur = plan_price(plan.name, cycle, order_currency, country)
			row.update(plan=plan.name, billing_cycle=cycle, rate=rate, qty=1,
			           description=_("{0} plan, {1} billing").format(plan.plan_name, _(cycle).lower()))
		elif kind == "Promotion Package":
			pkg = frappe.get_cached_doc("Marketplace Promotion Package", item.get("package"))
			if not pkg.is_active:
				frappe.throw(_("This promotion package is no longer offered."))
			from thinknxg_estate_marketplace.services.promotions import _check_subject
			_check_subject(account, item.get("subject_type"), item.get("subject"), pkg.placement)
			rate, cur = flt(pkg.price), pkg.currency
			row.update(package=pkg.name, subject_type=item.get("subject_type"), subject=item.get("subject"),
			           target_location=item.get("target_location"), target_category=item.get("target_category"),
			           qty=1, rate=rate, description=f"{pkg.package_name} · {item.get('subject')}")
		elif kind == "Credit Pack":
			pack = frappe.get_cached_doc("Marketplace Credit Pack", item.get("credit_pack"))
			if not pack.is_active:
				frappe.throw(_("This credit pack is no longer offered."))
			rate, cur = flt(pack.price), pack.currency
			row.update(credit_pack=pack.name, rate=rate, description=_("{0} featured credits").format(pack.credits))
		elif kind == "Listing Renewal":
			from thinknxg_estate_marketplace.services.listings import renewal_fee
			listing = frappe.db.get_value("Marketplace Property Listing", item.get("subject"),
			                              ["account", "status", "title"], as_dict=True)
			if not listing or listing.account != account:
				frappe.throw(_("You can only renew your own listings."), frappe.PermissionError)
			if listing.status not in ("Published", "Expired"):
				frappe.throw(_("Only published or expired listings can be renewed."))
			rate, cur = renewal_fee()
			if rate <= 0:
				frappe.throw(_("Listing renewal is free; no payment is needed."))
			row.update(subject_type="Marketplace Property Listing", subject=item.get("subject"), qty=1, rate=rate,
			           description=_("Listing renewal · {0}").format(item.get("subject")))
		else:
			frappe.throw(_("Unknown item."))
		if order_currency and cur != order_currency:
			frappe.throw(_("All items in one order must be in the same currency ({0}).").format(order_currency))
		order_currency = cur
		row["amount"] = _round(flt(row["rate"]) * row["qty"], cur)
		priced.append(row)
	if not priced:
		frappe.throw(_("The order is empty."))
	return priced, order_currency


def _check_audience(account, plan):
	if plan.audience in (None, "", "Any"):
		return
	acc_type = frappe.db.get_value("Marketplace Account", account, "account_type")
	if plan.audience == "Agent" and acc_type in ("Individual", "Broker", "Agency"):
		return
	if plan.audience != acc_type:
		frappe.throw(_("{0} is for {1} accounts.").format(plan.plan_name, _(plan.audience)))


def validate_coupon(code, account, items, subtotal, currency):
	if not code:
		return None, 0
	coupon = frappe.db.get_value("Marketplace Coupon", {"coupon_code": cstr(code).strip().upper(), "is_active": 1},
	                             "*", as_dict=True) or \
		frappe.db.get_value("Marketplace Coupon", {"coupon_code": cstr(code).strip(), "is_active": 1}, "*", as_dict=True)
	if not coupon:
		frappe.throw(_("This coupon code is not valid."))
	today = getdate(nowdate())
	if coupon.valid_from and today < getdate(coupon.valid_from) or coupon.valid_upto and today > getdate(coupon.valid_upto):
		frappe.throw(_("This coupon has expired."))
	if cint(coupon.max_redemptions) and cint(coupon.redemptions) >= cint(coupon.max_redemptions):
		frappe.throw(_("This coupon has been fully redeemed."))
	used = frappe.db.count("Marketplace Order", {"account": account, "coupon": coupon.name, "status": "Paid"})
	if cint(coupon.max_per_account) and used >= cint(coupon.max_per_account):
		frappe.throw(_("You have already used this coupon."))
	kinds = {"Subscriptions": "Subscription Plan", "Promotions": "Promotion Package", "Credit Packs": "Credit Pack"}
	eligible = [i for i in items if coupon.applies_to in (None, "", "Everything") or i["item_type"] == kinds.get(
		coupon.applies_to)]
	if coupon.plan:
		eligible = [i for i in eligible if i.get("plan") == coupon.plan]
	if not eligible:
		frappe.throw(_("This coupon does not apply to these items."))
	base = sum(flt(i["amount"]) for i in eligible)
	if coupon.discount_type == "Percentage":
		discount = base * min(flt(coupon.discount_value), 100) / 100
	else:
		if coupon.currency and coupon.currency != currency:
			frappe.throw(_("This coupon is for {0} orders.").format(coupon.currency))
		discount = min(flt(coupon.discount_value), base)
	return coupon.name, _round(discount, currency)


def tax_country(account):
	"""Country whose tax rule applies to an order.

	By default it is the country of the company that runs the marketplace (Settings > Tax Country, then
	Default Country), so every order carries that company's tax. Settings can switch to the buyer's own
	country. If the company country is not set, the buyer's country is the fallback.
	"""
	s = frappe.get_cached_doc("Marketplace Settings")
	buyer = frappe.db.get_value("Marketplace Account", account, "country")
	if s.tax_basis == "Buyer account country":
		return buyer, buyer
	return (s.tax_country or s.default_country or buyer), buyer


def tax_for(account, currency, taxable):
	country, buyer = tax_country(account)
	billing_tax_id = frappe.db.get_value("Marketplace Account", account, "billing_tax_id")
	rule = frappe.db.get_value("Marketplace Tax Rule", country, ["tax_label", "rate", "reverse_charge_for_business"],
	                           as_dict=True) if country else None
	if not rule:
		return None, 0, 0
	# Reverse charge is a cross-border rule: a business in the seller's own country still pays the local tax.
	if rule.reverse_charge_for_business and billing_tax_id and (not buyer or buyer != country):
		return f"{rule.tax_label} (reverse charge)", 0, 0
	return rule.tax_label, flt(rule.rate), _round(taxable * flt(rule.rate) / 100, currency)


def create_order(account, items, coupon=None, gateway=None, order_type=None, currency=None):
	priced, cur = price_items(account, items, currency)
	subtotal = _round(sum(flt(i["amount"]) for i in priced), cur)
	coupon_name, discount = validate_coupon(coupon, account, priced, subtotal, cur)
	tax_label, tax_rate, tax = tax_for(account, cur, subtotal - discount)
	if not order_type:
		kinds = {i["item_type"] for i in priced}
		order_type = "Subscription" if "Subscription Plan" in kinds else (
			"Promotion" if "Promotion Package" in kinds else ("Renewal" if "Listing Renewal" in kinds else "Credits"))
	if gateway and not frappe.db.get_value("Marketplace Payment Gateway", gateway, "is_enabled"):
		frappe.throw(_("This payment method is not available."))
	order = frappe.get_doc({
		"doctype": "Marketplace Order", "account": account, "order_type": order_type, "status": "Pending Payment",
		"currency": cur, "items": priced, "subtotal": subtotal, "coupon": coupon_name, "discount_amount": discount,
		"tax_label": tax_label, "tax_rate": tax_rate, "tax_amount": tax,
		"grand_total": _round(subtotal - discount + tax, cur), "gateway": gateway,
		"country": frappe.db.get_value("Marketplace Account", account, "country"),
		"created_by": frappe.session.user,
	})
	order.flags.ignore_permissions = True
	order.insert(ignore_permissions=True)
	if flt(order.grand_total) <= 0:
		mark_paid(order.name, payment=None, via="Zero total")
	return order.name


def renewal_order(sub):
	from thinknxg_estate_marketplace.services.subscriptions import plan_price
	price, cur = plan_price(sub.plan, sub.billing_cycle, sub.currency,
	                        frappe.db.get_value("Marketplace Account", sub.account, "country"))
	order = create_order(sub.account, [{"item_type": "Subscription Plan", "plan": sub.plan,
	                                    "billing_cycle": sub.billing_cycle}], order_type="Renewal", currency=cur)
	frappe.db.set_value("Marketplace Order", order, "fulfillment_log", f"renews:{sub.name}")
	return order


def mark_paid(order_name, payment=None, via=None):
	"""Record payment and fulfil. Safe to call more than once."""
	frappe.db.sql("SELECT name FROM `tabMarketplace Order` WHERE name = %s FOR UPDATE", order_name)
	order = frappe.get_doc("Marketplace Order", order_name)
	if order.fulfilled:
		return order
	if order.status in ("Cancelled", "Refunded"):
		frappe.throw(_("Order {0} is {1}.").format(order.name, order.status))
	order.db_set({"status": "Paid", "paid_on": now_datetime(), "payment": payment})
	log = []
	renews = cstr(order.fulfillment_log).startswith("renews:") and order.fulfillment_log.split(":", 1)[1]
	from thinknxg_estate_marketplace.services import promotions, subscriptions
	for item in order.items:
		if item.item_type == "Subscription Plan":
			if renews and frappe.db.get_value("Marketplace Subscription", renews, "plan") == item.plan and \
					frappe.db.get_value("Marketplace Subscription", renews, "status") not in ("Expired", "Superseded"):
				log.append("renewed " + subscriptions.renew_period(renews, order.name))
			else:
				log.append("activated " + subscriptions.activate(order.account, item.plan, item.billing_cycle,
				                                                 price=item.amount, currency=order.currency,
				                                                 order=order.name))
		elif item.item_type == "Promotion Package":
			log.append("promotion " + promotions.create(order.account, item.subject_type, item.subject, item.package,
			                                            "Payment", order=order.name,
			                                            target_location=item.target_location,
			                                            target_category=item.target_category))
		elif item.item_type == "Listing Renewal":
			from thinknxg_estate_marketplace.services import listings
			log.append("listing renewed " + listings.renew_paid(item.subject, order.name))
		elif item.item_type == "Credit Pack":
			credits = cint(frappe.db.get_value("Marketplace Credit Pack", item.credit_pack, "credits")) * cint(item.qty)
			log.append("credits " + entitlements.add_credits(order.account, credits, "Purchase", "Marketplace Order",
			                                                 order.name))
	if order.coupon:
		frappe.db.sql("UPDATE `tabMarketplace Coupon` SET redemptions = redemptions + 1 WHERE name = %s", order.coupon)
	invoice = make_invoice(order)
	order.db_set({"fulfilled": 1, "invoice": invoice, "fulfillment_log": "\n".join(filter(None, [
		cstr(order.fulfillment_log), *log, f"paid via {via or 'gateway'}"]))})
	from thinknxg_estate_marketplace.services import notifications
	from thinknxg_estate_marketplace.services.i18n import format_price
	emails, users = notifications.account_contacts(order.account)
	notifications.notify("Payment Successful", emails, {"order": order.name, "invoice": invoice,
	                                                    "amount": format_price(order.grand_total, order.currency)},
	                     users=users, reference=("Marketplace Order", order.name))
	return order


def mark_failed(order_name, reason=None):
	order = frappe.get_doc("Marketplace Order", order_name)
	if order.status == "Paid":
		return order
	order.db_set("status", "Failed")
	from thinknxg_estate_marketplace.services import notifications
	from thinknxg_estate_marketplace.services.i18n import format_price
	emails, users = notifications.account_contacts(order.account)
	notifications.notify("Payment Failed", emails, {"order": order.name, "reason": reason or _("declined"),
	                                                "amount": format_price(order.grand_total, order.currency),
	                                                "portal_url": notifications.portal_url("billing")}, users=users)
	return order


def make_invoice(order):
	s = frappe.get_cached_doc("Marketplace Settings")
	acc = frappe.db.get_value("Marketplace Account", order.account,
	                          ["account_name", "billing_name", "billing_email", "billing_address", "billing_tax_id",
	                           "email"], as_dict=True)
	inv = frappe.get_doc({
		"doctype": "Marketplace Invoice", "naming_series": "MINV-.YYYY.-.#####", "account": order.account,
		"order": order.name, "invoice_date": nowdate(), "status": "Paid", "currency": order.currency,
		"billing_name": acc.billing_name or acc.account_name, "billing_email": acc.billing_email or acc.email,
		"billing_address": acc.billing_address, "billing_tax_id": acc.billing_tax_id,
		"items": [{"description": i.description, "qty": i.qty, "rate": i.rate, "amount": i.amount} for i in order.items],
		"subtotal": order.subtotal, "discount_amount": order.discount_amount, "tax_label": order.tax_label,
		"tax_rate": order.tax_rate, "tax_amount": order.tax_amount, "grand_total": order.grand_total,
		"seller_name": s.seller_name or s.marketplace_name, "seller_tax_id": s.seller_tax_id,
		"seller_address": s.seller_address,
	})
	inv.insert(ignore_permissions=True)
	if cint(s.post_invoices_to_erpnext):
		frappe.enqueue("thinknxg_estate_marketplace.services.orders.post_to_erpnext", invoice=inv.name,
		               enqueue_after_commit=True, now=frappe.flags.in_test)
	return inv.name


def post_to_erpnext(invoice):
	"""Optional: mirror a paid marketplace invoice as a submitted ERPNext Sales Invoice (Customer per account)."""
	s = frappe.get_cached_doc("Marketplace Settings")
	inv = frappe.get_doc("Marketplace Invoice", invoice)
	if inv.sales_invoice or not (s.erpnext_company and s.erpnext_item):
		return None
	try:
		customer = frappe.db.get_value("Customer", {"customer_name": inv.billing_name})
		if not customer:
			customer = frappe.get_doc({"doctype": "Customer", "customer_name": inv.billing_name,
			                           "customer_type": "Company", "tax_id": inv.billing_tax_id}).insert(
				ignore_permissions=True).name
		si = frappe.get_doc({
			"doctype": "Sales Invoice", "customer": customer, "company": s.erpnext_company, "currency": inv.currency,
			"posting_date": inv.invoice_date, "due_date": inv.invoice_date, "remarks": f"Marketplace invoice {inv.name}",
			"items": [{"item_code": s.erpnext_item, "description": i.description, "qty": i.qty, "rate": i.rate}
			          for i in inv.items],
			"discount_amount": inv.discount_amount,
		})
		si.flags.ignore_permissions = True
		si.insert()
		si.submit()
		inv.db_set("sales_invoice", si.name)
		return si.name
	except Exception:
		frappe.log_error(title="Marketplace: ERP Sales Invoice posting failed", message=invoice)
		return None
