"""Unit and API tests for Milestone 2: Digital Terrain Twin."""

from math import hypot
from pathlib import Path
import numpy as np
import pytest

from app import create_app
from app.services.simulation_engine import (
    GENERATOR_VERSION,
    TERRAIN_ORDER,
    TERRAIN_SPECS,
    generate_terrain,
)

REQUIRED_CELL_KEYS = {
    "x",
    "y",
    "terrain_type",
    "spice_density",
    "traversal_cost",
    "seismic_activity",
    "threat_level",
}


@pytest.fixture()
def client(tmp_path: Path):
    """Create a Flask test client using an isolated temporary SQLite database."""
    test_db_path = tmp_path / "test_terrain.db"
    app = create_app(
        "testing",
        config_overrides={"DATABASE_PATH": str(test_db_path)},
    )
    return app.test_client()


def test_same_seed_produces_identical_terrain():
    first = generate_terrain(seed=42)
    second = generate_terrain(seed=42)

    assert first == second


def test_different_seeds_produce_different_terrain():
    terrain_a = generate_terrain(seed=42)
    terrain_b = generate_terrain(seed=99)

    assert terrain_a["grid"] != terrain_b["grid"]


def test_grid_dimensions_and_coordinates():
    terrain = generate_terrain(seed=42)
    grid = terrain["grid"]

    assert terrain["width"] == 20
    assert terrain["height"] == 20
    assert len(grid) == 20
    assert all(len(row) == 20 for row in grid)

    for y, row in enumerate(grid):
        for x, cell in enumerate(row):
            assert cell["x"] == x
            assert cell["y"] == y


def test_cell_fields_and_value_bounds():
    terrain = generate_terrain(seed=42)

    for row in terrain["grid"]:
        for cell in row:
            assert set(cell.keys()) == REQUIRED_CELL_KEYS
            terrain_type = cell["terrain_type"]
            assert terrain_type in TERRAIN_ORDER
            assert cell["traversal_cost"] == TERRAIN_SPECS[terrain_type]["traversal_cost"]
            assert 0.0 <= cell["spice_density"] <= 100.0
            assert 0.0 <= cell["seismic_activity"] <= 1.0
            assert cell["threat_level"] == 0.0


@pytest.mark.parametrize("seed", [0, 1, 7, 42, 99, 1234])
def test_all_four_terrain_types_guaranteed(seed):
    terrain = generate_terrain(seed=seed)
    summary = terrain["terrain_summary"]

    assert sum(summary.values()) == 400
    for terrain_type in TERRAIN_ORDER:
        assert summary[terrain_type] > 0


def test_spice_has_spatial_variation_and_clustering():
    terrain = generate_terrain(seed=42)
    grid = terrain["grid"]
    spice_values = [cell["spice_density"] for row in grid for cell in row]

    assert np.std(spice_values) > 10.0
    assert min(spice_values) < 15.0
    assert max(spice_values) > 60.0

    # Cells near the richest extraction site should average higher spice than distant cells.
    richest_site = terrain["extraction_sites"][0]
    sx, sy = richest_site["x"], richest_site["y"]

    nearby_spice = []
    distant_spice = []
    for row in grid:
        for cell in row:
            dist = hypot(cell["x"] - sx, cell["y"] - sy)
            if dist <= 2.5:
                nearby_spice.append(cell["spice_density"])
            elif dist >= 8.0:
                distant_spice.append(cell["spice_density"])

    assert np.mean(nearby_spice) > np.mean(distant_spice)


def test_base_camp_and_extraction_sites_are_valid():
    terrain = generate_terrain(seed=42, extraction_site_count=3)
    grid = terrain["grid"]
    base = terrain["base_camp"]
    sites = terrain["extraction_sites"]

    base_cell = grid[base["y"]][base["x"]]
    assert base_cell["terrain_type"] != "hazardous"

    assert len(sites) == 3
    seen_coords = set()
    for site in sites:
        coord = (site["x"], site["y"])
        assert coord != (base["x"], base["y"])
        assert coord not in seen_coords
        seen_coords.add(coord)
        assert grid[site["y"]][site["x"]]["terrain_type"] != "hazardous"


def test_extraction_site_fallback_guarantees_requested_count():
    # A 5x5 grid has 25 cells (~23 non-hazardous, minus 1 base camp = 22 valid cells).
    # Strict spacing alone cannot fit 10 sites, so staged fallback must fill all 10.
    terrain = generate_terrain(seed=42, width=5, height=5, extraction_site_count=10)
    sites = terrain["extraction_sites"]
    base_coord = (terrain["base_camp"]["x"], terrain["base_camp"]["y"])

    assert len(sites) == 10
    coords = {(site["x"], site["y"]) for site in sites}
    assert len(coords) == 10
    assert base_coord not in coords
    for x, y in coords:
        assert terrain["grid"][y][x]["terrain_type"] != "hazardous"


def test_metadata_records_versions():
    terrain = generate_terrain(seed=42)

    assert terrain["generator_version"] == GENERATOR_VERSION
    assert terrain["numpy_version"] == np.__version__


def test_api_terrain_returns_reproducible_json(client):
    first = client.get("/api/terrain?seed=42")
    second = client.get("/api/terrain?seed=42")

    assert first.status_code == 200
    assert first.is_json
    assert first.get_json() == second.get_json()

    payload = first.get_json()
    assert payload["seed"] == 42
    assert payload["width"] == 20
    assert payload["height"] == 20
    assert len(payload["extraction_sites"]) == 3


def test_api_terrain_uses_default_seed_and_custom_seed(client):
    default_resp = client.get("/api/terrain")
    custom_resp = client.get("/api/terrain?seed=123")

    assert default_resp.status_code == 200
    assert custom_resp.status_code == 200
    assert default_resp.get_json()["seed"] == 2026
    assert custom_resp.get_json()["seed"] == 123


@pytest.mark.parametrize("bad_seed", ["abc", "-5", "999999999999", "3.14"])
def test_api_terrain_rejects_invalid_seeds(client, bad_seed):
    response = client.get(f"/api/terrain?seed={bad_seed}")

    assert response.status_code == 400
    assert response.is_json
    assert "error" in response.get_json()


@pytest.mark.parametrize("seed", [42, 99, 1234, 2026])
def test_extraction_sites_not_artificially_saturated(seed):
    terrain = generate_terrain(seed=seed)
    site_spices = [site["spice_density"] for site in terrain["extraction_sites"]]
    saturated_cells = [
        cell
        for row in terrain["grid"]
        for cell in row
        if cell["spice_density"] == 100.0
    ]

    assert not all(value == 100.0 for value in site_spices)
    assert len(saturated_cells) == 0


@pytest.mark.parametrize("seed", [42, 99, 1234, 2026])
def test_base_camp_prefers_low_spice_safe_edge_cell(seed):
    terrain = generate_terrain(seed=seed)
    grid = terrain["grid"]
    base = terrain["base_camp"]
    base_cell = grid[base["y"]][base["x"]]
    site_coords = {(site["x"], site["y"]) for site in terrain["extraction_sites"]}

    assert base_cell["terrain_type"] in ("open_desert", "rocky")
    assert base_cell["spice_density"] < 15.0
    assert (base["x"], base["y"]) not in site_coords
    assert (
        base["x"] <= 2
        or base["x"] >= terrain["width"] - 3
        or base["y"] <= 2
        or base["y"] >= terrain["height"] - 3
    )
