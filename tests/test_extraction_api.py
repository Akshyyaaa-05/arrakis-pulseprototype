"""Focused Flask API tests for GET /api/extraction/plan (Milestone 5)."""

from pathlib import Path
import pytest

from app import create_app
from app.services.optimizer import plan_extraction
from app.services.threat_engine import simulate_threats


@pytest.fixture()
def app(tmp_path: Path):
    """Create a Flask app wired to an isolated temporary SQLite database."""
    return create_app(
        "testing",
        config_overrides={"DATABASE_PATH": str(tmp_path / "test_extraction_api.db")},
    )


@pytest.fixture()
def client(app):
    """Return a Flask test client for sending requests without a live server."""
    return app.test_client()


def test_default_extraction_plan_structure(client, app):
    response = client.get("/api/extraction/plan")

    assert response.status_code == 200
    assert response.is_json
    payload = response.get_json()

    expected_keys = {
        "seed",
        "step",
        "planner_version",
        "planning_type",
        "disclaimer",
        "constraints",
        "assumptions",
        "base_camp",
        "recommended_site",
        "recommendation_reason",
        "summary",
        "ranked_sites",
    }
    assert expected_keys.issubset(payload.keys())
    assert payload["seed"] == app.config["DEFAULT_SEED"]
    assert payload["step"] == 0
    assert payload["constraints"]["water_budget"] == app.config["EXTRACTION_WATER_BUDGET"]
    assert payload["summary"]["total_sites"] == app.config["EXTRACTION_SITE_COUNT"]
    assert "scoring_components" in payload["assumptions"]
    assert "simulated" in payload["disclaimer"].lower()


def test_extraction_plan_is_deterministic_and_matches_backend_services(app, client):
    terrain = client.get("/api/terrain?seed=42").get_json()
    threat = simulate_threats(
        terrain_data=terrain,
        step=2,
        forecast_steps=1,
        decay_rate=app.config["THREAT_DECAY_RATE"],
        propagation_rate=app.config["THREAT_PROPAGATION_RATE"],
        disturbance_threshold=app.config["THREAT_DISTURBANCE_THRESHOLD"],
        initial_strength=app.config["THREAT_INITIAL_STRENGTH"],
    )
    expected = plan_extraction(
        terrain_data=terrain,
        threat_data=threat,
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
    )

    first = client.get("/api/extraction/plan?seed=42&step=2")
    second = client.get("/api/extraction/plan?seed=42&step=2")
    assert first.status_code == 200
    assert first.get_json() == second.get_json() == expected


def test_default_water_budget_comes_from_app_config_and_query_overrides(tmp_path: Path):
    test_app = create_app(
        "testing",
        config_overrides={
            "DATABASE_PATH": str(tmp_path / "cfg_budget.db"),
            "EXTRACTION_WATER_BUDGET": 75.5,
            "EXTRACTION_MAX_THREAT": 45.0,
            "EXTRACTION_MIN_SPICE": 30.0,
            "EXTRACTION_HARVEST_EFFICIENCY": 0.75,
        },
    )
    client = test_app.test_client()

    default_payload = client.get("/api/extraction/plan?seed=42").get_json()
    assert default_payload["constraints"]["water_budget"] == 75.5
    assert default_payload["constraints"]["max_threat"] == 45.0
    assert default_payload["constraints"]["min_spice"] == 30.0
    assert default_payload["assumptions"]["harvest_efficiency"] == 0.75

    override_payload = client.get("/api/extraction/plan?seed=42&water_budget=120").get_json()
    assert override_payload["constraints"]["water_budget"] == 120.0


def test_step_boundary_49_allowed_and_50_rejected(client):
    ok_resp = client.get("/api/extraction/plan?seed=42&step=49")
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["step"] == 49

    bad_resp = client.get("/api/extraction/plan?seed=42&step=50")
    assert bad_resp.status_code == 400
    assert bad_resp.is_json
    assert bad_resp.get_json()["status_code"] == 400


@pytest.mark.parametrize(
    "query",
    [
        "seed=abc",
        "seed=-1",
        "step=-1",
        "step=50",
        "step=1.5",
        "water_budget=0",
        "water_budget=-5",
        "water_budget=1001",
        "water_budget=nan",
        "water_budget=inf",
        "water_budget=abc",
        "max_threat=-1",
        "max_threat=101",
        "min_spice=-0.5",
        "min_spice=100.5",
    ],
)
def test_invalid_query_parameters_return_400(client, query):
    response = client.get(f"/api/extraction/plan?{query}")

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
            "EXTRACTION_WEIGHT_YIELD": 0.90,
        },
    )
    cfg_resp = bad_app.test_client().get("/api/extraction/plan?seed=42")
    assert cfg_resp.status_code == 500
    assert cfg_resp.get_json()["error"] == "Invalid extraction planner configuration."

    good_app = create_app(
        "testing",
        config_overrides={"DATABASE_PATH": str(tmp_path / "good_cfg.db")},
    )

    def boom(**kwargs):
        raise RuntimeError("secret planner crash details")

    monkeypatch.setattr("app.api.extraction.plan_extraction", boom)
    crash_resp = good_app.test_client().get("/api/extraction/plan?seed=42")
    assert crash_resp.status_code == 500
    assert "secret planner crash details" not in crash_resp.get_json()["error"]
