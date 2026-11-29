frappe.ui.form.on("Marketplace Connector Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Test connection"), () => frm.save().then(() =>
			frappe.call({ method: "thinknxg_estate_connector.api.test_connection", freeze: true }).then((r) => {
				frappe.msgprint({ title: __("Connected"), indicator: "green",
					message: __("Account: {0}<br>Plan: {1}", [r.message.account_name, (r.message.entitlements || {}).plan_name]) });
				frm.reload_doc();
			})));
	},
});
