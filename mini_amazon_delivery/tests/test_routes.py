"""Core tests for the road graph and Dijkstra route planning (Features 2 and 3)."""
import networkx as nx
import pytest

from data.sample_data import HUB, LOCATIONS, ROADS
from road_graph import RoadError, build_base_graph, build_graph, draw_graph, list_roads, road_key, validate_road
from route_planner import RouteError, plan_batch_tour, plan_route

AIRPORT_ROADS = [("Tech Park", "Airport Road"), ("University", "Airport Road")]


def test_graph_has_6_to_10_locations_and_valid_roads():
    assert 6 <= len(LOCATIONS) <= 10
    for a, b, km in ROADS:
        assert a in LOCATIONS and b in LOCATIONS and km > 0


def test_shortest_path_hub_to_tech_park():
    result = plan_route("Tech Park")
    assert result.reachable
    assert result.path == ["Hub", "Central Market", "Tech Park"]
    assert result.distance_km == 9


def test_matches_all_pairs_reference():
    """Dijkstra distances from the hub equal an independent Floyd-Warshall computation."""
    reference = nx.floyd_warshall(build_base_graph(), weight="weight")
    for node in LOCATIONS:
        assert plan_route(node).distance_km == pytest.approx(reference[HUB][node])


def test_same_source_and_destination():
    result = plan_route(HUB)
    assert result.reachable and result.path == [HUB] and result.distance_km == 0


def test_test_case_1_road_blocked_reroutes_to_longer_path():
    blocked = [("Tech Park", "Central Market")]  # order of names must not matter
    result = plan_route("Tech Park", blocked=blocked)
    assert result.reachable
    assert result.distance_km == 13 > plan_route("Tech Park").distance_km
    assert ("Central Market", "Tech Park") not in [road_key(a, b) for a, b in zip(result.path, result.path[1:])]


def test_unblocking_restores_original_route():
    assert plan_route("Tech Park", blocked=[]).distance_km == 9


def test_test_case_3_no_route_is_handled_gracefully():
    result = plan_route("Airport Road", blocked=AIRPORT_ROADS)
    assert result.reachable is False
    assert result.path == [] and result.distance_km is None
    assert "No route" in result.message


def test_unknown_destination_raises_route_error():
    with pytest.raises(RouteError):
        plan_route("Atlantis")


def test_blocking_unknown_or_missing_road_raises():
    with pytest.raises(RoadError):
        validate_road("Hub", "Atlantis")
    with pytest.raises(RoadError):
        validate_road("Hub", "Airport Road")  # both exist but no road joins them
    with pytest.raises(RoadError):
        build_graph([("Hub", "Airport Road")])


def test_list_roads_flags_blocked():
    roads = list_roads([("Hub", "Old Town")])
    flags = {(r["a"], r["b"]): r["blocked"] for r in roads}
    assert flags[("Hub", "Old Town")] is True
    assert sum(flags.values()) == 1 and len(roads) == len(ROADS)


def test_base_graph_is_not_modified_by_blocking():
    build_graph([("Hub", "Old Town")])
    assert build_base_graph().has_edge("Hub", "Old Town")


def test_draw_graph_saves_image(tmp_path):
    out = tmp_path / "graph.png"
    draw_graph(blocked=[("Hub", "Old Town")], path=["Hub", "Central Market", "Tech Park"], filename=str(out))
    assert out.exists() and out.stat().st_size > 1000


def test_plan_batch_tour_optimal_and_skips_unreachable():
    tour = plan_batch_tour(["Tech Park", "Central Market", "Old Town"])
    # Optimal open tour from Hub: Hub->Central Market(4)->Old Town(2)->Lakeside(4)->Tech Park(3) = 13 km
    assert tour.total_distance_km == 13
    assert set(tour.stop_order) == {"Central Market", "Old Town", "Tech Park"}
    assert tour.full_path[0] == "Hub" and tour.unreachable_stops == []

    partial = plan_batch_tour(["Central Market", "Airport Road"], blocked=AIRPORT_ROADS)
    assert partial.stop_order == ["Central Market"]
    assert partial.unreachable_stops == ["Airport Road"]
    assert partial.total_distance_km == 4

    with pytest.raises(RouteError):
        plan_batch_tour(["Atlantis"])
