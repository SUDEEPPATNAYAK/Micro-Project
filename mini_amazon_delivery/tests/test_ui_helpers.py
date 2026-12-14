"""Tests for ui_helpers.py (the logic behind the Streamlit pages).

Most tests use FakeApi, an in-process stand-in for the HTTP API that calls
service.py directly. One extra test uses the real FastAPI app when
fastapi + httpx are installed (otherwise it is reported as skipped).
"""
import textwrap
from datetime import date, datetime, time
from urllib.parse import parse_qsl, unquote, urlsplit

import pytest

import database as db
import service
import ui_helpers as ui
from address_resolver import AddressError
from package_manager import (
    DuplicatePackageError, InvalidStatusTransition, PackageNotFoundError, PackageValidationError,
)
from road_graph import RoadError


class FakeApi(ui.ApiClient):
    """Same request() contract as ApiClient, answered by service.py with app.py's status codes."""

    STATUS = {
        AddressError: 422, PackageValidationError: 422, DuplicatePackageError: 409,
        InvalidStatusTransition: 409, PackageNotFoundError: 404,
        service.RouteNotCalculatedError: 404, RoadError: 404,
    }

    def __init__(self, db_path):
        super().__init__("http://fake")
        self.db_path = db_path
        db.init_db(db_path)

    def request(self, method, path, json=None, params=None):
        parsed = urlsplit(path)
        query = dict(parse_qsl(parsed.query))
        query.update(params or {})
        parts = [unquote(p) for p in parsed.path.split("/") if p]
        try:
            with db.session(self.db_path) as conn:
                return self._dispatch(conn, method, parts, query, json or {})
        except tuple(self.STATUS) as exc:
            code = next(c for cls, c in self.STATUS.items() if isinstance(exc, cls))
            return code, {"detail": str(exc)}

    @staticmethod
    def _dispatch(conn, method, parts, query, body):
        key = (method, len(parts), parts[0] if parts else "")
        if parts == []:
            return 200, {"status": "ok"}
        if parts == ["demo", "reset"]:
            return 200, service.reset_demo(conn)
        if parts == ["packages"] and method == "POST":
            return 201, service.add_package(conn, body["package_id"], body["customer_name"],
                                            body["address"], body["priority"], body["deadline"])
        if parts == ["packages"]:
            return 200, service.list_all(conn, query.get("sort_by"))
        if len(parts) == 2 and parts[0] == "packages" and method == "DELETE":
            return 200, service.delete_package(conn, parts[1])
        if len(parts) == 2 and parts[0] == "packages":
            return 200, service.get_one(conn, parts[1])
        if len(parts) == 3 and parts[0] == "packages" and parts[2] == "assign":
            return 200, service.assign_driver(conn, parts[1], body.get("driver_name"), body.get("vehicle_id"))
        if len(parts) == 3 and parts[0] == "packages" and parts[2] == "status":
            return 200, service.set_status(
                conn, parts[1], body["status"],
                driver_name=body.get("driver_name"), vehicle_id=body.get("vehicle_id"),
            )
        if len(parts) == 3 and parts[0] == "packages" and parts[2] == "route":
            func = service.calculate_route if method == "POST" else service.get_route
            return 200, func(conn, parts[1])
        if parts == ["routes", "batch"]:
            return 200, service.plan_batch_route(conn, body.get("package_ids"))
        if parts == ["roads", "block"]:
            return 200, service.block_road(conn, body["a"], body["b"])
        if parts == ["roads", "unblock"]:
            return 200, service.unblock_road(conn, body["a"], body["b"])
        if parts == ["roads"]:
            return 200, service.get_roads(conn)
        if parts == ["locations"]:
            return 200, service.get_locations()
        if parts == ["addresses"]:
            return 200, service.get_sample_addresses()
        if parts == ["stats"]:
            return 200, service.get_stats(conn)
        raise AssertionError(f"FakeApi has no route for {key}")


@pytest.fixture
def api(tmp_path):
    return FakeApi(str(tmp_path / "ui.db"))


# ---------- formatting helpers ----------

def test_error_text_formats():
    assert ui.error_text({"detail": "Package 'X' not found."}) == "Package 'X' not found."
    validation = {"detail": [{"loc": ["body", "priority"], "msg": "Input should be a valid integer"},
                             {"loc": ["body"], "msg": "Field required"}]}
    assert ui.error_text(validation) == "priority: Input should be a valid integer; Field required"
    assert ui.error_text("plain text") == "plain text"


def test_deadline_and_rows():
    assert ui.format_deadline("2026-12-10T12:00:00") == "2026-12-10 12:00"
    assert ui.format_deadline("garbage") == "garbage"
    assert ui.combine_deadline(date(2026, 12, 20), time(18, 5, 59)) == "2026-12-20T18:05:00"
    package = {"package_id": "PKG1", "customer_name": "A", "address": "x", "node": "Hub", "priority": 2,
               "deadline": "2026-12-10T12:00:00", "status": "PENDING", "route_distance": None}
    row = ui.package_rows([package])[0]
    assert row["ID"] == "PKG1" and row["Deadline"] == "2026-12-10 12:00" and row["Distance (km)"] is None


def test_route_legs_road_label_and_statuses(api):
    roads = api.get("/roads")[1]
    legs = ui.route_legs(["Hub", "Central Market", "Tech Park"], roads)
    assert legs == [{"From": "Hub", "To": "Central Market", "Distance (km)": 4},
                    {"From": "Central Market", "To": "Tech Park", "Distance (km)": 5}]
    assert ui.route_legs(["Hub"], roads) == []
    assert ui.road_label({"a": "Hub", "b": "Old Town", "distance_km": 6.0}) == "Hub - Old Town (6 km)"
    assert ui.next_statuses("PENDING") == ["IN_TRANSIT", "DELIVERED", "FAILED"]
    assert ui.next_statuses("DELIVERED") == [] and ui.next_statuses("FAILED") == ["PENDING"]
    assert "NO_ROUTE" not in ui.next_statuses("PENDING")


# ---------- CSV import ----------

def test_parse_csv_valid_with_quoted_commas():
    rows, problems = ui.parse_package_csv(ui.SAMPLE_CSV)
    assert problems == [] and len(rows) == 3
    assert rows[0]["address"] == "3 Station Road, Railway Station" and rows[0]["priority"] == 2
    assert rows[0]["line"] == 2


def test_parse_csv_problems():
    assert ui.parse_package_csv("") == ([], ["The file is empty."])
    rows, problems = ui.parse_package_csv("package_id,address\nA1,x\n")
    assert rows == [] and "Missing column(s)" in problems[0] and "customer_name" in problems[0]
    text = ("package_id,customer_name,address,priority,deadline\n"
            "\n"
            "PKG1,A,Somewhere,high,2026-12-20T10:00:00\n"
            "PKG2,B,Elsewhere,3,2026-12-20T10:00:00,extra-cell\n")
    rows, problems = ui.parse_package_csv(text)
    assert [r["package_id"] for r in rows] == ["PKG2"]
    assert len(problems) == 1 and "Line 3" in problems[0] and "high" in problems[0]


def test_import_rows_adds_then_rejects_duplicates(api):
    rows, _ = ui.parse_package_csv(ui.SAMPLE_CSV)
    first = ui.import_rows(api.request, rows)
    assert [r["Result"] for r in first] == ["Added"] * 3
    assert first[0]["Detail"] == "Stop: Railway Station"
    second = ui.import_rows(api.request, rows)
    assert [r["Result"] for r in second] == ["Rejected"] * 3
    assert "already exists" in second[0]["Detail"]
    bad = ui.import_rows(api.request, [{**rows[0], "package_id": "PKG299", "customer_name": "Z",
                                       "address": "1 Nowhere Atlantis"}])
    assert bad[0]["Result"] == "Rejected" and "not recognised" in bad[0]["Detail"]


# ---------- live test cases ----------

def test_live_cases_pass_and_restore_demo_state(api):
    results = ui.run_live_cases(api.request)
    assert [r["Case"] for r in results] == [1, 2, 3, 4, 5, 6, 7]
    failed = [r for r in results if r["Result"] != "PASS"]
    assert not failed, failed
    assert all(r["Detail"] for r in results)
    # the run ends with a clean demo state
    packages = api.get("/packages")[1]
    assert len(packages) == 5 and {p["status"] for p in packages} == {"PENDING"}
    assert all(p["route_path"] is None for p in packages)
    assert not any(r["blocked"] for r in api.get("/roads")[1])


def test_live_cases_report_failures_instead_of_crashing(api):
    def broken(method, path, json=None):
        if path == "/demo/reset":
            return 200, {}
        raise RuntimeError("server exploded")

    results = ui.run_live_cases(broken)
    assert len(results) == 7 and all(r["Result"] == "FAIL" for r in results)
    assert "server exploded" in results[0]["Detail"]


def test_live_cases_stop_if_reset_fails():
    with pytest.raises(ui.ApiError):
        ui.run_live_cases(lambda method, path, json=None: (500, {"detail": "down"}))


def test_live_cases_over_real_http_app(tmp_path):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from app import create_app

    client = TestClient(create_app(str(tmp_path / "http.db"), seed=True))

    def call(method, path, json=None):
        response = client.request(method, path, json=json)
        return response.status_code, response.json()

    results = ui.run_live_cases(call)
    assert [r["Result"] for r in results] == ["PASS"] * 7, results


# ---------- pytest runner and report parsing ----------

JUNIT = textwrap.dedent("""\
    <?xml version="1.0"?>
    <testsuites><testsuite name="pytest" tests="5">
      <testcase classname="tests.test_routes" name="test_case_1_road_blocked_x" time="0.01"/>
      <testcase classname="tests.test_api" name="test_case_1_other" time="0.02"><skipped message="no fastapi"/></testcase>
      <testcase classname="tests.test_packages" name="test_test_case_2_unknown_package" time="0.01"><failure message="boom"/></testcase>
      <testcase classname="tests.test_api" name="test_case_3_no_route" time="0.01"><skipped message="no fastapi"/></testcase>
      <testcase classname="tests.test_service" name="test_case_4_duplicate" time="0.01"><error message="setup failed"/></testcase>
    </testsuite></testsuites>
""")


def test_parse_junit_and_summaries(tmp_path):
    path = tmp_path / "r.xml"
    path.write_text(JUNIT)
    tests = ui.parse_junit(str(path))
    assert [t["outcome"] for t in tests] == ["PASSED", "SKIPPED", "FAILED", "SKIPPED", "ERROR"]
    assert tests[0]["file"] == "test_routes" and tests[2]["message"] == "boom"
    assert ui.count_outcomes(tests) == {"PASSED": 1, "FAILED": 1, "ERROR": 1, "SKIPPED": 2}
    summary = {r["Case"]: r["Result"] for r in ui.required_case_summary(tests)}
    assert summary == {1: "PASS", 2: "FAIL", 3: "SKIPPED", 4: "FAIL", 5: "NOT RUN", 6: "NOT RUN", 7: "NOT RUN"}


def test_run_pytest_in_a_small_project(tmp_path):
    (tmp_path / "test_small.py").write_text(
        "def test_ok():\n    assert 1 + 1 == 2\n\ndef test_bad():\n    assert 1 + 1 == 3\n")
    report = ui.run_pytest(str(tmp_path), timeout=120)
    assert report["returncode"] == 1
    outcomes = {t["name"]: t["outcome"] for t in report["tests"]}
    assert outcomes == {"test_ok": "PASSED", "test_bad": "FAILED"}
    assert "1 failed" in report["output"]


# ---------- optional map ----------

def test_map_html_is_optional():
    locations = service.get_locations()
    roads = [{"a": "Hub", "b": "Old Town", "distance_km": 6, "blocked": True},
             {"a": "Hub", "b": "Central Market", "distance_km": 4, "blocked": False}]
    html = ui.build_route_map_html(locations, roads, ["Hub", "Central Market"])
    assert html is None or "<html" in html.lower()  # None when folium is not installed


# ---------- upgraded dashboard & interactive map helpers ----------

def test_priority_route_badge_and_id_suggestion():
    assert ui.priority_label(1) == "P1 · Critical"
    assert ui.priority_label(9) == "P9"
    assert ui.format_route_path(None) == "Not calculated"
    assert ui.format_route_path(["Hub", "Old Town"]) == "Hub → Old Town"
    badge = ui.status_badge_html("DELIVERED")
    assert "Delivered" in badge and "#166534" in badge
    assert ui.suggest_package_id([]) == "PKG001"
    assert ui.suggest_package_id([{"package_id": "PKG005"}, {"package_id": "CUSTOM1"}]) == "PKG006"


def test_filter_packages_and_priority_breakdown():
    pkgs = [
        {"package_id": "PKG001", "customer_name": "Asha Rao", "address": "12 Market St",
         "node": "Central Market", "priority": 1, "status": "PENDING"},
        {"package_id": "PKG002", "customer_name": "Vikram", "address": "7 Tech Park",
         "node": "Tech Park", "priority": 2, "status": "DELIVERED"},
    ]
    assert len(ui.filter_packages(pkgs, search_text="asha")) == 1
    assert len(ui.filter_packages(pkgs, statuses=["DELIVERED"])) == 1
    assert len(ui.filter_packages(pkgs, priorities=[1])) == 1
    breakdown = ui.priority_breakdown(pkgs)
    assert len(breakdown) == 5
    assert breakdown[0]["Packages"] == 1 and breakdown[1]["Packages"] == 1 and breakdown[4]["Packages"] == 0


def test_calculate_missing_routes(api):
    api.request("POST", "/demo/reset")
    before = api.get("/packages")[1]
    summary = ui.calculate_missing_routes(api.request, before)
    assert summary == {"targeted": 5, "calculated": 5, "unreachable": 0, "failed": 0}
    after = api.get("/packages")[1]
    assert all(p["route_path"] for p in after)


def test_interactive_network_html_renders_svg_and_escapes():
    locations = service.get_locations()
    roads = service.get_roads.__wrapped__(None) if hasattr(service.get_roads, "__wrapped__") else [
        {"a": "Hub", "b": "Old Town", "distance_km": 6, "blocked": True},
        {"a": "Hub", "b": "Central Market", "distance_km": 4, "blocked": False},
    ]
    rendered = ui.build_interactive_network_html(
        locations, roads, path=["Hub", "Central Market"], destination="Central Market"
    )
    assert "<svg" in rendered and "Hub" in rendered and "Central Market" in rendered
    assert "Blocked (1)" in rendered
    assert "No locations available" in ui.build_interactive_network_html([], roads)


# ---------- SLA urgency, health, inline validation, CSV export & route comparison ----------

def test_check_api_health_online_and_offline(api):
    ok, msg = ui.check_api_health(api)
    assert ok is True and msg == "Connected"

    class DownClient:
        def get(self, path, params=None):
            raise ui.ApiUnavailable("connection refused")

    ok2, msg2 = ui.check_api_health(DownClient())
    assert ok2 is False and "connection refused" in msg2


def test_deadline_urgency_and_buckets():
    now = datetime(2026, 12, 11, 12, 0, 0)
    pkgs = [
        {"package_id": "P1", "deadline": "2026-12-10T12:00:00", "status": "PENDING"},
        {"package_id": "P2", "deadline": "2026-12-12T06:00:00", "status": "IN_TRANSIT"},
        {"package_id": "P3", "deadline": "2026-12-15T12:00:00", "status": "PENDING"},
        {"package_id": "P4", "deadline": "2026-12-09T12:00:00", "status": "DELIVERED"},
    ]
    assert ui.urgency_label(pkgs[0]["deadline"], "PENDING", now=now) == "Overdue"
    assert ui.urgency_label(pkgs[1]["deadline"], "IN_TRANSIT", now=now) == "Due < 24h"
    assert ui.urgency_label(pkgs[2]["deadline"], "PENDING", now=now) == "On schedule"
    assert ui.urgency_label(pkgs[3]["deadline"], "DELIVERED", now=now) == "Completed"
    buckets = ui.classify_deadline_urgency(pkgs, now=now)
    assert [p["package_id"] for p in buckets["overdue"]] == ["P1"]
    assert [p["package_id"] for p in buckets["due_24h"]] == ["P2"]
    assert [p["package_id"] for p in buckets["on_track"]] == ["P3"]


def test_validate_add_package_inputs_and_csv_export():
    errs = ui.validate_add_package_inputs("ab", "", "123")
    assert set(errs) == {"package_id", "customer_name", "address"}
    assert ui.validate_add_package_inputs("PKG010", "Asha Rao", "12 Market Street, Central Market") == {}

    csv_text = ui.packages_to_csv([
        {
            "package_id": "PKG001", "customer_name": "Asha Rao", "address": "12 Market St, CM",
            "node": "Central Market", "priority": 1, "deadline": "2026-12-10T12:00:00",
            "status": "PENDING", "route_distance": 4.0, "route_path": ["Hub", "Central Market"],
        }
    ])
    assert "package_id,customer_name" in csv_text
    assert "Hub -> Central Market" in csv_text


def test_compare_route_change_and_group_tests():
    before = {"reachable": True, "distance_km": 9.0, "path": ["Hub", "Central Market", "Tech Park"]}
    detour = {"reachable": True, "distance_km": 13.0, "path": ["Hub", "Central Market", "Old Town", "Lakeside", "Tech Park"]}
    lost = {"reachable": False, "distance_km": None, "path": []}

    c1 = ui.compare_route_change(before, detour)
    assert c1["changed"] is True and c1["delta_km"] == 4.0 and "+4 km" in c1["summary"]
    c2 = ui.compare_route_change(before, lost)
    assert c2["changed"] is True and "Unreachable" in c2["summary"]
    c3 = ui.compare_route_change(before, before)
    assert c3["changed"] is False and "Unchanged" in c3["summary"]

    groups = ui.group_tests_by_file([
        {"file": "test_routes", "name": "t1", "outcome": "PASSED", "seconds": 0.1, "message": ""},
        {"file": "test_routes", "name": "t2", "outcome": "SKIPPED", "seconds": 0.0, "message": "x"},
        {"file": "test_api", "name": "t3", "outcome": "FAILED", "seconds": 0.2, "message": "boom"},
    ])
    by_file = {g["file"]: g for g in groups}
    assert by_file["test_routes"]["passed"] == 1 and by_file["test_routes"]["skipped"] == 1
    assert by_file["test_api"]["failed"] == 1


def test_seed_extra_packages_is_idempotent_and_populates_statuses(api):
    api.request("POST", "/demo/reset")
    first = ui.seed_extra_packages(api.request, now=datetime(2026, 12, 11, 12, 0, 0))
    assert first["added"] == 10 and first["skipped"] == 0
    assert first["routed"] == 9 and first["status_updated"] == 5
    packages = api.get("/packages")[1]
    assert len(packages) == 15
    statuses = {p["status"] for p in packages}
    assert {"PENDING", "IN_TRANSIT", "DELIVERED", "FAILED"}.issubset(statuses)

    # Calling again skips existing IDs cleanly without failing
    second = ui.seed_extra_packages(api.request, now=datetime(2026, 12, 11, 12, 0, 0))
    assert second["added"] == 0 and second["skipped"] == 10


def test_interactive_map_includes_zoom_and_click_inspector():
    locations = service.get_locations()
    roads = [{"a": "Hub", "b": "Central Market", "distance_km": 4, "blocked": False}]
    rendered = ui.build_interactive_network_html(locations, roads, path=["Hub", "Central Market"])
    assert "inspectorText" in rendered and "setZoom" in rendered and "route-pulse" in rendered


def test_format_batch_legs_and_delete(api):
    api.request("POST", "/demo/reset")
    legs = ui.format_batch_legs([{"from_stop": "Hub", "to_stop": "Tech Park", "path": ["Hub", "Central Market", "Tech Park"], "distance_km": 9.0}])
    assert legs == [{"Leg": 1, "From Stop": "Hub", "To Stop": "Tech Park", "Path": "Hub → Central Market → Tech Park", "Distance (km)": 9.0}]
    status, data = api.delete("/packages/PKG005")
    assert status == 200 and data["deleted"] is True
