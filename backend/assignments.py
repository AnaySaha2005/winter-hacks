from dataclasses import dataclass
from decimal import Decimal
from time import time_ns

from database.collections import new_item
from database.store import DynamoItem, Store, decode, encode


@dataclass(frozen=True)
class VolunteerQueue:
    key: str
    demo: bool
    pending_count: int
    latest_delivery_time: int


def choose_volunteer(store: Store, shelter_key: str) -> VolunteerQueue | None:
    shelter = store.get(shelter_key, "PROFILE")
    if not shelter or shelter["role"] != "shelter-coordinator":
        return None

    demo = bool(shelter.get("demo_account"))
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
            for item in store.query(key, "DELIVERY#"):
                pending_count += item["status"] == "pending"
                latest_delivery_time = max(latest_delivery_time, int(item["created"]))
            queues.append(VolunteerQueue(key, demo, pending_count, latest_delivery_time))

    return min(queues, key=lambda queue: (queue.pending_count, queue.latest_delivery_time, queue.key), default=None)


def new_volunteer_delivery(
    request: DynamoItem, volunteer: VolunteerQueue, facility: DynamoItem, shelter: DynamoItem, meters: int,
) -> DynamoItem:
    return {
        "pk": volunteer.key, "sk": "DELIVERY#" + request["id"], "id": request["id"],
        "source": facility["storeName"], "pickupAddress": facility["location"], "shelter": shelter,
        "distance": Decimal(meters) / 1000, "items": request["items"],
        "created": max(time_ns(), volunteer.latest_delivery_time + 1), "status": "pending",
        "coordinator": request["pk"], "request_key": request["sk"],
    }


def volunteer_assignment(store: Store, volunteer: VolunteerQueue, delivery: DynamoItem) -> list[DynamoItem]:
    cohort = "demo_account = :demo" if volunteer.demo else "(attribute_not_exists(demo_account) OR demo_account = :demo)"
    return [
        {"ConditionCheck": {
            "Key": store.key(volunteer.key, "PROFILE"),
            "ConditionExpression": f"#role = :volunteer AND {cohort}",
            "ExpressionAttributeNames": {"#role": "role"},
            "ExpressionAttributeValues": encode({":volunteer": "volunteer", ":demo": volunteer.demo}),
        }},
        new_item(store.table, "pk", delivery),
    ]
