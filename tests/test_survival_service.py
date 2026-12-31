"""Unit tests for Survival Mode environment, storm, and water calculator (Milestone S2)."""

import copy
import pytest

from app.services.pathfinder import find_shortest_path
from app.services.simulation_engine import generate_terrain
from app.services.survival_service import (
    calculate_water_survival,
    classify_water_status,
    estimate_route_water_litres,
    evaluate_nearest_help,
    generate_storm_cells,
    generate_survival_locations,
)


def test_survival_locations_are_deterministic_valid_and_do_not_mutate_terrain():
    terrain = generate_terrain(seed=42)
    snapshot = copy.deepcopy(terrain)

    first = generate_survival_locations(terrain)
    second = generate_survival_locations(terrain)
    other = generate_survival_locations(generate_terrain(seed=99))

    assert first == second
    assert terrain == snapshot  # Never mutate original terrain_data
    assert len(first["water_points"]) == 2
    assert len(first["shelters"]) == 2

    all_locs = first["water_points"] + first["shelters"]
    base_coord = (terrain["base_camp"]["x"], terrain["base_camp"]["y"])
    coords = set()

    for loc in all_locs:
        coord = (loc["x"], loc["y"])
        assert 0 <= loc["x"] < 20
        assert 0 <= loc["y"] < 20
        assert coord != base_coord
        assert coord not in coords
        assert terrain["grid"][loc["y"]][loc["x"]]["terrain_type"] != "hazardous"
        coords.add(coord)

    # Different seeds produce different location layouts.
    assert first != other


def test_storm_generation_is_deterministic_and_blocks_pathfinder():
    terrain = generate_terrain(seed=42)
    grid = terrain["grid"]
    crew = {"x": 2, "y": 10}
    goal = {"x": 10, "y": 10}

    calm_route = find_shortest_path(grid, crew, goal, storm_cells=[])
    storm_a = generate_storm_cells(
        terrain, step=0, active=True, route_path=calm_route["path"], protected_coords=[crew, goal]
    )
    storm_b = generate_storm_cells(
        terrain, step=0, active=True, route_path=calm_route["path"], protected_coords=[crew, goal]
    )

    assert storm_a == storm_b
    assert len(storm_a) > 0
    assert {"x": crew["x"], "y": crew["y"]} not in storm_a
    assert {"x": goal["x"], "y": goal["y"]} not in storm_a

    # Inactive storm returns no blocked cells.
    assert generate_storm_cells(terrain, step=0, active=False) == []

    # Storm actually forces a longer detour route in A*.
    storm_route = find_shortest_path(grid, crew, goal, storm_cells=storm_a)
    assert storm_route["reachable"] is True
    assert storm_route["steps"] >= calm_route["steps"]
    storm_set = {(c["x"], c["y"]) for c in storm_a}
    for point in storm_route["path"]:
        assert (point["x"], point["y"]) not in storm_set


def test_water_calculator_hand_calculated_rates_and_40c_adjustment():
    # Resting, < 40C: 0.5 L/person/hr * 2 people = 1.0 L/hr -> 6.0 L lasts 6.0 hours (Safe).
    rest_cool = calculate_water_survival(water_litres=6.0, people=2, activity="resting", temperature_c=30.0)
    assert rest_cool["hourly_rate_per_person"] == 0.5
    assert rest_cool["heat_adjusted"] is False
    assert rest_cool["total_hourly_consumption"] == 1.0
    assert rest_cool["estimated_hours_remaining"] == 6.0
    assert rest_cool["status"] == "safe"

    # Walking, >= 40C: 1.0 * 1.25 = 1.25 L/person/hr * 2 people = 2.5 L/hr -> 10.0 L lasts 4.0 hours (Caution).
    walk_hot = calculate_water_survival(water_litres=10.0, people=2, activity="walking", temperature_c=40.0)
    assert walk_hot["hourly_rate_per_person"] == 1.25
    assert walk_hot["heat_adjusted"] is True
    assert walk_hot["total_hourly_consumption"] == 2.5
    assert walk_hot["estimated_hours_remaining"] == 4.0
    assert walk_hot["status"] == "caution"
    assert walk_hot["series"][0] == {"hour": 0, "water_litres": 10.0}
    assert walk_hot["series"][-1] == {"hour": 4, "water_litres": 0.0}
    assert "not medical advice" in walk_hot["disclaimer"].lower()


def test_water_status_exact_guide_thresholds():
    assert classify_water_status(6.0) == "safe"
    assert classify_water_status(5.99) == "caution"
    assert classify_water_status(3.0) == "caution"
    assert classify_water_status(2.99) == "danger"
    assert classify_water_status(0.0) == "danger"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"water_litres": 0.0},
        {"water_litres": -5.0},
        {"water_litres": True},
        {"water_litres": float("nan")},
        {"people": 0},
        {"people": -1},
        {"people": True},
        {"activity": "running"},
        {"temperature_c": -20.0},
        {"temperature_c": 80.0},
        {"temperature_c": float("inf")},
    ],
)
def test_water_calculator_rejects_invalid_inputs(kwargs):
    params = {"water_litres": 5.0, "people": 2, "activity": "resting", "temperature_c": 30.0}
    params.update(kwargs)
    with pytest.raises(ValueError):
        calculate_water_survival(**params)


def test_estimate_route_water_and_nearest_help_integration():
    # 2.0 hours walking, 2 people, 40C -> 2 * 2 * 1.0 * 1.25 = 5.0 L.
    assert estimate_route_water_litres(2.0, people=2, temperature_c=40.0) == 5.0
    assert estimate_route_water_litres(None, people=2, temperature_c=40.0) is None

    terrain = generate_terrain(seed=42)
    crew = {"x": 10, "y": 10}
    help_info = evaluate_nearest_help(terrain, crew_pos=crew, people=2, temperature_c=35.0)

    assert help_info["total_count"] == 5  # 2 water + 2 shelters + base camp
    assert help_info["best_destination"] is not None
    assert help_info["best_destination"]["route"]["estimated_water_litres"] is not None
    assert "straight_distance_meters" in help_info["base_camp_info"]
