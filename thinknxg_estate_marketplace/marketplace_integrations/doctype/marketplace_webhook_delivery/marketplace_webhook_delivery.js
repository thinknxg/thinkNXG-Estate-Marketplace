frappe.ui.form.on("Marketplace Webhook Delivery", {
	refresh(frm) {
		if (!frm.is_new() && frm.doc.status !== "Delivered") {
			frm.add_custom_button(__("Retry now"), () => frm.call("mp_retry").then((r) => {
				frappe.show_alert(r.message); frm.reload_doc();
			}));
		}
	},
});
