"""SQLite storage (Feature 5). Plain sqlite3, no ORM.

All functions take an open connection `conn` so the caller controls the
transaction. Use `session(db_path)` to get a connection that commits on
success and rolls back on any error.
"""
import json
import os
import sqlite3
from contextlib import contextmanager

from package_manager import Package

DEFAULT_DB_PATH = os.environ.get(
    "DELIVERY_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "delivery.db")
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS packages (
    package_id     TEXT PRIMARY KEY,
    customer_name  TEXT NOT NULL,
    address        TEXT NOT NULL,
    address_key    TEXT NOT NULL,
    latitude       REAL NOT NULL,
    longitude      REAL NOT NULL,
    node           TEXT NOT NULL,
    priority       INTEGER NOT NULL CHECK (priority BETWEEN 1 AND 5),
    deadline       TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'PENDING'
                   CHECK (status IN ('PENDING','IN_TRANSIT','DELIVERED','FAILED','NO_ROUTE')),
    route_path     TEXT,
    route_distance REAL,
    driver_name    TEXT,
    vehicle_id     TEXT,
    created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_packages_address ON packages(address_key);

CREATE TABLE IF NOT EXISTS blocked_roads (
    node_a TEXT NOT NULL,
    node_b TEXT NOT NULL,
    PRIMARY KEY (node_a, node_b),
    CHECK (node_a < node_b)
);
"""


def connect(db_path=None):
    conn = sqlite3.connect(db_path or DEFAULT_DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path=None):
    """Create the tables if they do not exist yet and migrate optional columns."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(packages)").fetchall()}
        for col in ("driver_name", "vehicle_id"):
            if col not in cols:
                conn.execute(f"ALTER TABLE packages ADD COLUMN {col} TEXT")
        conn.commit()
    finally:
        conn.close()


@contextmanager
def session(db_path=None):
    """Open a connection; commit if the block succeeds, roll back if it raises."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------- packages ----------

def _row_to_package(row):
    return Package(
        package_id=row["package_id"],
        customer_name=row["customer_name"],
        address=row["address"],
        address_key=row["address_key"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        node=row["node"],
        priority=row["priority"],
        deadline=row["deadline"],
        status=row["status"],
        route_path=json.loads(row["route_path"]) if row["route_path"] is not None else None,
        route_distance=row["route_distance"],
        driver_name=row["driver_name"] if "driver_name" in row.keys() else None,
        vehicle_id=row["vehicle_id"] if "vehicle_id" in row.keys() else None,
    )


def insert_package(conn, p):
    """Insert a Package. Uses parameterised SQL (no string formatting)."""
    conn.execute(
        """INSERT INTO packages (package_id, customer_name, address, address_key, latitude,
                                 longitude, node, priority, deadline, status, driver_name, vehicle_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (p.package_id, p.customer_name, p.address, p.address_key, p.latitude,
         p.longitude, p.node, p.priority, p.deadline, p.status, p.driver_name, p.vehicle_id),
    )


def get_package(conn, package_id):
    """Primary-key lookup (B-tree index, O(log n)). Returns Package or None."""
    row = conn.execute("SELECT * FROM packages WHERE package_id = ?", (package_id,)).fetchone()
    return _row_to_package(row) if row else None


def list_packages(conn):
    """All packages in insertion order."""
    rows = conn.execute("SELECT * FROM packages ORDER BY rowid").fetchall()
    return [_row_to_package(r) for r in rows]


def update_status(conn, package_id, status):
    conn.execute("UPDATE packages SET status = ? WHERE package_id = ?", (status, package_id))


def update_assignment(conn, package_id, driver_name, vehicle_id):
    conn.execute(
        "UPDATE packages SET driver_name = ?, vehicle_id = ? WHERE package_id = ?",
        (driver_name, vehicle_id, package_id),
    )


def delete_package(conn, package_id):
    cur = conn.execute("DELETE FROM packages WHERE package_id = ?", (package_id,))
    return cur.rowcount > 0


def save_route(conn, package_id, path, distance, status):
    """Store the calculated route. An unreachable route is stored as [] with distance NULL."""
    conn.execute(
        "UPDATE packages SET route_path = ?, route_distance = ?, status = ? WHERE package_id = ?",
        (json.dumps(path), distance, status, package_id),
    )


def count_by_status(conn):
    rows = conn.execute("SELECT status, COUNT(*) AS n FROM packages GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


def clear_packages(conn):
    conn.execute("DELETE FROM packages")


# ---------- blocked roads ----------

def list_blocked(conn):
    rows = conn.execute("SELECT node_a, node_b FROM blocked_roads ORDER BY node_a, node_b").fetchall()
    return [(r["node_a"], r["node_b"]) for r in rows]


def block_road(conn, key):
    """Store a blocked road. The pair is sorted here, so A-B and B-A are the same road.

    Blocking twice is harmless (the primary key makes the second insert a no-op).
    """
    a, b = sorted(key)
    conn.execute("INSERT OR IGNORE INTO blocked_roads (node_a, node_b) VALUES (?, ?)", (a, b))


def unblock_road(conn, key):
    a, b = sorted(key)
    conn.execute("DELETE FROM blocked_roads WHERE node_a = ? AND node_b = ?", (a, b))


def clear_blocked(conn):
    conn.execute("DELETE FROM blocked_roads")
