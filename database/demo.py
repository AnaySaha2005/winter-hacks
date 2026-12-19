from csv import DictReader
from decimal import Decimal
from pathlib import Path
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
    "shelter2@example.com": "shelter-coordinator",
    "shelter3@example.com": "shelter-coordinator",
    "collection2@example.com": "collection-coordinator",
}
SEED_KEY = ("SYSTEM#DEMO", "SEED#COLLECTION")

DATA = Path(__file__).resolve().parents[1] / "route_planner" / "data"
COLLECTION_SITES = {
    "collection@example.com": "C01",
    "collection2@example.com": "C02",
}
SHELTER_SITES = {
    "shelter@example.com": "S01",
    "shelter2@example.com": "S02",
    "shelter3@example.com": "S03",
}


def demo_records(store: Store, password: str):
    with (DATA / "collections.csv").open(encoding="utf-8", newline="") as file:
        collection_sites = {row["id"]: row for row in DictReader(file)}
    with (DATA / "shelters.csv").open(encoding="utf-8", newline="") as file:
        shelter_sites = {row["id"]: row for row in DictReader(file)}
    collections = {}
    profile_fields = {"volunteer@example.com": {"name": "Demo Volunteer"}}
    for email, site_id in COLLECTION_SITES.items():
        site = collection_sites[site_id]
        collections[email] = collection_item(email, {
            "storeName": site["place"],
            "coordinatorName": "Demo Collection Coordinator",
            "location": site["address"] + ", Kolkata",
        })
        profile_fields[email] = {"collection_id": collections[email]["collection_id"]}
    for email, site_id in SHELTER_SITES.items():
        site = shelter_sites[site_id]
        profile_fields[email] = {"shelter_name": site["place"], "location": site["address"] + ", Kolkata"}

    collection_email = "collection@example.com"
    shelter_email = "shelter@example.com"
    collection = collections[collection_email]
    shelter_profile = profile_fields[shelter_email]
    shelter = {"name": shelter_profile["shelter_name"], "location": shelter_profile["location"]}
    with (DATA / "routes.csv").open(encoding="utf-8", newline="") as file:
        sample_route = next(
            row for row in DictReader(file)
            if (row["source"], row["destination"]) == (COLLECTION_SITES[collection_email], SHELTER_SITES[shelter_email])
        )
    distance_km = round(Decimal(sample_route["distance_m"]) / 1000, 1)

    accounts = [
        {
            "pk": account_key(email), "sk": "PROFILE", "email": email, "role": role,
            "password_hash": passwords.hash(password), "phone_number": "416-555-0100", "demo_account": True,
            "description": "", **profile_fields[email],
        }
        for email, role in DEMO_ROLES.items()
    ]
    request_id, delivery_id = uuid4().hex, uuid4().hex
    created = time_ns()
    supplies = [{"supply": "Blankets", "quantity": 5}]
    request = {
        "pk": account_key(shelter_email), "sk": "REQUEST#" + request_id, "id": request_id,
        "items": supplies, "status": "assigned", "created": created, "delivery_id": delivery_id,
        "collection_id": collection["collection_id"],
    }
    delivery = {
        "pk": account_key("volunteer@example.com"), "sk": "DELIVERY#" + delivery_id, "id": delivery_id,
        "source": collection["store_name"], "pickupAddress": collection["location"],
        "shelter": shelter, "distance": distance_km, "items": supplies, "created": created,
        "status": "pending", "coordinator": request["pk"], "request_key": request["sk"],
    }
    stock = {
        collection_email: {"Blankets": 25, "Winter jackets": 12, "Gloves": 48},
        "collection2@example.com": {"Blankets": 12, "Winter jackets": 8, "Gloves": 12},
    }
    return [
        (store.table, ("pk", "sk"), {"pk": SEED_KEY[0], "sk": SEED_KEY[1]}),
        *((store.table, ("pk", "sk"), account) for account in accounts),
        (store.table, ("pk", "sk"), request),
        (store.table, ("pk", "sk"), queued_request(request, {"shelterName": shelter["name"], "location": shelter["location"]})),
        (store.table, ("pk", "sk"), delivery),
        *((store.collections_table, ("collection_id",), item) for item in collections.values()),
        *((store.inventory_table, ("collection_id", "supply"), {
            "collection_id": item["collection_id"], "supply": supply, "quantity": quantity,
        }) for email, item in collections.items() for supply, quantity in stock[email].items()),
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
