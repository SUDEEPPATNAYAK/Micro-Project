"""FastAPI backend (Feature 5). Run with:  uvicorn app:app --reload

Endpoints only translate HTTP <-> service.py calls; the rules live in service.py
and package_manager.py. Domain errors are turned into HTTP status codes by the
handlers registered in create_app().
"""
from typing import List, Optional

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse

import database as db
import service
from address_resolver import AddressError
from models import (
    AssignmentUpdate, BatchRouteOut, BatchRouteRequest, DeletePackageOut,
    LocationOut, PackageCreate, PackageOut, RoadChangeOut, RoadOut, RoadRequest,
    RouteOut, SampleAddressOut, StatsOut, StatusUpdate,
)
from package_manager import (
    DuplicatePackageError, InvalidStatusTransition, PackageNotFoundError, PackageValidationError,
)
from road_graph import RoadError

# exception class -> HTTP status code
ERROR_STATUS = {
    AddressError: 422,
    PackageValidationError: 422,
    DuplicatePackageError: 409,
    InvalidStatusTransition: 409,
    PackageNotFoundError: 404,
    service.RouteNotCalculatedError: 404,
    RoadError: 404,
}


def _error_handler(status_code):
    async def handler(request, exc):
        return JSONResponse(status_code=status_code, content={"detail": str(exc)})
    return handler


def create_app(db_path=None, seed=True):
    """Build the API. `db_path` selects the SQLite file; `seed` loads sample packages
    when the database is empty."""
    path = db_path or db.DEFAULT_DB_PATH
    db.init_db(path)
    if seed:
        with db.session(path) as conn:
            service.seed_if_empty(conn)

    app = FastAPI(title="Mini Delivery Route Planner API", version="1.0")
    for exc_class, status_code in ERROR_STATUS.items():
        app.add_exception_handler(exc_class, _error_handler(status_code))

    @app.get("/")
    def health():
        return {"status": "ok"}

    # ----- packages -----

    @app.post("/packages", status_code=201, response_model=PackageOut)
    def add_package(body: PackageCreate):
        with db.session(path) as conn:
            return service.add_package(conn, body.package_id, body.customer_name, body.address,
                                       body.priority, body.deadline)

    @app.get("/packages", response_model=List[PackageOut])
    def list_packages(sort_by: Optional[str] = Query(None, description="priority or deadline")):
        with db.session(path) as conn:
            return service.list_all(conn, sort_by)

    @app.get("/packages/{package_id}", response_model=PackageOut)
    def get_package(package_id: str):
        with db.session(path) as conn:
            return service.get_one(conn, package_id)

    @app.patch("/packages/{package_id}/status", response_model=PackageOut)
    def update_status(package_id: str, body: StatusUpdate):
        with db.session(path) as conn:
            return service.set_status(
                conn, package_id, body.status,
                driver_name=body.driver_name, vehicle_id=body.vehicle_id,
            )

    @app.patch("/packages/{package_id}/assign", response_model=PackageOut)
    def assign_driver(package_id: str, body: AssignmentUpdate):
        with db.session(path) as conn:
            return service.assign_driver(conn, package_id, body.driver_name, body.vehicle_id)

    @app.delete("/packages/{package_id}", response_model=DeletePackageOut)
    def delete_package(package_id: str):
        with db.session(path) as conn:
            return service.delete_package(conn, package_id)

    # ----- routes -----

    @app.post("/routes/batch", response_model=BatchRouteOut)
    def batch_route(body: Optional[BatchRouteRequest] = None):
        with db.session(path) as conn:
            return service.plan_batch_route(conn, body.package_ids if body else None)

    @app.post("/packages/{package_id}/route", response_model=RouteOut)
    def calculate_route(package_id: str):
        with db.session(path) as conn:
            return service.calculate_route(conn, package_id)

    @app.get("/packages/{package_id}/route", response_model=RouteOut)
    def get_route(package_id: str):
        with db.session(path) as conn:
            return service.get_route(conn, package_id)

    # ----- map data and road blocking -----

    @app.get("/locations", response_model=List[LocationOut])
    def locations():
        return service.get_locations()

    @app.get("/addresses", response_model=List[SampleAddressOut])
    def addresses():
        return service.get_sample_addresses()

    @app.get("/roads", response_model=List[RoadOut])
    def roads():
        with db.session(path) as conn:
            return service.get_roads(conn)

    @app.post("/roads/block", response_model=RoadChangeOut)
    def block_road(body: RoadRequest):
        with db.session(path) as conn:
            return service.block_road(conn, body.a, body.b)

    @app.post("/roads/unblock", response_model=RoadChangeOut)
    def unblock_road(body: RoadRequest):
        with db.session(path) as conn:
            return service.unblock_road(conn, body.a, body.b)

    # ----- dashboard and demo -----

    @app.get("/stats", response_model=StatsOut)
    def stats():
        with db.session(path) as conn:
            return service.get_stats(conn)

    @app.post("/demo/reset")
    def demo_reset():
        with db.session(path) as conn:
            return service.reset_demo(conn)

    return app


app = create_app()
