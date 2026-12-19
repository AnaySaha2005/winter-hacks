from time import time_ns
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.auth import StoreDependency, get_account
from backend.models import AddRequest, AssignDelivery, CompleteDelivery, Identifier, ShelterProfile, VolunteerProfile
from backend.routing import delivery_route
from database.store import DynamoItem, Store, account_key, encode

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
    return {
        "shelter": {"shelterName": shelter["shelterName"], "location": shelter["location"]}
        if shelter["shelterName"] and shelter["location"] else None,
        "requests": [
            {"id": item["id"], "itemCount": str(sum(int(line["quantity"]) for line in item["items"]))}
            for item in requests if item["status"] != "completed"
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
    if not store.create(item):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Could not create the request. Try again.")
    return supply_request(item)


@router.delete("/remove_request")
def remove_request(id: RequestId, account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    key = "REQUEST#" + id
    if not store.remove_request(account["pk"], key):
        if store.get(account["pk"], key):
            raise HTTPException(status.HTTP_409_CONFLICT, "An assigned delivery cannot be removed while in progress.")
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found.")
    return {"ok": True}


def delivery_info(item: DynamoItem) -> DynamoItem:
    return {key: item[key] for key in ("id", "source", "pickupAddress", "shelter", "distance", "items")}


@router.post("/assign_delivery", status_code=status.HTTP_201_CREATED)
def assign_delivery(payload: AssignDelivery, account: Account, store: StoreDependency):
    require_role(account, "shelter-coordinator")
    shelter = shelter_profile(account)
    if not shelter["shelterName"] or not shelter["location"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Save the shelter name and location before assigning a delivery.")
    request_key = "REQUEST#" + payload.requestId
    request_item = store.get(account["pk"], request_key)
    if not request_item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found.")
    if request_item["status"] != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an open request can be assigned.")
    volunteer = account_key(payload.volunteerEmail.lower())
    delivery_id = uuid4().hex
    delivery = {
        "pk": volunteer, "sk": "DELIVERY#" + delivery_id, "id": delivery_id,
        "source": payload.source, "pickupAddress": payload.pickupAddress,
        "shelter": {"name": shelter["shelterName"], "location": shelter["location"]},
        "distance": payload.distance, "items": request_item["items"], "created": time_ns(),
        "status": "pending", "coordinator": account["pk"], "request_key": request_key,
    }
    assigned = store.transaction(
        {"ConditionCheck": {
            "Key": store.key(volunteer, "PROFILE"),
            "ConditionExpression": "#role = :volunteer",
            "ExpressionAttributeNames": {"#role": "role"},
            "ExpressionAttributeValues": encode({":volunteer": "volunteer"}),
        }},
        {"Update": {
            "Key": store.key(account["pk"], request_key),
            "ConditionExpression": "#status = :open",
            "UpdateExpression": "SET #status = :assigned, delivery_id = :delivery",
            "ExpressionAttributeNames": {"#status": "status"},
            "ExpressionAttributeValues": encode({":open": "open", ":assigned": "assigned", ":delivery": delivery_id}),
        }},
        {"Put": {"Item": encode(delivery), "ConditionExpression": "attribute_not_exists(pk)"}},
    )
    if not assigned:
        raise HTTPException(status.HTTP_409_CONFLICT, "Assignment failed. Check the volunteer email and request status.")
    return delivery_info(delivery)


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
    if delivery["status"] == "completed":
        return delivery_lists(store, account)
    pending, _ = split_deliveries(store, account)
    if not pending or pending[0]["id"] != payload.id:
        if owned_delivery(store, account, payload.id)["status"] == "completed":
            return delivery_lists(store, account)
        raise HTTPException(status.HTTP_409_CONFLICT, "Only the current delivery can be completed.")

    completed = store.transaction(
        {"Update": {
            "Key": store.key(delivery["pk"], delivery["sk"]),
            "ConditionExpression": "#status = :pending",
            "UpdateExpression": "SET #status = :completed",
            "ExpressionAttributeNames": {"#status": "status"},
            "ExpressionAttributeValues": encode({":pending": "pending", ":completed": "completed"}),
        }},
        {"Update": {
            "Key": store.key(delivery["coordinator"], delivery["request_key"]),
            "ConditionExpression": "#status = :assigned AND delivery_id = :delivery",
            "UpdateExpression": "SET #status = :completed",
            "ExpressionAttributeNames": {"#status": "status"},
            "ExpressionAttributeValues": encode({":assigned": "assigned", ":completed": "completed", ":delivery": payload.id}),
        }},
    )
    if not completed and owned_delivery(store, account, payload.id)["status"] != "completed":
        raise HTTPException(status.HTTP_409_CONFLICT, "The delivery changed. Refresh and try again.")
    return delivery_lists(store, account)
