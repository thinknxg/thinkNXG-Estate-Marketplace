"""Marketplace notifications.

Each event renders an Email Template called "Marketplace: <Event>" (created at install, editable
in the desk), writes an in-app Notification Log for users who have one, and sends WhatsApp / SMS
where the channel is configured. Emails are queued (frappe.sendmail), so a slow mail server never
delays the visitor's request.
"""

import frappe
from frappe import _
from frappe.utils import cstr, get_url

EVENTS = {
	"New Enquiry": ("New enquiry for {{ listing_title }}",
	                "<p>{{ lead_name }} sent an enquiry about <a href=\"{{ listing_url }}\">{{ listing_title }}</a>.</p>"
	                "<p>{{ message }}</p><p><a href=\"{{ portal_url }}\">Open your leads</a></p>"),
	"New Viewing Request": ("Viewing request for {{ listing_title }}",
	                        "<p>{{ lead_name }} would like to view <a href=\"{{ listing_url }}\">{{ listing_title }}</a>"
	                        " on {{ preferred_date }} {{ preferred_time }}.</p><p><a href=\"{{ portal_url }}\">"
	                        "Confirm the viewing</a></p>"),
	"Enquiry Received": ("We sent your enquiry to {{ publisher }}",
	                     "<p>Thank you, {{ lead_name }}. {{ publisher }} has received your enquiry about "
	                     "<a href=\"{{ listing_url }}\">{{ listing_title }}</a> and will contact you.</p>"),
	"Property Approved": ("Your listing is live: {{ listing_title }}",
	                      "<p><a href=\"{{ listing_url }}\">{{ listing_title }}</a> is now on the marketplace until "
	                      "{{ expires_on }}.</p>"),
	"Property Rejected": ("Your listing needs changes: {{ listing_title }}",
	                      "<p>{{ listing_title }} was not approved: {{ reason }}</p><p>Edit it in your "
	                      "<a href=\"{{ portal_url }}\">portal</a> and submit it again.</p>"),
	"Property Suspended": ("Your listing was taken down: {{ listing_title }}",
	                       "<p>{{ listing_title }} was suspended: {{ reason }}</p>"),
	"Listing Expiring": ("{{ listing_title }} expires on {{ expires_on }}",
	                     "<p>Renew it from your <a href=\"{{ portal_url }}\">portal</a> to keep it on the website.</p>"),
	"Listing Expired": ("{{ listing_title }} has expired",
	                    "<p>It is no longer shown. Renew it from your <a href=\"{{ portal_url }}\">portal</a>.</p>"),
	"Subscription Expiring": ("Your {{ plan }} plan renews on {{ period_end }}",
	                          "<p>Your plan {{ plan }} ends on {{ period_end }}. "
	                          "<a href=\"{{ pay_url }}\">Renew now</a> to keep your listings live.</p>"),
	"Subscription Changed": ("Your plan is now {{ plan }}",
	                         "<p>Your marketplace plan is now <b>{{ plan }}</b>, valid until {{ period_end }}.</p>"),
	"Payment Successful": ("Payment received — {{ order }}",
	                       "<p>We received {{ amount }} for order {{ order }}. Invoice {{ invoice }} is in your "
	                       "<a href=\"{{ portal_url }}\">portal</a>.</p>"),
	"Payment Failed": ("Payment failed — {{ order }}",
	                   "<p>Your payment of {{ amount }} for order {{ order }} did not go through: {{ reason }}. "
	                   "<a href=\"{{ portal_url }}\">Try again</a>.</p>"),
	"Featured Placement Activated": ("{{ placement }} is active",
	                                 "<p>{{ subject }} is promoted as {{ placement }} until {{ end_on }}.</p>"),
	"New Lead Assigned": ("New lead assigned: {{ lead_name }}",
	                      "<p>You have a new lead for {{ listing_title }}. <a href=\"{{ portal_url }}\">Open it</a>.</p>"),
	"ERP Sync Failed": ("ERP synchronisation is failing for {{ installation }}",
	                    "<p>The marketplace could not deliver data to {{ installation }}: {{ error }}</p>"),
	"ERP Sync Completed": ("ERP connected: {{ installation }}",
	                       "<p>{{ installation }} is connected and synchronising with the marketplace.</p>"),
	"Search Alert": ("{{ count }} new properties for \"{{ search_name }}\"",
	                 "<p>New matches for your saved search:</p><ul>{% for l in listings %}<li><a href=\"{{ l.url }}\">"
	                 "{{ l.title }}</a> — {{ l.price }}</li>{% endfor %}</ul><p><a href=\"{{ search_url }}\">"
	                 "See all</a></p>"),
	"Verification Decision": ("Verification {{ status }}: {{ party }}",
	                          "<p>Your verification request for {{ party }} was {{ status }}.</p><p>{{ notes }}</p>"),
	"Team Invitation": ("You were added to {{ account }} on {{ marketplace }}",
	                    "<p>{{ inviter }} added you to {{ account }} as {{ role }}. Sign in to your "
	                    "<a href=\"{{ portal_url }}\">portal</a>.</p>"),
}


def template_name(event):
	return f"Marketplace: {event}"


def ensure_templates():
	for event, (subject, body) in EVENTS.items():
		name = template_name(event)
		if not frappe.db.exists("Email Template", name):
			frappe.get_doc({"doctype": "Email Template", "name": name, "subject": subject, "response_html": body,
			                "use_html": 1}).insert(ignore_permissions=True)


def portal_url(section=""):
	return get_url(f"/portal/{section}".rstrip("/"))


def email_configured():
	"""True when the site can send mail (a default outgoing Email Account, or mail settings in site_config)."""
	if frappe.flags.in_test:
		return True
	from thinknxg_estate_marketplace.utils.request_cache import store

	memo = store("notifications")
	if "email" not in memo:
		memo["email"] = bool(frappe.conf.get("mail_server") or frappe.db.exists(
			"Email Account", {"default_outgoing": 1, "enable_outgoing": 1}))
	return memo["email"]


def notify(event, recipients, context, users=None, reference=None, whatsapp=None, sms=None):
	"""recipients: emails; users: Users for an in-app notification; whatsapp: (phone, template, params)."""
	context = {"marketplace": frappe.db.get_single_value("Marketplace Settings", "marketplace_name"),
	           "portal_url": portal_url(), **context}
	recipients = sorted({cstr(r).strip() for r in recipients or [] if r and "@" in cstr(r)})
	subject = None
	if recipients and not email_configured():
		recipients = []  # no outgoing account: keep the in-app notification, skip mail instead of logging an error per event
	if recipients:
		name = template_name(event)
		if frappe.db.exists("Email Template", name):
			tpl = frappe.get_cached_doc("Email Template", name)
			subject = frappe.render_template(tpl.subject, context)
			message = frappe.render_template(tpl.response_html or tpl.response or "", context)
		else:
			subject, message = event, cstr(context)
		try:
			frappe.sendmail(recipients=recipients, subject=subject, message=message,
			                reference_doctype=reference[0] if reference else None,
			                reference_name=reference[1] if reference else None, delayed=True)
		except Exception:
			frappe.log_error(title=f"Marketplace: email '{event}' failed")
	for user in set(users or []):
		if not user or user in ("Guest", "Administrator"):
			continue
		try:
			frappe.get_doc({
				"doctype": "Notification Log", "for_user": user, "type": "Alert",
				"subject": subject or frappe.render_template(EVENTS.get(event, (event,))[0], context),
				"document_type": reference[0] if reference else None,
				"document_name": reference[1] if reference else None,
			}).insert(ignore_permissions=True)
		except Exception:
			frappe.log_error(title="Marketplace: in-app notification failed")
	if whatsapp:
		from thinknxg_estate_marketplace.services.messaging import send_whatsapp_template
		send_whatsapp_template(*whatsapp)
	if sms:
		from thinknxg_estate_marketplace.services.messaging import send_sms
		send_sms(*sms)


# ----------------------------------------------------------------------------- event helpers
def account_contacts(account):
	"""Emails and users of the account's admins (who receive account-level notices)."""
	doc = frappe.db.get_value("Marketplace Account", account, ["email", "primary_user", "billing_email"], as_dict=True)
	admins = frappe.get_all("Marketplace Account Member", filters={"parent": account, "member_role": "Admin",
	                                                               "parenttype": "Marketplace Account"}, pluck="user")
	users = set(admins) | ({doc.primary_user} if doc and doc.primary_user else set())
	emails = set(users) | ({doc.email} if doc and doc.email else set())
	return list(emails), list(users)


def listing_status_changed(doc, old):
	emails, users = account_contacts(doc.account)
	url = get_url(f"/listing/{doc.route}")
	event = {"Published": "Property Approved", "Rejected": "Property Rejected", "Suspended": "Property Suspended",
	         "Expired": "Listing Expired"}.get(doc.status)
	if event:
		notify(event, emails, {"listing_title": doc.title, "listing_url": url, "reason": doc.moderation_notes,
		                       "expires_on": doc.expires_on, "portal_url": portal_url("listings")},
		       users=users, reference=(doc.doctype, doc.name))


def listing_expiring(row):
	emails, users = account_contacts(row.account)
	notify("Listing Expiring", emails, {"listing_title": row.title, "expires_on": row.expires_on,
	                                    "portal_url": portal_url("listings")},
	       users=users, reference=("Marketplace Property Listing", row.name))


def new_lead(lead, listing_doc=None):
	"""Tell the agent (or the account admins) and acknowledge the enquirer."""
	title = listing_doc.title if listing_doc else (lead.project or _("your profile"))
	url = get_url(f"/listing/{listing_doc.route}") if listing_doc else portal_url()
	recipients, users = [], []
	agent = frappe.db.get_value("Marketplace Agent", lead.agent, ["email", "user", "whatsapp"], as_dict=True) \
		if lead.agent else None
	if agent and (agent.email or agent.user):
		recipients = [agent.email or agent.user]
		users = [agent.user] if agent.user else []
	else:
		recipients, users = account_contacts(lead.account)
	event = "New Viewing Request" if lead.lead_type == "Viewing Request" else "New Enquiry"
	ctx = {"lead_name": lead.full_name, "listing_title": title, "listing_url": url, "message": lead.message or "",
	       "preferred_date": lead.preferred_date or "", "preferred_time": lead.preferred_time or "",
	       "portal_url": portal_url("leads")}
	s = frappe.get_cached_doc("Marketplace Settings")
	wa = None
	if agent and agent.whatsapp and s.whatsapp_template_new_lead:
		wa = (agent.whatsapp, s.whatsapp_template_new_lead, [lead.full_name, title])
	notify(event, recipients, ctx, users=users, reference=("Marketplace Lead", lead.name), whatsapp=wa)
	if lead.email:
		publisher = frappe.db.get_value("Marketplace Account", lead.account, "account_name")
		notify("Enquiry Received", [lead.email], {**ctx, "publisher": publisher})
