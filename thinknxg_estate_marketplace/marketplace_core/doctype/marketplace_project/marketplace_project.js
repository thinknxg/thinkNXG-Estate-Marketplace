frappe.ui.form.on("Marketplace Project", {
	refresh(frm) {
		if (frm.is_new() || !frappe.user.has_role(["Marketplace Moderator", "Marketplace Manager", "System Manager"])) return;
		if (frm.doc.is_public) frm.add_web_link(`/project/${frm.doc.route}`, __("View on website"));
		const set = (status, needNote) => {
			const go = (note) => frm.call("mp_set_status", { status, note }).then(() => frm.reload_doc());
			needNote ? frappe.prompt({ fieldname: "note", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
				(v) => go(v.note)) : go();
		};
		if (frm.doc.status !== "Published") frm.add_custom_button(__("Publish"), () => set("Published"), __("Moderate"));
		if (frm.doc.status === "Pending Review") frm.add_custom_button(__("Reject"), () => set("Rejected", true), __("Moderate"));
		if (frm.doc.status === "Published") frm.add_custom_button(__("Suspend"), () => set("Suspended", true), __("Moderate"));
	},
});
