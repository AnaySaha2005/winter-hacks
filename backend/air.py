import os
from datetime import datetime, timezone
import requests
import numpy as np
from sklearn.neighbors import KNeighborsRegressor
from pyproj import Transformer

project = Transformer.from_crs(4326, 32645, always_xy=True).transform
gps = Transformer.from_crs(32645, 4326, always_xy=True).transform


def latest():
    def get(path, **params):
        response = requests.get(
            "https://api.openaq.org/v3/" + path,
            params=params,
            headers={"X-API-Key": os.environ["OPENAQ_API_KEY"]},
            timeout=8,
        )
        response.raise_for_status()
        return response.json()["results"]

    stations = get(
        "locations", bbox="88.15,22.38,88.58,22.77", parameters_id=2, limit=100
    )
    readings = []
    for station in stations:
        sensors = {
            s["id"]
            for s in station["sensors"]
            if s["parameter"]["name"] == "pm25"
            and s["parameter"]["units"].replace("μ", "µ") in ("µg/m³", "µg/m3", "ug/m3")
        }
        if not sensors or station.get("isMobile"):
            continue
        try:
            rows = get(f"locations/{station['id']}/latest")
        except requests.RequestException:
            continue
        for row in rows:
            if (
                row["sensorsId"] not in sensors
                or row["value"] is None
                or row["value"] < 0
            ):
                continue
            stamp = datetime.fromisoformat(
                row["datetime"]["utc"].replace("Z", "+00:00")
            ).timestamp()
            if 0 <= datetime.now(timezone.utc).timestamp() - stamp < 10800:
                c = row.get("coordinates") or station["coordinates"]
                readings.append((c["latitude"], c["longitude"], row["value"], stamp))
                break
    if not readings:
        raise ValueError("No recent PM2.5 readings")
    return readings


def fit(rows):
    xy = [project(float(row[1]), float(row[0])) for row in rows]
    values = np.array([float(row[2]) for row in rows])
    if not xy or not np.isfinite(values).all() or values.min() < 0:
        raise ValueError("Invalid readings")
    return KNeighborsRegressor(
        n_neighbors=min(3, len(xy)), weights="distance", algorithm="kd_tree"
    ).fit(xy, values)
