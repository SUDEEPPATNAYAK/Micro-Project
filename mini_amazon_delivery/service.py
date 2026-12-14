"""Business operations used by the API (Feature 5).

Each function takes an open database connection and returns plain dicts, so it
can be tested without FastAPI. It ties together the address resolver, package
rules, road graph, route planner and database.
"""
import os

import database as db
from address_resolver import list_sample_addresses, resolve_address
from data.sample_data import HUB, SAMPLE_PACKAGES
from package_manager import (
    Package, PackageNotFoundError, check_duplicates, normalize_id, parse_deadline,
    sort_packages, status_after_route, validate_customer_name, validate_optional_label,
    validate_package_id, validate_priority, validate_status_transition,
)
from road_graph import list_locations, list_roads, validate_road
from route_planner import plan_batch_tour, plan_route

USE_GEOCODER = os.environ.get("DELIVERY_USE_GEOCODER", "0") == "1"


class RouteNotCalculatedError(LookupError):
    """The package exists but its route has not been calculated yet."""


def package_to_dict(p):
    return {
        "package_id": p.package_id,
        "customer_name": p.customer_name,
        "address": p.address,
        "latitude": p.latitude,
        "longitude": p.longitude,
        "node": p.node,
        "priority": p.priority,
        "deadline": p.deadline,
        "status": p.status,
        "route_path": p.route_path,
        "route_distance": p.route_distance,
        "driver_name": p.driver_name,
        "vehicle_id": p.vehicle_id,
    }


def _require(conn, package_id):
    pid = normalize_id(package_id)
    p = db.get_package(conn, pid)
    if p is None:
        raise PackageNotFoundError(f"Package '{pid}' not found.")
    return p


# ---------- packages ----------

def add_package(conn, package_id, customer_name, address, priority, deadline, use_geocoder=None):
    """Validate, resolve the address, apply duplicate rules and store a PENDING package."""
    pid = validate_package_id(package_id)
    name = validate_customer_name(customer_name)
    prio = validate_priority(priority)
    due = parse_deadline(deadline).isoformat()
    resolved = resolve_address(address, USE_GEOCODER if use_geocoder is None else use_geocoder)

    check_duplicates(db.list_packages(conn), pid, name, resolved["address_key"])
    pkg = Package(
        package_id=pid, customer_name=name, address=resolved["address"],
        address_key=resolved["address_key"], latitude=resolved["latitude"],
        longitude=resolved["longitude"], node=resolved["node"], priority=prio,
        deadline=due, status="PENDING",
    )
    db.insert_package(conn, pkg)
    return package_to_dict(pkg)


def list_all(conn, sort_by=None):
    """All packages; sort_by is None (insertion order), 'priority' or 'deadline'."""
    packages = db.list_packages(conn)
    if sort_by is not None:
        packages = sort_packages(packages, sort_by)
    return [package_to_dict(p) for p in packages]


def get_one(conn, package_id):
    return package_to_dict(_require(conn, package_id))


def set_status(conn, package_id, new_status, driver_name=None, vehicle_id=None):
    p = _require(conn, package_id)
    validate_status_transition(p.status, new_status, has_route=bool(p.route_path))
    db.update_status(conn, p.package_id, new_status)
    p.status = new_status
    if driver_name is not None or vehicle_id is not None:
        drv = validate_optional_label(driver_name, "Driver name")
        veh = validate_optional_label(vehicle_id, "Vehicle ID")
        db.update_assignment(conn, p.package_id, drv, veh)
        p.driver_name, p.vehicle_id = drv, veh
    return package_to_dict(p)


def assign_driver(conn, package_id, driver_name=None, vehicle_id=None):
    """Assign or clear driver/vehicle info on an existing package."""
    p = _require(conn, package_id)
    drv = validate_optional_label(driver_name, "Driver name")
    veh = validate_optional_label(vehicle_id, "Vehicle ID")
    db.update_assignment(conn, p.package_id, drv, veh)
    p.driver_name, p.vehicle_id = drv, veh
    return package_to_dict(p)


def delete_package(conn, package_id):
    """Delete a single package by ID. Raises PackageNotFoundError if absent."""
    p = _require(conn, package_id)
    db.delete_package(conn, p.package_id)
    return {"deleted": True, "package_id": p.package_id}


# ---------- routes ----------

def _route_response(p, blocked):
    """Route information built only from what is stored for the package."""
    reachable = bool(p.route_path)
    if reachable:
        message = f"Shortest route: {' -> '.join(p.route_path)} ({p.route_distance} km)."
    else:
        message = f"No route available from {HUB} to {p.node} (roads blocked)."
    return {
        "package_id": p.package_id,
        "source": HUB,
        "destination": p.node,
        "reachable": reachable,
        "path": p.route_path or [],
        "distance_km": p.route_distance,
        "message": message,
        "status": p.status,
        "blocked_roads": [list(b) for b in blocked],
    }


def _compute_route(conn, p):
    """Run Dijkstra with the current blocked roads and store the result on `p`."""
    plan = plan_route(p.node, HUB, db.list_blocked(conn))
    new_status = status_after_route(p.status, plan.reachable)
    db.save_route(conn, p.package_id, plan.path, plan.distance_km, new_status)
    p.route_path, p.route_distance, p.status = plan.path, plan.distance_km, new_status


def calculate_route(conn, package_id):
    """Calculate (or recalculate) the Hub -> destination route and save it."""
    p = _require(conn, package_id)
    if p.status != "DELIVERED":  # a delivered package keeps its final route
        _compute_route(conn, p)
    return _route_response(p, db.list_blocked(conn))


def get_route(conn, package_id):
    """Return the stored route; raises RouteNotCalculatedError if there is none yet."""
    p = _require(conn, package_id)
    if p.route_path is None:
        raise RouteNotCalculatedError(
            f"Route for package '{p.package_id}' has not been calculated yet."
        )
    return _route_response(p, db.list_blocked(conn))


def plan_batch_route(conn, package_ids=None):
    """Compute an optimal multi-stop tour for selected packages (or all PENDING packages)."""
    if package_ids is None:
        selected = [p for p in sort_packages(db.list_packages(conn), "priority") if p.status == "PENDING"]
    else:
        selected = [_require(conn, pid) for pid in package_ids]
    destinations = [p.node for p in selected]
    tour = plan_batch_tour(destinations, HUB, db.list_blocked(conn))
    result = tour.to_dict()
    result["package_ids"] = [p.package_id for p in selected]
    return result


# ---------- roads ----------

def get_locations():
    return list_locations()


def get_roads(conn):
    return list_roads(db.list_blocked(conn))


def _recalculate_open_routes(conn):
    """Refresh stored routes of PENDING / NO_ROUTE packages after a road change.

    In-transit, delivered and failed packages keep their stored route.
    """
    count = 0
    for p in db.list_packages(conn):
        if p.route_path is not None and p.status in ("PENDING", "NO_ROUTE"):
            _compute_route(conn, p)
            count += 1
    return count


def _road_change_response(conn, recalculated):
    return {
        "blocked_roads": [list(b) for b in db.list_blocked(conn)],
        "routes_recalculated": recalculated,
    }


def block_road(conn, a, b):
    key = validate_road(a, b)  # raises RoadError for unknown locations / missing road
    db.block_road(conn, key)
    return _road_change_response(conn, _recalculate_open_routes(conn))


def unblock_road(conn, a, b):
    key = validate_road(a, b)
    db.unblock_road(conn, key)
    return _road_change_response(conn, _recalculate_open_routes(conn))


# ---------- dashboard and demo data ----------

def get_stats(conn):
    counts = db.count_by_status(conn)
    stats = {
        "total": sum(counts.values()),
        "pending": counts.get("PENDING", 0),
        "in_transit": counts.get("IN_TRANSIT", 0),
        "delivered": counts.get("DELIVERED", 0),
        "failed": counts.get("FAILED", 0),
        "no_route": counts.get("NO_ROUTE", 0),
    }
    stats["failed_or_unavailable"] = stats["failed"] + stats["no_route"]
    return stats


def get_sample_addresses():
    return list_sample_addresses()


def load_sample_packages(conn):
    count = 0
    for sp in SAMPLE_PACKAGES:
        add_package(conn, sp["package_id"], sp["customer_name"], sp["address"],
                    sp["priority"], sp["deadline"], use_geocoder=False)
        count += 1
    return count


def reset_demo(conn):
    """Delete all packages and blocked roads, then reload the sample packages."""
    db.clear_packages(conn)
    db.clear_blocked(conn)
    return {"packages_loaded": load_sample_packages(conn)}


def seed_if_empty(conn):
    """Load the sample packages on first start (empty database only)."""
    if not db.list_packages(conn):
        return load_sample_packages(conn)
    return 0
