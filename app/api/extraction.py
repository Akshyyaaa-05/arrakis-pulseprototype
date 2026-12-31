"""API endpoint for deterministic extraction site ranking and recommendations."""

import math
from flask import Blueprint, current_app, jsonify, request

from app.services.optimizer import plan_extraction
from app.services.simulation_engine import MAX_SEED, generate_terrain
from app.services.threat_engine import MAX_SIM_STEP, simulate_threats

extraction_bp = Blueprint("extraction", __name__, url_prefix="/api/extraction")

# plan_extraction() calls simulate_threats(..., forecast_steps=1), so cap step at 49
# to keep the combined simulation horizon (step + forecast_steps) within MAX_SIM_STEP (50).
MAX_PLANNER_STEP = MAX_SIM_STEP - 1


def _parse_int_param(
    name: str,
    raw_value: str | None,
    default: int,
    min_value: int,
    max_value: int,
) -> int:
    """Parse and validate an optional integer query parameter."""
    if raw_value is None or raw_value == "":
        return default

    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a valid integer.") from exc

    if not (min_value <= value <= max_value):
        raise ValueError(f"{name} must be between {min_value} and {max_value}.")

    return value


def _parse_float_param(
    name: str,
    raw_value: str | None,
    default: float,
    min_value: float,
    max_value: float,
) -> float:
    """Parse and validate an optional finite float query parameter."""
    if raw_value is None or raw_value == "":
        return default

    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a valid number.") from exc

    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number.")
    if not (min_value <= value <= max_value):
        raise ValueError(f"{name} must be between {min_value} and {max_value}.")

    return value


@extraction_bp.get("/plan")
def get_extraction_plan():
    """Return ranked extraction sites and a deterministic recommendation as JSON."""
    try:
        seed = _parse_int_param(
            "seed",
            request.args.get("seed"),
            current_app.config["DEFAULT_SEED"],
            0,
            MAX_SEED,
        )
        step = _parse_int_param(
            "step",
            request.args.get("step"),
            0,
            0,
            MAX_PLANNER_STEP,
        )
        water_budget = _parse_float_param(
            "water_budget",
            request.args.get("water_budget"),
            current_app.config["EXTRACTION_WATER_BUDGET"],
            1.0,
            1000.0,
        )
        max_threat = _parse_float_param(
            "max_threat",
            request.args.get("max_threat"),
            current_app.config["EXTRACTION_MAX_THREAT"],
            0.0,
            100.0,
        )
        min_spice = _parse_float_param(
            "min_spice",
            request.args.get("min_spice"),
            current_app.config["EXTRACTION_MIN_SPICE"],
            0.0,
            100.0,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc), "status_code": 400}), 400

    try:
        terrain = generate_terrain(
            seed=seed,
            width=current_app.config["GRID_WIDTH"],
            height=current_app.config["GRID_HEIGHT"],
            extraction_site_count=current_app.config["EXTRACTION_SITE_COUNT"],
        )
        threat = simulate_threats(
            terrain_data=terrain,
            step=step,
            forecast_steps=1,
            decay_rate=current_app.config["THREAT_DECAY_RATE"],
            propagation_rate=current_app.config["THREAT_PROPAGATION_RATE"],
            disturbance_threshold=current_app.config["THREAT_DISTURBANCE_THRESHOLD"],
            initial_strength=current_app.config["THREAT_INITIAL_STRENGTH"],
        )
        weights = {
            "yield": current_app.config["EXTRACTION_WEIGHT_YIELD"],
            "safety": current_app.config["EXTRACTION_WEIGHT_SAFETY"],
            "travel": current_app.config["EXTRACTION_WEIGHT_TRAVEL"],
            "water": current_app.config["EXTRACTION_WEIGHT_WATER"],
        }
        plan = plan_extraction(
            terrain_data=terrain,
            threat_data=threat,
            water_budget=water_budget,
            max_threat=max_threat,
            min_spice=min_spice,
            harvest_efficiency=current_app.config["EXTRACTION_HARVEST_EFFICIENCY"],
            base_water_overhead=current_app.config["EXTRACTION_BASE_WATER_OVERHEAD"],
            water_per_travel_cost=current_app.config["EXTRACTION_WATER_PER_TRAVEL_COST"],
            water_per_spice_unit=current_app.config["EXTRACTION_WATER_PER_SPICE_UNIT"],
            weights=weights,
        )
    except ValueError:
        current_app.logger.exception("Invalid extraction planner configuration.")
        return (
            jsonify(
                {
                    "error": "Invalid extraction planner configuration.",
                    "status_code": 500,
                }
            ),
            500,
        )
    except Exception:
        current_app.logger.exception("Unexpected error during extraction planning.")
        return (
            jsonify(
                {
                    "error": "Extraction planning failed due to an internal error.",
                    "status_code": 500,
                }
            ),
            500,
        )

    return jsonify(plan), 200
