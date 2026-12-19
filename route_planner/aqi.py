"""India CPCB National AQI breakpoints and station aggregation."""

from collections import defaultdict
import math
from statistics import fmean

# Concentrations in micrograms/m³, except CO in milligrams/m³.
# https://cpcb.nic.in/upload/national-air-quality-index/AQI-Calculator.xls
BREAKPOINTS = {
    "pm10": (0, 50, 100, 250, 350, 430),
    "pm25": (0, 30, 60, 90, 120, 250),
    "no2": (0, 40, 80, 180, 280, 400),
    "o3": (0, 50, 100, 168, 208, 748),
    "co": (0, 1, 2, 10, 17, 34),
    "so2": (0, 40, 80, 380, 800, 1600),
    "nh3": (0, 200, 400, 800, 1200, 1800),
    "pb": (0, 0.5, 1, 2, 3, 3.5),
}
INDEX_POINTS = (0, 50, 100, 200, 300, 400)
MAX_LATEST_AGE_SECONDS = 3 * 3600
AQI_MODES = frozenset({"cpcb_aqi", "cpcb_subindex"})


def subindex(pollutant, concentration):
    if not math.isfinite(concentration) or concentration < 0:
        raise ValueError("Pollutant concentration must be finite and nonnegative")
    bounds = BREAKPOINTS[pollutant]
    for low, high, index_low, index_high in zip(bounds, bounds[1:], INDEX_POINTS, INDEX_POINTS[1:]):
        if concentration <= high:
            return index_low + (index_high - index_low) * (concentration - low) / (high - low)
    # The severe band is open-ended. Continue the last slope and cap at 500.
    return min(500, 400 + 100 * (concentration - bounds[-1]) / (bounds[-1] - bounds[-2]))


def station_aqi(history, now):
    """Return the highest sub-index, coverage flag, and oldest latest-input time."""
    subindices = {}
    latest = []
    for pollutant, readings in history.items():
        hours = 8 if pollutant in ("co", "o3") else 24
        minimum = 8 if hours == 8 else 16
        values = {
            stamp: value for stamp, value in readings
            if 0 <= now - stamp < hours * 3600 and math.isfinite(value) and value >= 0
        }
        hourly = defaultdict(list)
        for stamp, value in values.items():
            hourly[math.ceil(stamp / 3600)].append(value)
        if len(hourly) < minimum or now - max(values) >= MAX_LATEST_AGE_SECONDS:
            continue
        mean = fmean(fmean(samples) for samples in hourly.values())
        subindices[pollutant] = subindex(pollutant, mean)
        latest.append(max(values))

    if not subindices:
        return None
    complete = len(subindices) >= 3 and bool(subindices.keys() & {"pm25", "pm10"})
    return max(subindices.values()), complete, min(latest)
