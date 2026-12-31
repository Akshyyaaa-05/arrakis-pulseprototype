/**
 * Entry module for the Arrakis Pulse Interactive Digital Terrain Twin.
 *
 * Connects UI controls, the API client (api.js), and the SVG renderer (map.js).
 * Zero terrain generation or threat simulation math lives in this file.
 */

import {
  fetchExtractionPlan,
  fetchHealth,
  fetchScenarioComparison,
  fetchSurvivalStatus,
  fetchTerrain,
  fetchThreat,
  postSurvivalTraceback,
} from "./api.js";
import {
  clearComparisonCharts,
  clearWaterChart,
  renderComparisonCharts,
  renderWaterOverTimeChart,
} from "./charts.js";
import {
  clearRecommendedSite,
  clearSurvivalOverlay,
  clearThreat,
  formatDominantFactor,
  formatTerrainLabel,
  formatThreatZone,
  getMapZoomState,
  getTerrainColor,
  highlightCell,
  initMap,
  renderSurvivalOverlay,
  renderTerrain,
  renderThreat,
  resetMapZoom,
  setRecommendedSite,
  setSurvivalLayersVisible,
  setViewMode,
  zoomInMap,
  zoomOutMap,
} from "./map.js";

const DEFAULT_SEED = 2026;
const MAX_SEED = 2_147_483_647;
const DEFAULT_VIEW_MODE = "combined";
const DEFAULT_APP_MODE = "mission";

const DEFAULT_THREAT_STEP = 0;
const DEFAULT_FORECAST_STEPS = 5;
const DEFAULT_WAIT_STEPS = 3;
const MAX_SIM_STEP = 50;
const MAX_PLANNER_STEP = 49;
const MAX_WAIT_STEPS = 20;
const MAX_FORECAST_STEPS = 20;

const state = {
  appMode: DEFAULT_APP_MODE,
  currentTerrain: null,
  viewMode: DEFAULT_VIEW_MODE,
  selectedCoord: null,
  activeTerrainController: null,
  latestTerrainRequestId: 0,

  // Threat simulation state (cleared immediately whenever the seed changes).
  threatData: null,
  threatStep: DEFAULT_THREAT_STEP,
  forecastSteps: DEFAULT_FORECAST_STEPS,
  // -1 means Current step; >= 0 selects threatData.forecast[threatViewIndex].
  threatViewIndex: -1,
  activeThreatController: null,
  latestThreatRequestId: 0,

  // Extraction planner state (cleared immediately whenever the seed changes).
  planData: null,
  planConstraints: {
    waterBudget: null,
    maxThreat: null,
    minSpice: null,
  },
  activePlanController: null,
  latestPlanRequestId: 0,

  // Counterfactual comparison state (cleared immediately whenever the seed changes).
  comparisonData: null,
  waitSteps: DEFAULT_WAIT_STEPS,
  activeComparisonController: null,
  latestComparisonRequestId: 0,

  // Survival Mode state (cleared immediately whenever the seed changes).
  survivalData: null,
  crewPos: null,
  crewTrail: [],
  selectedDestinationId: null,
  stormActive: false,
  tracebackData: null,
  activeSurvivalController: null,
  latestSurvivalRequestId: 0,
  activeTracebackController: null,
  latestTracebackRequestId: 0,

  // Operational overview, health, alerts, and live event feed state.
  healthData: null,
  lastErrorMessage: null,
  events: [],
};

function getElements() {
  return {
    svg: document.getElementById("terrain-map"),
    headerSeed: document.getElementById("header-seed"),
    apiStatus: document.getElementById("api-status"),
    errorBanner: document.getElementById("error-banner"),
    errorMessage: document.getElementById("error-message"),
    errorDismiss: document.getElementById("error-dismiss"),
    seedForm: document.getElementById("seed-form"),
    seedInput: document.getElementById("seed-input"),
    randomSeedBtn: document.getElementById("random-seed-btn"),
    viewButtons: Array.from(document.querySelectorAll("[data-view-mode]")),
    appModeButtons: Array.from(document.querySelectorAll("[data-app-mode]")),
    themeButtons: Array.from(document.querySelectorAll("[data-theme-choice]")),
    missionPanels: Array.from(document.querySelectorAll('[data-mode-panel="mission"]')),
    survivalPanels: Array.from(document.querySelectorAll('[data-mode-panel="survival"]')),
    mapLoading: document.getElementById("map-loading"),

    terrainLegend: document.getElementById("terrain-legend"),
    missionSitesLegend: document.getElementById("mission-sites-legend"),
    spiceLegend: document.getElementById("spice-legend"),
    threatLegend: document.getElementById("threat-legend"),
    survivalLegend: document.getElementById("survival-legend"),

    threatToolbar: document.getElementById("threat-toolbar"),
    threatForm: document.getElementById("threat-form"),
    threatStepInput: document.getElementById("threat-step-input"),
    threatForecastInput: document.getElementById("threat-forecast-input"),
    threatPrevBtn: document.getElementById("threat-prev-btn"),
    threatNextBtn: document.getElementById("threat-next-btn"),
    threatResetBtn: document.getElementById("threat-reset-btn"),
    threatTimeline: document.getElementById("threat-timeline"),
    forecastBanner: document.getElementById("forecast-banner"),
    forecastBannerText: document.getElementById("forecast-banner-text"),
    returnCurrentBtn: document.getElementById("return-current-btn"),

    inspectorSiteBadge: document.getElementById("inspector-site-badge"),
    inspectorCoords: document.getElementById("inspector-coords"),
    inspectorTerrainSwatch: document.getElementById("inspector-terrain-swatch"),
    inspectorTerrain: document.getElementById("inspector-terrain"),
    inspectorSpice: document.getElementById("inspector-spice"),
    inspectorSpiceMeter: document.getElementById("inspector-spice-meter"),
    inspectorSpiceBar: document.getElementById("inspector-spice-bar"),
    inspectorCost: document.getElementById("inspector-cost"),
    inspectorSeismic: document.getElementById("inspector-seismic"),
    inspectorThreat: document.getElementById("inspector-threat"),
    inspectorThreatZone: document.getElementById("inspector-threat-zone"),
    inspectorThreatDetails: document.getElementById("inspector-threat-details"),
    inspectorThreatMode: document.getElementById("inspector-threat-mode"),
    inspectorThreatFactor: document.getElementById("inspector-threat-factor"),
    inspectorThreatSummary: document.getElementById("inspector-threat-summary"),
    inspectorThreatBreakdown: document.getElementById("inspector-threat-breakdown"),

    threatSummaryPanel: document.getElementById("threat-summary-panel"),
    threatSummaryStep: document.getElementById("threat-summary-step"),
    countThreatSafe: document.getElementById("count-threat-safe"),
    countThreatCaution: document.getElementById("count-threat-caution"),
    countThreatDanger: document.getElementById("count-threat-danger"),
    threatPeakValue: document.getElementById("threat-peak-value"),
    threatMeanValue: document.getElementById("threat-mean-value"),
    jumpPeakBtn: document.getElementById("jump-peak-btn"),
    jumpPeakDetail: document.getElementById("jump-peak-detail"),
    threatDisclaimer: document.getElementById("threat-disclaimer"),

    summaryGeneratorVersion: document.getElementById("summary-generator-version"),
    summaryNumpyVersion: document.getElementById("summary-numpy-version"),
    countOpenDesert: document.getElementById("count-open-desert"),
    countDunes: document.getElementById("count-dunes"),
    countRocky: document.getElementById("count-rocky"),
    countHazardous: document.getElementById("count-hazardous"),
    siteShortcuts: document.getElementById("site-shortcuts"),

    plannerForm: document.getElementById("planner-form"),
    plannerWaterInput: document.getElementById("planner-water-input"),
    plannerThreatInput: document.getElementById("planner-threat-input"),
    plannerSpiceInput: document.getElementById("planner-spice-input"),
    plannerResetBtn: document.getElementById("planner-reset-btn"),
    plannerForecastNotice: document.getElementById("planner-forecast-notice"),
    plannerRecommendation: document.getElementById("planner-recommendation"),
    plannerRecBadge: document.getElementById("planner-rec-badge"),
    plannerRecTitle: document.getElementById("planner-rec-title"),
    plannerRecReason: document.getElementById("planner-rec-reason"),
    plannerFocusRecBtn: document.getElementById("planner-focus-rec-btn"),
    rankedSitesGrid: document.getElementById("ranked-sites-grid"),
    plannerDisclaimer: document.getElementById("planner-disclaimer"),
    plannerVersion: document.getElementById("planner-version"),

    comparisonForm: document.getElementById("comparison-form"),
    comparisonWaitInput: document.getElementById("comparison-wait-input"),
    comparisonResetBtn: document.getElementById("comparison-reset-btn"),
    compStepLabel: document.getElementById("comp-step-label"),
    compWaitLabel: document.getElementById("comp-wait-label"),
    compStandbyLabel: document.getElementById("comp-standby-label"),
    compBudgetLabel: document.getElementById("comp-budget-label"),
    compMaxThreatLabel: document.getElementById("comp-max-threat-label"),
    compMinSpiceLabel: document.getElementById("comp-min-spice-label"),
    comparisonBanner: document.getElementById("comparison-banner"),
    comparisonRecBadge: document.getElementById("comparison-rec-badge"),
    comparisonRecTitle: document.getElementById("comparison-rec-title"),
    comparisonRecReason: document.getElementById("comparison-rec-reason"),
    comparisonCardsGrid: document.getElementById("comparison-cards-grid"),
    comparisonChartsGrid: document.getElementById("comparison-charts-grid"),
    comparisonDisclaimer: document.getElementById("comparison-disclaimer"),
    comparisonVersion: document.getElementById("comparison-version"),

    survivalStormBtn: document.getElementById("survival-storm-btn"),
    survivalStormBanner: document.getElementById("survival-storm-banner"),
    survivalTracebackBtn: document.getElementById("survival-traceback-btn"),
    survivalTracebackBox: document.getElementById("survival-traceback-box"),
    survivalTracebackTitle: document.getElementById("survival-traceback-title"),
    survivalTracebackMessage: document.getElementById("survival-traceback-message"),
    survivalTracebackMeta: document.getElementById("survival-traceback-meta"),
    survivalTracebackClose: document.getElementById("survival-traceback-close"),
    survivalClearTrailBtn: document.getElementById("survival-clear-trail-btn"),
    survivalResetCrewBtn: document.getElementById("survival-reset-crew-btn"),
    survivalMoveButtons: Array.from(document.querySelectorAll("[data-move-dir]")),
    survivalHazardBadge: document.getElementById("survival-hazard-badge"),
    survivalCrewCoords: document.getElementById("survival-crew-coords"),
    survivalBaseDistance: document.getElementById("survival-base-distance"),
    survivalBaseDirection: document.getElementById("survival-base-direction"),
    survivalCurrentHazard: document.getElementById("survival-current-hazard"),
    survivalCompassNeedle: document.getElementById("survival-compass-needle"),
    survivalCompassReadout: document.getElementById("survival-compass-readout"),
    survivalHelpList: document.getElementById("survival-help-list"),
    survivalHelpEmpty: document.getElementById("survival-help-empty"),
    survivalWaterForm: document.getElementById("survival-water-form"),
    survivalWaterInput: document.getElementById("survival-water-input"),
    survivalPeopleInput: document.getElementById("survival-people-input"),
    survivalActivitySelect: document.getElementById("survival-activity-select"),
    survivalTempInput: document.getElementById("survival-temp-input"),
    survivalHeatBadge: document.getElementById("survival-heat-badge"),
    survivalWaterStatus: document.getElementById("survival-water-status"),
    survivalWaterRemaining: document.getElementById("survival-water-remaining"),
    survivalWaterRate: document.getElementById("survival-water-rate"),
    survivalWaterHours: document.getElementById("survival-water-hours"),
    survivalWaterChart: document.getElementById("survival-water-chart"),
    survivalWaterDisclaimer: document.getElementById("survival-water-disclaimer"),

    survivalVehicleCheck: document.getElementById("survival-vehicle-check"),
    survivalRouteKnownCheck: document.getElementById("survival-route-known-check"),
    survivalEmergencyCheck: document.getElementById("survival-emergency-check"),
    survivalEmergencyAlert: document.getElementById("survival-emergency-alert"),
    survivalDecisionBadge: document.getElementById("survival-decision-badge"),
    survivalDecisionReason: document.getElementById("survival-decision-reason"),
    survivalTimingAdvice: document.getElementById("survival-timing-advice"),
    survivalDecisionMeta: document.getElementById("survival-decision-meta"),
    survivalDecisionDistance: document.getElementById("survival-decision-distance"),
    survivalDecisionWater: document.getElementById("survival-decision-water"),
    survivalDecisionMargin: document.getElementById("survival-decision-margin"),
    survivalPassedList: document.getElementById("survival-passed-list"),
    survivalFailedList: document.getElementById("survival-failed-list"),
    survivalReinforcersBlock: document.getElementById("survival-reinforcers-block"),
    survivalReinforcersList: document.getElementById("survival-reinforcers-list"),
    survivalDecisionNote: document.getElementById("survival-decision-note"),

    alertsToggleBtn: document.getElementById("alerts-toggle-btn"),
    alertsCount: document.getElementById("alerts-count"),
    alertsPopover: document.getElementById("alerts-popover"),
    alertsCloseBtn: document.getElementById("alerts-close-btn"),
    alertsList: document.getElementById("alerts-list"),

    cmdSpiceValue: document.getElementById("cmd-spice-value"),
    cmdSpiceSub: document.getElementById("cmd-spice-sub"),
    cmdWaterValue: document.getElementById("cmd-water-value"),
    cmdWaterSub: document.getElementById("cmd-water-sub"),
    cmdWaterDot: document.getElementById("cmd-water-dot"),
    cmdThreatValue: document.getElementById("cmd-threat-value"),
    cmdThreatSub: document.getElementById("cmd-threat-sub"),
    cmdThreatDot: document.getElementById("cmd-threat-dot"),
    cmdMissionsValue: document.getElementById("cmd-missions-value"),
    cmdMissionsSub: document.getElementById("cmd-missions-sub"),
    cmdMissionsDot: document.getElementById("cmd-missions-dot"),
    cmdLedgerValue: document.getElementById("cmd-ledger-value"),
    cmdLedgerSub: document.getElementById("cmd-ledger-sub"),
    cmdLedgerDot: document.getElementById("cmd-ledger-dot"),

    mapZoomInBtn: document.getElementById("map-zoom-in"),
    mapZoomOutBtn: document.getElementById("map-zoom-out"),
    mapZoomResetBtn: document.getElementById("map-zoom-reset"),
    mapZoomLevel: document.getElementById("map-zoom-level"),
    mapZoomHint: document.getElementById("map-zoom-hint"),

    engSpiceBadge: document.getElementById("eng-spice-badge"),
    engSpiceDetail: document.getElementById("eng-spice-detail"),
    engPathBadge: document.getElementById("eng-path-badge"),
    engPathDetail: document.getElementById("eng-path-detail"),
    engThreatBadge: document.getElementById("eng-threat-badge"),
    engThreatDetail: document.getElementById("eng-threat-detail"),
    engWaterBadge: document.getElementById("eng-water-badge"),
    engWaterDetail: document.getElementById("eng-water-detail"),
    engSecurityBadge: document.getElementById("eng-security-badge"),
    engSecurityDetail: document.getElementById("eng-security-detail"),
    engineJumpButtons: Array.from(document.querySelectorAll("[data-jump-target]")),

    eventFeedToggle: document.getElementById("event-feed-toggle"),
    eventFeedBody: document.getElementById("event-feed-body"),
    eventFeedList: document.getElementById("event-feed-list"),
    eventFeedCount: document.getElementById("event-feed-count"),
  };
}

const el = getElements();

function setStatus(label) {
  if (el.apiStatus) {
    el.apiStatus.textContent = label;
  }
}

function showError(message) {
  state.lastErrorMessage = message;
  if (el.errorBanner && el.errorMessage) {
    el.errorMessage.textContent = message;
    el.errorBanner.hidden = false;
  }
  logEvent("crit", message);
  updateCommandOverviewAndEngines();
}

function clearError() {
  state.lastErrorMessage = null;
  if (el.errorBanner || el.errorMessage) {
    if (el.errorMessage) el.errorMessage.textContent = "";
    if (el.errorBanner) el.errorBanner.hidden = true;
  }
  updateCommandOverviewAndEngines();
}

function setLoading(isLoading, message = "Loading terrain data…") {
  if (!el.mapLoading) {
    return;
  }
  el.mapLoading.textContent = message;
  el.mapLoading.hidden = !isLoading;
}

/**
 * Validate a raw whole-integer string inside [min, max].
 */
function parseIntInput(name, rawValue, min, max) {
  const trimmed = String(rawValue ?? "").trim();
  if (trimmed === "") {
    return { valid: false, error: `${name} must be an integer between ${min} and ${max}.` };
  }
  if (!/^\d+$/.test(trimmed)) {
    return { valid: false, error: `${name} must be a non-negative whole integer.` };
  }

  const parsed = Number(trimmed);
  if (!Number.isSafeInteger(parsed) || parsed < min || parsed > max) {
    return { valid: false, error: `${name} must be between ${min} and ${max}.` };
  }

  return { valid: true, value: parsed };
}

/**
 * Validate a raw finite numeric string inside [min, max].
 */
function parseFloatInput(name, rawValue, min, max) {
  const trimmed = String(rawValue ?? "").trim();
  if (trimmed === "") {
    return { valid: false, error: `${name} must be a number between ${min} and ${max}.` };
  }

  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed < min || parsed > max) {
    return { valid: false, error: `${name} must be between ${min} and ${max}.` };
  }

  return { valid: true, value: parsed };
}

/**
 * Generate a valid non-negative integer seed within [0, MAX_SEED].
 */
function generateRandomSeed() {
  if (window.crypto && typeof window.crypto.getRandomValues === "function") {
    const buffer = new Uint32Array(1);
    window.crypto.getRandomValues(buffer);
    return buffer[0] % (MAX_SEED + 1);
  }
  return Math.floor(Math.random() * (MAX_SEED + 1));
}

/**
 * Classify a numeric threat score using the backend's configured zone thresholds.
 */
function classifyZoneFromThresholds(threatLevel, thresholds) {
  const safeMax = Number(thresholds?.safe_max ?? 25);
  const cautionMax = Number(thresholds?.caution_max ?? 60);
  if (threatLevel < safeMax) {
    return "safe";
  }
  if (threatLevel < cautionMax) {
    return "caution";
  }
  return "danger";
}

/**
 * Return the single active threat snapshot shared by the map, inspector, banner,
 * and summary panel — ensuring they always display the exact same timestep.
 */
function getActiveThreatSnapshot() {
  const threatData = state.threatData;
  const terrainData = state.currentTerrain;
  if (!threatData || !terrainData || threatData.seed !== terrainData.seed) {
    return null;
  }

  if (
    state.threatViewIndex >= 0 &&
    Array.isArray(threatData.forecast) &&
    threatData.forecast[state.threatViewIndex]
  ) {
    const entry = threatData.forecast[state.threatViewIndex];
    return {
      isForecast: true,
      step: entry.step,
      gridValues: entry.threat_grid,
      detailGrid: null,
      summary: entry,
      thresholds: threatData.thresholds,
    };
  }

  const current = threatData.current;
  const gridValues = current.grid.map((row) => row.map((cell) => cell.threat_level));
  return {
    isForecast: false,
    step: current.step,
    gridValues,
    detailGrid: current.grid,
    summary: current,
    thresholds: threatData.thresholds,
  };
}

/**
 * Determine whether (x, y) is the Base Camp or an Extraction Site.
 */
function getSiteMetadata(terrainData, x, y) {
  if (!terrainData) {
    return null;
  }

  if (terrainData.base_camp && terrainData.base_camp.x === x && terrainData.base_camp.y === y) {
    return {
      kind: "base",
      label: terrainData.base_camp.name || "Base Camp",
    };
  }

  if (Array.isArray(terrainData.extraction_sites)) {
    const siteIndex = terrainData.extraction_sites.findIndex(
      (site) => site.x === x && site.y === y
    );
    if (siteIndex !== -1) {
      const site = terrainData.extraction_sites[siteIndex];
      return {
        kind: "extraction",
        label: `Extraction Site ${site.id || `S${siteIndex + 1}`}`,
      };
    }
  }

  return null;
}

/**
 * Keep shortcut buttons visually synced with the currently selected cell.
 */
function syncShortcutSelection(x, y) {
  if (!el.siteShortcuts) {
    return;
  }

  const buttons = el.siteShortcuts.querySelectorAll("[data-shortcut-x][data-shortcut-y]");
  for (const button of buttons) {
    const bx = Number.parseInt(button.getAttribute("data-shortcut-x"), 10);
    const by = Number.parseInt(button.getAttribute("data-shortcut-y"), 10);
    const isMatch = bx === x && by === y;
    button.classList.toggle("is-selected", isMatch);
    button.setAttribute("aria-pressed", String(isMatch));
  }
}

/**
 * Add a small label/value pair to the inspector's numeric breakdown grid.
 */
function appendBreakdownItem(container, label, value) {
  const item = document.createElement("div");
  item.className = "breakdown-item";

  const labelEl = document.createElement("span");
  labelEl.textContent = label;

  const valueEl = document.createElement("strong");
  valueEl.textContent = value;

  item.appendChild(labelEl);
  item.appendChild(valueEl);
  container.appendChild(item);
}

/**
 * Update the Threat section of the Cell Inspector from the active timestep snapshot.
 */
function updateInspectorThreat(x, y, placeholderMessage = "Select Threat view") {
  const snapshot = getActiveThreatSnapshot();
  el.inspectorThreatBreakdown.replaceChildren();
  el.inspectorThreatBreakdown.hidden = true;

  if (!snapshot) {
    el.inspectorThreat.textContent = placeholderMessage;
    el.inspectorThreat.className = "muted-value";
    el.inspectorThreatZone.hidden = true;
    el.inspectorThreatDetails.hidden = true;
    return;
  }

  const threatValue = Number(snapshot.gridValues[y]?.[x] ?? 0);
  const detailCell = snapshot.detailGrid ? snapshot.detailGrid[y]?.[x] : null;
  const zone = detailCell
    ? detailCell.zone
    : classifyZoneFromThresholds(threatValue, snapshot.thresholds);

  el.inspectorThreat.textContent = `${threatValue.toFixed(2)} / 100`;
  el.inspectorThreat.className = "";

  el.inspectorThreatZone.textContent = formatThreatZone(zone);
  el.inspectorThreatZone.className = `zone-badge is-${zone}`;
  el.inspectorThreatZone.hidden = false;

  el.inspectorThreatDetails.hidden = false;

  if (snapshot.isForecast) {
    el.inspectorThreatMode.textContent = `Simulated Forecast · t=${snapshot.step}`;
    el.inspectorThreatMode.className = "mode-tag is-forecast";
    el.inspectorThreatFactor.textContent = "Forecast Grid";
    el.inspectorThreatSummary.textContent =
      "Simulated forecast value only — switch back to the Current step for the full explanation breakdown.";
    return;
  }

  el.inspectorThreatMode.textContent = `Current · t=${snapshot.step}`;
  el.inspectorThreatMode.className = "mode-tag";
  el.inspectorThreatFactor.textContent = formatDominantFactor(detailCell.dominant_factor);
  el.inspectorThreatSummary.textContent = detailCell.summary || "";

  appendBreakdownItem(el.inspectorThreatBreakdown, "Retained", detailCell.retained_threat.toFixed(2));
  appendBreakdownItem(
    el.inspectorThreatBreakdown,
    "Inflow",
    detailCell.neighbour_inflow.toFixed(2)
  );
  appendBreakdownItem(
    el.inspectorThreatBreakdown,
    "New Source",
    detailCell.source_contribution.toFixed(2)
  );
  appendBreakdownItem(
    el.inspectorThreatBreakdown,
    "Conductivity",
    `${detailCell.terrain_conductivity.toFixed(2)}x`
  );
  if (detailCell.is_origin_source) {
    appendBreakdownItem(
      el.inspectorThreatBreakdown,
      "Origin (t=0)",
      detailCell.initial_source_threat.toFixed(2)
    );
  }
  if (detailCell.clipped_amount > 0) {
    appendBreakdownItem(
      el.inspectorThreatBreakdown,
      "Clipped",
      `-${detailCell.clipped_amount.toFixed(2)}`
    );
  }
  el.inspectorThreatBreakdown.hidden = false;
}

/**
 * Select a cell on the map and update the Cell Inspector panel safely.
 */
function selectCell(x, y, { focus = false } = {}) {
  const terrainData = state.currentTerrain;
  if (!terrainData || !terrainData.grid[y] || !terrainData.grid[y][x]) {
    return;
  }

  const cell = terrainData.grid[y][x];
  state.selectedCoord = { x, y };
  highlightCell(x, y, { focus });
  syncShortcutSelection(x, y);

  el.inspectorCoords.textContent = `(${cell.x}, ${cell.y})`;

  const site = getSiteMetadata(terrainData, cell.x, cell.y);
  if (site) {
    el.inspectorSiteBadge.textContent = site.label;
    el.inspectorSiteBadge.className = `site-badge ${
      site.kind === "base" ? "is-base" : "is-extraction"
    }`;
    el.inspectorSiteBadge.hidden = false;
  } else {
    el.inspectorSiteBadge.textContent = "";
    el.inspectorSiteBadge.hidden = true;
  }

  el.inspectorTerrain.textContent = formatTerrainLabel(cell.terrain_type);
  el.inspectorTerrainSwatch.style.backgroundColor = getTerrainColor(cell.terrain_type);
  el.inspectorTerrainSwatch.hidden = false;

  const spiceText = `${cell.spice_density.toFixed(1)} / 100`;
  el.inspectorSpice.textContent = spiceText;
  el.inspectorSpiceBar.style.width = `${cell.spice_density}%`;
  el.inspectorSpiceMeter.setAttribute("aria-valuenow", String(cell.spice_density));
  el.inspectorSpiceMeter.setAttribute("aria-valuetext", spiceText);

  el.inspectorCost.textContent = cell.traversal_cost.toFixed(1);
  el.inspectorSeismic.textContent = cell.seismic_activity.toFixed(2);

  updateInspectorThreat(
    cell.x,
    cell.y,
    state.viewMode === "threat" ? "Loading threat…" : "Select Threat view"
  );
}

/**
 * Create a single accessible shortcut button using safe DOM methods.
 */
function createShortcutButton(title, detail, x, y) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "shortcut-btn";
  button.setAttribute("data-shortcut-x", String(x));
  button.setAttribute("data-shortcut-y", String(y));
  button.setAttribute("aria-pressed", "false");

  const titleSpan = document.createElement("span");
  titleSpan.textContent = title;

  const detailSpan = document.createElement("span");
  detailSpan.className = "shortcut-detail";
  detailSpan.textContent = detail;

  button.appendChild(titleSpan);
  button.appendChild(detailSpan);
  button.addEventListener("click", () => selectCell(x, y, { focus: true }));
  return button;
}

/**
 * Populate the Map Summary panel and location shortcut buttons.
 */
function updateSummary(terrainData) {
  el.headerSeed.textContent = String(terrainData.seed);
  el.summaryGeneratorVersion.textContent = terrainData.generator_version || "—";
  el.summaryNumpyVersion.textContent = terrainData.numpy_version || "—";

  const summary = terrainData.terrain_summary || {};
  el.countOpenDesert.textContent = String(summary.open_desert ?? "—");
  el.countDunes.textContent = String(summary.dunes ?? "—");
  el.countRocky.textContent = String(summary.rocky ?? "—");
  el.countHazardous.textContent = String(summary.hazardous ?? "—");

  el.siteShortcuts.replaceChildren();

  if (terrainData.base_camp) {
    const base = terrainData.base_camp;
    el.siteShortcuts.appendChild(
      createShortcutButton(
        `B · ${base.name || "Base Camp"}`,
        `(${base.x}, ${base.y})`,
        base.x,
        base.y
      )
    );
  }

  if (Array.isArray(terrainData.extraction_sites)) {
    terrainData.extraction_sites.forEach((site, index) => {
      el.siteShortcuts.appendChild(
        createShortcutButton(
          `S${index + 1} · ${site.id}`,
          `(${site.x}, ${site.y}) · ${site.spice_density.toFixed(1)}`,
          site.x,
          site.y
        )
      );
    });
  }
}

/**
 * Render the Current and Forecast timeline pills from state.threatData.
 */
function renderTimeline() {
  el.threatTimeline.replaceChildren();

  const threatData = state.threatData;
  if (!threatData || threatData.seed !== state.currentTerrain?.seed) {
    return;
  }

  const currentPill = document.createElement("button");
  currentPill.type = "button";
  currentPill.className = "timeline-pill";
  currentPill.textContent = `Current (t=${threatData.current.step})`;
  const currentActive = state.threatViewIndex === -1;
  currentPill.classList.toggle("is-active", currentActive);
  currentPill.setAttribute("aria-pressed", String(currentActive));
  currentPill.addEventListener("click", () => selectThreatTimeline(-1));
  el.threatTimeline.appendChild(currentPill);

  threatData.forecast.forEach((entry, index) => {
    const pill = document.createElement("button");
    pill.type = "button";
    pill.className = "timeline-pill is-forecast";
    pill.textContent = `Forecast t=${entry.step}`;
    const isActive = state.threatViewIndex === index;
    pill.classList.toggle("is-active", isActive);
    pill.setAttribute("aria-pressed", String(isActive));
    pill.addEventListener("click", () => selectThreatTimeline(index));
    el.threatTimeline.appendChild(pill);
  });
}

/**
 * Update the Threat Summary panel and Forecast Banner to match the active timestep.
 */
function updateThreatSummary() {
  const snapshot = getActiveThreatSnapshot();
  if (!snapshot) {
    el.threatSummaryPanel.hidden = true;
    el.forecastBanner.hidden = true;
    return;
  }

  const { summary, isForecast, step } = snapshot;
  el.threatSummaryPanel.hidden = false;
  el.threatSummaryStep.textContent = isForecast ? `Forecast t=${step}` : `Current t=${step}`;
  el.countThreatSafe.textContent = String(summary.zone_summary.safe);
  el.countThreatCaution.textContent = String(summary.zone_summary.caution);
  el.countThreatDanger.textContent = String(summary.zone_summary.danger);
  el.threatPeakValue.textContent = summary.peak_threat.toFixed(2);
  el.threatMeanValue.textContent = summary.mean_threat.toFixed(2);
  el.threatDisclaimer.textContent = state.threatData.disclaimer || "";

  if (summary.peak_cell) {
    el.jumpPeakBtn.hidden = false;
    el.jumpPeakDetail.textContent = `(${summary.peak_cell.x}, ${summary.peak_cell.y}) · ${summary.peak_cell.threat_level.toFixed(2)}`;
    el.jumpPeakBtn.onclick = () =>
      selectCell(summary.peak_cell.x, summary.peak_cell.y, { focus: true });
  } else {
    el.jumpPeakBtn.hidden = true;
    el.jumpPeakBtn.onclick = null;
  }

  if (isForecast && state.viewMode === "threat") {
    el.forecastBannerText.textContent = `Simulated Forecast — Step t=${step} (not current state; select Current for cell explanations).`;
    el.forecastBanner.hidden = false;
  } else {
    el.forecastBanner.hidden = true;
  }

  updatePlannerForecastNotice();
}

/**
 * Keep the SVG map, timeline pills, summary card, forecast banner, and inspector
 * synchronized on the exact same threat timestep.
 */
function syncThreatViews() {
  const snapshot = getActiveThreatSnapshot();
  if (snapshot) {
    renderThreat(snapshot.gridValues, snapshot.thresholds, {
      isForecast: Boolean(snapshot.isForecast),
    });
  } else {
    clearThreat();
  }

  renderTimeline();
  updateThreatSummary();

  if (state.selectedCoord) {
    updateInspectorThreat(
      state.selectedCoord.x,
      state.selectedCoord.y,
      state.viewMode === "threat" ? "Loading threat…" : "Select Threat view"
    );
  }
}

/**
 * Immediately wipe all threat state so stale seed results are never displayed.
 */
function resetThreatState(placeholderMessage = "Select Threat view") {
  state.latestThreatRequestId += 1;
  if (state.activeThreatController) {
    state.activeThreatController.abort();
    state.activeThreatController = null;
  }

  state.threatData = null;
  state.threatStep = DEFAULT_THREAT_STEP;
  state.threatViewIndex = -1;
  el.threatStepInput.value = String(DEFAULT_THREAT_STEP);

  clearThreat();
  el.threatTimeline.replaceChildren();
  el.threatSummaryPanel.hidden = true;
  el.forecastBanner.hidden = true;

  if (state.selectedCoord) {
    updateInspectorThreat(state.selectedCoord.x, state.selectedCoord.y, placeholderMessage);
  } else {
    el.inspectorThreat.textContent = placeholderMessage;
    el.inspectorThreat.className = "muted-value";
    el.inspectorThreatZone.hidden = true;
    el.inspectorThreatDetails.hidden = true;
  }
}

function selectThreatTimeline(viewIndex) {
  if (!state.threatData) {
    return;
  }
  state.threatViewIndex = viewIndex;
  syncThreatViews();
}

function syncLegendForMode(mode) {
  const isSurvival = state.appMode === "survival";
  if (el.terrainLegend) {
    el.terrainLegend.hidden = isSurvival || mode === "spice";
  }
  if (el.missionSitesLegend) {
    el.missionSitesLegend.hidden = isSurvival;
  }
  if (el.spiceLegend) {
    el.spiceLegend.hidden = isSurvival || mode === "terrain" || mode === "threat";
  }
  if (el.threatLegend) {
    el.threatLegend.hidden = isSurvival || mode !== "threat";
  }
  if (el.survivalLegend) {
    el.survivalLegend.hidden = !isSurvival;
  }
}

/**
 * Update active visualization mode, button aria-pressed states, toolbar, and legend.
 */
function applyViewMode(nextMode) {
  state.viewMode = nextMode;

  for (const button of el.viewButtons) {
    const isActive = button.getAttribute("data-view-mode") === nextMode;
    button.classList.toggle("is-active", isActive);
    button.setAttribute("aria-pressed", String(isActive));
  }

  el.threatToolbar.hidden = nextMode !== "threat";
  syncLegendForMode(nextMode);

  if (state.currentTerrain) {
    setViewMode(nextMode);
  }

  if (nextMode === "threat") {
    const hasMatchingThreat =
      state.threatData &&
      state.currentTerrain &&
      state.threatData.seed === state.currentTerrain.seed;
    if (hasMatchingThreat) {
      syncThreatViews();
    } else if (state.currentTerrain) {
      loadThreat({
        seed: state.currentTerrain.seed,
        step: state.threatStep,
        forecastSteps: state.forecastSteps,
      });
    }
  } else {
    el.forecastBanner.hidden = true;
  }

  updatePlannerForecastNotice();
}

/**
 * Validate step, forecast length, and combined horizon before fetching /api/threat.
 */
function validateThreatControls(rawStep, rawForecastSteps) {
  const stepResult = parseIntInput("Step", rawStep, 0, MAX_SIM_STEP);
  if (!stepResult.valid) {
    return stepResult;
  }

  const forecastResult = parseIntInput(
    "Forecast steps",
    rawForecastSteps,
    1,
    MAX_FORECAST_STEPS
  );
  if (!forecastResult.valid) {
    return forecastResult;
  }

  if (stepResult.value + forecastResult.value > MAX_SIM_STEP) {
    return {
      valid: false,
      error: `step + forecast_steps must not exceed ${MAX_SIM_STEP} (got ${stepResult.value} + ${forecastResult.value} = ${stepResult.value + forecastResult.value}).`,
    };
  }

  return {
    valid: true,
    step: stepResult.value,
    forecastSteps: forecastResult.value,
  };
}

/**
 * Fetch threat simulation data for the active seed while cancelling stale requests.
 */
async function loadThreat({ seed, step, forecastSteps }) {
  const requestId = ++state.latestThreatRequestId;
  if (state.activeThreatController) {
    state.activeThreatController.abort();
  }

  const controller = new AbortController();
  state.activeThreatController = controller;

  clearError();
  setLoading(true, "Running threat simulation…");
  setStatus("Simulating…");

  try {
    const payload = await fetchThreat({ seed, step, forecastSteps }, { signal: controller.signal });

    if (
      requestId !== state.latestThreatRequestId ||
      !state.currentTerrain ||
      payload.seed !== state.currentTerrain.seed
    ) {
      return;
    }

    state.threatData = payload;
    state.threatStep = payload.parameters.step;
    state.forecastSteps = payload.parameters.forecast_steps;
    state.threatViewIndex = -1;

    el.threatStepInput.value = String(state.threatStep);
    el.threatForecastInput.value = String(state.forecastSteps);

    setStatus("Connected");
    syncThreatViews();
    logEvent(
      "info",
      `Seismic threat simulated at t=${payload.step} (peak ${Number(payload.current?.summary?.peak_threat ?? 0).toFixed(1)}).`
    );
    updateCommandOverviewAndEngines();

    // Keep extraction planner threat exposure synced with the active current step (max 49).
    if (state.threatStep <= MAX_PLANNER_STEP) {
      loadExtractionPlan({
        seed: payload.seed,
        step: state.threatStep,
        waterBudget: state.planConstraints.waterBudget,
        maxThreat: state.planConstraints.maxThreat,
        minSpice: state.planConstraints.minSpice,
      });
    }

    // Refresh counterfactual comparison only when step + waitSteps stays within horizon.
    // Never display old comparison data as if it belonged to the new timestep.
    if (state.threatStep + state.waitSteps <= MAX_PLANNER_STEP) {
      loadScenarioComparison({
        seed: payload.seed,
        step: state.threatStep,
        waitSteps: state.waitSteps,
        waterBudget: state.planConstraints.waterBudget,
        maxThreat: state.planConstraints.maxThreat,
        minSpice: state.planConstraints.minSpice,
      });
    } else {
      const msg = `Comparison unavailable at step t=${state.threatStep} with wait_steps=${state.waitSteps}: step + wait_steps must not exceed ${MAX_PLANNER_STEP}.`;
      markComparisonOutdated(msg, state.threatStep);
      showError(msg);
    }
  } catch (error) {
    if (error?.name === "AbortError" || requestId !== state.latestThreatRequestId) {
      return;
    }

    setStatus("Error");
    showError(error instanceof Error ? error.message : "Failed to run threat simulation.");
  } finally {
    if (requestId === state.latestThreatRequestId) {
      setLoading(false);
      state.activeThreatController = null;
    }
  }
}

/**
 * Show a subtle note whenever Threat mode previews a forecast pill, so users know
 * the extraction plan always reflects the current simulation step.
 */
function updatePlannerForecastNotice() {
  if (!el.plannerForecastNotice) {
    return;
  }

  const snapshot = getActiveThreatSnapshot();
  const isPreviewingForecast =
    state.viewMode === "threat" && snapshot && snapshot.isForecast && state.planData;

  if (isPreviewingForecast) {
    el.plannerForecastNotice.textContent = `Plan reflects current simulation step t=${state.planData.step}, not the forecast preview (t=${snapshot.step}).`;
    el.plannerForecastNotice.hidden = false;
  } else {
    el.plannerForecastNotice.textContent = "";
    el.plannerForecastNotice.hidden = true;
  }
}

/**
 * Scroll smoothly to the map and select a specific cell.
 */
function focusSiteOnMap(x, y) {
  selectCell(x, y, { focus: true });
  el.svg?.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

/**
 * Immediately clear extraction planner cards, recommendation banner, and map halo.
 */
function resetExtractionPlan(message = "Loading extraction recommendations…") {
  state.latestPlanRequestId += 1;
  if (state.activePlanController) {
    state.activePlanController.abort();
    state.activePlanController = null;
  }

  state.planData = null;
  clearRecommendedSite();
  el.rankedSitesGrid.replaceChildren();
  el.plannerForecastNotice.hidden = true;

  el.plannerRecommendation.className = "recommendation-banner is-loading";
  el.plannerRecBadge.textContent = "Loading";
  el.plannerRecTitle.textContent = message;
  el.plannerRecReason.textContent = "";
  el.plannerFocusRecBtn.hidden = true;
  el.plannerFocusRecBtn.onclick = null;
}

function createMetricItem(label, value, isNegative = false) {
  const item = document.createElement("div");
  item.className = "site-metric-item";

  const labelEl = document.createElement("span");
  labelEl.textContent = label;

  const valueEl = document.createElement("strong");
  valueEl.textContent = value;
  if (isNegative) {
    valueEl.className = "is-negative";
  }

  item.appendChild(labelEl);
  item.appendChild(valueEl);
  return item;
}

function createScoreChip(label, value) {
  const chip = document.createElement("div");
  chip.className = "score-chip";

  const labelEl = document.createElement("span");
  labelEl.textContent = label;

  const valueEl = document.createElement("strong");
  valueEl.textContent = value;

  chip.appendChild(labelEl);
  chip.appendChild(valueEl);
  return chip;
}

/**
 * Build one accessible ranked site card strictly from backend API fields.
 */
function createSiteCard(site, recommendedId, topScore) {
  const isRecommended = recommendedId !== null && site.id === recommendedId;
  const card = document.createElement("article");
  card.className = "site-card";
  if (isRecommended) {
    card.classList.add("is-recommended");
  } else if (!site.feasible) {
    card.classList.add("is-infeasible");
  }

  const top = document.createElement("div");
  top.className = "site-card-top";

  const idGroup = document.createElement("div");
  idGroup.className = "site-card-id";

  const title = document.createElement("div");
  title.className = "site-card-title";
  const rankPill = document.createElement("span");
  rankPill.className = "rank-pill";
  rankPill.textContent = `#${site.rank}`;
  const nameSpan = document.createElement("span");
  nameSpan.textContent = site.id;
  title.appendChild(rankPill);
  title.appendChild(nameSpan);

  const meta = document.createElement("span");
  meta.className = "site-card-meta";
  meta.textContent = `(${site.x}, ${site.y}) · ${formatTerrainLabel(site.terrain_type)}`;

  idGroup.appendChild(title);
  idGroup.appendChild(meta);

  const badgeGroup = document.createElement("div");
  badgeGroup.className = "status-badge-group";

  const feasBadge = document.createElement("span");
  feasBadge.className = `feasibility-badge ${
    site.feasible ? "is-feasible" : "is-infeasible"
  }`;
  feasBadge.textContent = isRecommended
    ? "Recommended"
    : site.feasible
      ? "Feasible"
      : "Infeasible";
  badgeGroup.appendChild(feasBadge);

  const zoneBadge = document.createElement("span");
  zoneBadge.className = `zone-badge is-${site.metrics.threat_zone}`;
  zoneBadge.textContent = formatThreatZone(site.metrics.threat_zone);
  badgeGroup.appendChild(zoneBadge);

  top.appendChild(idGroup);
  top.appendChild(badgeGroup);
  card.appendChild(top);

  // Score row displays exact backend score and optional difference vs #1.
  const scoreRow = document.createElement("div");
  scoreRow.className = "site-card-score-row";

  const scoreValue = document.createElement("span");
  scoreValue.className = "site-card-score-value";
  scoreValue.textContent = `${site.scores.total_score.toFixed(2)} pts`;

  const scoreDelta = document.createElement("span");
  scoreDelta.className = "site-card-score-delta";
  if (site.rank === 1 && site.feasible) {
    scoreDelta.textContent = "Top feasible";
  } else if (typeof topScore === "number") {
    const diff = site.scores.total_score - topScore;
    scoreDelta.textContent = `${diff >= 0 ? "+" : ""}${diff.toFixed(2)} vs. #1`;
  } else {
    scoreDelta.textContent = "Weighted score";
  }
  scoreRow.appendChild(scoreValue);
  scoreRow.appendChild(scoreDelta);
  card.appendChild(scoreRow);

  const contrib = site.scores.weighted_contributions;
  const chips = document.createElement("div");
  chips.className = "score-chips";
  chips.appendChild(createScoreChip("Yield", `+${contrib.yield.toFixed(2)}`));
  chips.appendChild(createScoreChip("Safety", `+${contrib.safety.toFixed(2)}`));
  chips.appendChild(createScoreChip("Travel", `+${contrib.travel.toFixed(2)}`));
  chips.appendChild(createScoreChip("Water", `+${contrib.water.toFixed(2)}`));
  card.appendChild(chips);

  const metricsGrid = document.createElement("div");
  metricsGrid.className = "site-metrics-grid";
  metricsGrid.appendChild(
    createMetricItem(
      "Expected Yield",
      `${site.metrics.expected_yield.toFixed(1)} (${site.metrics.spice_density.toFixed(1)}%)`
    )
  );
  metricsGrid.appendChild(
    createMetricItem("Threat Exposure", `${site.metrics.threat_level.toFixed(2)} / 100`)
  );
  metricsGrid.appendChild(
    createMetricItem(
      "Round-Trip Travel",
      `${site.metrics.round_trip_travel_cost.toFixed(1)} (d=${site.metrics.manhattan_distance})`
    )
  );
  metricsGrid.appendChild(
    createMetricItem("Est. Water", `${site.metrics.estimated_water.toFixed(1)} L`)
  );
  metricsGrid.appendChild(
    createMetricItem(
      "Remaining Water",
      `${site.metrics.water_remaining.toFixed(1)} L`,
      site.metrics.water_remaining < 0
    )
  );
  metricsGrid.appendChild(
    createMetricItem("Avg Corridor Cost", site.metrics.avg_corridor_cost.toFixed(2))
  );
  card.appendChild(metricsGrid);

  if (site.metrics.hazardous_corridor_cells > 0) {
    const hazardWarn = document.createElement("div");
    hazardWarn.className = "corridor-warning";
    const noun = site.metrics.hazardous_corridor_cells === 1 ? "cell" : "cells";
    hazardWarn.textContent = `Corridor crosses ${site.metrics.hazardous_corridor_cells} hazardous ${noun} (not an A* safe route).`;
    card.appendChild(hazardWarn);
  }

  if (!site.feasible && Array.isArray(site.infeasibility_reasons) && site.infeasibility_reasons.length > 0) {
    const list = document.createElement("ul");
    list.className = "infeasibility-list";
    for (const reason of site.infeasibility_reasons) {
      const li = document.createElement("li");
      li.textContent = reason;
      list.appendChild(li);
    }
    card.appendChild(list);
  }

  const explanation = document.createElement("p");
  explanation.className = "site-card-explanation";
  explanation.textContent = site.explanation || "";
  card.appendChild(explanation);

  const footer = document.createElement("div");
  footer.className = "site-card-footer";
  const focusBtn = document.createElement("button");
  focusBtn.type = "button";
  focusBtn.className = "btn btn-secondary btn-compact";
  focusBtn.textContent = "Focus on Map";
  focusBtn.addEventListener("click", () => focusSiteOnMap(site.x, site.y));
  footer.appendChild(focusBtn);
  card.appendChild(footer);

  return card;
}

/**
 * Render the recommendation banner, ranked cards, disclaimer, and map halo ring.
 */
function renderExtractionPlan(plan) {
  if (!plan || !state.currentTerrain || plan.seed !== state.currentTerrain.seed) {
    return;
  }

  // Sync constraint inputs from backend response (single source of truth).
  el.plannerWaterInput.value = String(plan.constraints.water_budget);
  el.plannerThreatInput.value = String(plan.constraints.max_threat);
  el.plannerSpiceInput.value = String(plan.constraints.min_spice);

  const recommended = plan.recommended_site;
  if (recommended) {
    el.plannerRecommendation.className = "recommendation-banner is-recommended";
    el.plannerRecBadge.textContent = "Recommended";
    el.plannerRecTitle.textContent = `${recommended.id} · (${recommended.x}, ${recommended.y}) · ${formatTerrainLabel(recommended.terrain_type)} · Score ${recommended.scores.total_score.toFixed(2)}`;
    el.plannerFocusRecBtn.hidden = false;
    el.plannerFocusRecBtn.onclick = () => focusSiteOnMap(recommended.x, recommended.y);
    setRecommendedSite({ x: recommended.x, y: recommended.y });
  } else {
    el.plannerRecommendation.className = "recommendation-banner is-none";
    el.plannerRecBadge.textContent = "No Deployment Recommended";
    el.plannerRecTitle.textContent = "No feasible extraction site for current constraints";
    el.plannerFocusRecBtn.hidden = true;
    el.plannerFocusRecBtn.onclick = null;
    clearRecommendedSite();
  }
  el.plannerRecReason.textContent = plan.recommendation_reason || "";

  el.rankedSitesGrid.replaceChildren();
  const topScore =
    plan.ranked_sites.length > 0 ? plan.ranked_sites[0].scores.total_score : null;
  const recommendedId = recommended ? recommended.id : null;
  for (const site of plan.ranked_sites) {
    el.rankedSitesGrid.appendChild(createSiteCard(site, recommendedId, topScore));
  }

  el.plannerDisclaimer.textContent = plan.disclaimer || "";
  el.plannerVersion.textContent = `Planner v${plan.planner_version || "—"} · Step t=${plan.step}`;
  updatePlannerForecastNotice();
}

/**
 * Fetch deterministic extraction rankings from GET /api/extraction/plan while
 * cancelling any stale in-flight request.
 */
async function loadExtractionPlan({ seed, step = 0, waterBudget, maxThreat, minSpice } = {}) {
  const requestId = ++state.latestPlanRequestId;
  if (state.activePlanController) {
    state.activePlanController.abort();
  }

  const controller = new AbortController();
  state.activePlanController = controller;

  try {
    const plan = await fetchExtractionPlan(
      { seed, step, waterBudget, maxThreat, minSpice },
      { signal: controller.signal }
    );

    if (
      requestId !== state.latestPlanRequestId ||
      !state.currentTerrain ||
      plan.seed !== state.currentTerrain.seed
    ) {
      return;
    }

    state.planData = plan;
    state.planConstraints = {
      waterBudget: plan.constraints.water_budget,
      maxThreat: plan.constraints.max_threat,
      minSpice: plan.constraints.min_spice,
    };
    renderExtractionPlan(plan);
    logEvent(
      plan.recommended_site ? "success" : "warn",
      plan.recommended_site
        ? `Extraction plan ready: ${plan.recommended_site} recommended.`
        : "Extraction plan: no site meets current constraints."
    );
    updateCommandOverviewAndEngines();
  } catch (error) {
    if (error?.name === "AbortError" || requestId !== state.latestPlanRequestId) {
      return;
    }

    showError(error instanceof Error ? error.message : "Failed to load extraction plan.");
    if (!state.planData) {
      el.plannerRecBadge.textContent = "Error";
      el.plannerRecTitle.textContent = "Unable to load extraction recommendations";
      el.plannerRecReason.textContent = "Check the error banner above and try updating the plan.";
    }
  } finally {
    if (requestId === state.latestPlanRequestId) {
      state.activePlanController = null;
    }
  }
}

/**
 * Immediately clear counterfactual comparison cards, charts, and banner on seed changes.
 */
function resetComparison(message = "Evaluating mission strategies…") {
  state.latestComparisonRequestId += 1;
  if (state.activeComparisonController) {
    state.activeComparisonController.abort();
    state.activeComparisonController = null;
  }

  state.comparisonData = null;
  el.comparisonCardsGrid.replaceChildren();
  clearComparisonCharts(el.comparisonChartsGrid);

  el.comparisonBanner.className = "recommendation-banner is-loading";
  el.comparisonRecBadge.textContent = "Loading";
  el.comparisonRecTitle.textContent = message;
  el.comparisonRecReason.textContent = "";
  el.compStepLabel.textContent = "t=0";
  el.compStandbyLabel.textContent = "—";
  el.compBudgetLabel.textContent = "—";
  el.compMaxThreatLabel.textContent = "—";
  el.compMinSpiceLabel.textContent = "—";
}

/**
 * Mark the comparison panel explicitly unavailable/outdated when step + waitSteps
 * exceeds the supported simulation horizon, without altering waitSteps or showing
 * stale scenario cards as if they reflected the new timestep.
 */
function markComparisonOutdated(message, currentStep) {
  state.latestComparisonRequestId += 1;
  if (state.activeComparisonController) {
    state.activeComparisonController.abort();
    state.activeComparisonController = null;
  }

  state.comparisonData = null;
  el.comparisonCardsGrid.replaceChildren();
  clearComparisonCharts(el.comparisonChartsGrid);

  el.comparisonBanner.className = "recommendation-banner is-none";
  el.comparisonRecBadge.textContent = "Outdated / Unavailable";
  el.comparisonRecTitle.textContent = `Comparison unavailable for step t=${currentStep}`;
  el.comparisonRecReason.textContent = message;
  el.compStepLabel.textContent = `t=${currentStep}`;
  el.compWaitLabel.textContent = `${state.waitSteps} step${state.waitSteps === 1 ? "" : "s"}`;
  el.compStandbyLabel.textContent = "—";
}

/**
 * Update dependent panels to a clear retry state when loading terrain for a new
 * seed fails after those panels were cleared.
 */
function markDependentPanelsRetry(errorMessage) {
  if (state.viewMode === "threat" && !state.threatData) {
    updateInspectorThreat(
      state.selectedCoord?.x ?? 0,
      state.selectedCoord?.y ?? 0,
      "Retry loading seed"
    );
  }

  if (!state.planData) {
    el.plannerRecommendation.className = "recommendation-banner is-none";
    el.plannerRecBadge.textContent = "Load Failed";
    el.plannerRecTitle.textContent = "Extraction plan unavailable — retry loading seed";
    el.plannerRecReason.textContent = errorMessage;
  }

  if (!state.comparisonData) {
    el.comparisonBanner.className = "recommendation-banner is-none";
    el.comparisonRecBadge.textContent = "Load Failed";
    el.comparisonRecTitle.textContent = "Mission comparison unavailable — retry loading seed";
    el.comparisonRecReason.textContent = errorMessage;
  }

  if (!state.survivalData) {
    el.survivalHazardBadge.className = "zone-badge is-danger";
    el.survivalHazardBadge.textContent = "Load Failed";
    el.survivalDecisionBadge.className = "decision-badge is-stay";
    el.survivalDecisionBadge.textContent = "RETRY";
    el.survivalDecisionReason.textContent = errorMessage;
    el.survivalWaterStatus.className = "zone-badge is-danger";
    el.survivalWaterStatus.textContent = "Load Failed";
    if (el.survivalHelpList) {
      const msg = document.createElement("p");
      msg.className = "muted-value";
      msg.textContent = errorMessage;
      el.survivalHelpList.replaceChildren(msg);
    }
  }
}

function createDeltaPill(label, value, unit = "") {
  const pill = document.createElement("span");
  pill.className = "delta-pill";
  const sign = value > 0 ? "+" : "";
  pill.textContent = `${label} ${sign}${value}${unit}`;
  return pill;
}

/**
 * Format an outcome label cleanly from backend scenario outcome enum.
 */
function formatScenarioOutcome(outcome) {
  switch (outcome) {
    case "viable_optimal":
      return { text: "Optimal", css: "is-optimal" };
    case "viable_alternative":
      return { text: "Viable", css: "is-alternative" };
    case "unavailable":
      return { text: "Unavailable", css: "is-unavailable" };
    default:
      return { text: "Infeasible", css: "is-infeasible" };
  }
}

/**
 * Build one accessible counterfactual scenario card strictly from backend API fields.
 */
function createScenarioCard(scenario) {
  const card = document.createElement("article");
  card.className = "scenario-card";
  if (scenario.outcome === "viable_optimal") {
    card.classList.add("is-optimal");
  } else if (scenario.outcome === "infeasible") {
    card.classList.add("is-infeasible");
  } else if (scenario.outcome === "unavailable") {
    card.classList.add("is-unavailable");
  }

  const top = document.createElement("div");
  top.className = "site-card-top";

  const idGroup = document.createElement("div");
  idGroup.className = "site-card-id";

  const title = document.createElement("div");
  title.className = "site-card-title";
  const rankPill = document.createElement("span");
  rankPill.className = "rank-pill";
  rankPill.textContent = `#${scenario.rank}`;
  const nameSpan = document.createElement("span");
  nameSpan.textContent = scenario.label;
  title.appendChild(rankPill);
  title.appendChild(nameSpan);

  const meta = document.createElement("span");
  meta.className = "site-card-meta";
  if (scenario.target_site) {
    const t = scenario.target_site;
    meta.textContent = `${t.id} (${t.x}, ${t.y}) · ${formatTerrainLabel(t.terrain_type)} · t=${scenario.step}`;
  } else {
    meta.textContent = `No target site · t=${scenario.step}`;
  }
  idGroup.appendChild(title);
  idGroup.appendChild(meta);

  const badgeGroup = document.createElement("div");
  badgeGroup.className = "status-badge-group";

  const outcomeInfo = formatScenarioOutcome(scenario.outcome);
  const outcomeBadge = document.createElement("span");
  outcomeBadge.className = `outcome-badge ${outcomeInfo.css}`;
  outcomeBadge.textContent = outcomeInfo.text;
  badgeGroup.appendChild(outcomeBadge);

  if (scenario.strategy === "wait" && scenario.threat_trend) {
    const trendBadge = document.createElement("span");
    trendBadge.className = `trend-badge is-${scenario.threat_trend}`;
    const deltaVal = scenario.threat_change ?? 0;
    const sign = deltaVal > 0 ? "+" : "";
    trendBadge.textContent = `Threat ${scenario.threat_trend} (${sign}${Number(deltaVal).toFixed(2)})`;
    badgeGroup.appendChild(trendBadge);
  }

  top.appendChild(idGroup);
  top.appendChild(badgeGroup);
  card.appendChild(top);

  if (scenario.available && scenario.scores && scenario.metrics) {
    const scoreRow = document.createElement("div");
    scoreRow.className = "site-card-score-row";

    const scoreVal = document.createElement("span");
    scoreVal.className = "site-card-score-value";
    scoreVal.textContent = `${scenario.scores.total_score.toFixed(2)} pts`;

    const scoreDelta = document.createElement("span");
    scoreDelta.className = "site-card-score-delta";
    if (scenario.strategy === "extract_now") {
      scoreDelta.textContent = "Baseline";
    } else if (scenario.deltas_vs_extract_now) {
      const sd = scenario.deltas_vs_extract_now.score_delta;
      scoreDelta.textContent = `${sd > 0 ? "+" : ""}${sd.toFixed(2)} vs. Now`;
    }
    scoreRow.appendChild(scoreVal);
    scoreRow.appendChild(scoreDelta);
    card.appendChild(scoreRow);

    const metricsGrid = document.createElement("div");
    metricsGrid.className = "site-metrics-grid";
    metricsGrid.appendChild(
      createMetricItem("Expected Yield", scenario.metrics.expected_yield.toFixed(2))
    );
    metricsGrid.appendChild(
      createMetricItem("Threat Exposure", `${scenario.metrics.threat_level.toFixed(2)} / 100`)
    );
    const waterLabel =
      scenario.wait_standby_water > 0
        ? `${scenario.metrics.estimated_water.toFixed(2)} L (+${scenario.wait_standby_water.toFixed(1)} L standby)`
        : `${scenario.metrics.estimated_water.toFixed(2)} L`;
    metricsGrid.appendChild(createMetricItem("Est. Water", waterLabel));
    metricsGrid.appendChild(
      createMetricItem(
        "Remaining Water",
        `${scenario.metrics.water_remaining.toFixed(2)} L`,
        scenario.metrics.water_remaining < 0
      )
    );
    metricsGrid.appendChild(
      createMetricItem("Travel Cost", scenario.metrics.round_trip_travel_cost.toFixed(2))
    );
    metricsGrid.appendChild(
      createMetricItem(
        "Efficiency",
        scenario.resource_efficiency !== null
          ? `${scenario.resource_efficiency.toFixed(3)} / L`
          : "—"
      )
    );
    card.appendChild(metricsGrid);

    if (scenario.strategy !== "extract_now" && scenario.deltas_vs_extract_now) {
      const d = scenario.deltas_vs_extract_now;
      const strip = document.createElement("div");
      strip.className = "delta-strip";
      strip.appendChild(createDeltaPill("Yield Δ", d.yield_delta.toFixed(1)));
      strip.appendChild(createDeltaPill("Water Δ", d.water_delta.toFixed(1), " L"));
      strip.appendChild(createDeltaPill("Travel Δ", d.travel_delta.toFixed(1)));
      strip.appendChild(createDeltaPill("Threat Δ", d.threat_delta.toFixed(2)));
      card.appendChild(strip);
    }
  }

  if (
    !scenario.feasible &&
    Array.isArray(scenario.infeasibility_reasons) &&
    scenario.infeasibility_reasons.length > 0
  ) {
    const list = document.createElement("ul");
    list.className = "infeasibility-list";
    for (const reason of scenario.infeasibility_reasons) {
      const li = document.createElement("li");
      li.textContent = reason;
      list.appendChild(li);
    }
    card.appendChild(list);
  }

  const explanation = document.createElement("p");
  explanation.className = "site-card-explanation";
  explanation.textContent = scenario.explanation || "";
  card.appendChild(explanation);

  if (scenario.target_site) {
    const footer = document.createElement("div");
    footer.className = "site-card-footer";
    const focusBtn = document.createElement("button");
    focusBtn.type = "button";
    focusBtn.className = "btn btn-secondary btn-compact";
    focusBtn.textContent = "Focus Target on Map";
    focusBtn.addEventListener("click", () =>
      focusSiteOnMap(scenario.target_site.x, scenario.target_site.y)
    );
    footer.appendChild(focusBtn);
    card.appendChild(footer);
  }

  return card;
}

/**
 * Render the counterfactual comparison banner, 3 scenario cards (in exact API order),
 * and separate-scale pure SVG/CSS charts.
 */
function renderScenarioComparison(data) {
  if (!data || !state.currentTerrain || data.seed !== state.currentTerrain.seed) {
    return;
  }

  el.comparisonWaitInput.value = String(data.wait_steps);
  el.compStepLabel.textContent = `t=${data.starting_step}`;
  el.compWaitLabel.textContent = `${data.wait_steps} step${data.wait_steps === 1 ? "" : "s"}`;
  el.compStandbyLabel.textContent = `${data.assumptions.wait_standby_water.toFixed(1)} L (${data.assumptions.wait_water_per_step.toFixed(1)} L/step)`;
  el.compBudgetLabel.textContent = `${data.constraints.water_budget.toFixed(1)} L`;
  el.compMaxThreatLabel.textContent = String(data.constraints.max_threat);
  el.compMinSpiceLabel.textContent = String(data.constraints.min_spice);

  const winner = data.scenarios.find(
    (item) => item.strategy === data.recommended_strategy
  );
  if (winner) {
    el.comparisonBanner.className = "recommendation-banner is-recommended";
    el.comparisonRecBadge.textContent = "Recommended Strategy";
    const sitePart = winner.target_site
      ? ` · ${winner.target_site.id} (${winner.target_site.x}, ${winner.target_site.y})`
      : "";
    el.comparisonRecTitle.textContent = `${winner.label}${sitePart} · Score ${winner.scores.total_score.toFixed(2)}`;
  } else {
    el.comparisonBanner.className = "recommendation-banner is-none";
    el.comparisonRecBadge.textContent = "No Viable Strategy";
    el.comparisonRecTitle.textContent = "Holding deployment is recommended";
  }
  el.comparisonRecReason.textContent = data.recommendation_reason || "";

  // Preserve the exact scenario order returned by the backend API.
  el.comparisonCardsGrid.replaceChildren();
  for (const scenario of data.scenarios) {
    el.comparisonCardsGrid.appendChild(createScenarioCard(scenario));
  }

  renderComparisonCharts(el.comparisonChartsGrid, data);

  el.comparisonDisclaimer.textContent = data.disclaimer || "";
  el.comparisonVersion.textContent = `Comparator v${data.comparison_version || "—"} · Seed ${data.seed}`;
}

/**
 * Fetch counterfactual mission comparison from GET /api/scenarios/compare while
 * cancelling stale requests and preserving the previous valid view on failure.
 */
async function loadScenarioComparison({
  seed,
  step = 0,
  waitSteps,
  waterBudget,
  maxThreat,
  minSpice,
} = {}) {
  const requestId = ++state.latestComparisonRequestId;
  if (state.activeComparisonController) {
    state.activeComparisonController.abort();
  }

  const controller = new AbortController();
  state.activeComparisonController = controller;

  try {
    const payload = await fetchScenarioComparison(
      { seed, step, waitSteps, waterBudget, maxThreat, minSpice },
      { signal: controller.signal }
    );

    if (
      requestId !== state.latestComparisonRequestId ||
      !state.currentTerrain ||
      payload.seed !== state.currentTerrain.seed
    ) {
      return;
    }

    state.comparisonData = payload;
    state.waitSteps = payload.wait_steps;
    renderScenarioComparison(payload);
  } catch (error) {
    if (error?.name === "AbortError" || requestId !== state.latestComparisonRequestId) {
      return;
    }

    showError(error instanceof Error ? error.message : "Failed to load scenario comparison.");
    if (!state.comparisonData) {
      el.comparisonRecBadge.textContent = "Error";
      el.comparisonRecTitle.textContent = "Unable to load mission comparison";
      el.comparisonRecReason.textContent = "Check the error banner above and try again.";
    }
  } finally {
    if (requestId === state.latestComparisonRequestId) {
      state.activeComparisonController = null;
    }
  }
}

/**
 * Fetch terrain data for a seed while cancelling stale requests.
 * Immediately clears old threat, extraction, and comparison state when switching seeds.
 */
async function loadTerrain(seed) {
  const requestId = ++state.latestTerrainRequestId;

  if (state.activeTerrainController) {
    state.activeTerrainController.abort();
  }

  // Immediately drop previous seed's threat overlay, extraction plan, and comparison results.
  const isSeedChange = !state.currentTerrain || state.currentTerrain.seed !== Number(seed);
  if (isSeedChange) {
    resetThreatState(
      state.viewMode === "threat" ? "Loading threat for new seed…" : "Select Threat view"
    );
    resetExtractionPlan("Loading extraction recommendations for new seed…");
    resetComparison("Evaluating mission strategies for new seed…");
    resetSurvivalState();
  }

  const controller = new AbortController();
  state.activeTerrainController = controller;

  clearError();
  setLoading(true, "Loading terrain data…");
  setStatus("Loading…");

  try {
    const terrainData = await fetchTerrain(seed, { signal: controller.signal });

    if (requestId !== state.latestTerrainRequestId) {
      return;
    }

    state.currentTerrain = terrainData;
    el.seedInput.value = String(terrainData.seed);

    renderTerrain(terrainData, state.appMode === "survival" ? "terrain" : state.viewMode);
    updateSummary(terrainData);
    setStatus("Connected");
    logEvent("success", `Loaded desert terrain for seed ${terrainData.seed}.`);
    updateCommandOverviewAndEngines();

    if (terrainData.base_camp) {
      selectCell(terrainData.base_camp.x, terrainData.base_camp.y, { focus: false });
    } else {
      selectCell(0, 0, { focus: false });
    }

    loadExtractionPlan({
      seed: terrainData.seed,
      step: DEFAULT_THREAT_STEP,
      waterBudget: state.planConstraints.waterBudget,
      maxThreat: state.planConstraints.maxThreat,
      minSpice: state.planConstraints.minSpice,
    });

    loadScenarioComparison({
      seed: terrainData.seed,
      step: DEFAULT_THREAT_STEP,
      waitSteps: state.waitSteps,
      waterBudget: state.planConstraints.waterBudget,
      maxThreat: state.planConstraints.maxThreat,
      minSpice: state.planConstraints.minSpice,
    });

    if (state.viewMode === "threat") {
      loadThreat({
        seed: terrainData.seed,
        step: DEFAULT_THREAT_STEP,
        forecastSteps: state.forecastSteps,
      });
    }

    if (state.appMode === "survival") {
      loadSurvivalStatus({
        seed: terrainData.seed,
        crewPos: terrainData.base_camp
          ? { x: terrainData.base_camp.x, y: terrainData.base_camp.y }
          : { x: 0, y: 0 },
      });
    }
  } catch (error) {
    if (error?.name === "AbortError" || requestId !== state.latestTerrainRequestId) {
      return;
    }

    setStatus("Error");
    const errText = error instanceof Error ? error.message : "Failed to load terrain data.";
    showError(errText);
    if (isSeedChange) {
      markDependentPanelsRetry(`${errText} Click Load Seed or Random Seed to retry.`);
    }
  } finally {
    if (requestId === state.latestTerrainRequestId) {
      if (!state.activeThreatController) {
        setLoading(false);
      }
      state.activeTerrainController = null;
    }
  }
}

function submitThreatStep(nextStep) {
  if (!state.currentTerrain) {
    return;
  }
  const result = validateThreatControls(nextStep, el.threatForecastInput.value);
  if (!result.valid) {
    showError(result.error);
    return;
  }
  el.threatStepInput.value = String(result.step);
  loadThreat({
    seed: state.currentTerrain.seed,
    step: result.step,
    forecastSteps: result.forecastSteps,
  });
}

function bindEvents() {
  el.seedForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const result = parseIntInput("Seed", el.seedInput.value, 0, MAX_SEED);
    if (!result.valid) {
      showError(result.error);
      el.seedInput.focus();
      return;
    }
    loadTerrain(result.value);
  });

  el.randomSeedBtn.addEventListener("click", () => {
    const randomSeed = generateRandomSeed();
    el.seedInput.value = String(randomSeed);
    loadTerrain(randomSeed);
  });

  for (const button of el.viewButtons) {
    button.addEventListener("click", () => {
      const mode = button.getAttribute("data-view-mode");
      if (mode) {
        applyViewMode(mode);
      }
    });
  }

  el.threatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    submitThreatStep(el.threatStepInput.value);
  });

  el.threatPrevBtn.addEventListener("click", () => {
    submitThreatStep(Math.max(0, state.threatStep - 1));
  });

  el.threatNextBtn.addEventListener("click", () => {
    submitThreatStep(state.threatStep + 1);
  });

  el.threatResetBtn.addEventListener("click", () => {
    submitThreatStep(0);
  });

  el.returnCurrentBtn.addEventListener("click", () => {
    selectThreatTimeline(-1);
  });

  el.plannerForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!state.currentTerrain) {
      return;
    }

    const waterResult = parseFloatInput(
      "Water budget",
      el.plannerWaterInput.value,
      1,
      1000
    );
    if (!waterResult.valid) {
      showError(waterResult.error);
      el.plannerWaterInput.focus();
      return;
    }

    const threatResult = parseFloatInput("Max threat", el.plannerThreatInput.value, 0, 100);
    if (!threatResult.valid) {
      showError(threatResult.error);
      el.plannerThreatInput.focus();
      return;
    }

    const spiceResult = parseFloatInput("Min spice", el.plannerSpiceInput.value, 0, 100);
    if (!spiceResult.valid) {
      showError(spiceResult.error);
      el.plannerSpiceInput.focus();
      return;
    }

    clearError();
    loadExtractionPlan({
      seed: state.currentTerrain.seed,
      step: Math.min(state.threatStep, MAX_PLANNER_STEP),
      waterBudget: waterResult.value,
      maxThreat: threatResult.value,
      minSpice: spiceResult.value,
    });

    if (state.threatStep + state.waitSteps <= MAX_PLANNER_STEP) {
      loadScenarioComparison({
        seed: state.currentTerrain.seed,
        step: state.threatStep,
        waitSteps: state.waitSteps,
        waterBudget: waterResult.value,
        maxThreat: threatResult.value,
        minSpice: spiceResult.value,
      });
    } else {
      markComparisonOutdated(
        `Comparison unavailable at step t=${state.threatStep} with wait_steps=${state.waitSteps}: step + wait_steps must not exceed ${MAX_PLANNER_STEP}.`,
        state.threatStep
      );
    }
  });

  el.plannerResetBtn.addEventListener("click", () => {
    if (!state.currentTerrain) {
      return;
    }
    clearError();
    // Omit constraints so backend config defaults remain the single source of truth.
    state.planConstraints = { waterBudget: null, maxThreat: null, minSpice: null };
    loadExtractionPlan({
      seed: state.currentTerrain.seed,
      step: Math.min(state.threatStep, MAX_PLANNER_STEP),
    });

    if (state.threatStep + state.waitSteps <= MAX_PLANNER_STEP) {
      loadScenarioComparison({
        seed: state.currentTerrain.seed,
        step: state.threatStep,
        waitSteps: state.waitSteps,
      });
    } else {
      markComparisonOutdated(
        `Comparison unavailable at step t=${state.threatStep} with wait_steps=${state.waitSteps}: step + wait_steps must not exceed ${MAX_PLANNER_STEP}.`,
        state.threatStep
      );
    }
  });

  el.comparisonForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!state.currentTerrain) {
      return;
    }

    const waitResult = parseIntInput(
      "Wait steps",
      el.comparisonWaitInput.value,
      1,
      MAX_WAIT_STEPS
    );
    if (!waitResult.valid) {
      showError(waitResult.error);
      el.comparisonWaitInput.focus();
      return;
    }

    if (state.threatStep + waitResult.value > MAX_PLANNER_STEP) {
      showError(
        `step + wait_steps must not exceed ${MAX_PLANNER_STEP} (got ${state.threatStep} + ${waitResult.value} = ${state.threatStep + waitResult.value}).`
      );
      el.comparisonWaitInput.focus();
      return;
    }

    clearError();
    loadScenarioComparison({
      seed: state.currentTerrain.seed,
      step: state.threatStep,
      waitSteps: waitResult.value,
      waterBudget: state.planConstraints.waterBudget,
      maxThreat: state.planConstraints.maxThreat,
      minSpice: state.planConstraints.minSpice,
    });
  });

  el.comparisonResetBtn.addEventListener("click", () => {
    if (!state.currentTerrain) {
      return;
    }
    clearError();
    if (state.threatStep + DEFAULT_WAIT_STEPS > MAX_PLANNER_STEP) {
      showError(
        `Cannot reset wait_steps to ${DEFAULT_WAIT_STEPS} at step ${state.threatStep}: step + wait_steps must not exceed ${MAX_PLANNER_STEP}.`
      );
      return;
    }
    el.comparisonWaitInput.value = String(DEFAULT_WAIT_STEPS);
    loadScenarioComparison({
      seed: state.currentTerrain.seed,
      step: state.threatStep,
      waitSteps: DEFAULT_WAIT_STEPS,
      waterBudget: state.planConstraints.waterBudget,
      maxThreat: state.planConstraints.maxThreat,
      minSpice: state.planConstraints.minSpice,
    });
  });

  el.errorDismiss.addEventListener("click", clearError);

  for (const button of el.appModeButtons) {
    button.addEventListener("click", () => {
      const nextMode = button.getAttribute("data-app-mode");
      if (nextMode === "mission" || nextMode === "survival") {
        applyAppMode(nextMode);
      }
    });
  }

  for (const button of el.themeButtons) {
    button.addEventListener("click", () => {
      const choice = button.getAttribute("data-theme-choice");
      if (choice === "day" || choice === "night" || choice === "system") {
        applyTheme(choice);
      }
    });
  }

  for (const button of el.survivalMoveButtons) {
    button.addEventListener("click", () => {
      const dir = button.getAttribute("data-move-dir");
      if (dir) {
        moveCrewByDirection(dir);
      }
    });
  }

  el.survivalClearTrailBtn.addEventListener("click", () => {
    state.crewTrail = [];
    clearTracebackView();
    renderCurrentSurvivalView();
  });

  el.survivalStormBtn.addEventListener("click", () => {
    if (!state.currentTerrain || state.appMode !== "survival") {
      return;
    }
    state.stormActive = !state.stormActive;
    clearTracebackView();
    syncStormButton();
    loadSurvivalStatus({
      seed: state.currentTerrain.seed,
      crewPos: state.crewPos,
    });
  });

  el.survivalTracebackBtn.addEventListener("click", () => {
    runTraceback();
  });

  el.survivalTracebackClose.addEventListener("click", () => {
    clearTracebackView();
    renderCurrentSurvivalView();
  });

  el.survivalResetCrewBtn.addEventListener("click", () => {
    const base = state.survivalData?.base_camp || state.currentTerrain?.base_camp;
    if (!base) {
      return;
    }
    setCrewPosition(base.x, base.y, { resetTrail: true });
  });

  el.survivalWaterForm.addEventListener("submit", (event) => {
    event.preventDefault();
    submitSurvivalInputs();
  });

  el.survivalActivitySelect.addEventListener("change", () => {
    submitSurvivalInputs();
  });

  for (const checkbox of [
    el.survivalVehicleCheck,
    el.survivalRouteKnownCheck,
    el.survivalEmergencyCheck,
  ]) {
    checkbox.addEventListener("change", () => {
      submitSurvivalInputs();
    });
  }

  document.addEventListener("keydown", handleSurvivalKeyDown, true);

  if (el.mapZoomInBtn) {
    el.mapZoomInBtn.addEventListener("click", () => {
      syncZoomControls(zoomInMap());
    });
  }
  if (el.mapZoomOutBtn) {
    el.mapZoomOutBtn.addEventListener("click", () => {
      syncZoomControls(zoomOutMap());
    });
  }
  if (el.mapZoomResetBtn) {
    el.mapZoomResetBtn.addEventListener("click", () => {
      syncZoomControls(resetMapZoom());
    });
  }

  if (el.alertsToggleBtn && el.alertsPopover) {
    el.alertsToggleBtn.addEventListener("click", () => {
      const willOpen = el.alertsPopover.hidden;
      el.alertsPopover.hidden = !willOpen;
      el.alertsToggleBtn.setAttribute("aria-expanded", String(willOpen));
    });
  }
  if (el.alertsCloseBtn && el.alertsPopover && el.alertsToggleBtn) {
    el.alertsCloseBtn.addEventListener("click", () => {
      el.alertsPopover.hidden = true;
      el.alertsToggleBtn.setAttribute("aria-expanded", "false");
    });
  }

  document.addEventListener("click", (event) => {
    if (
      el.alertsPopover &&
      !el.alertsPopover.hidden &&
      el.alertsToggleBtn &&
      !el.alertsPopover.contains(event.target) &&
      !el.alertsToggleBtn.contains(event.target)
    ) {
      el.alertsPopover.hidden = true;
      el.alertsToggleBtn.setAttribute("aria-expanded", "false");
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && el.alertsPopover && !el.alertsPopover.hidden) {
      el.alertsPopover.hidden = true;
      el.alertsToggleBtn?.setAttribute("aria-expanded", "false");
      el.alertsToggleBtn?.focus();
    }
  });

  if (el.eventFeedToggle && el.eventFeedBody) {
    el.eventFeedToggle.addEventListener("click", () => {
      const isExpanded = el.eventFeedToggle.getAttribute("aria-expanded") === "true";
      setEventFeedExpanded(!isExpanded);
    });
  }

  for (const btn of el.engineJumpButtons) {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-jump-target");
      if (!targetId) return;
      if (targetId === "survival-help-panel" && state.appMode !== "survival") {
        applyAppMode("survival");
      } else if (
        (targetId === "extraction-planner" || targetId === "threat-summary-panel") &&
        state.appMode !== "mission"
      ) {
        applyAppMode("mission");
      }
      document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
}

/**
 * Reset Survival Mode state when switching seeds.
 */
function resetSurvivalState() {
  state.latestSurvivalRequestId += 1;
  if (state.activeSurvivalController) {
    state.activeSurvivalController.abort();
    state.activeSurvivalController = null;
  }
  state.latestTracebackRequestId += 1;
  if (state.activeTracebackController) {
    state.activeTracebackController.abort();
    state.activeTracebackController = null;
  }

  state.survivalData = null;
  state.crewPos = null;
  state.crewTrail = [];
  state.selectedDestinationId = null;
  state.stormActive = false;
  state.tracebackData = null;
  syncStormButton();
  el.survivalStormBanner.hidden = true;
  el.survivalStormBanner.replaceChildren();
  el.survivalTracebackBox.hidden = true;
  clearSurvivalOverlay();
  el.survivalCrewCoords.textContent = "—";
  el.survivalBaseDistance.textContent = "—";
  el.survivalBaseDirection.textContent = "—";
  el.survivalCurrentHazard.textContent = "—";
  el.survivalCompassReadout.textContent = "Bearing: —";
  el.survivalCompassNeedle.style.transform = "translate(-50%, -100%) rotate(0deg)";
  el.survivalHelpList.replaceChildren();
  el.survivalHelpEmpty.hidden = true;

  el.survivalWaterStatus.textContent = "Pending";
  el.survivalWaterStatus.className = "zone-badge";
  el.survivalWaterRemaining.textContent = "—";
  el.survivalWaterRate.textContent = "—";
  el.survivalWaterHours.textContent = "—";
  el.survivalHeatBadge.hidden = true;
  clearWaterChart(el.survivalWaterChart);

  el.survivalDecisionBadge.textContent = "PENDING";
  el.survivalDecisionBadge.className = "decision-badge";
  el.survivalDecisionReason.textContent = "Loading recommendation…";
  el.survivalEmergencyAlert.hidden = !el.survivalEmergencyCheck.checked;
  el.survivalTimingAdvice.hidden = true;
  el.survivalDecisionMeta.hidden = true;
  el.survivalReinforcersBlock.hidden = true;
  el.survivalPassedList.replaceChildren();
  el.survivalFailedList.replaceChildren();
}

function getSelectedDestination() {
  const help = state.survivalData?.nearest_help;
  if (!help) {
    return null;
  }
  if (state.selectedDestinationId) {
    const match = help.destinations.find((d) => d.id === state.selectedDestinationId);
    if (match) {
      return match;
    }
  }
  return help.best_destination || null;
}

function updateCompass(bearingDegrees, label) {
  if (typeof bearingDegrees === "number" && Number.isFinite(bearingDegrees)) {
    el.survivalCompassNeedle.style.transform = `translate(-50%, -100%) rotate(${bearingDegrees}deg)`;
    el.survivalCompassReadout.textContent = `Bearing: ${label} (${bearingDegrees.toFixed(1)}°)`;
  } else {
    el.survivalCompassNeedle.style.transform = "translate(-50%, -100%) rotate(0deg)";
    el.survivalCompassReadout.textContent = `Bearing: ${label || "—"}`;
  }
}

function renderNearestHelpList(help) {
  el.survivalHelpList.replaceChildren();
  if (!help || !Array.isArray(help.destinations) || help.destinations.length === 0) {
    el.survivalHelpEmpty.textContent =
      help?.advice || "Stay, shelter and signal for help.";
    el.survivalHelpEmpty.hidden = false;
    return;
  }

  if (help.reachable_count === 0) {
    el.survivalHelpEmpty.textContent =
      help.advice || "Stay, shelter and signal for help.";
    el.survivalHelpEmpty.hidden = false;
  } else {
    el.survivalHelpEmpty.hidden = true;
  }

  const selected = getSelectedDestination();

  for (const dest of help.destinations) {
    const row = document.createElement("div");
    row.className = "shortcut-btn";
    if (selected && selected.id === dest.id) {
      row.classList.add("is-selected");
    }

    const info = document.createElement("div");
    const header = document.createElement("div");
    header.className = "help-item-header";

    const title = document.createElement("strong");
    title.textContent = `#${dest.rank} ${dest.name}`;
    header.appendChild(title);

    const cat = document.createElement("span");
    cat.className = "help-category-tag";
    cat.textContent = String(dest.type || "help").replace("_", " ");
    header.appendChild(cat);

    if (dest.route.reachable) {
      const safetyTag = document.createElement("span");
      safetyTag.className = `zone-badge ${
        dest.route.has_serious_hazard ? "is-danger" : "is-safe"
      }`;
      safetyTag.textContent = dest.route.has_serious_hazard ? "Hazard" : "Safe Route";
      header.appendChild(safetyTag);
    }

    const meta = document.createElement("div");
    meta.className = "shortcut-detail";
    if (dest.route.reachable) {
      meta.textContent = `${dest.route.distance_meters} m · ${dest.route.direction_to_next} · ${dest.route.estimated_walk_hours.toFixed(2)} h · ${dest.route.estimated_water_litres.toFixed(2)} L`;
    } else {
      meta.textContent = dest.route.reason || "Unreachable";
    }
    info.appendChild(header);
    info.appendChild(meta);

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-secondary btn-compact";
    btn.textContent = dest.route.reachable ? "Show Route" : "Blocked";
    btn.disabled = !dest.route.reachable;
    btn.addEventListener("click", () => {
      state.selectedDestinationId = dest.id;
      renderCurrentSurvivalView();
    });

    row.appendChild(info);
    row.appendChild(btn);
    el.survivalHelpList.appendChild(row);
  }
}

function renderConditionItems(listEl, items, fallbackText) {
  listEl.replaceChildren();
  if (!Array.isArray(items) || items.length === 0) {
    const li = document.createElement("li");
    li.className = "muted-value";
    li.textContent = fallbackText;
    listEl.appendChild(li);
    return;
  }
  for (const text of items) {
    const li = document.createElement("li");
    li.textContent = text;
    listEl.appendChild(li);
  }
}

function renderWaterSurvivalPanel(water) {
  if (!water) {
    return;
  }
  const statusLabels = { safe: "Safe", caution: "Caution", danger: "Danger" };
  el.survivalWaterStatus.textContent = statusLabels[water.status] || water.status;
  el.survivalWaterStatus.className = `zone-badge is-${water.status}`;

  el.survivalWaterRemaining.textContent = `${water.water_litres.toFixed(2)} L`;
  el.survivalWaterRate.textContent = `${water.total_hourly_consumption.toFixed(2)} L/h (${water.hourly_rate_per_person.toFixed(2)}/person)`;
  el.survivalWaterHours.textContent = `${water.estimated_hours_remaining.toFixed(2)} h`;
  el.survivalHeatBadge.hidden = !water.heat_adjusted;

  if (water.disclaimer) {
    el.survivalWaterDisclaimer.textContent = water.disclaimer;
  }
  renderWaterOverTimeChart(el.survivalWaterChart, water);
}

function renderStayOrMovePanel(decision) {
  if (!decision) {
    return;
  }
  const isMove = decision.decision === "MOVE";
  el.survivalDecisionBadge.textContent = decision.decision;
  el.survivalDecisionBadge.className = `decision-badge ${isMove ? "is-move" : "is-stay"}`;

  el.survivalEmergencyAlert.hidden = !el.survivalEmergencyCheck.checked;

  el.survivalDecisionReason.textContent = decision.primary_reason || "";
  el.survivalDecisionReason.className = "threat-summary-text";

  if (decision.timing_advice) {
    el.survivalTimingAdvice.textContent = decision.timing_advice;
    el.survivalTimingAdvice.hidden = false;
  } else {
    el.survivalTimingAdvice.hidden = true;
  }

  if (
    decision.route_distance_meters !== null &&
    decision.estimated_water_litres !== null &&
    decision.required_water_with_margin_litres !== null
  ) {
    el.survivalDecisionDistance.textContent = `${decision.route_distance_meters} m`;
    el.survivalDecisionWater.textContent = `${decision.estimated_water_litres.toFixed(2)} L`;
    el.survivalDecisionMargin.textContent = `${decision.required_water_with_margin_litres.toFixed(2)} L`;
    el.survivalDecisionMeta.hidden = false;
  } else {
    el.survivalDecisionMeta.hidden = true;
  }

  renderConditionItems(el.survivalPassedList, decision.passed_conditions, "None");
  renderConditionItems(el.survivalFailedList, decision.failed_conditions, "None");

  if (Array.isArray(decision.stay_reinforcers) && decision.stay_reinforcers.length > 0) {
    renderConditionItems(el.survivalReinforcersList, decision.stay_reinforcers, "");
    el.survivalReinforcersBlock.hidden = false;
  } else {
    el.survivalReinforcersBlock.hidden = true;
  }

  if (decision.safety_note) {
    el.survivalDecisionNote.textContent = decision.safety_note;
  }
}

function renderCurrentSurvivalView() {
  const data = state.survivalData;
  if (!data || state.appMode !== "survival") {
    return;
  }

  el.survivalCrewCoords.textContent = `(${data.crew_position.x}, ${data.crew_position.y})`;
  el.survivalBaseDistance.textContent = `${data.base_camp.straight_distance_meters} m`;
  el.survivalBaseDirection.textContent = `${data.base_camp.direction} (${data.base_camp.bearing_degrees.toFixed(1)}°)`;

  if (data.current_cell_hazard) {
    el.survivalCurrentHazard.textContent = "Hazard Present";
    el.survivalHazardBadge.textContent = "Danger";
    el.survivalHazardBadge.className = "zone-badge is-danger";
  } else {
    el.survivalCurrentHazard.textContent = "No Serious Hazard";
    el.survivalHazardBadge.textContent = "Clear";
    el.survivalHazardBadge.className = "zone-badge is-safe";
  }

  const selected = getSelectedDestination();
  const activeRoute = selected?.route?.reachable ? selected.route : null;
  if (activeRoute && activeRoute.bearing_to_next !== null) {
    updateCompass(activeRoute.bearing_to_next, activeRoute.direction_to_next);
  } else {
    updateCompass(data.base_camp.bearing_degrees, data.base_camp.direction);
  }

  renderNearestHelpList(data.nearest_help);
  renderWaterSurvivalPanel(data.water_survival);
  renderStayOrMovePanel(data.stay_or_move);
  renderStormImpactBanner(data.storm);
  syncStormButton();
  renderSurvivalOverlay({
    stormCells: data.storm.cells,
    trail: state.crewTrail,
    routePath: activeRoute ? activeRoute.path : [],
    tracebackData: state.tracebackData,
    waterPoints: data.water_points,
    shelters: data.shelters,
    baseCamp: data.base_camp,
    crewPosition: data.crew_position,
    selectedDestination: selected && selected.route.reachable ? selected : null,
  });
}

function syncStormButton() {
  if (!el.survivalStormBtn) {
    return;
  }
  el.survivalStormBtn.classList.toggle("is-active", state.stormActive);
  el.survivalStormBtn.setAttribute("aria-pressed", String(state.stormActive));
  el.survivalStormBtn.textContent = state.stormActive
    ? "Storm Active (Simulated)"
    : "Simulate Storm";
}

function appendChainArrow(parent) {
  const arrow = document.createElement("span");
  arrow.className = "chain-arrow";
  arrow.textContent = "→";
  parent.appendChild(arrow);
}

function renderStormImpactBanner(storm) {
  el.survivalStormBanner.replaceChildren();
  if (!storm || !storm.active || !storm.impact) {
    el.survivalStormBanner.hidden = true;
    return;
  }

  const impact = storm.impact;
  const strip = document.createElement("div");
  strip.className = "survival-chain-strip";

  const c1 = document.createElement("span");
  c1.className = "chain-chip";
  c1.textContent = `SIMULATED STORM (${(storm.cells || []).length} cells)`;
  strip.appendChild(c1);
  appendChainArrow(strip);

  const c2 = document.createElement("span");
  c2.className = "chain-chip";
  if (typeof impact.distance_delta_meters === "number") {
    const sign = impact.distance_delta_meters > 0 ? "+" : "";
    c2.textContent =
      impact.distance_delta_meters === 0 && !impact.route_changed
        ? "NO ROUTE CHANGE"
        : `ROUTE ${sign}${impact.distance_delta_meters} m (${impact.calm_distance_meters} -> ${impact.storm_distance_meters} m)`;
  } else {
    c2.textContent = impact.route_changed ? "ALL ROUTES BLOCKED" : "NO REACHABLE ROUTE";
  }
  strip.appendChild(c2);
  appendChainArrow(strip);

  const c3 = document.createElement("span");
  c3.className = "chain-chip";
  if (typeof impact.water_delta_litres === "number") {
    const sign = impact.water_delta_litres > 0 ? "+" : "";
    c3.textContent = `WATER ${sign}${impact.water_delta_litres.toFixed(2)} L (${impact.calm_water_litres.toFixed(2)} -> ${impact.storm_water_litres.toFixed(2)} L)`;
  } else {
    c3.textContent = "WATER N/A";
  }
  strip.appendChild(c3);
  appendChainArrow(strip);

  const c4 = document.createElement("span");
  c4.className = "chain-chip";
  c4.textContent = `DECISION: ${impact.previous_decision} -> ${impact.new_decision}`;
  strip.appendChild(c4);

  const summary = document.createElement("div");
  summary.textContent = impact.summary || "";

  el.survivalStormBanner.appendChild(strip);
  el.survivalStormBanner.appendChild(summary);
  el.survivalStormBanner.hidden = false;
}

function clearTracebackView() {
  state.latestTracebackRequestId += 1;
  if (state.activeTracebackController) {
    state.activeTracebackController.abort();
    state.activeTracebackController = null;
  }
  state.tracebackData = null;
  el.survivalTracebackBox.hidden = true;
}

function renderTracebackBox(tb) {
  const isUnsafe = Boolean(tb.blocked || (Array.isArray(tb.danger_cells) && tb.danger_cells.length > 0));
  el.survivalTracebackBox.className = `survival-traceback-box ${isUnsafe ? "is-unsafe" : ""}`;
  el.survivalTracebackTitle.textContent = tb.blocked
    ? "Trace Back Blocked (Unsafe)"
    : isUnsafe
      ? "Trace Back Caution (Danger Zone)"
      : "Trace Back Clear";
  el.survivalTracebackMessage.textContent = tb.message || "";

  const parts = [`${tb.steps} step(s)`, `${tb.distance_meters} m`];
  if (Array.isArray(tb.blocked_cells) && tb.blocked_cells.length > 0) {
    const coords = tb.blocked_cells.map((c) => `(${c.x},${c.y})`).join(", ");
    parts.push(`Blocked: ${coords}`);
  }
  if (Array.isArray(tb.danger_cells) && tb.danger_cells.length > 0) {
    const coords = tb.danger_cells.map((c) => `(${c.x},${c.y})`).join(", ");
    parts.push(`Danger: ${coords}`);
  }
  if (Array.isArray(tb.reversed_trail) && tb.reversed_trail.length > 0) {
    const pathText = tb.reversed_trail.map((c) => `(${c.x},${c.y})`).join(" -> ");
    parts.push(`Return: ${pathText}`);
  }
  el.survivalTracebackMeta.textContent = parts.join(" · ");
  el.survivalTracebackBox.hidden = false;
}

async function runTraceback() {
  if (!state.currentTerrain || state.appMode !== "survival") {
    return;
  }
  if (!Array.isArray(state.crewTrail) || state.crewTrail.length === 0) {
    state.tracebackData = null;
    el.survivalTracebackBox.className = "survival-traceback-box is-unsafe";
    el.survivalTracebackTitle.textContent = "Trace Back";
    el.survivalTracebackMessage.textContent =
      "No movement trail recorded yet. Move the crew on the map before tracing back.";
    el.survivalTracebackMeta.textContent = "";
    el.survivalTracebackBox.hidden = false;
    return;
  }

  const requestId = ++state.latestTracebackRequestId;
  if (state.activeTracebackController) {
    state.activeTracebackController.abort();
  }
  const controller = new AbortController();
  state.activeTracebackController = controller;

  clearError();
  setStatus("Checking trail…");

  try {
    const stormCells = state.stormActive ? state.survivalData?.storm?.cells || [] : [];
    const payload = await postSurvivalTraceback(
      {
        seed: state.currentTerrain.seed,
        step: state.threatStep,
        trail: state.crewTrail,
        storm_active: state.stormActive,
        storm_cells: stormCells,
      },
      { signal: controller.signal }
    );

    if (requestId !== state.latestTracebackRequestId) {
      return;
    }

    state.tracebackData = payload;
    setStatus("Connected");
    renderTracebackBox(payload);
    renderCurrentSurvivalView();
    logEvent(
      payload.blocked || (payload.danger_cells && payload.danger_cells.length > 0) ? "warn" : "success",
      payload.warning || "Trace Back route verified clear."
    );
    updateCommandOverviewAndEngines();
  } catch (error) {
    if (error?.name === "AbortError" || requestId !== state.latestTracebackRequestId) {
      return;
    }
    setStatus("Error");
    showError(error instanceof Error ? error.message : "Trace Back check failed.");
  } finally {
    if (requestId === state.latestTracebackRequestId) {
      state.activeTracebackController = null;
    }
  }
}

function validateSurvivalInputs() {
  const waterResult = parseFloatInput(
    "Water (L)",
    el.survivalWaterInput.value,
    0.01,
    1000
  );
  if (!waterResult.valid) {
    return { valid: false, error: waterResult.error, focusEl: el.survivalWaterInput };
  }

  const peopleResult = parseIntInput("People", el.survivalPeopleInput.value, 1, 50);
  if (!peopleResult.valid) {
    return { valid: false, error: peopleResult.error, focusEl: el.survivalPeopleInput };
  }

  const activity = el.survivalActivitySelect.value;
  if (activity !== "resting" && activity !== "walking") {
    return {
      valid: false,
      error: "Activity must be resting or walking.",
      focusEl: el.survivalActivitySelect,
    };
  }

  const tempResult = parseFloatInput(
    "Temperature (°C)",
    el.survivalTempInput.value,
    -10,
    65
  );
  if (!tempResult.valid) {
    return { valid: false, error: tempResult.error, focusEl: el.survivalTempInput };
  }

  return {
    valid: true,
    waterLitres: waterResult.value,
    people: peopleResult.value,
    activity,
    temperatureC: tempResult.value,
    vehicleNearby: Boolean(el.survivalVehicleCheck.checked),
    routeKnown: Boolean(el.survivalRouteKnownCheck.checked),
    emergencySymptoms: Boolean(el.survivalEmergencyCheck.checked),
  };
}

function submitSurvivalInputs() {
  if (!state.currentTerrain || state.appMode !== "survival") {
    return;
  }
  const validated = validateSurvivalInputs();
  if (!validated.valid) {
    showError(validated.error);
    validated.focusEl?.focus();
    return;
  }
  loadSurvivalStatus({
    seed: state.currentTerrain.seed,
    crewPos: state.crewPos,
    validatedInputs: validated,
  });
}

async function loadSurvivalStatus({ seed, crewPos, validatedInputs = null } = {}) {
  const activeSeed = seed ?? state.currentTerrain?.seed ?? DEFAULT_SEED;
  const activeCrew = crewPos ?? state.crewPos;
  const inputs = validatedInputs || validateSurvivalInputs();
  if (!inputs.valid) {
    showError(inputs.error);
    return;
  }

  const requestId = ++state.latestSurvivalRequestId;

  if (state.activeSurvivalController) {
    state.activeSurvivalController.abort();
  }
  const controller = new AbortController();
  state.activeSurvivalController = controller;

  clearError();
  setStatus("Updating…");

  try {
    const payload = await fetchSurvivalStatus(
      {
        seed: activeSeed,
        step: state.threatStep,
        crewX: activeCrew ? activeCrew.x : undefined,
        crewY: activeCrew ? activeCrew.y : undefined,
        waterLitres: inputs.waterLitres,
        people: inputs.people,
        activity: inputs.activity,
        temperatureC: inputs.temperatureC,
        stormActive: state.stormActive,
        vehicleNearby: inputs.vehicleNearby,
        routeKnown: inputs.routeKnown,
        emergencySymptoms: inputs.emergencySymptoms,
      },
      { signal: controller.signal }
    );

    if (requestId !== state.latestSurvivalRequestId) {
      return;
    }

    state.survivalData = payload;
    state.crewPos = { x: payload.crew_position.x, y: payload.crew_position.y };
    if (state.crewTrail.length === 0) {
      state.crewTrail = [{ x: state.crewPos.x, y: state.crewPos.y }];
    }

    setStatus("Connected");
    renderCurrentSurvivalView();
    logEvent(
      payload.stay_or_move?.decision === "MOVE" ? "success" : "info",
      `Survival status (${payload.crew_position.x},${payload.crew_position.y}): ${payload.stay_or_move?.decision || "STAY"} · Water ${payload.water_survival?.status || "ok"}.`
    );
    updateCommandOverviewAndEngines();
  } catch (error) {
    if (error?.name === "AbortError" || requestId !== state.latestSurvivalRequestId) {
      return;
    }
    setStatus("Error");
    showError(error instanceof Error ? error.message : "Failed to load survival status.");
  } finally {
    if (requestId === state.latestSurvivalRequestId) {
      state.activeSurvivalController = null;
    }
  }
}

function setCrewPosition(x, y, { resetTrail = false } = {}) {
  const width = state.currentTerrain?.width ?? 20;
  const height = state.currentTerrain?.height ?? 20;
  if (x < 0 || x >= width || y < 0 || y >= height) {
    return;
  }

  state.crewPos = { x, y };
  clearTracebackView();
  if (resetTrail || state.crewTrail.length === 0) {
    state.crewTrail = [{ x, y }];
  } else {
    const last = state.crewTrail[state.crewTrail.length - 1];
    if (last.x !== x || last.y !== y) {
      state.crewTrail.push({ x, y });
    }
  }

  if (state.currentTerrain) {
    loadSurvivalStatus({ seed: state.currentTerrain.seed, crewPos: state.crewPos });
  }
}

function moveCrewByDirection(direction) {
  if (state.appMode !== "survival" || !state.crewPos) {
    return;
  }
  const deltas = {
    N: [0, -1],
    E: [1, 0],
    S: [0, 1],
    W: [-1, 0],
  };
  const delta = deltas[direction];
  if (!delta) {
    return;
  }
  setCrewPosition(state.crewPos.x + delta[0], state.crewPos.y + delta[1]);
}

function handleSurvivalKeyDown(event) {
  if (state.appMode !== "survival") {
    return;
  }
  const tag = event.target?.tagName?.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select" || event.target?.isContentEditable) {
    return;
  }

  const keyToDir = {
    ArrowUp: "N",
    ArrowRight: "E",
    ArrowDown: "S",
    ArrowLeft: "W",
  };
  const dir = keyToDir[event.key];
  if (!dir) {
    return;
  }
  event.preventDefault();
  event.stopPropagation();
  moveCrewByDirection(dir);
}

/**
 * Toggle between Mission Planner (default) and Survival Mode without recreating
 * the shared 20x20 SVG map or discarding any Mission Planner state.
 */
function applyAppMode(nextMode) {
  state.appMode = nextMode;
  const isSurvival = nextMode === "survival";

  for (const button of el.appModeButtons) {
    const isActive = button.getAttribute("data-app-mode") === nextMode;
    button.classList.toggle("is-active", isActive);
    button.setAttribute("aria-pressed", String(isActive));
  }

  for (const panel of el.missionPanels) {
    panel.hidden = isSurvival;
  }
  for (const panel of el.survivalPanels) {
    panel.hidden = !isSurvival;
  }

  setSurvivalLayersVisible(isSurvival);
  syncLegendForMode(state.viewMode);

  if (state.currentTerrain) {
    setViewMode(isSurvival ? "terrain" : state.viewMode);
  }

  // Threat toolbar, forecast banner, and threat summary are conditional mission panels.
  if (isSurvival) {
    el.threatToolbar.hidden = true;
    el.forecastBanner.hidden = true;
    el.threatSummaryPanel.hidden = true;
    if (state.currentTerrain) {
      if (state.survivalData && state.survivalData.seed === state.currentTerrain.seed) {
        renderCurrentSurvivalView();
      } else {
        loadSurvivalStatus({ seed: state.currentTerrain.seed, crewPos: state.crewPos });
      }
    }
  } else {
    el.threatToolbar.hidden = state.viewMode !== "threat";
    if (state.viewMode === "threat") {
      if (state.threatData && state.currentTerrain && state.threatData.seed === state.currentTerrain.seed) {
        syncThreatViews();
      } else if (state.currentTerrain) {
        loadThreat({
          seed: state.currentTerrain.seed,
          step: state.threatStep,
          forecastSteps: state.forecastSteps,
        });
      }
    }
  }
  updateCommandOverviewAndEngines();
}

function syncZoomControls(zoomState = getMapZoomState()) {
  if (!el.mapZoomLevel) {
    return;
  }
  el.mapZoomLevel.textContent = `${zoomState.zoom.toFixed(1)}×`;
  if (el.mapZoomOutBtn) {
    el.mapZoomOutBtn.disabled = zoomState.zoom <= zoomState.minZoom;
  }
  if (el.mapZoomInBtn) {
    el.mapZoomInBtn.disabled = zoomState.zoom >= zoomState.maxZoom;
  }
  if (el.mapZoomResetBtn) {
    el.mapZoomResetBtn.disabled = zoomState.zoom <= zoomState.minZoom;
  }
  if (el.mapZoomHint) {
    el.mapZoomHint.textContent =
      zoomState.zoom > 1 ? "Drag map to pan · Reset to 1×" : "Zoom in to pan · Tap cell to inspect";
  }
}

function setEventFeedExpanded(expanded) {
  if (!el.eventFeedToggle || !el.eventFeedBody) {
    return;
  }
  el.eventFeedToggle.setAttribute("aria-expanded", String(expanded));
  el.eventFeedToggle.textContent = expanded ? "Collapse" : "Expand";
  el.eventFeedBody.hidden = !expanded;
}

function formatClockTime(date = new Date()) {
  return date.toTimeString().slice(0, 8);
}

function logEvent(severity, message) {
  if (!message || !el.eventFeedList) {
    return;
  }
  const normalized = ["info", "success", "warn", "crit"].includes(severity) ? severity : "info";
  state.events.unshift({
    severity: normalized,
    time: formatClockTime(),
    message,
  });
  if (state.events.length > 25) {
    state.events.length = 25;
  }

  const labelMap = {
    info: "INFO",
    success: "OK",
    warn: "WARN",
    crit: "CRIT",
  };

  el.eventFeedList.replaceChildren();
  for (const entry of state.events) {
    const li = document.createElement("li");
    li.className = `event-item is-${entry.severity}`;

    const badge = document.createElement("span");
    badge.className = "event-badge";
    badge.textContent = labelMap[entry.severity];

    const time = document.createElement("span");
    time.className = "event-time";
    time.textContent = entry.time;

    const text = document.createElement("span");
    text.className = "event-text";
    text.textContent = entry.message;

    li.append(badge, time, text);
    el.eventFeedList.appendChild(li);
  }
  if (el.eventFeedCount) {
    el.eventFeedCount.textContent = String(state.events.length);
  }
}

function setDotTone(dotEl, tone) {
  if (!dotEl) return;
  dotEl.className = `command-dot is-${tone}`;
}

function setEngineBadge(badgeEl, tone, text) {
  if (!badgeEl) return;
  badgeEl.className = `zone-badge is-${tone}`;
  badgeEl.textContent = text;
}

function updateCommandOverviewAndEngines() {
  const alerts = [];
  const terrain = state.currentTerrain;
  const plan = state.planData;
  const threat = state.threatData;
  const survival = state.survivalData;
  const health = state.healthData;

  // 1. Spice Potential + Spice Engine
  if (plan?.ranked_sites?.length) {
    const topSite = plan.ranked_sites[0];
    if (el.cmdSpiceValue) el.cmdSpiceValue.textContent = `${Number(topSite.expected_spice_yield ?? topSite.spice_density ?? 0).toFixed(1)}`;
    if (el.cmdSpiceSub) el.cmdSpiceSub.textContent = `Top site ${topSite.site_id} · Seed ${terrain?.seed ?? "—"}`;
    setEngineBadge(el.engSpiceBadge, "safe", "Active");
    if (el.engSpiceDetail) el.engSpiceDetail.textContent = `Gen v${terrain?.generator_version || "1.1.0"} · ${terrain?.extraction_sites?.length ?? 3} sites`;
  } else if (terrain) {
    const sites = terrain.extraction_sites || [];
    const maxSpice = sites.length ? Math.max(...sites.map((s) => Number(s.spice_density || 0))) : 0;
    if (el.cmdSpiceValue) el.cmdSpiceValue.textContent = `${maxSpice.toFixed(1)}`;
    if (el.cmdSpiceSub) el.cmdSpiceSub.textContent = `${sites.length} extraction sites · Seed ${terrain.seed}`;
    setEngineBadge(el.engSpiceBadge, "safe", "Ready");
    if (el.engSpiceDetail) el.engSpiceDetail.textContent = `Gen v${terrain.generator_version || "1.1.0"} · 20×20 grid`;
  }

  // 2. Water Reserves + Water Engine
  if (state.appMode === "survival" && survival?.water_survival) {
    const ws = survival.water_survival;
    const wStatus = ws.status || "safe";
    if (el.cmdWaterValue) el.cmdWaterValue.textContent = `${Number(ws.water_litres ?? 0).toFixed(1)} L`;
    if (el.cmdWaterSub) el.cmdWaterSub.textContent = `${Number(ws.hours_remaining ?? 0).toFixed(1)}h left (${ws.total_hourly_rate ?? 0} L/h)`;
    setDotTone(el.cmdWaterDot, wStatus === "danger" ? "danger" : wStatus === "caution" ? "caution" : "ok");
    setEngineBadge(el.engWaterBadge, wStatus, wStatus.toUpperCase());
    if (el.engWaterDetail) el.engWaterDetail.textContent = ws.heat_multiplier > 1 ? "Heat penalty +25% active" : "Survival hydration model";
    if (wStatus === "danger") alerts.push({ level: "crit", text: `Water critical: ${Number(ws.hours_remaining).toFixed(1)}h remaining.` });
    else if (wStatus === "caution") alerts.push({ level: "warn", text: `Water caution: ${Number(ws.hours_remaining).toFixed(1)}h remaining.` });
  } else if (plan?.constraints) {
    const budget = Number(plan.constraints.water_budget ?? 100);
    const rec = plan.ranked_sites?.find((s) => s.site_id === plan.recommended_site);
    if (el.cmdWaterValue) el.cmdWaterValue.textContent = `${budget.toFixed(0)} L`;
    if (el.cmdWaterSub) {
      el.cmdWaterSub.textContent = rec
        ? `${Number(rec.water_remaining).toFixed(1)} L remaining after ${rec.site_id}`
        : "No feasible site within water budget";
    }
    setDotTone(el.cmdWaterDot, rec ? "cyan" : "caution");
    setEngineBadge(el.engWaterBadge, rec ? "safe" : "caution", rec ? "Nominal" : "Tight");
    if (el.engWaterDetail) el.engWaterDetail.textContent = `Budget ${budget.toFixed(0)} L · Simulated`;
  }

  // 3. Threat Index + Sandworm Engine
  if (state.appMode === "survival" && survival?.current_tile) {
    const tileThreat = Number(survival.current_tile.threat_level ?? 0);
    const zone = survival.current_tile.threat_zone || "safe";
    if (el.cmdThreatValue) el.cmdThreatValue.textContent = tileThreat.toFixed(1);
    if (el.cmdThreatSub) {
      el.cmdThreatSub.textContent = survival.storm?.active
        ? `Tile (${survival.crew_position.x},${survival.crew_position.y}) · Storm active`
        : `Tile (${survival.crew_position.x},${survival.crew_position.y}) · ${formatThreatZone(zone)}`;
    }
    setDotTone(el.cmdThreatDot, zone);
    setEngineBadge(el.engThreatBadge, zone, survival.storm?.active ? "Storm" : formatThreatZone(zone));
    if (el.engThreatDetail) el.engThreatDetail.textContent = `Step t=${survival.step} · ${survival.storm?.active ? "Simulated storm" : "Calm"}`;
    if (survival.storm?.active) alerts.push({ level: "warn", text: "Simulated sandstorm active on survival grid." });
    if (zone === "danger") alerts.push({ level: "crit", text: `Crew on danger-zone tile (${survival.crew_position.x},${survival.crew_position.y}).` });
  } else if (threat?.current?.summary) {
    const summary = threat.current.summary;
    const peak = Number(summary.peak_threat ?? 0);
    const dangerCount = Number(summary.zone_counts?.danger ?? 0);
    const tone = dangerCount > 0 || peak >= 60 ? "danger" : peak >= 25 ? "caution" : "safe";
    if (el.cmdThreatValue) el.cmdThreatValue.textContent = peak.toFixed(1);
    if (el.cmdThreatSub) el.cmdThreatSub.textContent = `${dangerCount} danger cells · Step t=${threat.step}`;
    setDotTone(el.cmdThreatDot, tone);
    setEngineBadge(el.engThreatBadge, tone, tone === "danger" ? "High" : tone === "caution" ? "Elevated" : "Low");
    if (el.engThreatDetail) el.engThreatDetail.textContent = `Peak ${peak.toFixed(1)} · Mean ${Number(summary.mean_threat ?? 0).toFixed(1)}`;
    if (dangerCount > 0) alerts.push({ level: "warn", text: `${dangerCount} seismic danger zones at t=${threat.step}.` });
  } else {
    if (el.cmdThreatValue) el.cmdThreatValue.textContent = "Standby";
    if (el.cmdThreatSub) el.cmdThreatSub.textContent = "Open Threat view to simulate";
    setDotTone(el.cmdThreatDot, "muted");
    setEngineBadge(el.engThreatBadge, "safe", "Standby");
    if (el.engThreatDetail) el.engThreatDetail.textContent = "Simulated seismic threat";
  }

  // 4. Active Missions + Pathfinding Engine
  if (state.appMode === "survival" && survival?.nearest_help) {
    const reachable = (survival.nearest_help.destinations || []).filter((d) => d.reachable);
    const decision = survival.stay_or_move?.decision || "STAY";
    if (el.cmdMissionsValue) el.cmdMissionsValue.textContent = `${reachable.length} Routes`;
    if (el.cmdMissionsSub) el.cmdMissionsSub.textContent = `Decision: ${decision}`;
    setDotTone(el.cmdMissionsDot, reachable.length > 0 ? "ok" : "danger");
    setEngineBadge(el.engPathBadge, reachable.length > 0 ? "safe" : "danger", reachable.length > 0 ? "Routed" : "Blocked");
    if (el.engPathDetail) el.engPathDetail.textContent = `${reachable.length} reachable help points`;
    if (reachable.length === 0) alerts.push({ level: "crit", text: "No reachable help route — stay and shelter." });
    if (survival.stay_or_move?.emergency_symptoms) alerts.push({ level: "crit", text: "Emergency symptoms reported — do not move on foot." });
  } else if (plan) {
    const feasibleCount = (plan.ranked_sites || []).filter((s) => s.feasible).length;
    if (el.cmdMissionsValue) el.cmdMissionsValue.textContent = `${feasibleCount}/${plan.ranked_sites?.length ?? 0}`;
    if (el.cmdMissionsSub) {
      el.cmdMissionsSub.textContent = plan.recommended_site
        ? `Recommended: ${plan.recommended_site}`
        : "No feasible site under constraints";
    }
    setDotTone(el.cmdMissionsDot, feasibleCount > 0 ? "ok" : "danger");
    setEngineBadge(el.engPathBadge, "safe", "Standby");
    if (el.engPathDetail) el.engPathDetail.textContent = "A* active in Survival Mode";
    if (feasibleCount === 0) alerts.push({ level: "warn", text: "No extraction site meets current constraints." });
  }

  // 5. Ledger Integrity + Security Engine
  if (health && health.status === "ok") {
    if (el.cmdLedgerValue) el.cmdLedgerValue.textContent = "SQLite OK";
    if (el.cmdLedgerSub) el.cmdLedgerSub.textContent = "DB connected · Ledger module pending";
    setDotTone(el.cmdLedgerDot, "ok");
    setEngineBadge(el.engSecurityBadge, "safe", "DB OK");
    if (el.engSecurityDetail) el.engSecurityDetail.textContent = "SQLite healthy · SHA-256 ledger pending";
  } else if (health === false) {
    if (el.cmdLedgerValue) el.cmdLedgerValue.textContent = "Offline";
    if (el.cmdLedgerSub) el.cmdLedgerSub.textContent = "Health check failed";
    setDotTone(el.cmdLedgerDot, "danger");
    setEngineBadge(el.engSecurityBadge, "danger", "Error");
    if (el.engSecurityDetail) el.engSecurityDetail.textContent = "Health endpoint unreachable";
    alerts.push({ level: "crit", text: "Backend /api/health check failed." });
  }

  if (state.lastErrorMessage) {
    alerts.push({ level: "crit", text: state.lastErrorMessage });
  }

  // Operational Alerts button + popover
  if (el.alertsCount) {
    el.alertsCount.textContent = String(alerts.length);
  }
  if (el.alertsToggleBtn) {
    el.alertsToggleBtn.classList.toggle("has-alerts", alerts.length > 0);
    el.alertsToggleBtn.setAttribute("aria-label", `Operational alerts: ${alerts.length} active`);
  }
  if (el.alertsList) {
    el.alertsList.replaceChildren();
    if (alerts.length === 0) {
      const li = document.createElement("li");
      li.className = "muted-value";
      li.textContent = "No active alerts.";
      el.alertsList.appendChild(li);
    } else {
      for (const item of alerts) {
        const li = document.createElement("li");
        li.className = `alert-item is-${item.level}`;
        const prefix = item.level === "crit" ? "[CRIT] " : "[WARN] ";
        li.textContent = `${prefix}${item.text}`;
        el.alertsList.appendChild(li);
      }
    }
  }
}

async function loadHealthStatus() {
  try {
    const payload = await fetchHealth();
    state.healthData = payload;
    logEvent("info", `Backend health verified (${payload.database || "sqlite"}).`);
  } catch {
    state.healthData = false;
    logEvent("crit", "Backend health check failed.");
  }
  updateCommandOverviewAndEngines();
}

const THEME_STORAGE_KEY = "arrakis-pulse-theme";
const VALID_THEME_CHOICES = new Set(["day", "night", "system"]);
const systemThemeQuery =
  typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: light)")
    : null;

function resolveTheme(preference) {
  if (preference === "system") {
    return systemThemeQuery?.matches ? "day" : "night";
  }
  return preference === "day" ? "day" : "night";
}

function applyTheme(preference, { persist = true } = {}) {
  const validPref = VALID_THEME_CHOICES.has(preference) ? preference : "day";
  const resolved = resolveTheme(validPref);

  document.documentElement.setAttribute("data-theme-preference", validPref);
  document.documentElement.setAttribute("data-theme", resolved);

  for (const button of el.themeButtons) {
    const isActive = button.getAttribute("data-theme-choice") === validPref;
    button.classList.toggle("is-active", isActive);
    button.setAttribute("aria-pressed", String(isActive));
  }

  if (persist) {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, validPref);
    } catch {
      // Ignore storage errors in restricted browsing contexts.
    }
  }
}

function initTheme() {
  let saved = "day";
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    if (VALID_THEME_CHOICES.has(stored)) {
      saved = stored;
    }
  } catch {
    // Fall back to day theme.
  }

  applyTheme(saved, { persist: false });

  if (systemThemeQuery) {
    const handleSystemChange = () => {
      const activePref = document.documentElement.getAttribute("data-theme-preference");
      if (activePref === "system") {
        applyTheme("system", { persist: false });
      }
    };
    if (typeof systemThemeQuery.addEventListener === "function") {
      systemThemeQuery.addEventListener("change", handleSystemChange);
    } else if (typeof systemThemeQuery.addListener === "function") {
      systemThemeQuery.addListener(handleSystemChange);
    }
  }
}

function init() {
  if (!el.svg) {
    return;
  }

  initTheme();
  initMap(el.svg, {
    width: 20,
    height: 20,
    onCellSelect: (x, y) => {
      if (state.appMode === "survival") {
        setCrewPosition(x, y);
      } else {
        selectCell(x, y, { focus: false });
      }
    },
    onZoomChange: (zoomState) => {
      syncZoomControls(zoomState);
    },
  });

  bindEvents();
  syncZoomControls();
  setEventFeedExpanded(window.innerWidth > 768);
  applyAppMode(DEFAULT_APP_MODE);
  applyViewMode(DEFAULT_VIEW_MODE);
  loadHealthStatus();
  loadTerrain(DEFAULT_SEED);
}

init();
