from typing import Any
from uuid import uuid4

from database.store import Store, decode, encode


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


def inventory_change(store: Store, collection: dict[str, Any], supply: str, quantity: int | None) -> bool:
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
    return store.transaction(check, change)


def collection_directory(store: Store) -> list[dict[str, Any]]:
    pages = store.client.get_paginator("scan").paginate(
        TableName=store.collections_table, ProjectionExpression="collection_id, store_name, #location",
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
