from decimal import Decimal
from time import time_ns
from uuid import uuid4

from backend.auth import passwords
from database.collections import collection_item, new_item, queued_request
from database.store import Store, account_key

DEMO_PASSWORD = "WinterHacks-Demo"
DEMO_ROLES = {
    "volunteer@example.com": "volunteer",
    "shelter@example.com": "shelter-coordinator",
    "collection@example.com": "collection-coordinator",
}
SEED_KEY = ("SYSTEM#DEMO", "SEED#COLLECTION")


def demo_records(store: Store, password: str):
    collection = collection_item("collection@example.com", {
        "storeName": "Winter Donation Centre",
        "coordinatorName": "Demo Collection Coordinator",
        "location": "789 Yonge St, Toronto, ON",
    })
    shelter = {"name": "Downtown Demo Shelter", "location": "100 Queen St W, Toronto, ON"}
    profile_fields = {
        "volunteer": {"name": "Demo Volunteer"},
        "shelter-coordinator": {"shelter_name": shelter["name"], "location": shelter["location"]},
        "collection-coordinator": {"collection_id": collection["collection_id"]},
    }
    accounts = [
        {
            "pk": account_key(email), "sk": "PROFILE", "email": email, "role": role,
            "password_hash": passwords.hash(password), "phone_number": "416-555-0100", "demo_account": True,
            "description": "", **profile_fields[role],
        }
        for email, role in DEMO_ROLES.items()
    ]
    request_id, delivery_id = uuid4().hex, uuid4().hex
    created = time_ns()
    supplies = [{"supply": "Blankets", "quantity": 5}]
    request = {
        "pk": account_key("shelter@example.com"), "sk": "REQUEST#" + request_id, "id": request_id,
        "items": supplies, "status": "assigned", "created": created, "delivery_id": delivery_id,
        "collection_id": collection["collection_id"],
    }
    delivery = {
        "pk": account_key("volunteer@example.com"), "sk": "DELIVERY#" + delivery_id, "id": delivery_id,
        "source": collection["store_name"], "pickupAddress": collection["location"],
        "shelter": shelter, "distance": Decimal("3.1"), "items": supplies, "created": created,
        "status": "pending", "coordinator": request["pk"], "request_key": request["sk"],
    }
    return [
        (store.table, ("pk", "sk"), {"pk": SEED_KEY[0], "sk": SEED_KEY[1]}),
        *((store.table, ("pk", "sk"), account) for account in accounts),
        (store.table, ("pk", "sk"), request),
        (store.table, ("pk", "sk"), queued_request(request, {"shelterName": shelter["name"], "location": shelter["location"]})),
        (store.table, ("pk", "sk"), delivery),
        (store.collections_table, ("collection_id",), collection),
        *((store.inventory_table, ("collection_id", "supply"), {
            "collection_id": collection["collection_id"], "supply": supply, "quantity": quantity,
        }) for supply, quantity in [("Blankets", 25), ("Winter jackets", 12), ("Gloves", 48)]),
    ]


def seed_demo(store: Store) -> bool:
    if store.get(*SEED_KEY):
        return False

    operations = [new_item(table, keys[0], item) for table, keys, item in demo_records(store, DEMO_PASSWORD)]
    if store.transaction(*operations):
        return True
    if store.get(*SEED_KEY):
        return False
    raise RuntimeError("A demo email already exists or the seed conflicted. Existing accounts were preserved.")
