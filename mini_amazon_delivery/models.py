"""Pydantic request and response models for the API (Feature 5).

Requests are checked here for type (e.g. priority must be a real integer);
value rules (ranges, address, duplicates) are checked in package_manager.py,
so they behave the same with or without the API.
"""
from typing import List, Optional

from pydantic import BaseModel, Field, StrictInt


# ---------- requests ----------

class PackageCreate(BaseModel):
    package_id: str = Field(..., examples=["PKG010"])
    customer_name: str = Field(..., examples=["Asha Rao"])
    address: str = Field(..., examples=["12 Market Street, Central Market"])
    priority: StrictInt = Field(..., description="1 (most urgent) to 5", examples=[2])
    deadline: str = Field(..., description="ISO 8601 date-time", examples=["2026-12-20T18:00:00"])


class StatusUpdate(BaseModel):
    status: str = Field(..., examples=["DELIVERED"])
    driver_name: Optional[str] = Field(None, examples=["Ramesh K"])
    vehicle_id: Optional[str] = Field(None, examples=["KA-01-DL-4021"])


class AssignmentUpdate(BaseModel):
    driver_name: Optional[str] = Field(None, examples=["Ramesh K"])
    vehicle_id: Optional[str] = Field(None, examples=["KA-01-DL-4021"])


class BatchRouteRequest(BaseModel):
    package_ids: Optional[List[str]] = Field(None, description="Packages to include; defaults to all PENDING packages.")


class RoadRequest(BaseModel):
    a: str = Field(..., examples=["Central Market"])
    b: str = Field(..., examples=["Tech Park"])


# ---------- responses ----------

class PackageOut(BaseModel):
    package_id: str
    customer_name: str
    address: str
    latitude: float
    longitude: float
    node: str
    priority: int
    deadline: str
    status: str
    route_path: Optional[List[str]] = None
    route_distance: Optional[float] = None
    driver_name: Optional[str] = None
    vehicle_id: Optional[str] = None


class DeletePackageOut(BaseModel):
    deleted: bool
    package_id: str


class BatchLegOut(BaseModel):
    from_stop: str
    to_stop: str
    path: List[str]
    distance_km: float


class BatchRouteOut(BaseModel):
    source: str
    package_ids: List[str]
    stop_order: List[str]
    full_path: List[str]
    total_distance_km: float
    legs: List[BatchLegOut]
    unreachable_stops: List[str]
    message: str


class RouteOut(BaseModel):
    package_id: str
    source: str
    destination: str
    reachable: bool
    path: List[str]
    distance_km: Optional[float] = None
    message: str
    status: str
    blocked_roads: List[List[str]]


class StatsOut(BaseModel):
    total: int
    pending: int
    in_transit: int
    delivered: int
    failed: int
    no_route: int
    failed_or_unavailable: int


class LocationOut(BaseModel):
    name: str
    latitude: float
    longitude: float
    is_hub: bool


class RoadOut(BaseModel):
    a: str
    b: str
    distance_km: float
    blocked: bool


class RoadChangeOut(BaseModel):
    blocked_roads: List[List[str]]
    routes_recalculated: int


class SampleAddressOut(BaseModel):
    address: str
    latitude: float
    longitude: float
    node: str
