"""Focused Flask API tests for GET /api/threat (Milestone 4, Step 2)."""

from pathlib import Path
import pytest

from app import create_app
from app.services.threat_engine import simulate_threats


@pytest.fixture()
def app(tmp_path: Path):
    """Create a Flask app wired to an isolated temporary SQLite database."""
    test_db_path = tmp_path / "test_threat_api.db"
    return create_app(
        "testing",
        config_overrides={"DATABASE_PATH": str(test_db_path)},
    )


@pytest.fixture()
def client(app):
    """Return a Flask test client for sending requests without a live server."""
    return app.test_client()


def test_default_threat_endpoint_returns_expected_structure(client):
    response = client.get("/api/threat")

    assert response.status_code == 200
    assert response.is_json

    payload = response.get_json()
    expected_top_keys = {
        "seed",
        "simulation_type",
        "disclaimer",
        "engine_version",
        "numpy_version",
        "parameters",
        "thresholds",
        "terrain_conductivity",
        "disturbance_sources",
        "current",
        "forecast",
    }
    assert expected_top_keys.issubset(payload.keys())
    assert payload["seed"] == 2026
    assert payload["current"]["step"] == 0
    assert payload["current"]["is_forecast"] is False
    assert sum(payload["current"]["zone_summary"].values()) == 400
    assert len(payload["forecast"]) == 5
    assert all(entry["is_forecast"] is True for entry in payload["forecast"])

    sample_cell = payload["current"]["grid"][0][0]
    for key in (
        "x",
        "y",
        "threat_level",
        "zone",
        "dominant_factor",
        "retained_threat",
        "neighbour_inflow",
        "source_contribution",
        "raw_total",
        "clipped_amount",
        "is_origin_source",
        "initial_source_threat",
        "terrain_conductivity",
        "summary",
    ):
        assert key in sample_cell


def test_custom_valid_parameters_and_forecast_steps(client):
    response = client.get("/api/threat?seed=99&step=2&forecast_steps=4")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["seed"] == 99
    assert payload["parameters"]["step"] == 2
    assert payload["parameters"]["forecast_steps"] == 4
    assert payload["current"]["step"] == 2
    assert [entry["step"] for entry in payload["forecast"]] == [3, 4, 5, 6]


def test_threat_endpoint_is_deterministic(client):
    first = client.get("/api/threat?seed=42&step=1&forecast_steps=3")
    second = client.get("/api/threat?seed=42&step=1&forecast_steps=3")

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.get_json() == second.get_json()


def test_api_forecast_matches_direct_step_request(client):
    from_step_0 = client.get("/api/threat?seed=42&step=0&forecast_steps=2").get_json()
    from_step_1 = client.get("/api/threat?seed=42&step=1&forecast_steps=1").get_json()

    f0 = from_step_0["forecast"][0]
    c1 = from_step_1["current"]
    assert f0["step"] == c1["step"] == 1
    assert f0["peak_threat"] == c1["peak_threat"]
    assert f0["mean_threat"] == c1["mean_threat"]
    assert f0["zone_summary"] == c1["zone_summary"]

    for y in range(20):
        for x in range(20):
            assert f0["threat_grid"][y][x] == c1["grid"][y][x]["threat_level"]


def test_threat_endpoint_matches_terrain_endpoint_for_same_seed(app, client):
    terrain_resp = client.get("/api/terrain?seed=123")
    threat_resp = client.get("/api/threat?seed=123&step=2&forecast_steps=3")

    assert terrain_resp.status_code == 200
    assert threat_resp.status_code == 200

    terrain_payload = terrain_resp.get_json()
    expected = simulate_threats(
        terrain_data=terrain_payload,
        step=2,
        forecast_steps=3,
        decay_rate=app.config["THREAT_DECAY_RATE"],
        propagation_rate=app.config["THREAT_PROPAGATION_RATE"],
        disturbance_threshold=app.config["THREAT_DISTURBANCE_THRESHOLD"],
        initial_strength=app.config["THREAT_INITIAL_STRENGTH"],
    )
    assert threat_resp.get_json() == expected


def test_all_threat_config_parameters_are_forwarded(tmp_path: Path):
    test_app = create_app(
        "testing",
        config_overrides={
            "DATABASE_PATH": str(tmp_path / "override.db"),
            "THREAT_DECAY_RATE": 0.25,
            "THREAT_PROPAGATION_RATE": 0.30,
            "THREAT_DISTURBANCE_THRESHOLD": 0.55,
            "THREAT_INITIAL_STRENGTH": 80.0,
            "THREAT_FORECAST_STEPS": 3,
        },
    )
    response = test_app.test_client().get("/api/threat?seed=42")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["parameters"]["decay_rate"] == 0.25
    assert payload["parameters"]["propagation_rate"] == 0.30
    assert payload["parameters"]["disturbance_threshold"] == 0.55
    assert payload["parameters"]["initial_strength"] == 80.0
    assert payload["parameters"]["forecast_steps"] == 3
    assert len(payload["forecast"]) == 3


@pytest.mark.parametrize(
    "query",
    [
        "seed=abc",
        "seed=-1",
        "seed=3.14",
        "seed=999999999999",
        "seed=true",
        "step=abc",
        "step=-1",
        "step=51",
        "step=1.5",
        "forecast_steps=abc",
        "forecast_steps=0",
        "forecast_steps=21",
        "forecast_steps=2.5",
    ],
)
def test_invalid_query_parameters_return_400(client, query):
    response = client.get(f"/api/threat?{query}")

    assert response.status_code == 400
    assert response.is_json
    payload = response.get_json()
    assert payload["status_code"] == 400
    assert isinstance(payload["error"], str) and payload["error"]


def test_combined_simulation_horizon_validation(client):
    ok_resp = client.get("/api/threat?seed=42&step=45&forecast_steps=5")
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["forecast"][-1]["step"] == 50

    too_far_resp = client.get("/api/threat?seed=42&step=46&forecast_steps=5")
    assert too_far_resp.status_code == 400
    assert too_far_resp.is_json
    assert "step + forecast_steps" in too_far_resp.get_json()["error"]


def test_invalid_server_threat_config_returns_clean_500(tmp_path: Path):
    bad_app = create_app(
        "testing",
        config_overrides={
            "DATABASE_PATH": str(tmp_path / "bad_config.db"),
            "THREAT_DECAY_RATE": 0.99,
        },
    )
    response = bad_app.test_client().get("/api/threat?seed=42")

    assert response.status_code == 500
    assert response.is_json
    payload = response.get_json()
    assert payload["status_code"] == 500
    assert payload["error"] == "Invalid threat simulation configuration."


def test_unexpected_engine_exception_returns_clean_500(client, monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("secret internal failure detail")

    monkeypatch.setattr("app.api.threat.simulate_threats", boom)
    response = client.get("/api/threat?seed=42")

    assert response.status_code == 500
    assert response.is_json
    payload = response.get_json()
    assert payload["status_code"] == 500
    assert "secret internal failure detail" not in payload["error"]
