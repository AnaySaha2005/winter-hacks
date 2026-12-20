from decimal import Decimal
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from time import time_ns

from backend.assignments import VolunteerQueue, choose_volunteer, new_volunteer_delivery, volunteer_assignment
from backend.models import RoutePoint
from backend.request_queue import RequestJob, attempt_guard
from backend.road_distance import NoRoadRoute
from backend.routing import delivery_route
from database.collections import (
    advance_queue_revision, collection_directory, collection_key, collection_queue, new_item,
    queue_revision, queued_request, read_inventory, require_available_stock, reserved_inventory,
)
from database.store import DynamoItem, Store, encode
from route_planner.dispatch import Estimate


class MatchingConflict(RuntimeError):
    """The worker should retry from fresh inventory and queue data."""


@dataclass
class Candidate:
    facility: DynamoItem
    revision: str | None
    latest_queue_time: int
    reserved: Counter[str]
    estimate: Estimate


def match_request(store: Store, job: RequestJob, road_distance: Callable[[list[RoutePoint]], int | Estimate]) -> None:
    distances: dict[tuple[str, str], Estimate | None] = {}
    for _ in range(3):
        request = store.get(job.shelterKey, job.request_key)
        if (
            not request or request["status"] != "pending" or request.get("match_state") != "queued"
            or int(request.get("match_attempt", 0)) != job.attempt
        ):
            return

        shelter = request["shelter"]
        items = request["items"]
        candidates = []
        has_stock = False
        try:
            for facility in collection_directory(store):
                collection_id = facility["collectionId"]
                revision = queue_revision(store, collection_id)
                queue = collection_queue(store, collection_id)
                reserved = reserved_inventory(queue)
                stock = {row["supply"]: int(row["quantity"]) for row in read_inventory(store, collection_id)}
                if queue_revision(store, collection_id) != revision:
                    raise MatchingConflict("Inventory reservations changed during the lookup.")
                if any(stock.get(line["supply"], 0) - reserved[line["supply"]] < int(line["quantity"]) for line in items):
                    continue

                has_stock = True
                route_key = (collection_id, facility["location"])
                if route_key not in distances:
                    points = delivery_route({
                        "source": facility["storeName"], "pickupAddress": facility["location"], "shelter": shelter,
                    })
                    try:
                        result = road_distance(points)
                        distances[route_key] = (result if isinstance(result, Estimate)
                                                else Estimate(result, result / 1000, "aws_distance"))
                    except NoRoadRoute:
                        distances[route_key] = None
                estimate = distances[route_key]
                if estimate is not None:
                    latest = int(queue[-1]["created"]) if queue else 0
                    candidates.append(Candidate(facility, revision, latest, reserved, estimate))
        except MatchingConflict:
            continue

        if candidates:
            selected = min(candidates, key=lambda item: (item.estimate.score, item.estimate.meters, item.facility["collectionId"]))
            volunteer = choose_volunteer(store, request["pk"])
            if volunteer is None:
                if record_unmatched(store, request, "no_volunteer"):
                    return
            elif assign_request(store, request, selected, volunteer):
                return
        elif record_unmatched(store, request, "no_road_route" if has_stock else "insufficient_stock"):
            return

    raise MatchingConflict("Inventory, volunteer workload, or the request changed while assigning the delivery.")


def record_unmatched(store: Store, request: DynamoItem, reason: str) -> bool:
    values = {":pending": "pending", ":queued": "queued", ":reason": reason}
    attempt_condition = attempt_guard(request, values)
    return store.transaction({"Update": {
        "Key": store.key(request["pk"], request["sk"]),
        "ConditionExpression": f"#status = :pending AND match_state = :queued AND {attempt_condition}",
        "UpdateExpression": "SET match_state = :reason",
        "ExpressionAttributeNames": {"#status": "status"},
        "ExpressionAttributeValues": encode(values),
    }})


def assign_request(store: Store, request: DynamoItem, candidate: Candidate, volunteer: VolunteerQueue) -> bool:
    facility = candidate.facility
    collection_id = facility["collectionId"]
    estimate = candidate.estimate
    queue_time = max(time_ns(), candidate.latest_queue_time + 1)
    queued = queued_request(
        {**request, "collection_id": collection_id, "created": queue_time},
        {"shelterName": request["shelter"]["name"], "location": request["shelter"]["location"]},
    )
    queued["road_distance_meters"] = estimate.meters
    delivery = new_volunteer_delivery(request, volunteer, facility, request["shelter"], estimate.meters)
    delivery["route_score"] = Decimal(str(estimate.score))
    delivery["route_mode"] = estimate.mode
    values = {
        ":pending": "pending", ":queued": "queued", ":assigned": "assigned",
        ":collection": collection_id, ":name": facility["storeName"],
        ":volunteer": volunteer.key, ":delivery": delivery["id"],
    }
    attempt_condition = attempt_guard(request, values)
    if estimate.plan is not None:
        delivery["route_plan"] = estimate.plan

    return store.transaction(
        {"ConditionCheck": {
            "TableName": store.collections_table, "Key": collection_key(collection_id),
            "ConditionExpression": "store_name = :name AND #location = :location",
            "ExpressionAttributeNames": {"#location": "location"},
            "ExpressionAttributeValues": encode({":name": facility["storeName"], ":location": facility["location"]}),
        }},
        {"Update": {
            "Key": store.key(request["pk"], request["sk"]),
            "ConditionExpression": f"#status = :pending AND match_state = :queued AND {attempt_condition}",
            "UpdateExpression": (
                "SET #status = :assigned, collection_id = :collection, collection_name = :name, "
                "volunteer_key = :volunteer, delivery_id = :delivery REMOVE match_state"
            ),
            "ExpressionAttributeNames": {"#status": "status"},
            "ExpressionAttributeValues": encode(values),
        }},
        new_item(store.table, "pk", queued),
        *volunteer_assignment(store, volunteer, delivery),
        advance_queue_revision(store, collection_id, candidate.revision),
        *require_available_stock(store, collection_id, request["items"], candidate.reserved),
    )
