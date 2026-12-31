# Simulation Assumptions & Mathematical Reference — Arrakis Pulse

This document records the **exact fictional constants, formulas, thresholds, and limitations** implemented in the Arrakis Pulse backend source code. All values are simulated assumptions for demonstration and education — not real-world scientific, geological, or machine learning models.

---

## 1. Digital Terrain Twin (`app/services/simulation_engine.py`, `config.py`)

- **Generator version:** `GENERATOR_VERSION = "1.1.0"`
- **Grid dimensions:** `GRID_WIDTH = 20`, `GRID_HEIGHT = 20` (`400` cells)
- **Seed range:** `0 .. 2_147_483_647` (`DEFAULT_SEED = 42`), using an isolated local `numpy.random.default_rng(seed)`
- **Extraction sites:** `EXTRACTION_SITE_COUNT = 3`

> **Reproducibility note:** Identical seeds produce identical output under the same `generator_version` and `numpy_version` (both returned in API metadata).

### Terrain Types & Properties (`TERRAIN_SPECS`)

| Terrain Type | `traversal_cost` | Baseline `seismic_activity` | `spice_modifier` | Target Proportion (`target_fraction`) |
| --- | --- | --- | --- | --- |
| `open_desert` | `1.0` | `0.10 – 0.30` | `1.00×` | `50%` (`200` cells on 20×20) |
| `dunes` | `2.0` | `0.25 – 0.50` | `1.10×` | `26%` (`104` cells on 20×20) |
| `rocky` | `3.0` | `0.05 – 0.15` | `0.25×` | `16%` (`64` cells on 20×20) |
| `hazardous` | `5.0` | `0.55 – 0.90` | `0.50×` | `8%` (`32` cells on 20×20) |

- **Terrain classification:** Quantile/rank classification over a continuous roughness field built by **summing** 4 overlapping 2D Gaussian bumps (`amplitude_range=(0.6, 1.2)`, `sigma_range=(2.2, 4.0)`, `noise_max=0.08`) and sorting stably (`np.argsort(..., kind="stable")`). Guarantees all 4 terrain types appear on every map.
- **Spice distribution:** 2D Gaussian hotspots (`num_hotspots` in `3..5`, `amplitude_range=(55.0, 85.0)`, `sigma_range=(1.8, 3.5)`, `noise_max=5.0`) combined using **`max`** (not sum) so overlapping deposits do not artificially saturate at `100.0`, multiplied by `spice_modifier`, clipped to `[0.0, 100.0]`, and rounded to 1 decimal place.
- **Base camp placement:** Deterministic lowest-spice tile selected across 3 stages (tie-broken by `(y, x)`):
  1. `open_desert` or `rocky` within `2` cells of a map edge.
  2. Any non-`hazardous` tile within `2` cells of a map edge.
  3. Any non-`hazardous` tile anywhere on the map.
- **Extraction site placement:** Non-`hazardous` cells excluding `base_camp`, sorted richest-first (tie-broken by `(y, x)`), relaxing `(min_site_distance, min_base_distance)` deterministically across `(4.0, 5.0) → (3.0, 3.0) → (2.0, 2.0) → (1.0, 1.0)`.

---

## 2. Seismic Threat Simulation (`app/services/threat_engine.py`, `config.py`)

- **Engine version:** `ENGINE_VERSION = "1.0.0"`
- **Simulation type:** `deterministic_rule_based` (NOT ML or real-world sandworm prediction)

### Default Parameters (`config.py`)

| Config Key | Default | Valid Range | Meaning |
| --- | --- | --- | --- |
| `THREAT_DECAY_RATE` ($d$) | `0.18` | `0.0 – 0.9` | Fraction of threat dissipated each step |
| `THREAT_PROPAGATION_RATE` ($p$) | `0.40` | `0.0 – 1.0` | Weight assigned to neighbouring-cell spread |
| `THREAT_DISTURBANCE_THRESHOLD` ($\theta$) | `0.62` | `0.1 – 0.95` (strictly `< 1.0`) | Minimum `seismic_activity` needed to trigger a step-0 source |
| `THREAT_INITIAL_STRENGTH` ($K$) | `95.0` | `1.0 – 100.0` | Peak initial threat when `seismic_activity = 1.0` |
| `THREAT_FORECAST_STEPS` | `5` | `1 – 20` | Default number of future steps returned in `forecast` |

- **Step & horizon limits:** `MAX_SIM_STEP = 50`, `MAX_FORECAST_STEPS = 20`. API enforces `step + forecast_steps <= 50`.
- **Calm display threshold:** `CALM_EPSILON = 0.05`.

### Terrain Vibration Conductivity (`TERRAIN_CONDUCTIVITY`)

| Terrain Type | Factor $c(x, y)$ | Effect |
| --- | --- | --- |
| `rocky` | `0.40` | Strongly dampens incoming threat |
| `open_desert` | `0.85` | Moderately dampens incoming threat |
| `dunes` | `1.05` | Slightly amplifies incoming threat |
| `hazardous` | `1.25` | Amplifies incoming threat |

### Formulas

**Initial disturbance (`t = 0`):**

$$T_0(x, y) = \begin{cases} \text{clip}\!\left(K \cdot \min\!\left(1.0,\; \dfrac{\text{seismic}(x, y) - \theta}{1.0 - \theta}\right),\; 0.0,\; 100.0\right) & \text{if } \text{seismic}(x, y) > \theta \\ 0.0 & \text{otherwise} \end{cases}$$

**Synchronous step update (`t → t + 1`, 4 cardinal neighbours):**

- $\text{retained}(x, y) = (1 - d) \cdot (1 - p) \cdot T_t(x, y)$
- $\text{inflow}(x, y) = (1 - d) \cdot p \cdot c(x, y) \cdot \overline{T}_{N(x, y)}$ *(mean over valid in-bounds neighbours: 2 corners, 3 edges, 4 interior)*
- $\text{source}(x, y) = I_t(x, y)$ *(new external disturbance on this step; `0.0` by default)*
- $T_{t+1}(x, y) = \text{clip}\big(\text{retained}(x, y) + \text{inflow}(x, y) + \text{source}(x, y),\; 0.0,\; 100.0\big)$

**Zone thresholds:**
- `safe`: `0.0 <= threat < 25.0` (`SAFE_MAX = 25.0`)
- `caution`: `25.0 <= threat < 60.0` (`CAUTION_MAX = 60.0`)
- `danger`: `60.0 <= threat <= 100.0` (`DANGER_MAX = 100.0`)

**Explainability & clipping:**
- At `step = 0`, `source_contribution` is the initial disturbance generated from terrain.
- At `step >= 1`, `source_contribution` is strictly new disturbance injected on that step (`0.0` by default); prior disturbance is tracked honestly via `is_origin_source` and `initial_source_threat`.
- When `raw_total > 100.0`, `clipped_amount = raw_total - 100.0` is exposed explicitly.

---

## 3. Extraction Site Planner (`app/services/optimizer.py`, `config.py`)

- **Planner version:** `PLANNER_VERSION = "1.0.0"`
- **Planning type:** `deterministic_weighted_scoring`
- **API step limit:** `MAX_PLANNER_STEP = 49` (so `step + forecast_steps(1) <= 50`)

### Default Parameters (`config.py`)

> **Display Unit Equivalence (`1 WU = 1 L`):** In the Mission Planner and Counterfactual Comparison backend services, water quantities are computed in abstract simulated Water Units (`WU`). For unified operator display across Mission Planner and Survival Mode, the frontend displays these values in Litres (`L`) using the documented equivalence `1 WU = 1 L` without altering backend formulas or API contracts.

| Config Key | Default | Meaning |
| --- | --- | --- |
| `EXTRACTION_WATER_BUDGET` | `100.0` WU | Default available water budget |
| `EXTRACTION_MAX_THREAT` | `60.0` | Maximum allowed current threat at site |
| `EXTRACTION_MIN_SPICE` | `20.0` | Minimum required `spice_density` at site |
| `EXTRACTION_HARVEST_EFFICIENCY` | `0.80` | Fraction of `spice_density` converted to `expected_yield` |
| `EXTRACTION_BASE_WATER_OVERHEAD` | `10.0` WU | Fixed mission overhead |
| `EXTRACTION_WATER_PER_TRAVEL_COST` | `0.65` WU | Water consumed per unit of round-trip corridor travel cost |
| `EXTRACTION_WATER_PER_SPICE_UNIT` | `0.25` WU | Water consumed per unit of `expected_yield` |

### Scoring Weights (Sum = `1.00`)

| Component | Formula (`0–100`, higher = better) | Weight |
| --- | --- | --- |
| `yield_score` | `clip(expected_yield / (100 * harvest_efficiency) * 100, 0, 100)` | `0.45` |
| `safety_score` | `clip(100 - threat_level, 0, 100)` | `0.30` |
| `travel_efficiency` | `100 - clip(round_trip_travel_cost / (2 * ((W-1)+(H-1)) * 5.0) * 100, 0, 100)` | `0.15` |
| `water_efficiency` | `100 - clip((estimated_water / water_budget) * 100, 0, 100)` | `0.10` |

### Corridor Travel & Water Formulas

- **Straight-line corridor estimate** (NOT A* pathfinding): samples unique rounded coordinates along the straight line from `base_camp` (excluded) to `site`.
  - When `base_camp == site`, all distance/sample/cost/travel-water/hazard metrics are explicitly `0`.
  - Otherwise: `manhattan_distance = |sx - bx| + |sy - by|`, `round_trip_travel_cost = 2 * manhattan_distance * avg_corridor_cost`.
  - `hazardous_corridor_cells` counts `hazardous` cells along the sampled line and adds an explicit warning to `explanation`.
- **Expected yield:** `expected_yield = spice_density * harvest_efficiency`
- **Water consumption:** `estimated_water = base_water_overhead + (water_per_travel_cost * round_trip_travel_cost) + (water_per_spice_unit * expected_yield)`

### Feasibility Rules (All Required)

1. `terrain_type != "hazardous"`
2. `spice_density >= min_spice`
3. `threat_level <= max_threat`
4. `estimated_water <= water_budget`

**Deterministic tie-breaking:** Feasible sites always outrank infeasible sites; ordered by `(-total_score, threat_level, estimated_water, site_id)`.

---

## 4. Counterfactual Mission Comparison (`app/services/scenario_service.py`, `comparison_service.py`)

- **Comparison version:** `COMPARISON_VERSION = "1.0.0"`
- **Comparison type:** `deterministic_counterfactual`
- **Default parameters (`config.py`):**
  - `SCENARIO_DEFAULT_WAIT_STEPS = 3` (valid `1..20`, with `step + wait_steps <= 49`)
  - `SCENARIO_WAIT_WATER_PER_STEP = 2.0` WU/step
- **Standby water accounting:** For **Wait**, `wait_standby_water = wait_steps * wait_water_per_step` is added directly into `base_water_overhead` when calling `evaluate_site()`. Total water, remaining water, water efficiency, feasibility, and `total_score` all reflect the exact same `water_budget` denominator.
- **Resource efficiency:** `expected_yield / estimated_water` (rounded to 3 decimals).
- **Threat trend classification:** `delta = round(later_threat - now_threat, 2)`:
  - `improved` if `delta < -0.01`
  - `worsened` if `delta > 0.01`
  - `flat` otherwise
- **Deterministic winner tie-breaking:** Available & feasible scenarios always outrank infeasible/unavailable ones; ties ordered by `(-total_score, threat_level, estimated_water, strategy_order)` where `strategy_order = extract_now (0) → relocate (1) → wait (2)`.
