"""Transaction helpers."""

import frappe


def commit():
	"""Commit in jobs and requests; never inside the test runner, which rolls back test data."""
	if not frappe.flags.in_test:
		frappe.db.commit()
