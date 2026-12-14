"""Helpers for frontend.py. No Streamlit import here, so everything can be unit-tested.

Contents: HTTP client for the API, error text formatting, table rows, CSV import,
the 7 required test cases run live against the API, a pytest runner with a
JUnit-XML parser, and the optional Folium map.
"""
import csv
import html
import io
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from urllib.parse import quote

import requests

from package_manager import ALLOWED_TRANSITIONS, STATUSES, parse_deadline

DEFAULT_API_URL = "http://127.0.0.1:8000"
STATUS_LIST = list(STATUSES)

PRIORITY_LABELS = {
    1: "P1 · Critical",
    2: "P2 · High",
    3: "P3 · Normal",
    4: "P4 · Low",
    5: "P5 · Lowest",
}

STATUS_META = {
    "PENDING": {"label": "Pending", "bg": "#fef3c7", "fg": "#92400e", "border": "#fde68a"},
    "IN_TRANSIT": {"label": "In Transit", "bg": "#dbeafe", "fg": "#1e40af", "border": "#bfdbfe"},
    "DELIVERED": {"label": "Delivered", "bg": "#dcfce7", "fg": "#166534", "border": "#bbf7d0"},
    "FAILED": {"label": "Failed", "bg": "#fee2e2", "fg": "#991b1b", "border": "#fecaca"},
    "NO_ROUTE": {"label": "No Route", "bg": "#ffedd5", "fg": "#9a3412", "border": "#fed7aa"},
}

CASE_TITLES = {
    1: "Road blocked: route recalculated",
    2: "Unknown package: clear error",
    3: "No available route: handled gracefully",
    4: "Duplicate address: rejected",
    5: "Equal priorities: deterministic order",
    6: "Invalid address: validation message",
    7: "Successful delivery: status updated",
}


class ApiUnavailable(Exception):
    """The API server cannot be reached."""


class ApiError(Exception):
    """The API answered with an error status."""


# ---------- API client ----------

class ApiClient:
    def __init__(self, base_url=None, timeout=10):
        self.base_url = (base_url or os.environ.get("DELIVERY_API_URL", DEFAULT_API_URL)).rstrip("/")
        self.timeout = timeout

    def request(self, method, path, json=None, params=None):
        """Return (status_code, parsed_json_or_text). Raises ApiUnavailable if unreachable."""
        try:
            response = requests.request(method, self.base_url + path, json=json,
                                        params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise ApiUnavailable(f"Cannot reach the API at {self.base_url}: {exc}") from exc
        try:
            data = response.json()
        except ValueError:
            data = response.text
        return response.status_code, data

    def get(self, path, params=None):
        return self.request("GET", path, params=params)

    def post(self, path, json=None):
        return self.request("POST", path, json=json)

    def patch(self, path, json=None):
        return self.request("PATCH", path, json=json)

    def delete(self, path):
        return self.request("DELETE", path)


def error_text(data):
    """Readable message from an API error body (custom errors and FastAPI validation errors)."""
    if isinstance(data, dict) and "detail" in data:
        detail = data["detail"]
        if isinstance(detail, list):
            parts = []
            for item in detail:
                if isinstance(item, dict):
                    where = ".".join(str(x) for x in item.get("loc", []) if x != "body")
                    msg = item.get("msg", "invalid value")
                    parts.append(f"{where}: {msg}" if where else msg)
                else:
                    parts.append(str(item))
            return "; ".join(parts)
        return str(detail)
    return str(data)


def get_json(client, path, params=None):
    """GET that must succeed (200); otherwise raises ApiError with a readable message."""
    status, data = client.get(path, params)
    if status != 200:
        raise ApiError(f"GET {path} failed ({status}): {error_text(data)}")
    return data


def check_api_health(client):
    """Return (is_online, detail_text) without raising ApiUnavailable."""
    try:
        status, data = client.get("/")
    except ApiUnavailable as exc:
        return False, str(exc)
    if status == 200 and isinstance(data, dict) and data.get("status") == "ok":
        return True, "Connected"
    return False, f"HTTP {status}"


# ---------- display helpers ----------

def format_deadline(iso_text):
    try:
        return datetime.fromisoformat(iso_text).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return iso_text


def combine_deadline(day, clock):
    """date + time -> ISO text such as '2026-12-20T18:00:00'."""
    return datetime.combine(day, clock).replace(second=0, microsecond=0).isoformat()


def priority_label(priority):
    return PRIORITY_LABELS.get(priority, f"P{priority}")


def format_route_path(path):
    """Readable route string, or 'Not calculated' when missing/empty."""
    if not path:
        return "Not calculated"
    return " → ".join(path)


def status_badge_html(status):
    """Inline HTML pill badge for a package status."""
    meta = STATUS_META.get(status, {"label": status, "bg": "#f1f5f9", "fg": "#334155", "border": "#cbd5e1"})
    return (
        f"<span style='display:inline-block;padding:2px 10px;border-radius:999px;"
        f"font-size:0.78rem;font-weight:600;background:{meta['bg']};color:{meta['fg']};"
        f"border:1px solid {meta['border']};'>{html.escape(meta['label'])}</span>"
    )


def deadline_urgency(deadline_iso, status, now=None):
    """Classify package SLA urgency: DELIVERED, OVERDUE, DUE_24H, ON_TRACK, or UNKNOWN."""
    if status == "DELIVERED":
        return "DELIVERED"
    ref = now or datetime.now()
    try:
        due = parse_deadline(deadline_iso)
    except Exception:
        return "UNKNOWN"
    delta = due - ref
    if delta.total_seconds() < 0:
        return "OVERDUE"
    if delta <= timedelta(hours=24):
        return "DUE_24H"
    return "ON_TRACK"


def urgency_label(deadline_iso, status, now=None):
    labels = {
        "DELIVERED": "Completed",
        "OVERDUE": "Overdue",
        "DUE_24H": "Due < 24h",
        "ON_TRACK": "On schedule",
        "UNKNOWN": "Unknown",
    }
    return labels[deadline_urgency(deadline_iso, status, now=now)]


def classify_deadline_urgency(packages, now=None):
    """Group undelivered packages into overdue, due_24h, and on_track lists."""
    ref = now or datetime.now()
    buckets = {"overdue": [], "due_24h": [], "on_track": []}
    for pkg in packages:
        if pkg.get("status") == "DELIVERED":
            continue
        code = deadline_urgency(pkg.get("deadline"), pkg.get("status"), now=ref)
        if code == "OVERDUE":
            buckets["overdue"].append(pkg)
        elif code == "DUE_24H":
            buckets["due_24h"].append(pkg)
        else:
            buckets["on_track"].append(pkg)
    return buckets


def package_rows(packages, now=None):
    ref = now or datetime.now()
    return [
        {
            "ID": p["package_id"],
            "Customer": p["customer_name"],
            "Address": p["address"],
            "Stop": p["node"],
            "Priority": p["priority"],
            "Deadline": format_deadline(p["deadline"]),
            "Urgency": urgency_label(p["deadline"], p["status"], now=ref),
            "Status": p["status"],
            "Driver": p.get("driver_name") or "—",
            "Vehicle": p.get("vehicle_id") or "—",
            "Distance (km)": p["route_distance"],
            "Route": format_route_path(p.get("route_path")),
        }
        for p in packages
    ]


def validate_add_package_inputs(package_id, customer_name, address):
    """Inline pre-submit field checks returning {field_key: message}."""
    errors = {}
    pid = str(package_id or "").strip().upper()
    if not pid:
        errors["package_id"] = "Package ID is required (e.g. PKG010)."
    elif not re.fullmatch(r"[A-Z0-9-]{3,20}", pid):
        errors["package_id"] = "Use 3-20 characters: letters, digits, or hyphens."
    name = re.sub(r"\s+", " ", str(customer_name or "")).strip()
    if not name:
        errors["customer_name"] = "Customer name is required."
    elif len(name) > 100:
        errors["customer_name"] = "Customer name must be 100 characters or fewer."
    addr = str(address or "").strip()
    if not addr:
        errors["address"] = "Select a known address or type a custom delivery address."
    elif len(addr) < 5:
        errors["address"] = "Address must be at least 5 characters."
    return errors


def packages_to_csv(packages):
    """Serialize package dicts to a CSV string for download."""
    fieldnames = [
        "package_id", "customer_name", "address", "node",
        "priority", "deadline", "status", "driver_name", "vehicle_id",
        "route_distance", "route_path",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for p in packages:
        writer.writerow({
            "package_id": p.get("package_id", ""),
            "customer_name": p.get("customer_name", ""),
            "address": p.get("address", ""),
            "node": p.get("node", ""),
            "priority": p.get("priority", ""),
            "deadline": p.get("deadline", ""),
            "status": p.get("status", ""),
            "driver_name": p.get("driver_name") or "",
            "vehicle_id": p.get("vehicle_id") or "",
            "route_distance": "" if p.get("route_distance") is None else p.get("route_distance"),
            "route_path": " -> ".join(p["route_path"]) if p.get("route_path") else "",
        })
    return buf.getvalue()


def compare_route_change(before, after):
    """Compare two route snapshots (before and after a road change)."""
    if not before or not after:
        return None
    b_reach = bool(before.get("reachable"))
    a_reach = bool(after.get("reachable"))
    b_km = before.get("distance_km") if b_reach else None
    a_km = after.get("distance_km") if a_reach else None
    b_path = list(before.get("path") or [])
    a_path = list(after.get("path") or [])

    if b_reach and a_reach:
        delta = round(float(a_km) - float(b_km), 2)
        if delta > 0:
            summary = f"Detour: +{delta:g} km ({b_km:g} km -> {a_km:g} km)"
        elif delta < 0:
            summary = f"Faster route: {delta:g} km ({b_km:g} km -> {a_km:g} km)"
        elif b_path != a_path:
            summary = f"Path changed with same distance ({a_km:g} km)"
        else:
            summary = f"Unchanged ({a_km:g} km)"
    elif b_reach and not a_reach:
        delta = None
        summary = f"Route lost: {b_km:g} km -> Unreachable (NO_ROUTE)"
    elif not b_reach and a_reach:
        delta = None
        summary = f"Route restored: Unreachable -> {a_km:g} km"
    else:
        delta = None
        summary = "Still unreachable (NO_ROUTE)"

    return {
        "before_km": b_km,
        "after_km": a_km,
        "delta_km": delta,
        "before_path": b_path,
        "after_path": a_path,
        "changed": (b_reach != a_reach) or (b_km != a_km) or (b_path != a_path),
        "summary": summary,
    }


def suggest_package_id(packages, prefix="PKG"):
    """Suggest the next sequential PKGxxx id not present in `packages`."""
    existing = {str(p.get("package_id", "")).upper() for p in packages}
    numbers = []
    for pid in existing:
        m = re.fullmatch(rf"{re.escape(prefix.upper())}(\d+)", pid)
        if m:
            numbers.append(int(m.group(1)))
    nxt = (max(numbers) + 1) if numbers else 1
    while f"{prefix.upper()}{nxt:03d}" in existing:
        nxt += 1
    return f"{prefix.upper()}{nxt:03d}"


def filter_packages(packages, search_text="", statuses=None, priorities=None):
    """Filter packages by free-text query, allowed statuses, and allowed priorities."""
    q = (search_text or "").strip().lower()
    allowed_statuses = set(statuses) if statuses is not None else None
    allowed_priorities = set(priorities) if priorities is not None else None
    filtered = []
    for p in packages:
        if allowed_statuses is not None and p["status"] not in allowed_statuses:
            continue
        if allowed_priorities is not None and p["priority"] not in allowed_priorities:
            continue
        if q:
            haystack = " ".join([
                str(p.get("package_id", "")),
                str(p.get("customer_name", "")),
                str(p.get("address", "")),
                str(p.get("node", "")),
            ]).lower()
            if q not in haystack:
                continue
        filtered.append(p)
    return filtered


def priority_breakdown(packages):
    """Counts per priority 1..5 in display order."""
    counts = {p: 0 for p in range(1, 6)}
    for pkg in packages:
        prio = pkg.get("priority")
        if prio in counts:
            counts[prio] += 1
    return [{"Priority": priority_label(p), "Level": p, "Packages": counts[p]} for p in range(1, 6)]


def calculate_missing_routes(call, packages):
    """Calculate routes via API for non-delivered packages missing a route."""
    targets = [p for p in packages if p.get("status") != "DELIVERED" and not p.get("route_path")]
    calculated, unreachable, failed = 0, 0, 0
    for p in targets:
        pid = quote(p["package_id"], safe="")
        status, data = call("POST", f"/packages/{pid}/route")
        if status == 200:
            if data.get("reachable"):
                calculated += 1
            else:
                unreachable += 1
        else:
            failed += 1
    return {"targeted": len(targets), "calculated": calculated, "unreachable": unreachable, "failed": failed}


EXTRA_DEMO_PACKAGES = [
    {"package_id": "PKG006", "customer_name": "Ananya Verma", "address": "56 Market Street, Central Market",
     "priority": 1, "offset_hours": -5, "route": True, "status": "IN_TRANSIT",
     "driver_name": "Suresh Babu", "vehicle_id": "KA-01-DL-102"},
    {"package_id": "PKG007", "customer_name": "Karthik Reddy", "address": "45 Heritage Lane, Old Town",
     "priority": 2, "offset_hours": 4, "route": True, "status": "PENDING"},
    {"package_id": "PKG008", "customer_name": "Priya Nair", "address": "14 Lakeside Cross, Lakeside",
     "priority": 1, "offset_hours": -2, "route": True, "status": "PENDING"},
    {"package_id": "PKG009", "customer_name": "Rohan Deshmukh", "address": "3 Station Road, Railway Station",
     "priority": 3, "offset_hours": 10, "route": True, "status": "DELIVERED",
     "driver_name": "Mahesh Gowda", "vehicle_id": "KA-05-TR-208"},
    {"package_id": "PKG010", "customer_name": "Neha Joshi", "address": "7 Tech Park Avenue, Tech Park",
     "priority": 2, "offset_hours": 18, "route": True, "status": "IN_TRANSIT",
     "driver_name": "Ramesh Kumar", "vehicle_id": "KA-01-DL-404"},
    {"package_id": "PKG011", "customer_name": "Siddharth Rao", "address": "21 Campus Road, University",
     "priority": 4, "offset_hours": 36, "route": True, "status": "DELIVERED",
     "driver_name": "Vikram Rao", "vehicle_id": "KA-03-EV-019"},
    {"package_id": "PKG012", "customer_name": "Kavya Menon", "address": "100 Airport Road, Airport Road",
     "priority": 1, "offset_hours": 8, "route": False, "status": "PENDING"},
    {"package_id": "PKG013", "customer_name": "Arjun Malhotra", "address": "9 Hub Gate Road, Hub",
     "priority": 5, "offset_hours": 60, "route": True, "status": "PENDING"},
    {"package_id": "PKG014", "customer_name": "Deepa Krishnan", "address": "88 Lake View Road, Lakeside",
     "priority": 3, "offset_hours": -12, "route": True, "status": "FAILED"},
    {"package_id": "PKG015", "customer_name": "Manish Tiwari", "address": "12 Market Street, Central Market",
     "priority": 2, "offset_hours": 20, "route": True, "status": "PENDING"},
]


def seed_extra_packages(call, now=None):
    """Populate 10 diverse demo shipments via REST API (safe & idempotent on duplicates)."""
    ref = (now or datetime.now()).replace(second=0, microsecond=0)
    added, skipped, routed, updated = 0, 0, 0, 0
    for spec in EXTRA_DEMO_PACKAGES:
        due = (ref + timedelta(hours=spec["offset_hours"])).isoformat()
        payload = {
            "package_id": spec["package_id"],
            "customer_name": spec["customer_name"],
            "address": spec["address"],
            "priority": spec["priority"],
            "deadline": due,
        }
        status, _ = call("POST", "/packages", json=payload)
        if status == 201:
            added += 1
        elif status == 409:
            skipped += 1
            continue
        else:
            continue

        pid = quote(spec["package_id"], safe="")
        if spec.get("route"):
            rs, _ = call("POST", f"/packages/{pid}/route")
            if rs == 200:
                routed += 1
        target_status = spec.get("status", "PENDING")
        if target_status != "PENDING":
            body = {"status": target_status}
            if spec.get("driver_name"):
                body["driver_name"] = spec["driver_name"]
            if spec.get("vehicle_id"):
                body["vehicle_id"] = spec["vehicle_id"]
            ss, _ = call("PATCH", f"/packages/{pid}/status", json=body)
            if ss == 200:
                updated += 1
    return {"added": added, "skipped": skipped, "routed": routed, "status_updated": updated}


def format_batch_legs(legs):
    """Format multi-stop tour legs for Streamlit table display."""
    return [
        {
            "Leg": idx + 1,
            "From Stop": leg["from_stop"],
            "To Stop": leg["to_stop"],
            "Path": " → ".join(leg["path"]),
            "Distance (km)": leg["distance_km"],
        }
        for idx, leg in enumerate(legs)
    ]


def road_label(road):
    return f"{road['a']} - {road['b']} ({road['distance_km']:g} km)"


def route_legs(path, roads):
    """Per-road breakdown of a route: [{'From', 'To', 'Distance (km)'}]."""
    km = {frozenset((r["a"], r["b"])): r["distance_km"] for r in roads}
    return [
        {"From": path[i], "To": path[i + 1], "Distance (km)": km.get(frozenset((path[i], path[i + 1])))}
        for i in range(len(path) - 1)
    ]


def next_statuses(current):
    """Statuses a user may move to from `current`, in display order."""
    allowed = ALLOWED_TRANSITIONS.get(current, set())
    return [s for s in STATUS_LIST if s in allowed]


# ---------- CSV import ----------

CSV_COLUMNS = ["package_id", "customer_name", "address", "priority", "deadline"]
SAMPLE_CSV = (
    "package_id,customer_name,address,priority,deadline\n"
    'PKG201,Ravi Kumar,"3 Station Road, Railway Station",2,2026-12-20T10:00:00\n'
    'PKG202,Divya Menon,"14 Lakeside Cross, Lakeside",4,2026-12-21T15:30:00\n'
    'PKG203,Imran Khan,"45 Heritage Lane, Old Town",1,2026-12-19T09:00:00\n'
)


def parse_package_csv(text):
    """Parse CSV text. Returns (rows, problems); rows are ready to be sent to the API."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return [], ["The file is empty."]
    names = [(n or "").strip().lower() for n in reader.fieldnames]
    missing = [c for c in CSV_COLUMNS if c not in names]
    if missing:
        return [], [f"Missing column(s): {', '.join(missing)}."]
    rows, problems = [], []
    for raw in reader:
        line_no = reader.line_num  # real file line (DictReader skips blank lines)
        record = {(k or "").strip().lower(): (v or "").strip()
                  for k, v in raw.items() if k is not None and isinstance(v, (str, type(None)))}
        if not any(record.values()):
            continue  # blank line
        try:
            priority = int(record.get("priority", ""))
        except ValueError:
            problems.append(f"Line {line_no}: priority '{record.get('priority', '')}' is not a whole number.")
            continue
        rows.append({
            "package_id": record.get("package_id", ""),
            "customer_name": record.get("customer_name", ""),
            "address": record.get("address", ""),
            "priority": priority,
            "deadline": record.get("deadline", ""),
            "line": line_no,
        })
    return rows, problems


def import_rows(call, rows):
    """POST every parsed row. `call(method, path, json=None)` returns (status, data)."""
    results = []
    for row in rows:
        payload = {c: row[c] for c in CSV_COLUMNS}
        status, data = call("POST", "/packages", json=payload)
        added = status == 201
        results.append({
            "Line": row["line"],
            "Package": row["package_id"],
            "Result": "Added" if added else "Rejected",
            "Detail": f"Stop: {data['node']}" if added else error_text(data),
        })
    return results


# ---------- the 7 required test cases, run live against the API ----------

def run_live_cases(call):
    """Run the required test cases through the API. `call(method, path, json=None)`.

    Resets the demo data first and again at the end (this deletes current packages!).
    Returns a list of {'Case', 'Test', 'Result': 'PASS'|'FAIL', 'Detail'}.
    """
    status, data = call("POST", "/demo/reset")
    if status != 200:
        raise ApiError(f"Could not reset demo data: {error_text(data)}")

    results = []

    def record(number, fn):
        try:
            ok, detail = fn()
        except Exception as exc:  # a failing case must not stop the others
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        results.append({"Case": number, "Test": CASE_TITLES[number],
                        "Result": "PASS" if ok else "FAIL", "Detail": detail})

    def block(a, b):
        call("POST", "/roads/block", json={"a": a, "b": b})

    def unblock(a, b):
        call("POST", "/roads/unblock", json={"a": a, "b": b})

    def case1():
        s1, before = call("POST", "/packages/PKG002/route")
        block("Central Market", "Tech Park")
        try:
            s2, after = call("GET", "/packages/PKG002/route")
        finally:
            unblock("Central Market", "Tech Park")
        ok = s1 == 200 and s2 == 200 and after["reachable"] and after["distance_km"] > before["distance_km"]
        return ok, f"{before['distance_km']} km -> {after['distance_km']} km via {' -> '.join(after['path'])}"

    def case2():
        s, d = call("GET", "/packages/NOPE")
        return s == 404, f"HTTP {s}: {error_text(d)}"

    def case3():
        roads = [("Tech Park", "Airport Road"), ("University", "Airport Road")]
        for a, b in roads:
            block(a, b)
        try:
            s, r = call("POST", "/packages/PKG004/route")
        finally:
            for a, b in roads:
                unblock(a, b)
        ok = s == 200 and r["reachable"] is False and r["status"] == "NO_ROUTE"
        return ok, f"HTTP {s}: {r['message']} (status {r['status']})"

    def case4():
        payload = {"package_id": "PKG901", "customer_name": "Asha Rao",
                   "address": "12 Market Street, Central Market", "priority": 3,
                   "deadline": "2026-12-30T10:00:00"}
        s, d = call("POST", "/packages", json=payload)
        return s == 409, f"HTTP {s}: {error_text(d)}"

    def case5():
        s1, first = call("GET", "/packages?sort_by=priority")
        s2, second = call("GET", "/packages?sort_by=priority")
        ids1 = [p["package_id"] for p in first]
        ids2 = [p["package_id"] for p in second]
        ok = s1 == 200 and ids1 == ids2 and ids1.index("PKG003") < ids1.index("PKG002")
        return ok, "Order: " + ", ".join(ids1) + " (PKG003 and PKG002 share priority 2; earlier deadline first)"

    def case6():
        payload = {"package_id": "PKG902", "customer_name": "Nobody",
                   "address": "999 Nowhere Boulevard, Atlantis", "priority": 3,
                   "deadline": "2026-12-30T10:00:00"}
        s, d = call("POST", "/packages", json=payload)
        return s == 422 and "not recognised" in error_text(d), f"HTTP {s}: {error_text(d)}"

    def case7():
        call("POST", "/packages/PKG001/route")
        call("PATCH", "/packages/PKG001/status", json={"status": "IN_TRANSIT"})
        s, d = call("PATCH", "/packages/PKG001/status", json={"status": "DELIVERED"})
        return s == 200 and d["status"] == "DELIVERED", f"HTTP {s}: PKG001 is now {d.get('status') if isinstance(d, dict) else d}"

    for number, fn in enumerate([case1, case2, case3, case4, case5, case6, case7], start=1):
        record(number, fn)

    call("POST", "/demo/reset")  # leave the system in its clean demo state
    return results


# ---------- running pytest from the UI ----------

def parse_junit(xml_path):
    """Read a pytest JUnit XML report into rows: file, name, outcome, seconds, message."""
    tests = []
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        outcome, message = "PASSED", ""
        for child in case:
            if child.tag == "failure":
                outcome, message = "FAILED", child.get("message", "")
            elif child.tag == "error":
                outcome, message = "ERROR", child.get("message", "")
            elif child.tag == "skipped":
                outcome, message = "SKIPPED", child.get("message", "")
        tests.append({
            "file": case.get("classname", "").split(".")[-1],
            "name": case.get("name", ""),
            "outcome": outcome,
            "seconds": float(case.get("time", "0") or 0),
            "message": message[:300],
        })
    return tests


def run_pytest(project_dir, timeout=300):
    """Run the project's pytest suite in a subprocess and return its results."""
    with tempfile.TemporaryDirectory() as tmp:
        xml_path = os.path.join(tmp, "report.xml")
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml", xml_path],
                cwd=project_dir, capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {"returncode": None, "tests": [], "output": f"pytest did not finish within {timeout} seconds."}
        tests = parse_junit(xml_path) if os.path.exists(xml_path) else []
    return {"returncode": proc.returncode, "tests": tests, "output": (proc.stdout + proc.stderr)[-4000:]}


def count_outcomes(tests):
    counts = {"PASSED": 0, "FAILED": 0, "ERROR": 0, "SKIPPED": 0}
    for t in tests:
        counts[t["outcome"]] = counts.get(t["outcome"], 0) + 1
    return counts


def required_case_summary(tests):
    """One row per required case, from tests whose names contain 'case_<n>_'."""
    rows = []
    for number, title in CASE_TITLES.items():
        matching = [t for t in tests if re.search(rf"case_{number}_", t["name"])]
        counts = count_outcomes(matching)
        if not matching:
            result = "NOT RUN"
        elif counts["FAILED"] or counts["ERROR"]:
            result = "FAIL"
        elif counts["PASSED"]:
            result = "PASS"
        else:
            result = "SKIPPED"
        detail = ", ".join(f"{n} {k.lower()}" for k, n in counts.items() if n) or "no matching tests"
        rows.append({"Case": number, "Test": title, "Result": result, "Tests": detail})
    return rows


def group_tests_by_file(tests):
    """Group parsed JUnit test records by test file with per-file outcome counts."""
    grouped = {}
    for t in tests:
        fname = t.get("file") or "unknown"
        bucket = grouped.setdefault(fname, [])
        bucket.append(t)
    summary = []
    for fname, items in grouped.items():
        counts = count_outcomes(items)
        summary.append({
            "file": fname,
            "total": len(items),
            "passed": counts["PASSED"],
            "failed": counts["FAILED"],
            "error": counts["ERROR"],
            "skipped": counts["SKIPPED"],
            "tests": items,
        })
    return summary


# ---------- optional interactive map ----------

def build_route_map_html(locations, roads, path):
    """Folium map as an HTML string, or None if folium is missing or fails."""
    try:
        import folium
    except ImportError:
        return None
    try:
        coords = {loc["name"]: (loc["latitude"], loc["longitude"]) for loc in locations}
        route_pairs = {frozenset((path[i], path[i + 1])) for i in range(len(path) - 1)}
        lats = [c[0] for c in coords.values()]
        lons = [c[1] for c in coords.values()]
        fmap = folium.Map(location=[sum(lats) / len(lats), sum(lons) / len(lons)], zoom_start=10)
        fmap.fit_bounds([[min(lats), min(lons)], [max(lats), max(lons)]])
        for road in roads:
            pair = frozenset((road["a"], road["b"]))
            if pair in route_pairs:
                color, weight, dash = "green", 6, None
            elif road["blocked"]:
                color, weight, dash = "red", 3, "8"
            else:
                color, weight, dash = "gray", 2, None
            tip = f"{road['a']} - {road['b']}: {road['distance_km']:g} km" + (" (BLOCKED)" if road["blocked"] else "")
            folium.PolyLine([coords[road["a"]], coords[road["b"]]], color=color, weight=weight,
                            dash_array=dash, tooltip=tip).add_to(fmap)
        for loc in locations:
            if loc["is_hub"]:
                color = "orange"
            elif loc["name"] in path:
                color = "green"
            else:
                color = "blue"
            folium.Marker(coords[loc["name"]], tooltip=loc["name"],
                          icon=folium.Icon(color=color)).add_to(fmap)
        return fmap.get_root().render()
    except Exception:
        return None


def build_interactive_network_html(locations, roads, path=None, destination=None):
    """Zero-dependency interactive SVG/HTML road network viewer for Streamlit."""
    if not locations:
        return "<div style='padding:16px;color:#64748b;'>No locations available.</div>"

    path = list(path or [])
    route_pairs = {frozenset((path[i], path[i + 1])) for i in range(len(path) - 1)}
    width, height = 760, 470
    pad_x, pad_y = 85, 65

    lats = [loc["latitude"] for loc in locations]
    lons = [loc["longitude"] for loc in locations]
    min_lat, max_lat = min(lats), max(lats)
    min_lon, max_lon = min(lons), max(lons)
    lat_span = (max_lat - min_lat) or 0.1
    lon_span = (max_lon - min_lon) or 0.1

    def project(lat, lon):
        x = pad_x + ((lon - min_lon) / lon_span) * (width - 2 * pad_x)
        y = height - pad_y - ((lat - min_lat) / lat_span) * (height - 2 * pad_y)
        return round(x, 1), round(y, 1)

    pts = {loc["name"]: project(loc["latitude"], loc["longitude"]) for loc in locations}

    edge_svg = []
    # Draw open & blocked roads first, then active route edges on top
    ordered_roads = sorted(roads, key=lambda r: frozenset((r["a"], r["b"])) in route_pairs)
    for r in ordered_roads:
        a, b = r["a"], r["b"]
        if a not in pts or b not in pts:
            continue
        x1, y1 = pts[a]
        x2, y2 = pts[b]
        mx, my = round((x1 + x2) / 2, 1), round((y1 + y2) / 2, 1)
        pair = frozenset((a, b))
        on_route = pair in route_pairs and not r["blocked"]
        if on_route:
            stroke, sw, dash = "#16a34a", "4.5", ""
            state_txt = "Active route"
            edge_svg.append(
                f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' "
                f"stroke='#bbf7d0' stroke-width='11' stroke-linecap='round'/>"
            )
        elif r["blocked"]:
            stroke, sw, dash = "#ef4444", "2.6", "stroke-dasharray='7 5'"
            state_txt = "BLOCKED"
        else:
            stroke, sw, dash = "#cbd5e1", "2.4", ""
            state_txt = "Open"

        tip = html.escape(f"{a} ↔ {b} • {r['distance_km']:g} km ({state_txt})")
        extra_cls = "route-flow" if on_route else "road-line"
        flow_overlay = (
            f"<line class='route-pulse' x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' "
            f"stroke='#dcfce7' stroke-width='2.2' stroke-dasharray='10 8' stroke-linecap='round' pointer-events='none'/>"
            if on_route else ""
        )
        edge_svg.append(
            f"<g class='edge-group inspectable' data-info='{tip}'>"
            f"<line class='{extra_cls}' x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' "
            f"stroke='{stroke}' stroke-width='{sw}' stroke-linecap='round' {dash}/>"
            f"{flow_overlay}"
            f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='transparent' stroke-width='16'>"
            f"<title>{tip}</title></line>"
            f"<rect x='{mx - 19}' y='{my - 9}' width='38' height='18' rx='9' fill='#ffffff' "
            f"stroke='{'#fca5a5' if r['blocked'] else ('#86efac' if on_route else '#e2e8f0')}' stroke-width='1'/>"
            f"<text x='{mx}' y='{my + 3.5}' text-anchor='middle' font-size='10' font-weight='600' "
            f"fill='{'#b91c1c' if r['blocked'] else ('#15803d' if on_route else '#475569')}'>"
            f"{r['distance_km']:g} km</text>"
            f"</g>"
        )
        if r["blocked"]:
            edge_svg.append(
                f"<circle cx='{mx}' cy='{my - 14}' r='7' fill='#ef4444'/>"
                f"<text x='{mx}' y='{my - 10.5}' text-anchor='middle' font-size='9.5' font-weight='700' fill='#ffffff'>✕</text>"
            )

    label_offsets = {
        "Railway Station": (-28, -36),
        "Central Market": (28, -28),
        "Old Town": (0, 20),
        "Hub": (0, 22),
    }

    node_svg = []
    for loc in locations:
        name = loc["name"]
        x, y = pts[name]
        is_hub = loc.get("is_hub")
        is_dest = destination and name == destination
        on_path = name in path
        if is_hub:
            fill, ring, rad = "#f59e0b", "#fef3c7", 14
            role = "Distribution Hub"
        elif is_dest:
            fill, ring, rad = "#16a34a", "#bbf7d0", 13
            role = "Destination"
        elif on_path:
            fill, ring, rad = "#22c55e", "#dcfce7", 11
            role = "Route Stop"
        else:
            fill, ring, rad = "#2563eb", "#dbeafe", 10
            role = "Delivery Stop"

        safe_name = html.escape(name)
        tip = html.escape(f"{name} ({role}) • {loc['latitude']:.4f}, {loc['longitude']:.4f}")
        pulse = (
            f"<circle cx='{x}' cy='{y}' r='{rad + 7}' fill='none' stroke='{fill}' "
            f"stroke-width='2' stroke-opacity='0.45' class='pulse-ring'/>"
            if (is_hub or is_dest) else ""
        )
        label_w = max(68, len(name) * 6.8 + 16)
        dx, dy = label_offsets.get(name, (0, -(rad + 24)))
        lx = min(max(x + dx, label_w / 2 + 8), width - label_w / 2 - 8)
        ly = min(max(y + dy, 8), height - 26)
        node_svg.append(
            f"<g class='node-group inspectable' data-info='{tip}'>"
            f"{pulse}"
            f"<circle cx='{x}' cy='{y}' r='{rad + 3}' fill='{ring}'/>"
            f"<circle cx='{x}' cy='{y}' r='{rad}' fill='{fill}' stroke='#ffffff' stroke-width='2.5'>"
            f"<title>{tip}</title></circle>"
            f"<rect x='{lx - label_w / 2:.1f}' y='{ly:.1f}' width='{label_w:.1f}' height='20' rx='6' "
            f"fill='#ffffff' stroke='#e2e8f0' stroke-width='1'/>"
            f"<text x='{lx:.1f}' y='{ly + 13.5:.1f}' text-anchor='middle' font-size='11' font-weight='700' "
            f"fill='#0f172a'>{safe_name}</text>"
            f"</g>"
        )

    blocked_count = sum(1 for r in roads if r.get("blocked"))
    route_banner = (
        f"<span style='color:#15803d;font-weight:600;'>Active path: {' → '.join(html.escape(n) for n in path)}</span>"
        if path else
        "<span style='color:#64748b;'>Click any stop or road to inspect • Calculate a route to highlight shortest path</span>"
    )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8"/>
<style>
  body {{ margin:0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: transparent; }}
  .net-card {{
    background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
    border: 1px solid #cbd5e1; border-radius: 14px; overflow: hidden;
    box-shadow: 0 2px 12px rgba(15, 23, 42, 0.08);
  }}
  .net-top {{
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;
    padding: 10px 14px; background: #ffffff; border-bottom: 1px solid #e2e8f0; font-size: 12.5px;
  }}
  .net-controls {{ display: flex; gap: 6px; align-items: center; }}
  .zoom-btn {{
    background: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 6px; padding: 2px 8px;
    font-size: 11.5px; font-weight: 600; color: #0f172a; cursor: pointer;
  }}
  .zoom-btn:hover {{ background: #e2e8f0; }}
  .net-legend {{ display: flex; gap: 12px; align-items: center; flex-wrap: wrap; color: #475569; font-size: 11.5px; }}
  .dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; margin-right: 4px; }}
  .svg-wrap {{ overflow: auto; max-height: 430px; }}
  .net-svg {{ width: 100%; height: auto; display: block; transform-origin: center center; transition: transform 0.18s ease; }}
  .inspectable {{ cursor: pointer; }}
  .node-group:hover circle {{ filter: brightness(1.08); }}
  .edge-group:hover line.road-line {{ stroke: #64748b; stroke-width: 3.5; }}
  .route-pulse {{ animation: dashFlow 1.2s linear infinite; }}
  .pulse-ring {{ transform-box: fill-box; transform-origin: center; animation: pulse 2.2s ease-in-out infinite; }}
  .net-inspector {{
    padding: 8px 14px; background: #0f172a; color: #e2e8f0; font-size: 12px;
    display: flex; justify-content: space-between; align-items: center;
  }}
  @keyframes dashFlow {{ to {{ stroke-dashoffset: -18; }} }}
  @keyframes pulse {{ 0%, 100% {{ transform: scale(1); opacity: 0.6; }} 50% {{ transform: scale(1.14); opacity: 0.2; }} }}
</style>
</head>
<body>
  <div class="net-card">
    <div class="net-top">
      <div>{route_banner}</div>
      <div class="net-controls">
        <div class="net-legend">
          <span><i class="dot" style="background:#f59e0b;"></i>Hub</span>
          <span><i class="dot" style="background:#2563eb;"></i>Stop</span>
          <span><i class="dot" style="background:#16a34a;"></i>Route</span>
          <span><i class="dot" style="background:#ef4444;"></i>Blocked ({blocked_count})</span>
        </div>
        <button class="zoom-btn" onclick="setZoom(1.15)">+</button>
        <button class="zoom-btn" onclick="setZoom(0.87)">−</button>
        <button class="zoom-btn" onclick="resetZoom()">Reset</button>
      </div>
    </div>
    <div class="svg-wrap">
      <svg id="netSvg" class="net-svg" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">
            <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#eef2f7" stroke-width="1"/>
          </pattern>
        </defs>
        <rect width="{width}" height="{height}" fill="url(#grid)"/>
        {''.join(edge_svg)}
        {''.join(node_svg)}
      </svg>
    </div>
    <div class="net-inspector">
      <span id="inspectorText">Tip: Click any stop or road on the map to inspect its details.</span>
      <span id="zoomLabel" style="color:#93c5fd;font-weight:600;">100%</span>
    </div>
  </div>
  <script>
    let zoom = 1.0;
    const svg = document.getElementById('netSvg');
    const zoomLabel = document.getElementById('zoomLabel');
    const inspector = document.getElementById('inspectorText');
    function applyZoom() {{
      svg.style.transform = 'scale(' + zoom.toFixed(2) + ')';
      zoomLabel.textContent = Math.round(zoom * 100) + '%';
    }}
    function setZoom(factor) {{
      zoom = Math.min(2.0, Math.max(0.75, zoom * factor));
      applyZoom();
    }}
    function resetZoom() {{
      zoom = 1.0;
      applyZoom();
    }}
    document.querySelectorAll('.inspectable').forEach(el => {{
      el.addEventListener('click', () => {{
        inspector.textContent = el.getAttribute('data-info');
      }});
    }});
  </script>
</body>
</html>"""
