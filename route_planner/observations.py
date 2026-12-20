"""One publisher for the web and SQS processes. Keep station values in the same snapshot."""

import argparse
import asyncio
import json
import logging
import time

from botocore.exceptions import BotoCoreError, ClientError
from requests import RequestException
from route_planner.air import fit, latest, latest_cpcb_aqi, project
from route_planner.aqi import MAX_LATEST_AGE_SECONDS
from database.store import get_store, encode


HOURLY_INTERVAL_SECONDS = 3600
DEMO_KEY = ("AIR#KOLKATA", "DEMO_AQI")
CPCB_KEY = ("AIR#KOLKATA", "HOURLY_CPCB_AQI")
logger = logging.getLogger(__name__)


def publish_demo(store, now=None):
    from route_planner.airroute import read

    if now is None:
        now = time.time()
    period = int(now // HOURLY_INTERVAL_SECONDS)
    field = f"aqi{period % 2}"
    rows = [(row["latitude"], row["longitude"], row[field]) for row in read("demo_air.csv")]
    put_hourly_snapshot(store, DEMO_KEY, period * HOURLY_INTERVAL_SECONDS, rows)


def select_cpcb_readings(groups, now):
    for mode in ("cpcb_aqi", "cpcb_subindex"):
        rows = [row for row in groups[mode] if 0 <= now - row[3] < MAX_LATEST_AGE_SECONDS]
        if rows:
            return mode, min(row[3] for row in rows) + MAX_LATEST_AGE_SECONDS, rows
    return None


def cpcb_item(groups, now):
    from route_planner.airroute import read

    selected = select_cpcb_readings(groups, now)
    if selected is None:
        raise ValueError("No fresh OpenAQ CPCB readings for the checkpoint snapshot.")
    mode, expiry, rows = selected
    checkpoints = [
        {"source": row["source"], "destination": row["destination"], "index": int(row["index"]),
         "latitude": float(row["latitude"]), "longitude": float(row["longitude"])}
        for row in read("checkpoints.csv")
    ]
    points = [project(row["longitude"], row["latitude"]) for row in checkpoints]
    for checkpoint, estimate in zip(checkpoints, fit(rows).predict(points)):
        checkpoint["estimate"] = round(float(estimate), 2)
    return {
        "pk": CPCB_KEY[0], "sk": CPCB_KEY[1],
        "published_at": int(now // HOURLY_INTERVAL_SECONDS) * HOURLY_INTERVAL_SECONDS,
        "samples": json.dumps(groups, allow_nan=False),
        "checkpoint_mode": mode, "checkpoint_valid_until": int(expiry),
        "checkpoints": json.dumps(checkpoints, allow_nan=False),
    }


def publish_cpcb(store, now=None):
    if now is None:
        now = time.time()
    published_at = int(now // HOURLY_INTERVAL_SECONDS) * HOURLY_INTERVAL_SECONDS
    existing = store.get(*CPCB_KEY)
    if existing is not None and int(existing["published_at"]) >= published_at:
        if existing.get("checkpoints") is None and int(existing["published_at"]) == published_at:
            try:
                item = cpcb_item(json.loads(existing["samples"]), now)
            except ValueError:
                return
            put_snapshot(store, item, add_checkpoints=True)
        return
    groups = latest_cpcb_aqi()
    put_snapshot(store, cpcb_item(groups, max(now, time.time())))


def fetch_cpcb_snapshot(store):
    item = store.get(*CPCB_KEY)
    if item is None:
        return None
    selected = select_cpcb_readings(json.loads(item["samples"]), time.time())
    if selected:
        mode, expiry, rows = selected
        return mode, int(item["published_at"]), expiry, rows
    return None


def checkpoint_snapshot(store):
    item = store.get(*CPCB_KEY)
    if not item or time.time() >= item.get("checkpoint_valid_until", 0):
        return {"mode": "unavailable", "checkpoints": []}
    return {
        "mode": item["checkpoint_mode"], "publishedAt": item["published_at"],
        "validUntil": item["checkpoint_valid_until"], "checkpoints": json.loads(item["checkpoints"]),
    }


def put_hourly_snapshot(store, key, published_at, rows):
    put_snapshot(store, {
        "pk": key[0], "sk": key[1], "published_at": published_at,
        "samples": json.dumps(rows, allow_nan=False),
    })


def put_snapshot(store, item, *, add_checkpoints=False):
    condition = "attribute_not_exists(pk) OR #published < :published_at"
    if add_checkpoints:
        condition = "#published = :published_at AND attribute_not_exists(checkpoints)"
    try:
        store.client.put_item(
            TableName=store.table,
            Item=encode(item),
            ConditionExpression=condition,
            ExpressionAttributeNames={"#published": "published_at"},
            ExpressionAttributeValues=encode({":published_at": item["published_at"]}),
        )
    except store.client.exceptions.ConditionalCheckFailedException:
        # Another API process already published this hour, or a newer one.
        pass


def fetch_demo_snapshot(store):
    item = store.get(*DEMO_KEY)
    if item is None:
        return None
    published_at = int(item["published_at"])
    rows = json.loads(item["samples"])
    expiry = published_at + 2 * HOURLY_INTERVAL_SECONDS
    if not rows or time.time() >= expiry:
        return None
    return "simulated_aqi", published_at, expiry, rows


async def run_air_publisher(store, stop: asyncio.Event, *, cpcb: bool) -> None:
    publish_snapshot = publish_cpcb if cpcb else publish_demo
    while not stop.is_set():
        try:
            now = time.time()
            await asyncio.to_thread(publish_snapshot, store, now)
            next_update = (int(now // HOURLY_INTERVAL_SECONDS) + 1) * HOURLY_INTERVAL_SECONDS
            delay = max(0, next_update - time.time())
        except (BotoCoreError, ClientError, RequestException, ValueError) as failure:
            logger.warning("Could not publish hourly %s air readings (%s)",
                           "OpenAQ" if cpcb else "demo", type(failure).__name__)
            delay = 300 if cpcb else 60
        try:
            await asyncio.wait_for(stop.wait(), timeout=delay)
        except TimeoutError:
            pass


def publish(store, rows):
    now = int(time.time())
    if not rows or not all(0 <= now + 1 - r[3] <= 10800 and r[2] >= 0 for r in rows):
        raise ValueError("Expected recent PM2.5 observations")
    item = dict(
        pk="AIR#KOLKATA",
        sk="PM25",
        stamp=time.time_ns(),
        samples=json.dumps(rows, allow_nan=False),
    )
    store.client.put_item(
        TableName=store.table,
        Item=encode(item),
        ConditionExpression="attribute_not_exists(pk) OR #stamp < :stamp",
        ExpressionAttributeNames={"#stamp": "stamp"},
        ExpressionAttributeValues=encode({":stamp": item["stamp"]}),
    )


def fetch(store):
    item = store.get("AIR#KOLKATA", "PM25")
    if not item:
        raise ValueError("Missing shared air snapshot")
    rows = [r for r in json.loads(item["samples"]) if 0 <= time.time() - r[3] < 10800]
    if not rows:
        raise ValueError("Shared readings expired")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hourly", action="store_true")
    args = parser.parse_args()
    while True:
        try:
            values = latest()
            publish(get_store(), values)
            print("Published", len(values), "observations", flush=True)
            delay = 3600
        except Exception:
            if not args.hourly:
                raise
            logging.exception("Snapshot refresh failed")
            delay = 300
        if not args.hourly:
            break
        time.sleep(delay)
