from collections import Counter
from typing import Any
from uuid import uuid4

from database.store import DynamoItem, Store, decode, encode


def collection_item(email: str, details: dict[str, Any]) -> dict[str, Any]:
    return {
        "collection_id": uuid4().hex,
        "coordinator_email": email,
        "store_name": details["storeName"],
        "coordinator_name": details["coordinatorName"],
        "location": details["location"],
    }


def new_item(table: str, key: str, item: dict[str, Any]) -> dict[str, Any]:
    return {"Put": {
        "TableName": table, "Item": encode(item),
        "ConditionExpression": "attribute_not_exists(#id)",
        "ExpressionAttributeNames": {"#id": key},
    }}


def collection_key(collection_id: str) -> dict[str, Any]:
    return encode({"collection_id": collection_id})


def read_collection(store: Store, collection_id: str | None) -> dict[str, Any] | None:
    if not collection_id:
        return None
    result = store.client.get_item(
        TableName=store.collections_table, Key=collection_key(collection_id), ConsistentRead=True,
    ).get("Item")
    return decode(result) if result else None


def read_inventory(store: Store, collection_id: str) -> list[dict[str, Any]]:
    params = {
        "TableName": store.inventory_table,
        "KeyConditionExpression": "collection_id = :collection",
        "ExpressionAttributeValues": encode({":collection": collection_id}),
        "ConsistentRead": True,
    }
    items = []
    while True:
        page = store.client.query(**params)
        items.extend(decode(item) for item in page["Items"])
        if "LastEvaluatedKey" not in page:
            return items
        params["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def inventory_change(
    store: Store, collection: DynamoItem, supply: str, quantity: int | None, revision: str | None,
) -> bool:
    collection_id = collection["collection_id"]
    check = {"ConditionCheck": {
        "TableName": store.collections_table, "Key": collection_key(collection_id),
        "ConditionExpression": "coordinator_email = :owner",
        "ExpressionAttributeValues": encode({":owner": collection["coordinator_email"]}),
    }}
    key = {"collection_id": collection_id, "supply": supply}
    if quantity is None:
        change = {"Delete": {"TableName": store.inventory_table, "Key": encode(key)}}
    else:
        change = {"Put": {
            "TableName": store.inventory_table, "Item": encode({**key, "quantity": quantity}),
        }}
    return store.transaction(check, queue_revision_check(store, collection_id, revision), change)


def collection_directory(store: Store) -> list[dict[str, Any]]:
    pages = store.client.get_paginator("scan").paginate(
        TableName=store.collections_table, ConsistentRead=True,
        ProjectionExpression="collection_id, store_name, #location",
        ExpressionAttributeNames={"#location": "location"},
    )
    stores = [decode(item) for page in pages for item in page.get("Items", [])]
    return [
        {"collectionId": item["collection_id"], "storeName": item["store_name"], "location": item["location"]}
        for item in sorted(stores, key=lambda item: (item["store_name"].casefold(), item["collection_id"]))
    ]


def queued_request(item: dict[str, Any], shelter: dict[str, str]) -> dict[str, Any]:
    return {
        "pk": "COLLECTION#" + item["collection_id"],
        "sk": item["sk"],
        "id": item["id"],
        "shelter_owner": item["pk"],
        "shelter": {"name": shelter["shelterName"], "location": shelter["location"]},
        "items": item["items"],
        "created": item["created"],
    }


def collection_queue(store: Store, collection_id: str) -> list[dict[str, Any]]:
    return sorted(store.query("COLLECTION#" + collection_id, "REQUEST#"), key=lambda item: (item["created"], item["id"]))


def queue_revision(store: Store, collection_id: str) -> str | None:
    item = store.get("COLLECTION#" + collection_id, "QUEUE")
    return item["revision"] if item else None


def queue_revision_check(store: Store, collection_id: str, revision: str | None) -> DynamoItem:
    condition: DynamoItem = {"Key": store.key("COLLECTION#" + collection_id, "QUEUE")}
    if revision is None:
        condition["ConditionExpression"] = "attribute_not_exists(revision)"
    else:
        condition["ConditionExpression"] = "revision = :previous"
        condition["ExpressionAttributeValues"] = encode({":previous": revision})
    return {"ConditionCheck": condition}


def advance_queue_revision(store: Store, collection_id: str, revision: str | None) -> DynamoItem:
    update = queue_revision_check(store, collection_id, revision)["ConditionCheck"]
    update["UpdateExpression"] = "SET revision = :next"
    update.setdefault("ExpressionAttributeValues", {}).update(encode({":next": uuid4().hex}))
    return {"Update": update}


def reserved_inventory(queue: list[DynamoItem]) -> Counter[str]:
    reserved: Counter[str] = Counter()
    for request in queue:
        for line in request["items"]:
            reserved[line["supply"]] += int(line["quantity"])
    return reserved


def require_available_stock(
    store: Store, collection_id: str, items: list[DynamoItem], reserved: Counter[str],
) -> list[DynamoItem]:
    return [
        {"ConditionCheck": {
            "TableName": store.inventory_table,
            "Key": encode({"collection_id": collection_id, "supply": line["supply"]}),
            "ConditionExpression": "quantity >= :required",
            "ExpressionAttributeValues": encode({":required": reserved[line["supply"]] + int(line["quantity"])}),
        }}
        for line in items
    ]


def dispatch_stock(store: Store, collection_id: str, items: list[DynamoItem]) -> list[DynamoItem]:
    return [
        {"Update": {
            "TableName": store.inventory_table,
            "Key": encode({"collection_id": collection_id, "supply": line["supply"]}),
            "ConditionExpression": "quantity >= :outgoing",
            "UpdateExpression": "SET quantity = quantity - :outgoing",
            "ExpressionAttributeValues": encode({":outgoing": line["quantity"]}),
        }}
        for line in items
    ]
