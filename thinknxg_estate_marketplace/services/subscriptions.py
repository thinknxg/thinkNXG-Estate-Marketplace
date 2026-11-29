"""Subscription lifecycle.

    start_free -> Active (free plan, no end date)
    paid order fulfilled -> new subscription Active (or Trial), previous one Superseded
    period end: auto_renew -> renewal order, status Past Due -> paid: next period | unpaid: Grace -> Expired
    cancel -> cancel_at_period_end -> Expired at period end -> back to the free plan
    downgrade -> scheduled_plan, applied at period end

When a subscription ends the account falls back to the free plan and listings above the free
quota are unpublished (highest-ranked kept). No card is stored: renewals are paid from a link in
the renewal email or the portal.
"""

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, getdate, nowdate

from thinknxg_estate_marketplace.services import entitlements

CYCLE_MONTHS = {"Monthly": 1, "Quarterly": 3, "Annual": 12}


def free_plan():
	return frappe.db.get_single_value("Marketplace Settings", "free_plan")


def plan_price(plan, cycle, currency=None, country=None):
	"""(price, currency) for a plan and billing cycle, preferring a country / currency specific price."""
	doc = frappe.get_cached_doc("Marketplace Subscription Plan", plan)
	if cint(doc.is_free):
		return 0.0, doc.currency
	if cycle not in CYCLE_MONTHS:
		frappe.throw(_("Choose monthly, quarterly or annual billing."))
	rows = [r for r in doc.country_prices or [] if r.billing_cycle == cycle]
	for match in ([r for r in rows if country and r.country == country and (not currency or r.currency == currency)],
	              [r for r in rows if country and r.country == country],
	              [r for r in rows if currency and r.currency == currency and not r.country]):
		if match:
			return flt(match[0].price), match[0].currency
	price = flt(doc.get({"Monthly": "price_monthly", "Quarterly": "price_quarterly", "Annual": "price_annual"}[cycle]))
	if not price:
		frappe.throw(_("{0} is not offered with {1} billing.").format(doc.plan_name, _(cycle).lower()))
	return price, doc.currency


def current(account):
	return entitlements.live_subscription(account)


def _supersede(account, keep=None):
	for name in frappe.get_all("Marketplace Subscription",
	                           filters={"account": account, "status": ["in", entitlements.LIVE_SUBSCRIPTION],
	                                    "name": ["!=", keep or ""]}, pluck="name"):
		frappe.db.set_value("Marketplace Subscription", name, {"status": "Superseded", "ended_on": nowdate()})


def _link_account(account, sub):
	frappe.db.set_value("Marketplace Account", account,
	                    {"current_subscription": sub.name if sub else None, "current_plan": sub.plan if sub else None},
	                    update_modified=False)
	entitlements.clear_cache(account)


def start_free(account):
	plan = free_plan()
	if not plan:
		return None
	sub = frappe.get_doc({"doctype": "Marketplace Subscription", "account": account, "plan": plan, "status": "Active",
	                      "billing_cycle": "Free", "price": 0, "start_date": nowdate(), "current_period_start": nowdate(),
	                      "auto_renew": 0, "currency": frappe.db.get_value("Marketplace Subscription Plan", plan,
	                                                                       "currency")})
	sub.insert(ignore_permissions=True)
	_supersede(account, keep=sub.name)
	_link_account(account, sub)
	return sub.name


def activate(account, plan, cycle, price=0, currency=None, order=None, allow_trial=True):
	"""Put a plan in force now (called when its order is paid, or directly for free / admin grants)."""
	doc = frappe.get_cached_doc("Marketplace Subscription Plan", plan)
	if not doc.is_active:
		frappe.throw(_("This plan is no longer offered."))
	previous = current(account)
	had_trial = frappe.db.exists("Marketplace Subscription", {"account": account, "plan": plan, "trial_end": ["is", "set"]})
	trial = allow_trial and cint(doc.trial_days) and not had_trial and not flt(price)
	start = nowdate()
	if cint(doc.is_free):
		end, cycle = None, "Free"
	elif trial:
		end = add_days(start, cint(doc.trial_days))
	else:
		end = add_months(start, CYCLE_MONTHS.get(cycle, 1))
	sub = frappe.get_doc({
		"doctype": "Marketplace Subscription", "account": account, "plan": plan,
		"status": "Trial" if trial else "Active", "billing_cycle": cycle, "price": flt(price),
		"currency": currency or doc.currency, "start_date": start, "current_period_start": start,
		"current_period_end": end, "trial_end": end if trial else None, "auto_renew": 0 if cint(doc.is_free) else 1,
		"last_order": order, "previous_subscription": previous.name if previous else None,
	})
	sub.insert(ignore_permissions=True)
	_supersede(account, keep=sub.name)
	_link_account(account, sub)
	grant_cycle_credits(sub)
	from thinknxg_estate_marketplace.services import listings, notifications
	listings.enforce_quota(account)
	emails, users = notifications.account_contacts(account)
	notifications.notify("Subscription Changed", emails, {"plan": doc.plan_name, "period_end": end or _("no end date")},
	                     users=users, reference=("Marketplace Subscription", sub.name))
	return sub.name


def grant_cycle_credits(sub):
	credits = cint(entitlements.get(sub.account, use_cache=False).featured_credits_per_cycle)
	if credits:
		entitlements.add_credits(sub.account, credits, "Plan Grant", "Marketplace Subscription", sub.name,
		                         expires_on=sub.current_period_end, remarks=_("Included with {0}").format(sub.plan))


def renew_period(sub_name, order=None):
	"""A renewal order was paid: move the subscription into its next period."""
	sub = frappe.get_doc("Marketplace Subscription", sub_name)
	months = CYCLE_MONTHS.get(sub.billing_cycle, 1)
	start = max(getdate(sub.current_period_end or nowdate()), getdate(nowdate())) if sub.status != "Expired" \
		else getdate(nowdate())
	sub.update({"status": "Active", "current_period_start": start, "current_period_end": add_months(start, months),
	            "grace_until": None, "last_order": order or sub.last_order,
	            "renewal_count": cint(sub.renewal_count) + 1})
	sub.save(ignore_permissions=True)
	_link_account(sub.account, sub)
	grant_cycle_credits(sub)
	return sub.name


def cancel(account):
	sub = current(account)
	if not sub or sub.billing_cycle == "Free":
		frappe.throw(_("There is no paid plan to cancel."))
	frappe.db.set_value("Marketplace Subscription", sub.name,
	                    {"cancel_at_period_end": 1, "auto_renew": 0, "cancelled_on": frappe.utils.now_datetime()})
	return sub.name


def resume(account):
	sub = current(account)
	if sub:
		frappe.db.set_value("Marketplace Subscription", sub.name, {"cancel_at_period_end": 0, "auto_renew": 1,
		                                                           "cancelled_on": None})
	return sub.name if sub else None


def schedule_downgrade(account, plan, cycle=None):
	sub = current(account)
	if not sub or sub.billing_cycle == "Free":
		return activate(account, plan, cycle or "Monthly")
	frappe.db.set_value("Marketplace Subscription", sub.name, {"scheduled_plan": plan, "scheduled_cycle": cycle or ""})
	return sub.name


def _end(sub, reason):
	frappe.db.set_value("Marketplace Subscription", sub.name, {"status": "Expired", "ended_on": nowdate(),
	                                                           "notes": reason})
	entitlements.clear_cache(sub.account)
	start_free(sub.account)
	from thinknxg_estate_marketplace.services import listings
	listings.enforce_quota(sub.account)


def run_daily_lifecycle(today=None):
	"""Daily: trials, renewals, grace periods, cancellations, scheduled downgrades, credit expiry."""
	today = getdate(today or nowdate())
	s = frappe.get_cached_doc("Marketplace Settings")
	grace_days = cint(s.grace_days) or 7
	from thinknxg_estate_marketplace.services import notifications, orders

	# renewal reminders
	notice = add_days(today, cint(s.renewal_notice_days) or 7)
	for sub in frappe.get_all("Marketplace Subscription",
	                          filters={"status": "Active", "current_period_end": notice, "auto_renew": 1},
	                          fields=["name", "account", "plan", "current_period_end"]):
		emails, users = notifications.account_contacts(sub.account)
		notifications.notify("Subscription Expiring", emails,
		                     {"plan": sub.plan, "period_end": sub.current_period_end,
		                      "pay_url": notifications.portal_url("billing")}, users=users)

	due = frappe.get_all("Marketplace Subscription",
	                     filters={"status": ["in", ("Active", "Trial")], "current_period_end": ["<", today]},
	                     fields=["name", "account", "plan", "status", "billing_cycle", "cancel_at_period_end",
	                             "scheduled_plan", "scheduled_cycle", "auto_renew", "currency"])
	for sub in due:
		if sub.cancel_at_period_end or not sub.auto_renew:
			_end(sub, _("Cancelled at period end"))
		elif sub.scheduled_plan:
			target = frappe.get_cached_doc("Marketplace Subscription Plan", sub.scheduled_plan)
			if cint(target.is_free):
				_end(sub, _("Downgraded to {0}").format(target.plan_name))
			else:
				order = orders.create_order(sub.account, [{"item_type": "Subscription Plan", "plan": target.name,
				                                           "billing_cycle": sub.scheduled_cycle or sub.billing_cycle}],
				                            order_type="Renewal", currency=sub.currency)
				_past_due(sub, today, grace_days, order)
		else:
			order = orders.renewal_order(sub)
			_past_due(sub, today, grace_days, order)
		db_commit()

	for sub in frappe.get_all("Marketplace Subscription", filters={"status": ["in", ("Past Due", "Grace")],
	                                                               "grace_until": ["<", today]},
	                          fields=["name", "account"]):
		_end(sub, _("Renewal not paid"))
		db_commit()

	entitlements.expire_credits(today)
	db_commit()


def _past_due(sub, today, grace_days, order):
	frappe.db.set_value("Marketplace Subscription", sub.name,
	                    {"status": "Grace", "grace_until": add_days(today, grace_days), "last_order": order})
	from thinknxg_estate_marketplace.services import notifications
	emails, users = notifications.account_contacts(sub.account)
	notifications.notify("Subscription Expiring", emails,
	                     {"plan": sub.plan, "period_end": add_days(today, grace_days),
	                      "pay_url": notifications.portal_url("billing")}, users=users)
