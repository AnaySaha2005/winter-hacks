from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from backend.auth import StoreDependency
from backend.dashboard import Account, require_role
from backend.models import CollectionProfile, InventoryItem, Supply
from database.collections import (
    collection_directory, collection_queue, inventory_change, queue_revision, read_collection, read_inventory, reserved_inventory,
)
from database.store import encode

router = APIRouter(prefix="/backend", tags=["collection stores"])


def owned_collection(account: Account, store: StoreDependency):
    require_role(account, "collection-coordinator")
    collection = read_collection(store, account.get("collection_id"))
    if not collection or collection["coordinator_email"] != account["email"]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection store not found.")
    return collection


def profile_response(collection, account):
    return {
        "collectionId": collection["collection_id"],
        "storeName": collection["store_name"],
        "coordinatorName": collection["coordinator_name"],
        "location": collection["location"],
        "phone": account["phone_number"],
        "description": account["description"],
    }


@router.get("/collection_store")
def get_collection(account: Account, store: StoreDependency):
    return profile_response(owned_collection(account, store), account)


@router.put("/collection_store")
def update_collection(payload: CollectionProfile, account: Account, store: StoreDependency):
    collection = owned_collection(account, store)
    updated = {
        **collection,
        "store_name": payload.storeName,
        "coordinator_name": payload.coordinatorName,
        "location": payload.location,
    }
    updated_account = {**account, "phone_number": payload.phone, "description": payload.description}
    saved = store.transaction(
        {"Put": {
            "TableName": store.collections_table, "Item": encode(updated),
            "ConditionExpression": "coordinator_email = :owner",
            "ExpressionAttributeValues": encode({":owner": account["email"]}),
        }},
        {"Update": {
            "Key": store.key(account["pk"], "PROFILE"),
            "UpdateExpression": "SET phone_number = :phone, description = :description",
            "ConditionExpression": "collection_id = :collection",
            "ExpressionAttributeValues": encode({
                ":phone": payload.phone, ":description": payload.description, ":collection": collection["collection_id"],
            }),
        }},
    )
    if not saved:
        raise HTTPException(status.HTTP_409_CONFLICT, "The collection profile could not be saved. Try again.")
    return profile_response(updated, updated_account)


@router.get("/collection_stores")
def list_collection_stores(account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    return collection_directory(store)


@router.get("/collection_deliveries")
def collection_deliveries(account: Account, store: StoreDependency):
    collection = owned_collection(account, store)
    deliveries = [
        {
            "id": item["id"], "shelter": item["shelter"], "items": item["items"],
            "distanceKm": int(item["road_distance_meters"]) / 1000 if "road_distance_meters" in item else None,
        }
        for item in collection_queue(store, collection["collection_id"])
    ]
    return {
        "collectionId": collection["collection_id"],
        "origin": {"name": collection["store_name"], "location": collection["location"]},
        "current": deliveries[0] if deliveries else None,
        "upcoming": deliveries[1:],
    }


def inventory_item(supply: str, quantity: int, reserved: int):
    return {"supply": supply, "quantity": quantity, "reserved": reserved, "available": max(0, quantity - reserved)}


@router.get("/inventory")
def get_inventory(account: Account, store: StoreDependency):
    collection = owned_collection(account, store)
    collection_id = collection["collection_id"]
    for _ in range(3):
        revision = queue_revision(store, collection_id)
        reserved = reserved_inventory(collection_queue(store, collection_id))
        stock = {item["supply"]: int(item["quantity"]) for item in read_inventory(store, collection_id)}
        if queue_revision(store, collection_id) == revision:
            return {
                "collectionId": collection_id,
                "items": [
                    inventory_item(supply, stock.get(supply, 0), reserved[supply])
                    for supply in sorted(stock.keys() | reserved.keys())
                ],
            }
    raise HTTPException(status.HTTP_409_CONFLICT, "Inventory changed. Refresh and try again.")


@router.put("/inventory")
def save_inventory(payload: InventoryItem, account: Account, store: StoreDependency):
    collection = owned_collection(account, store)
    collection_id = collection["collection_id"]
    revision = queue_revision(store, collection_id)
    reserved = reserved_inventory(collection_queue(store, collection_id))[payload.supply]
    if payload.quantity < reserved:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Keep at least {reserved} in stock for queued deliveries.")
    if not inventory_change(store, collection, payload.supply, payload.quantity, revision):
        raise HTTPException(status.HTTP_409_CONFLICT, "Inventory changed. Refresh and try again.")
    return inventory_item(payload.supply, payload.quantity, reserved)


@router.delete("/inventory")
def remove_inventory(supply: Annotated[Supply, Query()], account: Account, store: StoreDependency):
    collection = owned_collection(account, store)
    collection_id = collection["collection_id"]
    revision = queue_revision(store, collection_id)
    if reserved_inventory(collection_queue(store, collection_id))[supply]:
        raise HTTPException(status.HTTP_409_CONFLICT, "This supply is reserved for queued deliveries.")
    if not inventory_change(store, collection, supply, None, revision):
        raise HTTPException(status.HTTP_409_CONFLICT, "Inventory changed. Refresh and try again.")
    return {"ok": True}
