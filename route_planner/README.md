# Kolkata route planner

The planner uses the bundled Kolkata road graph. The worker compares routes from stores with enough stock and saves the selected path with the delivery.

| File | Purpose |
| --- | --- |
| [airroute.py](airroute.py) | Finds a driving path using distance and estimated air quality |
| [dispatch.py](dispatch.py) | Gives the worker the path, distance, and score |
| [observations.py](observations.py) | Publishes hourly station and checkpoint estimates |
| [delivery.py](delivery.py) | Serves the saved path to the linked volunteer, shelter, and collection store |

## Live AQI

Set `AIR_MODE=shared_cpcb` on the API and worker. Provide `OPENAQ_API_KEY` to FastAPI. At startup and each hour, FastAPI calculates CPCB station scores from OpenAQ and estimates values at locations in [checkpoints.csv](data/checkpoints.csv). DynamoDB keeps the latest snapshot. Signed-in users can read the estimates at `GET /backend/aqi_checkpoints`.

New routes use the shared station readings and driving distance. When fresh readings are unavailable, routing uses distance. Saved paths stay fixed.

## Standalone map

Install the [project dependencies](../README.md#run-locally-on-windows), then run this from the repository root.

```powershell
.\.venv\Scripts\python.exe -m uvicorn route_planner.planner:app --host 127.0.0.1 --port 8123
```

Open [the test map](http://127.0.0.1:8123). `POST /path` accepts `source`, `destination`, and optional `weight`. Coordinate input is latitude, longitude. Map geometry is longitude, latitude. The standalone map defaults to demo AQI.

Road and address data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), licensed under ODbL, via [Geofabrik](https://download.geofabrik.de/asia/india/eastern-zone.html).
