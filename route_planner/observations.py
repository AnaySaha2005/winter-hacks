"""One publisher for the web and SQS processes. Keep station values in the same snapshot."""

import argparse
import asyncio
import json
import logging
import time

from botocore.exceptions import BotoCoreError, ClientError
from requests import RequestException
from route_planner.air import latest, latest_cpcb_aqi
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


def publish_cpcb(store, now=None):
    if now is None:
        now = time.time()
    published_at = int(now // HOURLY_INTERVAL_SECONDS) * HOURLY_INTERVAL_SECONDS
    existing = store.get(*CPCB_KEY)
    if existing is not None and int(existing["published_at"]) >= published_at:
        return
    put_hourly_snapshot(store, CPCB_KEY, published_at, latest_cpcb_aqi())


def fetch_cpcb_snapshot(store):
    item = store.get(*CPCB_KEY)
    if item is None:
        return None
    groups = json.loads(item["samples"])
    now = time.time()
    for mode in ("cpcb_aqi", "cpcb_subindex"):
        rows = [row for row in groups[mode] if 0 <= now - row[3] < MAX_LATEST_AGE_SECONDS]
        if rows:
            expiry = min(row[3] for row in rows) + MAX_LATEST_AGE_SECONDS
            return mode, int(item["published_at"]), expiry, rows
    return None


def put_hourly_snapshot(store, key, published_at, rows):
    item = {
        "pk": key[0],
        "sk": key[1],
        "published_at": published_at,
        "samples": json.dumps(rows, allow_nan=False),
    }
    try:
        store.client.put_item(
            TableName=store.table,
            Item=encode(item),
            ConditionExpression="attribute_not_exists(pk) OR #published < :published_at",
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
