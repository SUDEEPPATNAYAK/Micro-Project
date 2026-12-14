# PROJECT_PROGRESS

**Project:** Mini Amazon-Style Delivery Route Planner
**Last updated:** Phase 7 complete (2026-12-11)

## Completed features
- **Feature 1 (address resolution):** Predefined sample addresses with $O(1)$ normalized lookup, format validation, Haversine nearest-node lookup, optional `geopy` Nominatim geocoding, and optional `h3` cell tagging (`folium`, `geopy`, `h3` installed and verified).
- **Feature 2 (road graph):** 8 Bengaluru-area locations, 12 weighted undirected roads, persistent blocked roads, upgraded Matplotlib diagram (`draw_graph`).
- **Feature 3 (route planning):** Dijkstra shortest path (`plan_route`), graceful unreachable handling (`NO_ROUTE`), automatic open-route recalculation on road block/unblock, plus Multi-Stop Batch Tour (`plan_batch_tour`) using exact/2-opt TSP over Dijkstra distances.
- **Feature 4 (sorting, searching & rules):** Deterministic priority/deadline Timsort, binary search (`bisect_left`) by ID, duplicate address/ID rejection, driver/vehicle assignment (`driver_name`, `vehicle_id`), single-package delete, and strict status transition rules.
- **Feature 5 (API & database):** SQLite persistence with `CHECK` constraints, schema migration for driver/vehicle columns, `service.py` transaction workflows, and 17 FastAPI REST endpoints.
- **Feature 6 (testing):** All 7 required cases plus batch routing, driver assignment, package delete, and UI helpers verified across 95 pytest tests and 17 live integration checks.
- **Feature 7 (frontend & final deliverables):** Polished dark-navy/blue Streamlit Logistics Operations Console (`frontend.py`, `ui_helpers.py`), interactive click-to-inspect SVG network map, Folium street map, SLA urgency highlights, CSV import/export, updated `README.md` with Viva Q&A, and PDF documentation.

## Files in project (`C:\Users\sony\Downloads\WB-MP\mini_amazon_delivery`)
- Docs: `PHASE1_PLAN.md`, `PROJECT_PROGRESS.md`, `README.md`, `requirements.txt`
- Core: `data/sample_data.py`, `address_resolver.py`, `road_graph.py`, `route_planner.py`, `package_manager.py`
- API & DB: `database.py`, `service.py`, `models.py`, `app.py`
- Frontend: `ui_helpers.py`, `frontend.py`
- Integration: `integration_check.py`
- Tests: `tests/test_routes.py`, `tests/test_packages.py`, `tests/test_service.py`, `tests/test_api.py`, `tests/test_ui_helpers.py`, `tests/test_integration_check.py`, `conftest.py`

## Current implementation status
| Phase | Status |
|---|---|
| 1 Planning | Done |
| 2 Core logic | Done & verified |
| 3 Database and API | Done & verified (`app.py`, `models.py`, `service.py`, `database.py`) |
| 4 Frontend | Done & upgraded (`frontend.py`, `ui_helpers.py`, `road_graph.py`) |
| 5 Integration | Done (`integration_check.py`: 17 passed, 0 failed, 0 skipped) |
| 6 Testing | Done (`pytest -v`: 95 passed, 0 failed, 0 skipped) |
| 7 Final deliverables | Done (`README.md`, `PROJECT_PROGRESS.md`, Viva Q&A, PDF guide) |

## Verification evidence
- `pytest -v` -> **95 passed** (0 failed, 0 skipped)
- `python integration_check.py` -> **17 passed, 0 failed, 0 skipped** (live `uvicorn` + headless Streamlit `AppTest` across all 5 pages)

## Key decisions
- Moved active project to clean root folder `C:\Users\sony\Downloads\WB-MP\mini_amazon_delivery`, keeping `venv\` strictly for Python packages.
- Frontend communicates strictly through `ui_helpers.ApiClient` over REST/JSON (never touches SQLite directly).
- Duplicate address = same customer + same normalized address + undelivered package.
- Blocked roads persist in SQLite (`node_a < node_b`); blocking/unblocking recalculates `PENDING` and `NO_ROUTE` packages while preserving `IN_TRANSIT`, `DELIVERED`, and `FAILED` routes.
- Multi-stop batch tour uses exact permutation search for $\le 7$ stops and nearest-neighbor + 2-opt for larger sets on top of Dijkstra shortest-path distances.
