"""Feature 2: weighted road graph (NetworkX) with blocked-road support.

The graph is undirected. Nodes are locations (with lat/lon), edge attribute
"weight" is the distance in km. Blocked roads are never stored inside the
graph: build_graph() creates a fresh graph and removes the blocked edges, so
the base network is never damaged.
"""
import networkx as nx
from matplotlib.figure import Figure

from data.sample_data import HUB, LOCATIONS, ROADS


class RoadError(ValueError):
    """Raised for unknown locations or roads that do not exist."""


def road_key(a, b):
    """Canonical (sorted) pair so that A-B and B-A are the same road."""
    return tuple(sorted((a, b)))


def build_base_graph():
    """Graph with every road open. O(V + E)."""
    graph = nx.Graph()
    for name, (lat, lon) in LOCATIONS.items():
        graph.add_node(name, lat=lat, lon=lon)
    for a, b, km in ROADS:
        graph.add_edge(a, b, weight=km)
    return graph


def validate_road(a, b):
    """Return the canonical road key or raise RoadError if the road is unknown."""
    for name in (a, b):
        if name not in LOCATIONS:
            raise RoadError(f"Unknown location: '{name}'.")
    if not build_base_graph().has_edge(a, b):
        raise RoadError(f"There is no road between '{a}' and '{b}'.")
    return road_key(a, b)


def build_graph(blocked=None):
    """Return the working graph with the given blocked roads removed.

    `blocked` is an iterable of (a, b) pairs, in any order.
    """
    graph = build_base_graph()
    for a, b in (blocked or []):
        key = validate_road(a, b)
        graph.remove_edge(*key)
    return graph


def list_roads(blocked=None):
    """All roads as dicts: a, b, distance_km, blocked. Sorted for stable output."""
    blocked_keys = {road_key(a, b) for a, b in (blocked or [])}
    roads = [
        {"a": a, "b": b, "distance_km": km, "blocked": road_key(a, b) in blocked_keys}
        for a, b, km in ROADS
    ]
    return sorted(roads, key=lambda r: (r["a"], r["b"]))


def list_locations():
    """All locations as dicts: name, latitude, longitude, is_hub."""
    return [
        {"name": n, "latitude": la, "longitude": lo, "is_hub": n == HUB}
        for n, (la, lo) in LOCATIONS.items()
    ]


def draw_graph(blocked=None, path=None, filename=None):
    """Draw the road network and return a matplotlib Figure.

    Open roads are slate grey, blocked roads red dashed, the route emerald green and thick.
    If `filename` is given the figure is also saved there (e.g. 'graph.png').
    Uses the object-oriented Figure API (no pyplot), so it is safe in servers/Streamlit.
    """
    from matplotlib.lines import Line2D

    blocked_keys = {road_key(a, b) for a, b in (blocked or [])}
    route_keys = {road_key(path[i], path[i + 1]) for i in range(len(path) - 1)} if path else set()

    graph = build_base_graph()
    pos = {n: (d["lon"], d["lat"]) for n, d in graph.nodes(data=True)}

    open_edges = [e for e in graph.edges if road_key(*e) not in blocked_keys and road_key(*e) not in route_keys]
    blocked_edges = [e for e in graph.edges if road_key(*e) in blocked_keys]
    route_edges = [e for e in graph.edges if road_key(*e) in route_keys and road_key(*e) not in blocked_keys]

    fig = Figure(figsize=(9.5, 6.8), dpi=130, facecolor="#f8fafc")
    ax = fig.subplots()
    ax.set_facecolor("#f8fafc")

    # Draw edges in layered order: open -> blocked -> active route glow + core
    if open_edges:
        nx.draw_networkx_edges(graph, pos, edgelist=open_edges, ax=ax, edge_color="#cbd5e1", width=2.0)
    if blocked_edges:
        nx.draw_networkx_edges(
            graph, pos, edgelist=blocked_edges, ax=ax, edge_color="#ef4444", width=2.4, style=(0, (5, 4))
        )
    if route_edges:
        nx.draw_networkx_edges(graph, pos, edgelist=route_edges, ax=ax, edge_color="#bbf7d0", width=9.0, alpha=0.85)
        nx.draw_networkx_edges(graph, pos, edgelist=route_edges, ax=ax, edge_color="#16a34a", width=4.2)

    # Node styling: Hub (amber), Route Stop (emerald), Standard Stop (blue)
    node_list = list(graph.nodes)
    colors = [
        "#f59e0b" if n == HUB else ("#16a34a" if path and n in path else "#2563eb")
        for n in node_list
    ]
    sizes = [820 if n == HUB else (680 if path and n in path else 560) for n in node_list]
    nx.draw_networkx_nodes(
        graph, pos, nodelist=node_list, ax=ax, node_color=colors, node_size=sizes,
        edgecolors="#ffffff", linewidths=2.2,
    )

    # Node labels with clean pill backgrounds positioned slightly above each node
    lons = [p[0] for p in pos.values()]
    lats = [p[1] for p in pos.values()]
    lon_span = max(lons) - min(lons) or 0.1
    lat_span = max(lats) - min(lats) or 0.1
    label_pos = {n: (x, y + lat_span * 0.042) for n, (x, y) in pos.items()}
    nx.draw_networkx_labels(
        graph, label_pos, ax=ax, font_size=8.2, font_weight="bold", font_color="#0f172a",
        bbox={"boxstyle": "round,pad=0.22", "facecolor": "#ffffff", "edgecolor": "#e2e8f0", "alpha": 0.92},
    )

    # Edge distance labels
    edge_labels = {(a, b): f"{d['weight']:g} km" for a, b, d in graph.edges(data=True)}
    nx.draw_networkx_edge_labels(
        graph, pos, edge_labels=edge_labels, ax=ax, font_size=7.2, font_color="#334155",
        bbox={"boxstyle": "round,pad=0.16", "facecolor": "#f8fafc", "edgecolor": "none", "alpha": 0.85},
    )

    # Pad axes so top/bottom/side labels never clip
    ax.set_xlim(min(lons) - lon_span * 0.16, max(lons) + lon_span * 0.16)
    ax.set_ylim(min(lats) - lat_span * 0.14, max(lats) + lat_span * 0.20)

    legend_items = [
        Line2D([0], [0], marker="o", color="w", label="Hub", markerfacecolor="#f59e0b", markersize=9),
        Line2D([0], [0], marker="o", color="w", label="Stop", markerfacecolor="#2563eb", markersize=8),
        Line2D([0], [0], color="#16a34a", lw=3.2, label="Active Route"),
        Line2D([0], [0], color="#ef4444", lw=2.2, ls="--", label="Blocked Road"),
        Line2D([0], [0], color="#cbd5e1", lw=2.0, label="Open Road"),
    ]
    ax.legend(
        handles=legend_items, loc="upper left", frameon=True, facecolor="#ffffff",
        edgecolor="#e2e8f0", fontsize=7.8, ncol=2,
    )
    ax.set_title("Delivery Road Network", fontsize=11.5, fontweight="bold", color="#0f172a", pad=10)
    ax.set_axis_off()
    fig.tight_layout()
    if filename:
        fig.savefig(filename, dpi=130, facecolor=fig.get_facecolor())
    return fig
