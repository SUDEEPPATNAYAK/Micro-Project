# Phase 1 Plan: Mini Amazon-Style Delivery Route Planner

## 1. Architecture

```
 Streamlit (frontend.py)
        |  HTTP/JSON (requests)
        v
 FastAPI (app.py)  <-- Pydantic validation (models.py)
        |
        +--> package_manager.py  (sorting, searching, business rules)
        +--> address_resolver.py (address -> lat/lon -> nearest graph node)
        +--> road_graph.py       (NetworkX graph, blocked roads)
        +--> route_planner.py    (Dijkstra, route result objects)
        +--> database.py         (SQLite via sqlite3)
        +--> data/sample_data.py (locations, roads, sample addresses/packages)
```

Rules that keep it simple:
- Only `app.py` is the entry point for data. The frontend never touches SQLite or NetworkX state directly; it calls the API.
- Core modules (`address_resolver`, `road_graph`, `route_planner`, `package_manager`) are plain Python with no FastAPI/Streamlit imports, so pytest can test them directly.
- Blocked roads are stored in SQLite (table `blocked_roads`) so the graph is rebuilt consistently on every request.

### Final structure

```
mini_amazon_delivery/
  app.py               FastAPI app and endpoints
  frontend.py          Streamlit dashboard (5 sections)
  database.py          SQLite connection, schema, CRUD
  models.py            Pydantic request/response models, enums
  address_resolver.py  sample lookup, optional geopy, optional H3
  road_graph.py        build graph, block/unblock roads, draw graph/map
  route_planner.py     Dijkstra wrapper, unreachable handling
  package_manager.py   sort, binary search, duplicate/status rules
  requirements.txt
  README.md
  PROJECT_PROGRESS.md
  tests/ test_routes.py  test_packages.py  test_api.py
  data/ sample_data.py
```

## 2. How the six features connect

1. **Address Resolution** turns the typed address into lat/lon and a graph node (the delivery destination). It rejects unknown addresses with a clear error.
2. **Road Graph** holds those nodes (hub plus 7 locations) and weighted roads (km). Blocked roads are removed when the working graph is built.
3. **Route Planning** runs Dijkstra from the Hub to the package's destination node on that graph. It returns path and distance, or "no route".
4. **Sorting and Searching** orders packages (priority, then deadline, then package ID) and finds a package by ID.
5. **API and Database** expose and persist all of the above: packages, status, route path and distance.
6. **Testing** (pytest) verifies each rule through the core modules and through the API.

Data flow for one package: Add Package -> resolve address -> validate/duplicate check -> insert (PENDING) -> Route Planner calls `POST /packages/{id}/route` -> graph built with blocked roads -> Dijkstra -> route stored -> status update to DELIVERED/FAILED.

## 3. Database schema (SQLite)

```sql
CREATE TABLE packages (
  package_id      TEXT PRIMARY KEY,            -- e.g. 'PKG001'
  customer_name   TEXT NOT NULL,
  address         TEXT NOT NULL,               -- as entered
  address_key     TEXT NOT NULL,               -- normalized (lowercase, trimmed) for duplicate checks
  latitude        REAL NOT NULL,
  longitude       REAL NOT NULL,
  node            TEXT NOT NULL,               -- nearest graph node
  priority        INTEGER NOT NULL CHECK (priority BETWEEN 1 AND 5),  -- 1 = highest
  deadline        TEXT NOT NULL,               -- ISO 8601 datetime
  status          TEXT NOT NULL DEFAULT 'PENDING'
                  CHECK (status IN ('PENDING','IN_TRANSIT','DELIVERED','FAILED','NO_ROUTE')),
  route_path      TEXT,                        -- JSON list of nodes, NULL until calculated
  route_distance  REAL,                        -- km, NULL if no route
  created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_packages_address ON packages(address_key);

CREATE TABLE blocked_roads (
  node_a TEXT NOT NULL,
  node_b TEXT NOT NULL,
  PRIMARY KEY (node_a, node_b)                 -- stored with node_a < node_b (undirected)
);
```

Locations and roads live in `data/sample_data.py` (fictional, fixed), not in the database, because they are static reference data for this project.

### Validation rules
- `package_id`: unique, 3 to 20 chars, letters/digits/hyphen. Duplicate -> 409.
- **Duplicate address rule:** a new package is rejected (409) if an undelivered package (not DELIVERED) already exists with the same customer name and same normalized address. Different customers at the same address are allowed (shared buildings).
- Priority 1 to 5. Deadline must be a valid ISO datetime.
- Unknown/invalid address -> 422 with a message listing that it is not recognised.
- Status transitions: PENDING -> IN_TRANSIT/DELIVERED/FAILED; IN_TRANSIT -> DELIVERED/FAILED; FAILED -> PENDING (retry). DELIVERED is final. A package with no route cannot be set to DELIVERED (409).

## 4. API design

| Method | Path | Purpose | Success | Errors |
|---|---|---|---|---|
| POST | /packages | Add package | 201 | 409 duplicate, 422 invalid/unknown address |
| GET | /packages?sort_by=priority\|deadline | List all (sorted) | 200 | 422 bad sort key |
| GET | /packages/{id} | Get one (search by ID) | 200 | 404 unknown package |
| PATCH | /packages/{id}/status | Update status | 200 | 404, 409 illegal transition |
| POST | /packages/{id}/route | Calculate route (Dijkstra) and save | 200 | 404; if unreachable returns 200 with `reachable=false`, status NO_ROUTE |
| GET | /packages/{id}/route | Retrieve stored route info | 200 | 404 no package, 404 route not calculated |
| GET | /locations | Nodes with lat/lon | 200 | |
| GET | /roads | Edges with weights and blocked flag | 200 | |
| POST | /roads/block | Block a road `{a, b}` | 200 | 404 road doesn't exist |
| POST | /roads/unblock | Unblock a road | 200 | 404 |
| GET | /stats | Dashboard counts | 200 | |
| POST | /demo/reset | Reload sample data (for demos/tests) | 200 | |

## 5. Data structures and algorithms

| Need | Structure / algorithm | Time | Space |
|---|---|---|---|
| Road network | NetworkX undirected weighted `Graph` (adjacency dict) | build O(V+E) | O(V+E) |
| Blocked roads | Remove edges from a *copy* of the graph; set of blocked pairs | O(B) | O(E) |
| Shortest path | Dijkstra with a binary heap (`nx.dijkstra_path`) | O((V+E) log V) | O(V) |
| Sort packages | Python `sorted()` (Timsort), key `(priority, deadline, package_id)` | O(n log n) | O(n) |
| Equal priority | Tie-break by deadline, then package_id, so output is deterministic | same | same |
| Search by ID | Sort by ID, then binary search (`bisect`); DB uses the primary-key index | O(log n) after O(n log n) sort; DB lookup O(log n) | O(1) |
| Address lookup | Dict keyed by normalized address | O(1) average | O(A) |
| Nearest node (geocoded address) | Haversine over all nodes | O(V) | O(1) |

**Dijkstra vs OR-Tools VRP.** Dijkstra finds the cheapest path between two points in a weighted graph with non-negative weights. That is exactly our question: Hub to one destination. OR-Tools VRP solves a different problem: given many stops, several vehicles, capacities and time windows, decide which vehicle visits which stops in what order. It builds on shortest-path distances, is NP-hard and solved heuristically. For this micro-project we implement Dijkstra only and mention VRP as future work.

## 6. Sample data (to be created in Phase 2)
- 8 nodes: Hub, Central Market, Tech Park, Lakeside, Old Town, Railway Station, University, Airport Road, each with lat/lon (Bengaluru-area coordinates).
- ~12 weighted roads, chosen so that blocking one road forces a longer alternative, and so that blocking two roads isolates a node (to demo "no route").
- ~10 sample addresses mapped to nodes; ~5 sample packages, including two with the same priority.

## 7. Test plan mapping

| # | Case | Where tested | Expected |
|---|---|---|---|
| 1 | Road blocked | test_routes | route recalculated, longer distance; or no route |
| 2 | Unknown package | test_packages, test_api | 404 / clear error |
| 3 | No route | test_routes, test_api | `reachable=false`, status NO_ROUTE, no crash |
| 4 | Duplicate address | test_packages, test_api | 409 per rule above |
| 5 | Equal priorities | test_packages | identical order every run (tie-break) |
| 6 | Invalid address | test_packages, test_api | 422 with message |
| 7 | Successful delivery | test_api | status DELIVERED |

## 8. Dependencies (kept minimal)
fastapi, uvicorn, streamlit, networkx, requests, pytest, httpx (FastAPI TestClient), matplotlib (graph drawing). Optional: geopy, folium, h3. Folium maps are shown through `streamlit.components.v1.html`, so `streamlit-folium` is not needed.

## 9. Development checklist
- [x] Phase 1: plan, schema, API, algorithms, checklist
- [x] Phase 2: sample_data, address_resolver, road_graph, route_planner, package_manager + quick checks
- [~] Phase 3: database, service layer, models, app.py written; database/service tested; HTTP tests not yet run (FastAPI missing)
- [~] Phase 4: frontend.py + ui_helpers.py written; helpers tested; pages checked only with a stand-in for Streamlit
- [~] Phase 5: integration_check.py written; must be run on a machine with fastapi + streamlit installed, then fix any errors
- [ ] Phase 6: full pytest suite for all 7 cases
- [ ] Phase 7: README, diagrams, Big-O, API docs, test evidence, viva Q&A
