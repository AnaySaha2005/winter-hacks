from hashlib import sha256

import boto3
from fastapi.testclient import TestClient
from moto import mock_aws
import pytest

from backend.config import Settings
from backend.main import create_app
from database.setup import create_table
from database.store import Store, account_key, get_store

ORIGIN = "http://localhost:5173"
PASSWORD = "test-only-strong-password"


@pytest.fixture
def clients():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        settings = Settings("us-east-1", "winter-hacks-test", None, (ORIGIN,))
        create_table(client, settings.table)
        store = Store(client, settings.table)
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


def test_shelter_to_volunteer_delivery_flow(clients):
    coordinator, volunteer, other, _store = clients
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

    def assign(request_id):
        response = coordinator.post("/backend/assign_delivery", json={
            "requestId": request_id, "volunteerEmail": "volunteer@example.com",
            "pickupAddress": "789 Yonge St, Toronto", "source": "Donation pickup", "distance": "3.1",
        })
        assert response.status_code == 201, response.text
        return response.json()["id"]

    first, second = add(3), add(8)
    disposable = add(1)
    assert coordinator.delete("/backend/remove_request", params={"id": disposable}).status_code == 200
    assert [entry["id"] for entry in coordinator.get("/backend/saved_requests").json()] == [first, second]
    first_delivery, second_delivery = assign(first), assign(second)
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
    assert coordinator.get("/backend/ongoing_requests").json()["requests"] == [{"id": second, "itemCount": "8"}]
    assert volunteer.get("/backend/volunteer_request", params={"id": first_delivery}).json()["status"] == "completed"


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
        "email": "bad@example.com", "password": "123", "role": "volunteer", "phone": "555",
    })
    assert invalid.status_code == 422
    assert "123" not in invalid.text
