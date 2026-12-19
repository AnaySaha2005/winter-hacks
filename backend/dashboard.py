from time import time_ns
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.auth import SettingsDependency, StoreDependency, get_account
from backend.models import AddRequest, Identifier, RequestAction, ShelterProfile, VolunteerProfile
from backend.request_queue import enqueue_request, requeue_request, retry_available_at
from backend.routing import delivery_route
from database.collections import (
    advance_queue_revision, collection_queue, dispatch_stock, queue_revision,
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
    response = {"id": item["id"], "items": item["items"], "status": item["status"]}
    if item["status"] == "pending":
        response["retryAt"] = (retry_available_at(item) + 999_999) // 1_000_000
        if item.get("match_state"):
            response["pendingReason"] = item["match_state"]
    return response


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
                **({"collectionStore": item["collection_name"]} if item.get("collection_name") else {}),
            }
            for item in active
        ],
    }


@router.post("/add_request", status_code=status.HTTP_202_ACCEPTED)
def add_request(payload: AddRequest, account: Account, store: StoreDependency, settings: SettingsDependency):
    require_role(account, "shelter-coordinator")
    if not settings.sqs_queue_url:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Delivery matching is unavailable. Try again later.")
    shelter = shelter_profile(account)
    if not shelter["shelterName"] or not shelter["location"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Save your shelter name and address before requesting a delivery.")

    request_id = uuid4().hex
    item = {
        "pk": account["pk"], "sk": "REQUEST#" + request_id, "id": request_id,
        "items": [line.model_dump() for line in payload.items], "status": "pending", "match_state": "queued",
        "shelter": {"name": shelter["shelterName"], "location": shelter["location"]}, "created": time_ns(),
    }
    if not enqueue_request(store, item):
        raise HTTPException(status.HTTP_409_CONFLICT, "Could not save the request. Try again.")
    return supply_request(item)


def enforce_retry_cooldown(item: DynamoItem, now: int) -> None:
    remaining_ns = retry_available_at(item) - now
    if remaining_ns > 0:
        seconds = (remaining_ns + 999_999_999) // 1_000_000_000
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Retry is available in {seconds} seconds.",
            headers={"Retry-After": str(seconds)},
        )


@router.post("/retry_request", status_code=status.HTTP_202_ACCEPTED)
def retry_request(payload: RequestAction, account: Account, store: StoreDependency, settings: SettingsDependency):
    require_role(account, "shelter-coordinator")
    if not settings.sqs_queue_url:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Delivery matching is unavailable. Try again later.")
    item = store.get(account["pk"], "REQUEST#" + payload.id)
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found.")
    if item["status"] != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only pending requests can be retried.")

    now = time_ns()
    enforce_retry_cooldown(item, now)
    shelter = item.get("shelter") or {"name": account.get("shelter_name"), "location": account.get("location")}
    if not shelter["name"] or not shelter["location"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Save your shelter name and address before retrying.")

    if not requeue_request(store, item, shelter, now):
        current = store.get(account["pk"], item["sk"])
        if current and current["status"] == "pending":
            enforce_retry_cooldown(current, time_ns())
        raise HTTPException(status.HTTP_409_CONFLICT, "The request changed. Refresh and try again.")
    return supply_request({**item, "match_state": "queued", "last_attempt_at": now})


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
    store: Store, item: DynamoItem, delivery_id: str, revision: str | None = None,
) -> list[DynamoItem]:
    names = {"#status": "status"}
    values = {":completed": "completed", ":assigned": "assigned", ":delivery": delivery_id}
    condition = "#status = :assigned AND delivery_id = :delivery"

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
def complete_delivery(payload: RequestAction, account: Account, store: StoreDependency):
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
        updates.extend(finish_supply_request(store, related, delivery["id"], revision))

    if updates and not store.transaction(*updates):
        saved = store.get(delivery["coordinator"], delivery["request_key"])
        delivery_completed = owned_delivery(store, account, payload.id)["status"] == "completed"
        if not delivery_completed or (related and not (saved and saved["status"] == "completed")):
            raise HTTPException(status.HTTP_409_CONFLICT, "The delivery changed or there is insufficient stock. Refresh and try again.")
    return delivery_lists(store, account)


@router.get("/route_plan")
def route_plan(id: RequestId, account: Account, store: StoreDependency):
    import os
    from backend.airroute import best_path
    require_role(account, "volunteer")
    delivery = owned_delivery(store, account, id)
    if delivery.get("route_mode") == "aws_distance" or os.getenv("ROUTE_ENGINE") == "aws":
        return {"mode": "aws_distance"}
    try:
        plan = best_path(delivery["pickupAddress"], delivery["shelter"]["location"])
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    plan["assigned_score"] = delivery.get("route_score")
    plan["assigned_mode"] = delivery.get("route_mode")
    return plan
