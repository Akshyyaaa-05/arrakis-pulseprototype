"""Integration tests for Survival Mode Flask API endpoints (Milestone S3)."""

from pathlib import Path
import pytest

from app import create_app


@pytest.fixture()
def app(tmp_path: Path):
    """Create a Flask app wired to an isolated temporary SQLite database."""
    return create_app(
        "testing",
        config_overrides={"DATABASE_PATH": str(tmp_path / "test_survival_api.db")},
    )


@pytest.fixture()
def client(app):
    """Return a Flask test client for sending requests without a live server."""
    return app.test_client()


def test_default_survival_status_structure(client, app):
    response = client.get("/api/survival/status")

    assert response.status_code == 200
    assert response.is_json
    payload = response.get_json()

    expected_keys = {
        "simulated",
        "survival_version",
        "disclaimer",
        "seed",
        "step",
        "tile_size_meters",
        "crew_position",
        "current_cell_hazard",
        "base_camp",
        "water_points",
        "shelters",
        "storm",
        "nearest_help",
        "water_survival",
        "stay_or_move",
    }
    assert expected_keys.issubset(payload.keys())
    assert payload["simulated"] is True
    assert payload["storm"]["simulated"] is True
    assert payload["storm"]["active"] is False
    assert payload["storm"]["cells"] == []
    assert payload["storm"]["impact"] is None
    assert payload["seed"] == app.config["DEFAULT_SEED"]
    assert payload["step"] == 0
    assert payload["tile_size_meters"] == 100
    assert len(payload["water_points"]) == 2
    assert len(payload["shelters"]) == 2
    assert payload["nearest_help"]["total_count"] == 5
    assert "not live weather" in payload["disclaimer"].lower()
    assert "not medical advice" in payload["disclaimer"].lower()
    assert "cannot contact emergency services" in payload["disclaimer"].lower()


def test_survival_status_is_deterministic_and_varies_by_seed(client):
    first = client.get(
        "/api/survival/status?seed=42&step=1&crew_x=10&crew_y=10&water_litres=8&people=2&activity=walking&temperature_c=40"
    )
    second = client.get(
        "/api/survival/status?seed=42&step=1&crew_x=10&crew_y=10&water_litres=8&people=2&activity=walking&temperature_c=40"
    )
    other = client.get("/api/survival/status?seed=99&step=1&crew_x=10&crew_y=10")

    assert first.status_code == 200
    assert second.status_code == 200
    assert other.status_code == 200
    assert first.get_json() == second.get_json()
    assert first.get_json()["water_points"] != other.get_json()["water_points"]


def test_storm_active_vs_inactive_status_response(client):
    calm = client.get("/api/survival/status?seed=42&crew_x=10&crew_y=10&storm_active=false").get_json()
    storm = client.get("/api/survival/status?seed=42&crew_x=10&crew_y=10&storm_active=true").get_json()

    assert calm["storm"]["active"] is False
    assert calm["storm"]["cells"] == []
    assert calm["storm"]["impact"] is None

    assert storm["storm"]["active"] is True
    assert storm["storm"]["simulated"] is True
    assert len(storm["storm"]["cells"]) > 0
    impact = storm["storm"]["impact"]
    assert impact is not None
    assert "previous_decision" in impact
    assert "new_decision" in impact
    assert "summary" in impact


def test_crew_position_and_base_camp_distance_direction(client):
    resp = client.get("/api/survival/status?seed=42&crew_x=10&crew_y=15")
    assert resp.status_code == 200
    payload = resp.get_json()

    # On seed 42, base camp is at (1, 15) -> 9 tiles due West (900 m).
    assert payload["crew_position"] == {"x": 10, "y": 15}
    base = payload["base_camp"]
    assert base["x"] == 1 and base["y"] == 15
    assert base["straight_distance_meters"] == 900
    assert base["direction"] == "W"
    assert base["bearing_degrees"] == 270.0


def test_water_calculation_and_stay_or_move_integration(client):
    # Walking at 40C, 2 people, 10 L -> 1.25 L/person/hr * 2 = 2.5 L/hr -> 4.0 hrs (caution)
    resp = client.get(
        "/api/survival/status?seed=42&crew_x=10&crew_y=10&water_litres=10&people=2"
        "&activity=walking&temperature_c=40&emergency_symptoms=false"
    )
    assert resp.status_code == 200
    payload = resp.get_json()

    water = payload["water_survival"]
    assert water["hourly_rate_per_person"] == 1.25
    assert water["total_hourly_consumption"] == 2.5
    assert water["estimated_hours_remaining"] == 4.0
    assert water["status"] == "caution"

    # Emergency symptoms force STAY regardless of water or route.
    emergency = client.get(
        "/api/survival/status?seed=42&crew_x=10&crew_y=10&water_litres=50&people=1"
        "&emergency_symptoms=true"
    ).get_json()
    assert emergency["stay_or_move"]["decision"] == "STAY"
    assert "emergency symptoms" in emergency["stay_or_move"]["primary_reason"].lower()

    # Vehicle nearby reinforces STAY.
    vehicle = client.get(
        "/api/survival/status?seed=42&crew_x=10&crew_y=10&water_litres=50&people=1"
        "&vehicle_nearby=true"
    ).get_json()
    assert vehicle["stay_or_move"]["decision"] == "STAY"
    assert len(vehicle["stay_or_move"]["stay_reinforcers"]) >= 1


def test_unreachable_destination_handling_in_status_api(client, monkeypatch):
    # Force all destinations unreachable by surrounding crew position (10, 10).
    surrounding_storm = [
        {"x": 9, "y": 10},
        {"x": 11, "y": 10},
        {"x": 10, "y": 9},
        {"x": 10, "y": 11},
    ]

    def fake_storm(**kwargs):
        return surrounding_storm

    monkeypatch.setattr("app.api.survival.generate_storm_cells", fake_storm)
    resp = client.get("/api/survival/status?seed=42&crew_x=10&crew_y=10&storm_active=true")

    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["nearest_help"]["best_destination"] is None
    assert payload["nearest_help"]["reachable_count"] == 0
    assert payload["nearest_help"]["advice"] == "Stay, shelter and signal for help."
    assert payload["stay_or_move"]["decision"] == "STAY"
    assert payload["storm"]["impact"]["route_changed"] is True


def test_traceback_endpoint_clear_and_storm_blocked(client):
    trail = [{"x": 1, "y": 15}, {"x": 2, "y": 15}, {"x": 3, "y": 15}]
    clear_resp = client.post(
        "/api/survival/traceback",
        json={"seed": 42, "step": 0, "trail": trail, "storm_active": False},
    )
    assert clear_resp.status_code == 200
    clear_data = clear_resp.get_json()
    assert clear_data["simulated"] is True
    assert clear_data["blocked"] is False
    assert clear_data["route_usable"] is True
    assert clear_data["reversed_trail"] == list(reversed(trail))
    assert clear_data["steps"] == 2
    assert clear_data["distance_meters"] == 200

    blocked_resp = client.post(
        "/api/survival/traceback",
        json={
            "seed": 42,
            "step": 0,
            "trail": trail,
            "storm_active": True,
            "storm_cells": [{"x": 2, "y": 15}],
        },
    )
    assert blocked_resp.status_code == 200
    blocked_data = blocked_resp.get_json()
    assert blocked_data["blocked"] is True
    assert blocked_data["route_usable"] is False
    assert blocked_data["blocked_cells"] == [{"x": 2, "y": 15}]
    assert "storm" in blocked_data["message"].lower()


@pytest.mark.parametrize(
    "query",
    [
        "seed=abc",
        "seed=-1",
        "step=-1",
        "step=50",
        "crew_x=5",
        "crew_y=5",
        "crew_x=-1&crew_y=5",
        "crew_x=20&crew_y=5",
        "crew_x=5&crew_y=abc",
        "water_litres=0",
        "water_litres=-2",
        "water_litres=nan",
        "water_litres=inf",
        "people=0",
        "people=1.5",
        "people=-1",
        "activity=running",
        "temperature_c=-20",
        "temperature_c=80",
        "temperature_c=nan",
        "storm_active=maybe",
        "vehicle_nearby=yes",
        "route_known=2",
        "emergency_symptoms=nope",
    ],
)
def test_status_rejects_invalid_query_parameters(client, query):
    response = client.get(f"/api/survival/status?{query}")

    assert response.status_code == 400
    assert response.is_json
    payload = response.get_json()
    assert payload["status_code"] == 400
    assert isinstance(payload["error"], str) and payload["error"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"trail": "not-a-list"},
        {"trail": [{"x": 1}]},
        {"trail": [{"x": -1, "y": 0}]},
        {"trail": [{"x": 20, "y": 0}]},
        {"trail": [{"x": True, "y": 0}]},
        {"trail": [{"x": 1, "y": 1}], "seed": "bad"},
        {"trail": [{"x": 1, "y": 1}], "step": 50},
        {"trail": [{"x": 1, "y": 1}], "storm_active": "true"},
        {"trail": [{"x": 1, "y": 1}], "storm_cells": [{"x": 99, "y": 0}]},
    ],
)
def test_traceback_rejects_missing_and_invalid_fields(client, body):
    response = client.post("/api/survival/traceback", json=body)

    assert response.status_code == 400
    assert response.is_json
    assert response.get_json()["status_code"] == 400


def test_traceback_rejects_malformed_json(client):
    response = client.post(
        "/api/survival/traceback",
        data="{not valid json",
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.is_json
    assert response.get_json()["status_code"] == 400


def test_unexpected_errors_return_clean_500_without_leaking_details(client, monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("secret survival crash detail")

    monkeypatch.setattr("app.api.survival.evaluate_nearest_help", boom)
    status_resp = client.get("/api/survival/status?seed=42")
    assert status_resp.status_code == 500
    assert "secret survival crash detail" not in status_resp.get_json()["error"]

    monkeypatch.setattr("app.api.survival.evaluate_traceback", boom)
    tb_resp = client.post(
        "/api/survival/traceback",
        json={"seed": 42, "step": 0, "trail": [{"x": 1, "y": 1}]},
    )
    assert tb_resp.status_code == 500
    assert "secret survival crash detail" not in tb_resp.get_json()["error"]
