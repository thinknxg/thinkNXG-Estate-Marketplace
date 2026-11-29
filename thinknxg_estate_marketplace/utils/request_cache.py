"""Per-request memo dictionaries (frappe.local is reset for every request and job)."""

import frappe


def store(name):
	data = getattr(frappe.local, "mp_request_cache", None)
	if data is None:
		data = {}
		frappe.local.mp_request_cache = data
	return data.setdefault(name, {})


def clear(name=None):
	data = getattr(frappe.local, "mp_request_cache", None)
	if data is None:
		return
	if name:
		data.pop(name, None)
	else:
		data.clear()
