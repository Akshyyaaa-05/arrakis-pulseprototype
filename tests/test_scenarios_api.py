"""Focused Flask API tests for GET /api/scenarios/compare (Milestone 6)."""

from pathlib import Path
import pytest

from app import create_app
from app.services.comparison_service import compare_scenarios
from app.services.scenario_service import run_counterfactual_scenarios


@pytest.fixture()
def app(tmp_path: Path):
    """Create a Flask app wired to an isolated temporary SQLite database."""
    return create_app(
        "testing",
        config_overrides={"DATABASE_PATH": str(tmp_path / "test_scenarios_api.db")},
    )


@pytest.fixture()
def client(app):
    """Return a Flask test client for sending requests without a live server."""
    return app.test_client()


def test_default_compare_endpoint_structure(client, app):
    response = client.get("/api/scenarios/compare")

    assert response.status_code == 200
    assert response.is_json
    payload = response.get_json()

    expected_keys = {
        "seed",
        "starting_step",
        "wait_steps",
        "comparison_version",
        "comparison_type",
        "disclaimer",
        "constraints",
        "assumptions",
        "shared_terrain_summary",
        "base_camp",
        "recommended_strategy",
        "mission_outcome",
        "recommendation_reason",
        "summary",
        "scenarios",
    }
    assert expected_keys.issubset(payload.keys())
    assert payload["seed"] == app.config["DEFAULT_SEED"]
    assert payload["starting_step"] == 0
    assert payload["wait_steps"] == app.config["SCENARIO_DEFAULT_WAIT_STEPS"]
    assert payload["assumptions"]["wait_water_per_step"] == app.config["SCENARIO_WAIT_WATER_PER_STEP"]
    assert payload["summary"]["total_scenarios"] == 3
    strategies = {item["strategy"] for item in payload["scenarios"]}
    assert strategies == {"extract_now", "wait", "relocate"}
    assert "simulated" in payload["disclaimer"].lower()


def test_compare_endpoint_is_deterministic_and_matches_services(app, client):
    terrain = client.get("/api/terrain?seed=42").get_json()
    expected = compare_scenarios(
        run_counterfactual_scenarios(
            terrain_data=terrain,
            step=1,
            wait_steps=3,
            wait_water_per_step=app.config["SCENARIO_WAIT_WATER_PER_STEP"],
            water_budget=app.config["EXTRACTION_WATER_BUDGET"],
            max_threat=app.config["EXTRACTION_MAX_THREAT"],
            min_spice=app.config["EXTRACTION_MIN_SPICE"],
            harvest_efficiency=app.config["EXTRACTION_HARVEST_EFFICIENCY"],
            base_water_overhead=app.config["EXTRACTION_BASE_WATER_OVERHEAD"],
            water_per_travel_cost=app.config["EXTRACTION_WATER_PER_TRAVEL_COST"],
            water_per_spice_unit=app.config["EXTRACTION_WATER_PER_SPICE_UNIT"],
            weights={
                "yield": app.config["EXTRACTION_WEIGHT_YIELD"],
                "safety": app.config["EXTRACTION_WEIGHT_SAFETY"],
                "travel": app.config["EXTRACTION_WEIGHT_TRAVEL"],
                "water": app.config["EXTRACTION_WEIGHT_WATER"],
            },
            decay_rate=app.config["THREAT_DECAY_RATE"],
            propagation_rate=app.config["THREAT_PROPAGATION_RATE"],
            disturbance_threshold=app.config["THREAT_DISTURBANCE_THRESHOLD"],
            initial_strength=app.config["THREAT_INITIAL_STRENGTH"],
        )
    )

    first = client.get("/api/scenarios/compare?seed=42&step=1&wait_steps=3")
    second = client.get("/api/scenarios/compare?seed=42&step=1&wait_steps=3")
    assert first.status_code == 200
    assert first.get_json() == second.get_json() == expected


def test_compare_endpoint_forwards_config_overrides(tmp_path: Path):
    custom_app = create_app(
        "testing",
        config_overrides={
            "DATABASE_PATH": str(tmp_path / "cfg_override.db"),
            "SCENARIO_DEFAULT_WAIT_STEPS": 4,
            "SCENARIO_WAIT_WATER_PER_STEP": 3.5,
            "EXTRACTION_WATER_BUDGET": 120.0,
        },
    )
    payload = custom_app.test_client().get("/api/scenarios/compare?seed=42").get_json()

    assert payload["wait_steps"] == 4
    assert payload["assumptions"]["wait_water_per_step"] == 3.5
    assert payload["assumptions"]["wait_standby_water"] == 14.0
    assert payload["constraints"]["water_budget"] == 120.0


def test_combined_horizon_boundary_49_allowed_and_50_rejected(client):
    ok_resp = client.get("/api/scenarios/compare?seed=42&step=46&wait_steps=3")
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["starting_step"] == 46
    assert ok_resp.get_json()["wait_steps"] == 3

    bad_resp = client.get("/api/scenarios/compare?seed=42&step=47&wait_steps=3")
    assert bad_resp.status_code == 400
    assert bad_resp.is_json
    assert "step + wait_steps" in bad_resp.get_json()["error"]


@pytest.mark.parametrize(
    "query",
    [
        "seed=abc",
        "seed=-1",
        "step=-1",
        "step=49",
        "wait_steps=0",
        "wait_steps=21",
        "wait_steps=2.5",
        "water_budget=0",
        "water_budget=nan",
        "water_budget=inf",
        "max_threat=101",
        "min_spice=-1",
    ],
)
def test_invalid_query_parameters_return_400(client, query):
    response = client.get(f"/api/scenarios/compare?{query}")

    assert response.status_code == 400
    assert response.is_json
    payload = response.get_json()
    assert payload["status_code"] == 400
    assert isinstance(payload["error"], str) and payload["error"]


def test_invalid_server_config_and_unexpected_errors_return_clean_500(tmp_path: Path, monkeypatch):
    bad_app = create_app(
        "testing",
        config_overrides={
            "DATABASE_PATH": str(tmp_path / "bad_cfg.db"),
            "SCENARIO_WAIT_WATER_PER_STEP": -2.0,
        },
    )
    cfg_resp = bad_app.test_client().get("/api/scenarios/compare?seed=42")
    assert cfg_resp.status_code == 500
    assert cfg_resp.get_json()["error"] == "Invalid scenario comparison configuration."

    good_app = create_app(
        "testing",
        config_overrides={"DATABASE_PATH": str(tmp_path / "good_cfg.db")},
    )

    def boom(**kwargs):
        raise RuntimeError("secret scenario failure details")

    monkeypatch.setattr("app.api.scenarios.run_counterfactual_scenarios", boom)
    crash_resp = good_app.test_client().get("/api/scenarios/compare?seed=42")
    assert crash_resp.status_code == 500
    assert "secret scenario failure details" not in crash_resp.get_json()["error"]
