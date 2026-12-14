"""HTTP-level tests of the FastAPI app, including the 7 required cases.

Needs `fastapi` and `httpx` (see requirements.txt). If either is missing pytest
reports these tests as SKIPPED, not passed.
"""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402

NEW_PACKAGE = {
    "package_id": "PKG100",
    "customer_name": "Test User",
    "address": "56 Market Street, Central Market",
    "priority": 3,
    "deadline": "2026-12-20T10:00:00",
}
AIRPORT_ROADS = [("Tech Park", "Airport Road"), ("University", "Airport Road")]


@pytest.fixture
def client(tmp_path):
    """A fresh API with an empty database."""
    return TestClient(create_app(str(tmp_path / "api.db"), seed=False))


@pytest.fixture
def demo_client(tmp_path):
    """A fresh API loaded with the 5 sample packages."""
    return TestClient(create_app(str(tmp_path / "api.db"), seed=True))


# ---------- add / read ----------

def test_add_and_get_package(client):
    response = client.post("/packages", json=NEW_PACKAGE)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "PENDING" and body["node"] == "Central Market"
    assert body["route_path"] is None and body["route_distance"] is None
    fetched = client.get("/packages/pkg100")  # search by id is case-insensitive
    assert fetched.status_code == 200 and fetched.json() == body


def test_list_and_sort(demo_client):
    assert len(demo_client.get("/packages").json()) == 5
    by_priority = [p["package_id"] for p in demo_client.get("/packages?sort_by=priority").json()]
    assert by_priority == ["PKG001", "PKG003", "PKG002", "PKG004", "PKG005"]
    by_deadline = [p["package_id"] for p in demo_client.get("/packages?sort_by=deadline").json()]
    assert by_deadline == ["PKG001", "PKG003", "PKG002", "PKG004", "PKG005"]
    assert demo_client.get("/packages?sort_by=colour").status_code == 422


def test_case_5_equal_priority_order_is_stable_over_http(demo_client):
    first = [p["package_id"] for p in demo_client.get("/packages?sort_by=priority").json()]
    for _ in range(5):
        assert [p["package_id"] for p in demo_client.get("/packages?sort_by=priority").json()] == first


# ---------- required error cases ----------

def test_case_2_unknown_package(client):
    for response in (client.get("/packages/NOPE"), client.get("/packages/NOPE/route"),
                     client.post("/packages/NOPE/route"),
                     client.patch("/packages/NOPE/status", json={"status": "DELIVERED"})):
        assert response.status_code == 404
        assert "NOPE" in response.json()["detail"]


def test_case_4_duplicate_address(client):
    assert client.post("/packages", json=NEW_PACKAGE).status_code == 201
    same_customer = {**NEW_PACKAGE, "package_id": "PKG101"}
    response = client.post("/packages", json=same_customer)
    assert response.status_code == 409 and "Duplicate" in response.json()["detail"]
    same_id = {**NEW_PACKAGE, "customer_name": "Other Person"}
    assert client.post("/packages", json=same_id).status_code == 409
    other_customer = {**NEW_PACKAGE, "package_id": "PKG102", "customer_name": "Other Person"}
    assert client.post("/packages", json=other_customer).status_code == 201


def test_case_6_invalid_address(client):
    for bad in ["", "ab", "999 Nowhere Boulevard, Atlantis"]:
        response = client.post("/packages", json={**NEW_PACKAGE, "address": bad})
        assert response.status_code == 422 and response.json()["detail"]
    unknown = client.post("/packages", json={**NEW_PACKAGE, "address": "999 Nowhere Boulevard, Atlantis"})
    assert "not recognised" in unknown.json()["detail"]
    assert client.get("/packages").json() == []


def test_invalid_input_is_rejected(client):
    assert client.post("/packages", json={**NEW_PACKAGE, "priority": 9}).status_code == 422
    assert client.post("/packages", json={**NEW_PACKAGE, "priority": "2"}).status_code == 422
    assert client.post("/packages", json={**NEW_PACKAGE, "deadline": "soon"}).status_code == 422
    assert client.post("/packages", json={**NEW_PACKAGE, "package_id": "x y!"}).status_code == 422
    missing = {k: v for k, v in NEW_PACKAGE.items() if k != "customer_name"}
    assert client.post("/packages", json=missing).status_code == 422
    assert client.get("/packages").json() == []


# ---------- routes and roads ----------

def test_calculate_and_get_route(demo_client):
    assert demo_client.get("/packages/PKG002/route").status_code == 404  # not calculated yet
    response = demo_client.post("/packages/PKG002/route")
    assert response.status_code == 200
    route = response.json()
    assert route["path"] == ["Hub", "Central Market", "Tech Park"] and route["distance_km"] == 9
    assert route["reachable"] and route["source"] == "Hub" and route["destination"] == "Tech Park"
    assert demo_client.get("/packages/PKG002/route").json() == route
    package = demo_client.get("/packages/PKG002").json()
    assert package["route_distance"] == 9 and package["route_path"] == route["path"]


def test_case_1_road_blocked_recalculates(demo_client):
    demo_client.post("/packages/PKG002/route")
    block = demo_client.post("/roads/block", json={"a": "Tech Park", "b": "Central Market"})
    assert block.status_code == 200 and block.json()["routes_recalculated"] == 1
    assert demo_client.get("/packages/PKG002/route").json()["distance_km"] == 13
    flags = {(r["a"], r["b"]): r["blocked"] for r in demo_client.get("/roads").json()}
    assert flags[("Central Market", "Tech Park")] is True
    demo_client.post("/roads/unblock", json={"a": "Central Market", "b": "Tech Park"})
    assert demo_client.get("/packages/PKG002/route").json()["distance_km"] == 9


def test_block_unknown_road(demo_client):
    assert demo_client.post("/roads/block", json={"a": "Hub", "b": "Atlantis"}).status_code == 404
    assert demo_client.post("/roads/block", json={"a": "Hub", "b": "Airport Road"}).status_code == 404
    assert demo_client.post("/roads/unblock", json={"a": "Hub", "b": "Atlantis"}).status_code == 404


def test_case_3_no_route(demo_client):
    for a, b in AIRPORT_ROADS:
        assert demo_client.post("/roads/block", json={"a": a, "b": b}).status_code == 200
    response = demo_client.post("/packages/PKG004/route")
    assert response.status_code == 200  # graceful: not an error
    route = response.json()
    assert route["reachable"] is False and route["path"] == [] and route["distance_km"] is None
    assert route["status"] == "NO_ROUTE"
    assert demo_client.get("/stats").json()["failed_or_unavailable"] == 1
    blocked_delivery = demo_client.patch("/packages/PKG004/status", json={"status": "DELIVERED"})
    assert blocked_delivery.status_code == 409


# ---------- status updates ----------

def test_case_7_successful_delivery(demo_client):
    early = demo_client.patch("/packages/PKG001/status", json={"status": "DELIVERED"})
    assert early.status_code == 409 and "no route" in early.json()["detail"]  # needs a route first
    demo_client.post("/packages/PKG001/route")
    assert demo_client.patch("/packages/PKG001/status", json={"status": "IN_TRANSIT"}).status_code == 200
    delivered = demo_client.patch("/packages/PKG001/status", json={"status": "DELIVERED"})
    assert delivered.status_code == 200 and delivered.json()["status"] == "DELIVERED"
    assert demo_client.get("/packages/PKG001").json()["status"] == "DELIVERED"
    assert demo_client.patch("/packages/PKG001/status", json={"status": "PENDING"}).status_code == 409


def test_unknown_status_value_is_rejected(demo_client):
    assert demo_client.patch("/packages/PKG001/status", json={"status": "LOST"}).status_code == 422
    assert demo_client.patch("/packages/PKG001/status", json={"status": "NO_ROUTE"}).status_code == 409


# ---------- supporting endpoints ----------

def test_stats_locations_addresses_and_reset(demo_client):
    stats = demo_client.get("/stats").json()
    assert stats["total"] == 5 and stats["pending"] == 5 and stats["delivered"] == 0
    assert len(demo_client.get("/locations").json()) == 8
    assert len(demo_client.get("/addresses").json()) == 10
    demo_client.post("/packages/PKG001/route")
    reset = demo_client.post("/demo/reset")
    assert reset.status_code == 200 and reset.json() == {"packages_loaded": 5}
    assert demo_client.get("/packages/PKG001").json()["route_path"] is None
    assert demo_client.get("/").json() == {"status": "ok"}


def test_assign_driver_delete_package_and_batch_route_http(demo_client):
    assign = demo_client.patch("/packages/PKG001/assign", json={"driver_name": "Ramesh", "vehicle_id": "KA-01-404"})
    assert assign.status_code == 200
    assert assign.json()["driver_name"] == "Ramesh" and assign.json()["vehicle_id"] == "KA-01-404"

    batch = demo_client.post("/routes/batch", json={"package_ids": ["PKG001", "PKG002"]})
    assert batch.status_code == 200
    assert batch.json()["total_distance_km"] == 9.0
    assert batch.json()["stop_order"] == ["Central Market", "Tech Park"]

    deleted = demo_client.delete("/packages/PKG005")
    assert deleted.status_code == 200 and deleted.json() == {"deleted": True, "package_id": "PKG005"}
    assert demo_client.get("/packages/PKG005").status_code == 404
    assert demo_client.delete("/packages/NOPE").status_code == 404
