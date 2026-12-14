"""Core tests for address resolution, sorting, searching and package rules (Features 1 and 4)."""
import random

import pytest

from address_resolver import AddressError, nearest_node, normalize_address, resolve_address
from data.sample_data import SAMPLE_ADDRESSES, SAMPLE_PACKAGES
from package_manager import (
    DuplicatePackageError, InvalidStatusTransition, Package, PackageNotFoundError,
    PackageValidationError, check_duplicates, parse_deadline, search_package, sort_packages,
    status_after_route, validate_package_id, validate_priority, validate_status_transition,
)


def make(pid, priority=3, deadline="2026-12-10T12:00:00", name="Asha Rao",
         address="12 Market Street, Central Market", status="PENDING"):
    r = resolve_address(address)
    return Package(pid, name, address, r["address_key"], r["latitude"], r["longitude"],
                   r["node"], priority, deadline, status)


# ---------- address resolution ----------

def test_sample_address_resolves():
    r = resolve_address("12 Market Street, Central Market")
    assert r["node"] == "Central Market" and r["source"] == "sample"
    assert r["latitude"] == pytest.approx(12.9640)
    assert "h3_cell" in r  # None when the optional h3 package is not installed


def test_address_matching_ignores_case_spacing_and_commas():
    assert resolve_address("  12  MARKET street   central market ")["node"] == "Central Market"


def test_test_case_6_invalid_addresses_have_clear_messages():
    for bad, fragment in [("", "required"), ("   ", "required"), ("ab", "too short"),
                          ("12345 67890", "letters"), ("Main St <script>", "invalid characters"),
                          ("x" * 201, "too long")]:
        with pytest.raises(AddressError, match=fragment):
            resolve_address(bad)


def test_unknown_address_is_rejected_without_geocoder():
    with pytest.raises(AddressError, match="not recognised"):
        resolve_address("999 Nowhere Boulevard, Atlantis")


def test_non_text_address_rejected():
    with pytest.raises(AddressError):
        resolve_address(None)


def test_all_sample_addresses_and_packages_resolve():
    for a in SAMPLE_ADDRESSES:
        assert resolve_address(a["address"])["node"] == a["node"]
    for p in SAMPLE_PACKAGES:
        resolve_address(p["address"])


def test_nearest_node():
    node, dist = nearest_node(12.8455, 77.6608)
    assert node == "Hub" and dist < 0.2
    assert normalize_address("A, B.") == "a b"


# ---------- sorting ----------

def sample_list():
    return [make("PKG-C", 2, "2026-12-10T18:00:00"), make("PKG-A", 2, "2026-12-10T18:00:00"),
            make("PKG-B", 2, "2026-12-10T09:00:00"), make("PKG-D", 1, "2026-12-12T09:00:00"),
            make("PKG-E", 5, "2026-12-09T09:00:00")]


def test_sort_by_priority_with_ties_by_deadline_then_id():
    ids = [p.package_id for p in sort_packages(sample_list(), "priority")]
    assert ids == ["PKG-D", "PKG-B", "PKG-A", "PKG-C", "PKG-E"]


def test_sort_by_deadline():
    ids = [p.package_id for p in sort_packages(sample_list(), "deadline")]
    assert ids == ["PKG-E", "PKG-B", "PKG-A", "PKG-C", "PKG-D"]


def test_test_case_5_equal_priorities_are_deterministic():
    expected = [p.package_id for p in sort_packages(sample_list(), "priority")]
    packages = sample_list()
    for seed in range(25):
        random.Random(seed).shuffle(packages)
        assert [p.package_id for p in sort_packages(packages, "priority")] == expected


def test_sort_does_not_change_input_and_rejects_bad_key():
    packages = sample_list()
    before = [p.package_id for p in packages]
    sort_packages(packages, "deadline")
    assert [p.package_id for p in packages] == before
    with pytest.raises(PackageValidationError):
        sort_packages(packages, "colour")


def test_sort_handles_timezone_aware_deadlines():
    a = make("PKG-A", 1, "2026-12-10T12:00:00+00:00")
    b = make("PKG-B", 1, "2026-12-10T11:00:00")
    assert [p.package_id for p in sort_packages([a, b], "deadline")] == ["PKG-B", "PKG-A"]


# ---------- searching ----------

def test_search_finds_package_case_insensitive():
    assert search_package(sample_list(), " pkg-d ").package_id == "PKG-D"


def test_test_case_2_unknown_package():
    with pytest.raises(PackageNotFoundError, match="not found"):
        search_package(sample_list(), "NOPE999")
    with pytest.raises(PackageNotFoundError):
        search_package([], "PKG001")


# ---------- validation and duplicates ----------

def test_package_id_priority_deadline_validation():
    assert validate_package_id(" pkg-001 ") == "PKG-001"
    for bad in ["ab", "bad id!", "X" * 21, ""]:
        with pytest.raises(PackageValidationError):
            validate_package_id(bad)
    for bad in [0, 6, "2", 2.5, True, None]:
        with pytest.raises(PackageValidationError):
            validate_priority(bad)
    assert parse_deadline("2026-12-10T18:00:00").hour == 18
    with pytest.raises(PackageValidationError):
        parse_deadline("tomorrow")


def test_test_case_4_duplicate_rules():
    existing = [make("PKG001")]
    key = existing[0].address_key
    with pytest.raises(DuplicatePackageError, match="already exists"):      # same id
        check_duplicates(existing, "pkg001", "Someone Else", key)
    with pytest.raises(DuplicatePackageError, match="Duplicate delivery"):  # same customer + address
        check_duplicates(existing, "PKG002", "  asha   RAO ", key)
    check_duplicates(existing, "PKG002", "Different Customer", key)         # other customer allowed
    existing[0].status = "DELIVERED"
    check_duplicates(existing, "PKG002", "Asha Rao", key)                   # earlier one delivered: allowed


# ---------- status rules ----------

def test_test_case_7_valid_delivery_transition():
    validate_status_transition("PENDING", "IN_TRANSIT", has_route=True)
    validate_status_transition("IN_TRANSIT", "DELIVERED", has_route=True)
    validate_status_transition("PENDING", "DELIVERED", has_route=True)


def test_invalid_transitions():
    with pytest.raises(InvalidStatusTransition, match="no route"):
        validate_status_transition("PENDING", "DELIVERED", has_route=False)
    with pytest.raises(InvalidStatusTransition):
        validate_status_transition("DELIVERED", "PENDING", has_route=True)  # delivered is final
    with pytest.raises(InvalidStatusTransition):
        validate_status_transition("PENDING", "NO_ROUTE", has_route=False)  # system-only status
    with pytest.raises(PackageValidationError):
        validate_status_transition("PENDING", "LOST", has_route=True)


def test_status_after_route():
    assert status_after_route("PENDING", True) == "PENDING"
    assert status_after_route("PENDING", False) == "NO_ROUTE"
    assert status_after_route("NO_ROUTE", True) == "PENDING"
    assert status_after_route("IN_TRANSIT", False) == "IN_TRANSIT"
    assert status_after_route("DELIVERED", True) == "DELIVERED"
