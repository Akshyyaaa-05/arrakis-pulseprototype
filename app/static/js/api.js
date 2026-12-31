/**
 * Thin API client for Arrakis Pulse frontend modules.
 *
 * All simulation, threat propagation, and extraction planning stay on the Flask
 * backend; this file only sends HTTP requests and returns parsed JSON or throws
 * readable errors.
 */

const HEALTH_ENDPOINT = "/api/health";
const TERRAIN_ENDPOINT = "/api/terrain";
const THREAT_ENDPOINT = "/api/threat";
const EXTRACTION_PLAN_ENDPOINT = "/api/extraction/plan";
const SCENARIOS_COMPARE_ENDPOINT = "/api/scenarios/compare";
const SURVIVAL_STATUS_ENDPOINT = "/api/survival/status";
const SURVIVAL_TRACEBACK_ENDPOINT = "/api/survival/traceback";

/**
 * Helper to fetch JSON from an API endpoint and surface backend error messages.
 */
async function requestJson(url, { signal } = {}) {
  const response = await fetch(url, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    // Response body was not valid JSON; handled below.
  }

  if (!response.ok) {
    const message =
      payload && typeof payload.error === "string"
        ? payload.error
        : `Request failed with status ${response.status}.`;
    throw new Error(message);
  }

  return payload;
}

export async function fetchHealth({ signal } = {}) {
  return requestJson(HEALTH_ENDPOINT, { signal });
}

/**
 * Fetch a seeded 20x20 desert terrain grid from GET /api/terrain.
 *
 * @param {number|string|null|undefined} seed - Optional scenario seed.
 * @param {object} [options] - Optional fetch settings.
 * @param {AbortSignal} [options.signal] - Signal for cancelling stale requests.
 * @returns {Promise<object>} Terrain JSON payload from the backend.
 */
export async function fetchTerrain(seed, { signal } = {}) {
  const hasSeed = seed !== undefined && seed !== null && String(seed).trim() !== "";
  const url = hasSeed
    ? `${TERRAIN_ENDPOINT}?seed=${encodeURIComponent(String(seed).trim())}`
    : TERRAIN_ENDPOINT;

  const payload = await requestJson(url, { signal });
  if (!payload || !Array.isArray(payload.grid)) {
    throw new Error("Server returned an unexpected terrain response.");
  }

  return payload;
}

/**
 * Fetch deterministic current and forecast seismic threat data from GET /api/threat.
 *
 * @param {object} [params]
 * @param {number|string|null|undefined} [params.seed] - Scenario seed.
 * @param {number|string|null|undefined} [params.step] - Current simulation step (0..50).
 * @param {number|string|null|undefined} [params.forecastSteps] - Forecast horizon (1..20).
 * @param {object} [options]
 * @param {AbortSignal} [options.signal] - Signal for cancelling stale requests.
 * @returns {Promise<object>} Threat simulation JSON payload from the backend.
 */
export async function fetchThreat(
  { seed, step = 0, forecastSteps = 5 } = {},
  { signal } = {}
) {
  const query = new URLSearchParams();
  if (seed !== undefined && seed !== null && String(seed).trim() !== "") {
    query.set("seed", String(seed).trim());
  }
  if (step !== undefined && step !== null && String(step).trim() !== "") {
    query.set("step", String(step).trim());
  }
  if (
    forecastSteps !== undefined &&
    forecastSteps !== null &&
    String(forecastSteps).trim() !== ""
  ) {
    query.set("forecast_steps", String(forecastSteps).trim());
  }

  const queryString = query.toString();
  const url = queryString ? `${THREAT_ENDPOINT}?${queryString}` : THREAT_ENDPOINT;
  const payload = await requestJson(url, { signal });

  if (!payload || !payload.current || !Array.isArray(payload.current.grid)) {
    throw new Error("Server returned an unexpected threat simulation response.");
  }

  return payload;
}

/**
 * Fetch deterministic ranked extraction sites and a recommendation from
 * GET /api/extraction/plan. Omitted constraint values fall back to backend config.
 *
 * @param {object} [params]
 * @param {number|string|null|undefined} [params.seed] - Scenario seed.
 * @param {number|string|null|undefined} [params.step] - Simulation step (0..49).
 * @param {number|string|null|undefined} [params.waterBudget] - Optional water budget override.
 * @param {number|string|null|undefined} [params.maxThreat] - Optional max threat override.
 * @param {number|string|null|undefined} [params.minSpice] - Optional min spice override.
 * @param {object} [options]
 * @param {AbortSignal} [options.signal] - Signal for cancelling stale requests.
 * @returns {Promise<object>} Extraction plan JSON payload from the backend.
 */
export async function fetchExtractionPlan(
  { seed, step = 0, waterBudget, maxThreat, minSpice } = {},
  { signal } = {}
) {
  const query = new URLSearchParams();
  const entries = [
    ["seed", seed],
    ["step", step],
    ["water_budget", waterBudget],
    ["max_threat", maxThreat],
    ["min_spice", minSpice],
  ];

  for (const [key, value] of entries) {
    if (value !== undefined && value !== null && String(value).trim() !== "") {
      query.set(key, String(value).trim());
    }
  }

  const queryString = query.toString();
  const url = queryString
    ? `${EXTRACTION_PLAN_ENDPOINT}?${queryString}`
    : EXTRACTION_PLAN_ENDPOINT;
  const payload = await requestJson(url, { signal });

  if (!payload || !Array.isArray(payload.ranked_sites)) {
    throw new Error("Server returned an unexpected extraction plan response.");
  }

  return payload;
}

/**
 * Fetch deterministic counterfactual comparison of Extract Now, Wait, and
 * Relocate from GET /api/scenarios/compare.
 *
 * @param {object} [params]
 * @param {number|string|null|undefined} [params.seed] - Scenario seed.
 * @param {number|string|null|undefined} [params.step] - Starting simulation step (0..48).
 * @param {number|string|null|undefined} [params.waitSteps] - Delay duration in steps (1..20).
 * @param {number|string|null|undefined} [params.waterBudget] - Optional water budget override.
 * @param {number|string|null|undefined} [params.maxThreat] - Optional max threat override.
 * @param {number|string|null|undefined} [params.minSpice] - Optional min spice override.
 * @param {object} [options]
 * @param {AbortSignal} [options.signal] - Signal for cancelling stale requests.
 * @returns {Promise<object>} Comparison JSON payload from the backend.
 */
export async function fetchScenarioComparison(
  { seed, step = 0, waitSteps, waterBudget, maxThreat, minSpice } = {},
  { signal } = {}
) {
  const query = new URLSearchParams();
  const entries = [
    ["seed", seed],
    ["step", step],
    ["wait_steps", waitSteps],
    ["water_budget", waterBudget],
    ["max_threat", maxThreat],
    ["min_spice", minSpice],
  ];

  for (const [key, value] of entries) {
    if (value !== undefined && value !== null && String(value).trim() !== "") {
      query.set(key, String(value).trim());
    }
  }

  const queryString = query.toString();
  const url = queryString
    ? `${SCENARIOS_COMPARE_ENDPOINT}?${queryString}`
    : SCENARIOS_COMPARE_ENDPOINT;
  const payload = await requestJson(url, { signal });

  if (!payload || !Array.isArray(payload.scenarios)) {
    throw new Error("Server returned an unexpected scenario comparison response.");
  }

  return payload;
}

/**
 * Fetch deterministic Survival Mode status from GET /api/survival/status.
 *
 * @param {object} [params]
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<object>}
 */
export async function fetchSurvivalStatus(
  {
    seed,
    step = 0,
    crewX,
    crewY,
    waterLitres,
    people,
    activity,
    temperatureC,
    stormActive,
    vehicleNearby,
    routeKnown,
    emergencySymptoms,
  } = {},
  { signal } = {}
) {
  const query = new URLSearchParams();
  const entries = [
    ["seed", seed],
    ["step", step],
    ["crew_x", crewX],
    ["crew_y", crewY],
    ["water_litres", waterLitres],
    ["people", people],
    ["activity", activity],
    ["temperature_c", temperatureC],
    ["storm_active", stormActive],
    ["vehicle_nearby", vehicleNearby],
    ["route_known", routeKnown],
    ["emergency_symptoms", emergencySymptoms],
  ];

  for (const [key, value] of entries) {
    if (value !== undefined && value !== null && String(value).trim() !== "") {
      query.set(key, String(value).trim());
    }
  }

  const queryString = query.toString();
  const url = queryString
    ? `${SURVIVAL_STATUS_ENDPOINT}?${queryString}`
    : SURVIVAL_STATUS_ENDPOINT;
  const payload = await requestJson(url, { signal });

  if (!payload || !payload.crew_position || !payload.nearest_help) {
    throw new Error("Server returned an unexpected survival status response.");
  }

  return payload;
}

/**
 * Validate a recorded movement trail against simulated storms/danger zones
 * via POST /api/survival/traceback.
 *
 * @param {object} body - { seed, step, trail, storm_active, storm_cells? }
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<object>}
 */
export async function postSurvivalTraceback(body, { signal } = {}) {
  const response = await fetch(SURVIVAL_TRACEBACK_ENDPOINT, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(body),
    signal,
  });

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    // Handled below.
  }

  if (!response.ok) {
    const message =
      payload && typeof payload.error === "string"
        ? payload.error
        : `Request failed with status ${response.status}.`;
    throw new Error(message);
  }

  return payload;
}
