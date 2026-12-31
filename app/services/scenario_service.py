"""Deterministic counterfactual scenario orchestration for Arrakis Pulse.

This module has zero Flask imports and reuses simulation_engine, threat_engine,
and optimizer directly so all three strategies share identical initial terrain
and scoring formulas with zero duplicated math.

Strategies orchestrated:
    - extract_now: immediate deployment to the recommended (or top-ranked) site at t.
    - wait: same target site evaluated at t + wait_steps, adding standby water cost
      directly into base_water_overhead so total water, water_remaining, feasibility,
      and water_efficiency all use the exact same water_budget denominator.
    - relocate: best distinct alternative site evaluated at step t.
"""

import math

from app.services.optimizer import (
    DEFAULT_BASE_WATER_OVERHEAD,
    DEFAULT_HARVEST_EFFICIENCY,
    DEFAULT_MAX_THREAT,
    DEFAULT_MIN_SPICE,
    DEFAULT_WATER_BUDGET,
    DEFAULT_WATER_PER_SPICE_UNIT,
    DEFAULT_WATER_PER_TRAVEL_COST,
    DEFAULT_WEIGHTS,
    evaluate_site,
    plan_extraction,
)
from app.services.threat_engine import (
    DEFAULT_DECAY_RATE,
    DEFAULT_DISTURBANCE_THRESHOLD,
    DEFAULT_INITIAL_STRENGTH,
    DEFAULT_PROPAGATION_RATE,
    MAX_SIM_STEP,
    simulate_threats,
)

DEFAULT_WAIT_STEPS = 3
DEFAULT_WAIT_WATER_PER_STEP = 2.0
MAX_WAIT_STEPS = 20
# Delayed step + forecast_steps (1) must stay within MAX_SIM_STEP (50).
MAX_SCENARIO_HORIZON = MAX_SIM_STEP - 1


def _is_finite_number(value) -> bool:
    """Return True if value is a finite int/float (excluding bool)."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _validate_scenario_params(step: int, wait_steps: int, wait_water_per_step: float) -> float:
    """Validate scenario timing and standby water parameters."""
    if isinstance(step, bool) or not isinstance(step, int) or not (0 <= step <= MAX_SCENARIO_HORIZON - 1):
        raise ValueError(f"step must be an integer between 0 and {MAX_SCENARIO_HORIZON - 1}.")
    if (
        isinstance(wait_steps, bool)
        or not isinstance(wait_steps, int)
        or not (1 <= wait_steps <= MAX_WAIT_STEPS)
    ):
        raise ValueError(f"wait_steps must be an integer between 1 and {MAX_WAIT_STEPS}.")
    if step + wait_steps > MAX_SCENARIO_HORIZON:
        raise ValueError(
            f"step + wait_steps must not exceed {MAX_SCENARIO_HORIZON} "
            f"(got {step} + {wait_steps} = {step + wait_steps})."
        )
    if not _is_finite_number(wait_water_per_step) or float(wait_water_per_step) < 0.0:
        raise ValueError("wait_water_per_step must be a finite non-negative number.")
    return float(wait_water_per_step)


def _build_unavailable_scenario(strategy: str, label: str, step: int, reason: str) -> dict:
    """Return a consistent placeholder dict when a scenario cannot be formed."""
    return {
        "strategy": strategy,
        "label": label,
        "available": False,
        "step": step,
        "target_site": None,
        "feasible": False,
        "infeasibility_reasons": [reason],
        "wait_standby_water": 0.0,
        "threat_change": None,
        "threat_trend": None,
        "metrics": None,
        "scores": None,
        "explanation": reason,
    }


def _describe_threat_trend(now_threat: float, later_threat: float) -> tuple[float, str]:
    """Compute threat change and classify it honestly as improved, flat, or worsened."""
    delta = round(later_threat - now_threat, 2)
    if delta < -0.01:
        return delta, "improved"
    if delta > 0.01:
        return delta, "worsened"
    return 0.0, "flat"


def run_counterfactual_scenarios(
    terrain_data: dict,
    step: int = 0,
    wait_steps: int = DEFAULT_WAIT_STEPS,
    wait_water_per_step: float = DEFAULT_WAIT_WATER_PER_STEP,
    water_budget: float = DEFAULT_WATER_BUDGET,
    max_threat: float = DEFAULT_MAX_THREAT,
    min_spice: float = DEFAULT_MIN_SPICE,
    harvest_efficiency: float = DEFAULT_HARVEST_EFFICIENCY,
    base_water_overhead: float = DEFAULT_BASE_WATER_OVERHEAD,
    water_per_travel_cost: float = DEFAULT_WATER_PER_TRAVEL_COST,
    water_per_spice_unit: float = DEFAULT_WATER_PER_SPICE_UNIT,
    weights: dict[str, float] | None = None,
    decay_rate: float = DEFAULT_DECAY_RATE,
    propagation_rate: float = DEFAULT_PROPAGATION_RATE,
    disturbance_threshold: float = DEFAULT_DISTURBANCE_THRESHOLD,
    initial_strength: float = DEFAULT_INITIAL_STRENGTH,
) -> dict:
    """Orchestrate Extract Now, Wait, and Relocate from one shared initial terrain."""
    standby_rate = _validate_scenario_params(step, wait_steps, wait_water_per_step)
    delayed_step = step + wait_steps
    wait_standby_water = round(wait_steps * standby_rate, 2)

    # 1. Shared current-step threat and extraction baseline.
    threat_now = simulate_threats(
        terrain_data=terrain_data,
        step=step,
        forecast_steps=1,
        decay_rate=decay_rate,
        propagation_rate=propagation_rate,
        disturbance_threshold=disturbance_threshold,
        initial_strength=initial_strength,
    )
    plan_now = plan_extraction(
        terrain_data=terrain_data,
        threat_data=threat_now,
        water_budget=water_budget,
        max_threat=max_threat,
        min_spice=min_spice,
        harvest_efficiency=harvest_efficiency,
        base_water_overhead=base_water_overhead,
        water_per_travel_cost=water_per_travel_cost,
        water_per_spice_unit=water_per_spice_unit,
        weights=weights,
    )

    ranked_now = plan_now["ranked_sites"]
    if not ranked_now:
        no_site_reason = "No extraction site exists on this terrain."
        return {
            "seed": terrain_data.get("seed"),
            "starting_step": step,
            "wait_steps": wait_steps,
            "wait_water_per_step": standby_rate,
            "wait_standby_water": wait_standby_water,
            "constraints": plan_now["constraints"],
            "assumptions": {
                **plan_now["assumptions"],
                "wait_water_per_step": standby_rate,
                "wait_standby_water": wait_standby_water,
            },
            "shared_terrain_summary": dict(terrain_data.get("terrain_summary", {})),
            "base_camp": dict(terrain_data["base_camp"]),
            "scenarios": [
                _build_unavailable_scenario("extract_now", "Extract Now", step, no_site_reason),
                _build_unavailable_scenario("wait", f"Wait (+{wait_steps} steps)", delayed_step, no_site_reason),
                _build_unavailable_scenario("relocate", "Relocate", step, no_site_reason),
            ],
        }

    # Extract Now targets the recommended feasible site, or top-ranked site if none are feasible.
    primary_site = plan_now["recommended_site"] or ranked_now[0]
    extract_now = {
        "strategy": "extract_now",
        "label": "Extract Now",
        "available": True,
        "step": step,
        "target_site": {
            "id": primary_site["id"],
            "x": primary_site["x"],
            "y": primary_site["y"],
            "terrain_type": primary_site["terrain_type"],
        },
        "feasible": primary_site["feasible"],
        "infeasibility_reasons": list(primary_site["infeasibility_reasons"]),
        "wait_standby_water": 0.0,
        "threat_change": 0.0,
        "threat_trend": "baseline",
        "metrics": dict(primary_site["metrics"]),
        "scores": dict(primary_site["scores"]),
        "explanation": primary_site["explanation"],
    }

    # 2. Wait scenario: same target site evaluated at step + wait_steps with standby water
    # added directly to base_water_overhead so total water, remaining water, feasibility,
    # and water_efficiency all share the exact original water_budget denominator.
    threat_later = simulate_threats(
        terrain_data=terrain_data,
        step=delayed_step,
        forecast_steps=1,
        decay_rate=decay_rate,
        propagation_rate=propagation_rate,
        disturbance_threshold=disturbance_threshold,
        initial_strength=initial_strength,
    )
    primary_site_input = next(
        site for site in terrain_data["extraction_sites"] if site["id"] == primary_site["id"]
    )
    wait_eval = evaluate_site(
        site=primary_site_input,
        base_camp=terrain_data["base_camp"],
        terrain_grid=terrain_data["grid"],
        threat_grid=threat_later["current"]["grid"],
        water_budget=plan_now["constraints"]["water_budget"],
        max_threat=plan_now["constraints"]["max_threat"],
        min_spice=plan_now["constraints"]["min_spice"],
        harvest_efficiency=harvest_efficiency,
        base_water_overhead=base_water_overhead + wait_standby_water,
        water_per_travel_cost=water_per_travel_cost,
        water_per_spice_unit=water_per_spice_unit,
        weights=plan_now["assumptions"]["weights"],
    )

    now_threat = primary_site["metrics"]["threat_level"]
    later_threat = wait_eval["metrics"]["threat_level"]
    threat_change, threat_trend = _describe_threat_trend(now_threat, later_threat)

    wait_reasons = list(wait_eval["infeasibility_reasons"])
    if wait_standby_water >= plan_now["constraints"]["water_budget"]:
        wait_reasons.append(
            f"Waiting {wait_steps} step(s) consumes {wait_standby_water:.1f} WU standby water, "
            f"exhausting the {plan_now['constraints']['water_budget']:.1f} WU water budget."
        )

    if threat_trend == "improved":
        trend_note = (
            f"Threat improved by {abs(threat_change):.2f} (from {now_threat:.2f} to "
            f"{later_threat:.2f}) after waiting {wait_steps} step(s); "
            f"standby water added {wait_standby_water:.1f} WU."
        )
    elif threat_trend == "worsened":
        trend_note = (
            f"Threat worsened by {threat_change:.2f} (from {now_threat:.2f} to "
            f"{later_threat:.2f}) after waiting {wait_steps} step(s); "
            f"standby water added {wait_standby_water:.1f} WU."
        )
    else:
        trend_note = (
            f"Threat stayed flat at {later_threat:.2f} after waiting {wait_steps} step(s); "
            f"waiting added {wait_standby_water:.1f} WU standby water without reducing threat."
        )

    wait_metrics = dict(wait_eval["metrics"])
    wait_metrics["wait_standby_water"] = wait_standby_water
    wait_scenario = {
        "strategy": "wait",
        "label": f"Wait (+{wait_steps} steps)",
        "available": True,
        "step": delayed_step,
        "target_site": {
            "id": wait_eval["id"],
            "x": wait_eval["x"],
            "y": wait_eval["y"],
            "terrain_type": wait_eval["terrain_type"],
        },
        "feasible": wait_eval["feasible"] and len(wait_reasons) == 0,
        "infeasibility_reasons": wait_reasons,
        "wait_standby_water": wait_standby_water,
        "threat_change": threat_change,
        "threat_trend": threat_trend,
        "metrics": wait_metrics,
        "scores": dict(wait_eval["scores"]),
        "explanation": f"{wait_eval['explanation']} {trend_note}",
    }

    # 3. Relocate scenario: best distinct alternative site evaluated at the same step t.
    alternatives = [site for site in ranked_now if site["id"] != primary_site["id"]]
    if not alternatives:
        relocate = _build_unavailable_scenario(
            "relocate",
            "Relocate",
            step,
            "No alternative extraction site exists on this terrain.",
        )
    else:
        alt_site = alternatives[0]
        relocate = {
            "strategy": "relocate",
            "label": "Relocate",
            "available": True,
            "step": step,
            "target_site": {
                "id": alt_site["id"],
                "x": alt_site["x"],
                "y": alt_site["y"],
                "terrain_type": alt_site["terrain_type"],
            },
            "feasible": alt_site["feasible"],
            "infeasibility_reasons": list(alt_site["infeasibility_reasons"]),
            "wait_standby_water": 0.0,
            "threat_change": round(alt_site["metrics"]["threat_level"] - now_threat, 2),
            "threat_trend": _describe_threat_trend(now_threat, alt_site["metrics"]["threat_level"])[1],
            "metrics": dict(alt_site["metrics"]),
            "scores": dict(alt_site["scores"]),
            "explanation": alt_site["explanation"],
        }

    return {
        "seed": terrain_data.get("seed"),
        "starting_step": step,
        "wait_steps": wait_steps,
        "wait_water_per_step": standby_rate,
        "wait_standby_water": wait_standby_water,
        "constraints": plan_now["constraints"],
        "assumptions": {
            **plan_now["assumptions"],
            "wait_water_per_step": standby_rate,
            "wait_standby_water": wait_standby_water,
        },
        "shared_terrain_summary": dict(terrain_data.get("terrain_summary", {})),
        "base_camp": dict(terrain_data["base_camp"]),
        "scenarios": [extract_now, wait_scenario, relocate],
    }
