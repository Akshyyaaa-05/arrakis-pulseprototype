"""API endpoint for running the deterministic seismic threat simulation."""

from flask import Blueprint, current_app, jsonify, request

from app.services.simulation_engine import MAX_SEED, generate_terrain
from app.services.threat_engine import (
    MAX_FORECAST_STEPS,
    MAX_SIM_STEP,
    simulate_threats,
)

threat_bp = Blueprint("threat", __name__, url_prefix="/api")

# Keep every forecasted step directly reachable via ?step=<forecast_step>.
MAX_SIMULATION_HORIZON = MAX_SIM_STEP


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


@threat_bp.get("/threat")
def get_threat():
    """Return current and forecasted deterministic threat data for a desert seed."""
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
            MAX_SIM_STEP,
        )
        forecast_steps = _parse_int_param(
            "forecast_steps",
            request.args.get("forecast_steps"),
            current_app.config["THREAT_FORECAST_STEPS"],
            1,
            MAX_FORECAST_STEPS,
        )
        if step + forecast_steps > MAX_SIMULATION_HORIZON:
            raise ValueError(
                f"step + forecast_steps must not exceed {MAX_SIMULATION_HORIZON} "
                f"(got {step} + {forecast_steps} = {step + forecast_steps})."
            )
    except ValueError as exc:
        return jsonify({"error": str(exc), "status_code": 400}), 400

    try:
        # Reuse the exact same terrain generator call as GET /api/terrain.
        terrain = generate_terrain(
            seed=seed,
            width=current_app.config["GRID_WIDTH"],
            height=current_app.config["GRID_HEIGHT"],
            extraction_site_count=current_app.config["EXTRACTION_SITE_COUNT"],
        )
        # Forward all THREAT_* parameters explicitly from Flask configuration.
        result = simulate_threats(
            terrain_data=terrain,
            step=step,
            forecast_steps=forecast_steps,
            decay_rate=current_app.config["THREAT_DECAY_RATE"],
            propagation_rate=current_app.config["THREAT_PROPAGATION_RATE"],
            disturbance_threshold=current_app.config["THREAT_DISTURBANCE_THRESHOLD"],
            initial_strength=current_app.config["THREAT_INITIAL_STRENGTH"],
        )
    except ValueError:
        current_app.logger.exception("Invalid threat simulation configuration.")
        return (
            jsonify(
                {
                    "error": "Invalid threat simulation configuration.",
                    "status_code": 500,
                }
            ),
            500,
        )
    except Exception:
        current_app.logger.exception("Unexpected error during threat simulation.")
        return (
            jsonify(
                {
                    "error": "Threat simulation failed due to an internal error.",
                    "status_code": 500,
                }
            ),
            500,
        )

    return jsonify(result), 200
