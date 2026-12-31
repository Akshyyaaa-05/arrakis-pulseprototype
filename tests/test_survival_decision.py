"""Unit tests for the conservative Stay or Move decision engine (Milestone S2)."""

from app.services.survival_decision import evaluate_stay_or_move


def _safe_route(distance_meters: int = 500, estimated_water_litres: float = 2.0) -> dict:
    return {
        "reachable": True,
        "distance_meters": distance_meters,
        "estimated_water_litres": estimated_water_litres,
        "has_serious_hazard": False,
    }


def test_default_is_stay_when_no_route_provided():
    result = evaluate_stay_or_move()

    assert result["decision"] == "STAY"
    assert len(result["failed_conditions"]) > 0
    assert "not a real emergency navigation system" in result["safety_note"].lower()


def test_move_allowed_only_when_all_required_conditions_pass():
    result = evaluate_stay_or_move(
        vehicle_nearby=False,
        route_known=False,
        emergency_symptoms=False,
        water_litres=3.0,  # exactly 1.5x of 2.0 L
        best_route=_safe_route(distance_meters=500, estimated_water_litres=2.0),
        current_cell_hazard=False,
        temperature_c=42.0,
    )

    assert result["decision"] == "MOVE"
    assert result["failed_conditions"] == []
    assert result["required_water_with_margin_litres"] == 3.0
    assert "cooler hours" in result["timing_advice"].lower()


def test_emergency_symptoms_always_force_stay():
    result = evaluate_stay_or_move(
        vehicle_nearby=False,
        route_known=False,
        emergency_symptoms=True,
        water_litres=20.0,
        best_route=_safe_route(distance_meters=200, estimated_water_litres=1.0),
        current_cell_hazard=False,
        temperature_c=25.0,
    )

    assert result["decision"] == "STAY"
    assert result["timing_advice"] is None
    assert "emergency symptoms" in result["primary_reason"].lower()
    assert any("emergency symptoms" in c.lower() for c in result["failed_conditions"])


def test_insufficient_water_margin_forces_stay():
    result = evaluate_stay_or_move(
        water_litres=2.99,  # just below 1.5 * 2.0 = 3.0 L
        best_route=_safe_route(estimated_water_litres=2.0),
    )

    assert result["decision"] == "STAY"
    assert any("1.5x" in c for c in result["failed_conditions"])


def test_hazard_at_current_location_or_route_forces_stay():
    here = evaluate_stay_or_move(
        water_litres=10.0,
        best_route=_safe_route(),
        current_cell_hazard=True,
    )
    assert here["decision"] == "STAY"
    assert any("current location" in c.lower() for c in here["failed_conditions"])

    hazardous_route = _safe_route()
    hazardous_route["has_serious_hazard"] = True
    on_route = evaluate_stay_or_move(
        water_litres=10.0,
        best_route=hazardous_route,
        current_cell_hazard=False,
    )
    assert on_route["decision"] == "STAY"
    assert any("route passes through" in c.lower() for c in on_route["failed_conditions"])


def test_unreachable_route_forces_stay():
    result = evaluate_stay_or_move(
        water_litres=10.0,
        best_route={"reachable": False, "distance_meters": 0, "estimated_water_litres": None},
    )

    assert result["decision"] == "STAY"
    assert "stay, shelter and signal for help" in result["primary_reason"].lower()


def test_vehicle_nearby_and_route_known_reinforce_stay():
    with_vehicle = evaluate_stay_or_move(
        vehicle_nearby=True,
        route_known=False,
        water_litres=10.0,
        best_route=_safe_route(),
    )
    assert with_vehicle["decision"] == "STAY"
    assert with_vehicle["failed_conditions"] == []
    assert len(with_vehicle["stay_reinforcers"]) == 1
    assert "vehicle" in with_vehicle["primary_reason"].lower()

    with_known_route = evaluate_stay_or_move(
        vehicle_nearby=False,
        route_known=True,
        water_litres=10.0,
        best_route=_safe_route(),
    )
    assert with_known_route["decision"] == "STAY"
    assert len(with_known_route["stay_reinforcers"]) == 1
    assert "route" in with_known_route["primary_reason"].lower()
