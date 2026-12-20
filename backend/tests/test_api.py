from decimal import Decimal
from time import time_ns
from uuid import uuid4
from hashlib import sha256
from unittest.mock import Mock

import boto3
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from fastapi.testclient import TestClient
from moto import mock_aws
import pytest

from backend.config import Settings
from backend.main import create_app
from backend.matching import assign_request, match_request
from backend.models import RoutePoint
from backend.request_queue import OUTBOX, RETRY_COOLDOWN_NS, RequestJob, publish_requests
from backend.road_distance import NoRoadRoute, RoadDistances
from backend.worker import process_message
from route_planner.dispatch import Estimate
from database.collections import collection_item, collection_queue
from database.deliveries import delivery_key, get_delivery
from database.migrate_deliveries import migrate_deliveries
from route_planner.saved_routes import pack_plan
from database.demo import DEMO_PASSWORD, DEMO_ROLES, seed_demo
from database.reset_cloud_demo import (
    CLOUD_DEMO_PASSWORD, CLOUD_DEMO_ROLES, replace_records, replacement_records, scan_tables,
)
from database.setup import create_tables
from database.store import Store, account_key, encode, get_store

ORIGIN = "http://localhost:5173"
PASSWORD = "test-only-strong-password"
QUEUE_NAME = "shelter-requests-test"


@pytest.fixture
def clients(monkeypatch):
    async def manual_publisher(_store, _sqs, _queue_url, stop):
        await stop.wait()

    monkeypatch.setattr("backend.main.run_publisher", manual_publisher)
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        sqs = boto3.client("sqs", region_name="us-east-1")
        queue_url = sqs.create_queue(QueueName=QUEUE_NAME)["QueueUrl"]
        settings = Settings("us-east-1", "winter-hacks-test", "http://localhost:8000", (ORIGIN,), sqs_queue_url=queue_url)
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
    from itertools import count

    timestamps = count(time_ns())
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
        request_id = uuid4().hex
        assert store.create({
            "pk": account_key("shelter@example.com"), "sk": "REQUEST#" + request_id, "id": request_id,
            "items": [{"supply": "Blankets", "quantity": quantity}], "status": "open", "created": next(timestamps),
        })
        return request_id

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
            "created": next(timestamps),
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
    collection_id = collection.get("/backend/collection_store").json()["collectionId"]
    assert [(site["storeName"], site["location"]) for site in directory] == [
        ("Ahuja Museum for Arts", "26 Lee ROad (OC Ganguly Street), Kolkata"),
        ("Fairlawn Hotel", "14 Sudder Street, Kolkata"),
    ]
    assert directory[1]["collectionId"] == collection_id
    assert volunteer.get("/backend/collection_stores").status_code == 403
    assert shelter.get("/backend/collection_deliveries").status_code == 403

    def inventory(supply):
        return next(item for item in collection.get("/backend/inventory").json()["items"] if item["supply"] == supply)

    assert inventory("Blankets") == {"supply": "Blankets", "quantity": 25, "reserved": 5, "available": 20}

    def add(quantity):
        response = shelter.post("/backend/add_request", json={
            "items": [{"supply": "Gloves", "quantity": quantity}, {"supply": "Blankets", "quantity": 1}],
        })
        assert response.status_code == 202, response.text
        request_id = response.json()["id"]
        match_request(
            store, RequestJob(requestId=request_id, shelterKey=account_key("shelter@example.com")),
            lambda points: 3100 if points[0].position == "14 Sudder Street, Kolkata" else 3200,
        )
        return request_id

    second = add(3)
    first = shelter.get("/backend/saved_requests").json()[0]["id"]
    queue = collection.get("/backend/collection_deliveries").json()
    assert queue["origin"] == {"name": "Fairlawn Hotel", "location": "14 Sudder Street, Kolkata"}
    assert queue["current"]["id"] == first
    assert queue["current"]["shelter"] == {"name": "Dhakuria Public Library", "location": "1 Sarat Ghosh Garden Road, Kolkata"}
    assert [item["id"] for item in queue["upcoming"]] == [second]
    assert [item["id"] for item in volunteer.get("/backend/volunteer_requests").json()["upcoming"]] == [second]
    assert volunteer.get("/backend/volunteer_request", params={"id": second}).json()["status"] == "upcoming"
    assert queue["upcoming"][0]["items"] == [
        {"supply": "Gloves", "quantity": 3}, {"supply": "Blankets", "quantity": 1},
    ]
    assert inventory("Gloves") == {"supply": "Gloves", "quantity": 48, "reserved": 3, "available": 45}
    assert inventory("Blankets") == {"supply": "Blankets", "quantity": 25, "reserved": 6, "available": 19}

    overbooked = shelter.post("/backend/add_request", json={
        "items": [{"supply": "Gloves", "quantity": 46}],
    })
    assert overbooked.status_code == 202, overbooked.text
    unmatched_id = overbooked.json()["id"]
    match_request(store, RequestJob(requestId=unmatched_id, shelterKey=account_key("shelter@example.com")), lambda _: 3100)
    unmatched = shelter.get("/backend/saved_requests").json()[-1]
    assert unmatched.pop("retryAt") == overbooked.json()["retryAt"]
    assert unmatched == {
        "id": unmatched_id, "status": "pending", "pendingReason": "insufficient_stock",
        "items": [{"supply": "Gloves", "quantity": 46}],
    }
    assert collection.put("/backend/inventory", json={"supply": "Gloves", "quantity": 2}).status_code == 409
    assert collection.delete("/backend/inventory", params={"supply": "Gloves"}).status_code == 409
    assert shelter.delete("/backend/remove_request", params={"id": second}).status_code == 409

    delivery_id = volunteer.get("/backend/volunteer_requests").json()["current"]["id"]
    assert shelter.post("/backend/complete_shelter_delivery", json={"id": first}).status_code == 404
    assert shelter.post("/backend/complete_delivery", json={"id": delivery_id}).status_code == 403
    assert collection.post("/backend/complete_delivery", json={"id": delivery_id}).status_code == 403
    assert volunteer.post("/backend/complete_delivery", json={"id": second}).status_code == 409
    if previously_completed:
        store.client.update_item(
            TableName=store.deliveries_table, Key=delivery_key(first),
            UpdateExpression="SET #status = :completed", ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues=encode({":completed": "completed"}),
        )
        assert collection.get("/backend/collection_deliveries").json()["current"]["id"] == first

    volunteer_completed = volunteer.post("/backend/complete_delivery", json={"id": delivery_id})
    assert volunteer_completed.status_code == 200, volunteer_completed.text
    assert volunteer_completed.json()["completed"][0]["id"] == delivery_id
    assert volunteer_completed.json()["current"]["id"] == second
    assert collection.get("/backend/collection_deliveries").json()["current"]["id"] == second
    assert shelter.get("/backend/saved_requests").json()[0]["status"] == "completed"
    assert volunteer.post("/backend/complete_delivery", json={"id": delivery_id}).json() == volunteer_completed.json()

    assert store.get("COLLECTION#" + collection_id, "REQUEST#" + first) is None
    assert inventory("Blankets") == {"supply": "Blankets", "quantity": 20, "reserved": 1, "available": 19}
    queue = collection.get("/backend/collection_deliveries").json()
    assert queue["current"]["id"] == second
    assert queue["upcoming"] == []
    assert shelter.get("/backend/ongoing_requests").json()["requests"] == [
        {"id": second, "itemCount": "4", "deliveryStatus": "ongoing", "collectionStore": "Fairlawn Hotel"},
    ]
    completed = volunteer.post("/backend/complete_delivery", json={"id": second})
    assert completed.status_code == 200, completed.text
    assert completed.json()["current"] is None
    assert not shelter.get("/backend/ongoing_requests").json()["requests"]
    assert next(item for item in shelter.get("/backend/saved_requests").json() if item["id"] == second)["status"] == "completed"
    assert collection.get("/backend/collection_deliveries").json()["current"] is None
    assert volunteer.get("/backend/volunteer_requests").json()["current"] is None
    assert volunteer.get("/backend/volunteer_request", params={"id": second}).json()["status"] == "completed"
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
    pending = next(item for item in saved if item["id"] == request_id)
    assert isinstance(pending.pop("retryAt"), int)
    assert pending == {"id": request_id, "items": items, "status": "pending"}
    ongoing = shelter.get("/backend/ongoing_requests").json()["requests"]
    assert all(item["id"] != request_id for item in ongoing)
    assert collection.get("/backend/collection_deliveries").json() == queue_before
    assert collection.get("/backend/inventory").json() == inventory_before
    assert shelter.delete("/backend/remove_request", params={"id": request_id}).status_code == 200
    assert all(item["id"] != request_id for item in shelter.get("/backend/saved_requests").json())


def test_sqs_matching_uses_combined_score_and_rechecks_stock_before_reserving(clients, monkeypatch):
    shelter, volunteer, other, store = clients
    signup(shelter, "shelter@example.com", "shelter-coordinator")
    signup(volunteer, "volunteer@example.com", "volunteer")
    signup(other, "other@example.com", "volunteer")
    old_id = uuid4().hex
    assert store.create({
        "pk": account_key("other@example.com"), "sk": "DELIVERY#" + old_id,
        "status": "pending", "created": time_ns(),
    })
    assert shelter.put("/backend/shelter_profile", json={
        "shelterName": "Example Shelter", "location": "Shelter address", "phone": "555", "description": "",
    }).status_code == 200

    collection_ids = {}
    for name in ("Nearest", "Next nearest", "Farthest", "Partial stock"):
        collection = collection_item("store@example.com", {
            "storeName": name, "coordinatorName": "Example Coordinator", "location": name,
        })
        collection_id = collection["collection_id"]
        collection_ids[name] = collection_id
        store.client.put_item(TableName=store.collections_table, Item=encode(collection))
        stock = [("Blankets", 4), ("Gloves", 4)] if name != "Partial stock" else [("Gloves", 99)]
        for supply, quantity in stock:
            store.client.put_item(TableName=store.inventory_table, Item=encode({
                "collection_id": collection_id, "supply": supply, "quantity": quantity,
            }))

    request = shelter.post("/backend/add_request", json={"items": [
        {"supply": "Blankets", "quantity": 2}, {"supply": "Gloves", "quantity": 2},
    ]})
    assert request.status_code == 202, request.text
    request_id = request.json()["id"]
    assert request.json()["pendingReason"] == "queued"
    assert not shelter.get("/backend/ongoing_requests").json()["requests"]

    sqs = boto3.client("sqs", region_name="us-east-1")
    sqs_url = sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]
    failure = ClientError({"Error": {"Code": "ServiceUnavailable", "Message": "Retry"}}, "SendMessage")
    publish_requests(store, Mock(send_message=Mock(side_effect=failure)), sqs_url)
    assert store.get(OUTBOX, "REQUEST#" + request_id)
    publish_requests(store, sqs, sqs_url)
    assert not store.get(OUTBOX, "REQUEST#" + request_id)
    message = sqs.receive_message(QueueUrl=sqs_url)["Messages"][0]
    job = RequestJob.model_validate_json(message["Body"])

    measured = []
    def measure(points):
        assert points[-1].position == "Shelter address"
        source = points[0].position
        measured.append(source)
        return {
            "Nearest": Estimate(1200, 4.8, "simulated_aqi"),
            "Next nearest": Estimate(1900, 3.2, "simulated_aqi"),
            "Farthest": Estimate(2500, 2.5, "simulated_aqi"),
        }[source]

    attempts = []
    def consume_stock_then_reserve(storage, item, candidate, assigned_volunteer):
        name = candidate.facility["storeName"]
        attempts.append(name)
        if name == "Farthest":
            storage.client.put_item(TableName=storage.inventory_table, Item=encode({
                "collection_id": collection_ids[name], "supply": "Blankets", "quantity": 0,
            }))
        return assign_request(storage, item, candidate, assigned_volunteer)

    monkeypatch.setattr("backend.matching.assign_request", consume_stock_then_reserve)
    process_message(store, sqs, sqs_url, message, measure)
    assert set(measured) == {"Nearest", "Next nearest", "Farthest"}
    assert attempts == ["Farthest", "Next nearest"]
    assert not collection_queue(store, collection_ids["Farthest"])
    assert not collection_queue(store, collection_ids["Nearest"])
    queue = collection_queue(store, collection_ids["Next nearest"])
    assert [row["id"] for row in queue] == [request_id]
    assert queue[0]["road_distance_meters"] == 1900
    current = volunteer.get("/backend/volunteer_requests").json()["current"]
    assert (current["id"], current["source"], current["distance"]) == (request_id, "Next nearest", 1.9)
    assert volunteer.get("/backend/request_route", params={"id": request_id}).json() == [
        {"position": "Next nearest", "label": "Next nearest"},
        {"position": "Shelter address", "label": "Example Shelter"},
    ]
    assert other.get("/backend/volunteer_request", params={"id": request_id}).status_code == 404
    active = shelter.get("/backend/ongoing_requests").json()["requests"]
    assert active == [{
        "id": request_id, "itemCount": "4", "deliveryStatus": "ongoing", "collectionStore": "Next nearest",
    }]

    sqs.send_message(QueueUrl=sqs_url, MessageBody=job.model_dump_json())
    duplicate = sqs.receive_message(QueueUrl=sqs_url)["Messages"][0]
    process_message(store, sqs, sqs_url, duplicate, measure)
    assert sqs.get_queue_attributes(QueueUrl=sqs_url, AttributeNames=[
        "ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible",
    ])["Attributes"] == {"ApproximateNumberOfMessages": "0", "ApproximateNumberOfMessagesNotVisible": "0"}
    assert [row["id"] for row in collection_queue(store, collection_ids["Next nearest"])] == [request_id]
    assert [row["request_id"] for row in store.query(account_key("volunteer@example.com"), "DELIVERY#")] == [request_id]
    assert attempts == ["Farthest", "Next nearest"]


def test_concurrent_matching_balances_volunteers_across_collection_stores(clients, monkeypatch):
    shelter, volunteer, _, store = clients
    shelter_email = "shelter@example.com"
    volunteers = ("volunteer-a@example.com", "volunteer-b@example.com", "volunteer-c@example.com")
    signup(shelter, shelter_email, "shelter-coordinator")
    for email in volunteers:
        signup(volunteer, email, "volunteer")
        assert volunteer.post("/backend/logout").status_code == 200
    assert shelter.put("/backend/shelter_profile", json={
        "shelterName": "Example Shelter", "location": "Shelter address", "phone": "555", "description": "",
    }).status_code == 200

    collections = {}
    for name in ("East", "West"):
        collection = collection_item("store@example.com", {
            "storeName": name, "coordinatorName": "Example Coordinator", "location": name,
        })
        collection_id = collection["collection_id"]
        collections[name] = collection_id
        store.client.put_item(TableName=store.collections_table, Item=encode(collection))
        store.client.put_item(TableName=store.inventory_table, Item=encode({
            "collection_id": collection_id, "supply": "Blankets", "quantity": 10,
        }))

    jobs = []
    for _ in range(7):
        response = shelter.post("/backend/add_request", json={"items": [{"supply": "Blankets", "quantity": 1}]})
        assert response.status_code == 202, response.text
        jobs.append(RequestJob(requestId=response.json()["id"], shelterKey=account_key(shelter_email)))

    def prefer_east(points):
        return 1000 if points[0].position == "East" else 2000

    def prefer_west(points):
        return 1000 if points[0].position == "West" else 2000

    east_attempts = []

    def interleave_workers(storage, item, candidate, chosen):
        if item["id"] == jobs[0].requestId and not east_attempts:
            east_attempts.append(chosen.key)
            match_request(store, jobs[1], prefer_west)
            assert not assign_request(storage, item, candidate, chosen)
            return False
        if item["id"] == jobs[0].requestId:
            east_attempts.append(chosen.key)
        return assign_request(storage, item, candidate, chosen)

    monkeypatch.setattr("backend.matching.assign_request", interleave_workers)
    match_request(store, jobs[0], prefer_east)
    for job in jobs[2:]:
        match_request(store, job, prefer_east)
    match_request(store, jobs[1], prefer_west)

    assert east_attempts == [account_key(volunteers[0]), account_key(volunteers[1])]
    assert get_delivery(store, jobs[0].requestId)["collection_id"] == collections["East"]
    assert get_delivery(store, jobs[1].requestId)["collection_id"] == collections["West"]
    assert [
        len(list(store.query(account_key(email), "DELIVERY#"))) for email in volunteers
    ] == [3, 2, 2]

    assert volunteer.post("/backend/signin", json={"email": volunteers[0], "password": PASSWORD}).status_code == 200
    active = volunteer.get("/backend/volunteer_requests").json()
    revision = store.get("VOLUNTEERS#STANDARD", "WORKLOAD")["revision"]
    assert volunteer.post("/backend/complete_delivery", json={"id": active["current"]["id"]}).status_code == 200
    new_revision = store.get("VOLUNTEERS#STANDARD", "WORKLOAD")["revision"]
    assert new_revision != revision
    assert volunteer.post("/backend/complete_delivery", json={"id": active["current"]["id"]}).status_code == 200
    assert store.get("VOLUNTEERS#STANDARD", "WORKLOAD")["revision"] == new_revision


def test_matching_waits_for_a_volunteer_in_the_shelter_account_cohort(clients):
    shelter, _, _, store = clients
    assert seed_demo(store)
    signup(shelter, "regular-shelter@example.com", "shelter-coordinator")
    assert shelter.put("/backend/shelter_profile", json={
        "shelterName": "Regular Shelter", "location": "Shelter address", "phone": "555", "description": "",
    }).status_code == 200
    response = shelter.post("/backend/add_request", json={"items": [{"supply": "Blankets", "quantity": 1}]})
    assert response.status_code == 202
    request_id = response.json()["id"]
    job = RequestJob(requestId=request_id, shelterKey=account_key("regular-shelter@example.com"))

    match_request(store, job, lambda _: 1800)

    requests = shelter.get("/backend/saved_requests").json()
    assert requests[0]["pendingReason"] == "no_volunteer"
    assert shelter.get("/backend/ongoing_requests").json()["requests"] == []
    assert len(list(store.query(account_key("volunteer@example.com"), "DELIVERY#"))) == 1


def test_pending_request_retry_rechecks_inventory_after_three_minutes(clients, monkeypatch):
    shelter, other, collection, store = clients
    assert seed_demo(store)
    for client, email in ((shelter, "shelter@example.com"), (collection, "collection@example.com")):
        assert client.post("/backend/signin", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200
    signup(other, "other@example.com", "shelter-coordinator")

    started = time_ns()
    clock = started
    monkeypatch.setattr("backend.dashboard.time_ns", lambda: clock)
    original = shelter.post("/backend/add_request", json={"items": [{"supply": "Gloves", "quantity": 50}]})
    assert original.status_code == 202, original.text
    body = {"id": original.json()["id"]}
    request_id = body["id"]
    owner = account_key("shelter@example.com")
    first_job = RequestJob(requestId=request_id, shelterKey=owner)
    distance = Mock(return_value=3100)
    match_request(store, first_job, distance)
    assert shelter.get("/backend/saved_requests").json()[-1]["pendingReason"] == "insufficient_stock"
    assert other.post("/backend/retry_request", json=body).status_code == 404
    immediately = shelter.post("/backend/retry_request", json=body)
    assert immediately.status_code == 429
    assert immediately.headers["retry-after"] == "180"

    assert collection.put("/backend/inventory", json={"supply": "Gloves", "quantity": 55}).status_code == 200
    clock = started + RETRY_COOLDOWN_NS - 1_000_000_000
    almost = shelter.post("/backend/retry_request", json=body)
    assert almost.status_code == 429 and almost.headers["retry-after"] == "1"

    clock = started + RETRY_COOLDOWN_NS
    accepted = shelter.post("/backend/retry_request", json=body)
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["id"] == request_id
    assert accepted.json()["pendingReason"] == "queued"
    assert accepted.json()["retryAt"] - original.json()["retryAt"] == 180_000
    assert shelter.post("/backend/retry_request", json=body).status_code == 429
    assert [item["sk"] for item in store.query(OUTBOX, "REQUEST#")] == [first_job.request_key + "#1"]
    assert len(shelter.get("/backend/saved_requests").json()) == 2

    match_request(store, first_job, distance)
    distance.assert_not_called()
    assert store.get(owner, first_job.request_key)["match_state"] == "queued"

    sqs = boto3.client("sqs", region_name="us-east-1")
    url = sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]
    publish_requests(store, sqs, url)
    message = sqs.receive_message(QueueUrl=url)["Messages"][0]
    assert RequestJob.model_validate_json(message["Body"]).attempt == 1
    process_message(store, sqs, url, message, distance)
    assert not list(store.query(OUTBOX, "REQUEST#"))
    assert collection.get("/backend/collection_deliveries").json()["upcoming"][0]["id"] == request_id
    assert shelter.post("/backend/retry_request", json=body).status_code == 409


def test_road_distance_uses_ordered_waypoints():
    with mock_aws():
        distance = RoadDistances("us-east-1")
        with Stubber(distance.routes) as routes:
            routes.add_response("calculate_routes", {
                "LegGeometryFormat": "FlexiblePolyline", "Notices": [], "PricingBucket": "Core",
                "Routes": [{
                    "Legs": [], "MajorRoadLabels": [], "Summary": {"Distance": 6300},
                }],
            }, {
                "Origin": [-79.4, 43.7], "Destination": [-79.5, 43.6], "TravelMode": "Car",
                "OptimizeRoutingFor": "ShortestRoute", "LegAdditionalFeatures": ["Summary"],
                "Waypoints": [{"Position": [-79.45, 43.75], "PassThrough": True}],
            })
            assert distance.measure([
                RoutePoint(position="43.7, -79.4", label="Pickup"),
                RoutePoint(position="43.75, -79.45", label="Checkpoint"),
                RoutePoint(position="43.6, -79.5", label="Shelter"),
            ]) == 6300
            routes.assert_no_pending_responses()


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
    delivery = volunteer.get("/backend/volunteer_requests").json()["current"]
    assert delivery["source"] == "Fairlawn Hotel"
    assert delivery["pickupAddress"] == "14 Sudder Street, Kolkata"
    assert delivery["distance"] == 12.0
    assert delivery["shelter"]["name"] == "Dhakuria Public Library"
    plan = volunteer.get("/backend/route_plan", params={"id": delivery["id"]})
    assert plan.status_code == 200
    assert plan.json()["route"]["lines"][0]
    assert store.get(account_key("shelter2@example.com"), "PROFILE")["location"] == "2 Duff Street, Kolkata"
    assert store.get(account_key("shelter3@example.com"), "PROFILE")["location"] == "82/7a Ballygunge Place, Kolkata"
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

def test_cloud_demo_reset_replaces_records_and_only_allows_loopback(clients, monkeypatch):
    import time
    from collections import Counter

    now = time.time()
    monkeypatch.setattr("database.reset_cloud_demo.latest_cpcb_aqi", lambda: {
        "cpcb_aqi": [(22.55, 88.35, 88, now - 60)], "cpcb_subindex": [],
    })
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
        assert Counter(CLOUD_DEMO_ROLES.values()) == {
            "volunteer": 3, "shelter-coordinator": 3, "collection-coordinator": 3,
        }
        for email, role in CLOUD_DEMO_ROLES.items():
            login = client.post("/backend/signin", json={"email": email, "password": CLOUD_DEMO_PASSWORD})
            assert login.json()["role"] == role
            assert client.get("/backend/session").json()["role"] == role
            if role == "shelter-coordinator":
                requests = client.get("/backend/saved_requests").json()
                assert Counter(item["status"] for item in requests) == {"assigned": 2, "pending": 1}
                active = client.get("/backend/ongoing_requests").json()["requests"]
                assert {item["deliveryStatus"] for item in active} == {"ongoing", "upcoming"}
                ids = [item["id"] for item in active]
            else:
                endpoint = "/backend/volunteer_requests" if role == "volunteer" else "/backend/collection_deliveries"
                deliveries = client.get(endpoint).json()
                assert deliveries["current"]
                assert len(deliveries["upcoming"]) == 1
                ids = [deliveries["current"]["id"], deliveries["upcoming"][0]["id"]]
            for id in ids:
                response = client.get("/backend/route_plan", params={"id": id})
                assert response.status_code == 200, response.text
                assert response.json()["mode"] == "cpcb_aqi"
                assert response.json()["route"]["lines"][0]
        monitored = client.get("/backend/aqi_checkpoints").json()
        assert monitored["mode"] == "cpcb_aqi"
        assert monitored["checkpoints"][0]["estimate"] == 88
        assert monitored["checkpoints"][0]["latitude"] == 22.5584703
    with TestClient(cloud, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=("192.0.2.5", 50002)) as client:
        denied = client.post("/backend/signin", json={"email": "volunteer1@example.com", "password": CLOUD_DEMO_PASSWORD})
        assert denied.status_code == 401


def test_dispatch_plan_and_shared_readings(clients,monkeypatch):
    from route_planner.observations import publish,fetch
    from route_planner.dispatch import measurement
    from route_planner.airroute import roads
    from time import time
    shelter,volunteer,other,store=clients
    signup(shelter,"shelter@example.com","shelter-coordinator")
    signup(volunteer,"volunteer@example.com","volunteer")
    signup(other,"zzz@example.com","volunteer")
    assert shelter.put("/backend/shelter_profile",json={"shelterName":"Example Shelter","location":"2 Duff Street","phone":"555","description":""}).status_code==200
    for name,address,qty in [('A','14 Sudder Street',3),('B','26 Lee ROad (OC Ganguly Street)',3),('C','22.5881,88.3705',0)]:
        item=collection_item('store@example.com',dict(storeName=name,coordinatorName='Demo',location=address))
        store.client.put_item(TableName=store.collections_table,Item=encode(item))
        store.client.put_item(TableName=store.inventory_table,Item=encode(dict(collection_id=item['collection_id'],supply='Blankets',quantity=qty)))
    req=shelter.post('/backend/add_request',json={'items':[dict(supply='Blankets',quantity=1)]}).json()['id']
    publish(store,[(22.558,88.35,27,time()),(22.58,88.37,70,time())])
    assert len(fetch(store))==2
    monkeypatch.setenv("AIR_MODE","dynamo")
    monkeypatch.setattr("route_planner.observations.get_store",lambda:store)
    g=roads()
    monkeypatch.setattr(g,'started',0)
    monkeypatch.setattr(g,'snapshot',None)
    match_request(store,RequestJob(requestId=req,shelterKey=account_key("shelter@example.com")),measurement("us-east-1"))
    url='/backend/route_plan?id='+req
    assert get_delivery(store, req, include_route=True)["route_plan"]
    assert store.get("ROUTE#" + req, "PLAN") is None
    assert other.get(url).status_code == 404
    result = volunteer.get(url).json()

    publish(store, [(22.558, 88.35, 220, time()), (22.58, 88.37, 5, time())])
    monkeypatch.setattr("route_planner.delivery.best_path", Mock(side_effect=AssertionError("Recalculated a saved trip")))
    assert volunteer.get(url).json() == result
    assert result["assigned_mode"]==result["mode"]=="openaq_pm25_ug_m3"
    assert result["assigned_score"]==result["score"]
    assert result["checkpoints"][1]['at_m']==1000
    assert volunteer.get('/backend/volunteer_requests').json()['current']['source']=='A'
    assert volunteer.post('/backend/path',json={"source":"C01","destination":"S02"}).status_code==200


@pytest.mark.parametrize("cpcb", [False, True])
def test_hourly_snapshot_is_published_without_routes_and_shared(clients, monkeypatch, cpcb):
    import asyncio
    from threading import Lock
    from types import SimpleNamespace

    import numpy as np
    from route_planner import observations
    from route_planner.airroute import DISTANCE_ONLY, Roads

    *_, store = clients
    interval = observations.HOURLY_INTERVAL_SECONDS
    start = 10 * interval
    now = start + 7
    stop = asyncio.Event()
    delays = []
    requests = []

    def latest():
        requests.append(now)
        return {
            "cpcb_aqi": [(22.55, 88.35, len(requests) * 10, now - 60)],
            "cpcb_subindex": [],
        }

    def read_snapshot():
        if cpcb:
            return observations.fetch_cpcb_snapshot(store)
        return observations.fetch_demo_snapshot(store)

    async def advance_clock(wait, *, timeout):
        nonlocal now
        wait.close()
        delays.append(timeout)
        if len(delays) == 1:
            first = read_snapshot()
            assert first is not None and first[1] == start
            now += timeout
            raise TimeoutError
        stop.set()

    monkeypatch.setattr(observations, "latest_cpcb_aqi", latest)
    monkeypatch.setattr(observations, "time", SimpleNamespace(time=lambda: now))
    monkeypatch.setattr(observations, "asyncio", SimpleNamespace(
        to_thread=asyncio.to_thread, wait_for=advance_clock,
    ))
    asyncio.run(observations.run_air_publisher(store, stop, cpcb=cpcb))
    assert delays == [interval - 7, interval]

    snapshot = read_snapshot()
    assert snapshot is not None and snapshot[1] == start + interval
    if cpcb:
        observations.publish_cpcb(store, now)
        assert requests == [start + 7, start + interval]
        checkpoint_view = observations.checkpoint_snapshot(store)
        assert checkpoint_view["publishedAt"] == start + interval
        assert len(checkpoint_view["checkpoints"]) > 0
        assert all(checkpoint["estimate"] == 20 for checkpoint in checkpoint_view["checkpoints"])
    else:
        observations.publish_demo(store, start + 10)
    assert read_snapshot() == snapshot

    monkeypatch.setenv("AIR_MODE", "shared_cpcb" if cpcb else "shared_demo")
    monkeypatch.setattr(observations, "get_store", lambda: store)
    snapshots = []
    for _ in range(2):
        graph = Roads.__new__(Roads)
        graph.snapshot = None
        graph.update_lock = Lock()
        graph.mid = np.array([[500000, 2495000]])
        selected = graph.current()
        assert graph.current() is selected
        snapshots.append(selected)
    expected_mode = "cpcb_aqi" if cpcb else "simulated_aqi"
    assert snapshots[0][0] == snapshots[1][0] == expected_mode
    assert snapshots[0][3] == snapshots[1][3]
    assert snapshots[0][-1] == snapshots[1][-1] == start + interval
    now = snapshot[2]
    assert graph.current() == DISTANCE_ONLY


@pytest.mark.parametrize("air_mode", ["shared_demo", "shared_cpcb"])
def test_fastapi_starts_air_publisher_without_an_sqs_queue(clients, monkeypatch, air_mode):
    from threading import Event

    *_, store = clients
    started = Event()

    async def publisher(publisher_store, stop, *, cpcb):
        assert publisher_store is store
        assert cpcb == (air_mode == "shared_cpcb")
        started.set()
        await stop.wait()

    monkeypatch.setenv("AIR_MODE", air_mode)
    monkeypatch.setattr("backend.main.store_for", lambda _settings: store)
    monkeypatch.setattr("backend.main.run_air_publisher", publisher)
    settings = Settings("us-east-1", store.table, "http://localhost:8000", (ORIGIN,))
    with TestClient(create_app(settings)):
        assert started.wait(3)


def test_cpcb_snapshot_prefers_complete_station_aqi_then_falls_back(clients, monkeypatch):
    from threading import Lock
    from types import SimpleNamespace

    import numpy as np
    from route_planner import observations
    from route_planner.airroute import DISTANCE_ONLY, Roads

    *_, store = clients
    now = 30 * 3600
    monkeypatch.setattr(observations, "time", SimpleNamespace(time=lambda: now))
    monkeypatch.setattr(observations, "get_store", lambda: store)
    monkeypatch.setenv("AIR_MODE", "shared_cpcb")
    observations.put_hourly_snapshot(store, observations.CPCB_KEY, now, {
        "cpcb_aqi": [(22.55, 88.35, 70, now - 200)],
        "cpcb_subindex": [(22.55, 88.35, 90, now - 100)],
    })
    graph = Roads.__new__(Roads)
    graph.snapshot = None
    graph.update_lock = Lock()
    graph.mid = np.array([[500000, 2495000]])
    complete = graph.current()
    assert (complete[0], complete[3], complete[4]) == ("cpcb_aqi", [70], 100)
    now += observations.MAX_LATEST_AGE_SECONDS - 200
    partial = graph.current()
    assert (partial[0], partial[3], partial[4]) == ("cpcb_subindex", [90], 100)
    now += 100
    assert graph.current() == DISTANCE_ONLY


def test_saved_delivery_route_is_shared_by_each_authorized_role(clients, monkeypatch):
    from route_planner.airroute import best_path

    shelter, volunteer, collection, store = clients
    assert seed_demo(store)
    for client, email in (
        (shelter, "shelter@example.com"),
        (volunteer, "volunteer@example.com"),
        (collection, "collection@example.com"),
    ):
        assert client.post("/backend/signin", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200

    request_id = shelter.get("/backend/ongoing_requests").json()["requests"][0]["id"]
    volunteer_id = volunteer.get("/backend/volunteer_requests").json()["current"]["id"]
    assert collection.get("/backend/collection_deliveries").json()["current"]["id"] == request_id
    assert "route_plan" not in get_delivery(store, request_id, include_route=True)
    planner = Mock(wraps=best_path)
    monkeypatch.setattr("route_planner.delivery.best_path", planner)

    route = shelter.get("/backend/route_plan", params={"id": request_id})
    assert route.status_code == 200, route.text
    assert route.json()["route"]["lines"][0]
    assert planner.call_count == 1
    assert get_delivery(store, request_id, include_route=True)["route_plan"]
    for actor, id in ((volunteer, volunteer_id), (shelter, request_id), (collection, request_id)):
        response = actor.get("/backend/delivery_details", params={"id": id})
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "current"
        assert response.json()["source"] == "Fairlawn Hotel"
        assert actor.get("/backend/route_plan", params={"id": id}).json() == route.json()
    assert planner.call_count == 1

    from route_planner.dispatch import measurement

    added = shelter.post("/backend/add_request", json={"items": [{"supply": "Blankets", "quantity": 1}]})
    assert added.status_code == 202, added.text
    upcoming_id = added.json()["id"]
    measure = measurement(store.client.meta.region_name)

    def measure_fairlawn(points):
        if points[0].position != "14 Sudder Street, Kolkata":
            raise NoRoadRoute("Use the same pickup as the demo current delivery.")
        return measure(points)

    match_request(
        store, RequestJob(requestId=upcoming_id, shelterKey=account_key("shelter@example.com")), measure_fairlawn,
    )
    assert get_delivery(store, upcoming_id, include_route=True)["route_plan"]
    assert [item["id"] for item in volunteer.get("/backend/volunteer_requests").json()["upcoming"]] == [upcoming_id]
    assert [item["id"] for item in collection.get("/backend/collection_deliveries").json()["upcoming"]] == [upcoming_id]
    assert any(
        item["id"] == upcoming_id and item["deliveryStatus"] == "upcoming"
        for item in shelter.get("/backend/ongoing_requests").json()["requests"]
    )
    saved_upcoming = volunteer.get("/backend/route_plan", params={"id": upcoming_id}).json()
    assert saved_upcoming["route"]["lines"][0]
    for actor in (volunteer, shelter, collection):
        response = actor.get("/backend/delivery_details", params={"id": upcoming_id})
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "upcoming"
        assert actor.get("/backend/route_plan", params={"id": upcoming_id}).json() == saved_upcoming
    assert planner.call_count == 1

    for actor, email in ((shelter, "shelter2@example.com"), (collection, "collection2@example.com")):
        assert actor.post("/backend/logout").status_code == 200
        assert actor.post("/backend/signin", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200
        for endpoint in ("/backend/delivery_details", "/backend/route_plan"):
            assert actor.get(endpoint, params={"id": request_id}).status_code == 404


def test_migration_preserves_a_saved_legacy_route(clients, monkeypatch):
    from route_planner.airroute import best_path

    shelter, volunteer, collection, store = clients
    assert seed_demo(store)
    for client, email in (
        (shelter, "shelter@example.com"),
        (volunteer, "volunteer@example.com"),
        (collection, "collection@example.com"),
    ):
        assert client.post("/backend/signin", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200

    request_id = shelter.get("/backend/ongoing_requests").json()["requests"][0]["id"]
    delivery = get_delivery(store, request_id, include_route=True)
    plan = pack_plan(best_path(delivery["pickupAddress"], delivery["shelter"]["location"]))
    volunteer_key = delivery["volunteer_key"]
    volunteer_id = delivery["id"]
    legacy_key = "DELIVERY#" + volunteer_id
    legacy = {key: value for key, value in delivery.items() if key not in {"request_id", "volunteer_key", "collection_id"}}
    legacy.update(pk=volunteer_key, sk=legacy_key)
    store.client.put_item(TableName=store.table, Item=encode(legacy))
    store.client.delete_item(TableName=store.deliveries_table, Key=delivery_key(request_id))
    assert store.create({
        "pk": "ROUTE#" + request_id, "sk": "PLAN", "plan": plan,
        "shelter_key": delivery["coordinator"], "collection_id": delivery["collection_id"],
    })

    assert migrate_deliveries(store) == 1
    assert migrate_deliveries(store) == 0
    assert store.get("ROUTE#" + request_id, "PLAN") is None
    assert store.get(volunteer_key, legacy_key) == {"pk": volunteer_key, "sk": legacy_key, "request_id": request_id}
    assert get_delivery(store, request_id, include_route=True) == {**delivery, "route_plan": plan}
    planner = Mock(side_effect=AssertionError("Migration must preserve the existing route."))
    monkeypatch.setattr("route_planner.delivery.best_path", planner)
    routes = [
        actor.get("/backend/route_plan", params={"id": id})
        for actor, id in ((volunteer, volunteer_id), (shelter, request_id), (collection, request_id))
    ]
    assert all(route.status_code == 200 for route in routes)
    assert routes[0].json() == routes[1].json() == routes[2].json()
    planner.assert_not_called()


def test_aws_distance_plan_uses_geometry_from_the_same_provider_route(monkeypatch):
    engine = RoadDistances.__new__(RoadDistances)
    calculate = Mock(return_value=(
        {"Legs": [{"Geometry": {"LineString": [[-79.4, 43.7], [-79.5, 43.6]]}}]},
        [[-79.4, 43.7], [-79.5, 43.6]],
        6300,
    ))
    monkeypatch.setattr(engine, "calculate", calculate)
    points = [
        RoutePoint(position="43.7, -79.4", label="Pickup"),
        RoutePoint(position="43.6, -79.5", label="Shelter"),
    ]
    plan = engine.plan(points)
    calculate.assert_called_once_with(points, geometry=True)
    assert (plan["mode"], plan["distance_m"], plan["score"]) == ("aws_distance", 6300, 6.3)
    assert plan["route"]["lines"] == [[[-79.4, 43.7], [-79.5, 43.6]]]
