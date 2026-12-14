"""Feature 4: package rules, sorting and searching.

Plain Python (no web or database imports) so it is easy to test.
Requires Python 3.10+ (bisect with the `key` argument).
"""
import bisect
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional

STATUSES = ("PENDING", "IN_TRANSIT", "DELIVERED", "FAILED", "NO_ROUTE")
PRIORITY_MIN, PRIORITY_MAX = 1, 5  # 1 = most urgent
SORT_KEYS = ("priority", "deadline")

# User-initiated status changes. NO_ROUTE is set by the route calculation
# (see status_after_route), a user may only move out of it.
ALLOWED_TRANSITIONS = {
    "PENDING": {"IN_TRANSIT", "DELIVERED", "FAILED"},
    "IN_TRANSIT": {"DELIVERED", "FAILED"},
    "FAILED": {"PENDING"},
    "NO_ROUTE": {"PENDING", "FAILED"},
    "DELIVERED": set(),  # final
}


class PackageError(Exception):
    """Base class for package problems."""


class PackageValidationError(PackageError, ValueError):
    """Invalid field value."""


class DuplicatePackageError(PackageError):
    """Duplicate package id or duplicate (customer + address) delivery."""


class PackageNotFoundError(PackageError, LookupError):
    """No package with that id."""


class InvalidStatusTransition(PackageError):
    """Status change not allowed by the delivery rules."""


@dataclass
class Package:
    package_id: str
    customer_name: str
    address: str
    address_key: str
    latitude: float
    longitude: float
    node: str
    priority: int
    deadline: str  # ISO 8601 text, as stored in the database
    status: str = "PENDING"
    route_path: Optional[List[str]] = None
    route_distance: Optional[float] = None
    driver_name: Optional[str] = None
    vehicle_id: Optional[str] = None


# ---------- validation helpers ----------

def normalize_id(package_id):
    return str(package_id).strip().upper()


def validate_package_id(package_id):
    """Return the upper-case id (3-20 letters, digits or hyphens)."""
    pid = normalize_id(package_id)
    if not re.fullmatch(r"[A-Z0-9-]{3,20}", pid):
        raise PackageValidationError(
            "Package ID must be 3-20 characters: letters, digits or hyphen."
        )
    return pid


def normalize_name(name):
    """Lowercase and collapse spaces; used to compare customers."""
    return re.sub(r"\s+", " ", str(name)).strip().lower()


def validate_customer_name(name):
    cleaned = re.sub(r"\s+", " ", str(name)).strip()
    if not cleaned or len(cleaned) > 100:
        raise PackageValidationError("Customer name is required (max 100 characters).")
    return cleaned


def validate_optional_label(value, field_name, max_len=60):
    """Normalize optional short text fields (driver_name, vehicle_id); None if blank."""
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        raise PackageValidationError(f"{field_name} must be at most {max_len} characters.")
    return cleaned


def validate_priority(priority):
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise PackageValidationError("Priority must be a whole number.")
    if not PRIORITY_MIN <= priority <= PRIORITY_MAX:
        raise PackageValidationError(f"Priority must be between {PRIORITY_MIN} (highest) and {PRIORITY_MAX}.")
    return priority


def parse_deadline(deadline):
    """Parse an ISO 8601 text into a naive datetime (timezone-aware values become UTC)."""
    try:
        parsed = datetime.fromisoformat(str(deadline).strip())
    except ValueError:
        raise PackageValidationError(
            "Deadline must be an ISO date-time, e.g. 2026-12-10T18:00:00."
        )
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def check_duplicates(existing, package_id, customer_name, address_key):
    """Apply the duplicate rules against `existing` packages.

    1. Same package id -> rejected.
    2. Same customer + same normalized address while that earlier package is
       not DELIVERED -> rejected. Other customers at the same address are fine.
    """
    pid = normalize_id(package_id)
    name = normalize_name(customer_name)
    for p in existing:
        if p.package_id == pid:
            raise DuplicatePackageError(f"Package ID '{pid}' already exists.")
    for p in existing:
        if (
            p.address_key == address_key
            and normalize_name(p.customer_name) == name
            and p.status != "DELIVERED"
        ):
            raise DuplicatePackageError(
                f"Duplicate delivery: {p.package_id} already exists for this customer "
                f"and address and has not been delivered yet."
            )


# ---------- sorting and searching ----------

def sort_packages(packages, by="priority"):
    """Return a new sorted list (the input is not changed). Timsort: O(n log n).

    by="priority": (priority, deadline, package_id)
    by="deadline": (deadline, priority, package_id)
    The package_id is the last tie-breaker and is unique, so equal-priority
    (or equal-deadline) packages always come out in the same order.
    """
    if by == "priority":
        return sorted(packages, key=lambda p: (p.priority, parse_deadline(p.deadline), p.package_id))
    if by == "deadline":
        return sorted(packages, key=lambda p: (parse_deadline(p.deadline), p.priority, p.package_id))
    raise PackageValidationError(f"Sort key must be one of: {', '.join(SORT_KEYS)}.")


def search_package(packages, package_id):
    """Binary search by package id. O(n log n) to sort + O(log n) to search.

    (In the database the primary-key index gives O(log n) lookups directly.)
    Raises PackageNotFoundError if the id does not exist.
    """
    pid = normalize_id(package_id)
    ordered = sorted(packages, key=lambda p: p.package_id)
    i = bisect.bisect_left(ordered, pid, key=lambda p: p.package_id)
    if i < len(ordered) and ordered[i].package_id == pid:
        return ordered[i]
    raise PackageNotFoundError(f"Package '{pid}' not found.")


# ---------- status rules ----------

def validate_status_transition(current, new, has_route):
    """Raise InvalidStatusTransition if the change breaks the delivery rules."""
    if new not in STATUSES:
        raise PackageValidationError(f"Status must be one of: {', '.join(STATUSES)}.")
    if new == "NO_ROUTE":
        raise InvalidStatusTransition("NO_ROUTE is set automatically by route calculation.")
    if new not in ALLOWED_TRANSITIONS.get(current, set()):
        raise InvalidStatusTransition(f"Cannot change status from {current} to {new}.")
    if new == "DELIVERED" and not has_route:
        raise InvalidStatusTransition(
            "Cannot mark as DELIVERED: no route has been calculated for this package."
        )


def status_after_route(current, reachable):
    """Status to store after a route calculation.

    PENDING/NO_ROUTE packages become PENDING (route found) or NO_ROUTE (none).
    Packages already IN_TRANSIT, DELIVERED or FAILED keep their status.
    """
    if current in ("PENDING", "NO_ROUTE"):
        return "PENDING" if reachable else "NO_ROUTE"
    return current


def describe_package(p):
    """One readable line for logs and simple displays."""
    dist = f"{p.route_distance} km" if p.route_distance is not None else "route not calculated"
    return (f"{p.package_id} | {p.customer_name} | priority {p.priority} | due {p.deadline} | "
            f"{p.status} | {p.address} ({p.node}) | {dist}")
