#!/bin/bash
# Cross-site end-to-end test: a thinkNXG Estate ERP site (Estate Marketplace module) and a marketplace hub
# site, served by the same bench, talking over real HTTP with signed requests.
#
#   scripts/e2e/run.sh HUB_SITE ERP_SITE HUB_URL ERP_URL
#
# Requires: the hub has the demo data (setup.demo.load) and both sites are being served at the URLs.
# For a local bench the hub needs `allow_http_erp_sites` and `allow_private_image_hosts` in its site config.
set -e
HUB=${1:-market.test}; ERP=${2:-erp.test}; HUB_URL=${3:-http://market.test:8000}; ERP_URL=${4:-http://erp.test:8000}
H=thinknxg_estate_marketplace.tests.e2e_hub
E=thinknxg_estate.tests.e2e_marketplace
x() { bench --site "$1" execute "$2" ${3:+--args "$3"}; }
echo "== 1. hub: create installation";            x $HUB $H.setup "['$ERP_URL']"
echo "== 2a. erp: setup wizard";                  x $ERP $E.complete_setup
echo "== 2. erp: configure connector, handshake";  x $ERP $E.setup "['$HUB_URL']"
echo "== 3. erp: create property and unit";        x $ERP $E.make_unit
echo "== 4. erp: publish unit";                    x $ERP $E.publish
echo "== 5. hub: listing";                         x $HUB $H.listing_state
LISTING=$(x $HUB $H.listing_state | python3 -c "import json,sys;print(json.load(sys.stdin)['listings'][0]['name'])")
echo "== 5b. hub: moderator approves if queued";   x $HUB $H.approve "['$LISTING']"
echo "== 6. hub: fetch photos from the ERP";       x $HUB $H.process_media; x $HUB $H.listing_state
echo "== 7. erp: change rent, sync";               x $ERP $E.change_rent
echo "== 8. hub: price updated, still one listing"; x $HUB $H.listing_state
echo "== 9. erp: publish again (no duplicate)";    x $ERP $E.publish; x $HUB $H.listing_state
echo "== 10. erp: feature with credits";           x $ERP $E.feature
echo "== 11. hub: visitor enquiry";                x $HUB $H.enquire "['$LISTING']"
echo "== 12. hub: deliver lead webhook";           x $HUB $H.deliver; x $HUB $H.lead_state
echo "== 13. erp: RE Lead created";                x $ERP $E.leads_state
echo "== 14. hub: redeliver same lead";            x $HUB $H.redeliver; x $ERP $E.leads_state
echo "== 15. pull mode: new lead, erp pulls";      x $HUB $H.set_delivery "['Pull']"; x $HUB $H.enquire "['$LISTING']"; x $ERP $E.pull; x $HUB $H.lead_state; x $ERP $E.leads_state
echo "== 16. erp: unit occupied -> off market";    x $ERP $E.set_occupied; x $HUB $H.listing_state
echo "== 17. erp: publications";                   x $ERP $E.publication_state
echo "== 18. hub: sync log";                       x $HUB $H.sync_logs
echo "== 19. erp: new rental (unit vacant again, same content) -> new listing"
x $ERP $E.set_vacant; x $ERP $E.publish_as "['Rent', 1]"; x $HUB $H.approve_all; x $HUB $H.listing_state
echo "== 20. erp: repeated publish clicks -> no duplicates"
x $ERP $E.publish_as "['Rent', 3]"; x $HUB $H.listing_state
echo "== 21. erp: status shown is the marketplace's answer"
x $ERP $E.refresh; x $ERP $E.publication_state
echo "== 22. erp: rented again -> archived; sale offer -> new listing"
x $ERP $E.set_occupied; x $ERP $E.set_vacant; x $ERP $E.publish_as "['Sale', 1]"; x $HUB $H.approve_all; x $HUB $H.listing_state
echo "== 23. erp: sold -> archived; new sale -> new listing; history intact"
x $ERP $E.set_occupied; x $ERP $E.set_vacant; x $ERP $E.publish_as "['Sale', 2]"; x $HUB $H.approve_all
x $HUB $H.listing_state; x $ERP $E.publication_state
