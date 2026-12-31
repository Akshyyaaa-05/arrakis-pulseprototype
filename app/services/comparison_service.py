"""Pure mission comparison and deterministic strategy selection logic.

Kept separate from scenario orchestration (scenario_service.py) and optimizer
scoring (optimizer.py). This module never recalculates site scores — it ranks
and compares the scenario results produced from identical initial conditions.
"""

COMPARISON_VERSION = "1.0.0"

# Tie-break preference order favors immediacy when feasible scores/risks/water tie.
_STRATEGY_ORDER = {
    "extract_now": 0,
    "relocate": 1,
    "wait": 2,
}


def _compute_resource_efficiency(scenario: dict) -> float | None:
    """Compute simulated spice yield per total water unit consumed."""
    metrics = scenario.get("metrics")
    if not metrics:
        return None
    water = float(metrics["estimated_water"])
    if water <= 0.0:
        return 0.0
    return round(float(metrics["expected_yield"]) / water, 3)


def _compute_deltas(scenario: dict, baseline: dict | None) -> dict | None:
    """Compute metric deltas relative to the Extract Now baseline."""
    if (
        not baseline
        or not scenario.get("available")
        or not baseline.get("available")
        or not scenario.get("metrics")
        or not baseline.get("metrics")
    ):
        return None

    s_metrics = scenario["metrics"]
    b_metrics = baseline["metrics"]
    return {
        "yield_delta": round(s_metrics["expected_yield"] - b_metrics["expected_yield"], 2),
        "water_delta": round(s_metrics["estimated_water"] - b_metrics["estimated_water"], 2),
        "travel_delta": round(
            s_metrics["round_trip_travel_cost"] - b_metrics["round_trip_travel_cost"], 2
        ),
        "threat_delta": round(s_metrics["threat_level"] - b_metrics["threat_level"], 2),
        "score_delta": round(
            scenario["scores"]["total_score"] - baseline["scores"]["total_score"], 2
        ),
    }


def _build_recommendation_reason(ranked: list[dict], baseline: dict | None) -> tuple[str | None, str, str]:
    """Select the winning strategy and explain why it beats alternatives."""
    feasible = [item for item in ranked if item["available"] and item["feasible"]]
    if not feasible:
        summary_parts = [
            f"{item['label']}: {'; '.join(item['infeasibility_reasons'])}"
            for item in ranked
        ]
        reason = (
            "No viable strategy satisfies current constraints; holding deployment is recommended. "
            + " | ".join(summary_parts)
        )
        return None, "no_viable_strategy", reason

    winner = feasible[0]
    w_score = winner["scores"]["total_score"]

    if winner["strategy"] == "extract_now":
        if len(feasible) > 1:
            runner_up = feasible[1]
            r_score = runner_up["scores"]["total_score"]
            if runner_up["strategy"] == "wait":
                trend = runner_up.get("threat_trend")
                extra = (
                    f"waiting did not justify the {runner_up['wait_standby_water']:.1f} WU "
                    f"standby water cost (threat {trend})"
                )
            else:
                extra = f"{runner_up['label']} scored lower ({r_score:.2f})"
            reason = (
                f"Extract Now is recommended (score {w_score:.2f} vs. {r_score:.2f} for "
                f"{runner_up['label']}); {extra}."
            )
        else:
            reason = (
                f"Extract Now is recommended as the only feasible strategy "
                f"(score {w_score:.2f})."
            )
        return winner["strategy"], "optimal_strategy_found", reason

    # Non-baseline winner (Wait or Relocate): explain concrete advantage over Extract Now.
    deltas = winner.get("deltas_vs_extract_now")
    if baseline and not baseline["feasible"]:
        reason = (
            f"{winner['label']} is recommended (score {w_score:.2f}) because Extract Now "
            f"is infeasible ({'; '.join(baseline['infeasibility_reasons'])})."
        )
    elif deltas is not None:
        details = [
            f"score {deltas['score_delta']:+.2f}",
            f"threat {deltas['threat_delta']:+.2f}",
            f"water {deltas['water_delta']:+.1f} WU",
            f"yield {deltas['yield_delta']:+.1f}",
        ]
        reason = (
            f"{winner['label']} is recommended over Extract Now "
            f"({', '.join(details)})."
        )
    else:
        reason = f"{winner['label']} is recommended (score {w_score:.2f})."

    return winner["strategy"], "optimal_strategy_found", reason


def compare_scenarios(orchestration_result: dict) -> dict:
    """Rank orchestrated counterfactual scenarios and explain the recommended strategy."""
    raw_scenarios = orchestration_result.get("scenarios", [])
    baseline = next((item for item in raw_scenarios if item["strategy"] == "extract_now"), None)

    enriched = []
    for scenario in raw_scenarios:
        copy = dict(scenario)
        copy["resource_efficiency"] = _compute_resource_efficiency(scenario)
        copy["deltas_vs_extract_now"] = _compute_deltas(scenario, baseline)
        enriched.append(copy)

    def sort_key(item: dict):
        available = bool(item.get("available"))
        feasible = available and bool(item.get("feasible"))
        order = _STRATEGY_ORDER.get(item["strategy"], 99)
        score = item["scores"]["total_score"] if item.get("scores") else -1.0
        threat = item["metrics"]["threat_level"] if item.get("metrics") else float("inf")
        water = item["metrics"]["estimated_water"] if item.get("metrics") else float("inf")
        reason_count = len(item.get("infeasibility_reasons", []))

        if feasible:
            return (0, 0, -score, threat, water, order)
        return (1, 0 if available else 1, -score, reason_count, order)

    enriched.sort(key=sort_key)

    ranked_scenarios = []
    for index, item in enumerate(enriched, start=1):
        if not item["available"]:
            outcome = "unavailable"
        elif not item["feasible"]:
            outcome = "infeasible"
        elif index == 1:
            outcome = "viable_optimal"
        else:
            outcome = "viable_alternative"

        ranked_scenarios.append({"rank": index, "outcome": outcome, **item})

    recommended_strategy, mission_outcome, recommendation_reason = _build_recommendation_reason(
        ranked_scenarios, baseline
    )

    feasible_count = sum(1 for item in ranked_scenarios if item["available"] and item["feasible"])
    return {
        "seed": orchestration_result.get("seed"),
        "starting_step": orchestration_result.get("starting_step"),
        "wait_steps": orchestration_result.get("wait_steps"),
        "comparison_version": COMPARISON_VERSION,
        "comparison_type": "deterministic_counterfactual",
        "disclaimer": (
            "Simulated counterfactual comparison using approximate straight-line corridor travel, "
            "rule-based seismic threat evolution, and fictional water/yield/standby assumptions — "
            "not ML, A* pathfinding, or real-world mission prediction."
        ),
        "constraints": orchestration_result.get("constraints"),
        "assumptions": orchestration_result.get("assumptions"),
        "shared_terrain_summary": orchestration_result.get("shared_terrain_summary"),
        "base_camp": orchestration_result.get("base_camp"),
        "recommended_strategy": recommended_strategy,
        "mission_outcome": mission_outcome,
        "recommendation_reason": recommendation_reason,
        "summary": {
            "total_scenarios": len(ranked_scenarios),
            "feasible_count": feasible_count,
            "infeasible_count": len(ranked_scenarios) - feasible_count,
        },
        "scenarios": ranked_scenarios,
    }
