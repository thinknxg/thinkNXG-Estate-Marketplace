"""Starter data: categories, amenities, locations, plans, promotion packages, credit packs, tax rules.

Everything here is created only when missing, so administrators can rename, re-price or delete
seeded records and a later migrate will not put them back.
"""

R, C, L, H = "Residential", "Commercial", "Land", "Hospitality"
CATEGORIES = [
	# name, segment, slug, icon, has_bedrooms, arabic
	("Apartment", R, "apartment", "building", 1, "شقة"),
	("Villa", R, "villa", "home", 1, "فيلا"),
	("Independent House", R, "independent-house", "home", 1, "منزل مستقل"),
	("Townhouse", R, "townhouse", "home", 1, "تاون هاوس"),
	("Studio", R, "studio", "building", 0, "استوديو"),
	("Penthouse", R, "penthouse", "building", 1, "بنتهاوس"),
	("Duplex", R, "duplex", "building", 1, "دوبلكس"),
	("Farmhouse", R, "farmhouse", "home", 1, "مزرعة"),
	("Shared Accommodation", R, "shared-accommodation", "users", 1, "سكن مشترك"),
	("Residential Plot", L, "residential-plot", "map", 0, "أرض سكنية"),
	("Office", C, "office", "briefcase", 0, "مكتب"),
	("Retail Shop", C, "retail-shop", "store", 0, "محل تجاري"),
	("Shopping Space", C, "shopping-space", "store", 0, "مساحة تسوق"),
	("Warehouse", C, "warehouse", "warehouse", 0, "مستودع"),
	("Industrial Property", C, "industrial", "factory", 0, "عقار صناعي"),
	("Commercial Building", C, "commercial-building", "building2", 0, "مبنى تجاري"),
	("Commercial Land", L, "commercial-land", "map", 0, "أرض تجارية"),
	("Co-working Space", C, "co-working", "users", 0, "مساحة عمل مشتركة"),
	("Hotel", H, "hotel", "hotel", 1, "فندق"),
	("Hospitality Property", H, "hospitality", "hotel", 1, "عقار ضيافة"),
]

AMENITIES = [
	("Swimming Pool", "Wellness", "pool", "مسبح"), ("Gym", "Wellness", "dumbbell", "نادي رياضي"),
	("Covered Parking", "Building", "car", "موقف مغطى"), ("Security", "Security", "shield", "أمن"),
	("CCTV", "Security", "camera", "كاميرات مراقبة"), ("Elevator", "Building", "elevator", "مصعد"),
	("Central Air Conditioning", "Unit", "snowflake", "تكييف مركزي"), ("Balcony", "Unit", "balcony", "شرفة"),
	("Built-in Wardrobes", "Unit", "wardrobe", "خزائن مدمجة"), ("Kitchen Appliances", "Unit", "kitchen", "أجهزة مطبخ"),
	("Maid's Room", "Unit", "door", "غرفة خادمة"), ("Private Garden", "Outdoor", "tree", "حديقة خاصة"),
	("Children's Play Area", "Community", "child", "منطقة ألعاب أطفال"), ("Sea View", "Outdoor", "waves", "إطلالة بحرية"),
	("Pets Allowed", "Unit", "paw", "يسمح بالحيوانات الأليفة"), ("Concierge", "Building", "bell", "كونسيرج"),
	("Barbecue Area", "Outdoor", "flame", "منطقة شواء"), ("Jacuzzi", "Wellness", "bath", "جاكوزي"),
	("Steam and Sauna", "Wellness", "sauna", "ساونا"), ("High-speed Internet", "Building", "wifi", "إنترنت عالي السرعة"),
	("Meeting Rooms", "Business", "presentation", "قاعات اجتماعات"), ("Loading Bay", "Business", "truck", "منطقة تحميل"),
	("Power Backup", "Building", "bolt", "طاقة احتياطية"), ("Visitor Parking", "Community", "car", "موقف للزوار"),
]

# country, [(type, name, arabic, lat, lng, popular, children)]
LOCATIONS = [
	("Oman", "عُمان", 21.4735, 55.9754, [
		("State", "Muscat Governorate", "محافظة مسقط", 23.588, 58.3829, 0, [
			("City", "Muscat", "مسقط", 23.588, 58.3829, 1, [
				("Area", "Al Khuwair", "الخوير", 23.594, 58.437, 1, []),
				("Area", "Qurum", "القرم", 23.616, 58.480, 1, []),
				("Area", "Madinat Al Sultan Qaboos", "مدينة السلطان قابوس", 23.600, 58.400, 0, []),
				("Area", "Al Mouj", "الموج", 23.630, 58.280, 1, []),
				("Area", "Bausher", "بوشر", 23.560, 58.400, 0, []),
				("Area", "Al Ghubrah", "الغبرة", 23.590, 58.390, 0, []),
				("Area", "Ruwi", "روي", 23.590, 58.540, 0, []),
			]),
			("City", "Seeb", "السيب", 23.670, 58.190, 0, []),
		]),
		("State", "Dhofar Governorate", "محافظة ظفار", 17.019, 54.089, 0, [
			("City", "Salalah", "صلالة", 17.019, 54.089, 1, []),
		]),
	]),
	("United Arab Emirates", "الإمارات العربية المتحدة", 23.4241, 53.8478, [
		("State", "Dubai Emirate", "إمارة دبي", 25.2048, 55.2708, 0, [
			("City", "Dubai", "دبي", 25.2048, 55.2708, 1, [
				("Area", "Dubai Marina", "دبي مارينا", 25.0805, 55.1403, 1, []),
				("Area", "Downtown Dubai", "وسط مدينة دبي", 25.1972, 55.2744, 1, []),
				("Area", "Business Bay", "الخليج التجاري", 25.1850, 55.2650, 1, []),
				("Area", "Jumeirah Village Circle", "قرية جميرا الدائرية", 25.0606, 55.2097, 0, []),
				("Area", "Palm Jumeirah", "نخلة جميرا", 25.1124, 55.1390, 1, []),
			]),
		]),
		("State", "Abu Dhabi Emirate", "إمارة أبوظبي", 24.4539, 54.3773, 0, [
			("City", "Abu Dhabi", "أبوظبي", 24.4539, 54.3773, 1, [
				("Area", "Al Reem Island", "جزيرة الريم", 24.4990, 54.4060, 0, []),
				("Area", "Saadiyat Island", "جزيرة السعديات", 24.5450, 54.4340, 0, []),
			]),
		]),
	]),
	("Saudi Arabia", "المملكة العربية السعودية", 23.8859, 45.0792, [
		("State", "Riyadh Province", "منطقة الرياض", 24.7136, 46.6753, 0, [
			("City", "Riyadh", "الرياض", 24.7136, 46.6753, 1, [
				("Area", "Al Olaya", "العليا", 24.6907, 46.6851, 0, []),
				("Area", "Al Malqa", "الملقا", 24.8100, 46.6100, 0, []),
			]),
		]),
		("State", "Makkah Province", "منطقة مكة المكرمة", 21.4858, 39.1925, 0, [
			("City", "Jeddah", "جدة", 21.4858, 39.1925, 1, []),
		]),
	]),
	("India", "الهند", 20.5937, 78.9629, [
		("State", "Maharashtra", "ماهاراشترا", 19.7515, 75.7139, 0, [
			("City", "Mumbai", "مومباي", 19.0760, 72.8777, 1, [
				("Area", "Bandra West", "باندرا", 19.0596, 72.8295, 0, []),
				("Area", "Andheri", "أنديري", 19.1136, 72.8697, 0, []),
				("Area", "Powai", "بواي", 19.1176, 72.9060, 0, []),
			]),
			("City", "Pune", "بونه", 18.5204, 73.8567, 0, []),
		]),
		("State", "Karnataka", "كارناتاكا", 15.3173, 75.7139, 0, [
			("City", "Bengaluru", "بنغالورو", 12.9716, 77.5946, 1, [
				("Area", "Whitefield", "وايتفيلد", 12.9698, 77.7500, 0, []),
				("Area", "Koramangala", "كورامانجالا", 12.9352, 77.6245, 0, []),
			]),
		]),
	]),
	("United Kingdom", "المملكة المتحدة", 55.3781, -3.4360, [
		("State", "England", "إنجلترا", 52.3555, -1.1743, 0, [
			("City", "London", "لندن", 51.5072, -0.1276, 1, [
				("Area", "Canary Wharf", "كناري وارف", 51.5054, -0.0235, 0, []),
				("Area", "Kensington", "كنسينغتون", 51.4991, -0.1938, 0, []),
			]),
		]),
	]),
]

# code, name, audience, sort, monthly, quarterly, annual, trial, highlight, entitlements, features
PLANS = [
	("FREE", "Free", "Any", 1, 0, 0, 0, 0, None,
	 dict(is_free=1, max_active_listings=2, listing_duration_days=30, max_media_per_listing=8, max_agents=1,
	      lead_visibility="Limited", analytics_level="Basic"),
	 ["Up to 2 active listings", "Standard listing for 30 days", "Basic property dashboard", "Public profile"]),
	("STARTER", "Starter", "Any", 2, 19, 54, 190, 14, None,
	 dict(max_active_listings=10, listing_duration_days=60, max_media_per_listing=20, max_agents=1,
	      featured_credits_per_cycle=2, priority_boost=1, lead_visibility="Full", analytics_level="Standard"),
	 ["Up to 10 active listings", "Listings stay live for 60 days", "Full enquiry contact details",
	  "Listing performance statistics", "2 featured credits a month"]),
	("PROFESSIONAL", "Professional", "Agent", 3, 49, 139, 490, 14, "Most popular",
	 dict(max_active_listings=40, listing_duration_days=90, max_media_per_listing=40, max_agents=1,
	      featured_credits_per_cycle=8, priority_boost=3, lead_visibility="Full", analytics_level="Advanced",
	      agent_profile_promotion=1),
	 ["Up to 40 active listings", "Priority placement in search", "Advanced lead management and analytics",
	  "8 featured credits a month", "Agent profile promotion"]),
	("AGENCY", "Agency", "Agency", 4, 199, 569, 1990, 14, None,
	 dict(max_active_listings=250, listing_duration_days=90, max_media_per_listing=50, max_agents=25, max_branches=10,
	      featured_credits_per_cycle=30, priority_boost=5, lead_visibility="Full", analytics_level="Advanced",
	      team_management=1, lead_distribution=1, bulk_publish=1, erp_integration=1, api_access=1,
	      max_erp_installations=1, api_requests_per_day=20000, sync_interval_minutes=30, agent_profile_promotion=1),
	 ["Up to 250 active listings and 25 agents", "Team management and lead distribution",
	  "thinkNXG Estate ERP publishing and API access", "Bulk publishing", "30 featured credits a month",
	  "Agency-branded profile and team reporting"]),
	("ENTERPRISE", "Enterprise", "Any", 5, 599, 1699, 5990, 0, None,
	 dict(unlimited_listings=1, listing_duration_days=120, max_media_per_listing=60, max_agents=500, max_branches=100,
	      featured_credits_per_cycle=120, priority_boost=8, lead_visibility="Full", analytics_level="Advanced",
	      team_management=1, lead_distribution=1, bulk_publish=1, erp_integration=1, api_access=1,
	      max_erp_installations=10, api_requests_per_day=200000, sync_interval_minutes=5, agent_profile_promotion=1,
	      max_connected_agencies=50),
	 ["Unlimited listings, branches and agents", "Up to 10 ERP installations", "Advanced API access",
	  "120 featured credits a month", "Priority placement", "Dedicated support"]),
	("ERP_CONNECT", "ERP Connect", "ERP Customer", 6, 99, 279, 990, 30, None,
	 dict(max_active_listings=100, listing_duration_days=90, max_media_per_listing=40, max_agents=10,
	      featured_credits_per_cycle=10, priority_boost=4, lead_visibility="Full", analytics_level="Advanced",
	      team_management=1, bulk_publish=1, erp_integration=1, api_access=1, max_erp_installations=1,
	      api_requests_per_day=20000, sync_interval_minutes=30, max_connected_agencies=1),
	 ["Publish up to 100 properties from thinkNXG Estate ERP", "Prices, photos and availability kept in sync",
	  "Marketplace leads delivered to your ERP CRM", "10 featured credits a month"]),
	("ERP_CONNECT_PLUS", "ERP Connect Plus", "ERP Customer", 7, 299, 849, 2990, 30, None,
	 dict(max_active_listings=1000, listing_duration_days=120, max_media_per_listing=60, max_agents=50,
	      featured_credits_per_cycle=50, priority_boost=6, lead_visibility="Full", analytics_level="Advanced",
	      team_management=1, lead_distribution=1, bulk_publish=1, erp_integration=1, api_access=1,
	      max_erp_installations=5, api_requests_per_day=100000, sync_interval_minutes=10, max_connected_agencies=10),
	 ["Publish up to 1,000 properties from up to 5 ERP installations", "Faster synchronisation",
	  "Lead distribution across agents", "50 featured credits a month"]),
]

PACKAGES = [
	# name, placement, days, price, credits
	("Featured Listing - 7 Days", "Featured Listing", 7, 9, 1),
	("Featured Listing - 15 Days", "Featured Listing", 15, 16, 2),
	("Featured Listing - 30 Days", "Featured Listing", 30, 29, 3),
	("Premium Listing - 30 Days", "Premium Listing", 30, 49, 5),
	("Spotlight Listing - 7 Days", "Spotlight Listing", 7, 39, 4),
	("Top Search Placement - 15 Days", "Top Search Placement", 15, 35, 4),
	("Homepage Featured - 7 Days", "Homepage Featured", 7, 59, 6),
	("Location Promotion - 30 Days", "Location Promotion", 30, 45, 5),
	("Category Promotion - 30 Days", "Category Promotion", 30, 39, 4),
	("Featured Agent - 30 Days", "Featured Agent", 30, 49, 5),
	("Featured Agency - 30 Days", "Featured Agency", 30, 149, 15),
	("Featured Developer - 30 Days", "Featured Developer", 30, 199, 20),
	("Featured Project - 30 Days", "Featured Project", 30, 149, 15),
]

CREDIT_PACKS = [("5 Featured Credits", 5, 25), ("20 Featured Credits", 20, 90), ("60 Featured Credits", 60, 240)]

TAX_RULES = [("Oman", "VAT", 5), ("United Arab Emirates", "VAT", 5), ("Saudi Arabia", "VAT", 15),
             ("Bahrain", "VAT", 10), ("India", "GST", 18), ("United Kingdom", "VAT", 20)]

EXCHANGE_RATES = [("OMR", 2.6008), ("AED", 0.2723), ("SAR", 0.2666), ("BHD", 2.6596), ("QAR", 0.2747),
                  ("KWD", 3.2520), ("INR", 0.0118), ("GBP", 1.27), ("EUR", 1.08)]


# Public Portal entitlements per plan: (website, customization, premium themes, analytics, custom domains)
PORTAL_PLAN = {
	"FREE": dict(portal_website=1, portal_customization=0, portal_premium_themes=0, portal_analytics=0,
	             portal_max_domains=0),
	"STARTER": dict(portal_website=1, portal_customization=1, portal_premium_themes=0, portal_analytics=1,
	                portal_max_domains=0),
	"PROFESSIONAL": dict(portal_website=1, portal_customization=1, portal_premium_themes=1, portal_analytics=1,
	                     portal_max_domains=1),
	"AGENCY": dict(portal_website=1, portal_customization=1, portal_premium_themes=1, portal_analytics=1,
	               portal_max_domains=3),
	"ENTERPRISE": dict(portal_website=1, portal_customization=1, portal_premium_themes=1, portal_analytics=1,
	                   portal_max_domains=10),
}

PORTAL_THEMES = [
	# name, type, layout, premium, primary, secondary, font, description
	("Agent Classic", "Agent", "Classic", 0, "#0F766E", "#0B3B4A", "Modern Sans",
	 "A clean personal site with a profile header, featured homes and a contact panel."),
	("Agent Showcase", "Agent", "Showcase", 1, "#B45309", "#1F2937", "Classic Serif",
	 "A full-width hero and large property cards for agents who lead with photography."),
	("Agency Classic", "Agency", "Classic", 0, "#1D4ED8", "#0F172A", "Modern Sans",
	 "Brand header, team directory and branch details for agencies."),
	("Agency Showcase", "Agency", "Showcase", 1, "#7C3AED", "#1E1B4B", "Humanist Sans",
	 "An editorial layout with a spotlight on featured listings and the team."),
	("Developer Classic", "Developer", "Classic", 0, "#047857", "#022C22", "Modern Sans",
	 "Projects first: launches, unit types, brochures and project enquiries."),
	("Developer Showcase", "Developer", "Showcase", 1, "#BE123C", "#1C1917", "Classic Serif",
	 "A cinematic project gallery with a prominent enquiry call to action."),
	("Company Classic", "ERP Customer", "Classic", 0, "#0369A1", "#082F49", "Modern Sans",
	 "A company website for estate businesses: portfolio, projects and agents."),
	("Company Showcase", "ERP Customer", "Showcase", 1, "#9333EA", "#2E1065", "Humanist Sans",
	 "A premium company layout for larger portfolios."),
	("Minimal", "All", "Minimal", 0, "#111827", "#6B7280", "Modern Sans",
	 "A quiet, content-first layout that works for every kind of website."),
]
