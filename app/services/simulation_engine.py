"""Seeded 20x20 Digital Terrain Twin generator for Arrakis Pulse.

This module contains pure Python + NumPy logic with zero Flask imports so it
can be tested and explained independently of the web layer.

Reproducibility note:
    Identical seeds produce identical terrain under the same generator
    implementation (GENERATOR_VERSION) and NumPy version. Both versions are
    recorded in the returned metadata.

Terrain classification method (quantile / rank classification):
    1. A smooth continuous "terrain roughness" field is built from overlapping
       2D Gaussian blobs plus a small amount of seeded noise.
    2. All cells are ranked from lowest to highest roughness using a stable sort.
    3. Exact target proportions are assigned along that ranking:
       50% open_desert, 26% dunes, 16% rocky, 8% hazardous.
    This avoids arbitrary magic cutoffs and guarantees that every map contains
    all four terrain types arranged in natural regional clusters.
"""

from math import hypot
import numpy as np

GENERATOR_VERSION = "1.1.0"
MAX_SEED = 2_147_483_647

# Fictional simulation assumptions for each physical terrain type.
TERRAIN_SPECS: dict[str, dict[str, float]] = {
    "open_desert": {
        "traversal_cost": 1.0,
        "seismic_min": 0.10,
        "seismic_max": 0.30,
        "spice_modifier": 1.0,
        "target_fraction": 0.50,
    },
    "dunes": {
        "traversal_cost": 2.0,
        "seismic_min": 0.25,
        "seismic_max": 0.50,
        "spice_modifier": 1.1,
        "target_fraction": 0.26,
    },
    "rocky": {
        "traversal_cost": 3.0,
        "seismic_min": 0.05,
        "seismic_max": 0.15,
        "spice_modifier": 0.25,
        "target_fraction": 0.16,
    },
    "hazardous": {
        "traversal_cost": 5.0,
        "seismic_min": 0.55,
        "seismic_max": 0.90,
        "spice_modifier": 0.5,
        "target_fraction": 0.08,
    },
}

# Ordered from lowest roughness to highest roughness for quantile classification.
TERRAIN_ORDER = ("open_desert", "dunes", "rocky", "hazardous")

# Staged (min_site_distance, min_base_distance) constraints for extraction sites.
# If high-spice sites cannot satisfy strict spacing, we relax deterministically
# so the requested site count is guaranteed whenever enough valid cells exist.
_SITE_SPACING_STAGES = (
    (4.0, 5.0),
    (3.0, 3.0),
    (2.0, 2.0),
    (1.0, 1.0),
)


def _validate_inputs(seed: int, width: int, height: int, extraction_site_count: int) -> None:
    """Validate terrain generation parameters with clear error messages."""
    if isinstance(seed, bool) or not isinstance(seed, int) or not (0 <= seed <= MAX_SEED):
        raise ValueError(f"seed must be an integer between 0 and {MAX_SEED}.")
    if isinstance(width, bool) or not isinstance(width, int) or width < 4:
        raise ValueError("width must be an integer of at least 4.")
    if isinstance(height, bool) or not isinstance(height, int) or height < 4:
        raise ValueError("height must be an integer of at least 4.")
    if (
        isinstance(extraction_site_count, bool)
        or not isinstance(extraction_site_count, int)
        or extraction_site_count < 1
    ):
        raise ValueError("extraction_site_count must be an integer of at least 1.")


def _build_gaussian_field(
    width: int,
    height: int,
    rng: np.random.Generator,
    num_blobs: int,
    amplitude_range: tuple[float, float],
    sigma_range: tuple[float, float],
    noise_max: float,
    combine: str = "sum",
) -> np.ndarray:
    """Build a smooth 2D scalar field from overlapping Gaussian bumps.

    Formula for each bump at center (cx, cy) with peak A and spread sigma:
        contribution(x, y) = A * exp(-((x - cx)^2 + (y - cy)^2) / (2 * sigma^2))

    Args:
        combine: "sum" adds overlapping bumps (good for terrain roughness),
            while "max" keeps the strongest bump per cell (prevents spice
            hotspots from piling up past 100.0).
    """
    if combine not in ("sum", "max"):
        raise ValueError(f"Unsupported combine mode '{combine}'. Expected 'sum' or 'max'.")

    ys, xs = np.mgrid[0:height, 0:width]
    field = np.zeros((height, width), dtype=float)

    for _ in range(num_blobs):
        cx = rng.uniform(0.0, width - 1.0)
        cy = rng.uniform(0.0, height - 1.0)
        amplitude = rng.uniform(*amplitude_range)
        sigma = rng.uniform(*sigma_range)

        distance_squared = (xs - cx) ** 2 + (ys - cy) ** 2
        bump = amplitude * np.exp(-distance_squared / (2.0 * sigma ** 2))
        if combine == "max":
            field = np.maximum(field, bump)
        else:
            field += bump

    if noise_max > 0.0:
        field += rng.uniform(0.0, noise_max, size=(height, width))

    return field


def _classify_terrain(terrain_field: np.ndarray) -> np.ndarray:
    """Convert a continuous roughness field into 4 terrain types using quantiles.

    Ranking all cells guarantees exact target proportions and ensures all four
    terrain types appear on every generated map (for any grid with >= 4 cells).
    """
    height, width = terrain_field.shape
    total_cells = height * width

    # Start with at least 1 cell per terrain type, then adjust open_desert for rounding.
    counts = {
        name: max(1, round(TERRAIN_SPECS[name]["target_fraction"] * total_cells))
        for name in TERRAIN_ORDER
    }
    diff = total_cells - sum(counts.values())
    counts["open_desert"] += diff

    flat_labels = np.empty(total_cells, dtype=object)
    # Stable sort keeps tie-breaking deterministic across runs.
    sorted_indices = np.argsort(terrain_field.ravel(), kind="stable")

    cursor = 0
    for terrain_name in TERRAIN_ORDER:
        end = cursor + counts[terrain_name]
        flat_labels[sorted_indices[cursor:end]] = terrain_name
        cursor = end

    return flat_labels.reshape((height, width))


def _choose_base_camp(terrain_labels: np.ndarray, spice_grid: np.ndarray) -> dict:
    """Place the starting base camp on a safe, low-spice tile near a map edge.

    Deterministic selection stages (lowest spice_density first, tie-broken by y, x):
        1. open_desert or rocky tile within 2 cells of any map edge.
        2. Any non-hazardous tile (also allowing dunes) within 2 cells of an edge.
        3. Any non-hazardous tile anywhere on the map.
    """
    height, width = terrain_labels.shape
    edge_margin = 2

    def is_near_edge(x: int, y: int) -> bool:
        return (
            x <= edge_margin
            or x >= width - 1 - edge_margin
            or y <= edge_margin
            or y >= height - 1 - edge_margin
        )

    stage_1 = [
        (float(spice_grid[y, x]), y, x)
        for y in range(height)
        for x in range(width)
        if terrain_labels[y, x] in ("open_desert", "rocky") and is_near_edge(x, y)
    ]
    stage_2 = [
        (float(spice_grid[y, x]), y, x)
        for y in range(height)
        for x in range(width)
        if terrain_labels[y, x] != "hazardous" and is_near_edge(x, y)
    ]
    stage_3 = [
        (float(spice_grid[y, x]), y, x)
        for y in range(height)
        for x in range(width)
        if terrain_labels[y, x] != "hazardous"
    ]

    candidates = stage_1 or stage_2 or stage_3
    if not candidates:
        raise ValueError("Cannot place base camp: no non-hazardous tiles available.")

    # Pick lowest spice density; break ties deterministically by (y, x).
    candidates.sort()
    _, chosen_y, chosen_x = candidates[0]
    return {"x": chosen_x, "y": chosen_y, "name": "Base Camp Alpha"}


def _choose_extraction_sites(
    terrain_labels: np.ndarray,
    spice_grid: np.ndarray,
    base_camp: dict,
    requested_count: int,
) -> list[dict]:
    """Select the requested number of rich, well-spaced extraction sites.

    Uses staged deterministic relaxation so valid requests always return
    exactly `requested_count` sites whenever enough non-hazardous cells exist.
    """
    height, width = terrain_labels.shape
    base_x, base_y = base_camp["x"], base_camp["y"]

    candidates = [
        (x, y, float(spice_grid[y, x]))
        for y in range(height)
        for x in range(width)
        if terrain_labels[y, x] != "hazardous" and (x, y) != (base_x, base_y)
    ]

    if len(candidates) < requested_count:
        raise ValueError(
            f"Requested {requested_count} extraction sites, "
            f"but only {len(candidates)} valid non-hazardous cells exist."
        )

    # Sort richest first; break ties deterministically by (y, x).
    candidates.sort(key=lambda item: (-item[2], item[1], item[0]))

    selected: list[tuple[int, int, float]] = []
    selected_coords: set[tuple[int, int]] = set()

    for min_site_dist, min_base_dist in _SITE_SPACING_STAGES:
        for x, y, spice in candidates:
            if len(selected) >= requested_count:
                break
            if (x, y) in selected_coords:
                continue
            if hypot(x - base_x, y - base_y) < min_base_dist:
                continue
            if any(hypot(x - sx, y - sy) < min_site_dist for sx, sy, _ in selected):
                continue

            selected.append((x, y, spice))
            selected_coords.add((x, y))

        if len(selected) >= requested_count:
            break

    return [
        {
            "id": f"SITE-{index}",
            "x": x,
            "y": y,
            "spice_density": round(spice, 1),
        }
        for index, (x, y, spice) in enumerate(selected, start=1)
    ]


def generate_terrain(
    seed: int = 2026,
    width: int = 20,
    height: int = 20,
    extraction_site_count: int = 3,
) -> dict:
    """Generate a reproducible desert terrain digital twin for the given seed."""
    _validate_inputs(seed, width, height, extraction_site_count)

    # Isolated local RNG ensures requests with different seeds never affect each other.
    rng = np.random.default_rng(seed)

    # 1. Build smooth roughness field and classify into 4 guaranteed terrain types.
    terrain_field = _build_gaussian_field(
        width=width,
        height=height,
        rng=rng,
        num_blobs=4,
        amplitude_range=(0.6, 1.2),
        sigma_range=(2.2, 4.0),
        noise_max=0.08,
    )
    terrain_labels = _classify_terrain(terrain_field)

    # 2. Build spatially clustered spice deposits using max hotspot contribution
    # so overlapping deposits merge smoothly without saturating at 100.0.
    num_hotspots = int(rng.integers(3, 6))
    raw_spice = _build_gaussian_field(
        width=width,
        height=height,
        rng=rng,
        num_blobs=num_hotspots,
        amplitude_range=(55.0, 85.0),
        sigma_range=(1.8, 3.5),
        noise_max=5.0,
        combine="max",
    )

    # Apply terrain-specific spice retention multipliers and clamp to [0.0, 100.0].
    spice_grid = np.zeros((height, width), dtype=float)
    for y in range(height):
        for x in range(width):
            modifier = TERRAIN_SPECS[terrain_labels[y, x]]["spice_modifier"]
            spice_grid[y, x] = float(np.clip(raw_spice[y, x] * modifier, 0.0, 100.0))

    spice_grid = np.round(spice_grid, 1)

    # 3. Assign baseline seismic activity based on terrain type + seeded jitter.
    seismic_grid = np.zeros((height, width), dtype=float)
    for y in range(height):
        for x in range(width):
            spec = TERRAIN_SPECS[terrain_labels[y, x]]
            value = rng.uniform(spec["seismic_min"], spec["seismic_max"])
            seismic_grid[y, x] = round(float(np.clip(value, 0.0, 1.0)), 2)

    # 4. Place starting base camp on a safe, low-spice edge tile, then pick sites.
    base_camp = _choose_base_camp(terrain_labels, spice_grid)
    extraction_sites = _choose_extraction_sites(
        terrain_labels=terrain_labels,
        spice_grid=spice_grid,
        base_camp=base_camp,
        requested_count=extraction_site_count,
    )

    # 5. Assemble final 2D JSON-friendly grid and terrain summary counts.
    terrain_summary = {name: 0 for name in TERRAIN_ORDER}
    grid: list[list[dict]] = []

    for y in range(height):
        row: list[dict] = []
        for x in range(width):
            terrain_type = str(terrain_labels[y, x])
            terrain_summary[terrain_type] += 1
            row.append(
                {
                    "x": x,
                    "y": y,
                    "terrain_type": terrain_type,
                    "spice_density": float(spice_grid[y, x]),
                    "traversal_cost": TERRAIN_SPECS[terrain_type]["traversal_cost"],
                    "seismic_activity": float(seismic_grid[y, x]),
                    "threat_level": 0.0,
                }
            )
        grid.append(row)

    return {
        "seed": seed,
        "generator_version": GENERATOR_VERSION,
        "numpy_version": np.__version__,
        "width": width,
        "height": height,
        "base_camp": base_camp,
        "extraction_sites": extraction_sites,
        "terrain_summary": terrain_summary,
        "grid": grid,
    }
