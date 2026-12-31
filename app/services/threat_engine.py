"""Deterministic rule-based seismic threat simulation engine for Arrakis Pulse.

This module is pure Python + NumPy with zero Flask imports so threat modelling,
propagation, decay, and forecasting can be tested independently of the web layer.

Honesty note:
    This is a fictional cellular simulation model based on simple diffusion and
    decay rules. It is NOT machine learning and NOT real-world sandworm prediction.

Explainability contract:
    - At step 0: `source_contribution` is the initial disturbance generated from
      baseline `seismic_activity > disturbance_threshold`. `retained_threat` and
      `neighbour_inflow` are 0.0.
    - At step >= 1: `source_contribution` is strictly any NEW disturbance injected
      during that single step (0.0 by default in Milestone 4). Decayed threat from
      earlier steps is attributed accurately to `retained_threat` and
      `neighbour_inflow`, never mislabeled as a new seismic disturbance.
"""

import math
import numpy as np

ENGINE_VERSION = "1.0.0"

# Fictional vibration conductivity factors controlling how strongly threat spreads
# into each terrain type (lower = firmer dampening, higher = stronger amplification).
TERRAIN_CONDUCTIVITY: dict[str, float] = {
    "open_desert": 0.85,
    "dunes": 1.05,
    "rocky": 0.40,
    "hazardous": 1.25,
}

# Documented zone thresholds on the 0.0..100.0 threat scale.
SAFE_MAX = 25.0
CAUTION_MAX = 60.0
DANGER_MAX = 100.0

MAX_SIM_STEP = 50
MAX_FORECAST_STEPS = 20
CALM_EPSILON = 0.05

# Default simulation parameters (match Config defaults).
DEFAULT_DECAY_RATE = 0.18
DEFAULT_PROPAGATION_RATE = 0.40
DEFAULT_DISTURBANCE_THRESHOLD = 0.62
DEFAULT_INITIAL_STRENGTH = 95.0
DEFAULT_FORECAST_STEPS = 5

# 4-way cardinal neighbours (Von Neumann neighbourhood): up, down, left, right.
_NEIGHBOUR_OFFSETS = ((0, -1), (0, 1), (-1, 0), (1, 0))


def _is_valid_number(value) -> bool:
    """Return True if value is a finite int/float (excluding bool)."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _validate_terrain_grid(terrain_data: dict) -> tuple[list[list[dict]], int, int]:
    """Validate that terrain_data contains a non-empty rectangular 2D list of dicts."""
    if not isinstance(terrain_data, dict) or not isinstance(terrain_data.get("grid"), list):
        raise ValueError("terrain_data must be a dict containing a 2D 'grid' list.")

    grid = terrain_data["grid"]
    height = len(grid)
    if height < 1 or not isinstance(grid[0], list) or len(grid[0]) < 1:
        raise ValueError("terrain_data['grid'] must be a non-empty 2D list.")

    width = len(grid[0])
    for y, row in enumerate(grid):
        if not isinstance(row, list) or len(row) != width:
            raise ValueError("terrain_data['grid'] must be rectangular.")
        for x, cell in enumerate(row):
            if not isinstance(cell, dict):
                raise ValueError(f"terrain_data['grid'][{y}][{x}] must be a dict.")

    return grid, width, height


def _validate_seismic_activity(cell: dict, x: int, y: int) -> float:
    """Validate that a cell has a finite, non-boolean seismic_activity in [0.0, 1.0]."""
    if "seismic_activity" not in cell:
        raise ValueError(f"Missing 'seismic_activity' at ({x}, {y}).")
    raw = cell["seismic_activity"]
    if not _is_valid_number(raw):
        raise ValueError(f"seismic_activity at ({x}, {y}) must be a finite number (not bool).")
    seismic = float(raw)
    if not (0.0 <= seismic <= 1.0):
        raise ValueError(f"seismic_activity at ({x}, {y}) must be between 0.0 and 1.0.")
    return seismic


def _validate_rates(decay_rate: float, propagation_rate: float) -> tuple[float, float]:
    """Validate decay_rate and propagation_rate (rejecting bool, NaN, Inf, out-of-range)."""
    if not _is_valid_number(decay_rate) or not (0.0 <= float(decay_rate) <= 0.9):
        raise ValueError("decay_rate must be a finite number between 0.0 and 0.9.")
    if not _is_valid_number(propagation_rate) or not (0.0 <= float(propagation_rate) <= 1.0):
        raise ValueError("propagation_rate must be a finite number between 0.0 and 1.0.")
    return float(decay_rate), float(propagation_rate)


def _validate_threshold_and_strength(
    disturbance_threshold: float,
    initial_strength: float,
) -> tuple[float, float]:
    """Validate disturbance_threshold (< 1.0 to prevent division by zero) and strength."""
    if not _is_valid_number(disturbance_threshold) or not (
        0.1 <= float(disturbance_threshold) <= 0.95
    ):
        raise ValueError("disturbance_threshold must be a finite number between 0.1 and 0.95.")
    if float(disturbance_threshold) >= 1.0:
        raise ValueError("disturbance_threshold must be strictly less than 1.0.")
    if not _is_valid_number(initial_strength) or not (1.0 <= float(initial_strength) <= 100.0):
        raise ValueError("initial_strength must be a finite number between 1.0 and 100.0.")
    return float(disturbance_threshold), float(initial_strength)


def _validate_numeric_grid(grid, name: str) -> np.ndarray:
    """Validate a 2D numeric grid (rejecting bool dtype, wrong rank, NaN/Inf, negatives)."""
    raw = np.asarray(grid)
    if raw.dtype == np.bool_ or not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"{name} must contain numeric (non-boolean) values.")
    if raw.ndim != 2 or raw.shape[0] < 1 or raw.shape[1] < 1:
        raise ValueError(f"{name} must be a non-empty 2D array.")
    arr = raw.astype(np.float64, copy=False)
    if np.any(~np.isfinite(arr)) or np.any(arr < 0.0):
        raise ValueError(f"{name} values must be finite and non-negative.")
    return arr


def _validate_inputs(
    terrain_data: dict,
    step: int,
    forecast_steps: int,
    decay_rate: float,
    propagation_rate: float,
    disturbance_threshold: float,
    initial_strength: float,
) -> tuple[int, int]:
    """Validate terrain structure and simulation parameters; return (width, height)."""
    _, width, height = _validate_terrain_grid(terrain_data)

    if isinstance(step, bool) or not isinstance(step, int) or not (0 <= step <= MAX_SIM_STEP):
        raise ValueError(f"step must be an integer between 0 and {MAX_SIM_STEP}.")
    if (
        isinstance(forecast_steps, bool)
        or not isinstance(forecast_steps, int)
        or not (1 <= forecast_steps <= MAX_FORECAST_STEPS)
    ):
        raise ValueError(f"forecast_steps must be an integer between 1 and {MAX_FORECAST_STEPS}.")

    _validate_rates(decay_rate, propagation_rate)
    _validate_threshold_and_strength(disturbance_threshold, initial_strength)

    return width, height


def _build_conductivity_grid(terrain_grid: list[list[dict]]) -> np.ndarray:
    """Create a 2D float64 array of terrain vibration conductivity factors."""
    height = len(terrain_grid)
    width = len(terrain_grid[0])
    conductivity = np.zeros((height, width), dtype=np.float64)

    for y in range(height):
        for x in range(width):
            terrain_type = terrain_grid[y][x].get("terrain_type")
            if terrain_type not in TERRAIN_CONDUCTIVITY:
                raise ValueError(f"Unsupported terrain_type '{terrain_type}' at ({x}, {y}).")
            conductivity[y, x] = TERRAIN_CONDUCTIVITY[terrain_type]

    return conductivity


def classify_zone(threat_level: float) -> str:
    """Classify a threat score (0..100) into safe, caution, or danger."""
    if threat_level < SAFE_MAX:
        return "safe"
    if threat_level < CAUTION_MAX:
        return "caution"
    return "danger"


def compute_initial_disturbances(
    terrain_data: dict,
    disturbance_threshold: float = DEFAULT_DISTURBANCE_THRESHOLD,
    initial_strength: float = DEFAULT_INITIAL_STRENGTH,
) -> tuple[np.ndarray, list[dict]]:
    """Generate the deterministic step-0 threat field from baseline seismic activity.

    Any cell with seismic_activity > disturbance_threshold triggers an initial
    disturbance scaled linearly from 0 up to initial_strength:
        T_0 = initial_strength * (seismic - threshold) / (1.0 - threshold)
    """
    terrain_grid, width, height = _validate_terrain_grid(terrain_data)
    threshold, strength = _validate_threshold_and_strength(
        disturbance_threshold, initial_strength
    )

    initial_threat = np.zeros((height, width), dtype=np.float64)
    sources: list[dict] = []

    span = 1.0 - threshold
    for y in range(height):
        for x in range(width):
            cell = terrain_grid[y][x]
            seismic = _validate_seismic_activity(cell, x, y)
            if seismic > threshold:
                excess_ratio = min(1.0, (seismic - threshold) / span)
                threat = float(np.clip(strength * excess_ratio, 0.0, DANGER_MAX))
                initial_threat[y, x] = threat
                sources.append(
                    {
                        "x": x,
                        "y": y,
                        "terrain_type": cell["terrain_type"],
                        "seismic_activity": round(seismic, 2),
                        "initial_threat": round(threat, 2),
                    }
                )

    # Sort strongest sources first with deterministic (y, x) tie-breaking.
    sources.sort(key=lambda item: (-item["initial_threat"], item["y"], item["x"]))
    return initial_threat, sources


def step_threat(
    threat_grid: np.ndarray,
    conductivity_grid: np.ndarray,
    decay_rate: float = DEFAULT_DECAY_RATE,
    propagation_rate: float = DEFAULT_PROPAGATION_RATE,
    external_disturbance: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Advance the threat grid by one synchronous simulation tick (t -> t + 1).

    Blended diffusion + decay formula per cell:
        retained(x, y)  = (1 - d) * (1 - p) * T_t(x, y)
        inflow(x, y)    = (1 - d) * p * c(x, y) * mean(T_t(valid_neighbours))
        source(x, y)    = external_disturbance(x, y)  [0.0 when None]
        T_{t+1}(x, y)   = clip(retained + inflow + source, 0.0, 100.0)

    Returns full-precision float64 arrays:
        (next_threat, retained_part, inflow_part, source_part)
    """
    decay, prop = _validate_rates(decay_rate, propagation_rate)
    current = _validate_numeric_grid(threat_grid, "threat_grid")
    conductivity = _validate_numeric_grid(conductivity_grid, "conductivity_grid")

    if current.shape != conductivity.shape:
        raise ValueError("threat_grid and conductivity_grid must have identical shapes.")

    height, width = current.shape
    if external_disturbance is None:
        source_part = np.zeros((height, width), dtype=np.float64)
    else:
        source_part = _validate_numeric_grid(external_disturbance, "external_disturbance")
        if source_part.shape != current.shape:
            raise ValueError("external_disturbance must match threat_grid shape.")

    retention_factor = 1.0 - decay

    retained_part = retention_factor * (1.0 - prop) * current
    inflow_part = np.zeros((height, width), dtype=np.float64)

    # Read strictly from `current` snapshot so all cells update simultaneously.
    for y in range(height):
        for x in range(width):
            neighbour_total = 0.0
            neighbour_count = 0
            for dx, dy in _NEIGHBOUR_OFFSETS:
                nx = x + dx
                ny = y + dy
                if 0 <= nx < width and 0 <= ny < height:
                    neighbour_total += current[ny, nx]
                    neighbour_count += 1

            neighbour_mean = neighbour_total / neighbour_count if neighbour_count > 0 else 0.0
            inflow_part[y, x] = retention_factor * prop * conductivity[y, x] * neighbour_mean

    next_threat = np.clip(retained_part + inflow_part + source_part, 0.0, DANGER_MAX)
    return next_threat, retained_part, inflow_part, source_part


def _describe_conductivity(conductivity: float) -> str:
    """Convert numeric terrain conductivity into a readable phrase."""
    if conductivity > 1.0:
        return "amplified"
    if conductivity >= 0.7:
        return "moderately dampened"
    return "strongly dampened"


def _build_cell_explanation(
    step: int,
    terrain_type: str,
    seismic_activity: float,
    disturbance_threshold: float,
    conductivity: float,
    threat_level: float,
    retained_threat: float,
    neighbour_inflow: float,
    source_contribution: float,
    initial_source_threat: float,
) -> dict:
    """Build an accurate, plain-English explanation for one cell's threat score."""
    is_origin_source = initial_source_threat > 0.0
    terrain_effect = _describe_conductivity(conductivity)

    raw_total = retained_threat + neighbour_inflow + source_contribution
    clipped_amount = max(0.0, raw_total - threat_level) if raw_total > threat_level + 1e-9 else 0.0

    if step == 0 and source_contribution > 0.0:
        # Never label a positive step-0 origin source as "calm" even if below CALM_EPSILON.
        dominant_factor = "seismic_source"
        if source_contribution < CALM_EPSILON:
            summary = (
                f"Minor initial seismic disturbance ({seismic_activity:.2f} > threshold "
                f"{disturbance_threshold:.2f}) on {terrain_type} terrain "
                f"(below calm threshold {CALM_EPSILON:.2f})."
            )
        else:
            summary = (
                f"Initial seismic disturbance ({seismic_activity:.2f} > threshold "
                f"{disturbance_threshold:.2f}) on {terrain_type} terrain."
            )
    elif threat_level < CALM_EPSILON:
        dominant_factor = "calm"
        if is_origin_source:
            summary = (
                f"Residual vibration from the earlier step-0 disturbance here "
                f"({initial_source_threat:.2f}) has decayed to a negligible level."
            )
        else:
            summary = "No significant seismic disturbance or nearby threat."
    elif source_contribution > 0.0 and source_contribution >= max(retained_threat, neighbour_inflow):
        dominant_factor = "external_disturbance"
        summary = (
            f"New disturbance injected on this step ({source_contribution:.1f}), "
            f"combined with retained threat and neighbouring spread on {terrain_type} terrain."
        )
    elif neighbour_inflow > retained_threat:
        dominant_factor = "neighbour_propagation"
        origin_note = (
            f" (original step-0 disturbance here: {initial_source_threat:.1f})"
            if is_origin_source
            else ""
        )
        summary = (
            f"Driven mainly by threat spreading from neighbouring cells{origin_note}; "
            f"{terrain_effect} by {terrain_type} terrain ({conductivity:.2f}x)."
        )
    else:
        dominant_factor = "retained_decay"
        origin_note = (
            f" from the earlier step-0 disturbance here ({initial_source_threat:.1f})"
            if is_origin_source
            else ""
        )
        summary = (
            f"Primarily decaying residual threat carried over from the previous step"
            f"{origin_note}; {terrain_effect} by {terrain_type} terrain ({conductivity:.2f}x)."
        )

    if clipped_amount > 0.0:
        summary += (
            f" Capped at {DANGER_MAX:.1f} (unclipped total {raw_total:.2f}, "
            f"clipped by {clipped_amount:.2f})."
        )

    return {
        "dominant_factor": dominant_factor,
        "retained_threat": round(float(retained_threat), 2),
        "neighbour_inflow": round(float(neighbour_inflow), 2),
        "source_contribution": round(float(source_contribution), 2),
        "raw_total": round(float(raw_total), 2),
        "clipped_amount": round(float(clipped_amount), 2),
        "is_origin_source": is_origin_source,
        "initial_source_threat": round(float(initial_source_threat), 2),
        "terrain_conductivity": round(float(conductivity), 2),
        "summary": summary,
    }


def _summarize_step(threat_grid: np.ndarray, step: int, is_forecast: bool) -> dict:
    """Compute compact summary statistics for one simulation step.

    Peak detection uses full-precision unrounded values so a small positive
    threat (e.g. 0.004) still reports a peak_cell instead of None.
    """
    height, width = threat_grid.shape
    zone_summary = {"safe": 0, "caution": 0, "danger": 0}
    raw_peak = 0.0
    peak_coord: tuple[int, int] | None = None

    for y in range(height):
        for x in range(width):
            raw_value = float(threat_grid[y, x])
            zone_summary[classify_zone(round(raw_value, 2))] += 1
            # Strictly greater keeps tie-breaking deterministic by (y, x).
            if raw_value > raw_peak:
                raw_peak = raw_value
                peak_coord = (x, y)

    rounded_peak = round(raw_peak, 2)
    peak_cell = (
        {"x": peak_coord[0], "y": peak_coord[1], "threat_level": rounded_peak}
        if peak_coord is not None
        else None
    )

    return {
        "step": step,
        "is_forecast": is_forecast,
        "peak_threat": rounded_peak,
        "mean_threat": round(float(np.mean(threat_grid)), 2),
        "peak_cell": peak_cell,
        "zone_summary": zone_summary,
    }


def simulate_threats(
    terrain_data: dict,
    step: int = 0,
    forecast_steps: int = DEFAULT_FORECAST_STEPS,
    decay_rate: float = DEFAULT_DECAY_RATE,
    propagation_rate: float = DEFAULT_PROPAGATION_RATE,
    disturbance_threshold: float = DEFAULT_DISTURBANCE_THRESHOLD,
    initial_strength: float = DEFAULT_INITIAL_STRENGTH,
) -> dict:
    """Run deterministic seismic threat simulation and return current + forecast data.

    Detailed per-cell explanations are included only on `current`. Forecast entries
    stay compact with numeric `threat_grid` arrays and summary statistics.
    """
    width, height = _validate_inputs(
        terrain_data=terrain_data,
        step=step,
        forecast_steps=forecast_steps,
        decay_rate=decay_rate,
        propagation_rate=propagation_rate,
        disturbance_threshold=disturbance_threshold,
        initial_strength=initial_strength,
    )

    terrain_grid = terrain_data["grid"]
    conductivity_grid = _build_conductivity_grid(terrain_grid)

    # Step 0 initial state.
    initial_grid, disturbance_sources = compute_initial_disturbances(
        terrain_data=terrain_data,
        disturbance_threshold=disturbance_threshold,
        initial_strength=initial_strength,
    )

    current_grid = initial_grid.copy()
    retained_grid = np.zeros((height, width), dtype=np.float64)
    inflow_grid = np.zeros((height, width), dtype=np.float64)
    # At step 0, source_contribution is the initial disturbance generated from terrain.
    source_grid = initial_grid.copy()

    # Evolve full-precision state from step 0 up to the requested `step`.
    for _ in range(step):
        current_grid, retained_grid, inflow_grid, source_grid = step_threat(
            threat_grid=current_grid,
            conductivity_grid=conductivity_grid,
            decay_rate=decay_rate,
            propagation_rate=propagation_rate,
        )

    # Build detailed current grid with honest per-cell explanations.
    detailed_grid: list[list[dict]] = []
    for y in range(height):
        row: list[dict] = []
        for x in range(width):
            cell = terrain_grid[y][x]
            threat_value = float(current_grid[y, x])
            rounded_threat = round(threat_value, 2)
            explanation = _build_cell_explanation(
                step=step,
                terrain_type=cell["terrain_type"],
                seismic_activity=float(cell["seismic_activity"]),
                disturbance_threshold=float(disturbance_threshold),
                conductivity=float(conductivity_grid[y, x]),
                threat_level=threat_value,
                retained_threat=float(retained_grid[y, x]),
                neighbour_inflow=float(inflow_grid[y, x]),
                source_contribution=float(source_grid[y, x]),
                initial_source_threat=float(initial_grid[y, x]),
            )
            row.append(
                {
                    "x": x,
                    "y": y,
                    "threat_level": rounded_threat,
                    "zone": classify_zone(rounded_threat),
                    **explanation,
                }
            )
        detailed_grid.append(row)

    current_payload = _summarize_step(current_grid, step=step, is_forecast=False)
    current_payload["grid"] = detailed_grid

    # Build compact forecast snapshots (numeric grid + summary stats only).
    forecast_grid = current_grid.copy()
    forecast: list[dict] = []
    for offset in range(1, forecast_steps + 1):
        forecast_grid, _, _, _ = step_threat(
            threat_grid=forecast_grid,
            conductivity_grid=conductivity_grid,
            decay_rate=decay_rate,
            propagation_rate=propagation_rate,
        )
        entry = _summarize_step(forecast_grid, step=step + offset, is_forecast=True)
        entry["threat_grid"] = np.round(forecast_grid, 2).tolist()
        forecast.append(entry)

    return {
        "seed": terrain_data.get("seed"),
        "simulation_type": "deterministic_rule_based",
        "disclaimer": (
            "Fictional simulation-based threat model; not real-world sandworm or ML prediction."
        ),
        "engine_version": ENGINE_VERSION,
        "numpy_version": np.__version__,
        "parameters": {
            "step": step,
            "forecast_steps": forecast_steps,
            "decay_rate": float(decay_rate),
            "propagation_rate": float(propagation_rate),
            "disturbance_threshold": float(disturbance_threshold),
            "initial_strength": float(initial_strength),
        },
        "thresholds": {
            "safe_max": SAFE_MAX,
            "caution_max": CAUTION_MAX,
            "danger_max": DANGER_MAX,
        },
        "terrain_conductivity": dict(TERRAIN_CONDUCTIVITY),
        "disturbance_sources": disturbance_sources,
        "current": current_payload,
        "forecast": forecast,
    }
