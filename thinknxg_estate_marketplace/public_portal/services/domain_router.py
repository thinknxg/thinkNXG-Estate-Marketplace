"""Hosts -> websites, custom-domain claims, verification and certificate monitoring.

Tenant isolation rules:
* a host maps to exactly one website (Public Portal Domain.domain is the primary key);
* an Active domain can never be taken over; a pending/failed claim may be replaced by another
  participant, because only whoever controls the DNS can complete the verification;
* verification needs proof of control: the token must be served back by the host itself
  (HTTP challenge) or published as a TXT record. Pointing DNS alone proves nothing.
Network lookups go through module-level functions so tests (and deployments with their own
resolvers) can replace them.
"""

import re
import secrets
import socket
import ssl
from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, now_datetime

from thinknxg_estate_marketplace.public_portal.services import features, participant_resolver as resolver

CHALLENGE_PATH = "/.well-known/thinknxg-portal-verification"
TXT_PREFIX = "_thinknxg-verify."
HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
MAX_PENDING_PER_SITE = 5
HOST_CACHE = "pp_host:"


# ----------------------------------------------------------------------------- normalisation
def normalize(host):
	host = cstr(host).strip().lower()
	host = re.sub(r"^https?://", "", host).split("/")[0].split("?")[0].split(":")[0].strip(".")
	return host


def validate_custom(host):
	"""Return a clean host or raise. Refuses IPs, the platform's own domain, and invalid names."""
	host = normalize(host)
	if not HOST_RE.match(host) or host.replace(".", "").isdigit():
		frappe.throw(_("Enter a valid domain name such as www.example.com."))
	root = (resolver.settings().root_domain or "").lower()
	site = (frappe.local.site or "").lower()
	for protected in filter(None, (root, site)):
		if host == protected or host.endswith("." + protected):
			frappe.throw(_("{0} belongs to the platform and cannot be added as a custom domain.").format(protected))
	return host


def apex_pair(host):
	"""The www / non-www twin of a host."""
	return host[4:] if host.startswith("www.") else "www." + host


# ----------------------------------------------------------------------------- resolution
def lookup(host):
	"""The Public Portal Domain row for a request host (None when unknown or not usable)."""
	host = normalize(host)
	if not host:
		return None
	key = HOST_CACHE + host
	hit = frappe.cache.get_value(key)
	if hit is not None:
		return frappe._dict(hit) if hit else None
	row = frappe.db.get_value("Public Portal Domain", host,
	                          ["name", "website", "kind", "status", "is_primary", "redirect_mode"], as_dict=True)
	frappe.cache.set_value(key, dict(row) if row else {}, expires_in_sec=300)
	return row


def clear_host_cache(host):
	frappe.cache.delete_value(HOST_CACHE + normalize(host))


def website_for_host(host):
	"""(website name, domain row) for a host, only while the domain is Active."""
	row = lookup(host)
	if row and row.status == "Active":
		return row.website, row
	return None, row


def canonical_host(site_name, requested):
	"""Host the visitor should end up on, or None to serve in place."""
	requested = normalize(requested)
	row = lookup(requested)
	rows = frappe.get_all("Public Portal Domain", filters={"website": site_name, "status": "Active"},
	                      fields=["name", "kind", "is_primary", "redirect_mode"])
	primary = next((r for r in rows if cint(r.is_primary)), None)
	if row and row.status == "Active" and row.redirect_mode in ("Redirect www to apex", "Redirect apex to www"):
		if row.redirect_mode == "Redirect www to apex" and requested.startswith("www."):
			return requested[4:]
		if row.redirect_mode == "Redirect apex to www" and not requested.startswith("www."):
			return "www." + requested
	if primary and primary.name != requested:
		return primary.name  # secondary domains and the free subdomain redirect to the primary host
	return None


def ensure_single_primary(website, keep):
	for name in frappe.get_all("Public Portal Domain", filters={"website": website, "is_primary": 1,
	                                                           "name": ["!=", keep]}, pluck="name"):
		frappe.db.set_value("Public Portal Domain", name, "is_primary", 0)


# ----------------------------------------------------------------------------- claims
def instructions(domain_doc):
	s = resolver.settings()
	ips = [i.strip() for i in (s.server_ips or "").splitlines() if i.strip()]
	host = domain_doc.domain
	apex = not host.startswith("www.") and host.count(".") == 1
	rec = []
	if s.cname_target and not apex:
		rec.append({"type": "CNAME", "host": host, "value": s.cname_target})
	for ip in ips:
		rec.append({"type": "A", "host": host if apex else host, "value": ip})
	return {
		"records": rec,
		"challenge": {"url": f"http://{host}{CHALLENGE_PATH}", "token": domain_doc.verification_token},
		"txt": {"type": "TXT", "host": TXT_PREFIX + host, "value": domain_doc.verification_token},
		"note": _("Create the DNS record above. Verification succeeds once {0} serves the token or the TXT "
		          "record is published.").format(host),
	}


def claim(website, host):
	"""Reserve a custom domain for a website (Pending Verification)."""
	host = validate_custom(host)
	site = frappe.get_doc("Participant Website", website)
	f = features.get(site)
	if not f.custom_domains:
		raise features.entitlements.FeatureNotIncluded(_("Custom domains are not included in the current plan."))
	mine = frappe.get_all("Public Portal Domain", filters={"website": website, "kind": "Custom"}, pluck="name")
	if host not in mine:
		if len(mine) >= cint(f.max_domains):
			frappe.throw(_("Your plan allows {0} custom domain(s).").format(cint(f.max_domains)),
			             features.entitlements.FeatureNotIncluded)
		pending = frappe.db.count("Public Portal Domain", {"website": website, "status": ["!=", "Active"],
		                                                   "kind": "Custom"})
		if pending >= MAX_PENDING_PER_SITE:
			frappe.throw(_("Verify or remove your pending domains before adding more."))
	existing = frappe.db.get_value("Public Portal Domain", host, ["website", "status"], as_dict=True)
	if existing:
		if existing.website == website:
			return frappe.get_doc("Public Portal Domain", host)
		if existing.status == "Active":
			frappe.throw(_("This domain is already connected to another website."), frappe.PermissionError)
		frappe.delete_doc("Public Portal Domain", host, ignore_permissions=True, force=True)
	doc = frappe.get_doc({"doctype": "Public Portal Domain", "domain": host, "website": website, "kind": "Custom",
	                      "status": "Pending Verification", "is_primary": 0, "ssl_status": "Pending",
	                      "verification_token": secrets.token_urlsafe(24)})
	doc.insert(ignore_permissions=True)
	return doc


# ----------------------------------------------------------------------------- network probes (replaceable)
def resolve_host(host):
	try:
		infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
	except socket.gaierror:
		return []
	return sorted({i[4][0] for i in infos})


def fetch_challenge(host):
	"""Body served at the challenge URL, SSRF-guarded."""
	import requests
	from thinknxg_estate_marketplace.services.media import is_public_host
	if not is_public_host(host):
		raise ValueError("host does not resolve to a public address")
	for scheme in ("https", "http"):
		try:
			r = requests.get(f"{scheme}://{host}{CHALLENGE_PATH}", timeout=8, allow_redirects=False,
			                 headers={"User-Agent": "thinkNXG-Portal-Verify/1"}, stream=True)
			body = r.raw.read(512, decode_content=True).decode("utf-8", "ignore").strip()
			if r.status_code == 200 and body:
				return body
		except requests.RequestException:
			continue
	return ""


def txt_records(name):
	try:
		import dns.resolver  # optional dependency
	except ImportError:
		return []
	try:
		return [b"".join(r.strings).decode() for r in dns.resolver.resolve(name, "TXT", lifetime=5)]
	except Exception:
		return []


def tls_expiry(host):
	"""notAfter of the certificate presented by host:443, or None."""
	ctx = ssl.create_default_context()
	with socket.create_connection((host, 443), timeout=6) as sock:
		with ctx.wrap_socket(sock, server_hostname=host) as tls:
			cert = tls.getpeercert()
	return datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z")


def dns_points_here(host):
	s = resolver.settings()
	ips = {i.strip() for i in (s.server_ips or "").splitlines() if i.strip()}
	got = set(resolve_host(host))
	if ips and got & ips:
		return True
	if s.cname_target:
		return bool(got & set(resolve_host(s.cname_target)))
	return False


# ----------------------------------------------------------------------------- verification
def verify(domain):
	"""Check proof of control; activates the domain on success. Returns the updated row dict."""
	doc = frappe.get_doc("Public Portal Domain", domain)
	if doc.kind != "Custom" or doc.status == "Disabled":
		return doc
	ok, error = False, None
	try:
		if fetch_challenge(doc.domain) == doc.verification_token:
			ok = True
		elif doc.verification_token in txt_records(TXT_PREFIX + doc.domain):
			ok = True
		else:
			error = ("DNS records point here but the verification token was not found."
			         if dns_points_here(doc.domain) else
			         "The domain does not point to the platform yet. DNS changes can take time to propagate.")
	except Exception as exc:
		error = f"Verification could not be completed: {exc}"[:240]
	now = now_datetime()
	doc.last_checked_on = now
	if ok:
		doc.status, doc.last_error, doc.verified_on = "Active", None, now
		doc.ssl_status = "Pending"
		if not frappe.db.exists("Public Portal Domain", {"website": doc.website, "is_primary": 1, "status": "Active"}):
			doc.is_primary = 1
	else:
		doc.status = "Pending Verification" if doc.status != "Active" else "Active"
		doc.last_error = error
		if doc.status == "Pending Verification" and doc.creation < add_to_date(now, days=-14):
			doc.status = "Failed"
	doc.save(ignore_permissions=True)
	if ok:
		provision_ssl(doc)
		frappe.get_doc("Participant Website", doc.website).log("Domain", message=f"{doc.domain} verified")
	return doc


def provision_ssl(doc):
	"""Ask the hosting layer for a certificate. Issuance itself belongs to the platform/reverse proxy."""
	s = resolver.settings()
	if s.ssl_mode == "Webhook" and s.ssl_webhook_url:
		try:
			import requests
			requests.post(s.ssl_webhook_url, json={"event": "domain_verified", "domain": doc.domain,
			                                      "website": doc.website}, timeout=8)
		except Exception:
			frappe.log_error(title="Portal SSL webhook")
	return doc


def check_ssl(domain):
	doc = frappe.get_doc("Public Portal Domain", domain)
	try:
		expiry = tls_expiry(doc.domain)
		doc.ssl_expires_on = expiry
		doc.ssl_status = "Issued" if expiry > now_datetime() else "Expired"
	except Exception:
		doc.ssl_status = "Pending" if doc.ssl_status in ("Pending", "Unknown") else "Failed"
	doc.ssl_checked_on = now_datetime()
	doc.save(ignore_permissions=True)
	return doc


def set_primary(domain):
	doc = frappe.get_doc("Public Portal Domain", domain)
	if doc.status != "Active":
		frappe.throw(_("Only a verified domain can be the primary domain."))
	ensure_single_primary(doc.website, doc.name)
	doc.is_primary = 1
	doc.save(ignore_permissions=True)
	return doc


def remove(domain):
	doc = frappe.get_doc("Public Portal Domain", domain)
	if doc.kind == "Subdomain":
		frappe.throw(_("The platform address cannot be removed."))
	was_primary = cint(doc.is_primary)
	site = doc.website
	frappe.delete_doc("Public Portal Domain", domain, ignore_permissions=True, force=True)
	if was_primary:
		fallback = frappe.db.get_value("Public Portal Domain", {"website": site, "status": "Active"}, "name")
		if fallback:
			frappe.db.set_value("Public Portal Domain", fallback, "is_primary", 1)


# ----------------------------------------------------------------------------- scheduled monitoring
def monitor():
	"""Re-verify pending domains and check certificates of active ones."""
	s = resolver.settings()
	for d in frappe.get_all("Public Portal Domain", filters={"kind": "Custom", "status": "Pending Verification"},
	                        pluck="name", limit=200):
		try:
			verify(d)
		except Exception:
			frappe.log_error(title=f"Portal domain verify {d}")
	if not cint(s.monitor_ssl):
		return
	warn = add_to_date(now_datetime(), days=cint(s.ssl_expiry_warning_days) or 14)
	for d in frappe.get_all("Public Portal Domain", filters={"kind": "Custom", "status": "Active"},
	                        fields=["name", "ssl_status", "ssl_expires_on", "website"], limit=500):
		try:
			doc = check_ssl(d.name)
			if doc.ssl_status in ("Failed", "Expired") or (doc.ssl_expires_on and doc.ssl_expires_on < warn):
				frappe.get_doc("Participant Website", doc.website).log(
					"Domain", status="Failed", message=f"Certificate problem for {doc.domain}: {doc.ssl_status}")
		except Exception:
			frappe.log_error(title=f"Portal ssl check {d.name}")


# ----------------------------------------------------------------------------- request -> website
def request_host():
	req = getattr(frappe.local, "request", None)
	return normalize(req.host) if req is not None and getattr(req, "host", None) else ""


def path_site(path):
	"""('/sites/<subdomain>/rest') -> (website name, prefix, rest) when path access is allowed."""
	if not cint(resolver.settings().allow_path_access):
		return None
	parts = cstr(path).strip("/").split("/")
	if len(parts) >= 2 and parts[0] == "sites":
		name = frappe.db.get_value("Participant Website", {"subdomain": parts[1].lower()})
		if name:
			return name, f"/sites/{parts[1].lower()}", "/".join(parts[2:])
	elif len(parts) == 2 and parts[0] == "sites":
		pass
	return None


def site_for_request(path=None, hint=None):
	"""The website a request is for: by host first, otherwise by the allowed /sites/<subdomain> path (or a
	hint from the enquiry form when path access is on). Returns (website doc | None, host, via_path)."""
	host = request_host()
	name, row = website_for_host(host)
	if name:
		return frappe.get_doc("Participant Website", name), host, False
	if hint and cint(resolver.settings().allow_path_access):
		name = frappe.db.get_value("Participant Website", {"subdomain": cstr(hint).lower()})
		if name:
			return frappe.get_doc("Participant Website", name), host, True
	if path is not None:
		hit = path_site(path)
		if hit:
			return frappe.get_doc("Participant Website", hit[0]), host, True
	return None, host, False


@frappe.whitelist()
def admin_verify(domain):
	frappe.only_for(("Marketplace Manager", "System Manager"))
	return verify(domain).status


@frappe.whitelist()
def admin_check_ssl(domain):
	frappe.only_for(("Marketplace Manager", "System Manager"))
	return check_ssl(domain).ssl_status
