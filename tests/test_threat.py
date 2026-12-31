"""Unit tests for the deterministic seismic threat simulation engine (Step 1)."""

import numpy as np
import pytest

from app.services.simulation_engine import generate_terrain
from app.services.threat_engine import (
    CALM_EPSILON,
    TERRAIN_CONDUCTIVITY,
    classify_zone,
    compute_initial_disturbances,
    simulate_threats,
    step_threat,
)


def _make_uniform_terrain(
    width: int = 5,
    height: int = 5,
    terrain_type: str = "open_desert",
    seismic_activity: float = 0.1,
) -> dict:
    """Build a small synthetic terrain dict for isolated mathematical unit tests."""
    grid = [
        [
            {
                "x": x,
                "y": y,
                "terrain_type": terrain_type,
                "spice_density": 0.0,
                "traversal_cost": 1.0,
                "seismic_activity": seismic_activity,
                "threat_level": 0.0,
            }
            for x in range(width)
        ]
        for y in range(height)
    ]
    return {"seed": 0, "width": width, "height": height, "grid": grid}


def test_simulation_is_deterministic_for_same_inputs():
    terrain = generate_terrain(seed=42)
    first = simulate_threats(terrain, step=2, forecast_steps=4)
    second = simulate_threats(terrain, step=2, forecast_steps=4)

    assert first == second


def test_threat_values_stay_within_bounds_even_with_extreme_params():
    terrain = generate_terrain(seed=42)
    result = simulate_threats(
        terrain,
        step=5,
        forecast_steps=5,
        decay_rate=0.0,
        propagation_rate=1.0,
        disturbance_threshold=0.1,
        initial_strength=100.0,
    )

    for row in result["current"]["grid"]:
        for cell in row:
            assert 0.0 <= cell["threat_level"] <= 100.0

    for entry in result["forecast"]:
        for row in entry["threat_grid"]:
            for value in row:
                assert 0.0 <= value <= 100.0


def test_threat_propagates_to_cardinal_neighbours_synchronously():
    initial = np.zeros((5, 5), dtype=np.float64)
    initial[2, 2] = 80.0
    conductivity = np.full((5, 5), TERRAIN_CONDUCTIVITY["open_desert"], dtype=np.float64)

    next_grid, retained, inflow, source = step_threat(
        threat_grid=initial,
        conductivity_grid=conductivity,
        decay_rate=0.18,
        propagation_rate=0.40,
    )

    # All 4 cardinal neighbours receive identical inflow; diagonals remain 0 at step 1.
    # Exact analytical values for d=0.18, p=0.40, open_desert c=0.85, centre T_0=80.0:
    #   centre    = 0.82 * 0.60 * 80.0 = 39.36
    #   neighbour = 0.82 * 0.40 * 0.85 * (80.0 / 4) = 5.576
    assert next_grid[2, 2] == pytest.approx(39.36)
    assert retained[2, 2] == pytest.approx(39.36)
    assert inflow[2, 2] == 0.0
    for nx, ny in ((2, 1), (2, 3), (1, 2), (3, 2)):
        assert next_grid[ny, nx] == pytest.approx(5.576)
        assert inflow[ny, nx] == pytest.approx(5.576)
        assert retained[ny, nx] == 0.0
    assert next_grid[1, 1] == 0.0
    assert next_grid[3, 3] == 0.0
    assert np.all(source == 0.0)


def test_threat_decays_over_time_without_new_disturbances():
    terrain = generate_terrain(seed=42)
    result = simulate_threats(terrain, step=0, forecast_steps=6)

    assert len(result["disturbance_sources"]) > 0
    peaks = [result["current"]["peak_threat"]] + [f["peak_threat"] for f in result["forecast"]]
    means = [result["current"]["mean_threat"]] + [f["mean_threat"] for f in result["forecast"]]

    for earlier, later in zip(peaks, peaks[1:]):
        assert later < earlier
    for earlier, later in zip(means, means[1:]):
        assert later < earlier


def test_terrain_conductivity_and_seismic_activity_influence_threat():
    # Compare rocky vs dunes receiving identical threat from a single adjacent tile.
    initial = np.zeros((3, 3), dtype=np.float64)
    initial[1, 1] = 80.0

    rocky_cond = np.full((3, 3), TERRAIN_CONDUCTIVITY["rocky"], dtype=np.float64)
    dunes_cond = np.full((3, 3), TERRAIN_CONDUCTIVITY["dunes"], dtype=np.float64)
    hazard_cond = np.full((3, 3), TERRAIN_CONDUCTIVITY["hazardous"], dtype=np.float64)

    rocky_next, _, _, _ = step_threat(initial, rocky_cond)
    dunes_next, _, _, _ = step_threat(initial, dunes_cond)
    hazard_next, _, _, _ = step_threat(initial, hazard_cond)

    assert rocky_next[1, 2] < dunes_next[1, 2] < hazard_next[1, 2]

    # Higher seismic activity above threshold produces a higher initial disturbance.
    terrain = _make_uniform_terrain(width=3, height=3, terrain_type="hazardous", seismic_activity=0.5)
    terrain["grid"][0][0]["seismic_activity"] = 0.70
    terrain["grid"][2][2]["seismic_activity"] = 0.90

    initial_grid, sources = compute_initial_disturbances(terrain, disturbance_threshold=0.62)
    assert len(sources) == 2
    assert initial_grid[2, 2] > initial_grid[0, 0] > 0.0


def test_explainability_distinguishes_step_0_sources_from_later_steps():
    terrain = generate_terrain(seed=42)
    step_0 = simulate_threats(terrain, step=0, forecast_steps=2)
    source = step_0["disturbance_sources"][0]
    sx, sy = source["x"], source["y"]

    cell_0 = step_0["current"]["grid"][sy][sx]
    assert cell_0["source_contribution"] == source["initial_threat"]
    assert cell_0["retained_threat"] == 0.0
    assert cell_0["neighbour_inflow"] == 0.0
    assert cell_0["is_origin_source"] is True
    assert cell_0["dominant_factor"] == "seismic_source"

    step_1 = simulate_threats(terrain, step=1, forecast_steps=1)
    cell_1 = step_1["current"]["grid"][sy][sx]
    assert cell_1["source_contribution"] == 0.0
    assert cell_1["retained_threat"] > 0.0
    assert cell_1["is_origin_source"] is True
    assert cell_1["initial_source_threat"] == source["initial_threat"]
    assert cell_1["dominant_factor"] in ("retained_decay", "neighbour_propagation")
    assert cell_1["threat_level"] == pytest.approx(
        cell_1["retained_threat"] + cell_1["neighbour_inflow"],
        abs=0.02,
    )


def test_forecast_is_compact_and_consistent_with_direct_step():
    terrain = generate_terrain(seed=42)
    from_step_0 = simulate_threats(terrain, step=0, forecast_steps=3)
    from_step_1 = simulate_threats(terrain, step=1, forecast_steps=2)

    expected_forecast_keys = {
        "step",
        "is_forecast",
        "peak_threat",
        "mean_threat",
        "peak_cell",
        "zone_summary",
        "threat_grid",
    }
    for entry in from_step_0["forecast"]:
        assert set(entry.keys()) == expected_forecast_keys
        assert entry["is_forecast"] is True
        assert sum(entry["zone_summary"].values()) == 400

    # forecast[0] from step=0 must match current grid from step=1 exactly.
    f0 = from_step_0["forecast"][0]
    c1 = from_step_1["current"]
    assert f0["step"] == c1["step"] == 1
    assert f0["peak_threat"] == c1["peak_threat"]
    assert f0["mean_threat"] == c1["mean_threat"]
    assert f0["zone_summary"] == c1["zone_summary"]

    for y in range(20):
        for x in range(20):
            assert f0["threat_grid"][y][x] == c1["grid"][y][x]["threat_level"]


def test_calm_terrain_with_no_disturbances_edge_case():
    calm_terrain = _make_uniform_terrain(width=4, height=4, seismic_activity=0.2)
    result = simulate_threats(calm_terrain, step=0, forecast_steps=3)

    assert result["disturbance_sources"] == []
    assert result["current"]["peak_threat"] == 0.0
    assert result["current"]["mean_threat"] == 0.0
    assert result["current"]["peak_cell"] is None
    assert result["current"]["zone_summary"] == {"safe": 16, "caution": 0, "danger": 0}
    assert result["current"]["grid"][0][0]["dominant_factor"] == "calm"


def test_external_disturbance_hook_adds_to_source_part_only():
    current = np.zeros((3, 3), dtype=np.float64)
    conductivity = np.full((3, 3), 1.0, dtype=np.float64)
    external = np.zeros((3, 3), dtype=np.float64)
    external[1, 1] = 30.0

    next_grid, retained, inflow, source = step_threat(
        current, conductivity, external_disturbance=external
    )

    assert next_grid[1, 1] == 30.0
    assert source[1, 1] == 30.0
    assert retained[1, 1] == 0.0
    assert inflow[1, 1] == 0.0


def test_classify_zone_thresholds():
    assert classify_zone(0.0) == "safe"
    assert classify_zone(24.99) == "safe"
    assert classify_zone(25.0) == "caution"
    assert classify_zone(59.99) == "caution"
    assert classify_zone(60.0) == "danger"
    assert classify_zone(100.0) == "danger"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"step": -1},
        {"step": 51},
        {"step": True},
        {"forecast_steps": 0},
        {"forecast_steps": 21},
        {"forecast_steps": False},
        {"decay_rate": -0.1},
        {"decay_rate": 0.95},
        {"decay_rate": True},
        {"decay_rate": float("nan")},
        {"propagation_rate": 1.1},
        {"propagation_rate": False},
        {"propagation_rate": float("inf")},
        {"disturbance_threshold": 0.05},
        {"disturbance_threshold": 1.0},
        {"disturbance_threshold": True},
        {"initial_strength": 0.0},
        {"initial_strength": False},
    ],
)
def test_invalid_parameters_raise_value_error(kwargs):
    terrain = _make_uniform_terrain()
    with pytest.raises(ValueError):
        simulate_threats(terrain, **kwargs)


def test_corner_and_edge_neighbour_averaging():
    # On a 3x3 uniform open_desert grid with only corner (0,0) = 80.0:
    # Edge cell (1,0) has 3 valid neighbours (mean = 80/3).
    # On a separate grid with only edge (1,0) = 80.0:
    # Corner cell (0,0) has 2 valid neighbours (mean = 80/2 = 40.0).
    conductivity = np.full((3, 3), TERRAIN_CONDUCTIVITY["open_desert"], dtype=np.float64)

    corner_source = np.zeros((3, 3), dtype=np.float64)
    corner_source[0, 0] = 80.0
    next_from_corner, _, _, _ = step_threat(corner_source, conductivity)
    assert next_from_corner[0, 1] == pytest.approx(0.82 * 0.40 * 0.85 * (80.0 / 3.0))

    edge_source = np.zeros((3, 3), dtype=np.float64)
    edge_source[0, 1] = 80.0
    next_from_edge, _, _, _ = step_threat(edge_source, conductivity)
    assert next_from_edge[0, 0] == pytest.approx(0.82 * 0.40 * 0.85 * (80.0 / 2.0))


def test_multi_step_forecast_consistency_at_step_3():
    terrain = generate_terrain(seed=42)
    from_step_0 = simulate_threats(terrain, step=0, forecast_steps=4)
    from_step_3 = simulate_threats(terrain, step=3, forecast_steps=1)

    f2 = from_step_0["forecast"][2]
    c3 = from_step_3["current"]
    assert f2["step"] == c3["step"] == 3
    assert f2["peak_threat"] == c3["peak_threat"]
    assert f2["mean_threat"] == c3["mean_threat"]
    assert f2["zone_summary"] == c3["zone_summary"]

    for y in range(20):
        for x in range(20):
            assert f2["threat_grid"][y][x] == c3["grid"][y][x]["threat_level"]


def test_worst_case_hazardous_terrain_decays_under_default_params():
    terrain = _make_uniform_terrain(
        width=4, height=4, terrain_type="hazardous", seismic_activity=0.9
    )
    result = simulate_threats(terrain, step=0, forecast_steps=5)

    means = [result["current"]["mean_threat"]] + [f["mean_threat"] for f in result["forecast"]]
    for earlier, later in zip(means, means[1:]):
        assert later < earlier


def test_non_origin_neighbour_explanation_reports_propagation():
    terrain = _make_uniform_terrain(
        width=3, height=3, terrain_type="open_desert", seismic_activity=0.1
    )
    terrain["grid"][1][1]["terrain_type"] = "hazardous"
    terrain["grid"][1][1]["seismic_activity"] = 0.9

    result = simulate_threats(terrain, step=1, forecast_steps=1)
    neighbour = result["current"]["grid"][1][2]

    assert neighbour["is_origin_source"] is False
    assert neighbour["source_contribution"] == 0.0
    assert neighbour["retained_threat"] == 0.0
    assert neighbour["neighbour_inflow"] > 0.0
    assert neighbour["dominant_factor"] == "neighbour_propagation"
    assert "neighbouring cells" in neighbour["summary"]


def test_origin_source_below_calm_epsilon_not_mislabeled_calm():
    # With threshold=0.62 and strength=95.0, seismic=0.6201 gives ~0.025 < CALM_EPSILON (0.05).
    terrain = _make_uniform_terrain(
        width=3, height=3, terrain_type="hazardous", seismic_activity=0.2
    )
    terrain["grid"][1][1]["seismic_activity"] = 0.6201

    result = simulate_threats(terrain, step=0, forecast_steps=1)
    cell = result["current"]["grid"][1][1]

    assert 0.0 < cell["source_contribution"] < CALM_EPSILON
    assert cell["is_origin_source"] is True
    assert cell["dominant_factor"] == "seismic_source"
    assert "No significant seismic disturbance" not in cell["summary"]


def test_tiny_positive_threat_still_reports_peak_cell():
    terrain = _make_uniform_terrain(
        width=3, height=3, terrain_type="hazardous", seismic_activity=0.2
    )
    terrain["grid"][1][2]["seismic_activity"] = 0.62001

    result = simulate_threats(terrain, step=0, forecast_steps=1)
    current = result["current"]

    assert current["peak_cell"] is not None
    assert current["peak_cell"]["x"] == 2
    assert current["peak_cell"]["y"] == 1
    assert current["peak_threat"] == 0.0


def test_clipping_exposes_raw_total_and_clipped_amount():
    terrain = _make_uniform_terrain(
        width=3, height=3, terrain_type="hazardous", seismic_activity=0.98
    )
    # With decay=0, propagation=1, and hazardous c=1.25, step 1 multiplies by 1.25 -> > 100.
    result = simulate_threats(
        terrain,
        step=1,
        forecast_steps=1,
        decay_rate=0.0,
        propagation_rate=1.0,
        disturbance_threshold=0.5,
        initial_strength=100.0,
    )
    cell = result["current"]["grid"][1][1]

    assert cell["threat_level"] == 100.0
    assert cell["raw_total"] > 100.0
    assert cell["clipped_amount"] == pytest.approx(cell["raw_total"] - 100.0, abs=0.02)
    assert "Capped at 100.0" in cell["summary"]


@pytest.mark.parametrize(
    "bad_seismic",
    [None, True, False, "0.5", -0.01, 1.01, float("nan"), float("inf")],
)
def test_invalid_seismic_activity_rejected(bad_seismic):
    terrain = _make_uniform_terrain(width=2, height=2)
    terrain["grid"][0][0]["seismic_activity"] = bad_seismic

    with pytest.raises(ValueError):
        compute_initial_disturbances(terrain)


def test_missing_seismic_activity_and_bad_terrain_type_rejected():
    missing_terrain = _make_uniform_terrain(width=2, height=2)
    del missing_terrain["grid"][0][0]["seismic_activity"]
    with pytest.raises(ValueError):
        compute_initial_disturbances(missing_terrain)

    bad_type_terrain = _make_uniform_terrain(width=2, height=2)
    bad_type_terrain["grid"][0][0]["terrain_type"] = "lava_fields"
    with pytest.raises(ValueError):
        simulate_threats(bad_type_terrain)


def test_direct_call_validation_on_step_threat_and_compute_initial():
    valid_grid = np.zeros((2, 2), dtype=np.float64)
    valid_cond = np.ones((2, 2), dtype=np.float64)

    with pytest.raises(ValueError):
        step_threat(valid_grid, valid_cond, decay_rate=True)
    with pytest.raises(ValueError):
        step_threat(valid_grid, valid_cond, propagation_rate=1.5)
    with pytest.raises(ValueError):
        step_threat(np.array([[True, False], [False, False]]), valid_cond)
    with pytest.raises(ValueError):
        step_threat(np.array([[0.0, -1.0], [0.0, 0.0]]), valid_cond)
    with pytest.raises(ValueError):
        step_threat(np.array([[0.0, float("nan")], [0.0, 0.0]]), valid_cond)
    with pytest.raises(ValueError):
        step_threat(valid_grid, np.ones((3, 3), dtype=np.float64))
    with pytest.raises(ValueError):
        step_threat(valid_grid, valid_cond, external_disturbance=np.ones((2, 3)))

    with pytest.raises(ValueError):
        compute_initial_disturbances(_make_uniform_terrain(), disturbance_threshold=1.0)
    with pytest.raises(ValueError):
        compute_initial_disturbances(_make_uniform_terrain(), initial_strength=True)
