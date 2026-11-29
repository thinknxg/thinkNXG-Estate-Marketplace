import frappe
from frappe import _

from thinknxg_estate_marketplace.api.billing import public_plans
from thinknxg_estate_marketplace.services import seo
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1


def get_context(context):
	site_context(context, active="pricing")
	context.plans = public_plans("web")
	context.erp_plans = public_plans("erp")
	context.packages = frappe.get_all("Marketplace Promotion Package", filters={"is_active": 1},
	                                  fields=["package_name", "placement", "duration_days", "price", "currency",
	                                          "credits_cost"], order_by="sort_order asc")
	seo.apply(context, _("Plans and pricing"), _("Free and paid plans for owners, agents, agencies, developers and "
	                                             "thinkNXG Estate ERP customers."), canonical="/pricing")
	return context
