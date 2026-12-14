# Mini Amazon-Style Delivery Route Planner

Full-stack logistics route planner and operations console built with **FastAPI**, **SQLite**, **NetworkX**, and **Streamlit** (`folium`, `geopy`, and `h3` enabled).

**Status:** All 7 phases complete and verified (**95 passed** in `pytest -v`, **17 passed** in `integration_check.py`).

---

## Architecture

```
 Streamlit Operations Console (frontend.py + ui_helpers.py)
        |  HTTP/JSON (ApiClient)
        v
 FastAPI REST API (app.py + models.py)
        |
        +--> service.py          (transactions, auto-rerouting, batch tours)
        +--> package_manager.py  (Timsort, bisect search, duplicate/status rules)
        +--> address_resolver.py (normalization, O(1) lookup, geopy, Haversine, H3)
        +--> road_graph.py       (NetworkX graph, blocked roads, Matplotlib diagram)
        +--> route_planner.py    (Dijkstra shortest path & multi-stop TSP tour)
        +--> database.py         (SQLite persistence & schema migration)
        +--> data/sample_data.py (8 stops, 12 weighted roads, 10 addresses, 5 demo pkgs)
```

---

## Setup & Run

From `C:\Users\sony\Downloads\WB-MP\mini_amazon_delivery`:

```powershell
# 1. Install dependencies (if using a fresh environment)
..\venv\Scripts\pip.exe install -r requirements.txt

# 2. Run all automated tests & end-to-end integration check
..\venv\Scripts\python.exe -m pytest -v
..\venv\Scripts\python.exe integration_check.py

# 3. Terminal 1: Start FastAPI backend (http://127.0.0.1:8000/docs)
..\venv\Scripts\uvicorn.exe app:app --reload

# 4. Terminal 2: Start Streamlit frontend (http://localhost:8501)
..\venv\Scripts\streamlit.exe run frontend.py
```

Set `DELIVERY_DB` to override the SQLite file path, `DELIVERY_API_URL` to point the frontend at another API host, and `DELIVERY_USE_GEOCODER=1` to enable online Nominatim geocoding via `geopy`.

---

## Data Structures & Big-O Complexity

| Operation | Structure / Algorithm | Time | Space |
|---|---|---|---|
| Road network | NetworkX undirected weighted `Graph` | $O(V + E)$ build | $O(V + E)$ |
| Blocked roads | Edge removal on fresh copy from sorted pair set | $O(B)$ | $O(E)$ |
| Single shortest path | Dijkstra with binary min-heap (`single_source_dijkstra`) | $O((V + E)\log V)$ | $O(V)$ |
| Multi-stop batch tour | Exact TSP ($\le 7$ stops) / Nearest-neighbor + 2-opt over Dijkstra matrix | $O(k!)$ for $k \le 7$ | $O(k^2)$ |
| Sort packages | Timsort keyed by `(priority, deadline, package_id)` | $O(n \log n)$ | $O(n)$ |
| Search by ID | `bisect_left` on sorted list / SQLite PK B-tree | $O(\log n)$ | $O(1)$ / $O(n)$ |
| Address lookup | Hash dictionary keyed by `address_key` | $O(1)$ average | $O(A)$ |
| Nearest node | Haversine distance scan across graph nodes | $O(V)$ | $O(1)$ |

---

## REST API Endpoints

| Method | Path | Purpose | Status Codes |
|---|---|---|---|
| `GET` | `/` | Health check | `200` |
| `POST` | `/packages` | Add package (validates, resolves address, checks duplicates) | `201`, `409`, `422` |
| `GET` | `/packages` | List packages (optional `?sort_by=priority\|deadline`) | `200`, `422` |
| `GET` | `/packages/{id}` | Case-insensitive package lookup | `200`, `404` |
| `PATCH` | `/packages/{id}/status` | Transition status (optional `driver_name`, `vehicle_id`) | `200`, `404`, `409`, `422` |
| `PATCH` | `/packages/{id}/assign` | Assign or update driver and vehicle on a package | `200`, `404`, `422` |
| `DELETE` | `/packages/{id}` | Delete a single package by ID | `200`, `404` |
| `POST` | `/packages/{id}/route` | Calculate & store Hub-to-destination Dijkstra route | `200`, `404` |
| `GET` | `/packages/{id}/route` | Fetch stored route | `200`, `404` |
| `POST` | `/routes/batch` | Optimize multi-stop tour across selected / pending packages | `200`, `404` |
| `GET` | `/locations` | List all 8 graph stops with coordinates and `is_hub` | `200` |
| `GET` | `/addresses` | List all 10 predefined sample addresses | `200` |
| `GET` | `/roads` | List all 12 weighted roads with `blocked` flag | `200` |
| `POST` | `/roads/block` | Block `{a, b}` and recalculate `PENDING`/`NO_ROUTE` routes | `200`, `404` |
| `POST` | `/roads/unblock` | Reopen `{a, b}` and recalculate `PENDING`/`NO_ROUTE` routes | `200`, `404` |
| `GET` | `/stats` | Dashboard status summary counts | `200` |
| `POST` | `/demo/reset` | Reset DB to 5 sample packages and unblock all roads | `200` |

---

## Frontend Pages (`frontend.py`)

- **Dashboard:** KPI cards, SLA urgency highlights (**Overdue** & **Due within 24h**), status/priority charts, bulk **Calculate missing routes**, **Load extra demo records** (10 multi-status shipments), and clickable queue rows for instant dispatch.
- **Add Package:** Grouped form with live stop preview, quick-fill presets, inline validation, confirmation card, and CSV bulk upload.
- **Package Management:** Segmented sorting, pill filters, CSV export, row-click inspector, driver/vehicle assignment, allowed-next-steps timeline, 1-click status transitions, and confirmed single-package deletion.
- **Route Planner:** Two modes — **Single-Package Route** (map-first layout with zoomable click-to-inspect SVG network, Matplotlib diagram, Folium street map, quick blockage presets, individual road switches, and Before/After detour delta) and **Multi-Stop Batch Tour (TSP)**.
- **Testing:** Live 7-case HTTP verification with expandable diagnostics and an isolated `pytest` runner grouped by test file.

---

## Viva Q&A

1. **Why use Dijkstra instead of BFS or Bellman-Ford?**  
   Road weights (distances in km) are positive and non-uniform, so unweighted BFS does not find the shortest distance. Since weights are non-negative, Dijkstra with a min-heap runs in $O((V + E)\log V)$ and is faster than Bellman-Ford's $O(VE)$.
2. **How is Dijkstra different from VRP / TSP, and how are both used here?**  
   Single-package routing asks for the shortest path from `Hub` to one stop (solved directly by Dijkstra). Multi-stop batch routing (`POST /routes/batch`) asks for the best visit order across multiple stops — an NP-hard TSP variant solved on top of Dijkstra's pairwise distance matrix (exact permutation search for $\le 7$ stops, nearest-neighbor + 2-opt above that).
3. **Why rebuild the graph on blocked-road requests instead of mutating a global graph?**  
   Persisting blocked roads in SQLite (`blocked_roads` with `node_a < node_b`) and rebuilding from the static base network per request keeps the base topology immutable, thread-safe, and consistent across restarts.
4. **How do you prevent race/inconsistent status transitions and duplicate deliveries?**  
   `package_manager.py` enforces an explicit transition table (`ALLOWED_TRANSITIONS`), blocks `DELIVERED` without a calculated reachable route, and rejects duplicate `(customer_name, address_key)` pairs while an earlier shipment is undelivered — plus SQLite `CHECK` constraints enforce invariants at the storage layer.
5. **Why keep `ui_helpers.py` separate from `frontend.py`?**  
   Keeping API calls, CSV parsing/export, urgency classification, and SVG rendering out of Streamlit UI code allows `tests/test_ui_helpers.py` to unit-test all frontend logic quickly with `FakeApi` and `TestClient`.
