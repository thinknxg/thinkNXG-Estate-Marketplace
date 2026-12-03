frappe.ui.form.on("Participant Website", {
	refresh(frm) {
		if (frm.is_new()) return;
		const act = (status, label) => frm.add_custom_button(label, () => {
			frappe.confirm(__("Set this website to {0}?", [status]), () =>
				frm.call("admin_set_status", { status }).then(() => frm.reload_doc()));
		}, __("Website"));
		if (frm.doc.status !== "Active") act("Active", __("Activate"));
		if (frm.doc.status === "Active") act("Suspended", __("Suspend"));
		if (frm.doc.status !== "Disabled") act("Disabled", __("Disable"));
		frm.add_custom_button(__("Clear cache"), () => frm.call("clear_website_cache").then(() => frappe.show_alert(__("Cache cleared"))), __("Website"));
		frm.add_custom_button(__("Domains"), () => frappe.set_route("List", "Public Portal Domain", { website: frm.doc.name }), __("View"));
		frm.add_custom_button(__("Enquiries"), () => frappe.set_route("List", "Marketplace Lead", { portal_website: frm.doc.name }), __("View"));
		frm.add_custom_button(__("Publish log"), () => frappe.set_route("List", "Public Portal Publish Log", { website: frm.doc.name }), __("View"));
	},
});
