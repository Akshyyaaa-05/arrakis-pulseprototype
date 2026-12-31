"""Central configuration settings for Arrakis Pulse."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"


class Config:
    """Base configuration shared across environments."""

    APP_NAME = "Arrakis Pulse"
    DATABASE_PATH = str(DATA_DIR / "arrakis_pulse.db")
    DEBUG = False
    TESTING = False

    # Default Digital Terrain Twin settings (fictional simulation parameters)
    GRID_WIDTH = 20
    GRID_HEIGHT = 20
    DEFAULT_SEED = 2026
    EXTRACTION_SITE_COUNT = 3

    # Default Seismic Threat Simulation parameters (fictional rule-based model)
    THREAT_DECAY_RATE = 0.18
    THREAT_PROPAGATION_RATE = 0.40
    THREAT_DISTURBANCE_THRESHOLD = 0.62
    THREAT_INITIAL_STRENGTH = 95.0
    THREAT_FORECAST_STEPS = 5

    # Default Extraction Planner parameters (fictional simulated planning assumptions)
    EXTRACTION_WATER_BUDGET = 100.0
    EXTRACTION_MAX_THREAT = 60.0
    EXTRACTION_MIN_SPICE = 20.0
    EXTRACTION_HARVEST_EFFICIENCY = 0.80
    EXTRACTION_BASE_WATER_OVERHEAD = 10.0
    EXTRACTION_WATER_PER_TRAVEL_COST = 0.65
    EXTRACTION_WATER_PER_SPICE_UNIT = 0.25
    EXTRACTION_WEIGHT_YIELD = 0.45
    EXTRACTION_WEIGHT_SAFETY = 0.30
    EXTRACTION_WEIGHT_TRAVEL = 0.15
    EXTRACTION_WEIGHT_WATER = 0.10

    # Default Counterfactual Mission Comparison parameters (fictional assumptions)
    SCENARIO_DEFAULT_WAIT_STEPS = 3
    SCENARIO_WAIT_WATER_PER_STEP = 2.0

    # Default Survival Mode pathfinding constants (fictional simulation parameters)
    SURVIVAL_TILE_SIZE_METERS = 100
    SURVIVAL_WALK_SPEED_KMH = 3.5
    SURVIVAL_HAZARDOUS_TERRAIN_PENALTY = 10.0
    SURVIVAL_THREAT_COST_DIVISOR = 20.0
    SURVIVAL_DANGER_THREAT_THRESHOLD = 60.0
    SURVIVAL_RESTING_RATE_LPH = 0.5
    SURVIVAL_WALKING_RATE_LPH = 1.0
    SURVIVAL_HEAT_THRESHOLD_C = 40.0
    SURVIVAL_HEAT_MULTIPLIER = 1.25
    SURVIVAL_SAFE_HOURS = 6.0
    SURVIVAL_CAUTION_HOURS = 3.0
    SURVIVAL_MOVE_WATER_MULTIPLIER = 1.5
    SURVIVAL_WATER_POINT_COUNT = 2
    SURVIVAL_SHELTER_COUNT = 2


class DevelopmentConfig(Config):
    """Configuration for local development."""

    DEBUG = True


class TestingConfig(Config):
    """Configuration for automated tests with a separate SQLite database."""

    TESTING = True
    DATABASE_PATH = str(DATA_DIR / "test_arrakis_pulse.db")


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "default": Config,
}
