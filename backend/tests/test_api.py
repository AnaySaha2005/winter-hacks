from decimal import Decimal
from time import time_ns
from uuid import uuid4
from hashlib import sha256

import boto3
from fastapi.testclient import TestClient
from moto import mock_aws
import pytest

from backend.config import Settings
from backend.main import create_app
from database.demo import DEMO_PASSWORD, DEMO_ROLES, seed_demo
from database.reset_cloud_demo import CLOUD_DEMO_PASSWORD, replace_records, replacement_records, scan_tables
from database.setup import create_tables
from database.store import Store, account_key, get_store

ORIGIN = "http://localhost:5173"
PASSWORD = "test-only-strong-password"


@pytest.fixture
def clients():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        settings = Settings("us-east-1", "winter-hacks-test", "http://localhost:8000", (ORIGIN,))
        store = Store(client, settings.table)
        create_tables(store, local=False)
        app = create_app(settings)
        app.dependency_overrides[get_store] = lambda: store
        with (
            TestClient(app, headers={"Origin": ORIGIN}) as coordinator,
            TestClient(app, headers={"Origin": ORIGIN}) as volunteer,
            TestClient(app, headers={"Origin": ORIGIN}) as other,
        ):
            yield coordinator, volunteer, other, store


def signup(client, email, role):
    response = client.post("/backend/signup", json={
        "email": email, "password": PASSWORD, "role": role, "phone": "416-555-0100",
    })
    assert response.status_code == 201, response.text
    assert response.json() == {"email": email, "role": role}
    return response


def test_password_auth_and_role_isolation(clients):
    coordinator, volunteer, other, store = clients
    assert other.get("/backend/session").status_code == 401
    response = signup(volunteer, "volunteer@example.com", "volunteer")
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "samesite=lax" in response.headers["set-cookie"].lower()
    assert "no-store" in response.headers["cache-control"]
    user = store.get(account_key("volunteer@example.com"), "PROFILE")
    assert user["password_hash"].startswith("$argon2id$")
    assert PASSWORD not in user["password_hash"]
    assert user["phone_number"] == "416-555-0100"
    token = volunteer.cookies["myapp_session"]
    assert store.get("SESSION#" + sha256(token.encode()).hexdigest(), "SESSION")
    assert not store.get("SESSION#" + token, "SESSION")

    signup(coordinator, "shelter@example.com", "shelter-coordinator")
    assert volunteer.get("/backend/saved_requests").status_code == 403
    assert coordinator.get("/backend/volunteer_requests").status_code == 403
    assert volunteer.get("/backend/shelter_profile").status_code == 403
    assert volunteer.put("/backend/profile", json={
        "name": "Volunteer", "phone": "416-555-0101", "description": "Local volunteer",
        "role": "shelter-coordinator",
    }).status_code == 422
    assert volunteer.put("/backend/profile", json={
        "name": "Volunteer", "phone": "416-555-0101", "description": "Local volunteer",
    }).json()["name"] == "Volunteer"
    assert volunteer.post("/backend/logout").status_code == 200
    assert not store.get("SESSION#" + sha256(token.encode()).hexdigest(), "SESSION")
    assert volunteer.get("/backend/session").status_code == 401
    assert volunteer.post("/backend/signin", json={"email": "volunteer@example.com", "password": "bad"}).status_code == 401
    assert volunteer.post("/backend/signin", json={"email": "VOLUNTEER@example.com", "password": PASSWORD}).status_code == 200
    assert volunteer.get("/backend/session").json()["role"] == "volunteer"
    assert volunteer.get("/backend/profile").json()["phone"] == "416-555-0101"
    assert other.post("/backend/signup", json={
        "email": "volunteer@example.com", "password": PASSWORD, "role": "shelter-coordinator", "phone": "555",
    }).status_code == 409


def test_shelter_requests_and_existing_volunteer_deliveries(clients):
    coordinator, volunteer, other, store = clients
    signup(coordinator, "shelter@example.com", "shelter-coordinator")
    signup(volunteer, "volunteer@example.com", "volunteer")
    signup(other, "other@example.com", "volunteer")
    shelter = {
        "shelterName": "North Shelter", "location": "100 Queen St W, Toronto",
        "phone": "416-555-0123", "description": "Winter supplies",
    }
    assert coordinator.put("/backend/shelter_profile", json=shelter).json() == shelter
    assert coordinator.get("/backend/shelter_profile").json() == shelter

    def add(quantity):
        response = coordinator.post("/backend/add_request", json={"items": [{"supply": "Blankets", "quantity": quantity}]})
        assert response.status_code == 201
        return response.json()["id"]

    def seed_existing_delivery(request_id):
        coordinator_key = account_key("shelter@example.com")
        request_key = "REQUEST#" + request_id
        item = store.get(coordinator_key, request_key)
        delivery_id = uuid4().hex
        store.update(coordinator_key, request_key, {"status": "assigned", "delivery_id": delivery_id})
        assert store.create({
            "pk": account_key("volunteer@example.com"),
            "sk": "DELIVERY#" + delivery_id,
            "id": delivery_id,
            "source": "Donation pickup",
            "pickupAddress": "789 Yonge St, Toronto",
            "shelter": {"name": shelter["shelterName"], "location": shelter["location"]},
            "distance": Decimal("3.1"),
            "items": item["items"],
            "created": time_ns(),
            "status": "pending",
            "coordinator": coordinator_key,
            "request_key": request_key,
        })
        return delivery_id

    first, second = add(3), add(8)
    disposable = add(1)
    assert coordinator.delete("/backend/remove_request", params={"id": disposable}).status_code == 200
    assert [entry["id"] for entry in coordinator.get("/backend/saved_requests").json()] == [first, second]
    assert coordinator.post("/backend/assign_delivery", json={"requestId": first}).status_code == 404
    first_delivery, second_delivery = seed_existing_delivery(first), seed_existing_delivery(second)
    assert coordinator.delete("/backend/remove_request", params={"id": first}).status_code == 409
    queue = volunteer.get("/backend/volunteer_requests").json()
    assert queue["current"]["id"] == first_delivery
    assert queue["upcoming"][0]["id"] == second_delivery
    assert queue["current"]["shelter"]["name"] == shelter["shelterName"]
    assert queue["current"]["items"][0]["quantity"] == 3
    assert other.get("/backend/request_route", params={"id": first_delivery}).status_code == 404
    assert volunteer.get("/backend/request_route", params={"id": first_delivery}).json() == [
        {"position": "789 Yonge St, Toronto", "label": "Donation pickup"},
        {"position": shelter["location"], "label": shelter["shelterName"]},
    ]
    assert volunteer.get("/backend/volunteer_request", params={"id": second_delivery}).json()["status"] == "upcoming"
    assert volunteer.post("/backend/complete_delivery", json={"id": second_delivery}).status_code == 409
    completed = volunteer.post("/backend/complete_delivery", json={"id": first_delivery})
    assert completed.status_code == 200, completed.text
    assert completed.json()["current"]["id"] == second_delivery
    assert completed.json()["completed"][0]["id"] == first_delivery
    assert volunteer.post("/backend/complete_delivery", json={"id": first_delivery}).json() == completed.json()
    assert coordinator.get("/backend/ongoing_requests").json()["requests"] == [{"id": second, "itemCount": "8", "deliveryStatus": None}]
    assert volunteer.get("/backend/volunteer_request", params={"id": first_delivery}).json()["status"] == "completed"


@pytest.mark.parametrize("previously_completed", [False, True])
def test_collection_queue_advances_after_volunteer_completion(clients, previously_completed):
    shelter, volunteer, collection, store = clients
    assert seed_demo(store)
    for client, email in (
        (shelter, "shelter@example.com"),
        (volunteer, "volunteer@example.com"),
        (collection, "collection@example.com"),
    ):
        assert client.post("/backend/signin", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200

    directory = shelter.get("/backend/collection_stores").json()
    collection_id = directory[0]["collectionId"]
    assert directory == [{
        "collectionId": collection_id, "storeName": "Winter Donation Centre", "location": "789 Yonge St, Toronto, ON",
    }]
    assert volunteer.get("/backend/collection_stores").status_code == 403
    assert shelter.get("/backend/collection_deliveries").status_code == 403

    def inventory(supply):
        return next(item for item in collection.get("/backend/inventory").json()["items"] if item["supply"] == supply)

    assert inventory("Blankets") == {"supply": "Blankets", "quantity": 25, "reserved": 5, "available": 20}

    def add(quantity):
        response = shelter.post("/backend/add_request", json={
            "collectionId": collection_id,
            "items": [{"supply": "Gloves", "quantity": quantity}, {"supply": "Blankets", "quantity": 1}],
        })
        assert response.status_code == 201, response.text
        return response.json()["id"]

    second, removed = add(3), add(1)
    first = shelter.get("/backend/saved_requests").json()[0]["id"]
    queue = collection.get("/backend/collection_deliveries").json()
    assert queue["origin"] == {"name": "Winter Donation Centre", "location": "789 Yonge St, Toronto, ON"}
    assert queue["current"]["id"] == first
    assert queue["current"]["shelter"] == {"name": "Downtown Demo Shelter", "location": "100 Queen St W, Toronto, ON"}
    assert [item["id"] for item in queue["upcoming"]] == [second, removed]
    assert queue["upcoming"][0]["items"] == [
        {"supply": "Gloves", "quantity": 3}, {"supply": "Blankets", "quantity": 1},
    ]
    assert inventory("Gloves") == {"supply": "Gloves", "quantity": 48, "reserved": 4, "available": 44}
    assert inventory("Blankets") == {"supply": "Blankets", "quantity": 25, "reserved": 7, "available": 18}

    overbooked = shelter.post("/backend/add_request", json={
        "collectionId": collection_id, "items": [{"supply": "Gloves", "quantity": 45}],
    })
    assert overbooked.status_code == 409, overbooked.text
    assert [item["id"] for item in shelter.get("/backend/saved_requests").json()] == [first, second, removed]
    assert collection.put("/backend/inventory", json={"supply": "Gloves", "quantity": 3}).status_code == 409
    assert collection.delete("/backend/inventory", params={"supply": "Gloves"}).status_code == 409
    assert shelter.delete("/backend/remove_request", params={"id": removed}).status_code == 200
    assert store.get("COLLECTION#" + collection_id, "REQUEST#" + removed) is None
    assert inventory("Gloves") == {"supply": "Gloves", "quantity": 48, "reserved": 3, "available": 45}
    assert inventory("Blankets") == {"supply": "Blankets", "quantity": 25, "reserved": 6, "available": 19}

    assert shelter.post("/backend/complete_shelter_delivery", json={"id": second}).status_code == 409
    assert collection.post("/backend/complete_shelter_delivery", json={"id": first}).status_code == 403
    delivery_id = volunteer.get("/backend/volunteer_requests").json()["current"]["id"]
    if previously_completed:
        store.update(account_key("volunteer@example.com"), "DELIVERY#" + delivery_id, {"status": "completed"})
        assert collection.get("/backend/collection_deliveries").json()["current"]["id"] == first

    volunteer_completed = volunteer.post("/backend/complete_delivery", json={"id": delivery_id})
    assert volunteer_completed.status_code == 200, volunteer_completed.text
    assert volunteer_completed.json()["completed"][0]["id"] == delivery_id
    assert collection.get("/backend/collection_deliveries").json()["current"]["id"] == second
    assert shelter.get("/backend/saved_requests").json()[0]["status"] == "completed"
    assert volunteer.post("/backend/complete_delivery", json={"id": delivery_id}).json() == volunteer_completed.json()

    completed = shelter.post("/backend/complete_shelter_delivery", json={"id": first})
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert shelter.post("/backend/complete_shelter_delivery", json={"id": first}).json() == completed.json()
    assert store.get("COLLECTION#" + collection_id, "REQUEST#" + first) is None
    assert inventory("Blankets") == {"supply": "Blankets", "quantity": 20, "reserved": 1, "available": 19}
    queue = collection.get("/backend/collection_deliveries").json()
    assert queue["current"]["id"] == second
    assert queue["upcoming"] == []
    assert shelter.get("/backend/ongoing_requests").json()["requests"] == [
        {"id": second, "itemCount": "4", "deliveryStatus": "ongoing"},
    ]
    assert shelter.post("/backend/complete_shelter_delivery", json={"id": second}).status_code == 200
    assert collection.get("/backend/collection_deliveries").json()["current"] is None
    assert inventory("Gloves") == {"supply": "Gloves", "quantity": 45, "reserved": 0, "available": 45}
    assert inventory("Blankets") == {"supply": "Blankets", "quantity": 19, "reserved": 0, "available": 19}


def test_pending_shelter_request_stays_out_of_delivery_queue(clients):
    shelter, _, collection, store = clients
    assert seed_demo(store)
    for client, email in ((shelter, "shelter@example.com"), (collection, "collection@example.com")):
        assert client.post("/backend/signin", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200

    collection_id = collection.get("/backend/collection_store").json()["collectionId"]
    queue_before = collection.get("/backend/collection_deliveries").json()
    inventory_before = collection.get("/backend/inventory").json()
    request_id = uuid4().hex
    items = [{"supply": "Blankets", "quantity": 100}]
    assert store.create({
        "pk": account_key("shelter@example.com"), "sk": "REQUEST#" + request_id, "id": request_id,
        "items": items, "status": "pending", "collection_id": collection_id, "created": time_ns(),
    })

    saved = shelter.get("/backend/saved_requests").json()
    assert {"id": request_id, "items": items, "status": "pending"} in saved
    ongoing = shelter.get("/backend/ongoing_requests").json()["requests"]
    assert all(item["id"] != request_id for item in ongoing)
    assert shelter.post("/backend/complete_shelter_delivery", json={"id": request_id}).status_code == 409
    assert collection.get("/backend/collection_deliveries").json() == queue_before
    assert collection.get("/backend/inventory").json() == inventory_before
    assert shelter.delete("/backend/remove_request", params={"id": request_id}).status_code == 200
    assert all(item["id"] != request_id for item in shelter.get("/backend/saved_requests").json())


def test_allowed_origin_and_validation(clients):
    _, _, guest, _ = clients
    allowed = guest.options("/backend/signup", headers={
        "Origin": ORIGIN, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type",
    })
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == ORIGIN
    assert allowed.headers["access-control-allow-credentials"] == "true"
    denied = guest.post("/backend/signin", headers={"Origin": "https://untrusted.example"}, json={})
    assert denied.status_code == 403
    assert "access-control-allow-origin" not in denied.headers
    invalid = guest.post("/backend/signup", json={
        "email": "bad@example.com", "password": "", "role": "volunteer", "phone": "555",
    })
    assert invalid.status_code == 422
    assert invalid.json() == {"error": "Check the submitted value for password."}

def test_short_and_long_passwords_are_accepted(clients):
    _, _, guest, _ = clients
    for email, password in (("short@example.com", "x"), ("long@example.com", "p" * 300)):
        created = guest.post("/backend/signup", json={
            "email": email, "password": password, "role": "volunteer", "phone": "555",
        })
        assert created.status_code == 201, created.text
        assert guest.post("/backend/logout").status_code == 200
        signed_in = guest.post("/backend/signin", json={"email": email, "password": password})
        assert signed_in.status_code == 200, signed_in.text

def test_collection_ownership_and_inventory(clients):
    coordinator, volunteer, other, store = clients
    profile = {"storeName": "West Collection Store", "coordinatorName": "Alex", "location": "123 Main St"}
    payload = {
        "email": "west@example.com", "password": PASSWORD, "role": "collection-coordinator", "phone": "555-0100",
    }
    assert coordinator.post("/backend/signup", json=payload).status_code == 422
    assert coordinator.post("/backend/signup", json={**payload, "collectionStore": profile}).status_code == 201
    assert other.post("/backend/signup", json={
        **payload, "email": "east@example.com", "collectionStore": {**profile, "storeName": "East Collection Store"},
    }).status_code == 201
    signup(volunteer, "volunteer@example.com", "volunteer")
    assert volunteer.get("/backend/inventory").status_code == 403
    assert coordinator.get("/backend/shelter_profile").status_code == 403

    details = coordinator.get("/backend/collection_store").json()
    collection_id = details["collectionId"]
    assert len(collection_id) == 32
    assert other.get("/backend/collection_store").json()["collectionId"] != collection_id
    assert coordinator.put("/backend/collection_store", json={
        **profile, "phone": "555-0101", "location": "456 Main St",
    }).json()["collectionId"] == collection_id
    assert coordinator.get("/backend/collection_store").json()["location"] == "456 Main St"
    assert coordinator.put("/backend/inventory", json={
        "supply": "Blankets", "quantity": 15, "collection_id": "another-store",
    }).status_code == 422

    assert coordinator.put("/backend/inventory", json={"supply": "Blankets", "quantity": 15}).status_code == 200
    assert coordinator.put("/backend/inventory", json={"supply": "Gloves", "quantity": 0}).status_code == 200
    assert coordinator.put("/backend/inventory", json={"supply": "Gloves", "quantity": -1}).status_code == 422
    assert other.get("/backend/inventory").json()["items"] == []
    stock = store.client.get_item(
        TableName=store.inventory_table,
        Key={"collection_id": {"S": collection_id}, "supply": {"S": "Blankets"}},
    )["Item"]
    assert stock["quantity"] == {"N": "15"}
    assert coordinator.delete("/backend/inventory", params={"supply": "Gloves"}).status_code == 200
    assert coordinator.get("/backend/inventory").json()["items"] == [{"supply": "Blankets", "quantity": 15, "reserved": 0, "available": 15}]


def test_seed_demo_is_repeatable_without_overwriting_inventory(clients):
    *accounts, store = clients
    assert seed_demo(store)
    for client, (email, role) in zip(accounts, DEMO_ROLES.items()):
        result = client.post("/backend/signin", json={"email": email, "password": DEMO_PASSWORD})
        assert result.json()["role"] == role
    volunteer, shelter, collection = accounts
    assert volunteer.get("/backend/volunteer_requests").json()["current"]["source"] == "Winter Donation Centre"
    assert shelter.get("/backend/saved_requests").json()[0]["status"] == "assigned"
    assert len(collection.get("/backend/inventory").json()["items"]) == 3
    assert collection.put("/backend/inventory", json={"supply": "Blankets", "quantity": 99}).status_code == 200
    assert not seed_demo(store)
    assert {"supply": "Blankets", "quantity": 99, "reserved": 5, "available": 94} in collection.get("/backend/inventory").json()["items"]

def test_demo_account_cannot_sign_in_outside_local_development(clients):
    *_, store = clients
    assert seed_demo(store)
    origin = "https://winter-hacks.example.com"
    app = create_app(Settings("us-east-1", store.table, None, (origin,)))
    app.dependency_overrides[get_store] = lambda: store
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as client:
        response = client.post("/backend/signin", json={
            "email": "collection@example.com", "password": DEMO_PASSWORD,
        })
        assert response.status_code == 401

def test_cloud_demo_reset_replaces_records_and_only_allows_loopback(clients):
    _, _, existing, store = clients
    signup(existing, "existing@example.com", "volunteer")
    assert seed_demo(store)

    before = scan_tables(store)
    expected = replacement_records(store)
    replace_records(store, before, expected)
    assert scan_tables(store) == expected
    assert store.get(account_key("existing@example.com"), "PROFILE") is None

    cloud = create_app(Settings("us-east-1", store.table, None, (ORIGIN,), cloud_demo_enabled=True))
    cloud.dependency_overrides[get_store] = lambda: store

    with TestClient(cloud, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=("127.0.0.1", 50001)) as client:
        for email, role in DEMO_ROLES.items():
            login = client.post("/backend/signin", json={"email": email, "password": CLOUD_DEMO_PASSWORD})
            assert login.json()["role"] == role
            assert client.get("/backend/session").json()["role"] == role
    with TestClient(cloud, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=("192.0.2.5", 50002)) as client:
        denied = client.post("/backend/signin", json={"email": "volunteer@example.com", "password": CLOUD_DEMO_PASSWORD})
        assert denied.status_code == 401
