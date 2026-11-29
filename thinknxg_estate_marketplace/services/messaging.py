"""Outbound WhatsApp (Meta WhatsApp Cloud API template messages) and SMS (Frappe SMS Settings).

Both are optional and off by default. Failures are logged, never raised into the user's request.
"""

import re

import frappe
from frappe.utils import cint, cstr

GRAPH = "https://graph.facebook.com"


def normalise_phone(phone):
	digits = re.sub(r"[^\d+]", "", cstr(phone))
	if digits.startswith("00"):
		digits = "+" + digits[2:]
	return digits if 8 <= len(digits.lstrip("+")) <= 15 else None


def whatsapp_enabled():
	s = frappe.get_cached_doc("Marketplace Settings")
	return cint(s.whatsapp_enabled) and s.whatsapp_phone_number_id


def send_whatsapp_template(to, template, parameters=None, language=None):
	"""Send an approved template message. Returns the provider message id or None."""
	s = frappe.get_cached_doc("Marketplace Settings")
	to = normalise_phone(to)
	if not (whatsapp_enabled() and to and template):
		return None
	token = s.get_password("whatsapp_access_token", raise_exception=False)
	if not token:
		return None
	body = {
		"messaging_product": "whatsapp", "to": to.lstrip("+"), "type": "template",
		"template": {
			"name": template, "language": {"code": language or s.whatsapp_language or "en"},
			"components": [{"type": "body", "parameters": [{"type": "text", "text": cstr(p)[:1000]}
			                                                for p in (parameters or [])]}],
		},
	}
	try:
		import requests
		r = requests.post(f"{GRAPH}/{s.whatsapp_api_version or 'v21.0'}/{s.whatsapp_phone_number_id}/messages",
		                  json=body, headers={"Authorization": f"Bearer {token}"}, timeout=15)
		r.raise_for_status()
		return (r.json().get("messages") or [{}])[0].get("id")
	except Exception:
		frappe.log_error(title="Marketplace: WhatsApp send failed", message=f"to={to} template={template}")
		return None


def send_sms(to, message):
	if not cint(frappe.db.get_single_value("Marketplace Settings", "sms_enabled")):
		return False
	to = normalise_phone(to)
	if not to:
		return False
	try:
		from frappe.core.doctype.sms_settings.sms_settings import send_sms as frappe_send_sms
		frappe_send_sms([to], cstr(message)[:480], success_msg=False)
		return True
	except Exception:
		frappe.log_error(title="Marketplace: SMS send failed", message=f"to={to}")
		return False
