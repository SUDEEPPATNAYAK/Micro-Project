# Mini Amazon-Style Delivery Route Planner

A full-stack last-mile delivery management and route optimization system built using **Python, FastAPI, SQLite, NetworkX, and Streamlit**. The application supports intelligent address resolution, shortest-path routing using Dijkstra's algorithm, multi-stop delivery optimization using TSP, package management, and automatic rerouting when roads are blocked.

**Author:** Sudeep Patnayak G (2023BCSE07AED098)  
**Project Type:** Academic Micro-Project  
**Status:** Completed and Tested

---

## 1. Project Overview

The Mini Amazon-Style Delivery Route Planner is designed to simulate a last-mile delivery management system. It manages package intake, address validation, delivery prioritization, route calculation, driver assignment, and delivery status tracking.

The system models a central distribution **Hub** connected to eight Bengaluru-area locations through twelve bidirectional weighted roads, with distances measured in kilometres.

It uses Dijkstra's shortest-path algorithm to identify optimal delivery routes. For multiple delivery destinations, it applies a Traveling Salesperson Problem (TSP) optimization approach to determine an efficient visiting sequence.

When a road is blocked, the application automatically recalculates routes for affected open packages.

**Example:** Blocking the road between Central Market and Tech Park changes the optimal route from 9 km to 13 km through Old Town and Lakeside.

### Project Statistics

| Component | Implementation |
|---|---|
| Locations | 8 |
| Weighted Roads | 12 |
| REST API Endpoints | 17 |
| Streamlit Pages | 5 |
| Automated Tests | 95 |
| Integration Checks | 17 |
| Database | SQLite |

---

## 2. Problem Statement

Traditional delivery management systems face several operational challenges:

1. **Address Validation:** Messy, duplicate, or unknown delivery addresses can cause incorrect deliveries.
2. **Delivery Prioritization:** Packages need a consistent dispatch order based on priority and deadlines.
3. **Road Closures:** Blocked roads can disrupt planned routes and increase delivery distances.
4. **Package Lifecycle Management:** Delivery statuses must follow valid transitions to prevent inconsistent records.

This project addresses these challenges through automated address resolution, deterministic package prioritization, shortest-path routing, automatic rerouting, and database-level validation.

---

## 3. Key Features

- **Address Resolution:** Address validation, normalization, predefined address lookup, and optional geospatial resolution using Geopy, Haversine, and H3.
- **Road Network Management:** NetworkX-based undirected weighted graph with persistent blocked-road information.
- **Shortest-Path Routing:** Dijkstra's algorithm calculates the optimal route from the central Hub to a delivery destination.
- **Multi-Stop Route Optimization:** TSP-based batch delivery planning using exact permutations for smaller sets and nearest-neighbor with 2-opt for larger sets.
- **Deterministic Priority Queue:** Packages are sorted using priority, deadline, and package ID.
- **Automatic Rerouting:** Pending and unreachable packages are recalculated whenever a road is blocked or reopened.
- **Driver and Vehicle Assignment:** Supports driver and vehicle allocation for dispatched packages.
- **SLA Monitoring:** Identifies overdue deliveries and shipments due within 24 hours.
- **CSV Import and Export:** Supports bulk package registration and package data export.
- **Interactive Visualization:** Includes SVG network maps, Matplotlib road diagrams, and Folium street maps.
- **Testing Dashboard:** Provides live verification of seven required delivery scenarios.

---

## 4. System Architecture

The application follows a modular full-stack architecture. The Streamlit frontend communicates with the FastAPI backend exclusively through HTTP REST API requests.

```text
              STREAMLIT OPERATIONS CONSOLE
                 frontend.py
                 ui_helpers.py
                        |
                  HTTP / JSON
                        |
                        v
                  FASTAPI REST API
                  app.py
                  models.py
                        |
                        v
                  SERVICE LAYER
                  service.py
                        |
        +---------------+----------------+
        |               |                |
        v               v                v
 Package Manager  Address Resolver   Road Graph
 package_manager  address_resolver   road_graph.py
        |               |                |
        +---------------+----------------+
                        |
                        v
                   Route Planner
                   route_planner.py
                        |
                        v
                  DATABASE LAYER
                   database.py
                        |
                        v
                    SQLite DB
                   delivery.db
```

### Main Modules

| Module | Responsibility |
|---|---|
| `frontend.py` | Streamlit user interface and application pages |
| `ui_helpers.py` | API communication, CSV processing, urgency classification, and visualization helpers |
| `app.py` | FastAPI application and REST endpoints |
| `models.py` | Pydantic request and response validation |
| `service.py` | Business logic, transactions, rerouting, and batch tours |
| `package_manager.py` | Package prioritization, duplicate checks, and lifecycle management |
| `address_resolver.py` | Address normalization, validation, and location resolution |
| `road_graph.py` | NetworkX graph construction and blocked-road management |
| `route_planner.py` | Dijkstra shortest-path and TSP route optimization |
| `database.py` | SQLite persistence and schema migration |
| `data/sample_data.py` | Sample locations, roads, addresses, and packages |

The core routing and package-management modules are independent of the web and UI layers, allowing them to be tested separately.

---

## 5. Technology Stack

| Category | Technologies |
|---|---|
| Programming Language | Python 3.13 |
| Backend Framework | FastAPI |
| Data Validation | Pydantic v2 |
| Frontend | Streamlit |
| Database | SQLite 3 |
| Graph Processing | NetworkX |
| Routing Algorithms | Dijkstra, TSP, 2-opt |
| Data Visualization | Matplotlib |
| Interactive Maps | Folium |
| Geospatial Processing | Geopy, Haversine, H3 |
| Testing | Pytest, HTTPX, Streamlit AppTest |
| API Server | Uvicorn |

---

## 6. Algorithms and Data Structures

The project implements multiple algorithms and data structures to improve routing efficiency and package management.

| Operation | Algorithm / Data Structure | Time Complexity |
|---|---|---|
| Road Network Construction | NetworkX Graph | O(V + E) |
| Blocked Road Management | Graph Copy and Edge Removal | O(B) |
| Shortest-Path Calculation | Dijkstra with Min-Heap | O((V + E) log V) |
| Small Batch Tour | Exact TSP Permutations | O(k!) |
| Large Batch Tour | Nearest Neighbor + 2-opt | O(k²) per 2-opt pass |
| Package Prioritization | Timsort | O(n log n) |
| Package ID Lookup | bisect_left | O(log n) |
| Address Lookup | Hash Dictionary | O(1) average |
| Nearest Location | Haversine Distance Scan | O(V) |

### Algorithm Implementation

**Dijkstra's Shortest-Path Algorithm**

Used to calculate the minimum-distance route from the Hub to a destination using positive, non-uniform road weights.

**Traveling Salesperson Problem (TSP)**

Used for multi-stop delivery planning. The implementation uses exact permutation search for up to seven stops and nearest-neighbor with 2-opt optimization for larger sets.

**Timsort**

Used to arrange packages according to priority, deadline, and package ID, ensuring deterministic dispatch ordering.

**Hash-Based Address Lookup**

Uses a normalized address key to provide efficient average-case O(1) lookup for predefined delivery addresses.

---

## 7. REST API Endpoints

The FastAPI backend exposes 17 REST endpoints.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | API health check |
| POST | `/packages` | Register a new package |
| GET | `/packages` | Retrieve package records |
| GET | `/packages/{id}` | Retrieve a package by ID |
| PATCH | `/packages/{id}/status` | Update package status |
| PATCH | `/packages/{id}/assign` | Assign driver and vehicle |
| DELETE | `/packages/{id}` | Delete a package |
| POST | `/packages/{id}/route` | Calculate and store a route |
| GET | `/packages/{id}/route` | Retrieve stored route |
| POST | `/routes/batch` | Optimize a multi-stop delivery tour |
| GET | `/locations` | Retrieve graph locations |
| GET | `/addresses` | Retrieve predefined addresses |
| GET | `/roads` | Retrieve weighted roads and blockage status |
| POST | `/roads/block` | Block a road and recalculate affected routes |
| POST | `/roads/unblock` | Reopen a road and recalculate affected routes |
| GET | `/stats` | Retrieve dashboard statistics |
| POST | `/demo/reset` | Reset database to sample data |

Interactive API documentation is available through Swagger UI at:

`http://127.0.0.1:8000/docs`

### HTTP Error Handling

| Status Code | Description |
|---|---|
| 200 | Successful request |
| 201 | Package created |
| 404 | Resource not found |
| 409 | Duplicate package or invalid state transition |
| 422 | Input validation error |

---

## 8. Database Design

The application uses SQLite for persistent package and road-blockage management.

### Packages Table

Stores package information, including:

- Package ID (Primary Key)
- Customer name
- Delivery address
- Normalized address key
- Latitude and longitude
- Destination node
- Priority
- Delivery deadline
- Package status
- Route path and distance
- Driver name
- Vehicle ID
- Creation timestamp

### Blocked Roads Table

Stores blocked road information using:

- `node_a`
- `node_b`

The composite primary key ensures that each undirected road is stored only once. A database CHECK constraint enforces `node_a < node_b`.

### Database Reliability

- Database transactions commit on successful operations.
- Exceptions trigger rollback.
- Schema migration checks existing columns using `PRAGMA table_info`.
- Database constraints help maintain valid package records and road data.

---

## 9. Package Lifecycle

Packages follow a controlled lifecycle:

```text
Package Submission
        |
        v
Address Validation
        |
        v
Duplicate Check
        |
        v
Save as PENDING
        |
        v
Calculate Dijkstra Route
        |
        v
   Route Found?
     /      \
   Yes       No
    |         |
    v         v
 Route      NO_ROUTE
 Saved         |
    |          |
    v          |
 Dispatch      |
    |          |
    v          |
 IN_TRANSIT    |
    |          |
    v          |
 DELIVERED / FAILED
```

A package cannot be marked as `DELIVERED` without a valid calculated route. Delivered packages retain their final state and route.

---

## 10. Streamlit Application Pages

The application provides five operational pages.

**1. Dashboard**
- Key performance indicators.
- Package status breakdown.
- SLA urgency alerts.
- Priority charts.
- Active delivery queue.
- Bulk route calculation and demo records.

**2. Add Package**
- Package registration form.
- Address validation.
- Live destination preview.
- CSV bulk upload.

**3. Package Management**
- Package filtering and sorting.
- Driver and vehicle assignment.
- Status transitions.
- Package inspection and deletion.
- CSV export.

**4. Route Planner**
- Single-package shortest-path calculation.
- Interactive SVG road network.
- Matplotlib road visualization.
- Folium street map.
- Road blockage simulation.
- Before-and-after route comparison.
- Multi-stop TSP delivery planning.

**5. Testing**
- Live verification of seven required scenarios.
- Expandable test diagnostics.
- Pytest execution grouped by test file.

---

## 11. Installation and Execution

### Prerequisites

- Python 3.13
- Git
- VS Code (recommended)

### Step 1: Clone the Repository

```bash
git clone https://github.com/SUDEEPPATNAYAK/Micro-Project.git
cd Micro-Project
```

Navigate to the project directory:

```powershell
cd mini_amazon_delivery
```

### Step 2: Create a Virtual Environment (Optional)

For Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### Step 3: Install Dependencies

```powershell
pip install -r requirements.txt
```

### Step 4: Run Automated Tests

```powershell
python -m pytest -v
```

### Step 5: Run Integration Checks

```powershell
python integration_check.py
```

### Step 6: Start the FastAPI Backend

Open the first terminal:

```powershell
uvicorn app:app --reload
```

Backend URL:

`http://127.0.0.1:8000`

Swagger documentation:

`http://127.0.0.1:8000/docs`

### Step 7: Start the Streamlit Frontend

Open a second terminal in the same project directory:

```powershell
streamlit run frontend.py
```

Frontend URL:

`http://localhost:8501`

**Note:** Both the FastAPI backend and Streamlit frontend must be running for the complete application to function.

---

## 12. Testing and Results

The project was evaluated using automated unit tests, service tests, API tests, UI tests, and integration checks.

| Test Category | Result |
|---|---|
| Automated Pytest Suite | 95/95 Passed |
| Integration Checks | 17/17 Passed |
| Required Delivery Scenarios | 7/7 Verified |

### Seven Required Scenarios

1. **Road-Blocked Rerouting:** Route distance changes from 9 km to 13 km after blocking a road.
2. **Unknown Package:** Returns HTTP 404.
3. **Unreachable Destination:** Package receives `NO_ROUTE` status.
4. **Duplicate Package:** Duplicate open orders are rejected with HTTP 409.
5. **Priority Tie-Breaking:** Equal-priority packages follow deterministic ordering.
6. **Invalid Address:** Returns HTTP 422.
7. **Successful Delivery:** Valid package completes the delivery lifecycle and reaches `DELIVERED`.

Latest reported test results: **95/95 automated tests passed and 17/17 integration checks passed.**

---

## 13. Limitations

- The reference road network consists of eight predefined locations and twelve roads.
- The system currently uses a single central distribution Hub.
- Batch TSP optimization plans one vehicle's delivery tour rather than an entire fleet.
- Authentication and role-based access control are not implemented.
- Live traffic information is not integrated.

---

## 14. Future Enhancements

Potential improvements include:

- Multi-vehicle routing using Google OR-Tools.
- Vehicle capacity and delivery time-window constraints.
- Live traffic-based road weights.
- Multiple distribution hubs.
- JWT-based authentication and role management.
- Delivery status audit logs with timestamps.
- Integration with real-world logistics and mapping services.

---

## 15. References

1. E. W. Dijkstra, "A note on two problems in connexion with graphs," *Numerische Mathematik*, vol. 1, pp. 269–271, 1959.
2. T. H. Cormen, C. E. Leiserson, R. L. Rivest, and C. Stein, *Introduction to Algorithms*, 4th ed., MIT Press, 2022.
3. P. Toth and D. Vigo, Eds., *Vehicle Routing: Problems, Methods, and Applications*, 2nd ed., SIAM, 2014.
4. A. A. Hagberg, D. A. Schult, and P. J. Swart, "Exploring network structure, dynamics, and function using NetworkX," SciPy, 2008.
5. R. W. Sinnott, "Virtues of the Haversine," *Sky & Telescope*, vol. 68, no. 2, p. 159, 1984.
6. Official documentation: [FastAPI](https://fastapi.tiangolo.com/), [Streamlit](https://docs.streamlit.io/), [NetworkX](https://networkx.org/documentation/stable/), [SQLite](https://www.sqlite.org/docs.html), [Folium](https://python-visualization.github.io/folium/), [Geopy](https://geopy.readthedocs.io/), [H3](https://h3geo.org/), and [Pytest](https://docs.pytest.org/).

---

**Developed by Sudeep Patnayak G**  
**Academic Micro-Project | Computer Science and Engineering**
