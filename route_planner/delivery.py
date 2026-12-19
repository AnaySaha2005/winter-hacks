import os

from fastapi import APIRouter, HTTPException

from backend.auth import StoreDependency
from backend.dashboard import Account, RequestId, owned_delivery, require_role
from route_planner.airroute import best_path

router = APIRouter()


@router.get("/route_plan")
def route_plan(id: RequestId, account: Account, store: StoreDependency):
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
