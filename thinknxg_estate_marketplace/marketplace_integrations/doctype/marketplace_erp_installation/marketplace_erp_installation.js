frappe.ui.form.on("Marketplace ERP Installation", {
	refresh(frm) {
		if (frm.is_new() || !frappe.user.has_role(["Marketplace Manager", "System Manager"])) return;
		const set = (status) => frappe.confirm(__("Set this installation to {0}?", [__(status)]),
			() => frm.call("mp_set_status", { status }).then(() => frm.reload_doc()));
		if (frm.doc.status !== "Active" && frm.doc.status !== "Revoked") frm.add_custom_button(__("Activate"), () => set("Active"), __("Status"));
		if (frm.doc.status === "Active") frm.add_custom_button(__("Suspend"), () => set("Suspended"), __("Status"));
		if (frm.doc.status !== "Revoked") frm.add_custom_button(__("Revoke"), () => set("Revoked"), __("Status"));
	},
});
