frappe.ui.form.on("Marketplace Order", {
	refresh(frm) {
		if (frm.is_new() || !frappe.user.has_role(["Marketplace Finance", "Marketplace Manager", "System Manager"])) return;
		if (frm.doc.status === "Pending Payment") {
			frm.add_custom_button(__("Confirm payment received"), () =>
				frappe.prompt({ fieldname: "reference", fieldtype: "Data", label: __("Bank / payment reference"), reqd: 1 },
					(v) => frm.call("mp_confirm_manual_payment", v).then(() => frm.reload_doc()), __("Confirm payment")));
			frm.add_custom_button(__("Cancel order"), () =>
				frappe.confirm(__("Cancel this order?"), () => frm.call("mp_cancel").then(() => frm.reload_doc())));
		}
	},
});
