// Marketplace buttons on Property and Unit forms (thinkNXG Estate Marketplace Connector).
(function () {
	const PKGS = ["Featured Listing - 7 Days", "Featured Listing - 30 Days", "Premium Listing - 30 Days",
		"Spotlight Listing - 7 Days", "Homepage Featured - 7 Days", "Top Search Placement - 15 Days"];
	function setup(frm) {
		if (frm.is_new()) return;
		frappe.call({ method: "thinknxg_estate_connector.api.publication_for", args: { doctype: frm.doctype, name: frm.doc.name } })
			.then((r) => {
				const m = r.message || {};
				if (!m.enabled) return;
				const pub = m.publication;
				const group = __("Marketplace");
				const publish = (txn) => frappe.call({ method: "thinknxg_estate_connector.api.publish", freeze: true,
					args: { doctype: frm.doctype, name: frm.doc.name, transaction_type: txn } }).then((x) => {
					const res = x.message || {};
					if (res.error) frappe.msgprint({ title: __("Marketplace"), message: res.error, indicator: "orange" });
					else frappe.show_alert({ message: __("Marketplace: {0}", [res.status]), indicator: "green" });
					frm.reload_doc();
				});
				frm.add_custom_button(pub ? __("Sync now") : __("Publish for rent"), () => publish(pub ? null : "Rent"), group);
				if (!pub) frm.add_custom_button(__("Publish for sale"), () => publish("Sale"), group);
				if (pub) {
					if (pub.marketplace_url) frm.add_web_link(pub.marketplace_url, __("View on marketplace"));
					frm.dashboard.add_comment(__("Marketplace: {0}{1}", [pub.marketplace_status || pub.status,
						pub.last_error ? " — " + pub.last_error : ""]), pub.status === "Published" ? "green" : "orange", true);
					frm.add_custom_button(__("Feature"), () => frappe.prompt({ fieldname: "package", fieldtype: "Select", options: PKGS.join("\n"),
						label: __("Placement (paid with featured credits)"), reqd: 1 }, (v) => frappe.call({ method: "thinknxg_estate_connector.api.feature",
						args: { publication: pub.name, package: v.package }, freeze: true }).then(() => { frappe.show_alert(__("Featured")); frm.reload_doc(); })), group);
					frm.add_custom_button(__("Unpublish"), () => frappe.confirm(__("Take this off the marketplace?"), () =>
						frappe.call({ method: "thinknxg_estate_connector.api.unpublish", args: { publication: pub.name } }).then(() => frm.reload_doc())), group);
				}
			});
	}
	frappe.ui.form.on("Property", { refresh: setup });
	frappe.ui.form.on("Unit", { refresh: setup });
})();
