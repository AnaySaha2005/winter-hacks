import os

from fastapi import APIRouter, HTTPException

from backend.auth import SettingsDependency, StoreDependency
from backend.collection import owned_collection
from backend.dashboard import Account, RequestId, delivery_info, owned_delivery, volunteer_delivery_details
from backend.road_distance import RoadDistances
from backend.routing import delivery_route
from database.collections import collection_queue
from database.deliveries import get_delivery, legacy_delivery_for_request, migrate_legacy_delivery, save_route
from database.store import DynamoItem, Store
from route_planner.airroute import best_path
from route_planner.saved_routes import pack_plan, unpack_plan

router = APIRouter()


def delivery_not_found():
    return HTTPException(404, "Delivery not found.")


def authorized_delivery(store: Store, account: DynamoItem, id: str) -> DynamoItem:
    role = account["role"]
    if role == "volunteer":
        return owned_delivery(store, account, id)

    delivery = get_delivery(store, id)
    if role == "shelter-coordinator":
        if delivery:
            if delivery["coordinator"] != account["pk"]:
                raise delivery_not_found()
            return delivery
        shelter_key = account["pk"]
        collection_id = None
    elif role == "collection-coordinator":
        collection_id = owned_collection(account, store)["collection_id"]
        if delivery:
            if delivery.get("collection_id") != collection_id:
                raise delivery_not_found()
            return delivery
        queue_item = store.get("COLLECTION#" + collection_id, "REQUEST#" + id)
        if queue_item:
            shelter_key = queue_item["shelter_owner"]
        else:
            saved = store.get("ROUTE#" + id, "PLAN")
            if not saved or saved.get("collection_id") != collection_id:
                raise delivery_not_found()
            shelter_key = saved["shelter_key"]
    else:
        raise HTTPException(403, "Your role cannot access this resource.")

    request = store.get(shelter_key, "REQUEST#" + id)
    if not request or not request.get("collection_id") or (
        collection_id and request["collection_id"] != collection_id
    ):
        raise delivery_not_found()
    legacy = legacy_delivery_for_request(store, request)
    if legacy:
        return {**legacy, "collection_id": request["collection_id"]}
    # Migration may have replaced the legacy link between the two lookups.
    delivery = get_delivery(store, id)
    if delivery and delivery["coordinator"] == shelter_key and delivery.get("collection_id") == request["collection_id"]:
        return delivery
    raise delivery_not_found()


@router.get("/delivery_details")
def delivery_details(id: RequestId, account: Account, store: StoreDependency):
    delivery = authorized_delivery(store, account, id)
    if account["role"] == "volunteer":
        return volunteer_delivery_details(store, account, delivery)

    status = "completed"
    if delivery["status"] != "completed":
        queue = collection_queue(store, delivery["collection_id"])
        status = "current" if queue and queue[0]["id"] == id else "upcoming"
    return {**delivery_info(delivery), "id": id, "status": status}


@router.get("/route_plan")
def route_plan(id: RequestId, account: Account, store: StoreDependency, settings: SettingsDependency):
    delivery = authorized_delivery(store, account, id)
    if "request_id" in delivery:
        saved = get_delivery(store, delivery["request_id"], include_route=True)
    else:
        saved = migrate_legacy_delivery(store, delivery)
    if not saved:
        raise HTTPException(409, "The delivery changed. Open the route again.")

    packed = saved.get("route_plan")
    assigned_mode = saved.get("route_mode")
    if packed is None:
        # Existing deliveries without a plan keep the first one successfully saved.
        aws_route = assigned_mode == "aws_distance" or (
            assigned_mode is None and os.getenv("ROUTE_ENGINE") == "aws"
        )
        try:
            plan = (RoadDistances(settings.region).plan(delivery_route(saved)) if aws_route else
                    best_path(saved["pickupAddress"], saved["shelter"]["location"]))
            packed = save_route(store, saved, pack_plan(plan))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if packed is None:
            raise HTTPException(409, "The delivery changed. Open the route again.")

    return {
        **unpack_plan(packed),
        "assigned_score": saved.get("route_score"),
        "assigned_mode": assigned_mode,
    }
