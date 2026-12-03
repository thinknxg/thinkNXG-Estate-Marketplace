"""Website analytics: Redis counters flushed to one Public Portal Daily Stat row per website per day."""

import frappe
from frappe.utils import add_days, cint, nowdate

EVENTS = ("visits", "property_views", "project_views", "searches", "enquiries", "contact_clicks")
TOTAL_FIELD = {"visits": "total_visits", "property_views": "total_property_views", "enquiries": "total_enquiries"}


def _raw():
	import redis
	return redis.Redis


def _str(key):
	return key.decode() if isinstance(key, bytes) else key


def _key(day=None):
	return _str(frappe.cache.make_key(f"pp_stats:{day or nowdate()}"))


def _days_key():
	return _str(frappe.cache.make_key("pp_stats_days"))


def track(website, event, amount=1):
	if event not in EVENTS or not website:
		return
	try:
		pipe = _raw().pipeline(frappe.cache)
		pipe.hincrby(_key(), f"{website}|{event}", cint(amount) or 1)
		pipe.sadd(_days_key(), nowdate())
		pipe.execute()
	except Exception:
		frappe.log_error(title="Portal analytics: counter write failed")


def flush_counters():
	r = _raw()
	days = [d.decode() if isinstance(d, bytes) else d for d in r.smembers(frappe.cache, _days_key())]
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
		per_site = {}
		for field, value in data.items():
			field = field.decode() if isinstance(field, bytes) else field
			site, _sep, event = field.rpartition("|")
			per_site.setdefault(site, {})[event] = cint(value)
		_write(day, per_site)
		if day != nowdate():
			r.srem(frappe.cache, _days_key(), day)
	frappe.db.commit()


def _write(day, per_site):
	for site, counts in per_site.items():
		if not frappe.db.exists("Participant Website", site):
			continue
		row = frappe.db.get_value("Public Portal Daily Stat", {"website": site, "stat_date": day}, "name")
		if not row:
			row = frappe.get_doc({"doctype": "Public Portal Daily Stat", "website": site, "stat_date": day}
			                     ).insert(ignore_permissions=True).name
		for event, n in counts.items():
			if event in EVENTS:
				frappe.db.sql(f"UPDATE `tabPublic Portal Daily Stat` SET `{event}` = `{event}` + %s WHERE name = %s",
				              (n, row))
		for event, field in TOTAL_FIELD.items():
			if counts.get(event):
				frappe.db.sql(f"UPDATE `tabParticipant Website` SET `{field}` = `{field}` + %s WHERE name = %s",
				              (counts[event], site))


def summary(website, days=30):
	since = add_days(nowdate(), -cint(days))
	rows = frappe.get_all("Public Portal Daily Stat", filters={"website": website, "stat_date": [">=", since]},
	                      fields=["stat_date", *EVENTS], order_by="stat_date asc")
	totals = {e: sum(cint(r[e]) for r in rows) for e in EVENTS}
	return {"days": days, "totals": totals, "series": [{**r, "stat_date": str(r.stat_date)} for r in rows]}


def purge_old():
	days = cint(frappe.db.get_single_value("Public Portal Settings", "analytics_retention_days")) or 400
	frappe.db.delete("Public Portal Daily Stat", {"stat_date": ["<", add_days(nowdate(), -days)]})
	frappe.db.delete("Public Portal Publish Log", {"creation": ["<", add_days(nowdate(), -180)]})
