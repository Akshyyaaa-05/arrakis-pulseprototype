"""Unit tests for the deterministic A* pathfinder (Survival Mode, Milestone S1)."""

import pytest

from app.services.pathfinder import (
    NO_ROUTE_ADVICE,
    compass_direction,
    evaluate_traceback,
    find_shortest_path,
    rank_destinations,
)


def _make_grid(
    width: int = 6,
    height: int = 6,
    terrain_overrides: dict[tuple[int, int], str] | None = None,
) -> list[list[dict]]:
    cost_map = {
        "open_desert": 1.0,
        "dunes": 2.0,
        "rocky": 3.0,
        "hazardous": 5.0,
    }
    overrides = terrain_overrides or {}
    return [
        [
            {
                "x": x,
                "y": y,
                "terrain_type": overrides.get((x, y), "open_desert"),
                "traversal_cost": cost_map[overrides.get((x, y), "open_desert")],
            }
            for x in range(width)
        ]
        for y in range(height)
    ]


def test_compass_orientation_matches_map_axes():
    # Top of map (dy < 0) is North (0 deg), bottom (dy > 0) is South (180 deg).
    assert compass_direction((5, 5), (5, 2)) == {"direction": "N", "bearing_degrees": 0.0}
    assert compass_direction((5, 5), (8, 5)) == {"direction": "E", "bearing_degrees": 90.0}
    assert compass_direction((5, 5), (5, 9)) == {"direction": "S", "bearing_degrees": 180.0}
    assert compass_direction((5, 5), (1, 5)) == {"direction": "W", "bearing_degrees": 270.0}
    assert compass_direction((5, 5), (7, 3))["direction"] == "NE"
    assert compass_direction((5, 5), (5, 5)) == {"direction": "HERE", "bearing_degrees": 0.0}


def test_shortest_path_on_open_desert_and_distance_scale():
    grid = _make_grid()
    route = find_shortest_path(grid, start=(0, 2), goal=(4, 2))

    assert route["reachable"] is True
    assert route["steps"] == 4
    assert route["distance_meters"] == 400
    assert route["total_cost"] == pytest.approx(4.0)
    assert route["direction_to_next"] == "E"
    assert route["bearing_to_next"] == 90.0
    assert route["has_serious_hazard"] is False
    assert route["path"][0] == {"x": 0, "y": 2}
    assert route["path"][-1] == {"x": 4, "y": 2}


def test_start_equals_goal_returns_zero_step_route():
    grid = _make_grid()
    route = find_shortest_path(grid, start=(2, 3), goal=(2, 3))

    assert route["reachable"] is True
    assert route["steps"] == 0
    assert route["distance_meters"] == 0
    assert route["total_cost"] == 0.0
    assert route["estimated_walk_hours"] == 0.0
    assert route["direction_to_next"] == "HERE"
    assert route["next_step"] is None


def test_astar_detours_around_storm_cells():
    grid = _make_grid(width=5, height=5)
    calm_route = find_shortest_path(grid, start=(0, 2), goal=(4, 2))

    # Block the direct middle row so A* must detour around it.
    storm = [(2, 1), (2, 2), (2, 3)]
    storm_route = find_shortest_path(grid, start=(0, 2), goal=(4, 2), storm_cells=storm)

    assert storm_route["reachable"] is True
    assert storm_route["steps"] > calm_route["steps"]
    assert storm_route["distance_meters"] > calm_route["distance_meters"]
    for point in storm_route["path"]:
        assert (point["x"], point["y"]) not in set(storm)


def test_astar_avoids_hazardous_terrain_when_safe_detour_is_cheaper():
    grid = _make_grid(
        width=5,
        height=3,
        terrain_overrides={(2, 1): "hazardous"},
    )
    route = find_shortest_path(grid, start=(0, 1), goal=(4, 1))

    assert route["reachable"] is True
    assert route["has_serious_hazard"] is False
    assert {"x": 2, "y": 1} not in route["path"]


def test_completely_blocked_destination_returns_unreachable():
    grid = _make_grid(width=5, height=5)
    wall = [(1, 0), (1, 1), (1, 2), (1, 3), (1, 4)]
    route = find_shortest_path(grid, start=(0, 2), goal=(4, 2), storm_cells=wall)

    assert route["reachable"] is False
    assert route["path"] == []
    assert route["total_cost"] is None


def test_rank_destinations_prefers_safe_route_and_returns_fallback_advice():
    grid = _make_grid(width=5, height=5, terrain_overrides={(1, 2): "hazardous"})
    destinations = [
        {"id": "HAZARD-CLOSE", "name": "Close Water", "type": "water", "x": 1, "y": 2},
        {"id": "SAFE-FAR", "name": "Safe Shelter", "type": "shelter", "x": 0, "y": 4},
    ]
    ranked = rank_destinations(grid, start=(0, 2), destinations=destinations)

    assert ranked["reachable_count"] == 2
    assert ranked["best_destination"]["id"] == "SAFE-FAR"
    assert ranked["advice"] is None

    # Block crew completely to verify exact guide fallback message.
    surrounded = [(0, 1), (0, 3), (1, 2)]
    blocked_ranked = rank_destinations(
        grid, start=(0, 2), destinations=destinations, storm_cells=surrounded
    )
    assert blocked_ranked["best_destination"] is None
    assert blocked_ranked["advice"] == NO_ROUTE_ADVICE


def test_evaluate_traceback_reverses_trail_and_detects_storm_blocks():
    trail = [{"x": 0, "y": 0}, {"x": 1, "y": 0}, {"x": 2, "y": 0}, {"x": 2, "y": 1}]
    clear = evaluate_traceback(trail, storm_cells=[], width=6, height=6)

    assert clear["blocked"] is False
    assert clear["steps"] == 3
    assert clear["distance_meters"] == 300
    assert clear["reversed_trail"] == list(reversed(trail))

    blocked = evaluate_traceback(trail, storm_cells=[(1, 0)], width=6, height=6)
    assert blocked["blocked"] is True
    assert blocked["blocked_cells"] == [{"x": 1, "y": 0}]
    assert "storm" in blocked["message"].lower()


@pytest.mark.parametrize(
    "start,goal",
    [
        ((-1, 0), (2, 2)),
        ((0, 0), (6, 2)),
        ((True, 0), (2, 2)),
    ],
)
def test_invalid_coordinates_rejected(start, goal):
    grid = _make_grid(width=6, height=6)
    with pytest.raises(ValueError):
        find_shortest_path(grid, start=start, goal=goal)
