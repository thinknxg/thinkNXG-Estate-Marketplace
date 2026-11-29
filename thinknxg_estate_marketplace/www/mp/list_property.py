from frappe import _

from thinknxg_estate_marketplace.services import seo
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1


def get_context(context):
	site_context(context, active="list")
	seo.apply(context, _("List your property"), _("Publish your property for sale or rent for free and reach buyers "
	                                              "and tenants."), canonical="/list-your-property")
	return context
