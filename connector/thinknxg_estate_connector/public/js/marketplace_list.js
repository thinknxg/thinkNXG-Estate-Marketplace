// "Publish to marketplace" bulk action on the Property and Unit lists. Extends, never replaces,
// any list settings thinkNXG Estate defines for these DocTypes.
["Property", "Unit"].forEach((doctype) => {
	const settings = (frappe.listview_settings[doctype] = frappe.listview_settings[doctype] || {});
	const previous = settings.onload;
	settings.onload = function (listview) {
		if (previous) previous.apply(this, arguments);
		const run = (transaction_type) => {
			const names = listview.get_checked_items(true);
			if (!names.length) return frappe.msgprint(__("Select the records to publish."));
			frappe.call({
				method: "thinknxg_estate_connector.api.bulk_publish",
				args: { doctype, names, transaction_type },
				freeze: true,
				freeze_message: __("Publishing to thinkNXG Estate Marketplace…"),
			}).then((r) => {
				const rows = r.message || [];
				const ok = rows.filter((x) => x.ok || x.listing).length;
				frappe.msgprint(__("Sent {0} records. Accepted: {1}. Failed: {2}.", [names.length, ok, rows.length - ok]));
				listview.refresh();
			});
		};
		listview.page.add_actions_menu_item(__("Publish to marketplace (rent)"), () => run("Rent"), false);
		listview.page.add_actions_menu_item(__("Publish to marketplace (sale)"), () => run("Sale"), false);
	};
});
