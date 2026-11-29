frappe.listview_settings["Marketplace Property Listing"] = {
	add_fields: ["status", "is_suspicious", "featured_level"],
	get_indicator(doc) {
		const colors = { Published: "green", "Pending Review": "orange", Rejected: "red", Suspended: "red",
			Draft: "gray", Unpublished: "gray", Expired: "gray", Archived: "blue" };
		return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
	},
};
