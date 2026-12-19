"""One publisher for the web and SQS processes. Keep station values in the same snapshot."""

import argparse, json, time, logging
from backend.air import latest
from database.store import get_store, encode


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
