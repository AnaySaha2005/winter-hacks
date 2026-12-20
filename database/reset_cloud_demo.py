"""Reset only the configured AWS project tables for localhost demo use."""

import argparse
import json
import time

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from backend.config import get_settings
from database.demo import sample_records
from database.store import Store, dynamodb_client, encode
from route_planner.air import latest_cpcb_aqi
from route_planner.observations import CPCB_KEY, cpcb_item, select_cpcb_readings

CLOUD_DEMO_PASSWORD = "123"
CLOUD_DEMO_ROLES = {
    f"{prefix}{number}@example.com": role
    for prefix, role in (
        ("volunteer", "volunteer"), ("shelter", "shelter-coordinator"), ("collection", "collection-coordinator"),
    )
    for number in range(1, 4)
}


def cloud_demo_records(store: Store):
    from route_planner.airroute import roads
    from route_planner.dispatch import estimate_plan

    existing = store.get(*CPCB_KEY)
    groups = json.loads(existing["samples"]) if existing else None
    now = time.time()
    if groups is None or select_cpcb_readings(groups, now) is None:
        groups = latest_cpcb_aqi()
        now = time.time()
    snapshot = cpcb_item(groups, now)
    mode, expiry, rows = select_cpcb_readings(groups, now)
    graph = roads()
    model = graph.fit_snapshot(rows, mode, expiry, snapshot["published_at"])

    def route_for(pickup, destination):
        return estimate_plan(graph.route(pickup, destination, snapshot=model))

    records = sample_records(
        store, CLOUD_DEMO_PASSWORD, CLOUD_DEMO_ROLES,
        {f"collection{i}@example.com": f"C{i:02}" for i in range(1, 4)},
        {f"shelter{i}@example.com": f"S{i:02}" for i in range(1, 4)},
        {f"volunteer{i}@example.com": f"Demo Volunteer {i}" for i in range(1, 4)},
        {
            "collection1@example.com": {"Blankets": 25, "Winter jackets": 12, "Gloves": 48},
            "collection2@example.com": {"Blankets": 12, "Winter jackets": 8, "Gloves": 12},
            "collection3@example.com": {"Blankets": 16, "Winter jackets": 6, "Gloves": 20},
        },
        [
            (f"collection{collection}@example.com", f"shelter{shelter}@example.com",
             f"volunteer{shelter}@example.com", supply, quantity)
            for collection, shelter, supply, quantity in (
                (1, 1, "Blankets", 5), (2, 2, "Winter jackets", 3), (3, 3, "Gloves", 8),
                (2, 1, "Gloves", 4), (3, 2, "Blankets", 2), (1, 3, "Winter jackets", 3),
            )
        ],
        include_pending=True, route_for=route_for,
    )
    records.append((store.table, ("pk", "sk"), snapshot))
    return records


def scan_tables(store: Store):
    schemas = {
        store.table: ("pk", "sk"),
        store.collections_table: ("collection_id",),
        store.inventory_table: ("collection_id", "supply"),
        store.deliveries_table: ("request_id",),
    }
    records = {}
    for table, keys in schemas.items():
        description = store.client.describe_table(TableName=table)["Table"]
        if description["TableStatus"] != "ACTIVE" or tuple(key["AttributeName"] for key in description["KeySchema"]) != keys:
            raise RuntimeError(f"Table {table} is not active or has an unexpected key schema.")
        for page in store.client.get_paginator("scan").paginate(TableName=table, ConsistentRead=True):
            for item in page.get("Items", []):
                record_key = (table, tuple(item[field]["S"] for field in keys))
                records[record_key] = (keys, item)
    return records


def replacement_records(store: Store):
    return {
        (table, tuple(item[field] for field in keys)): (keys, encode(item))
        for table, keys, item in cloud_demo_records(store)
    }


def write_condition(keys, old):
    if old is None:
        return {
            "ConditionExpression": "attribute_not_exists(#pk)",
            "ExpressionAttributeNames": {"#pk": keys[0]},
        }
    names = {f"#field{index}": name for index, name in enumerate(old)}
    values = {f":value{index}": value for index, value in enumerate(old.values())}
    return {
        "ConditionExpression": " AND ".join(f"{name} = {value}" for name, value in zip(names, values)),
        "ExpressionAttributeNames": names,
        "ExpressionAttributeValues": values,
    }


def replace_records(store: Store, original, replacement) -> None:
    operations = []
    for record_key, (keys, item) in replacement.items():
        table, _ = record_key
        previous = original.get(record_key)
        operations.append({"Put": {
            "TableName": table,
            "Item": item,
            **write_condition(keys, previous[1] if previous else None),
        }})
    for record_key, (keys, item) in original.items():
        if record_key in replacement:
            continue
        table, _ = record_key
        operations.append({"Delete": {
            "TableName": table,
            "Key": {field: item[field] for field in keys},
            **write_condition(keys, item),
        }})
    if len(operations) > 100 or len(json.dumps(operations).encode()) > 4_000_000:
        raise RuntimeError("This reset is too large for the single-transaction safety limit.")
    if scan_tables(store) != original:
        raise RuntimeError("The source tables changed. Stop application writes before running the reset.")
    if not store.transaction(*operations):
        raise RuntimeError("The reset transaction was canceled. No records were changed by the transaction.")
    if scan_tables(store) != replacement:
        raise RuntimeError("Records changed during read-back verification. Inspect the tables before retrying.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", required=True, help="Expected AWS account ID.")
    parser.add_argument("--apply", metavar="TABLE", help="Set to the exact base table name to replace its records.")
    args = parser.parse_args()
    settings = get_settings()
    if settings.dynamodb_endpoint:
        parser.error("This command requires AWS DynamoDB, not DynamoDB Local.")
    if args.apply is not None and args.apply != settings.table:
        parser.error("--apply must exactly match the configured DynamoDB table name.")

    try:
        identity = boto3.client("sts", region_name=settings.region).get_caller_identity()
        if identity["Account"] != args.account_id:
            parser.exit(1, "AWS account mismatch. No data was changed.\n")
        store = Store(dynamodb_client(settings), settings.table)
        original = scan_tables(store)
        print(f"Found {len(original)} records across the four project tables.")
        if args.apply is None:
            print("Dry run only. No records changed.")
            return
        replacement = replacement_records(store)
        replace_records(store, original, replacement)
        print(f"Verified {len(replacement)} demo records after replacing the table contents.")
    except (BotoCoreError, ClientError, RuntimeError, ValueError) as error:
        code = error.response["Error"]["Code"] if isinstance(error, ClientError) else type(error).__name__
        parser.exit(1, f"Reset failed: {code}. Check the reset status before trying again.\n")


if __name__ == "__main__":
    main()
