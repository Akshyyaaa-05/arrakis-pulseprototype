"""API endpoint for generating and retrieving the Digital Terrain Twin."""

from flask import Blueprint, current_app, jsonify, request

from app.services.simulation_engine import MAX_SEED, generate_terrain

terrain_bp = Blueprint("terrain", __name__, url_prefix="/api")


def _parse_seed(raw_seed: str | None, default_seed: int) -> int:
    """Parse and validate the optional `seed` query parameter."""
    if raw_seed is None or raw_seed == "":
        return default_seed

    try:
        seed = int(raw_seed)
    except ValueError as exc:
        raise ValueError("seed must be a valid integer.") from exc

    if not (0 <= seed <= MAX_SEED):
        raise ValueError(f"seed must be between 0 and {MAX_SEED}.")

    return seed


@terrain_bp.get("/terrain")
def get_terrain():
    """Return a seeded 20x20 desert terrain grid as JSON."""
    try:
        seed = _parse_seed(request.args.get("seed"), current_app.config["DEFAULT_SEED"])
        terrain = generate_terrain(
            seed=seed,
            width=current_app.config["GRID_WIDTH"],
            height=current_app.config["GRID_HEIGHT"],
            extraction_site_count=current_app.config["EXTRACTION_SITE_COUNT"],
        )
    except ValueError as exc:
        return jsonify({"error": str(exc), "status_code": 400}), 400

    return jsonify(terrain), 200
