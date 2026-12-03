"""Listing analytics.

Hot-path events (impressions in search results, page views, contact clicks) are counted in Redis
with HINCRBY, so a busy search page costs one Redis call and no database writes. Every ten
minutes `flush_counters` moves the counts into Marketplace Listing Stat (one row per listing per
day, upserted) and onto the listing's running counters.
"""

import frappe

from thinknxg_estate_marketplace.utils.db import commit as db_commit
from frappe.utils import cint, flt, getdate, nowdate

EVENTS = ("impressions", "views", "contact_clicks", "call_clicks", "whatsapp_clicks", "wishlist_adds", "shares",
          "leads")
COUNTER_FIELD = {"views": "view_count", "impressions": "impression_count", "wishlist_adds": "wishlist_count",
                 "leads": "lead_count"}


def _raw():
	"""The plain redis client behind frappe.cache (Frappe's wrapper prefixes only some methods)."""
	import redis
	return redis.Redis


def _str(key):
	# newer frameworks return the namespaced key as bytes
	return key.decode() if isinstance(key, bytes) else key


def _key(day=None):
	return _str(frappe.cache.make_key(f"mp_stats:{day or nowdate()}"))


def _days_key():
	return _str(frappe.cache.make_key("mp_stats_days"))


def track(listing, event, amount=1):
	if event not in EVENTS or not listing:
		return
	track_many([listing], event, amount)


def track_many(listings, event, amount=1):
	if not listings or event not in EVENTS:
		return
	try:
		pipe = _raw().pipeline(frappe.cache)
		key = _key()
		for name in listings:
			pipe.hincrby(key, f"{name}|{event}", cint(amount) or 1)
		pipe.sadd(_days_key(), nowdate())
		pipe.execute()
	except Exception:
		# analytics must never break a page
		frappe.log_error(title="Marketplace analytics: counter write failed")


def flush_counters():
	r = _raw()
	days = [d.decode() if isinstance(d, bytes) else d for d in r.smembers(frappe.cache, _days_key())]
	flushed = 0
	for day in days:
		key = _key(day)
		tmp = key + ":flushing:" + frappe.generate_hash(length=6)
		try:
			r.rename(frappe.cache, key, tmp)
		except Exception:
			if day != nowdate():
				r.srem(frappe.cache, _days_key(), day)
			continue
		data = r.hgetall(frappe.cache, tmp)
		r.delete(frappe.cache, tmp)
		per_listing = {}
		for field, value in data.items():
			field = field.decode() if isinstance(field, bytes) else field
			listing, _sep, event = field.rpartition("|")
			per_listing.setdefault(listing, {})[event] = cint(value)
		_write(day, per_listing)
		flushed += len(per_listing)
		if day != nowdate():
			r.srem(frappe.cache, _days_key(), day)
	db_commit()
	return flushed


def _write(day, per_listing):
	if not per_listing:
		return
	accounts = dict(frappe.db.sql("""SELECT name, account FROM `tabMarketplace Property Listing` WHERE name IN %s""",
	                              (tuple(per_listing),)))
	for listing, counts in per_listing.items():
		if listing not in accounts:
			continue
		cols = {e: cint(counts.get(e)) for e in EVENTS}
		frappe.db.sql(f"""INSERT INTO `tabMarketplace Listing Stat`
			(name, creation, modified, owner, modified_by, docstatus, listing, stat_date, account,
			 {", ".join(EVENTS)})
			VALUES (%(name)s, NOW(), NOW(), 'Administrator', 'Administrator', 0, %(listing)s, %(day)s, %(account)s,
			 {", ".join(f"%({e})s" for e in EVENTS)})
			ON DUPLICATE KEY UPDATE modified = NOW(), {", ".join(f"{e} = {e} + VALUES({e})" for e in EVENTS)}""",
		              {"name": frappe.generate_hash(length=12), "listing": listing, "day": day,
		               "account": accounts[listing], **cols})
		sets = ", ".join(f"{field} = {field} + %({event})s" for event, field in COUNTER_FIELD.items())
		frappe.db.sql(f"UPDATE `tabMarketplace Property Listing` SET {sets} WHERE name = %(listing)s",
		              {"listing": listing, **cols})
		# promotion counters for whatever is running on the listing
		if cols["impressions"] or cols["views"] or cols["leads"]:
			frappe.db.sql("""UPDATE `tabMarketplace Promotion` SET impressions = impressions + %(i)s,
				clicks = clicks + %(v)s, leads = leads + %(l)s
				WHERE subject = %(listing)s AND subject_type = 'Marketplace Property Listing' AND status = 'Active'""",
			              {"i": cols["impressions"], "v": cols["views"], "l": cols["leads"], "listing": listing})


def ensure_indexes():
	"""Called after migrate: unique key for the upsert, composite keys for common queries."""
	_unique("Marketplace Listing Stat", ["listing", "stat_date"], "mp_stat_listing_day")
	_unique("Marketplace Wishlist", ["user", "listing"], "mp_wishlist_user_listing")
	_unique("Marketplace API Usage", ["installation", "usage_date"], "mp_usage_inst_day")
	frappe.db.add_index("Marketplace Property Listing", ["is_public", "transaction_type", "segment", "price_base"],
	                    "mp_listing_search")
	frappe.db.add_index("Marketplace Property Listing", ["is_public", "location"], "mp_listing_location")
	frappe.db.add_index("Marketplace Property Listing", ["is_public", "featured_level", "rank_score"],
	                    "mp_listing_rank")
	frappe.db.add_index("Marketplace Property Listing", ["account", "status"], "mp_listing_account_status")
	frappe.db.add_index("Marketplace Lead", ["account", "status", "creation"], "mp_lead_account")
	frappe.db.add_index("Marketplace Promotion", ["subject_type", "subject", "status"], "mp_promo_subject")
	frappe.db.add_index("Marketplace Listing Image", ["phash"], "mp_image_phash")


def _unique(doctype, fields, name):
	table = f"tab{doctype}"
	exists = frappe.db.sql(f"SHOW INDEX FROM `{table}` WHERE Key_name = %s", name)
	if not exists:
		frappe.db.sql_ddl(f"ALTER TABLE `{table}` ADD UNIQUE INDEX `{name}` ({', '.join(f'`{f}`' for f in fields)})")


# ----------------------------------------------------------------------------- dashboards
def account_summary(account, days=30):
	since = frappe.utils.add_days(nowdate(), -cint(days))
	totals = frappe.db.sql(f"""SELECT {", ".join(f"COALESCE(SUM({e}), 0) AS {e}" for e in EVENTS)}
		FROM `tabMarketplace Listing Stat` WHERE account = %s AND stat_date >= %s""", (account, since), as_dict=True)[0]
	series = frappe.db.sql("""SELECT stat_date, SUM(views) views, SUM(leads) leads, SUM(impressions) impressions
		FROM `tabMarketplace Listing Stat` WHERE account = %s AND stat_date >= %s
		GROUP BY stat_date ORDER BY stat_date""", (account, since), as_dict=True)
	top = frappe.db.sql("""SELECT s.listing, l.title, SUM(s.views) views, SUM(s.leads) leads,
		SUM(s.impressions) impressions, SUM(s.wishlist_adds) wishlist_adds, SUM(s.whatsapp_clicks) whatsapp_clicks,
		SUM(s.contact_clicks + s.call_clicks) contact_clicks
		FROM `tabMarketplace Listing Stat` s JOIN `tabMarketplace Property Listing` l ON l.name = s.listing
		WHERE s.account = %s AND s.stat_date >= %s GROUP BY s.listing, l.title ORDER BY views DESC LIMIT 25""",
	                    (account, since), as_dict=True)
	for row in top:
		row["conversion"] = round(flt(row.leads) * 100 / row.views, 1) if row.views else 0
	listings = frappe.db.sql("""SELECT status, COUNT(*) n FROM `tabMarketplace Property Listing`
		WHERE account = %s GROUP BY status""", account, as_dict=True)
	leads = frappe.db.sql("""SELECT status, COUNT(*) n FROM `tabMarketplace Lead`
		WHERE account = %s AND creation >= %s GROUP BY status""", (account, since), as_dict=True)
	totals["conversion"] = round(flt(totals.leads) * 100 / totals.views, 2) if totals.views else 0
	return {"totals": totals, "series": series, "top": top, "listings_by_status": listings, "leads_by_status": leads,
	        "since": since}


def agent_performance(account, days=30):
	since = frappe.utils.add_days(nowdate(), -cint(days))
	return frappe.db.sql("""SELECT a.name, a.full_name,
		(SELECT COUNT(*) FROM `tabMarketplace Property Listing` l WHERE l.agent = a.name AND l.is_public = 1) listings,
		(SELECT COUNT(*) FROM `tabMarketplace Lead` d WHERE d.agent = a.name AND d.creation >= %(since)s) leads,
		(SELECT COUNT(*) FROM `tabMarketplace Lead` d WHERE d.agent = a.name AND d.status = 'Won'
		    AND d.creation >= %(since)s) won,
		(SELECT COUNT(*) FROM `tabMarketplace Viewing` v WHERE v.agent = a.name AND v.creation >= %(since)s) viewings
		FROM `tabMarketplace Agent` a WHERE a.account = %(acc)s AND a.is_active = 1 ORDER BY leads DESC""",
	                     {"acc": account, "since": since}, as_dict=True)


def marketplace_kpis():
	"""Administrator dashboard numbers, revenue in the base currency."""
	from thinknxg_estate_marketplace.services.listings import exchange_rate
	monthly_factor = {"Monthly": 1, "Quarterly": 1 / 3, "Annual": 1 / 12}
	subs = frappe.db.sql("""SELECT s.billing_cycle, s.price, s.currency, p.is_free
		FROM `tabMarketplace Subscription` s JOIN `tabMarketplace Subscription Plan` p ON p.name = s.plan
		WHERE s.status IN ('Active', 'Past Due', 'Grace')""", as_dict=True)
	mrr = sum(flt(s.price) * monthly_factor.get(s.billing_cycle, 0) * (exchange_rate(s.currency) or 0)
	          for s in subs if not s.is_free)
	paid = sum(1 for s in subs if not s.is_free)
	free = frappe.db.sql("""SELECT COUNT(*) FROM `tabMarketplace Subscription` s
		JOIN `tabMarketplace Subscription Plan` p ON p.name = s.plan
		WHERE s.status IN ('Active', 'Trial') AND p.is_free = 1""")[0][0]
	promo_rev = frappe.db.sql("""SELECT o.currency, SUM(o.grand_total) FROM `tabMarketplace Order` o
		WHERE o.status = 'Paid' AND o.order_type = 'Promotion' AND o.paid_on >= DATE_SUB(NOW(), INTERVAL 30 DAY)
		GROUP BY o.currency""")
	count = lambda dt, f=None: frappe.db.count(dt, f or {})  # noqa: E731
	return {
		"users": frappe.db.count("User", {"user_type": "Website User", "enabled": 1}),
		"accounts": count("Marketplace Account", {"status": "Active"}),
		"agencies": count("Marketplace Account", {"account_type": "Agency", "status": "Active"}),
		"developers": count("Marketplace Account", {"account_type": "Developer", "status": "Active"}),
		"agents": count("Marketplace Agent", {"is_active": 1}),
		"listings": count("Marketplace Property Listing"),
		"active_listings": count("Marketplace Property Listing", {"is_public": 1}),
		"pending_review": count("Marketplace Property Listing", {"status": "Pending Review"}),
		"erp_integrations": count("Marketplace ERP Installation", {"status": "Active"}),
		"free_subscriptions": free, "paid_subscriptions": paid,
		"mrr": round(mrr, 2), "arr": round(mrr * 12, 2),
		"conversion_rate": round(paid * 100 / (paid + free), 2) if (paid + free) else 0,
		"featured_revenue_30d": round(sum(flt(t) * (exchange_rate(c) or 0) for c, t in promo_rev), 2),
		"leads_30d": count("Marketplace Lead", {"creation": [">=", frappe.utils.add_days(nowdate(), -30)]}),
		"open_reports": count("Marketplace Listing Report", {"status": ["in", ("Open", "Under Review")]}),
		"by_country": frappe.db.sql("""SELECT country, COUNT(*) listings FROM `tabMarketplace Property Listing`
			WHERE is_public = 1 GROUP BY country ORDER BY listings DESC LIMIT 20""", as_dict=True),
		"base_currency": frappe.db.get_single_value("Marketplace Settings", "base_currency"),
	}


def stat_day(value):
	return getdate(value)
