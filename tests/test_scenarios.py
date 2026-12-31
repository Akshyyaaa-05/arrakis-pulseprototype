"""Unit tests for counterfactual scenario orchestration and comparison (Milestone 6)."""

import pytest

from app.services.comparison_service import compare_scenarios
from app.services.scenario_service import run_counterfactual_scenarios
from app.services.simulation_engine import generate_terrain


def _make_synthetic_terrain(
    width: int = 6,
    height: int = 6,
    base_camp: dict | None = None,
    sites: list[dict] | None = None,
    seismic_overrides: dict[tuple[int, int], float] | None = None,
    terrain_overrides: dict[tuple[int, int], str] | None = None,
    spice_overrides: dict[tuple[int, int], float] | None = None,
) -> dict:
    """Create a minimal synthetic terrain dict for isolated scenario tests."""
    cost_map = {
        "open_desert": 1.0,
        "dunes": 2.0,
        "rocky": 3.0,
        "hazardous": 5.0,
    }
    seismic_overrides = seismic_overrides or {}
    terrain_overrides = terrain_overrides or {}
    spice_overrides = spice_overrides or {}

    grid = []
    for y in range(height):
        row = []
        for x in range(width):
            t_type = terrain_overrides.get((x, y), "open_desert")
            row.append(
                {
                    "x": x,
                    "y": y,
                    "terrain_type": t_type,
                    "spice_density": spice_overrides.get((x, y), 60.0),
                    "traversal_cost": cost_map[t_type],
                    "seismic_activity": seismic_overrides.get((x, y), 0.1),
                    "threat_level": 0.0,
                }
            )
        grid.append(row)

    return {
        "seed": 11,
        "width": width,
        "height": height,
        "base_camp": base_camp or {"x": 0, "y": 0, "name": "Base"},
        "extraction_sites": (
            sites
            if sites is not None
            else [
                {"id": "SITE-1", "x": 2, "y": 0, "spice_density": 60.0},
                {"id": "SITE-2", "x": 4, "y": 0, "spice_density": 50.0},
            ]
        ),
        "terrain_summary": {"open_desert": width * height, "dunes": 0, "rocky": 0, "hazardous": 0},
        "grid": grid,
    }


def _get_scenario(comparison: dict, strategy: str) -> dict:
    return next(item for item in comparison["scenarios"] if item["strategy"] == strategy)


def test_counterfactual_scenarios_are_deterministic():
    terrain = generate_terrain(seed=42)
    first = compare_scenarios(run_counterfactual_scenarios(terrain, step=0, wait_steps=3))
    second = compare_scenarios(run_counterfactual_scenarios(terrain, step=0, wait_steps=3))

    assert first == second


def test_wait_accounts_for_standby_water_and_flat_threat_does_not_win():
    # Calm terrain: threat stays flat at 0.0, so waiting adds standby water (6.0 WU)
    # and MUST score lower than Extract Now.
    terrain = _make_synthetic_terrain(
        spice_overrides={(2, 0): 80.0, (4, 0): 50.0},
        sites=[
            {"id": "SITE-1", "x": 2, "y": 0},
            {"id": "SITE-2", "x": 4, "y": 0},
        ],
    )
    result = compare_scenarios(
        run_counterfactual_scenarios(terrain, step=0, wait_steps=3, wait_water_per_step=2.0)
    )
    now = _get_scenario(result, "extract_now")
    wait = _get_scenario(result, "wait")

    assert wait["wait_standby_water"] == pytest.approx(6.0)
    assert wait["metrics"]["estimated_water"] == pytest.approx(
        now["metrics"]["estimated_water"] + 6.0, abs=0.02
    )
    assert wait["metrics"]["water_remaining"] == pytest.approx(
        now["metrics"]["water_remaining"] - 6.0, abs=0.02
    )
    assert wait["threat_trend"] == "flat"
    assert "flat" in wait["explanation"].lower()
    assert wait["scores"]["total_score"] < now["scores"]["total_score"]
    assert result["recommended_strategy"] == "extract_now"


def test_wait_rescues_high_threat_site_when_threat_decays():
    # Put a strong seismic disturbance on hazardous neighbour (2, 1) so SITE-1 at (2, 0)
    # has elevated threat at step 1 (> max_threat=5.0), then decays below 5.0 by step 5.
    terrain = _make_synthetic_terrain(
        width=6,
        height=6,
        base_camp={"x": 0, "y": 0, "name": "Base"},
        sites=[{"id": "ONLY-SITE", "x": 2, "y": 0}],
        terrain_overrides={(2, 1): "hazardous", (2, 0): "open_desert"},
        seismic_overrides={(2, 1): 0.99},
        spice_overrides={(2, 0): 85.0},
    )
    result = compare_scenarios(
        run_counterfactual_scenarios(
            terrain,
            step=1,
            wait_steps=4,
            wait_water_per_step=2.0,
            max_threat=5.0,
            water_budget=100.0,
        )
    )
    now = _get_scenario(result, "extract_now")
    wait = _get_scenario(result, "wait")
    relocate = _get_scenario(result, "relocate")

    assert now["feasible"] is False
    assert wait["threat_trend"] == "improved"
    assert wait["threat_change"] < 0.0
    assert wait["feasible"] is True
    assert relocate["available"] is False
    assert relocate["feasible"] is False
    assert result["recommended_strategy"] == "wait"
    assert "improved" in wait["explanation"].lower()


def test_wait_becomes_infeasible_when_standby_water_exhausts_budget():
    terrain = _make_synthetic_terrain(
        spice_overrides={(2, 0): 60.0},
        sites=[{"id": "SITE-1", "x": 2, "y": 0}],
    )
    # With water_budget=30.0, base_overhead=10, travel_water=2.6, processing_water=12.0 -> 24.6 WU.
    # Extract Now is feasible (5.4 WU left). Wait adds 10.0 WU -> 34.6 WU > 30.0 WU.
    result = compare_scenarios(
        run_counterfactual_scenarios(
            terrain,
            step=0,
            wait_steps=5,
            wait_water_per_step=2.0,
            water_budget=30.0,
        )
    )
    now = _get_scenario(result, "extract_now")
    wait = _get_scenario(result, "wait")

    assert now["feasible"] is True
    assert wait["feasible"] is False
    assert wait["metrics"]["water_remaining"] < 0.0
    assert result["recommended_strategy"] == "extract_now"


def test_relocate_always_selects_distinct_alternative_site():
    terrain = generate_terrain(seed=42)
    result = compare_scenarios(run_counterfactual_scenarios(terrain, step=0, wait_steps=3))

    now = _get_scenario(result, "extract_now")
    relocate = _get_scenario(result, "relocate")

    assert relocate["available"] is True
    assert relocate["target_site"]["id"] != now["target_site"]["id"]


def test_all_infeasible_sets_no_viable_strategy():
    terrain = _make_synthetic_terrain(
        spice_overrides={(2, 0): 60.0, (4, 0): 50.0},
        sites=[
            {"id": "SITE-1", "x": 2, "y": 0},
            {"id": "SITE-2", "x": 4, "y": 0},
        ],
    )
    result = compare_scenarios(
        run_counterfactual_scenarios(
            terrain,
            step=0,
            wait_steps=2,
            water_budget=5.0,
        )
    )

    assert result["recommended_strategy"] is None
    assert result["mission_outcome"] == "no_viable_strategy"
    assert result["summary"]["feasible_count"] == 0
    assert "no viable strategy" in result["recommendation_reason"].lower()


def test_deltas_and_resource_efficiency_math():
    terrain = _make_synthetic_terrain(
        spice_overrides={(2, 0): 80.0, (4, 0): 60.0},
        sites=[
            {"id": "SITE-1", "x": 2, "y": 0},
            {"id": "SITE-2", "x": 4, "y": 0},
        ],
    )
    result = compare_scenarios(
        run_counterfactual_scenarios(terrain, step=0, wait_steps=3, wait_water_per_step=2.0)
    )
    now = _get_scenario(result, "extract_now")
    wait = _get_scenario(result, "wait")

    assert now["deltas_vs_extract_now"] == {
        "yield_delta": 0.0,
        "water_delta": 0.0,
        "travel_delta": 0.0,
        "threat_delta": 0.0,
        "score_delta": 0.0,
    }
    expected_eff = round(now["metrics"]["expected_yield"] / now["metrics"]["estimated_water"], 3)
    assert now["resource_efficiency"] == expected_eff
    assert wait["deltas_vs_extract_now"]["water_delta"] == pytest.approx(6.0, abs=0.02)
    assert wait["deltas_vs_extract_now"]["yield_delta"] == 0.0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"step": -1},
        {"step": 49},
        {"step": True},
        {"wait_steps": 0},
        {"wait_steps": 21},
        {"wait_steps": False},
        {"step": 47, "wait_steps": 3},
        {"wait_water_per_step": -1.0},
        {"wait_water_per_step": True},
        {"wait_water_per_step": float("nan")},
        {"wait_water_per_step": float("inf")},
    ],
)
def test_invalid_scenario_params_raise_value_error(kwargs):
    terrain = _make_synthetic_terrain()
    with pytest.raises(ValueError):
        run_counterfactual_scenarios(terrain, **kwargs)
