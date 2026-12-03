"""Domain management of a website: platform subdomain, custom domains, verification, SSL status."""

import frappe
from frappe import _

from thinknxg_estate_marketplace.public_portal.api._common import own_website
from thinknxg_estate_marketplace.public_portal.services import domain_router, features


def _row(d):
	return {"domain": d.name, "kind": d.kind, "status": d.status, "is_primary": d.is_primary,
	        "redirect_mode": d.redirect_mode, "ssl_status": d.ssl_status, "ssl_expires_on": d.ssl_expires_on,
	        "verified_on": d.verified_on, "last_checked_on": d.last_checked_on, "last_error": d.last_error}


def _owned_domain(site, domain):
	doc = frappe.get_doc("Public Portal Domain", domain_router.normalize(domain))
	if doc.website != site.name:
		frappe.throw(_("Not found"), frappe.DoesNotExistError)
	return doc


@frappe.whitelist()
def domains(website):
	site, _m = own_website(website, admin=True)
	f = features.get(site)
	rows = frappe.get_all("Public Portal Domain", filters={"website": site.name},
	                      fields=["name", "kind", "status", "is_primary", "redirect_mode", "ssl_status", "ssl_expires_on",
	                              "verified_on", "last_checked_on", "last_error"], order_by="kind asc, creation asc")
	return {"rows": [_row(r) for r in rows], "max_domains": f.max_domains, "custom_domains": f.custom_domains}


@frappe.whitelist()
def add_domain(website, domain):
	site, _m = own_website(website, admin=True)
	doc = domain_router.claim(site.name, domain)
	return {**_row(doc), "instructions": domain_router.instructions(doc)}


@frappe.whitelist()
def domain_instructions(website, domain):
	site, _m = own_website(website, admin=True)
	return domain_router.instructions(_owned_domain(site, domain))


@frappe.whitelist()
def verify_domain(website, domain):
	site, _m = own_website(website, admin=True)
	doc = _owned_domain(site, domain)
	return _row(domain_router.verify(doc.name))


@frappe.whitelist()
def check_ssl(website, domain):
	site, _m = own_website(website, admin=True)
	doc = _owned_domain(site, domain)
	return _row(domain_router.check_ssl(doc.name))


@frappe.whitelist()
def make_primary(website, domain):
	site, _m = own_website(website, admin=True)
	return _row(domain_router.set_primary(_owned_domain(site, domain).name))


@frappe.whitelist()
def set_redirect(website, domain, mode):
	site, _m = own_website(website, admin=True)
	if mode not in ("None", "Redirect www to apex", "Redirect apex to www"):
		frappe.throw(_("Choose a valid redirect option."))
	doc = _owned_domain(site, domain)
	doc.redirect_mode = mode
	doc.save(ignore_permissions=True)
	return _row(doc)


@frappe.whitelist()
def remove_domain(website, domain):
	site, _m = own_website(website, admin=True)
	domain_router.remove(_owned_domain(site, domain).name)
	return {"ok": 1}
