from time import time_ns
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.auth import StoreDependency, get_account
from backend.models import AddRequest, CompleteDelivery, Identifier, ShelterProfile, VolunteerProfile
from backend.routing import delivery_route
from database.collections import (
    advance_queue_revision, collection_key, collection_queue, dispatch_stock, new_item, queue_revision,
    queued_request, read_collection, require_available_stock, reserved_inventory,
)
from database.store import DynamoItem, Store, encode

router = APIRouter(prefix="/backend", tags=["dashboards"])
Account = Annotated[DynamoItem, Depends(get_account)]
RequestId = Annotated[Identifier, Query()]


def require_role(account: DynamoItem, role: str) -> None:
    if account["role"] != role:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot access this resource.")


def volunteer_profile(account: DynamoItem) -> DynamoItem:
    return {"name": account.get("name", ""), "phone": account["phone_number"], "description": account["description"]}


def shelter_profile(account: DynamoItem) -> DynamoItem:
    return {
        "shelterName": account.get("shelter_name", ""), "location": account.get("location", ""),
        "phone": account["phone_number"], "description": account["description"],
    }


@router.get("/profile")
def get_profile(account: Account):
    require_role(account, "volunteer")
    return volunteer_profile(account)


@router.put("/profile")
def save_profile(payload: VolunteerProfile, account: Account, store: StoreDependency):
    require_role(account, "volunteer")
    saved = store.update(account["pk"], "PROFILE", {
        "name": payload.name, "phone_number": payload.phone, "description": payload.description,
    })
    return volunteer_profile(saved)


@router.get("/shelter_profile")
def get_shelter(account: Account):
    require_role(account, "shelter-coordinator")
    return shelter_profile(account)


@router.put("/shelter_profile")
def save_shelter(payload: ShelterProfile, account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    saved = store.update(account["pk"], "PROFILE", {
        "shelter_name": payload.shelterName, "location": payload.location,
        "phone_number": payload.phone, "description": payload.description,
    })
    return shelter_profile(saved)


def supply_request(item: DynamoItem) -> DynamoItem:
    return {"id": item["id"], "items": item["items"], "status": item["status"]}


@router.get("/saved_requests")
def saved_requests(account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    ordered = sorted(store.query(account["pk"], "REQUEST#"), key=lambda item: (item["created"], item["id"]))
    return [supply_request(item) for item in ordered]


@router.get("/ongoing_requests")
def ongoing_requests(account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    shelter = shelter_profile(account)
    requests = sorted(store.query(account["pk"], "REQUEST#"), key=lambda item: (item["created"], item["id"]))
    active = [item for item in requests if item["status"] in {"open", "assigned"}]
    collection_ids = {item["collection_id"] for item in active if item.get("collection_id")}
    current_by_collection = {}
    for collection_id in collection_ids:
        queue = collection_queue(store, collection_id)
        current_by_collection[collection_id] = queue[0]["id"] if queue else None

    return {
        "shelter": {"shelterName": shelter["shelterName"], "location": shelter["location"]}
        if shelter["shelterName"] and shelter["location"] else None,
        "requests": [
            {
                "id": item["id"],
                "itemCount": str(sum(int(line["quantity"]) for line in item["items"])),
                "deliveryStatus": (
                    "ongoing" if current_by_collection.get(item["collection_id"]) == item["id"] else "upcoming"
                ) if item.get("collection_id") else None,
            }
            for item in active
        ],
    }


@router.post("/add_request", status_code=status.HTTP_201_CREATED)
def add_request(payload: AddRequest, account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    request_id = uuid4().hex
    item = {
        "pk": account["pk"], "sk": "REQUEST#" + request_id, "id": request_id,
        "items": [line.model_dump() for line in payload.items], "status": "open", "created": time_ns(),
    }
    if payload.collectionId is None:
        created = store.create(item)
    else:
        shelter = shelter_profile(account)
        if not shelter["shelterName"] or not shelter["location"]:
            raise HTTPException(status.HTTP_409_CONFLICT, "Save your shelter name and address before requesting a delivery.")
        if not read_collection(store, payload.collectionId):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection store not found.")
        item["collection_id"] = payload.collectionId
        revision = queue_revision(store, payload.collectionId)
        queue = collection_queue(store, payload.collectionId)
        if queue:
            item["created"] = max(item["created"], int(queue[-1]["created"]) + 1)
        queued = queued_request(item, shelter)
        created = store.transaction(
            {"ConditionCheck": {
                "TableName": store.collections_table,
                "Key": collection_key(payload.collectionId),
                "ConditionExpression": "attribute_exists(collection_id)",
            }},
            new_item(store.table, "pk", item),
            new_item(store.table, "pk", queued),
            advance_queue_revision(store, payload.collectionId, revision),
            *require_available_stock(store, payload.collectionId, item["items"], reserved_inventory(queue)),
        )
    if not created:
        raise HTTPException(status.HTTP_409_CONFLICT, "The store has insufficient available stock for this request or its queue changed. Check the quantities and try again.")
    return supply_request(item)


def queue_removal(store: Store, item: DynamoItem) -> DynamoItem:
    return {"Delete": {
        "Key": store.key("COLLECTION#" + item["collection_id"], item["sk"]),
        "ConditionExpression": "shelter_owner = :owner",
        "ExpressionAttributeValues": encode({":owner": item["pk"]}),
    }}


@router.delete("/remove_request")
def remove_request(id: RequestId, account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    key = "REQUEST#" + id
    item = store.get(account["pk"], key)
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found.")
    if item["status"] == "assigned":
        raise HTTPException(status.HTTP_409_CONFLICT, "An assigned delivery cannot be removed while in progress.")

    if item.get("collection_id") and item["status"] == "open":
        collection_id = item["collection_id"]
        revision = queue_revision(store, collection_id)
        removed = store.transaction(
            {"Delete": {
                "Key": store.key(item["pk"], item["sk"]),
                "ConditionExpression": "#status = :open AND collection_id = :collection",
                "ExpressionAttributeNames": {"#status": "status"},
                "ExpressionAttributeValues": encode({":open": "open", ":collection": item["collection_id"]}),
            }},
            queue_removal(store, item),
            advance_queue_revision(store, collection_id, revision),
        )
    else:
        removed = store.remove_request(account["pk"], key, item["status"])
    if not removed:
        raise HTTPException(status.HTTP_409_CONFLICT, "The request changed. Refresh and try again.")
    return {"ok": True}


def finish_supply_request(
    store: Store, item: DynamoItem, revision: str | None = None, delivery_id: str | None = None,
) -> list[DynamoItem]:
    names = {"#status": "status"}
    values = {":completed": "completed", ":assigned": "assigned"}
    if delivery_id is None:
        condition = "#status IN (:open, :assigned)"
        values[":open"] = "open"
    else:
        condition = "#status = :assigned AND delivery_id = :delivery"
        values[":delivery"] = delivery_id

    collection_id = item.get("collection_id")
    if collection_id:
        condition += " AND collection_id = :collection"
        values[":collection"] = collection_id

    operations = [{"Update": {
        "Key": store.key(item["pk"], item["sk"]),
        "ConditionExpression": condition,
        "UpdateExpression": "SET #status = :completed",
        "ExpressionAttributeNames": names,
        "ExpressionAttributeValues": encode(values),
    }}]
    if collection_id:
        operations.extend([
            queue_removal(store, item),
            advance_queue_revision(store, collection_id, revision),
            *dispatch_stock(store, collection_id, item["items"]),
        ])
    return operations


@router.post("/complete_shelter_delivery")
def complete_shelter_delivery(payload: CompleteDelivery, account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    item = store.get(account["pk"], "REQUEST#" + payload.id)
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found.")
    if not item.get("collection_id"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This request is not linked to a collection store.")
    if item["status"] == "completed":
        return supply_request(item)
    if item["status"] == "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "This request is waiting for stock.")
    collection_id = item["collection_id"]
    revision = queue_revision(store, collection_id)
    queue = collection_queue(store, collection_id)
    if not queue or queue[0]["id"] != payload.id or queue[0]["shelter_owner"] != account["pk"]:
        saved = store.get(item["pk"], item["sk"])
        if saved and saved["status"] == "completed":
            return supply_request(saved)
        raise HTTPException(status.HTTP_409_CONFLICT, "Only the ongoing delivery can be marked completed.")
    completed = store.transaction(*finish_supply_request(store, item, revision))
    saved = store.get(item["pk"], item["sk"])
    if not saved or (not completed and saved["status"] != "completed"):
        raise HTTPException(status.HTTP_409_CONFLICT, "The queue changed or there is insufficient physical stock. Refresh and try again.")
    return supply_request(saved)


def delivery_info(item: DynamoItem) -> DynamoItem:
    return {key: item[key] for key in ("id", "source", "pickupAddress", "shelter", "distance", "items")}


def split_deliveries(store: Store, account: DynamoItem) -> tuple[list[DynamoItem], list[DynamoItem]]:
    deliveries = sorted(store.query(account["pk"], "DELIVERY#"), key=lambda item: (item["created"], item["id"]))
    return (
        [item for item in deliveries if item["status"] == "pending"],
        [item for item in deliveries if item["status"] == "completed"],
    )


def delivery_lists(store: Store, account: DynamoItem) -> DynamoItem:
    pending, completed = split_deliveries(store, account)
    return {
        "current": delivery_info(pending[0]) if pending else None,
        "upcoming": [delivery_info(item) for item in pending[1:]],
        "completed": [delivery_info(item) for item in completed],
    }


def owned_delivery(store: Store, account: DynamoItem, delivery_id: str) -> DynamoItem:
    item = store.get(account["pk"], "DELIVERY#" + delivery_id)
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Delivery not found.")
    return item


@router.get("/volunteer_requests")
def volunteer_requests(account: Account, store: StoreDependency):
    require_role(account, "volunteer")
    return delivery_lists(store, account)


@router.get("/volunteer_request")
def volunteer_request(id: RequestId, account: Account, store: StoreDependency):
    require_role(account, "volunteer")
    delivery = owned_delivery(store, account, id)
    pending, _ = split_deliveries(store, account)
    delivery_status = "completed" if delivery["status"] == "completed" else (
        "current" if pending and pending[0]["id"] == id else "upcoming"
    )
    return {**delivery_info(delivery), "status": delivery_status}


@router.get("/request_route")
def request_route(id: RequestId, account: Account, store: StoreDependency):
    require_role(account, "volunteer")
    return delivery_route(owned_delivery(store, account, id))


@router.post("/complete_delivery")
def complete_delivery(payload: CompleteDelivery, account: Account, store: StoreDependency):
    require_role(account, "volunteer")
    delivery = owned_delivery(store, account, payload.id)
    related = store.get(delivery["coordinator"], delivery["request_key"])
    updates = []
    if delivery["status"] != "completed":
        pending, _ = split_deliveries(store, account)
        if not pending or pending[0]["id"] != payload.id:
            if owned_delivery(store, account, payload.id)["status"] == "completed":
                return delivery_lists(store, account)
            raise HTTPException(status.HTTP_409_CONFLICT, "Only the current delivery can be completed.")
        updates.append({"Update": {
            "Key": store.key(delivery["pk"], delivery["sk"]),
            "ConditionExpression": "#status = :pending",
            "UpdateExpression": "SET #status = :completed",
            "ExpressionAttributeNames": {"#status": "status"},
            "ExpressionAttributeValues": encode({":pending": "pending", ":completed": "completed"}),
        }})

    if related and related["status"] != "completed":
        collection_id = related.get("collection_id")
        revision = queue_revision(store, collection_id) if collection_id else None
        updates.extend(finish_supply_request(store, related, revision, delivery["id"]))

    if updates and not store.transaction(*updates):
        saved = store.get(delivery["coordinator"], delivery["request_key"])
        delivery_completed = owned_delivery(store, account, payload.id)["status"] == "completed"
        if not delivery_completed or (related and not (saved and saved["status"] == "completed")):
            raise HTTPException(status.HTTP_409_CONFLICT, "The delivery changed or there is insufficient stock. Refresh and try again.")
    return delivery_lists(store, account)
