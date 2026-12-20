"""Canonical deliveries and strongly consistent volunteer lookup records."""

from database.collections import new_item
from database.store import DynamoItem, Store, decode, encode

SUMMARY_FIELDS = (
    "request_id", "id", "volunteer_key", "collection_id", "coordinator", "request_key",
    "source", "pickupAddress", "shelter", "distance", "items", "created", "status", "route_score", "route_mode",
)


def delivery_key(request_id: str) -> DynamoItem:
    return encode({"request_id": request_id})


def get_delivery(store: Store, request_id: str, *, include_route: bool = False) -> DynamoItem | None:
    params = {
        "TableName": store.deliveries_table, "Key": delivery_key(request_id), "ConsistentRead": True,
    }
    if not include_route:
        names = {f"#field{index}": name for index, name in enumerate(SUMMARY_FIELDS)}
        params.update(ProjectionExpression=", ".join(names), ExpressionAttributeNames=names)
    result = store.client.get_item(**params).get("Item")
    return decode(result) if result else None


def volunteer_link(delivery: DynamoItem) -> DynamoItem:
    return {
        "pk": delivery["volunteer_key"], "sk": "DELIVERY#" + delivery["id"],
        "request_id": delivery["request_id"],
    }


def new_delivery_items(store: Store, delivery: DynamoItem) -> tuple[DynamoItem, DynamoItem]:
    return (
        new_item(store.deliveries_table, "request_id", delivery),
        new_item(store.table, "pk", volunteer_link(delivery)),
    )


def resolve_volunteer_link(store: Store, link: DynamoItem) -> DynamoItem | None:
    if "request_id" not in link:
        return link
    delivery = get_delivery(store, link["request_id"])
    if delivery and volunteer_link(delivery) == link:
        return delivery
    return None


def volunteer_deliveries(store: Store, volunteer_key: str):
    for link in store.query(volunteer_key, "DELIVERY#"):
        if delivery := resolve_volunteer_link(store, link):
            yield delivery


def legacy_delivery_for_request(store: Store, request: DynamoItem) -> DynamoItem | None:
    delivery_id = request.get("delivery_id")
    if not delivery_id:
        return None
    sort_key = "DELIVERY#" + delivery_id
    if volunteer_key := request.get("volunteer_key"):
        row = store.get(volunteer_key, sort_key)
        if row and (row.get("coordinator"), row.get("request_key")) == (request["pk"], request["sk"]):
            return row
        return None
    # Early demo data did not record the volunteer on the shelter request.
    pages = store.client.get_paginator("scan").paginate(
        TableName=store.table, ConsistentRead=True,
        FilterExpression="sk = :delivery AND coordinator = :shelter AND request_key = :request",
        ExpressionAttributeValues=encode({":delivery": sort_key, ":shelter": request["pk"], ":request": request["sk"]}),
    )
    return next((decode(row) for page in pages for row in page.get("Items", [])), None)


def migrate_legacy_delivery(store: Store, legacy: DynamoItem) -> DynamoItem | None:
    request_id = legacy["request_key"].removeprefix("REQUEST#")
    request = store.get(legacy["coordinator"], legacy["request_key"])
    saved = store.get("ROUTE#" + request_id, "PLAN")
    delivery = {key: value for key, value in legacy.items() if key not in {"pk", "sk"}}
    delivery.update(request_id=request_id, volunteer_key=legacy["pk"])
    collection_id = request.get("collection_id") if request else None
    if saved:
        if saved["shelter_key"] != legacy["coordinator"]:
            raise RuntimeError("The saved route belongs to a different shelter.")
        delivery["route_plan"] = saved["plan"]
        collection_id = collection_id or saved.get("collection_id")
    if collection_id:
        delivery["collection_id"] = collection_id
    operations = [
        new_item(store.deliveries_table, "request_id", delivery),
        {"Put": {
            "Item": encode(volunteer_link(delivery)),
            "ConditionExpression": "#status = :status AND attribute_not_exists(request_id)",
            "ExpressionAttributeNames": {"#status": "status"},
            "ExpressionAttributeValues": encode({":status": legacy["status"]}),
        }},
    ]
    if saved:
        operations.append({"Delete": {
            "Key": store.key(saved["pk"], saved["sk"]),
            "ConditionExpression": "#plan = :previous",
            "ExpressionAttributeNames": {"#plan": "plan"},
            "ExpressionAttributeValues": encode({":previous": saved["plan"]}),
        }})
    if store.transaction(*operations):
        return delivery

    current = get_delivery(store, request_id, include_route=True)
    if current and volunteer_link(current) == volunteer_link(delivery) and current["coordinator"] == legacy["coordinator"]:
        return current
    return None


def save_route(store: Store, delivery: DynamoItem, packed: str) -> str | None:
    try:
        store.client.update_item(
            TableName=store.deliveries_table, Key=delivery_key(delivery["request_id"]),
            UpdateExpression="SET route_plan = :plan",
            ConditionExpression="coordinator = :owner AND attribute_not_exists(route_plan)",
            ExpressionAttributeValues=encode({":plan": packed, ":owner": delivery["coordinator"]}),
        )
    except store.client.exceptions.ConditionalCheckFailedException:
        winner = get_delivery(store, delivery["request_id"], include_route=True)
        return winner.get("route_plan") if winner and winner["coordinator"] == delivery["coordinator"] else None
    return packed
