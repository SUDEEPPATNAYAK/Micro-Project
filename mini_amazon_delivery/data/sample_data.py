"""Fictional sample data: locations, roads, known addresses and demo packages.

Everything here is static reference data. Road weights are travel distances
in km (fictional, they do not have to match the coordinates).
"""

HUB = "Hub"

# Graph nodes: name -> (latitude, longitude). 8 locations (the task needs 6-10).
LOCATIONS = {
    "Hub": (12.8452, 77.6602),
    "Central Market": (12.9634, 77.5855),
    "Tech Park": (12.9698, 77.7500),
    "Lakeside": (12.9784, 77.6408),
    "Old Town": (12.9250, 77.5938),
    "Railway Station": (12.9780, 77.5713),
    "University": (13.0230, 77.5660),
    "Airport Road": (13.1986, 77.7066),
}

# Undirected weighted roads: (location_a, location_b, distance_km).
# Design notes (used by the tests and the demo):
#  - Blocking "Central Market"-"Tech Park" forces a longer detour (9 km -> 13 km).
#  - "Airport Road" has only two roads; blocking both makes it unreachable.
ROADS = [
    ("Hub", "Central Market", 4),
    ("Hub", "Railway Station", 3),
    ("Hub", "Old Town", 6),
    ("Central Market", "Tech Park", 5),
    ("Central Market", "Old Town", 2),
    ("Central Market", "Railway Station", 4),
    ("Railway Station", "University", 5),
    ("Old Town", "Lakeside", 4),
    ("Tech Park", "Lakeside", 3),
    ("Tech Park", "Airport Road", 7),
    ("University", "Airport Road", 6),
    ("Lakeside", "University", 8),
]

# Predefined delivery addresses with their coordinates and nearest graph node.
SAMPLE_ADDRESSES = [
    {"address": "12 Market Street, Central Market", "latitude": 12.9640, "longitude": 77.5860, "node": "Central Market"},
    {"address": "56 Market Street, Central Market", "latitude": 12.9628, "longitude": 77.5848, "node": "Central Market"},
    {"address": "45 Heritage Lane, Old Town", "latitude": 12.9255, "longitude": 77.5945, "node": "Old Town"},
    {"address": "7 Tech Park Avenue, Tech Park", "latitude": 12.9702, "longitude": 77.7494, "node": "Tech Park"},
    {"address": "88 Lake View Road, Lakeside", "latitude": 12.9790, "longitude": 77.6415, "node": "Lakeside"},
    {"address": "14 Lakeside Cross, Lakeside", "latitude": 12.9778, "longitude": 77.6400, "node": "Lakeside"},
    {"address": "3 Station Road, Railway Station", "latitude": 12.9775, "longitude": 77.5720, "node": "Railway Station"},
    {"address": "21 Campus Road, University", "latitude": 13.0236, "longitude": 77.5668, "node": "University"},
    {"address": "100 Airport Road, Airport Road", "latitude": 13.1990, "longitude": 77.7060, "node": "Airport Road"},
    {"address": "9 Hub Gate Road, Hub", "latitude": 12.8455, "longitude": 77.6608, "node": "Hub"},
]

# Demo packages (two share priority 2 to show the tie-break rule).
SAMPLE_PACKAGES = [
    {"package_id": "PKG001", "customer_name": "Asha Rao", "address": "12 Market Street, Central Market",
     "priority": 1, "deadline": "2026-12-10T12:00:00"},
    {"package_id": "PKG002", "customer_name": "Vikram Shah", "address": "7 Tech Park Avenue, Tech Park",
     "priority": 2, "deadline": "2026-12-10T18:00:00"},
    {"package_id": "PKG003", "customer_name": "Meera Iyer", "address": "88 Lake View Road, Lakeside",
     "priority": 2, "deadline": "2026-12-10T15:00:00"},
    {"package_id": "PKG004", "customer_name": "Rahul Nair", "address": "100 Airport Road, Airport Road",
     "priority": 3, "deadline": "2026-12-11T10:00:00"},
    {"package_id": "PKG005", "customer_name": "Sneha Kulkarni", "address": "21 Campus Road, University",
     "priority": 5, "deadline": "2026-12-12T17:30:00"},
]
