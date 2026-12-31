"""Deterministic Survival Mode environment, water calculator, and storm helpers.

Pure Python + NumPy with zero Flask imports. Never mutates the original terrain_data.

Honesty note:
    Water points, shelters, storm patches, and water-duration figures are
    simplified fictional simulation assumptions — NOT live weather data,
    NOT medical advice, and NOT a real emergency navigation system.
"""

import math
import numpy as np

from app.services.pathfinder import (
    DEFAULT_DANGER_THREAT_THRESHOLD,
    DEFAULT_HAZARDOUS_PENALTY,
    DEFAULT_THREAT_COST_DIVISOR,
    DEFAULT_WALK_SPEED_KMH,
    TILE_SIZE_METERS,
    compass_direction,
    rank_destinations,
)

SURVIVAL_VERSION = "1.0.0"

# Simplified guide water assumptions.
RESTING_RATE_LPH = 0.5
WALKING_RATE_LPH = 1.0
HEAT_THRESHOLD_C = 40.0
HEAT_MULTIPLIER = 1.25

# Exact guide water duration thresholds.
SAFE_HOURS_MIN = 6.0
CAUTION_HOURS_MIN = 3.0

# Reasonable documented temperature bounds (Celsius).
MIN_TEMP_C = -10.0
MAX_TEMP_C = 65.0

WATER_POINT_COUNT = 2
SHELTER_COUNT = 2

WATER_DISCLAIMER = (
    "Simplified simulation assumptions, NOT medical advice. "
    "Seek shade and rest during peak heat, and never restrict necessary hydration."
)


def _is_finite_number(value) -> bool:
    """Return True if value is a finite int/float (excluding bool)."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def generate_survival_locations(
    terrain_data: dict,
    water_count: int = WATER_POINT_COUNT,
    shelter_count: int = SHELTER_COUNT,
) -> dict:
    """Generate deterministic water points and shelters without modifying terrain_data.

    All generated locations are:
      - inside the grid
      - distinct from each other and from base_camp
      - placed on non-hazardous terrain
    """
    if not isinstance(terrain_data, dict) or not isinstance(terrain_data.get("grid"), list):
        raise ValueError("terrain_data must be a dict containing a 2D 'grid' list.")

    grid = terrain_data["grid"]
    height = len(grid)
    width = len(grid[0])
    seed = int(terrain_data.get("seed", 0))
    base_camp = terrain_data["base_camp"]
    base_xy = (int(base_camp["x"]), int(base_camp["y"]))

    # Offset seed deterministically so survival placement never collides with terrain RNG.
    rng = np.random.default_rng(seed + 10_000)

    candidates = [
        (x, y)
        for y in range(height)
        for x in range(width)
        if grid[y][x].get("terrain_type") != "hazardous" and (x, y) != base_xy
    ]

    total_needed = water_count + shelter_count
    if len(candidates) < total_needed:
        raise ValueError(
            f"Need {total_needed} non-hazardous cells for water/shelters, "
            f"but only {len(candidates)} exist."
        )

    used: set[tuple[int, int]] = {base_xy}
    picked: list[tuple[int, int]] = []

    # Try spaced placement first; deterministically relax distance if map is tight.
    for min_dist in (5.0, 3.0, 2.0, 1.0):
        shuffled = list(candidates)
        rng.shuffle(shuffled)
        for x, y in shuffled:
            if len(picked) >= total_needed:
                break
            if (x, y) in used:
                continue
            if any(math.hypot(x - ux, y - uy) < min_dist for ux, uy in used):
                continue
            picked.append((x, y))
            used.add((x, y))
        if len(picked) >= total_needed:
            break

    water_points = [
        {
            "id": f"WATER-{idx}",
            "name": f"Simulated Water Cache {idx}",
            "type": "water",
            "x": x,
            "y": y,
        }
        for idx, (x, y) in enumerate(picked[:water_count], start=1)
    ]
    shelters = [
        {
            "id": f"SHELTER-{idx}",
            "name": f"Simulated Rock Shelter {idx}",
            "type": "shelter",
            "x": x,
            "y": y,
        }
        for idx, (x, y) in enumerate(picked[water_count:total_needed], start=1)
    ]

    return {
        "water_points": water_points,
        "shelters": shelters,
    }


def generate_storm_cells(
    terrain_data: dict,
    step: int = 0,
    active: bool = False,
    route_path: list[dict] | None = None,
    protected_coords=None,
) -> list[dict]:
    """Generate a deterministic simulated storm patch for the given seed and step.

    When `active=False`, returns an empty list.
    When `active=True` and a `route_path` is provided with at least 3 cells, places
    a compact perpendicular storm barrier near the midpoint of the route (never
    covering protected crew/destination tiles) so A* performs a genuine detour.
    Otherwise places a deterministic interior patch seeded by (seed, step).
    """
    if not active:
        return []

    grid = terrain_data["grid"]
    height = len(grid)
    width = len(grid[0])
    seed = int(terrain_data.get("seed", 0))

    protected: set[tuple[int, int]] = set()
    if protected_coords:
        for item in protected_coords:
            if isinstance(item, dict):
                protected.add((int(item["x"]), int(item["y"])))
            else:
                protected.add((int(item[0]), int(item[1])))

    storm_coords: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()

    def add_if_valid(x: int, y: int) -> None:
        if 0 <= x < width and 0 <= y < height and (x, y) not in protected and (x, y) not in seen:
            seen.add((x, y))
            storm_coords.append((x, y))

    if route_path and len(route_path) >= 3:
        mid_idx = len(route_path) // 2
        mid = route_path[mid_idx]
        prev_pt = route_path[mid_idx - 1]
        dx = int(mid["x"]) - int(prev_pt["x"])
        dy = int(mid["y"]) - int(prev_pt["y"])
        # Build a perpendicular wall of length 5 centered on the route midpoint.
        if abs(dx) >= abs(dy):
            for offset in (-2, -1, 0, 1, 2):
                add_if_valid(int(mid["x"]), int(mid["y"]) + offset)
        else:
            for offset in (-2, -1, 0, 1, 2):
                add_if_valid(int(mid["x"]) + offset, int(mid["y"]))
    else:
        rng = np.random.default_rng(seed + 20_000 + int(step) * 31)
        cx = int(rng.integers(max(1, width // 4), max(2, (3 * width) // 4)))
        cy = int(rng.integers(max(1, height // 4), max(2, (3 * height) // 4)))
        for oy in (-1, 0, 1):
            for ox in (-1, 0, 1):
                if abs(ox) + abs(oy) <= 2:
                    add_if_valid(cx + ox, cy + oy)

    # Sort deterministically for stable API responses and tests.
    storm_coords.sort(key=lambda pair: (pair[1], pair[0]))
    return [{"x": x, "y": y} for x, y in storm_coords]


def classify_water_status(hours_remaining: float) -> str:
    """Classify remaining water duration using the exact guide thresholds.

    - Safe:    >= 6.0 hours
    - Caution: >= 3.0 and < 6.0 hours
    - Danger:  < 3.0 hours
    """
    if hours_remaining >= SAFE_HOURS_MIN:
        return "safe"
    if hours_remaining >= CAUTION_HOURS_MIN:
        return "caution"
    return "danger"


def calculate_water_survival(
    water_litres: float,
    people: int,
    activity: str = "resting",
    temperature_c: float = 35.0,
    resting_rate_lph: float = RESTING_RATE_LPH,
    walking_rate_lph: float = WALKING_RATE_LPH,
    heat_threshold_c: float = HEAT_THRESHOLD_C,
    heat_multiplier: float = HEAT_MULTIPLIER,
) -> dict:
    """Calculate simplified water consumption and hours remaining.

    Formula:
        hourly_per_person = base_rate * (1.25 if temperature_c >= 40 else 1.0)
        total_hourly      = people * hourly_per_person
        hours_remaining   = water_litres / total_hourly
    """
    if not _is_finite_number(water_litres) or float(water_litres) <= 0.0:
        raise ValueError("water_litres must be a finite number greater than 0.")
    if isinstance(people, bool) or not isinstance(people, int) or people < 1:
        raise ValueError("people must be a positive integer of at least 1.")
    if activity not in ("resting", "walking"):
        raise ValueError("activity must be either 'resting' or 'walking'.")
    if not _is_finite_number(temperature_c) or not (
        MIN_TEMP_C <= float(temperature_c) <= MAX_TEMP_C
    ):
        raise ValueError(
            f"temperature_c must be a finite number between {MIN_TEMP_C} and {MAX_TEMP_C}."
        )

    water = float(water_litres)
    temp = float(temperature_c)
    base_rate = float(resting_rate_lph) if activity == "resting" else float(walking_rate_lph)
    heat_adjusted = temp >= float(heat_threshold_c)
    multiplier = float(heat_multiplier) if heat_adjusted else 1.0

    hourly_per_person = base_rate * multiplier
    total_hourly = people * hourly_per_person
    hours_remaining = water / total_hourly
    status = classify_water_status(hours_remaining)

    # Generate hourly time-series points for the pure SVG/CSS consumption chart.
    max_chart_hour = max(1, min(48, math.ceil(hours_remaining)))
    series: list[dict] = []
    for hour in range(0, max_chart_hour + 1):
        remaining = max(0.0, water - total_hourly * hour)
        series.append({"hour": hour, "water_litres": round(remaining, 2)})

    return {
        "water_litres": round(water, 2),
        "people": people,
        "activity": activity,
        "temperature_c": round(temp, 1),
        "base_rate_lph": round(base_rate, 3),
        "heat_adjusted": heat_adjusted,
        "heat_multiplier": multiplier,
        "hourly_rate_per_person": round(hourly_per_person, 3),
        "total_hourly_consumption": round(total_hourly, 3),
        "estimated_hours_remaining": round(hours_remaining, 2),
        "status": status,
        "thresholds": {
            "safe_min_hours": SAFE_HOURS_MIN,
            "caution_min_hours": CAUTION_HOURS_MIN,
        },
        "series": series,
        "disclaimer": WATER_DISCLAIMER,
    }


def estimate_route_water_litres(
    walk_hours: float | None,
    people: int,
    temperature_c: float,
    walking_rate_lph: float = WALKING_RATE_LPH,
    heat_threshold_c: float = HEAT_THRESHOLD_C,
    heat_multiplier: float = HEAT_MULTIPLIER,
) -> float | None:
    """Estimate total walking water required for a route using guide rates."""
    if walk_hours is None:
        return None
    if isinstance(people, bool) or not isinstance(people, int) or people < 1:
        raise ValueError("people must be a positive integer of at least 1.")
    if not _is_finite_number(temperature_c) or not (
        MIN_TEMP_C <= float(temperature_c) <= MAX_TEMP_C
    ):
        raise ValueError(
            f"temperature_c must be a finite number between {MIN_TEMP_C} and {MAX_TEMP_C}."
        )
    multiplier = float(heat_multiplier) if float(temperature_c) >= float(heat_threshold_c) else 1.0
    return round(float(walk_hours) * people * float(walking_rate_lph) * multiplier, 2)


def evaluate_nearest_help(
    terrain_data: dict,
    crew_pos: dict,
    people: int,
    temperature_c: float,
    threat_grid: list[list[dict]] | None = None,
    storm_cells=None,
    tile_size_meters: int = TILE_SIZE_METERS,
    walk_speed_kmh: float = DEFAULT_WALK_SPEED_KMH,
    hazardous_penalty: float = DEFAULT_HAZARDOUS_PENALTY,
    threat_cost_divisor: float = DEFAULT_THREAT_COST_DIVISOR,
    danger_threat_threshold: float = DEFAULT_DANGER_THREAT_THRESHOLD,
) -> dict:
    """Rank water points, shelters, and base camp by safest reachable A* route."""
    locations = generate_survival_locations(terrain_data)
    base_camp = terrain_data["base_camp"]
    base_dest = {
        "id": "BASE-CAMP",
        "name": base_camp.get("name", "Base Camp Alpha"),
        "type": "base_camp",
        "x": int(base_camp["x"]),
        "y": int(base_camp["y"]),
    }

    all_destinations = locations["water_points"] + locations["shelters"] + [base_dest]
    ranked = rank_destinations(
        terrain_grid=terrain_data["grid"],
        start=crew_pos,
        destinations=all_destinations,
        threat_grid=threat_grid,
        storm_cells=storm_cells,
        tile_size_meters=tile_size_meters,
        walk_speed_kmh=walk_speed_kmh,
        hazardous_penalty=hazardous_penalty,
        threat_cost_divisor=threat_cost_divisor,
        danger_threat_threshold=danger_threat_threshold,
    )

    for dest in ranked["destinations"]:
        route = dest["route"]
        route["estimated_water_litres"] = estimate_route_water_litres(
            walk_hours=route["estimated_walk_hours"],
            people=people,
            temperature_c=temperature_c,
        )

    base_dx = base_dest["x"] - int(crew_pos["x"])
    base_dy = base_dest["y"] - int(crew_pos["y"])
    base_straight_meters = round(math.hypot(base_dx, base_dy) * int(tile_size_meters))
    base_compass = compass_direction(crew_pos, base_dest)

    return {
        "locations": locations,
        "base_camp_info": {
            "x": base_dest["x"],
            "y": base_dest["y"],
            "name": base_dest["name"],
            "straight_distance_meters": base_straight_meters,
            "direction": base_compass["direction"],
            "bearing_degrees": base_compass["bearing_degrees"],
        },
        **ranked,
    }
