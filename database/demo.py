from csv import DictReader
from decimal import Decimal
from pathlib import Path
from time import time_ns
from uuid import uuid4

from backend.auth import passwords
from database.collections import collection_item, new_item, queued_request
from database.deliveries import volunteer_link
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
    collection = "collection@example.com"
    shelter = "shelter@example.com"
    volunteer = "volunteer@example.com"
    with (DATA / "routes.csv").open(encoding="utf-8", newline="") as file:
        sample_route = next(
            row for row in DictReader(file)
            if (row["source"], row["destination"]) == (COLLECTION_SITES[collection], SHELTER_SITES[shelter])
        )
    distance_km = round(Decimal(sample_route["distance_m"]) / 1000, 1)
    return sample_records(
        store, password, DEMO_ROLES, COLLECTION_SITES, SHELTER_SITES,
        {volunteer: "Demo Volunteer"},
        {
            collection: {"Blankets": 25, "Winter jackets": 12, "Gloves": 48},
            "collection2@example.com": {"Blankets": 12, "Winter jackets": 8, "Gloves": 12},
        },
        [(collection, shelter, volunteer, "Blankets", 5)],
        default_distance=distance_km,
    )


def sample_records(
    store, password, roles, collection_sites, shelter_sites, volunteer_names, stock, assignments,
    *, default_distance=None, include_pending=False, route_for=None,
):
    with (DATA / "collections.csv").open(encoding="utf-8", newline="") as file:
        collection_rows = {row["id"]: row for row in DictReader(file)}
    with (DATA / "shelters.csv").open(encoding="utf-8", newline="") as file:
        shelter_rows = {row["id"]: row for row in DictReader(file)}
    collections = {}
    shelters = {}
    profile_fields = {email: {"name": name} for email, name in volunteer_names.items()}
    for email, site_id in collection_sites.items():
        site = collection_rows[site_id]
        collections[email] = collection_item(email, {
            "storeName": site["place"],
            "coordinatorName": "Demo Collection Coordinator",
            "location": site["address"] + ", Kolkata",
        })
        profile_fields[email] = {"collection_id": collections[email]["collection_id"]}
    for email, site_id in shelter_sites.items():
        site = shelter_rows[site_id]
        shelters[email] = {"name": site["place"], "location": site["address"] + ", Kolkata"}
        profile_fields[email] = {"shelter_name": site["place"], "location": shelters[email]["location"]}

    records = [
        (store.table, ("pk", "sk"), {"pk": SEED_KEY[0], "sk": SEED_KEY[1]}),
        *((store.collections_table, ("collection_id",), item) for item in collections.values()),
        *((store.inventory_table, ("collection_id", "supply"), {
            "collection_id": collections[email]["collection_id"], "supply": supply, "quantity": quantity,
        }) for email, quantities in stock.items() for supply, quantity in quantities.items()),
    ]
    for email, role in roles.items():
        records.append((store.table, ("pk", "sk"), {
            "pk": account_key(email), "sk": "PROFILE", "email": email, "role": role,
            "password_hash": passwords.hash(password), "phone_number": "416-555-0100", "demo_account": True,
            "description": "", **profile_fields[email],
        }))

    started = time_ns()
    for order, (collection_email, shelter_email, volunteer_email, supply, quantity) in enumerate(assignments):
        collection = collections[collection_email]
        shelter = shelters[shelter_email]
        request_id, delivery_id = uuid4().hex, uuid4().hex
        supplies = [{"supply": supply, "quantity": quantity}]
        request = {
            "pk": account_key(shelter_email), "sk": "REQUEST#" + request_id, "id": request_id,
            "items": supplies, "status": "assigned", "created": started + order, "delivery_id": delivery_id,
            "collection_id": collection["collection_id"],
            "volunteer_key": account_key(volunteer_email),
        }
        queue = queued_request(request, {"shelterName": shelter["name"], "location": shelter["location"]})
        delivery = {
            "request_id": request_id, "id": delivery_id, "volunteer_key": request["volunteer_key"],
            "collection_id": collection["collection_id"],
            "source": collection["store_name"], "pickupAddress": collection["location"],
            "shelter": shelter, "distance": default_distance, "items": supplies, "created": request["created"],
            "status": "pending", "coordinator": request["pk"], "request_key": request["sk"],
        }
        if route_for is not None:
            estimate = route_for(collection["location"], shelter["location"])
            queue["road_distance_meters"] = estimate.meters
            request.update(shelter=shelter, collection_name=collection["store_name"])
            delivery.update(
                distance=Decimal(estimate.meters) / 1000, route_mode=estimate.mode,
                route_score=Decimal(str(estimate.score)), route_plan=estimate.plan,
            )
        records.extend((
            (store.table, ("pk", "sk"), request),
            (store.table, ("pk", "sk"), queue),
            (store.table, ("pk", "sk"), volunteer_link(delivery)),
            (store.deliveries_table, ("request_id",), delivery),
        ))

    if include_pending:
        for email, shelter in shelters.items():
            request_id = uuid4().hex
            records.append((store.table, ("pk", "sk"), {
                "pk": account_key(email), "sk": "REQUEST#" + request_id, "id": request_id,
                "items": [{"supply": "Blankets", "quantity": 50}], "status": "pending",
                "created": started - 180 * 1_000_000_000, "match_state": "insufficient_stock", "shelter": shelter,
            }))
    return records


def seed_demo(store: Store) -> bool:
    if store.get(*SEED_KEY):
        return False

    operations = [new_item(table, keys[0], item) for table, keys, item in demo_records(store, DEMO_PASSWORD)]
    if store.transaction(*operations):
        return True
    if store.get(*SEED_KEY):
        return False
    raise RuntimeError("A demo email already exists or the seed conflicted. Existing accounts were preserved.")
