"""Explainable, conservative Stay or Move decision engine for Survival Mode.

Pure Python with zero Flask imports. Follows the guide's safety-first rules:
  - Default recommendation is ALWAYS STAY.
  - MOVE is permitted ONLY when ALL required conditions pass AND neither
    `vehicle_nearby` nor `route_known` reinforces staying.
  - Never recommends movement when emergency symptoms (confusion/fainting)
    or serious hazards exist.
"""

DEFAULT_MOVE_WATER_MULTIPLIER = 1.5
HEAT_THRESHOLD_C = 40.0

EMERGENCY_ADVICE = (
    "Stay in a safe, shaded place immediately and seek emergency help. "
    "This prototype cannot contact emergency services."
)


def evaluate_stay_or_move(
    vehicle_nearby: bool = False,
    route_known: bool = False,
    emergency_symptoms: bool = False,
    water_litres: float = 0.0,
    best_route: dict | None = None,
    current_cell_hazard: bool = False,
    temperature_c: float = 35.0,
    move_water_multiplier: float = DEFAULT_MOVE_WATER_MULTIPLIER,
) -> dict:
    """Return a transparent STAY or MOVE recommendation with passed/failed conditions."""
    passed: list[str] = []
    failed: list[str] = []

    # Check 1: Emergency symptoms (absolute safety override).
    if emergency_symptoms:
        failed.append("Emergency symptoms reported (confusion or fainting).")
    else:
        passed.append("No emergency symptoms reported.")

    # Check 2: Serious hazard at current tile.
    if current_cell_hazard:
        failed.append("Serious hazard present at the current location.")
    else:
        passed.append("Current location has no serious terrain or threat hazard.")

    # Check 3: Reachable route exists.
    route_reachable = bool(best_route and best_route.get("reachable"))
    distance_meters = best_route.get("distance_meters") if route_reachable else None
    required_water = best_route.get("estimated_water_litres") if route_reachable else None

    if route_reachable:
        passed.append(f"Reachable destination route found ({distance_meters} m).")
    else:
        failed.append("No reachable safe destination route exists.")

    # Check 4: Route free of serious hazards.
    route_safe = route_reachable and not bool(best_route.get("has_serious_hazard"))
    if route_reachable:
        if route_safe:
            passed.append("Proposed route contains no serious terrain or threat hazards.")
        else:
            failed.append("Proposed route passes through a serious hazard.")
    else:
        failed.append("Route safety cannot be confirmed because no route is reachable.")

    # Check 5: Available water >= 1.5x estimated route water.
    water_needed_threshold = (
        round(float(required_water) * float(move_water_multiplier), 2)
        if required_water is not None
        else None
    )
    has_water_margin = (
        required_water is not None
        and float(water_litres) >= float(required_water) * float(move_water_multiplier)
    )
    if required_water is None:
        failed.append("Required route water could not be calculated without a reachable route.")
    elif has_water_margin:
        passed.append(
            f"Available water ({water_litres:.2f} L) meets the {move_water_multiplier:.1f}x "
            f"safety margin ({water_needed_threshold:.2f} L required for {required_water:.2f} L trip)."
        )
    else:
        failed.append(
            f"Available water ({water_litres:.2f} L) is below the {move_water_multiplier:.1f}x "
            f"safety margin ({water_needed_threshold:.2f} L required for {required_water:.2f} L trip)."
        )

    # Conservative STAY enhancers from guide (vehicle nearby / route known).
    stay_reinforcers: list[str] = []
    if vehicle_nearby:
        stay_reinforcers.append("A vehicle is nearby, which provides shelter and improves rescue visibility.")
    if route_known:
        stay_reinforcers.append("Someone knows the crew's planned route, making staying put safer for rescue.")

    all_required_pass = (
        not emergency_symptoms
        and not current_cell_hazard
        and route_reachable
        and route_safe
        and has_water_margin
    )

    if emergency_symptoms:
        decision = "STAY"
        primary_reason = (
            "Emergency symptoms (confusion or fainting) reported — never move on foot. "
            f"{EMERGENCY_ADVICE}"
        )
        timing_advice = None
    elif not all_required_pass:
        decision = "STAY"
        # Pick the most critical failed reason first.
        if current_cell_hazard:
            primary_reason = "Serious hazard at the current location — shelter carefully and wait for safe conditions."
        elif not route_reachable:
            primary_reason = "No safe reachable route is available. Stay, shelter and signal for help."
        elif not route_safe:
            primary_reason = "The route passes through a serious hazard; staying put is safer."
        else:
            primary_reason = (
                f"Insufficient water margin for the journey "
                f"({water_litres:.2f} L available vs. {water_needed_threshold:.2f} L recommended)."
            )
        timing_advice = None
    elif stay_reinforcers:
        decision = "STAY"
        primary_reason = stay_reinforcers[0]
        timing_advice = None
    else:
        decision = "MOVE"
        if float(temperature_c) >= HEAT_THRESHOLD_C:
            timing_advice = (
                "Travel only during cooler hours (dawn, dusk, or night) and rest in shade during peak heat."
            )
        else:
            timing_advice = (
                "Prefer cooler hours (dawn, dusk, or night) to reduce water loss during travel."
            )
        primary_reason = (
            "All safety and water-margin checks passed, with no vehicle or known rescue route nearby."
        )

    return {
        "decision": decision,
        "primary_reason": primary_reason,
        "passed_conditions": passed,
        "failed_conditions": failed,
        "stay_reinforcers": stay_reinforcers,
        "timing_advice": timing_advice,
        "route_distance_meters": distance_meters,
        "estimated_water_litres": required_water,
        "required_water_with_margin_litres": water_needed_threshold,
        "safety_note": (
            "Prototype decision aid based on simplified rules — not a real emergency navigation system "
            "or medical advice."
        ),
    }
