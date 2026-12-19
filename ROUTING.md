# Kolkata routing

Run from the extracted project root with Python 3.12. Use one worker. The graph is bundled and takes several seconds to load.

    python -m venv .venv
    source .venv/bin/activate
    pip install -r backend/requirements.txt
    python -m uvicorn backend.planner:app --host 127.0.0.1 --port 8123

Open http://127.0.0.1:8123 or /docs. This standalone server is for local testing, without auth or DynamoDB. The map requires internet for OSM tiles. Coordinates and routing work without tiles. Click the pickup field then the map, repeat for destination. Try changing air readings and reversing the trip.

## Integration

    from backend.airroute import best_path, update_graph, compare
    p = best_path((22.5726,88.3639), (22.5003,88.3719))
    print(p['distance_m'], p['score'], p['shortest'], p['checkpoints'])
    print(compare(['14 Sudder Street','C02'], ['S01','S02']))
    update_graph([(22.55,88.35,110),(22.53,88.37,220)])

The last call replaces all station readings with caller-provided (lat,lon,AQI). This overrides automatic refresh until update_graph() with no arguments or restart. This function only updates the calling process. For separate web and worker processes use the shared feed described below. Do not mix AQI scales. With a single station the penalty is uniform.

Local POST /path accepts {"source":[22.5726,88.3639],"destination":"2 Duff Street","weight":1}. Input order is latitude, longitude. Route lines, markers and checkpoint coordinates use longitude, latitude. origin and target include requested and snapped latlon plus gaps. POST /compare accepts {"sources":["C01","C02"],"destinations":["S01","S02"],"weight":1}. Zero-based input indexes. Rank 1 is lowest cost per destination. Allow reuse of a pickup. Does not allocate inventory, schedule drivers or optimize a multi-stop tour. Limit 36 pairs per HTTP batch. POST /update toggles demo snapshots locally.

In the existing project follow the original README for sessions and AWS setup. Authenticated POST /backend/path and /backend/compare accept the same bodies. GET /backend/route_plan?id=... checks volunteer ownership. Put a lat,lon string or recognized address in pickupAddress and shelter.location. Volunteer map uses the returned road geometry with configured AWS map credentials. Reload delivery for an updated path. To run the original Amazon Location distance-only worker for other regions, set ROUTE_ENGINE=aws in the API and worker processes. The standalone planner always uses the local graph.

## Data and limits

Default AIR_MODE=demo alternates synthetic AQI every five minutes while the local planner runs. For live mode export AIR_MODE=live and OPENAQ_API_KEY before starting. First response can be distance_only while loading. OpenAQ v3 locations and latest endpoints supply PM2.5 in micrograms per cubic metre. Check https://docs.openaq.org/ and provider licensing before publishing. Refresh hourly, retry errors after about five minutes. Reject readings aged three hours or more. Old snapshot expires when its oldest observation reaches that age. No simulated fallback in live mode. updated is Unix refresh time.

K-nearest-neighbours regression fits up to three nearby stations with inverse distance weights. Road cost = kilometres times (1 + weight times estimated midpoint reading / scale). Scale is 250 for AQI or 100 for PM2.5, chosen for this demo. Sum costs and minimize using directed Dijkstra. Weight zero gives shortest distance. Scores compare trips within the same snapshot and settings. Sparse stations require extrapolation. No fog detection, visibility forecast, exposure guarantee or validation against street sensors. Checkpoints sample the chosen road geometry every 1000 projected metres plus endpoints.

Endpoints within 20 km of 22.5726,88.3639 only. Paths may leave the circle inside the rectangular road extract. Snaps to closest included road within 250 m. Verify entrances, bridges, accessibility and turn restrictions. No traffic, temporary closures, service lanes or turn-by-turn guidance. Unknown or duplicate address strings require pins. The offline lookup matches normalized street and number, mapped names or IDs. Way points use approximate vertex means. Demo roles are fictional.

Roads and addresses © OpenStreetMap contributors, ODbL 1.0 https://www.openstreetmap.org/copyright via https://download.geofabrik.de/asia/india/eastern-zone.html . Bundled derived data under ODbL. Filtered driving roads from the eastern India PBF, converted with OSMnx, EPSG:32645. roads.tsv.gz stores directed node pairs and WKT. For a new online graph run python -m backend.build_roads 20 then python -m backend.pack data/roads-20.graphml before restarting. This alternative uses OSMnx drive defaults and a circular boundary so results may differ. Address refresh requires pip install osmium then python -m backend.addresses path/to/eastern-zone-latest.osm.pbf.

Edit data/kolkata20.csv to change the example pairs. Run python -m backend.export_routes to regenerate collections.csv, shelters.csv, routes.csv, checkpoints.csv and the C01 to S02 example.json response (if present). Use unique IDs. For a new location list restart the server. Free pins never require CSV edits. Install backend/requirements-dev.txt with pip -r and run python -m pytest backend/tests -q in default demo mode.

## Worker and shared readings

Start with both API and worker in default demo mode. Sample centre and shelter roles are fictitious. Use a test account and copy the location coordinates from data/collections.csv and data/shelters.csv into the profile location fields. Existing non-Kolkata seeds require AWS mode. When comparing locations, set sufficient stock at both centres. The worker skips centres missing even one requested item, then ranks by weighted cost, metres and centre ID. It uses one snapshot during retries. Existing volunteer selection and stock transaction logic remain. The delivery stores distance, route_score and route_mode. GET /backend/route_plan recomputes the trip for current readings, retaining assigned_score and assigned_mode. Changes do not reassign or track volunteers. The old request_route endpoint still supplies only address stops. Use route_plan for the road line and checkpoints.

For a shared OpenAQ feed set AIR_MODE=dynamo in both API and worker. Run a separate process with the same DynamoDB settings and OPENAQ_API_KEY:

    python -m backend.observations --hourly

Omit --hourly to publish once. It writes one item AIR#KOLKATA / PM25 in the main table. The publisher needs PutItem, consumers need GetItem. Start the publisher before dispatch. Each routing process checks for a new snapshot on demand at most once a minute. Keep the API key server-side. Run the web and worker on machines sized for separate in-memory copies of the graph. No cloud deployment is included.

AIR_MODE=live is a direct single-process alternative. The standalone UI checks the refresh timer every 30 seconds. The main API and worker refresh on demand. Initial direct-live requests can be distance only. A manually injected snapshot overrides those timers. Demo processes can be on different five-minute cycles. Use shared mode for synchronized data. Distance-only results are labelled. Do not compare cost across modes.

## Demo

Open the standalone planner. Select Find route. The green line is the selected route and the dashed orange line is the shortest road path. At identical segments the lines overlap. Switch simulated readings and calculate again. Export checkpoints, then reverse the trip. The nearest station distance is a coverage clue, not a confidence percentage. A reading between stations is an estimate. The app has no volunteer GPS. Full road lines are [longitude, latitude]. Checkpoint CSV columns are labelled explicitly.

Validated locally with 21 Python tests including Moto AWS emulation, a Vite production build, and Chromium standalone route, refresh, pin and download checks. No live OpenAQ credentials or cloud end-to-end test.
