frappe.ui.form.on("Marketplace Verification Request", {
	refresh(frm) {
		if (frm.is_new() || !["Pending", "More Information Required"].includes(frm.doc.status)) return;
		if (!frappe.user.has_role(["Marketplace Moderator", "Marketplace Manager", "System Manager"])) return;
		const decide = (decision, needNote) => {
			const go = (notes) => frm.call("mp_decide", { decision, notes }).then(() => frm.reload_doc());
			needNote ? frappe.prompt({ fieldname: "notes", fieldtype: "Small Text", label: __("Notes for the applicant"), reqd: 1 },
				(v) => go(v.notes)) : go(frm.doc.reviewer_notes);
		};
		frm.add_custom_button(__("Approve"), () => decide("Approved"), __("Decide"));
		frm.add_custom_button(__("Ask for more information"), () => decide("More Information Required", true), __("Decide"));
		frm.add_custom_button(__("Reject"), () => decide("Rejected", true), __("Decide"));
	},
});
