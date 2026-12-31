"""API endpoints for Arrakis Pulse Survival Mode."""

import math
from flask import Blueprint, current_app, jsonify, request

from app.services.pathfinder import evaluate_traceback
from app.services.simulation_engine import MAX_SEED, generate_terrain
from app.services.survival_decision import evaluate_stay_or_move
from app.services.survival_service import (
    MAX_TEMP_C,
    MIN_TEMP_C,
    SURVIVAL_VERSION,
    calculate_water_survival,
    evaluate_nearest_help,
    generate_storm_cells,
)
from app.services.threat_engine import MAX_SIM_STEP, simulate_threats

survival_bp = Blueprint("survival", __name__, url_prefix="/api/survival")

# simulate_threats() runs with forecast_steps=1, so cap step at 49.
MAX_SURVIVAL_STEP = MAX_SIM_STEP - 1
MAX_WATER_LITRES = 1000.0
MAX_PEOPLE = 50

SIMULATION_DISCLAIMER = (
    "Simulated prototype using fictional terrain, storm, shelter, water, and threat data. "
    "Not live weather, not real GPS, not medical advice, and cannot contact emergency services."
)


def _parse_int_arg(name: str, raw_value: str | None, default: int, min_val: int, max_val: int) -> int:
    if raw_value is None or raw_value == "":
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a valid integer.") from exc
    if not (min_val <= value <= max_val):
        raise ValueError(f"{name} must be between {min_val} and {max_val}.")
    return value


def _parse_float_arg(
    name: str,
    raw_value: str | None,
    default: float,
    min_val: float,
    max_val: float,
    strictly_greater_than_min: bool = False,
) -> float:
    if raw_value is None or raw_value == "":
        return default
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a valid number.") from exc
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number.")
    if strictly_greater_than_min and not (min_val < value <= max_val):
        raise ValueError(f"{name} must be greater than {min_val} and at most {max_val}.")
    if not strictly_greater_than_min and not (min_val <= value <= max_val):
        raise ValueError(f"{name} must be between {min_val} and {max_val}.")
    return value


def _parse_bool_arg(name: str, raw_value: str | None, default: bool = False) -> bool:
    if raw_value is None or raw_value == "":
        return default
    lowered = raw_value.strip().lower()
    if lowered in ("true", "1"):
        return True
    if lowered in ("false", "0"):
        return False
    raise ValueError(f"{name} must be a boolean ('true' or 'false').")


def _parse_activity_arg(raw_value: str | None, default: str = "resting") -> str:
    if raw_value is None or raw_value == "":
        return default
    cleaned = raw_value.strip().lower()
    if cleaned not in ("resting", "walking"):
        raise ValueError("activity must be either 'resting' or 'walking'.")
    return cleaned


def _build_storm_impact(
    storm_active: bool,
    calm_help: dict,
    storm_help: dict,
    calm_decision: dict,
    storm_decision: dict,
) -> dict | None:
    """Summarize actual before-and-after changes when a simulated storm is active."""
    if not storm_active:
        return None

    calm_best = calm_help["best_destination"]
    storm_best = storm_help["best_destination"]

    calm_dist = calm_best["route"]["distance_meters"] if calm_best else None
    storm_dist = storm_best["route"]["distance_meters"] if storm_best else None
    calm_water = calm_best["route"]["estimated_water_litres"] if calm_best else None
    storm_water = storm_best["route"]["estimated_water_litres"] if storm_best else None

    if calm_dist is not None and storm_dist is not None:
        distance_delta = storm_dist - calm_dist
        water_delta = round(storm_water - calm_water, 2)
        route_changed = (
            distance_delta != 0
            or calm_best["id"] != storm_best["id"]
            or calm_best["route"]["path"] != storm_best["route"]["path"]
        )
        if distance_delta > 0:
            summary = (
                f"Simulated storm forced a detour (+{distance_delta} m, "
                f"{water_delta:+.2f} L water). Decision: {calm_decision['decision']} -> "
                f"{storm_decision['decision']}."
            )
        elif route_changed:
            summary = (
                f"Simulated storm changed the route ({distance_delta:+d} m, "
                f"{water_delta:+.2f} L water). Decision: {calm_decision['decision']} -> "
                f"{storm_decision['decision']}."
            )
        else:
            summary = (
                "Simulated storm did not alter the optimal route or water requirement. "
                f"Decision remains {storm_decision['decision']}."
            )
    elif calm_best is not None and storm_best is None:
        distance_delta = None
        water_delta = None
        route_changed = True
        summary = (
            "Simulated storm blocked all reachable destinations. "
            f"Decision: {calm_decision['decision']} -> {storm_decision['decision']}. "
            "Stay, shelter and signal for help."
        )
    else:
        distance_delta = None
        water_delta = None
        route_changed = False
        summary = (
            "No destination was reachable before or after the simulated storm. "
            "Stay, shelter and signal for help."
        )

    return {
        "route_changed": route_changed,
        "calm_distance_meters": calm_dist,
        "storm_distance_meters": storm_dist,
        "distance_delta_meters": distance_delta,
        "calm_water_litres": calm_water,
        "storm_water_litres": storm_water,
        "water_delta_litres": water_delta,
        "previous_decision": calm_decision["decision"],
        "new_decision": storm_decision["decision"],
        "summary": summary,
    }


@survival_bp.get("/status")
def get_survival_status():
    """Return full Survival Mode status: navigation, Nearest Help, water, storm, and Stay/Move."""
    try:
        width = current_app.config["GRID_WIDTH"]
        height = current_app.config["GRID_HEIGHT"]
        seed = _parse_int_arg("seed", request.args.get("seed"), current_app.config["DEFAULT_SEED"], 0, MAX_SEED)
        step = _parse_int_arg("step", request.args.get("step"), 0, 0, MAX_SURVIVAL_STEP)

        raw_cx = request.args.get("crew_x")
        raw_cy = request.args.get("crew_y")
        if (raw_cx is None) != (raw_cy is None):
            raise ValueError("Both crew_x and crew_y must be provided together.")
        crew_override = None
        if raw_cx is not None and raw_cy is not None:
            crew_override = {
                "x": _parse_int_arg("crew_x", raw_cx, 0, 0, width - 1),
                "y": _parse_int_arg("crew_y", raw_cy, 0, 0, height - 1),
            }

        water_litres = _parse_float_arg(
            "water_litres",
            request.args.get("water_litres"),
            6.0,
            0.0,
            MAX_WATER_LITRES,
            strictly_greater_than_min=True,
        )
        people = _parse_int_arg("people", request.args.get("people"), 2, 1, MAX_PEOPLE)
        activity = _parse_activity_arg(request.args.get("activity"), "resting")
        temperature_c = _parse_float_arg(
            "temperature_c", request.args.get("temperature_c"), 35.0, MIN_TEMP_C, MAX_TEMP_C
        )
        storm_active = _parse_bool_arg("storm_active", request.args.get("storm_active"), False)
        vehicle_nearby = _parse_bool_arg("vehicle_nearby", request.args.get("vehicle_nearby"), False)
        route_known = _parse_bool_arg("route_known", request.args.get("route_known"), False)
        emergency_symptoms = _parse_bool_arg(
            "emergency_symptoms", request.args.get("emergency_symptoms"), False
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
        threat_grid = threat["current"]["grid"]
        base_camp = terrain["base_camp"]
        crew_pos = crew_override or {"x": int(base_camp["x"]), "y": int(base_camp["y"])}

        current_terrain_cell = terrain["grid"][crew_pos["y"]][crew_pos["x"]]
        current_threat_val = float(threat_grid[crew_pos["y"]][crew_pos["x"]]["threat_level"])
        danger_threshold = current_app.config["SURVIVAL_DANGER_THREAT_THRESHOLD"]
        current_cell_hazard = (
            current_terrain_cell["terrain_type"] == "hazardous"
            or current_threat_val >= danger_threshold
        )

        # Always compute calm baseline first so storm comparisons are honest and exact.
        calm_help = evaluate_nearest_help(
            terrain_data=terrain,
            crew_pos=crew_pos,
            people=people,
            temperature_c=temperature_c,
            threat_grid=threat_grid,
            storm_cells=[],
            tile_size_meters=current_app.config["SURVIVAL_TILE_SIZE_METERS"],
            walk_speed_kmh=current_app.config["SURVIVAL_WALK_SPEED_KMH"],
            hazardous_penalty=current_app.config["SURVIVAL_HAZARDOUS_TERRAIN_PENALTY"],
            threat_cost_divisor=current_app.config["SURVIVAL_THREAT_COST_DIVISOR"],
            danger_threat_threshold=danger_threshold,
        )
        calm_best_route = (
            calm_help["best_destination"]["route"] if calm_help["best_destination"] else None
        )
        calm_decision = evaluate_stay_or_move(
            vehicle_nearby=vehicle_nearby,
            route_known=route_known,
            emergency_symptoms=emergency_symptoms,
            water_litres=water_litres,
            best_route=calm_best_route,
            current_cell_hazard=current_cell_hazard,
            temperature_c=temperature_c,
            move_water_multiplier=current_app.config["SURVIVAL_MOVE_WATER_MULTIPLIER"],
        )

        if storm_active:
            protected = [crew_pos, base_camp] + calm_help["locations"]["water_points"] + calm_help["locations"]["shelters"]
            storm_cells = generate_storm_cells(
                terrain_data=terrain,
                step=step,
                active=True,
                route_path=calm_best_route["path"] if calm_best_route else None,
                protected_coords=protected,
            )
            active_help = evaluate_nearest_help(
                terrain_data=terrain,
                crew_pos=crew_pos,
                people=people,
                temperature_c=temperature_c,
                threat_grid=threat_grid,
                storm_cells=storm_cells,
                tile_size_meters=current_app.config["SURVIVAL_TILE_SIZE_METERS"],
                walk_speed_kmh=current_app.config["SURVIVAL_WALK_SPEED_KMH"],
                hazardous_penalty=current_app.config["SURVIVAL_HAZARDOUS_TERRAIN_PENALTY"],
                threat_cost_divisor=current_app.config["SURVIVAL_THREAT_COST_DIVISOR"],
                danger_threat_threshold=danger_threshold,
            )
            active_best_route = (
                active_help["best_destination"]["route"] if active_help["best_destination"] else None
            )
            active_decision = evaluate_stay_or_move(
                vehicle_nearby=vehicle_nearby,
                route_known=route_known,
                emergency_symptoms=emergency_symptoms,
                water_litres=water_litres,
                best_route=active_best_route,
                current_cell_hazard=current_cell_hazard,
                temperature_c=temperature_c,
                move_water_multiplier=current_app.config["SURVIVAL_MOVE_WATER_MULTIPLIER"],
            )
        else:
            storm_cells = []
            active_help = calm_help
            active_decision = calm_decision

        water_calc = calculate_water_survival(
            water_litres=water_litres,
            people=people,
            activity=activity,
            temperature_c=temperature_c,
            resting_rate_lph=current_app.config["SURVIVAL_RESTING_RATE_LPH"],
            walking_rate_lph=current_app.config["SURVIVAL_WALKING_RATE_LPH"],
            heat_threshold_c=current_app.config["SURVIVAL_HEAT_THRESHOLD_C"],
            heat_multiplier=current_app.config["SURVIVAL_HEAT_MULTIPLIER"],
        )

        storm_impact = _build_storm_impact(
            storm_active=storm_active,
            calm_help=calm_help,
            storm_help=active_help,
            calm_decision=calm_decision,
            storm_decision=active_decision,
        )
    except ValueError:
        current_app.logger.exception("Invalid Survival Mode configuration.")
        return jsonify({"error": "Invalid survival simulation configuration.", "status_code": 500}), 500
    except Exception:
        current_app.logger.exception("Unexpected error during survival status calculation.")
        return jsonify({"error": "Survival status calculation failed.", "status_code": 500}), 500

    return (
        jsonify(
            {
                "simulated": True,
                "survival_version": SURVIVAL_VERSION,
                "disclaimer": SIMULATION_DISCLAIMER,
                "seed": seed,
                "step": step,
                "tile_size_meters": current_app.config["SURVIVAL_TILE_SIZE_METERS"],
                "crew_position": crew_pos,
                "current_cell_hazard": current_cell_hazard,
                "base_camp": active_help["base_camp_info"],
                "water_points": active_help["locations"]["water_points"],
                "shelters": active_help["locations"]["shelters"],
                "storm": {
                    "simulated": True,
                    "active": storm_active,
                    "cells": storm_cells,
                    "impact": storm_impact,
                },
                "nearest_help": {
                    "best_destination": active_help["best_destination"],
                    "reachable_count": active_help["reachable_count"],
                    "total_count": active_help["total_count"],
                    "advice": active_help["advice"],
                    "destinations": active_help["destinations"],
                },
                "water_survival": water_calc,
                "stay_or_move": active_decision,
            }
        ),
        200,
    )


@survival_bp.post("/traceback")
def post_survival_traceback():
    """Reverse the recorded movement trail and check for storm-blocked or danger tiles."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Request body must be a valid JSON object.", "status_code": 400}), 400

    if "trail" not in body:
        return jsonify({"error": "Missing required field 'trail'.", "status_code": 400}), 400

    raw_trail = body["trail"]
    if not isinstance(raw_trail, list):
        return jsonify({"error": "trail must be a list of coordinate objects.", "status_code": 400}), 400

    try:
        raw_seed = body.get("seed", current_app.config["DEFAULT_SEED"])
        if isinstance(raw_seed, bool) or not isinstance(raw_seed, int) or not (0 <= raw_seed <= MAX_SEED):
            raise ValueError(f"seed must be an integer between 0 and {MAX_SEED}.")

        raw_step = body.get("step", 0)
        if isinstance(raw_step, bool) or not isinstance(raw_step, int) or not (0 <= raw_step <= MAX_SURVIVAL_STEP):
            raise ValueError(f"step must be an integer between 0 and {MAX_SURVIVAL_STEP}.")

        raw_storm = body.get("storm_active", False)
        if not isinstance(raw_storm, bool):
            raise ValueError("storm_active must be a boolean.")

        raw_storm_cells = body.get("storm_cells")
        if raw_storm_cells is not None and not isinstance(raw_storm_cells, list):
            raise ValueError("storm_cells must be a list when provided.")

        width = current_app.config["GRID_WIDTH"]
        height = current_app.config["GRID_HEIGHT"]

        # Validate trail items strictly before running threat/traceback logic.
        for idx, entry in enumerate(raw_trail):
            if not isinstance(entry, dict) or "x" not in entry or "y" not in entry:
                raise ValueError(f"trail[{idx}] must be an object with 'x' and 'y'.")
            tx, ty = entry["x"], entry["y"]
            if isinstance(tx, bool) or not isinstance(tx, int) or isinstance(ty, bool) or not isinstance(ty, int):
                raise ValueError(f"trail[{idx}] coordinates must be integers.")
            if not (0 <= tx < width and 0 <= ty < height):
                raise ValueError(f"trail[{idx}] coordinates ({tx}, {ty}) are outside grid bounds {width}x{height}.")

        # Validate optional storm_cells entries strictly when provided.
        if raw_storm_cells is not None:
            for idx, cell in enumerate(raw_storm_cells):
                if not isinstance(cell, dict) or "x" not in cell or "y" not in cell:
                    raise ValueError(f"storm_cells[{idx}] must be an object with 'x' and 'y'.")
                sx, sy = cell["x"], cell["y"]
                if isinstance(sx, bool) or not isinstance(sx, int) or isinstance(sy, bool) or not isinstance(sy, int):
                    raise ValueError(f"storm_cells[{idx}] coordinates must be integers.")
                if not (0 <= sx < width and 0 <= sy < height):
                    raise ValueError(f"storm_cells[{idx}] coordinates ({sx}, {sy}) are outside grid bounds {width}x{height}.")
    except ValueError as exc:
        return jsonify({"error": str(exc), "status_code": 400}), 400

    try:
        terrain = generate_terrain(
            seed=raw_seed,
            width=width,
            height=height,
            extraction_site_count=current_app.config["EXTRACTION_SITE_COUNT"],
        )
        threat = simulate_threats(
            terrain_data=terrain,
            step=raw_step,
            forecast_steps=1,
            decay_rate=current_app.config["THREAT_DECAY_RATE"],
            propagation_rate=current_app.config["THREAT_PROPAGATION_RATE"],
            disturbance_threshold=current_app.config["THREAT_DISTURBANCE_THRESHOLD"],
            initial_strength=current_app.config["THREAT_INITIAL_STRENGTH"],
        )
        if raw_storm_cells is not None:
            storm_cells = raw_storm_cells
        else:
            storm_cells = generate_storm_cells(
                terrain_data=terrain,
                step=raw_step,
                active=raw_storm,
            )

        result = evaluate_traceback(
            trail=raw_trail,
            storm_cells=storm_cells,
            width=width,
            height=height,
            threat_grid=threat["current"]["grid"],
            danger_threat_threshold=current_app.config["SURVIVAL_DANGER_THREAT_THRESHOLD"],
        )
        route_usable = not result["blocked"] and len(result["danger_cells"]) == 0
    except ValueError as exc:
        return jsonify({"error": str(exc), "status_code": 400}), 400
    except Exception:
        current_app.logger.exception("Unexpected error during traceback evaluation.")
        return jsonify({"error": "Traceback evaluation failed.", "status_code": 500}), 500

    return (
        jsonify(
            {
                "simulated": True,
                "disclaimer": SIMULATION_DISCLAIMER,
                "seed": raw_seed,
                "step": raw_step,
                "storm_active": raw_storm,
                "route_usable": route_usable,
                **result,
            }
        ),
        200,
    )
