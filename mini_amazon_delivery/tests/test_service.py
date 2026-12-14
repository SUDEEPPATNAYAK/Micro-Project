"""Database + service tests (Feature 5 logic, plus the 7 required cases at service level).

These run without FastAPI: they use a temporary SQLite file and call service.py directly.
"""
import sqlite3

import pytest

import database as db
import service
from address_resolver import AddressError
from package_manager import (
    DuplicatePackageError, InvalidStatusTransition, PackageNotFoundError, PackageValidationError,
)
from road_graph import RoadError

AIRPORT_ROADS = [("Tech Park", "Airport Road"), ("University", "Airport Road")]


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test.db")
    db.init_db(path)
    return path


def run(db_path, func, *args, **kwargs):
    """Run one service call in its own committed session (like one API request)."""
    with db.session(db_path) as conn:
        return func(conn, *args, **kwargs)


def add(db_path, pid="PKG100", name="Test User", address="12 Market Street, Central Market",
        priority=3, deadline="2026-12-20T10:00:00"):
    return run(db_path, service.add_package, pid, name, address, priority, deadline)


@pytest.fixture
def demo(db_path):
    run(db_path, service.reset_demo)
    return db_path


# ---------- storing and reading ----------

def test_add_package_stores_all_fields_and_persists(db_path):
    created = add(db_path, pid=" pkg100 ", name="  Test   User ")
    assert created["package_id"] == "PKG100" and created["customer_name"] == "Test User"
    assert created["status"] == "PENDING" and created["node"] == "Central Market"
    assert created["latitude"] == pytest.approx(12.9640)
    assert created["route_path"] is None and created["route_distance"] is None
    again = run(db_path, service.get_one, "pkg100")  # new connection: really stored
    assert again == created


def test_deadline_is_normalised_to_iso(db_path):
    assert add(db_path, deadline="2026-12-20 10:00")["deadline"] == "2026-12-20T10:00:00"


def test_demo_data_loads_and_sorts(demo):
    by_priority = [p["package_id"] for p in run(demo, service.list_all, "priority")]
    assert by_priority == ["PKG001", "PKG003", "PKG002", "PKG004", "PKG005"]  # PKG003 due before PKG002
    by_deadline = [p["package_id"] for p in run(demo, service.list_all, "deadline")]
    assert by_deadline == ["PKG001", "PKG003", "PKG002", "PKG004", "PKG005"]
    assert len(run(demo, service.list_all)) == 5
    with pytest.raises(PackageValidationError):
        run(demo, service.list_all, "colour")


def test_seed_if_empty_runs_once(db_path):
    assert run(db_path, service.seed_if_empty) == 5
    assert run(db_path, service.seed_if_empty) == 0
    assert run(db_path, service.reset_demo) == {"packages_loaded": 5}
    assert len(run(db_path, service.list_all)) == 5


# ---------- required cases ----------

def test_case_2_unknown_package(db_path):
    for func, args in [(service.get_one, ("NOPE",)), (service.set_status, ("NOPE", "DELIVERED")),
                       (service.calculate_route, ("NOPE",)), (service.get_route, ("NOPE",))]:
        with pytest.raises(PackageNotFoundError, match="NOPE"):
            run(db_path, func, *args)


def test_case_4_duplicate_address_and_id(db_path):
    add(db_path)
    with pytest.raises(DuplicatePackageError, match="Duplicate delivery"):
        add(db_path, pid="PKG101")  # same customer, same address
    with pytest.raises(DuplicatePackageError, match="already exists"):
        add(db_path, name="Someone Else")  # same package id
    add(db_path, pid="PKG102", name="Someone Else")  # shared address, other customer: allowed
    assert len(run(db_path, service.list_all)) == 2


def test_case_4_same_customer_allowed_after_delivery(db_path):
    add(db_path)
    run(db_path, service.calculate_route, "PKG100")
    run(db_path, service.set_status, "PKG100", "DELIVERED")
    add(db_path, pid="PKG101")
    assert len(run(db_path, service.list_all)) == 2


def test_case_6_invalid_address_stores_nothing(db_path):
    for bad in ["", "ab", "999 Nowhere Boulevard, Atlantis", "12345 678"]:
        with pytest.raises(AddressError):
            add(db_path, address=bad)
    assert run(db_path, service.list_all) == []


def test_invalid_fields_are_rejected(db_path):
    with pytest.raises(PackageValidationError):
        add(db_path, pid="x'; DROP TABLE packages;--")
    for bad_priority in [0, 6, "2", 2.5, True]:
        with pytest.raises(PackageValidationError):
            add(db_path, priority=bad_priority)
    with pytest.raises(PackageValidationError):
        add(db_path, deadline="next week")
    with pytest.raises(PackageValidationError):
        add(db_path, name="   ")
    assert run(db_path, service.list_all) == []


def test_case_1_road_blocked_reroutes_and_unblock_restores(demo):
    first = run(demo, service.calculate_route, "PKG002")  # Tech Park
    assert first["path"] == ["Hub", "Central Market", "Tech Park"] and first["distance_km"] == 9

    changed = run(demo, service.block_road, "Tech Park", "Central Market")
    assert changed["routes_recalculated"] == 1 and ["Central Market", "Tech Park"] in changed["blocked_roads"]
    rerouted = run(demo, service.get_route, "PKG002")  # stored route was updated automatically
    assert rerouted["distance_km"] == 13 and rerouted["reachable"]
    assert ["Central Market", "Tech Park"] in rerouted["blocked_roads"]

    run(demo, service.unblock_road, "Central Market", "Tech Park")
    assert run(demo, service.get_route, "PKG002")["distance_km"] == 9
    assert run(demo, service.get_roads)  # list works
    assert not any(r["blocked"] for r in run(demo, service.get_roads))


def test_case_3_no_route_is_graceful_and_recovers(demo):
    for a, b in AIRPORT_ROADS:
        run(demo, service.block_road, a, b)
    result = run(demo, service.calculate_route, "PKG004")  # Airport Road
    assert result["reachable"] is False and result["path"] == [] and result["distance_km"] is None
    assert result["status"] == "NO_ROUTE" and "No route" in result["message"]
    assert run(demo, service.get_route, "PKG004")["reachable"] is False  # stored, not "not calculated"
    with pytest.raises(InvalidStatusTransition):
        run(demo, service.set_status, "PKG004", "DELIVERED")
    assert run(demo, service.get_stats)["failed_or_unavailable"] == 1

    changed = run(demo, service.unblock_road, "Tech Park", "Airport Road")
    assert changed["routes_recalculated"] == 1
    recovered = run(demo, service.get_route, "PKG004")
    assert recovered["reachable"] and recovered["status"] == "PENDING"
    assert recovered["path"][0] == "Hub" and recovered["path"][-1] == "Airport Road"


def test_case_7_successful_delivery(demo):
    with pytest.raises(InvalidStatusTransition, match="no route"):  # needs a route first
        run(demo, service.set_status, "PKG001", "DELIVERED")
    route = run(demo, service.calculate_route, "PKG001")
    assert route["reachable"] and route["status"] == "PENDING"
    assert run(demo, service.set_status, "PKG001", "IN_TRANSIT")["status"] == "IN_TRANSIT"
    assert run(demo, service.set_status, "PKG001", "DELIVERED")["status"] == "DELIVERED"
    assert run(demo, service.get_one, "PKG001")["status"] == "DELIVERED"
    stats = run(demo, service.get_stats)
    assert stats["delivered"] == 1 and stats["pending"] == 4 and stats["total"] == 5
    with pytest.raises(InvalidStatusTransition):  # delivered is final
        run(demo, service.set_status, "PKG001", "PENDING")


def test_delivered_package_keeps_its_route(demo):
    run(demo, service.calculate_route, "PKG002")
    run(demo, service.set_status, "PKG002", "DELIVERED")
    for a, b in [("Central Market", "Tech Park"), ("Lakeside", "Tech Park")]:
        run(demo, service.block_road, a, b)
    route = run(demo, service.calculate_route, "PKG002")
    assert route["path"] == ["Hub", "Central Market", "Tech Park"] and route["status"] == "DELIVERED"


# ---------- routes and roads ----------

def test_get_route_before_calculation(demo):
    with pytest.raises(service.RouteNotCalculatedError, match="not been calculated"):
        run(demo, service.get_route, "PKG001")


def test_in_transit_route_is_not_changed_by_road_changes(demo):
    run(demo, service.calculate_route, "PKG002")
    run(demo, service.set_status, "PKG002", "IN_TRANSIT")
    assert run(demo, service.block_road, "Central Market", "Tech Park")["routes_recalculated"] == 0
    assert run(demo, service.get_route, "PKG002")["distance_km"] == 9


def test_blocking_is_idempotent_and_validated(demo):
    run(demo, service.block_road, "Hub", "Old Town")
    again = run(demo, service.block_road, "Old Town", "Hub")
    assert again["blocked_roads"] == [["Hub", "Old Town"]]
    for a, b in [("Hub", "Atlantis"), ("Hub", "Airport Road")]:
        with pytest.raises(RoadError):
            run(demo, service.block_road, a, b)
        with pytest.raises(RoadError):
            run(demo, service.unblock_road, a, b)


def test_locations_and_sample_addresses():
    locations = service.get_locations()
    assert len(locations) == 8 and sum(loc["is_hub"] for loc in locations) == 1
    assert len(service.get_sample_addresses()) == 10


# ---------- database behaviour ----------

def test_session_rolls_back_on_error(db_path):
    with pytest.raises(RuntimeError):
        with db.session(db_path) as conn:
            service.add_package(conn, "PKG100", "Test User", "12 Market Street, Central Market",
                                3, "2026-12-20T10:00:00")
            raise RuntimeError("boom")
    assert run(db_path, service.list_all) == []


def test_blocked_road_pair_is_stored_sorted(db_path):
    with db.session(db_path) as conn:
        db.block_road(conn, ("Tech Park", "Hub"))  # reversed order on purpose
        db.block_road(conn, ("Hub", "Tech Park"))
        assert db.list_blocked(conn) == [("Hub", "Tech Park")]
        db.unblock_road(conn, ("Tech Park", "Hub"))
        assert db.list_blocked(conn) == []


def test_database_check_constraints(db_path):
    insert_package = ("INSERT INTO packages (package_id, customer_name, address, address_key, latitude, "
                      "longitude, node, priority, deadline, status) VALUES ('X1','a','b','c',1,1,'Hub',?,"
                      "'2026-01-01T00:00:00',?)")
    for priority, status in [(9, "PENDING"), (3, "LOST")]:  # priority range / status list
        with db.session(db_path) as conn:
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(insert_package, (priority, status))
    with db.session(db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError):  # plain INSERT: node_a must be < node_b
            conn.execute("INSERT INTO blocked_roads (node_a, node_b) VALUES ('b', 'a')")
    assert run(db_path, service.list_all) == []


def test_driver_assignment_delete_and_batch_tour(demo):
    assigned = run(demo, service.assign_driver, "PKG001", "Suresh Babu", "KA-01-DL-102")
    assert assigned["driver_name"] == "Suresh Babu" and assigned["vehicle_id"] == "KA-01-DL-102"
    run(demo, service.calculate_route, "PKG001")
    in_transit = run(demo, service.set_status, "PKG001", "IN_TRANSIT", "Mahesh", "KA-05-999")
    assert in_transit["status"] == "IN_TRANSIT" and in_transit["driver_name"] == "Mahesh"

    tour = run(demo, service.plan_batch_route, ["PKG002", "PKG003"])
    assert tour["package_ids"] == ["PKG002", "PKG003"]
    assert set(tour["stop_order"]) == {"Tech Park", "Lakeside"}
    assert tour["total_distance_km"] > 0

    deleted = run(demo, service.delete_package, "PKG005")
    assert deleted == {"deleted": True, "package_id": "PKG005"}
    with pytest.raises(PackageNotFoundError):
        run(demo, service.get_one, "PKG005")
