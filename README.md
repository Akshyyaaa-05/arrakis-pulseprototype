# Arrakis Pulse — The Spice & Sand Protocol

**Arrakis Pulse** is a deterministic **Desert Digital Twin, Resource Intelligence, and Survival Command System** built with Python, Flask, NumPy, SQLite, HTML, CSS, and vanilla JavaScript.

From a single offline-capable web interface, operators can inspect a seeded 20×20 desert sector, forecast rule-based seismic threats, evaluate spice extraction sites under water and safety constraints, compare counterfactual mission strategies (**Extract Now**, **Wait**, and **Relocate**), and switch into **Survival Mode** for A* route planning, water/heat endurance tracking, storm impact simulation, and trail Trace Back.

> **Honest Simulation & Prototype Disclaimer:** All terrain, spice density, seismic disturbance, threat propagation, storm cells, extraction yield, and hydration calculations are **fictional, deterministic, rule-based simulations** created for educational and hackathon demonstration purposes. Arrakis Pulse does **not** perform real-world sandworm prediction, live weather forecasting, real GPS/emergency dispatch, machine learning, or active SHA-256 ledger persistence.

---

## Problem Statement & Motivation

Operating in an extreme desert environment requires balancing two competing pressures:

1. **Resource Extraction Under Uncertainty:** Harvesting the richest spice deposit blindly can exhaust water reserves or expose crews to rising seismic threat.
2. **Crew Survival When Conditions Deteriorate:** When a crew is stranded or a sandstorm blocks planned paths, operators need conservative, explainable guidance on water endurance, reachable shelter/water routes, and whether to **STAY** or **MOVE**.

---

## Our Solution & What Makes Arrakis Pulse Different

Instead of opaque "black-box" scores or mock dashboards, Arrakis Pulse unites **eight pure-Python backend services** behind a clean, responsive command interface:

- **Deterministic & Reproducible:** Identical seeds (`DEFAULT_SEED = 2026`) and simulation steps always produce identical terrain, threat grids, extraction rankings, mission comparisons, and survival routes.
- **Explainable Decisions:** Every threat cell, extraction score, counterfactual comparison, and Stay/Move decision returns explicit numeric components and plain-English reasons.
- **Dual Operational Modes:** Seamlessly switch between **Mission Planner** and **Survival Mode** on the same 20×20 SVG map without losing state.
- **Offline-First & Lightweight:** Zero external CDNs, zero frontend build step, zero runtime API keys—pure Flask, Jinja2, NumPy, SQLite, SVG, and vanilla ES modules.

---

## Key Features & Operational Modes

### 1. Operational Overview & Engine Status Modules
- **Five Live Overview Cards:** Displays **Spice Potential**, **Water Reserves** (`L`), **Threat Index**, **Active Missions**, and **Ledger Integrity** (`SQLite OK` via `/api/health`, with ledger persistence clearly marked as pending).
- **Five Engine Status Modules:** Live operational badges (`Spice Engine`, `Pathfinding Engine`, `Sandworm Engine`, `Water Engine`, `Security Engine`) with one-click section navigation.
- **Operational Alerts & Live Event Feed:** Header alert popover (`[WARN]` / `[CRIT]`) and a collapsible, timestamped **Live Event Feed** driven by actual API responses and state transitions.
- **Day / Night / System Themes:** Defaults to a high-visibility **Daylight** desert palette (`#F8F6F2` warm ivory, `#EDE5D9` sandstone, `#D95B35` burnt orange, `#D99A45` desert amber), with a **Night** low-light mode and **System** (`prefers-color-scheme`) option persisted in `localStorage`.

### 2. Desert Digital Twin & Terrain Visualisation
- **Seeded 20×20 SVG Map:** Generates four physical terrain types (`open_desert`, `dunes`, `rocky`, `hazardous`) with distinct SVG contour/speckle/hatch textures, Base Camp (`B`), Extraction Sites (`S1–S3`), and clickable/keyboard-navigable cells.
- **Four Visualization Modes:** Switch between **Terrain**, **Spice Heatmap**, **Combined** (default, highlighting high-density spice hotspots), and **Threat**.
- **Touch-Friendly Zoom & Pan:** `1.0×`–`3.0×` SVG `viewBox` zoom and pointer/touch drag panning for inspecting dense cells on desktop and mobile.

### 3. Seismic Threat Simulation & Forecasting
- **Rule-Based Cellular Diffusion & Decay:** Evolves baseline seismic disturbances synchronously across 4-neighbour tiles with terrain-dependent conductivity (`open_desert`, `dunes`, `rocky`, `hazardous`) and configurable decay/propagation rates.
- **Current vs. Predicted Distinction:** Confirmed current high-threat zones display restrained pulsing outlines, while simulated forecast steps use dashed amber borders and a clear **Simulated Forecast** banner.
- **Per-Cell Explainability:** Inspect `retained_threat`, `neighbour_inflow`, `source_contribution`, `terrain_conductivity`, and `clipped_amount` for any selected tile.

### 4. Intelligent Extraction Planner & Mission Comparison
- **Weighted Site Scoring:** Evaluates all extraction sites using `0.45` yield, `0.30` safety, `0.15` corridor travel efficiency, and `0.10` water efficiency, flagging infeasible sites with exact failure reasons and hazardous-corridor warnings.
- **Counterfactual Mission Comparison:** Evaluates **Extract Now**, **Wait (+N steps)** (accounting for `2.0 L/step` standby water), and **Relocate** from identical starting conditions, displaying deltas vs. baseline and pure SVG/CSS separate-scale comparison charts.
- **Consistent Water Units (`1 WU = 1 L`):** Backend extraction planning computes abstract Water Units (`WU`), documented in [data/assumptions.md](data/assumptions.md) with a `1 WU = 1 L` display equivalence so all frontend water metrics render consistently in Litres (`L`).

### 5. Survival Mode (Stranded Crew Operations)
- **Crew Navigation & Trail:** Move the crew via tile clicks, Arrow keys, or the on-screen N/E/S/W D-pad (`1 tile = 100 m`), view bearing/distance to Base Camp, and record the movement trail.
- **A\* Nearest Help Routing:** `app/services/pathfinder.py` computes safest reachable A* routes to two deterministic water caches (`W1–W2`), two shelters (`H1–H2`), and Base Camp (`B`), treating hazardous terrain as higher-cost and storm cells as impassable. Differentiates safe (solid emerald) vs. risky (dashed amber) routes.
- **Water & Heat Survival Calculator:** Computes hourly consumption (`0.5 L/person/h` resting, `1.0 L/person/h` walking, `+25%` heat multiplier at `>= 40°C`), classifies status (**Safe** `>= 6h`, **Caution** `3–6h`, **Danger** `< 3h`), and renders a simulated water-over-time SVG chart.
- **Conservative Stay or Move Decision Engine:** Defaults to **STAY**. Recommends **MOVE** only when a safe reachable route exists, available water is at least `1.5×` the route requirement, neither the current tile nor route has serious hazards, and no emergency symptoms (confusion/fainting) are reported.
- **Simulated Storm & Trace Back:** Toggle a deterministic simulated storm patch to observe real A* detours (`STORM → ROUTE CHANGE → WATER IMPACT → DECISION`), and run **Trace Back** (`POST /api/survival/traceback`) to reverse the recorded trail and highlight storm-blocked or danger-zone cells.

---

## Technology Stack

- **Backend:** Python 3.x, Flask (`>=3.0,<4.0`), NumPy (`>=2.0,<3.0`)
- **Frontend:** HTML5 (Jinja2), CSS3 (Day/Night/System themes, responsive `360px`–Desktop), vanilla JavaScript (ES modules), inline SVG map & charts
- **Persistence:** SQLite via Python's built-in `sqlite3` (connection lifecycle and schema initialization wired; feature ledger tables planned)
- **Testing:** `pytest` (`>=8.0,<9.0`) and `node --check` for JS syntax validation

---

## Project Architecture & Folder Structure

Arrakis Pulse follows a **modular monolith** architecture:
- **`app/services/`** owns all simulation, threat forecasting, A* pathfinding, extraction planning, scenario comparison, and survival decision logic in pure Python/NumPy with **zero Flask imports**.
- **`app/api/`** contains thin Flask Blueprints that validate query/JSON inputs, forward configuration from `config.py`, call services, and return structured JSON (`400` on invalid input, clean `500` on unexpected errors).
- **`app/templates/` & `app/static/`** form an API-driven UI with **zero duplicated simulation math**.

```text
arrakis-pulse/
├── AGENTS.md                        # Permanent development rules & workflow
├── README.md                        # Project documentation
├── requirements.txt                 # Python dependencies (Flask, NumPy, pytest)
├── .gitignore                       # Ignores venv, caches, SQLite DBs, .env, *.zip
├── config.py                        # Central configuration & simulated constants
├── run.py                           # Local Flask entry point (127.0.0.1:5000)
├── app/
│   ├── __init__.py                  # Flask app factory & Blueprint registration
│   ├── database.py                  # SQLite connection management & schema init hook
│   ├── api/
│   │   ├── __init__.py
│   │   ├── health.py                # GET /api/health
│   │   ├── terrain.py               # GET /api/terrain
│   │   ├── threat.py                # GET /api/threat
│   │   ├── extraction.py            # GET /api/extraction/plan
│   │   ├── scenarios.py             # GET /api/scenarios/compare
│   │   └── survival.py              # GET /api/survival/status, POST /api/survival/traceback
│   ├── services/
│   │   ├── __init__.py
│   │   ├── simulation_engine.py     # Seeded 20x20 terrain & spice generator
│   │   ├── threat_engine.py         # Rule-based seismic propagation & forecast
│   │   ├── optimizer.py             # Extraction site scoring & feasibility planner
│   │   ├── scenario_service.py      # Counterfactual scenario orchestration
│   │   ├── comparison_service.py    # Strategy comparison, deltas & winner selection
│   │   ├── pathfinder.py            # A* pathfinding & compass bearing helpers
│   │   ├── survival_service.py      # Deterministic water/shelter/storm/water-calc service
│   │   └── survival_decision.py     # Conservative Stay/Move & Trace Back evaluation
│   ├── templates/
│   │   └── index.html               # Single-page command-centre dashboard
│   └── static/
│       ├── css/
│       │   └── styles.css           # Daylight/Night themes & mobile-desktop responsive CSS
│       └── js/
│           ├── api.js               # Fetch wrappers with AbortSignal support
│           ├── map.js               # Reusable 20x20 SVG grid, zoom/pan & overlays
│           ├── charts.js            # Pure SVG/CSS comparison & water-survival charts
│           └── main.js              # UI state, overview/engines, event feed & controls
├── data/
│   ├── assumptions.md               # Documented formulas, constants & limitations
│   └── arrakis_pulse.db             # Runtime SQLite database (gitignored)
└── tests/
    ├── test_health.py
    ├── test_terrain.py
    ├── test_threat.py
    ├── test_threat_api.py
    ├── test_optimizer.py
    ├── test_extraction_api.py
    ├── test_scenarios.py
    ├── test_scenarios_api.py
    ├── test_pathfinder.py
    ├── test_survival_service.py
    ├── test_survival_decision.py
    └── test_survival_api.py
```

---

## Installation & Local Setup (Windows)

From Windows PowerShell:

```powershell
cd C:\Users\Admin\.gemini\antigravity\scratch\arrakis-pulse
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Run the Flask Application

```powershell
.\.venv\Scripts\python.exe run.py
```

Open **http://127.0.0.1:5000/** in your browser (press `Ctrl+F5` after updates to bypass cached static assets).

> **Security Note:** `run.py` launches Flask's local development server with `debug=True` bound to `127.0.0.1:5000`. Do not expose the development server directly to the public internet.

---

## API Endpoints

| Method | Endpoint | Purpose | Key Parameters |
| --- | --- | --- | --- |
| `GET` | `/` | Serves the Arrakis Pulse dashboard HTML | None |
| `GET` | `/api/health` | Verifies Flask server status and SQLite connectivity | None |
| `GET` | `/api/terrain` | Returns deterministic 20×20 terrain grid, spice densities, base camp, and extraction sites | `seed` (`0..2147483647`, default `2026`) |
| `GET` | `/api/threat` | Returns current-step threat grid with per-cell explanations plus compact simulated forecasts | `seed`, `step` (`0..50`), `forecast_steps` (`1..20`), `step + forecast_steps <= 50` |
| `GET` | `/api/extraction/plan` | Ranks extraction sites deterministically and recommends the best feasible site | `seed`, `step` (`0..49`), `water_budget` (`1..1000`), `max_threat` (`0..100`), `min_spice` (`0..100`) |
| `GET` | `/api/scenarios/compare` | Compares **Extract Now**, **Wait**, and **Relocate** under identical initial conditions | `seed`, `step` (`0..48`), `wait_steps` (`1..20`), `step + wait_steps <= 49`, constraints |
| `GET` | `/api/survival/status` | Returns survival environment, A* Nearest Help routes, water endurance, storm impact, and Stay/Move decision | `seed`, `step`, `crew_x`, `crew_y`, `water_litres`, `people`, `activity`, `temperature_c`, `storm_active`, `vehicle_nearby`, `route_known`, `emergency_symptoms` |
| `POST` | `/api/survival/traceback` | Reverses recorded crew trail and checks for storm-blocked or danger-zone tiles | JSON body: `seed`, `step`, `trail` (`[{x, y}, ...]`), `storm_active`, optional `storm_cells` |

---

## Testing Instructions

```powershell
# Run the complete Python backend & API test suite (249 tests across 12 files)
.\.venv\Scripts\python.exe -m pytest -v

# Run JavaScript syntax checks across all four ES modules (requires Node.js)
node --check app/static/js/api.js
node --check app/static/js/charts.js
node --check app/static/js/map.js
node --check app/static/js/main.js
```

---

## Screenshots (Placeholders)

> Add captured screenshots from `http://127.0.0.1:5000/` (`seed = 2026`) before final hackathon submission:

- `[Placeholder: Daylight Command Dashboard — 20×20 Desert Map, Overview Cards, and Extraction Intelligence]`
- `[Placeholder: Threat View — Seismic Diffusion, Pulsing Danger Zones, and Simulated Forecast Timeline]`
- `[Placeholder: Survival Mode — A* Nearest Help Route, Simulated Storm Detour, Water Chart, and Stay/Move Panel]`
- `[Placeholder: Night Theme & Mobile Responsive View (390px)]`

---

## Known Limitations & Future Improvements

- **Tamper-Evident SHA-256 Ledger:** SQLite connection management is wired and checked by `/api/health`, while persistent mission logging and SHA-256 hash-chained ledger endpoints are not yet implemented (accurately displayed as `"Ledger module pending"` in the UI).
- **No Real-Time SSE Push:** The Live Event Feed logs real client-observed API responses and state transitions; a Server-Sent Events (`/api/events`) stream is not implemented.
- **Straight-Line Extraction Corridor vs. Survival A\*:** Extraction site ranking uses straight-line Manhattan corridor sampling (with explicit hazardous-corridor warnings), whereas Survival Mode uses full A* pathfinding.
- **Reproducibility Scope:** Identical seeds produce identical terrain under the same `generator_version` (`1.1.0`) and `numpy_version`.

---

## Short Demo Walkthrough (`seed = 2026`)

1. **Open `http://127.0.0.1:5000/`** — Default **seed `2026`** loads in **Combined** view showing Base Camp `B` at `(17, 18)` and Extraction Sites `S1` `(11, 2)` (`80.6`), `S2` `(9, 10)` (`71.1`), and `S3` `(18, 3)` (`62.9`), with an emerald halo highlighting recommended `SITE-1` (`88.68 L` estimated water).
2. **Toggle map views & themes** — Switch across **Terrain**, **Spice Heatmap**, **Combined**, and **Threat**, or toggle **Day / Night / System** in the header. Click any cell (or use Arrow keys + Enter/Space) to inspect terrain, spice, traversal cost, seismic activity, and threat explanation breakdown.
3. **Preview simulated forecast** — In **Threat** view, click **`+1`** to inspect propagation and decay, then click a dashed **Forecast** pill to show the clearly labeled simulated forecast overlay and banner. Click **Back to Current** to return to full explanations.
4. **Test water constraint trade-off** — In **Extraction Intelligence**, lower **Water Budget (L)** and click **Update Plan** to see recommendations shift or become infeasible with exact failure reasons. Click **Reset Defaults** to restore `100 / 60 / 20`.
5. **Compare mission strategies** — In **Mission Comparison**, inspect **Extract Now**, **Wait (+3 steps)**, and **Relocate** side by side with separate-scale SVG charts for score, threat, water (`L`), and spice yield.
6. **Switch to Survival Mode** — Move the crew with clicks, Arrow keys, or the D-pad, test **Water & Heat** (`>= 40°C`), activate **Simulate Storm** to inspect A* route changes, and run **Trace Back** to check the return trail.

---

## Credits & Acknowledgements

- Built for hackathon demonstration as **Arrakis Pulse — The Spice & Sand Protocol**.
- Simulation formulas, constants, and modeling assumptions are documented in [data/assumptions.md](data/assumptions.md).
- Project engineering rules and milestone workflow are governed by [AGENTS.md](AGENTS.md).
