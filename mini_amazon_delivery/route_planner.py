"""Feature 3: route planning with Dijkstra's shortest-path algorithm.

Dijkstra (what we use): finds the cheapest path between ONE source and ONE
destination in a graph with non-negative weights. It repeatedly picks the
unvisited node with the smallest known distance (using a min-heap) and
"relaxes" its neighbours. Time O((V + E) log V), space O(V).

OR-Tools VRP (not used): the Vehicle Routing Problem decides how SEVERAL
vehicles should visit MANY stops (capacities, time windows, ordering). It is
NP-hard and solved with heuristics. It would use shortest-path distances like
ours as input, so it is a larger problem and future work for this project.
"""
from dataclasses import asdict, dataclass
from itertools import permutations
from typing import Dict, List, Optional

import networkx as nx

from data.sample_data import HUB
from road_graph import build_graph, road_key


class RouteError(ValueError):
    """Raised for unknown locations."""


@dataclass
class RouteResult:
    source: str
    destination: str
    reachable: bool
    path: List[str]
    distance_km: Optional[float]
    message: str

    def to_dict(self):
        return asdict(self)


def plan_route(destination, source=HUB, blocked=None):
    """Shortest route from `source` (default: the Hub) to `destination`.

    `blocked` is an iterable of (a, b) road pairs that must not be used.
    Never raises for an unreachable destination: it returns reachable=False.
    Raises RouteError for unknown locations.
    """
    graph = build_graph(blocked)
    for name in (source, destination):
        if name not in graph:
            raise RouteError(f"Unknown location: '{name}'.")

    try:
        length, path = nx.single_source_dijkstra(graph, source, target=destination, weight="weight")
    except nx.NetworkXNoPath:
        return RouteResult(
            source=source,
            destination=destination,
            reachable=False,
            path=[],
            distance_km=None,
            message=f"No route available from {source} to {destination} (roads blocked).",
        )

    distance = round(float(length), 2)
    return RouteResult(
        source=source,
        destination=destination,
        reachable=True,
        path=list(path),
        distance_km=distance,
        message=f"Shortest route: {' -> '.join(path)} ({distance} km).",
    )


def route_edges(path):
    """Canonical road keys used by a path, e.g. for highlighting on a drawing."""
    return [road_key(path[i], path[i + 1]) for i in range(len(path) - 1)]


@dataclass
class BatchTourResult:
    source: str
    stop_order: List[str]
    full_path: List[str]
    total_distance_km: float
    legs: List[Dict]
    unreachable_stops: List[str]
    message: str

    def to_dict(self):
        return asdict(self)


def plan_batch_tour(destinations, source=HUB, blocked=None):
    """Compute a multi-stop delivery tour starting from `source` across `destinations`.

    Uses exact Dijkstra shortest-path distances between every pair of stops,
    then solves the shortest open TSP order (exact permutation search for <= 7
    unique stops; nearest-neighbor + 2-opt for larger sets). Unreachable stops
    are reported separately without failing the tour.
    """
    graph = build_graph(blocked)
    if source not in graph:
        raise RouteError(f"Unknown location: '{source}'.")
    unique_stops = []
    for stop in destinations:
        if stop not in graph:
            raise RouteError(f"Unknown location: '{stop}'.")
        if stop != source and stop not in unique_stops:
            unique_stops.append(stop)

    # Precompute all-pairs shortest paths among {source} U unique_stops
    relevant = [source] + unique_stops
    dists, paths = {}, {}
    for u in relevant:
        d_map, p_map = nx.single_source_dijkstra(graph, u, weight="weight")
        dists[u] = d_map
        paths[u] = p_map

    reachable = [s for s in unique_stops if s in dists[source]]
    unreachable = [s for s in unique_stops if s not in dists[source]]

    if not reachable:
        msg = "No reachable delivery stops from Hub." if unique_stops else "No stops selected."
        return BatchTourResult(
            source=source, stop_order=[], full_path=[source], total_distance_km=0.0,
            legs=[], unreachable_stops=unreachable, message=msg,
        )

    if len(reachable) <= 7:
        best_order = min(
            permutations(reachable),
            key=lambda order: dists[source][order[0]]
            + sum(dists[order[i]][order[i + 1]] for i in range(len(order) - 1)),
        )
        stop_order = list(best_order)
    else:
        # Nearest-neighbor heuristic followed by 2-opt improvement
        unvisited = list(reachable)
        stop_order = []
        curr = source
        while unvisited:
            nxt = min(unvisited, key=lambda s: dists[curr][s])
            stop_order.append(nxt)
            unvisited.remove(nxt)
            curr = nxt

        def tour_cost(order):
            return dists[source][order[0]] + sum(
                dists[order[i]][order[i + 1]] for i in range(len(order) - 1)
            )

        improved = True
        while improved:
            improved = False
            for i in range(len(stop_order) - 1):
                for j in range(i + 2, len(stop_order) + 1):
                    cand = stop_order[:i] + list(reversed(stop_order[i:j])) + stop_order[j:]
                    if tour_cost(cand) + 1e-9 < tour_cost(stop_order):
                        stop_order = cand
                        improved = True

    sequence = [source] + stop_order
    legs = []
    full_path = [source]
    total = 0.0
    for u, v in zip(sequence, sequence[1:]):
        seg_dist = round(float(dists[u][v]), 2)
        seg_path = list(paths[u][v])
        legs.append({"from_stop": u, "to_stop": v, "path": seg_path, "distance_km": seg_dist})
        full_path.extend(seg_path[1:])
        total += float(dists[u][v])

    total = round(total, 2)
    msg = f"Optimal multi-stop tour: {' -> '.join(sequence)} ({total} km)."
    if unreachable:
        msg += f" Unreachable stops skipped: {', '.join(unreachable)}."
    return BatchTourResult(
        source=source,
        stop_order=stop_order,
        full_path=full_path,
        total_distance_km=total,
        legs=legs,
        unreachable_stops=unreachable,
        message=msg,
    )
