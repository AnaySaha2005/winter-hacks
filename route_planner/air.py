import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import requests
import numpy as np
from sklearn.neighbors import KNeighborsRegressor
from pyproj import Transformer

from route_planner.aqi import BREAKPOINTS, MAX_LATEST_AGE_SECONDS, station_aqi

project = Transformer.from_crs(4326, 32645, always_xy=True).transform
gps = Transformer.from_crs(32645, 4326, always_xy=True).transform


PARTICLE_IDS = {"pm25": 2, "pm10": 1}


def latest():
    return latest_particles(("pm25",))["pm25"]


def latest_particles(pollutants=("pm25", "pm10")):
    api_key = os.getenv("OPENAQ_API_KEY", "").strip()
    if not api_key:
        raise ValueError("OPENAQ_API_KEY is required for live air readings")

    def get(path, **params):
        response = requests.get(
            "https://api.openaq.org/v3/" + path,
            params=params,
            headers={"X-API-Key": api_key},
            timeout=8,
        )
        response.raise_for_status()
        return response.json()["results"]

    stations = get(
        "locations", bbox="88.15,22.38,88.58,22.77",
        parameters_id=[PARTICLE_IDS[name] for name in pollutants], limit=100,
    )
    readings = {name: [] for name in pollutants}
    for station in stations:
        sensors = {
            s["id"]: s["parameter"]["name"]
            for s in station["sensors"]
            if s["parameter"]["name"] in readings
            and s["parameter"]["units"].replace("μ", "µ") in ("µg/m³", "µg/m3", "ug/m3")
        }
        if not sensors or station.get("isMobile"):
            continue
        try:
            rows = get(f"locations/{station['id']}/latest")
        except requests.RequestException:
            continue
        station_readings = {}
        for row in rows:
            name = sensors.get(row["sensorsId"])
            value = row["value"]
            if name is None or value is None or not np.isfinite(value) or value < 0:
                continue
            stamp = datetime.fromisoformat(row["datetime"]["utc"].replace("Z", "+00:00")).timestamp()
            if not 0 <= datetime.now(timezone.utc).timestamp() - stamp < 10800:
                continue
            coordinates = row.get("coordinates") or {}
            if coordinates.get("latitude") is None or coordinates.get("longitude") is None:
                coordinates = station.get("coordinates") or {}
            latitude = coordinates.get("latitude")
            longitude = coordinates.get("longitude")
            if latitude is None or longitude is None:
                continue
            previous = station_readings.get(name)
            if previous is None or stamp > previous[3]:
                station_readings[name] = (latitude, longitude, value, stamp)
        for name, reading in station_readings.items():
            readings[name].append(reading)
    if not any(readings.values()):
        raise ValueError("No recent OpenAQ particulate readings")
    return readings


def latest_cpcb_aqi():
    """Calculate station AQI from OpenAQ measurements averaged into hourly bins."""
    key = os.getenv("OPENAQ_API_KEY", "").strip()
    if not key:
        raise ValueError("OPENAQ_API_KEY is required for live AQI")

    def get(path, **params):
        response = requests.get(
            "https://api.openaq.org/v3/" + path,
            params=params, headers={"X-API-Key": key}, timeout=12,
        )
        response.raise_for_status()
        return response.json()["results"]

    now = datetime.now(timezone.utc)
    stations = []
    for station in get("locations", bbox="88.15,22.38,88.58,22.77", limit=100):
        coordinates = station.get("coordinates") or {}
        lat, lon = coordinates.get("latitude"), coordinates.get("longitude")
        updated = (station.get("datetimeLast") or {}).get("utc")
        if station.get("isMobile") or lat is None or lon is None:
            continue
        if updated and now.timestamp() - datetime.fromisoformat(updated).timestamp() >= MAX_LATEST_AGE_SECONDS:
            continue
        sensors = {}
        for sensor in station["sensors"]:
            name = sensor["parameter"]["name"]
            units = (sensor["parameter"]["units"] or "").replace("μ", "µ")
            if name not in BREAKPOINTS:
                continue
            if units in ("µg/m³", "µg/m3", "ug/m3"):
                sensors.setdefault(name, (sensor["id"], 0.001 if name == "co" else 1))
            elif name == "co" and units in ("mg/m³", "mg/m3"):
                sensors.setdefault(name, (sensor["id"], 1))
        if sensors.keys() & {"pm25", "pm10"}:
            stations.append((station["id"], lat, lon, sensors))

    # Favor complete stations and cap the hourly requests below the key's rate limit.
    requests_to_make = []
    for station_id, lat, lon, sensors in sorted(stations, key=lambda site: (-len(site[3]), site[0])):
        if len(requests_to_make) + len(sensors) > 48:
            continue
        requests_to_make.extend((station_id, lat, lon, name, sensor) for name, sensor in sensors.items())

    def hours(job):
        station_id, lat, lon, name, (sensor_id, factor) = job
        since = now - timedelta(hours=8 if name in ("co", "o3") else 24)
        try:
            rows = get(
                f"sensors/{sensor_id}/measurements", datetime_from=since.isoformat(),
                datetime_to=now.isoformat(), limit=500,
            )
        except requests.RequestException:
            return station_id, lat, lon, name, []
        readings = [
            (datetime.fromisoformat(row["period"]["datetimeTo"]["utc"]).timestamp(), row["value"] * factor)
            for row in rows if row["value"] is not None
        ]
        return station_id, lat, lon, name, readings

    history = defaultdict(dict)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for station_id, lat, lon, name, readings in pool.map(hours, requests_to_make):
            history[(station_id, lat, lon)][name] = readings

    snapshots = {"cpcb_aqi": [], "cpcb_subindex": []}
    for (_, lat, lon), pollutants in history.items():
        result = station_aqi(pollutants, now.timestamp())
        if result is not None:
            value, complete, measured_at = result
            snapshots["cpcb_aqi" if complete else "cpcb_subindex"].append((lat, lon, value, measured_at))
    if not any(snapshots.values()):
        raise ValueError("OpenAQ has insufficient recent Kolkata hourly data for CPCB sub-indices.")
    return snapshots


def fit(rows):
    xy = [project(float(row[1]), float(row[0])) for row in rows]
    values = np.array([float(row[2]) for row in rows])
    if not xy or not np.isfinite(values).all() or values.min() < 0:
        raise ValueError("Invalid readings")
    return KNeighborsRegressor(
        n_neighbors=min(3, len(xy)), weights="distance", algorithm="kd_tree"
    ).fit(xy, values)
