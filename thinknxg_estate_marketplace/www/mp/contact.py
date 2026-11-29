from frappe import _

from thinknxg_estate_marketplace.services import seo
from thinknxg_estate_marketplace.services.site import site_context

no_cache = 1


def get_context(context):
	site_context(context)
	seo.apply(context, _("Contact us"), canonical="/contact-us")
	return context
