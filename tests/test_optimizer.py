"""Unit tests for the deterministic extraction site planner (Milestone 5)."""

import pytest

from app.services.optimizer import (
    estimate_corridor_travel,
    evaluate_site,
    plan_extraction,
)
from app.services.simulation_engine import generate_terrain
from app.services.threat_engine import simulate_threats


def _make_synthetic_case(
    width: int = 6,
    height: int = 6,
    terrain_type: str = "open_desert",
    traversal_cost: float = 1.0,
    spice_density: float = 50.0,
    threat_level: float = 0.0,
    threat_zone: str = "safe",
    base_camp: dict | None = None,
    sites: list[dict] | None = None,
) -> tuple[dict, dict]:
    """Create minimal synthetic terrain and threat dicts for isolated optimizer tests."""
    terrain_grid = [
        [
            {
                "x": x,
                "y": y,
                "terrain_type": terrain_type,
                "spice_density": spice_density,
                "traversal_cost": traversal_cost,
                "seismic_activity": 0.1,
                "threat_level": 0.0,
            }
            for x in range(width)
        ]
        for y in range(height)
    ]
    threat_grid = [
        [
            {
                "x": x,
                "y": y,
                "threat_level": threat_level,
                "zone": threat_zone,
            }
            for x in range(width)
        ]
        for y in range(height)
    ]
    terrain_data = {
        "seed": 7,
        "width": width,
        "height": height,
        "base_camp": base_camp or {"x": 0, "y": 0, "name": "Base"},
        "extraction_sites": sites if sites is not None else [{"id": "S-A", "x": 3, "y": 0}],
        "grid": terrain_grid,
    }
    threat_data = {"current": {"step": 0, "grid": threat_grid}}
    return terrain_data, threat_data


def test_plan_is_deterministic_for_identical_inputs():
    terrain = generate_terrain(seed=42)
    threat = simulate_threats(terrain, step=1, forecast_steps=1)

    first = plan_extraction(terrain, threat)
    second = plan_extraction(terrain, threat)

    assert first == second


def test_zero_distance_base_camp_equals_site():
    terrain, threat = _make_synthetic_case(
        base_camp={"x": 2, "y": 2, "name": "Base"},
        sites=[{"id": "HOME-SITE", "x": 2, "y": 2}],
        spice_density=60.0,
    )

    result = evaluate_site(
        site=terrain["extraction_sites"][0],
        base_camp=terrain["base_camp"],
        terrain_grid=terrain["grid"],
        threat_grid=threat["current"]["grid"],
    )
    metrics = result["metrics"]

    assert metrics["manhattan_distance"] == 0
    assert metrics["sampled_cells"] == 0
    assert metrics["avg_corridor_cost"] == 0.0
    assert metrics["round_trip_travel_cost"] == 0.0
    assert metrics["travel_water_cost"] == 0.0
    assert metrics["hazardous_corridor_cells"] == 0
    # Base overhead (10.0) + 0.25 * (60.0 * 0.80 = 48.0) = 22.0
    assert metrics["estimated_water"] == pytest.approx(22.0)


def test_corridor_travel_math_and_hazardous_warning():
    terrain, threat = _make_synthetic_case(
        width=5,
        height=1,
        terrain_type="open_desert",
        traversal_cost=1.0,
        spice_density=70.0,
        base_camp={"x": 0, "y": 0, "name": "Base"},
        sites=[{"id": "EAST-1", "x": 4, "y": 0}],
    )
    # Place 1 hazardous tile (cost 5.0) along the straight corridor (0,0) -> (4,0).
    terrain["grid"][0][2]["terrain_type"] = "hazardous"
    terrain["grid"][0][2]["traversal_cost"] = 5.0

    travel = estimate_corridor_travel(
        terrain["base_camp"], terrain["extraction_sites"][0], terrain["grid"]
    )
    # Sampled cells: (1,0)=1.0, (2,0)=5.0, (3,0)=1.0, (4,0)=1.0 -> avg = 2.0
    assert travel["manhattan_distance"] == 4
    assert travel["sampled_cells"] == 4
    assert travel["avg_corridor_cost"] == pytest.approx(2.0)
    assert travel["round_trip_travel_cost"] == pytest.approx(16.0)
    assert travel["hazardous_corridor_cells"] == 1

    evaluated = evaluate_site(
        site=terrain["extraction_sites"][0],
        base_camp=terrain["base_camp"],
        terrain_grid=terrain["grid"],
        threat_grid=threat["current"]["grid"],
    )
    assert evaluated["metrics"]["hazardous_corridor_cells"] == 1
    assert "hazardous terrain cell" in evaluated["explanation"]
    assert "does not represent a safe or navigable route" in evaluated["explanation"]


def test_score_components_and_weighted_sum_consistency():
    terrain, threat = _make_synthetic_case(
        width=20,
        height=20,
        spice_density=80.0,
        threat_level=20.0,
        threat_zone="safe",
        base_camp={"x": 0, "y": 0, "name": "Base"},
        sites=[{"id": "S-EXACT", "x": 5, "y": 0}],
    )
    plan = plan_extraction(terrain, threat, water_budget=100.0)
    site = plan["ranked_sites"][0]
    scores = site["scores"]
    metrics = site["metrics"]

    # Hand-checked:
    #   expected_yield = 80 * 0.8 = 64.0
    #   round_trip = 2 * 5 * 1.0 = 10.0
    #   estimated_water = 10.0 + 0.65 * 10.0 + 0.25 * 64.0 = 32.5
    #   water_efficiency = 100.0 - 32.5 = 67.5
    assert metrics["expected_yield"] == 64.0
    assert metrics["estimated_water"] == 32.5
    assert scores["water_efficiency"] == pytest.approx(67.5)
    assert scores["yield_score"] == 80.0
    assert scores["safety_score"] == 80.0
    assert 0.0 <= scores["total_score"] <= 100.0

    contrib_sum = sum(scores["weighted_contributions"].values())
    assert contrib_sum == pytest.approx(scores["total_score"], abs=0.02)

    for key in (
        "yield_score",
        "safety_score",
        "travel_efficiency",
        "water_efficiency",
        "total_score",
    ):
        assert key in plan["assumptions"]["scoring_components"]


def test_feasible_site_always_ranks_above_higher_scoring_infeasible_site():
    terrain, threat = _make_synthetic_case(
        base_camp={"x": 0, "y": 0, "name": "Base"},
        sites=[
            {"id": "RICH-DANGER", "x": 1, "y": 0},
            {"id": "MODEST-SAFE", "x": 2, "y": 0},
        ],
    )
    # Rich site exceeds max_threat (65 > 60), modest site is safe and feasible.
    terrain["grid"][0][1]["spice_density"] = 98.0
    threat["current"]["grid"][0][1]["threat_level"] = 65.0
    threat["current"]["grid"][0][1]["zone"] = "danger"

    terrain["grid"][0][2]["spice_density"] = 45.0
    threat["current"]["grid"][0][2]["threat_level"] = 5.0
    threat["current"]["grid"][0][2]["zone"] = "safe"

    plan = plan_extraction(terrain, threat, max_threat=60.0)
    assert plan["recommended_site"]["id"] == "MODEST-SAFE"
    assert plan["ranked_sites"][0]["id"] == "MODEST-SAFE"
    assert plan["ranked_sites"][0]["feasible"] is True
    assert plan["ranked_sites"][1]["id"] == "RICH-DANGER"
    assert plan["ranked_sites"][1]["feasible"] is False
    assert any("threat" in reason.lower() for reason in plan["ranked_sites"][1]["infeasibility_reasons"])


def test_infeasible_site_collects_multiple_reasons_and_all_infeasible_returns_none():
    terrain, threat = _make_synthetic_case(
        base_camp={"x": 0, "y": 0, "name": "Base"},
        sites=[{"id": "DOOMED", "x": 5, "y": 5}],
        terrain_type="hazardous",
        traversal_cost=5.0,
        spice_density=10.0,
        threat_level=80.0,
        threat_zone="danger",
    )
    plan = plan_extraction(terrain, threat, water_budget=20.0, max_threat=60.0, min_spice=20.0)
    site = plan["ranked_sites"][0]

    assert plan["recommended_site"] is None
    assert plan["summary"] == {"total_sites": 1, "feasible_count": 0, "infeasible_count": 1}
    assert len(site["infeasibility_reasons"]) == 4
    assert "not recommended" in plan["recommendation_reason"].lower()


def test_deterministic_tie_breaking_uses_threat_water_then_site_id():
    terrain, threat = _make_synthetic_case(
        base_camp={"x": 0, "y": 0, "name": "Base"},
        sites=[
            {"id": "SITE-B", "x": 2, "y": 0},
            {"id": "SITE-A", "x": 0, "y": 2},
        ],
        spice_density=50.0,
    )
    plan = plan_extraction(terrain, threat)
    assert [site["id"] for site in plan["ranked_sites"]] == ["SITE-A", "SITE-B"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"water_budget": 0.0},
        {"water_budget": -10.0},
        {"water_budget": True},
        {"water_budget": float("nan")},
        {"max_threat": 101.0},
        {"min_spice": -1.0},
        {"harvest_efficiency": 0.05},
        {"base_water_overhead": -1.0},
        {"water_per_travel_cost": float("inf")},
        {"water_per_spice_unit": False},
        {"weights": {"yield": 0.5, "safety": 0.5, "travel": 0.1, "water": 0.1}},
        {"weights": {"yield": 1.0}},
    ],
)
def test_invalid_optimizer_parameters_raise_value_error(kwargs):
    terrain, threat = _make_synthetic_case()
    with pytest.raises(ValueError):
        plan_extraction(terrain, threat, **kwargs)
