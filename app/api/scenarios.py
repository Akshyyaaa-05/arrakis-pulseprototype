"""API endpoint for deterministic counterfactual mission comparison."""

import math
from flask import Blueprint, current_app, jsonify, request

from app.services.comparison_service import compare_scenarios
from app.services.scenario_service import (
    MAX_SCENARIO_HORIZON,
    MAX_WAIT_STEPS,
    run_counterfactual_scenarios,
)
from app.services.simulation_engine import MAX_SEED, generate_terrain

scenarios_bp = Blueprint("scenarios", __name__, url_prefix="/api/scenarios")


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


@scenarios_bp.get("/compare")
def get_scenario_comparison():
    """Compare Extract Now, Wait, and Relocate under identical initial conditions."""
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
            MAX_SCENARIO_HORIZON - 1,
        )
        wait_steps = _parse_int_param(
            "wait_steps",
            request.args.get("wait_steps"),
            current_app.config["SCENARIO_DEFAULT_WAIT_STEPS"],
            1,
            MAX_WAIT_STEPS,
        )
        if step + wait_steps > MAX_SCENARIO_HORIZON:
            raise ValueError(
                f"step + wait_steps must not exceed {MAX_SCENARIO_HORIZON} "
                f"(got {step} + {wait_steps} = {step + wait_steps})."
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
        weights = {
            "yield": current_app.config["EXTRACTION_WEIGHT_YIELD"],
            "safety": current_app.config["EXTRACTION_WEIGHT_SAFETY"],
            "travel": current_app.config["EXTRACTION_WEIGHT_TRAVEL"],
            "water": current_app.config["EXTRACTION_WEIGHT_WATER"],
        }
        orchestrated = run_counterfactual_scenarios(
            terrain_data=terrain,
            step=step,
            wait_steps=wait_steps,
            wait_water_per_step=current_app.config["SCENARIO_WAIT_WATER_PER_STEP"],
            water_budget=water_budget,
            max_threat=max_threat,
            min_spice=min_spice,
            harvest_efficiency=current_app.config["EXTRACTION_HARVEST_EFFICIENCY"],
            base_water_overhead=current_app.config["EXTRACTION_BASE_WATER_OVERHEAD"],
            water_per_travel_cost=current_app.config["EXTRACTION_WATER_PER_TRAVEL_COST"],
            water_per_spice_unit=current_app.config["EXTRACTION_WATER_PER_SPICE_UNIT"],
            weights=weights,
            decay_rate=current_app.config["THREAT_DECAY_RATE"],
            propagation_rate=current_app.config["THREAT_PROPAGATION_RATE"],
            disturbance_threshold=current_app.config["THREAT_DISTURBANCE_THRESHOLD"],
            initial_strength=current_app.config["THREAT_INITIAL_STRENGTH"],
        )
        comparison = compare_scenarios(orchestrated)
    except ValueError:
        current_app.logger.exception("Invalid scenario comparison configuration.")
        return (
            jsonify(
                {
                    "error": "Invalid scenario comparison configuration.",
                    "status_code": 500,
                }
            ),
            500,
        )
    except Exception:
        current_app.logger.exception("Unexpected error during scenario comparison.")
        return (
            jsonify(
                {
                    "error": "Scenario comparison failed due to an internal error.",
                    "status_code": 500,
                }
            ),
            500,
        )

    return jsonify(comparison), 200
