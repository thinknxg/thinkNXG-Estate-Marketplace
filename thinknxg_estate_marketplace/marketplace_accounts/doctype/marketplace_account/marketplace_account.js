frappe.ui.form.on("Marketplace Account", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.public_profile && frm.doc.account_type !== "ERP Customer") {
			const prefix = frm.doc.account_type === "Developer" ? "developer" : "agency";
			frm.add_web_link(`/${prefix}/${frm.doc.slug}`, __("View profile"));
		}
		if (frappe.user.has_role(["Marketplace Manager", "Marketplace Finance", "System Manager"])) {
			frm.add_custom_button(__("Grant featured credits"), () =>
				frappe.prompt([
					{ fieldname: "credits", fieldtype: "Int", label: __("Credits"), reqd: 1 },
					{ fieldname: "expires_on", fieldtype: "Date", label: __("Expires on") },
					{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
				], (v) => frm.call("mp_grant_credits", v).then(() => frappe.show_alert(__("Credits granted"))),
				__("Grant credits")), __("Manage"));
		}
		if (frappe.user.has_role(["Marketplace Manager", "System Manager"])) {
			frm.add_custom_button(__("Assign plan"), () =>
				frappe.prompt([
					{ fieldname: "plan", fieldtype: "Link", options: "Marketplace Subscription Plan", label: __("Plan"), reqd: 1 },
					{ fieldname: "billing_cycle", fieldtype: "Select", options: "Monthly\nQuarterly\nAnnual", default: "Annual", label: __("Billing cycle") },
				], (v) => frm.call("mp_assign_plan", v).then(() => frm.reload_doc()), __("Assign plan without payment")),
				__("Manage"));
		}
		if (frappe.user.has_role(["Marketplace Manager", "Marketplace Moderator", "System Manager"])) {
			const next = frm.doc.status === "Active" ? "Suspended" : "Active";
			frm.add_custom_button(next === "Suspended" ? __("Suspend account") : __("Reinstate account"),
				() => frappe.confirm(__("Change account status to {0}?", [__(next)]),
					() => frm.call("mp_set_status", { status: next }).then(() => frm.reload_doc())), __("Manage"));
		}
	},
});
