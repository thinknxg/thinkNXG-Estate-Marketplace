// Copyright (c) 2026, Kreatao and contributors
frappe.ui.form.on("Marketplace Property Listing", {
	refresh(frm) {
		if (frm.is_new()) return;
		const mod = frappe.user.has_role(["Marketplace Moderator", "Marketplace Manager", "System Manager"]);
		if (frm.doc.is_public) {
			frm.add_web_link(`/listing/${frm.doc.route}`, __("View on website"));
		}
		if (frm.doc.is_suspicious) {
			frm.dashboard.set_headline_alert(
				`<div class="text-danger">${__("Fraud signals")}: ${frappe.utils.escape_html(frm.doc.suspicion_reasons || "")}</div>`
			);
		}
		if (!mod) return;
		const call = (method, args) =>
			frm.call(method, args).then(() => frm.reload_doc());
		if (["Pending Review", "Suspended", "Rejected"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Approve"), () => call("mp_approve"), __("Moderate"));
		}
		if (frm.doc.status === "Pending Review") {
			frm.add_custom_button(__("Reject"), () =>
				frappe.prompt({ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
					(v) => call("mp_reject", { reason: v.reason }), __("Reject listing")), __("Moderate"));
		}
		if (["Published", "Pending Review"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Suspend"), () =>
				frappe.prompt({ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
					(v) => call("mp_suspend", { reason: v.reason }), __("Suspend listing")), __("Moderate"));
		}
		frm.add_custom_button(__("Reprocess photos"), () => call("mp_reprocess_media"), __("Moderate"));
	},
});
