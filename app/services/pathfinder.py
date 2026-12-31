"""Deterministic A* pathfinding and navigation helpers for Arrakis Pulse Survival Mode.

Pure Python (uses built-in `heapq` and `math`) with zero Flask imports so routing,
compass orientation, storm detours, and Trace Back checks can be tested independently.

Coordinate convention:
    - Row-major grid[y][x] where x is column (0..width-1, West -> East)
      and y is row (0..height-1, North -> South).
    - North is the top of the map (dy = -1, bearing 0 deg).
    - East  is right             (dx = +1, bearing 90 deg).
    - South is the bottom        (dy = +1, bearing 180 deg).
    - West  is left              (dx = -1, bearing 270 deg).

Scale assumption:
    - One tile represents 100 metres (TILE_SIZE_METERS = 100).
"""

import heapq
import math

TILE_SIZE_METERS = 100
DEFAULT_WALK_SPEED_KMH = 3.5
DEFAULT_HAZARDOUS_PENALTY = 10.0
DEFAULT_THREAT_COST_DIVISOR = 20.0
DEFAULT_DANGER_THREAT_THRESHOLD = 60.0

NO_ROUTE_ADVICE = "Stay, shelter and signal for help."

# 4-way cardinal movement: (dx, dy, direction_label)
_CARDINAL_MOVES = (
    (0, -1, "N"),
    (1, 0, "E"),
    (0, 1, "S"),
    (-1, 0, "W"),
)

_COMPASS_LABELS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def _validate_coord(coord: tuple[int, int] | dict, width: int, height: int, label: str) -> tuple[int, int]:
    """Extract and validate an integer (x, y) coordinate inside grid bounds."""
    if isinstance(coord, dict):
        x, y = coord.get("x"), coord.get("y")
    elif isinstance(coord, (tuple, list)) and len(coord) == 2:
        x, y = coord[0], coord[1]
    else:
        raise ValueError(f"{label} must be a (x, y) pair or dict with 'x' and 'y'.")

    if isinstance(x, bool) or not isinstance(x, int) or isinstance(y, bool) or not isinstance(y, int):
        raise ValueError(f"{label} coordinates must be integers.")
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError(f"{label} coordinates ({x}, {y}) are outside grid bounds {width}x{height}.")
    return x, y


def _normalize_storm_set(storm_cells) -> set[tuple[int, int]]:
    """Convert storm cell inputs into a set of (x, y) integer tuples."""
    if not storm_cells:
        return set()
    result: set[tuple[int, int]] = set()
    for cell in storm_cells:
        if isinstance(cell, dict):
            result.add((int(cell["x"]), int(cell["y"])))
        else:
            result.add((int(cell[0]), int(cell[1])))
    return result


def manhattan_distance(a: tuple[int, int], b: tuple[int, int]) -> int:
    """Admissible A* heuristic for 4-way movement with minimum step cost >= 1.0."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def compass_direction(
    origin: tuple[int, int] | dict,
    target: tuple[int, int] | dict,
) -> dict:
    """Return cardinal/intercardinal direction and bearing (0=N, 90=E, 180=S, 270=W)."""
    ox, oy = (origin["x"], origin["y"]) if isinstance(origin, dict) else (origin[0], origin[1])
    tx, ty = (target["x"], target["y"]) if isinstance(target, dict) else (target[0], target[1])
    dx = tx - ox
    dy = ty - oy

    if dx == 0 and dy == 0:
        return {"direction": "HERE", "bearing_degrees": 0.0}

    # Screen/grid coordinates have +y pointing South, so North is -dy.
    bearing = (math.degrees(math.atan2(dx, -dy)) + 360.0) % 360.0
    index = int(((bearing + 22.5) % 360.0) // 45.0)
    return {
        "direction": _COMPASS_LABELS[index],
        "bearing_degrees": round(bearing, 1),
    }


def compute_step_cost(
    terrain_cell: dict,
    threat_level: float = 0.0,
    hazardous_penalty: float = DEFAULT_HAZARDOUS_PENALTY,
    threat_cost_divisor: float = DEFAULT_THREAT_COST_DIVISOR,
) -> float:
    """Compute the non-negative movement cost to enter a cell (>= 1.0)."""
    terrain_type = terrain_cell.get("terrain_type", "open_desert")
    if terrain_type == "hazardous":
        base_cost = float(hazardous_penalty)
    else:
        base_cost = max(1.0, float(terrain_cell.get("traversal_cost", 1.0)))

    threat_penalty = max(0.0, float(threat_level)) / float(threat_cost_divisor)
    return base_cost + threat_penalty


def _is_serious_hazard(
    terrain_cell: dict,
    threat_level: float,
    danger_threat_threshold: float,
) -> bool:
    """Return True if a cell is hazardous terrain or in a danger threat zone."""
    return (
        terrain_cell.get("terrain_type") == "hazardous"
        or float(threat_level) >= float(danger_threat_threshold)
    )


def find_shortest_path(
    terrain_grid: list[list[dict]],
    start: tuple[int, int] | dict,
    goal: tuple[int, int] | dict,
    threat_grid: list[list[dict]] | None = None,
    storm_cells=None,
    tile_size_meters: int = TILE_SIZE_METERS,
    walk_speed_kmh: float = DEFAULT_WALK_SPEED_KMH,
    hazardous_penalty: float = DEFAULT_HAZARDOUS_PENALTY,
    threat_cost_divisor: float = DEFAULT_THREAT_COST_DIVISOR,
    danger_threat_threshold: float = DEFAULT_DANGER_THREAT_THRESHOLD,
) -> dict:
    """Find the lowest-cost 4-way path from start to goal using deterministic A*.

    Storm-blocked cells are impassable. Hazardous terrain and elevated threat
    cells incur higher movement cost so A* prefers safe detours when available.
    """
    if not isinstance(terrain_grid, list) or len(terrain_grid) < 1 or len(terrain_grid[0]) < 1:
        raise ValueError("terrain_grid must be a non-empty 2D list.")

    height = len(terrain_grid)
    width = len(terrain_grid[0])
    start_xy = _validate_coord(start, width, height, "start")
    goal_xy = _validate_coord(goal, width, height, "goal")
    blocked = _normalize_storm_set(storm_cells)

    if start_xy in blocked:
        return {
            "reachable": False,
            "reason": "Current location is blocked by the simulated storm.",
            "path": [],
            "steps": 0,
            "distance_meters": 0,
            "total_cost": None,
            "estimated_walk_hours": None,
            "has_serious_hazard": True,
            "hazard_cells": [],
            "next_step": None,
            "direction_to_next": "NONE",
            "bearing_to_next": None,
            "direction_to_goal": compass_direction(start_xy, goal_xy)["direction"],
            "bearing_to_goal": compass_direction(start_xy, goal_xy)["bearing_degrees"],
        }

    if goal_xy in blocked:
        return {
            "reachable": False,
            "reason": "Destination is blocked by the simulated storm.",
            "path": [],
            "steps": 0,
            "distance_meters": 0,
            "total_cost": None,
            "estimated_walk_hours": None,
            "has_serious_hazard": False,
            "hazard_cells": [],
            "next_step": None,
            "direction_to_next": "NONE",
            "bearing_to_next": None,
            "direction_to_goal": compass_direction(start_xy, goal_xy)["direction"],
            "bearing_to_goal": compass_direction(start_xy, goal_xy)["bearing_degrees"],
        }

    def get_threat(x: int, y: int) -> float:
        if threat_grid is None:
            return 0.0
        return float(threat_grid[y][x].get("threat_level", 0.0))

    if start_xy == goal_xy:
        start_hazard = _is_serious_hazard(
            terrain_grid[start_xy[1]][start_xy[0]],
            get_threat(start_xy[0], start_xy[1]),
            danger_threat_threshold,
        )
        return {
            "reachable": True,
            "reason": "Already at destination.",
            "path": [{"x": start_xy[0], "y": start_xy[1]}],
            "steps": 0,
            "distance_meters": 0,
            "total_cost": 0.0,
            "estimated_walk_hours": 0.0,
            "has_serious_hazard": start_hazard,
            "hazard_cells": (
                [{"x": start_xy[0], "y": start_xy[1]}] if start_hazard else []
            ),
            "next_step": None,
            "direction_to_next": "HERE",
            "bearing_to_next": 0.0,
            "direction_to_goal": "HERE",
            "bearing_to_goal": 0.0,
        }

    # Priority queue tuples: (f_score, g_score, y, x) for deterministic tie-breaking.
    open_heap: list[tuple[float, float, int, int]] = [
        (float(manhattan_distance(start_xy, goal_xy)), 0.0, start_xy[1], start_xy[0])
    ]
    g_scores: dict[tuple[int, int], float] = {start_xy: 0.0}
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    closed: set[tuple[int, int]] = set()

    found = False
    while open_heap:
        _, current_g, cy, cx = heapq.heappop(open_heap)
        current = (cx, cy)

        if current in closed:
            continue
        if current == goal_xy:
            found = True
            break
        closed.add(current)

        for dx, dy, _ in _CARDINAL_MOVES:
            nx, ny = cx + dx, cy + dy
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            neighbour = (nx, ny)
            if neighbour in blocked or neighbour in closed:
                continue

            step_cost = compute_step_cost(
                terrain_grid[ny][nx],
                threat_level=get_threat(nx, ny),
                hazardous_penalty=hazardous_penalty,
                threat_cost_divisor=threat_cost_divisor,
            )
            tentative_g = current_g + step_cost

            if tentative_g < g_scores.get(neighbour, math.inf):
                g_scores[neighbour] = tentative_g
                came_from[neighbour] = current
                f_score = tentative_g + manhattan_distance(neighbour, goal_xy)
                heapq.heappush(open_heap, (f_score, tentative_g, ny, nx))

    goal_compass = compass_direction(start_xy, goal_xy)
    if not found:
        return {
            "reachable": False,
            "reason": "No clear path exists around the simulated storm.",
            "path": [],
            "steps": 0,
            "distance_meters": 0,
            "total_cost": None,
            "estimated_walk_hours": None,
            "has_serious_hazard": False,
            "hazard_cells": [],
            "next_step": None,
            "direction_to_next": "NONE",
            "bearing_to_next": None,
            "direction_to_goal": goal_compass["direction"],
            "bearing_to_goal": goal_compass["bearing_degrees"],
        }

    # Reconstruct path from goal back to start.
    reversed_path = [goal_xy]
    cursor = goal_xy
    while cursor != start_xy:
        cursor = came_from[cursor]
        reversed_path.append(cursor)
    reversed_path.reverse()

    steps = len(reversed_path) - 1
    distance_meters = steps * int(tile_size_meters)
    walk_hours = (distance_meters / 1000.0) / float(walk_speed_kmh)

    hazard_cells = [
        {"x": px, "y": py}
        for px, py in reversed_path
        if _is_serious_hazard(
            terrain_grid[py][px],
            get_threat(px, py),
            danger_threat_threshold,
        )
    ]

    next_xy = reversed_path[1]
    next_compass = compass_direction(start_xy, next_xy)

    return {
        "reachable": True,
        "reason": "Route found.",
        "path": [{"x": px, "y": py} for px, py in reversed_path],
        "steps": steps,
        "distance_meters": distance_meters,
        "total_cost": round(g_scores[goal_xy], 2),
        "estimated_walk_hours": round(walk_hours, 2),
        "has_serious_hazard": len(hazard_cells) > 0,
        "hazard_cells": hazard_cells,
        "next_step": {"x": next_xy[0], "y": next_xy[1]},
        "direction_to_next": next_compass["direction"],
        "bearing_to_next": next_compass["bearing_degrees"],
        "direction_to_goal": goal_compass["direction"],
        "bearing_to_goal": goal_compass["bearing_degrees"],
    }


def rank_destinations(
    terrain_grid: list[list[dict]],
    start: tuple[int, int] | dict,
    destinations: list[dict],
    threat_grid: list[list[dict]] | None = None,
    storm_cells=None,
    tile_size_meters: int = TILE_SIZE_METERS,
    walk_speed_kmh: float = DEFAULT_WALK_SPEED_KMH,
    hazardous_penalty: float = DEFAULT_HAZARDOUS_PENALTY,
    threat_cost_divisor: float = DEFAULT_THREAT_COST_DIVISOR,
    danger_threat_threshold: float = DEFAULT_DANGER_THREAT_THRESHOLD,
) -> dict:
    """Evaluate and rank reachable destinations by safest, lowest-cost A* route."""
    evaluated: list[dict] = []
    for dest in destinations:
        route = find_shortest_path(
            terrain_grid=terrain_grid,
            start=start,
            goal=dest,
            threat_grid=threat_grid,
            storm_cells=storm_cells,
            tile_size_meters=tile_size_meters,
            walk_speed_kmh=walk_speed_kmh,
            hazardous_penalty=hazardous_penalty,
            threat_cost_divisor=threat_cost_divisor,
            danger_threat_threshold=danger_threat_threshold,
        )
        evaluated.append(
            {
                "id": dest.get("id", f"{dest['x']},{dest['y']}"),
                "name": dest.get("name", dest.get("id", "Destination")),
                "type": dest.get("type", "help"),
                "x": int(dest["x"]),
                "y": int(dest["y"]),
                "route": route,
            }
        )

    # Sort deterministically: reachable before unreachable, hazard-free before hazardous,
    # then lowest total_cost, fewest steps, and id.
    evaluated.sort(
        key=lambda item: (
            0 if item["route"]["reachable"] else 1,
            0 if not item["route"]["has_serious_hazard"] else 1,
            item["route"]["total_cost"] if item["route"]["total_cost"] is not None else math.inf,
            item["route"]["steps"],
            item["id"],
        )
    )

    ranked = [{"rank": index, **item} for index, item in enumerate(evaluated, start=1)]
    reachable_list = [item for item in ranked if item["route"]["reachable"]]
    best = reachable_list[0] if reachable_list else None

    return {
        "best_destination": best,
        "reachable_count": len(reachable_list),
        "total_count": len(ranked),
        "advice": None if best is not None else NO_ROUTE_ADVICE,
        "destinations": ranked,
    }


def evaluate_traceback(
    trail: list[dict | tuple[int, int]],
    storm_cells=None,
    width: int = 20,
    height: int = 20,
    threat_grid: list[list[dict]] | None = None,
    danger_threat_threshold: float = DEFAULT_DANGER_THREAT_THRESHOLD,
) -> dict:
    """Reverse the recorded movement trail and detect storm-blocked or danger tiles."""
    if not isinstance(trail, list):
        raise ValueError("trail must be a list of coordinate entries.")

    validated: list[dict] = []
    for idx, entry in enumerate(trail):
        x, y = _validate_coord(entry, width, height, f"trail[{idx}]")
        validated.append({"x": x, "y": y})

    reversed_trail = list(reversed(validated))
    blocked_set = _normalize_storm_set(storm_cells)

    blocked_cells: list[dict] = []
    danger_cells: list[dict] = []
    for point in reversed_trail:
        coord = (point["x"], point["y"])
        if coord in blocked_set:
            blocked_cells.append(point)
        if threat_grid is not None:
            threat_val = float(threat_grid[point["y"]][point["x"]].get("threat_level", 0.0))
            if threat_val >= float(danger_threat_threshold):
                danger_cells.append(point)

    is_blocked = len(blocked_cells) > 0
    if not reversed_trail:
        message = "No movement trail recorded yet."
    elif is_blocked:
        noun = "tile" if len(blocked_cells) == 1 else "tiles"
        message = (
            f"Warning: simulated storm now blocks {len(blocked_cells)} {noun} along your "
            f"return trail. Do not retrace blindly — check Nearest Help for a safe detour."
        )
    elif danger_cells:
        noun = "tile" if len(danger_cells) == 1 else "tiles"
        message = (
            f"Return trail is clear of storm blocks, but passes through {len(danger_cells)} "
            f"danger-zone {noun}."
        )
    else:
        message = "Return trail is clear of storm blocks and danger zones."

    return {
        "reversed_trail": reversed_trail,
        "steps": max(0, len(reversed_trail) - 1),
        "distance_meters": max(0, len(reversed_trail) - 1) * TILE_SIZE_METERS,
        "blocked": is_blocked,
        "blocked_cells": blocked_cells,
        "danger_cells": danger_cells,
        "message": message,
    }
