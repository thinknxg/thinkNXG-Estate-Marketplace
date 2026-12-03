frappe.ui.form.on("Public Portal Domain", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.kind !== "Custom") return;
		frm.add_custom_button(__("Verify now"), () => frappe.call({ method: "thinknxg_estate_marketplace.public_portal.services.domain_router.admin_verify", args: { domain: frm.doc.name } }).then(() => frm.reload_doc()));
		frm.add_custom_button(__("Check SSL"), () => frappe.call({ method: "thinknxg_estate_marketplace.public_portal.services.domain_router.admin_check_ssl", args: { domain: frm.doc.name } }).then(() => frm.reload_doc()));
	},
});
