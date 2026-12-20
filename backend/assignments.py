from dataclasses import dataclass
from decimal import Decimal
from time import time_ns
from uuid import uuid4

from database.deliveries import new_delivery_items, volunteer_deliveries
from database.store import DynamoItem, Store, decode, encode


@dataclass(frozen=True)
class VolunteerQueue:
    key: str
    demo: bool
    pending_count: int
    latest_delivery_time: int
    revision: str | None


def workload_key(demo: bool) -> str:
    return "VOLUNTEERS#DEMO" if demo else "VOLUNTEERS#STANDARD"


def advance_workload_revision(store: Store, demo: bool) -> DynamoItem:
    return {"Update": {
        "Key": store.key(workload_key(demo), "WORKLOAD"),
        "UpdateExpression": "SET revision = :next",
        "ExpressionAttributeValues": encode({":next": uuid4().hex}),
    }}


def choose_volunteer(store: Store, shelter_key: str) -> VolunteerQueue | None:
    shelter = store.get(shelter_key, "PROFILE")
    if not shelter or shelter["role"] != "shelter-coordinator":
        return None

    demo = bool(shelter.get("demo_account"))
    workload = store.get(workload_key(demo), "WORKLOAD")
    revision = workload["revision"] if workload else None
    values = {":profile": "PROFILE", ":volunteer": "volunteer", ":user": "USER#", ":demo": demo}
    cohort = "demo_account = :demo" if demo else "(attribute_not_exists(demo_account) OR demo_account = :demo)"
    pages = store.client.get_paginator("scan").paginate(
        TableName=store.table, ConsistentRead=True, ProjectionExpression="pk",
        FilterExpression=f"begins_with(pk, :user) AND sk = :profile AND #role = :volunteer AND {cohort}",
        ExpressionAttributeNames={"#role": "role"},
        ExpressionAttributeValues=encode(values),
    )

    queues = []
    for page in pages:
        for profile in page["Items"]:
            key = decode(profile)["pk"]
            pending_count = 0
            latest_delivery_time = 0
            for item in volunteer_deliveries(store, key):
                pending_count += item["status"] == "pending"
                latest_delivery_time = max(latest_delivery_time, int(item["created"]))
            queues.append(VolunteerQueue(key, demo, pending_count, latest_delivery_time, revision))

    return min(queues, key=lambda queue: (queue.pending_count, queue.latest_delivery_time, queue.key), default=None)


def new_volunteer_delivery(
    request: DynamoItem, volunteer: VolunteerQueue, facility: DynamoItem, shelter: DynamoItem, meters: int,
) -> DynamoItem:
    return {
        "request_id": request["id"], "id": request["id"], "volunteer_key": volunteer.key,
        "collection_id": facility["collectionId"],
        "source": facility["storeName"], "pickupAddress": facility["location"], "shelter": shelter,
        "distance": Decimal(meters) / 1000, "items": request["items"],
        "created": max(time_ns(), volunteer.latest_delivery_time + 1), "status": "pending",
        "coordinator": request["pk"], "request_key": request["sk"],
    }


def volunteer_assignment(store: Store, volunteer: VolunteerQueue, delivery: DynamoItem) -> list[DynamoItem]:
    # Workload is shared across collection stores. Retry if another assignment
    # or completion changed any eligible volunteer's load during this scan.
    workload = advance_workload_revision(store, volunteer.demo)
    update = workload["Update"]
    if volunteer.revision is None:
        update["ConditionExpression"] = "attribute_not_exists(revision)"
    else:
        update["ConditionExpression"] = "revision = :previous"
        update["ExpressionAttributeValues"].update(encode({":previous": volunteer.revision}))

    cohort = "demo_account = :demo" if volunteer.demo else "(attribute_not_exists(demo_account) OR demo_account = :demo)"
    return [
        {"ConditionCheck": {
            "Key": store.key(volunteer.key, "PROFILE"),
            "ConditionExpression": f"#role = :volunteer AND {cohort}",
            "ExpressionAttributeNames": {"#role": "role"},
            "ExpressionAttributeValues": encode({":volunteer": "volunteer", ":demo": volunteer.demo}),
        }},
        workload,
        *new_delivery_items(store, delivery),
    ]
