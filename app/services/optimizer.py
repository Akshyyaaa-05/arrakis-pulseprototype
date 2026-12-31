"""Deterministic, explainable extraction site planner for Arrakis Pulse.

This module is pure Python with zero Flask imports so scoring, corridor travel
estimates, water-budget calculations, and feasibility checks can be tested
independently of the web layer.

Honesty note:
    Water consumption, harvest efficiency, and corridor travel difficulty are
    simulated planning assumptions. Straight-line corridor sampling is an
    approximation and does NOT represent a safe or navigable A* route.
"""

import math

PLANNER_VERSION = "1.0.0"

# Reference maximum cell traversal cost (matches TERRAIN_SPECS["hazardous"] = 5.0).
MAX_TERRAIN_TRAVERSAL_COST = 5.0

# Default fictional planning parameters (match Config defaults).
DEFAULT_WATER_BUDGET = 100.0
DEFAULT_MAX_THREAT = 60.0
DEFAULT_MIN_SPICE = 20.0
DEFAULT_HARVEST_EFFICIENCY = 0.80
DEFAULT_BASE_WATER_OVERHEAD = 10.0
DEFAULT_WATER_PER_TRAVEL_COST = 0.65
DEFAULT_WATER_PER_SPICE_UNIT = 0.25

DEFAULT_WEIGHTS: dict[str, float] = {
    "yield": 0.45,
    "safety": 0.30,
    "travel": 0.15,
    "water": 0.10,
}

SCORING_COMPONENTS_EXPLANATION: dict[str, str] = {
    "yield_score": (
        "Simulated expected spice yield normalized to 0-100 "
        "(expected_yield / (100 * harvest_efficiency) * 100)."
    ),
    "safety_score": "100 minus current threat_level at the site (0-100, higher is safer).",
    "travel_efficiency": (
        "100 minus normalized round-trip corridor travel cost (0-100, higher is easier)."
    ),
    "water_efficiency": (
        "100 minus clipped water_budget_ratio * 100 (0-100, higher leaves more reserve)."
    ),
    "total_score": (
        "Weighted sum of yield_score, safety_score, travel_efficiency, and "
        "water_efficiency using weights summing to 1.0."
    ),
}


def _is_finite_number(value) -> bool:
    """Return True if value is a finite int/float (excluding bool)."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _validate_positive_number(name: str, value: float, allow_zero: bool = False) -> float:
    """Validate a finite, non-boolean positive (or non-negative) number."""
    if not _is_finite_number(value):
        raise ValueError(f"{name} must be a finite number (not bool).")
    num = float(value)
    if allow_zero and num < 0.0:
        raise ValueError(f"{name} must be non-negative.")
    if not allow_zero and num <= 0.0:
        raise ValueError(f"{name} must be greater than 0.")
    return num


def _validate_range(name: str, value: float, low: float, high: float) -> float:
    """Validate a finite, non-boolean number within [low, high]."""
    if not _is_finite_number(value):
        raise ValueError(f"{name} must be a finite number (not bool).")
    num = float(value)
    if not (low <= num <= high):
        raise ValueError(f"{name} must be between {low} and {high}.")
    return num


def _validate_weights(weights: dict[str, float] | None) -> dict[str, float]:
    """Validate scoring weights: exact keys, non-negative finite numbers summing to 1.0."""
    resolved = dict(DEFAULT_WEIGHTS) if weights is None else dict(weights)
    expected_keys = set(DEFAULT_WEIGHTS.keys())
    if set(resolved.keys()) != expected_keys:
        raise ValueError(f"weights must contain exactly keys: {sorted(expected_keys)}.")

    validated: dict[str, float] = {}
    for key in ("yield", "safety", "travel", "water"):
        validated[key] = _validate_positive_number(f"weights['{key}']", resolved[key], allow_zero=True)

    weight_sum = sum(validated.values())
    if not math.isclose(weight_sum, 1.0, rel_tol=0.0, abs_tol=1e-6):
        raise ValueError(f"weights must sum to 1.0 (got {weight_sum:.6f}).")

    return validated


def _validate_grid_coords(x, y, width: int, height: int, label: str) -> tuple[int, int]:
    """Validate integer grid coordinates (excluding booleans) within map bounds."""
    if isinstance(x, bool) or not isinstance(x, int) or isinstance(y, bool) or not isinstance(y, int):
        raise ValueError(f"{label} coordinates must be integers.")
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError(f"{label} coordinates ({x}, {y}) are outside grid bounds {width}x{height}.")
    return x, y


def _validate_terrain_and_threat(terrain_data: dict, threat_data: dict) -> tuple[int, int]:
    """Validate terrain_data and threat_data structures and dimensions."""
    if not isinstance(terrain_data, dict) or not isinstance(terrain_data.get("grid"), list):
        raise ValueError("terrain_data must be a dict containing a 2D 'grid' list.")
    if not isinstance(terrain_data.get("base_camp"), dict):
        raise ValueError("terrain_data must contain a 'base_camp' dict.")
    if not isinstance(terrain_data.get("extraction_sites"), list):
        raise ValueError("terrain_data must contain an 'extraction_sites' list.")

    terrain_grid = terrain_data["grid"]
    height = len(terrain_grid)
    if height < 1 or not isinstance(terrain_grid[0], list) or len(terrain_grid[0]) < 1:
        raise ValueError("terrain_data['grid'] must be a non-empty 2D list.")
    width = len(terrain_grid[0])
    if any(not isinstance(row, list) or len(row) != width for row in terrain_grid):
        raise ValueError("terrain_data['grid'] must be rectangular.")

    if not isinstance(threat_data, dict) or not isinstance(threat_data.get("current"), dict):
        raise ValueError("threat_data must be a dict containing a 'current' dict.")
    threat_grid = threat_data["current"].get("grid")
    if not isinstance(threat_grid, list) or len(threat_grid) != height:
        raise ValueError("threat_data['current']['grid'] must match terrain_data height.")
    if any(not isinstance(row, list) or len(row) != width for row in threat_grid):
        raise ValueError("threat_data['current']['grid'] must match terrain_data width.")

    return width, height


def estimate_corridor_travel(base_camp: dict, site: dict, terrain_grid: list[list[dict]]) -> dict:
    """Estimate round-trip travel difficulty using straight-line corridor sampling.

    This is NOT A* pathfinding and does not route around rocky or hazardous tiles.
    When base_camp == site, all distance, sampling, cost, and hazard counts are 0.
    """
    height = len(terrain_grid)
    width = len(terrain_grid[0])
    bx, by = _validate_grid_coords(base_camp["x"], base_camp["y"], width, height, "base_camp")
    sx, sy = _validate_grid_coords(site["x"], site["y"], width, height, site.get("id", "site"))

    dx = sx - bx
    dy = sy - by
    manhattan_distance = abs(dx) + abs(dy)

    if manhattan_distance == 0:
        return {
            "manhattan_distance": 0,
            "sampled_cells": 0,
            "avg_corridor_cost": 0.0,
            "round_trip_travel_cost": 0.0,
            "hazardous_corridor_cells": 0,
        }

    # Sample unique integer grid cells along the straight line from base camp (excluded) to site.
    steps = max(abs(dx), abs(dy))
    sampled_coords: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = {(bx, by)}

    for index in range(1, steps + 1):
        cx = round(bx + dx * (index / steps))
        cy = round(by + dy * (index / steps))
        coord = (cx, cy)
        if coord not in seen:
            seen.add(coord)
            sampled_coords.append(coord)

    costs: list[float] = []
    hazardous_count = 0
    for cx, cy in sampled_coords:
        cell = terrain_grid[cy][cx]
        costs.append(float(cell["traversal_cost"]))
        if cell["terrain_type"] == "hazardous":
            hazardous_count += 1

    avg_corridor_cost = sum(costs) / len(costs)
    round_trip_travel_cost = 2.0 * manhattan_distance * avg_corridor_cost

    return {
        "manhattan_distance": manhattan_distance,
        "sampled_cells": len(sampled_coords),
        "avg_corridor_cost": avg_corridor_cost,
        "round_trip_travel_cost": round_trip_travel_cost,
        "hazardous_corridor_cells": hazardous_count,
    }


def _build_site_explanation(
    terrain_type: str,
    feasible: bool,
    infeasibility_reasons: list[str],
    expected_yield: float,
    threat_level: float,
    water_remaining: float,
    hazardous_corridor_cells: int,
) -> str:
    """Create a clear, honest plain-English explanation for a single evaluated site."""
    if feasible:
        base_text = (
            f"Feasible site on {terrain_type} terrain with expected yield {expected_yield:.1f}, "
            f"threat {threat_level:.2f}, and {water_remaining:.1f} WU water reserve remaining."
        )
    else:
        reasons_text = "; ".join(infeasibility_reasons)
        base_text = f"Infeasible site on {terrain_type} terrain: {reasons_text}"

    if hazardous_corridor_cells > 0:
        noun = "cell" if hazardous_corridor_cells == 1 else "cells"
        base_text += (
            f" Warning: straight-line corridor estimate crosses {hazardous_corridor_cells} "
            f"hazardous terrain {noun}; this estimate does not represent a safe or navigable route."
        )

    return base_text


def evaluate_site(
    site: dict,
    base_camp: dict,
    terrain_grid: list[list[dict]],
    threat_grid: list[list[dict]],
    water_budget: float = DEFAULT_WATER_BUDGET,
    max_threat: float = DEFAULT_MAX_THREAT,
    min_spice: float = DEFAULT_MIN_SPICE,
    harvest_efficiency: float = DEFAULT_HARVEST_EFFICIENCY,
    base_water_overhead: float = DEFAULT_BASE_WATER_OVERHEAD,
    water_per_travel_cost: float = DEFAULT_WATER_PER_TRAVEL_COST,
    water_per_spice_unit: float = DEFAULT_WATER_PER_SPICE_UNIT,
    weights: dict[str, float] | None = None,
) -> dict:
    """Evaluate one extraction site's metrics, feasibility, component scores, and explanation."""
    validated_weights = _validate_weights(weights)
    height = len(terrain_grid)
    width = len(terrain_grid[0])

    sx, sy = _validate_grid_coords(site["x"], site["y"], width, height, site.get("id", "site"))
    terrain_cell = terrain_grid[sy][sx]
    threat_cell = threat_grid[sy][sx]

    terrain_type = terrain_cell["terrain_type"]
    spice_density = float(terrain_cell["spice_density"])
    threat_level = float(threat_cell["threat_level"])
    threat_zone = threat_cell["zone"]

    # 1. Travel estimate (returns zeros safely when base_camp == site).
    travel = estimate_corridor_travel(base_camp, site, terrain_grid)
    round_trip_travel_cost = travel["round_trip_travel_cost"]

    # 2. Simulated expected spice yield.
    expected_yield = spice_density * harvest_efficiency

    # 3. Simulated water consumption (travel water is 0.0 when round_trip_travel_cost == 0.0).
    travel_water = water_per_travel_cost * round_trip_travel_cost
    processing_water = water_per_spice_unit * expected_yield
    estimated_water = base_water_overhead + travel_water + processing_water
    water_remaining = water_budget - estimated_water
    water_budget_ratio = estimated_water / water_budget

    # 4. Operational feasibility checklist (collect every violated constraint).
    infeasibility_reasons: list[str] = []
    if terrain_type == "hazardous":
        infeasibility_reasons.append("Site sits on hazardous terrain.")
    if spice_density < min_spice:
        infeasibility_reasons.append(
            f"Spice density ({spice_density:.1f}) is below minimum threshold ({min_spice:.1f})."
        )
    if threat_level > max_threat:
        infeasibility_reasons.append(
            f"Current threat level ({threat_level:.2f}) exceeds maximum allowed ({max_threat:.2f})."
        )
    if estimated_water > water_budget:
        infeasibility_reasons.append(
            f"Estimated water consumption ({estimated_water:.1f} WU) exceeds available "
            f"water budget ({water_budget:.1f} WU)."
        )
    feasible = len(infeasibility_reasons) == 0

    # 5. Normalized 0..100 component scores (higher = better).
    reference_max_yield = 100.0 * harvest_efficiency
    yield_score = min(100.0, max(0.0, (expected_yield / reference_max_yield) * 100.0))
    safety_score = min(100.0, max(0.0, 100.0 - threat_level))

    max_distance = (width - 1) + (height - 1)
    max_ref_travel = 2.0 * max_distance * MAX_TERRAIN_TRAVERSAL_COST
    if max_ref_travel > 0.0:
        travel_cost_score = min(100.0, max(0.0, (round_trip_travel_cost / max_ref_travel) * 100.0))
    else:
        travel_cost_score = 0.0
    travel_efficiency = 100.0 - travel_cost_score

    water_cost_score = min(100.0, max(0.0, water_budget_ratio * 100.0))
    water_efficiency = 100.0 - water_cost_score

    weighted_yield = validated_weights["yield"] * yield_score
    weighted_safety = validated_weights["safety"] * safety_score
    weighted_travel = validated_weights["travel"] * travel_efficiency
    weighted_water = validated_weights["water"] * water_efficiency
    total_score = weighted_yield + weighted_safety + weighted_travel + weighted_water

    explanation = _build_site_explanation(
        terrain_type=terrain_type,
        feasible=feasible,
        infeasibility_reasons=infeasibility_reasons,
        expected_yield=expected_yield,
        threat_level=threat_level,
        water_remaining=water_remaining,
        hazardous_corridor_cells=travel["hazardous_corridor_cells"],
    )

    return {
        "id": str(site.get("id", f"SITE-{sx}-{sy}")),
        "x": sx,
        "y": sy,
        "terrain_type": terrain_type,
        "feasible": feasible,
        "infeasibility_reasons": infeasibility_reasons,
        "metrics": {
            "spice_density": round(spice_density, 2),
            "expected_yield": round(expected_yield, 2),
            "threat_level": round(threat_level, 2),
            "threat_zone": threat_zone,
            "manhattan_distance": travel["manhattan_distance"],
            "sampled_cells": travel["sampled_cells"],
            "avg_corridor_cost": round(travel["avg_corridor_cost"], 2),
            "round_trip_travel_cost": round(round_trip_travel_cost, 2),
            "hazardous_corridor_cells": travel["hazardous_corridor_cells"],
            "travel_water_cost": round(travel_water, 2),
            "estimated_water": round(estimated_water, 2),
            "water_remaining": round(water_remaining, 2),
            "water_budget_ratio": round(water_budget_ratio, 4),
        },
        "scores": {
            "yield_score": round(yield_score, 2),
            "safety_score": round(safety_score, 2),
            "travel_efficiency": round(travel_efficiency, 2),
            "water_efficiency": round(water_efficiency, 2),
            "weighted_contributions": {
                "yield": round(weighted_yield, 2),
                "safety": round(weighted_safety, 2),
                "travel": round(weighted_travel, 2),
                "water": round(weighted_water, 2),
            },
            "total_score": round(total_score, 2),
        },
        "explanation": explanation,
    }


def plan_extraction(
    terrain_data: dict,
    threat_data: dict,
    water_budget: float = DEFAULT_WATER_BUDGET,
    max_threat: float = DEFAULT_MAX_THREAT,
    min_spice: float = DEFAULT_MIN_SPICE,
    harvest_efficiency: float = DEFAULT_HARVEST_EFFICIENCY,
    base_water_overhead: float = DEFAULT_BASE_WATER_OVERHEAD,
    water_per_travel_cost: float = DEFAULT_WATER_PER_TRAVEL_COST,
    water_per_spice_unit: float = DEFAULT_WATER_PER_SPICE_UNIT,
    weights: dict[str, float] | None = None,
) -> dict:
    """Rank all extraction sites deterministically and recommend the best feasible site."""
    _validate_terrain_and_threat(terrain_data, threat_data)

    budget = _validate_positive_number("water_budget", water_budget, allow_zero=False)
    threat_limit = _validate_range("max_threat", max_threat, 0.0, 100.0)
    spice_limit = _validate_range("min_spice", min_spice, 0.0, 100.0)
    efficiency = _validate_range("harvest_efficiency", harvest_efficiency, 0.1, 1.0)
    overhead = _validate_positive_number("base_water_overhead", base_water_overhead, allow_zero=True)
    per_travel = _validate_positive_number(
        "water_per_travel_cost", water_per_travel_cost, allow_zero=True
    )
    per_spice = _validate_positive_number(
        "water_per_spice_unit", water_per_spice_unit, allow_zero=True
    )
    validated_weights = _validate_weights(weights)

    terrain_grid = terrain_data["grid"]
    threat_grid = threat_data["current"]["grid"]
    base_camp = terrain_data["base_camp"]
    extraction_sites = terrain_data["extraction_sites"]

    evaluated = [
        evaluate_site(
            site=site,
            base_camp=base_camp,
            terrain_grid=terrain_grid,
            threat_grid=threat_grid,
            water_budget=budget,
            max_threat=threat_limit,
            min_spice=spice_limit,
            harvest_efficiency=efficiency,
            base_water_overhead=overhead,
            water_per_travel_cost=per_travel,
            water_per_spice_unit=per_spice,
            weights=validated_weights,
        )
        for site in extraction_sites
    ]

    # Feasible sites always outrank infeasible sites; deterministic tie-breaking follows.
    evaluated.sort(
        key=lambda item: (
            0 if item["feasible"] else 1,
            -item["scores"]["total_score"],
            item["metrics"]["threat_level"],
            item["metrics"]["estimated_water"],
            item["id"],
        )
    )

    ranked_sites = [{"rank": idx, **site} for idx, site in enumerate(evaluated, start=1)]
    feasible_sites = [site for site in ranked_sites if site["feasible"]]
    infeasible_count = len(ranked_sites) - len(feasible_sites)

    if feasible_sites:
        recommended = feasible_sites[0]
        if len(feasible_sites) > 1:
            runner_up = feasible_sites[1]
            recommendation_reason = (
                f"{recommended['id']} is recommended as the highest-scoring feasible site "
                f"(score {recommended['scores']['total_score']:.2f} vs. "
                f"{runner_up['scores']['total_score']:.2f} for {runner_up['id']})."
            )
        else:
            recommendation_reason = (
                f"{recommended['id']} is recommended as the only feasible site "
                f"(score {recommended['scores']['total_score']:.2f})."
            )
    else:
        recommended = None
        if not ranked_sites:
            recommendation_reason = "No extraction sites are available on this terrain."
        else:
            recommendation_reason = (
                "No feasible extraction site meets the current operational constraints; "
                "deployment is not recommended."
            )

    return {
        "seed": terrain_data.get("seed"),
        "step": threat_data["current"].get("step", 0),
        "planner_version": PLANNER_VERSION,
        "planning_type": "deterministic_weighted_scoring",
        "disclaimer": (
            "Simulated planning model using approximate straight-line corridor travel and "
            "fictional water/yield assumptions — not ML or full A* pathfinding."
        ),
        "constraints": {
            "water_budget": budget,
            "max_threat": threat_limit,
            "min_spice": spice_limit,
        },
        "assumptions": {
            "harvest_efficiency": efficiency,
            "base_water_overhead": overhead,
            "water_per_travel_cost": per_travel,
            "water_per_spice_unit": per_spice,
            "travel_method": "manhattan_corridor_sample",
            "weights": validated_weights,
            "scoring_components": dict(SCORING_COMPONENTS_EXPLANATION),
        },
        "base_camp": dict(base_camp),
        "recommended_site": recommended,
        "recommendation_reason": recommendation_reason,
        "summary": {
            "total_sites": len(ranked_sites),
            "feasible_count": len(feasible_sites),
            "infeasible_count": infeasible_count,
        },
        "ranked_sites": ranked_sites,
    }
