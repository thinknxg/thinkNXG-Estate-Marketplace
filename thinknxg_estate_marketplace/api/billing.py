"""Plans, checkout, payment confirmation, invoices and subscription changes."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, flt, get_url

from thinknxg_estate_marketplace.services import accounts, entitlements, orders, payments, subscriptions


def public_plans(audience=None):
	plans = frappe.get_all("Marketplace Subscription Plan", filters={"is_active": 1, "is_public": 1},
	                       fields=["name", "plan_name", "audience", "description", "highlight_label", "is_free",
	                               "currency", "price_monthly", "price_quarterly", "price_annual", "trial_days",
	                               "max_active_listings", "unlimited_listings", "featured_credits_per_cycle",
	                               "max_agents", "erp_integration", "api_access", "bulk_publish",
	                               "listing_duration_days", "lead_visibility", "analytics_level",
	                               "max_erp_installations"],
	                       order_by="sort_order asc")
	features = frappe.get_all("Marketplace Plan Feature", filters={"parenttype": "Marketplace Subscription Plan"},
	                          fields=["parent", "feature", "feature_ar"], order_by="idx asc")
	lang = (getattr(frappe.local, "lang", "en") or "en")[:2]
	for p in plans:
		p["features"] = [(f.feature_ar if lang == "ar" and f.feature_ar else f.feature) for f in features
		                 if f.parent == p.name]
	if audience == "erp":
		plans = [p for p in plans if p.audience == "ERP Customer"]
	elif audience:
		plans = [p for p in plans if p.audience != "ERP Customer"]
	return plans


@frappe.whitelist()
def billing_overview(account=None):
	member = accounts.require_member(account, roles=None, allow_suspended=True)
	sub = subscriptions.current(member.account)
	sub_doc = frappe.get_doc("Marketplace Subscription", sub.name).as_dict() if sub else None
	if sub_doc:
		sub_doc = {k: sub_doc.get(k) for k in ("name", "plan", "status", "billing_cycle", "price", "currency",
		                                       "current_period_end", "trial_end", "grace_until", "auto_renew",
		                                       "cancel_at_period_end", "scheduled_plan", "last_order")}
	acct_currency = frappe.db.get_value("Marketplace Account", member.account, "country")
	return {
		"subscription": sub_doc, "entitlements": entitlements.snapshot(member.account),
		"plans": public_plans("erp" if member.account_type == "ERP Customer" else "web"),
		"orders": frappe.get_all("Marketplace Order", filters={"account": member.account},
		                         fields=["name", "order_type", "status", "grand_total", "currency", "creation", "invoice"],
		                         order_by="creation desc", limit=50),
		"invoices": frappe.get_all("Marketplace Invoice", filters={"account": member.account},
		                           fields=["name", "invoice_date", "grand_total", "currency", "status"],
		                           order_by="creation desc", limit=50),
		"country": acct_currency,
	}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def checkout(items, account=None, coupon=None, gateway=None):
	"""Price the items on the server and open a payment. items: [{item_type, plan|package|credit_pack, ...}]"""
	member = accounts.require_member(account, roles=("Admin",), allow_suspended=True)
	items = frappe.parse_json(items) if isinstance(items, str) else items
	order_name = orders.create_order(member.account, items, coupon=coupon)
	order = frappe.get_doc("Marketplace Order", order_name)
	if order.status == "Paid":
		return {"order": order.name, "status": "Paid", "redirect": get_url(f"/portal/billing?paid={order.name}")}
	options = payments.available_gateways(order.currency, order.country)
	if not options:
		return {"order": order.name, "status": order.status, "gateways": [],
		        "message": _("No online payment method accepts {0} yet. Our team will contact you.").format(order.currency)}
	chosen = gateway if gateway in [g["name"] for g in options] else options[0]["name"]
	result = payments.start_payment(order.name, chosen,
	                                return_url=get_url("/checkout/return"), cancel_url=get_url("/portal/billing"))
	result["gateways"] = options
	return result


@frappe.whitelist()
def quote(items, account=None, coupon=None):
	"""Price without creating an order (for the checkout summary)."""
	member = accounts.require_member(account, roles=None, allow_suspended=True)
	items = frappe.parse_json(items) if isinstance(items, str) else items
	priced, currency = orders.price_items(member.account, items)
	subtotal = sum(flt(i["amount"]) for i in priced)
	coupon_name, discount = orders.validate_coupon(coupon, member.account, priced, subtotal, currency) if coupon \
		else (None, 0)
	label, rate, tax = orders.tax_for(member.account, currency, subtotal - discount)
	return {"items": priced, "currency": currency, "subtotal": subtotal, "discount": discount, "tax_label": label,
	        "tax_rate": rate, "tax": tax, "total": round(subtotal - discount + tax, 3),
	        "gateways": payments.available_gateways(currency, frappe.db.get_value("Marketplace Account",
	                                                                               member.account, "country"))}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def confirm_payment(payment, **params):
	"""Return from the provider: verified with the provider, never trusted from the browser."""
	pay = frappe.db.get_value("Marketplace Payment", payment, ["account", "order"], as_dict=True)
	if not pay:
		frappe.throw(_("Payment not found."), frappe.DoesNotExistError)
	accounts.require_member(pay.account, roles=None, allow_suspended=True)
	return payments.confirm(payment, {k: v for k, v in params.items() if k.startswith(("razorpay_", "session_id"))})


@frappe.whitelist(methods=["POST"])
def change_plan(plan, billing_cycle="Monthly", account=None):
	"""Upgrade now (through checkout), downgrade at the end of the period, or switch to free."""
	member = accounts.require_member(account, roles=("Admin",), allow_suspended=True)
	target = frappe.get_cached_doc("Marketplace Subscription Plan", plan)
	if not (target.is_active and target.is_public):
		frappe.throw(_("This plan is not available."))
	current = subscriptions.current(member.account)
	current_plan = frappe.get_cached_doc("Marketplace Subscription Plan", current.plan) if current else None
	if cint(target.is_free):
		if current and current.billing_cycle != "Free":
			subscriptions.schedule_downgrade(member.account, plan)
			return {"scheduled": True, "effective": str(current.current_period_end)}
		return {"subscription": subscriptions.activate(member.account, plan, "Free")}
	is_downgrade = current_plan and not current_plan.is_free and (
		cint(target.sort_order) < cint(current_plan.sort_order))
	if is_downgrade:
		subscriptions.schedule_downgrade(member.account, plan, billing_cycle)
		return {"scheduled": True, "effective": str(current.current_period_end)}
	if cint(target.trial_days) and not frappe.db.exists("Marketplace Subscription", {
			"account": member.account, "plan": plan, "trial_end": ["is", "set"]}):
		return {"subscription": subscriptions.activate(member.account, plan, billing_cycle), "trial": True}
	return checkout([{"item_type": "Subscription Plan", "plan": plan, "billing_cycle": billing_cycle}], member.account)


@frappe.whitelist(methods=["POST"])
def cancel_subscription(account=None):
	member = accounts.require_member(account, roles=("Admin",), allow_suspended=True)
	return {"subscription": subscriptions.cancel(member.account)}


@frappe.whitelist(methods=["POST"])
def resume_subscription(account=None):
	member = accounts.require_member(account, roles=("Admin",), allow_suspended=True)
	return {"subscription": subscriptions.resume(member.account)}


@frappe.whitelist(methods=["POST"])
def pay_order(order, gateway=None, account=None):
	"""Pay an existing unpaid order (e.g. a renewal) from the portal."""
	member = accounts.require_member(account, roles=("Admin",), allow_suspended=True)
	doc = frappe.get_doc("Marketplace Order", order)
	if doc.account != member.account:
		frappe.throw(_("Not found"), frappe.DoesNotExistError)
	options = payments.available_gateways(doc.currency, doc.country)
	if not options:
		frappe.throw(_("No online payment method accepts {0} yet.").format(doc.currency))
	chosen = gateway if gateway in [g["name"] for g in options] else options[0]["name"]
	return payments.start_payment(doc.name, chosen, get_url("/checkout/return"), get_url("/portal/billing"))


@frappe.whitelist()
def invoice_html(invoice, account=None):
	member = accounts.require_member(account, roles=None, allow_suspended=True)
	doc = frappe.get_doc("Marketplace Invoice", invoice)
	if doc.account != member.account:
		frappe.throw(_("Not found"), frappe.DoesNotExistError)
	return frappe.render_template("templates/mp/invoice.html", {"doc": doc})
