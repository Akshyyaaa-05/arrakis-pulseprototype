/**
 * Standalone SVG map renderer for the 20x20 Arrakis Digital Terrain Twin.
 *
 * This module has zero Flask or fetch() dependencies. It creates SVG cells
 * and overlays once in initMap(), then updates attributes in place whenever
 * terrain data, threat data, or the active view mode changes.
 */

const SVG_NS = "http://www.w3.org/2000/svg";

const PADDING = 30;
const CELL_SIZE = 30;
const VALID_VIEW_MODES = new Set(["terrain", "spice", "combined", "threat"]);

const TERRAIN_COLORS = {
  open_desert: "#DFC9A6",
  dunes: "#C98E4B",
  rocky: "#7A7268",
  hazardous: "#9E3D28",
};

const TERRAIN_LABELS = {
  open_desert: "Open Desert",
  dunes: "Dunes",
  rocky: "Rocky",
  hazardous: "Hazardous",
};

const THREAT_ZONE_LABELS = {
  safe: "Safe",
  caution: "Caution",
  danger: "Danger",
};

const DOMINANT_FACTOR_LABELS = {
  calm: "Calm",
  seismic_source: "Seismic Source",
  external_disturbance: "External Disturbance",
  neighbour_propagation: "Neighbour Propagation",
  retained_decay: "Retained Decay",
};

const DEFAULT_THRESHOLDS = {
  safe_max: 25,
  caution_max: 60,
  danger_max: 100,
};

// Spice color ramp stops from 0 (dark basalt) to 100 (bright gold).
const SPICE_STOPS = [
  { value: 0, rgb: [27, 20, 16] },
  { value: 38, rgb: [107, 63, 22] },
  { value: 74, rgb: [229, 154, 46] },
  { value: 100, rgb: [255, 225, 132] },
];

// Internal renderer state (kept private to this module).
const state = {
  svg: null,
  width: 20,
  height: 20,
  onCellSelect: null,
  onZoomChange: null,
  baseViewWidth: 630,
  baseViewHeight: 630,
  zoom: 1,
  panX: 0,
  panY: 0,
  isPanning: false,
  panStartClientX: 0,
  panStartClientY: 0,
  panStartX: 0,
  panStartY: 0,
  suppressNextClick: false,
  cellRects: [],
  cellTitles: [],
  hazardRects: [],
  spiceOverlayRects: [],
  threatOverlayRects: [],
  recHaloOuter: null,
  recHaloInner: null,
  stormLayer: null,
  trailLayer: null,
  routeLayer: null,
  survivalMarkersLayer: null,
  markersLayer: null,
  selectionOuter: null,
  selectionInner: null,
  selectedCoord: null,
  currentTerrain: null,
  currentThreatGrid: null,
  currentThreatIsForecast: false,
  currentThresholds: DEFAULT_THRESHOLDS,
  currentViewMode: "combined",
};

/**
 * Create an SVG element in the required SVG XML namespace.
 * Regular document.createElement() creates HTML elements that do not render inside <svg>.
 */
function createSvgElement(tag, attributes = {}) {
  const element = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attributes)) {
    element.setAttribute(key, String(value));
  }
  return element;
}

/**
 * Clamp a number into [min, max].
 */
function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

/**
 * Linearly interpolate between two RGB color tuples.
 */
function lerpRgb(startRgb, endRgb, ratio) {
  const t = clamp(ratio, 0, 1);
  const r = Math.round(startRgb[0] + (endRgb[0] - startRgb[0]) * t);
  const g = Math.round(startRgb[1] + (endRgb[1] - startRgb[1]) * t);
  const b = Math.round(startRgb[2] + (endRgb[2] - startRgb[2]) * t);
  return `rgb(${r}, ${g}, ${b})`;
}

/**
 * Return the human-readable label for a physical terrain type.
 */
export function formatTerrainLabel(terrainType) {
  return TERRAIN_LABELS[terrainType] || terrainType;
}

/**
 * Return the human-readable label for a threat zone.
 */
export function formatThreatZone(zone) {
  return THREAT_ZONE_LABELS[zone] || zone;
}

/**
 * Return the human-readable label for a threat explanation's dominant factor.
 */
export function formatDominantFactor(factor) {
  return DOMINANT_FACTOR_LABELS[factor] || factor;
}

/**
 * Return the base fill color for a physical terrain type.
 */
export function getTerrainColor(terrainType) {
  return TERRAIN_COLORS[terrainType] || "#6b6259";
}

/**
 * Map a spice density value (0..100) to an RGB string along the heatmap ramp.
 */
export function getSpiceColor(spiceDensity) {
  const clamped = clamp(Number(spiceDensity) || 0, 0, 100);

  for (let i = 0; i < SPICE_STOPS.length - 1; i += 1) {
    const start = SPICE_STOPS[i];
    const end = SPICE_STOPS[i + 1];

    if (clamped <= end.value) {
      const span = end.value - start.value || 1;
      return lerpRgb(start.rgb, end.rgb, (clamped - start.value) / span);
    }
  }

  return "rgb(255, 225, 132)";
}

/**
 * Map a threat score (0..100) into distinct Safe / Caution / Danger color bands
 * while keeping intensity readable inside each band.
 */
export function getThreatColor(threatLevel, thresholds = DEFAULT_THRESHOLDS) {
  const value = clamp(Number(threatLevel) || 0, 0, 100);
  const safeMax = Number(thresholds?.safe_max ?? DEFAULT_THRESHOLDS.safe_max);
  const cautionMax = Number(thresholds?.caution_max ?? DEFAULT_THRESHOLDS.caution_max);

  if (value < safeMax) {
    const ratio = safeMax > 0 ? value / safeMax : 0;
    return lerpRgb([24, 52, 58], [45, 122, 130], ratio);
  }
  if (value < cautionMax) {
    const span = cautionMax - safeMax || 1;
    return lerpRgb([184, 110, 20], [244, 174, 48], (value - safeMax) / span);
  }

  const span = 100 - cautionMax || 1;
  return lerpRgb([184, 38, 28], [242, 74, 62], (value - cautionMax) / span);
}

/**
 * Compute translucent overlay opacity for Threat mode so underlying physical
 * terrain colors and hazard hatching remain distinguishable.
 */
function getThreatOverlayOpacity(threatLevel, thresholds = DEFAULT_THRESHOLDS) {
  const value = clamp(Number(threatLevel) || 0, 0, 100);
  const safeMax = Number(thresholds?.safe_max ?? DEFAULT_THRESHOLDS.safe_max);
  const cautionMax = Number(thresholds?.caution_max ?? DEFAULT_THRESHOLDS.caution_max);

  if (value < 0.05) {
    return 0.14;
  }
  if (value < safeMax) {
    const ratio = safeMax > 0 ? value / safeMax : 0;
    return Number((0.18 + ratio * 0.22).toFixed(2));
  }
  if (value < cautionMax) {
    const span = cautionMax - safeMax || 1;
    return Number((0.48 + ((value - safeMax) / span) * 0.16).toFixed(2));
  }

  const span = 100 - cautionMax || 1;
  return Number((0.68 + ((value - cautionMax) / span) * 0.12).toFixed(2));
}

/**
 * Compute overlay opacity for Combined mode.
 * Capped at 0.56 so underlying terrain colors and hazard hatching stay readable.
 */
function getCombinedOverlayOpacity(spiceDensity) {
  const normalized = clamp((Number(spiceDensity) || 0) / 100, 0, 1);
  if (normalized < 0.06) {
    return 0;
  }
  return Number((0.12 + normalized * 0.44).toFixed(2));
}

/**
 * Read cell coordinates (x, y) from a click or keyboard event using data attributes.
 */
export function getCellCoordsFromEvent(event) {
  const target = event?.target;
  if (!(target instanceof Element)) {
    return null;
  }

  const cellEl = target.closest("[data-x][data-y]");
  if (!cellEl) {
    return null;
  }

  const x = Number.parseInt(cellEl.getAttribute("data-x"), 10);
  const y = Number.parseInt(cellEl.getAttribute("data-y"), 10);
  if (Number.isNaN(x) || Number.isNaN(y)) {
    return null;
  }

  return { x, y };
}

/**
 * Build reusable SVG <defs> (diagonal hatch pattern for hazardous terrain).
 */
function buildDefs() {
  const defs = createSvgElement("defs");

  const hazardPattern = createSvgElement("pattern", {
    id: "hazard-hatch",
    width: 8,
    height: 8,
    patternUnits: "userSpaceOnUse",
    patternTransform: "rotate(45)",
  });
  hazardPattern.appendChild(
    createSvgElement("line", {
      x1: 0,
      y1: 0,
      x2: 0,
      y2: 8,
      stroke: "#ffe0cc",
      "stroke-width": 1.6,
      "stroke-opacity": 0.5,
    })
  );

  const dunesPattern = createSvgElement("pattern", {
    id: "dunes-contour",
    width: 12,
    height: 10,
    patternUnits: "userSpaceOnUse",
  });
  dunesPattern.appendChild(
    createSvgElement("path", {
      d: "M 0 5 Q 3 2, 6 5 T 12 5",
      fill: "none",
      stroke: "#5a340e",
      "stroke-width": 1.1,
      "stroke-opacity": 0.28,
    })
  );

  const rockyPattern = createSvgElement("pattern", {
    id: "rocky-speckle",
    width: 10,
    height: 10,
    patternUnits: "userSpaceOnUse",
  });
  rockyPattern.appendChild(
    createSvgElement("path", {
      d: "M 1 3 L 4 1 L 5 4 Z M 6 7 L 9 6 L 8 9 Z",
      fill: "#231f1c",
      "fill-opacity": 0.3,
    })
  );

  const openPattern = createSvgElement("pattern", {
    id: "open-contour",
    width: 14,
    height: 14,
    patternUnits: "userSpaceOnUse",
  });
  openPattern.appendChild(
    createSvgElement("circle", {
      cx: 7,
      cy: 7,
      r: 0.9,
      fill: "#6f5332",
      "fill-opacity": 0.22,
    })
  );

  defs.appendChild(hazardPattern);
  defs.appendChild(dunesPattern);
  defs.appendChild(rockyPattern);
  defs.appendChild(openPattern);
  return defs;
}

/**
 * Build X (top) and Y (left) axis coordinate labels from 0 to width-1 / height-1.
 */
function buildAxes(width, height) {
  const axesLayer = createSvgElement("g", {
    id: "layer-axes",
    "pointer-events": "none",
    fill: "var(--muted, #b9a692)",
    "font-family": "Consolas, 'Courier New', monospace",
    "font-size": 10,
    "text-anchor": "middle",
    "dominant-baseline": "central",
  });

  for (let x = 0; x < width; x += 1) {
    const label = createSvgElement("text", {
      x: PADDING + x * CELL_SIZE + CELL_SIZE / 2,
      y: PADDING / 2,
    });
    label.textContent = String(x);
    axesLayer.appendChild(label);
  }

  for (let y = 0; y < height; y += 1) {
    const label = createSvgElement("text", {
      x: PADDING / 2,
      y: PADDING + y * CELL_SIZE + CELL_SIZE / 2,
    });
    label.textContent = String(y);
    axesLayer.appendChild(label);
  }

  return axesLayer;
}

/**
 * Update cell fills, hazard hatch visibility, spice overlay, threat overlay,
 * and hover tooltips in place from renderer state.
 */
function paintGrid() {
  const terrainData = state.currentTerrain;
  if (!terrainData) {
    return;
  }

  const mode = state.currentViewMode;
  const grid = terrainData.grid;
  const threatGrid = state.currentThreatGrid;
  const thresholds = state.currentThresholds;

  for (let y = 0; y < state.height; y += 1) {
    for (let x = 0; x < state.width; x += 1) {
      const cell = grid[y][x];
      const baseRect = state.cellRects[y][x];
      const titleEl = state.cellTitles[y][x];
      const hazardRect = state.hazardRects[y][x];
      const spiceRect = state.spiceOverlayRects[y][x];
      const threatRect = state.threatOverlayRects[y][x];

      if (mode === "spice") {
        baseRect.setAttribute("fill", getSpiceColor(cell.spice_density));
        hazardRect.setAttribute("opacity", "0");
        spiceRect.setAttribute("opacity", "0");
        spiceRect.removeAttribute("stroke");
        threatRect.setAttribute("opacity", "0");
        threatRect.classList.remove("threat-pulse-cell");
        threatRect.removeAttribute("stroke");
      } else {
        // Keep physical terrain and subtle contour/hazard textures visible in Terrain, Combined, and Threat modes.
        baseRect.setAttribute("fill", getTerrainColor(cell.terrain_type));
        const textureUrl =
          cell.terrain_type === "hazardous"
            ? "url(#hazard-hatch)"
            : cell.terrain_type === "dunes"
              ? "url(#dunes-contour)"
              : cell.terrain_type === "rocky"
                ? "url(#rocky-speckle)"
                : "url(#open-contour)";
        hazardRect.setAttribute("fill", textureUrl);
        const textureOpacity =
          cell.terrain_type === "hazardous"
            ? mode === "threat"
              ? "0.62"
              : "1"
            : mode === "threat"
              ? "0.55"
              : "0.9";
        hazardRect.setAttribute("opacity", textureOpacity);

        if (mode === "combined") {
          spiceRect.setAttribute("fill", getSpiceColor(cell.spice_density));
          spiceRect.setAttribute("opacity", String(getCombinedOverlayOpacity(cell.spice_density)));
          if (cell.spice_density >= 68) {
            spiceRect.setAttribute("stroke", "#ffe184");
            spiceRect.setAttribute("stroke-width", "0.9");
            spiceRect.setAttribute("stroke-opacity", "0.7");
          } else {
            spiceRect.removeAttribute("stroke");
          }
          threatRect.setAttribute("opacity", "0");
          threatRect.classList.remove("threat-pulse-cell");
          threatRect.removeAttribute("stroke");
        } else if (mode === "threat" && threatGrid && threatGrid[y]) {
          const threatValue = Number(threatGrid[y][x] ?? 0);
          const cautionMax = Number(thresholds?.caution_max ?? DEFAULT_THRESHOLDS.caution_max);
          spiceRect.setAttribute("opacity", "0");
          spiceRect.removeAttribute("stroke");
          threatRect.setAttribute("fill", getThreatColor(threatValue, thresholds));
          threatRect.setAttribute(
            "opacity",
            String(getThreatOverlayOpacity(threatValue, thresholds))
          );
          if (threatValue >= cautionMax) {
            threatRect.classList.toggle("threat-pulse-cell", !state.currentThreatIsForecast);
            threatRect.setAttribute("stroke", state.currentThreatIsForecast ? "#ffd166" : "#ff8a80");
            threatRect.setAttribute("stroke-width", "1.1");
            if (state.currentThreatIsForecast) {
              threatRect.setAttribute("stroke-dasharray", "3 2");
            } else {
              threatRect.removeAttribute("stroke-dasharray");
            }
          } else {
            threatRect.classList.remove("threat-pulse-cell");
            threatRect.removeAttribute("stroke");
            threatRect.removeAttribute("stroke-dasharray");
          }
        } else {
          spiceRect.setAttribute("opacity", "0");
          spiceRect.removeAttribute("stroke");
          threatRect.setAttribute("opacity", "0");
          threatRect.classList.remove("threat-pulse-cell");
          threatRect.removeAttribute("stroke");
        }
      }

      const label = formatTerrainLabel(cell.terrain_type);
      const baseTitle = `(${x}, ${y}) ${label} | Spice: ${cell.spice_density.toFixed(1)} | Cost: ${cell.traversal_cost.toFixed(1)}`;
      if (mode === "threat" && threatGrid && threatGrid[y]) {
        const threatValue = Number(threatGrid[y][x] ?? 0);
        titleEl.textContent = `${baseTitle} | Threat: ${threatValue.toFixed(2)}`;
      } else {
        titleEl.textContent = baseTitle;
      }
    }
  }
}

/**
 * Draw Base Camp and Extraction Site markers inside the non-interactive marker layer.
 */
function renderMarkers(terrainData) {
  const layer = state.markersLayer;
  layer.replaceChildren();

  if (!terrainData) {
    return;
  }

  // Base Camp: cyan diamond with dark outer halo for contrast over warm and crimson overlays.
  if (terrainData.base_camp) {
    const cx = PADDING + terrainData.base_camp.x * CELL_SIZE + CELL_SIZE / 2;
    const cy = PADDING + terrainData.base_camp.y * CELL_SIZE + CELL_SIZE / 2;
    const r = 10;
    const points = `${cx},${cy - r} ${cx + r},${cy} ${cx},${cy + r} ${cx - r},${cy}`;

    layer.appendChild(
      createSvgElement("polygon", {
        points,
        fill: "#38bdf8",
        stroke: "#09131c",
        "stroke-width": 2.4,
      })
    );

    const baseText = createSvgElement("text", {
      x: cx,
      y: cy + 0.5,
      fill: "#09131c",
      "font-family": "Consolas, 'Courier New', monospace",
      "font-size": 9,
      "font-weight": 700,
      "text-anchor": "middle",
      "dominant-baseline": "central",
    });
    baseText.textContent = "B";
    layer.appendChild(baseText);
  }

  // Extraction Sites: burnt-orange tactical ring with deep charcoal core and S1/S2/S3 label.
  if (Array.isArray(terrainData.extraction_sites)) {
    terrainData.extraction_sites.forEach((site, index) => {
      const cx = PADDING + site.x * CELL_SIZE + CELL_SIZE / 2;
      const cy = PADDING + site.y * CELL_SIZE + CELL_SIZE / 2;

      layer.appendChild(
        createSvgElement("circle", {
          cx,
          cy,
          r: 10.5,
          fill: "#171717",
          stroke: "#D95B35",
          "stroke-width": 2.4,
        })
      );

      const siteText = createSvgElement("text", {
        x: cx,
        y: cy + 0.5,
        fill: "#F8F6F2",
        "font-family": "Consolas, 'Courier New', monospace",
        "font-size": 9,
        "font-weight": 700,
        "text-anchor": "middle",
        "dominant-baseline": "central",
      });
      siteText.textContent = `S${index + 1}`;
      layer.appendChild(siteText);
    });
  }
}

/**
 * Notify the caller when a cell is selected via click or keyboard.
 */
function emitSelection(x, y, options = {}) {
  if (typeof state.onCellSelect === "function") {
    state.onCellSelect(x, y, options);
  }
}

/**
 * Handle delegated click events on the cells layer.
 */
function handleLayerClick(event) {
  if (state.suppressNextClick) {
    state.suppressNextClick = false;
    return;
  }
  const coords = getCellCoordsFromEvent(event);
  if (!coords) {
    return;
  }
  emitSelection(coords.x, coords.y, { source: "pointer" });
}

/**
 * Handle delegated keyboard navigation (Enter/Space and Arrow keys).
 */
function handleLayerKeyDown(event) {
  const coords = getCellCoordsFromEvent(event);
  if (!coords) {
    return;
  }

  let nextX = coords.x;
  let nextY = coords.y;

  switch (event.key) {
    case "Enter":
    case " ":
      event.preventDefault();
      emitSelection(coords.x, coords.y, { source: "keyboard" });
      return;
    case "ArrowUp":
      nextY = Math.max(0, coords.y - 1);
      break;
    case "ArrowDown":
      nextY = Math.min(state.height - 1, coords.y + 1);
      break;
    case "ArrowLeft":
      nextX = Math.max(0, coords.x - 1);
      break;
    case "ArrowRight":
      nextX = Math.min(state.width - 1, coords.x + 1);
      break;
    default:
      return;
  }

  event.preventDefault();
  highlightCell(nextX, nextY, { focus: true });
  emitSelection(nextX, nextY, { source: "keyboard" });
}

/**
 * Initialize the 20x20 SVG grid structure once and bind delegated listeners.
 *
 * @param {SVGSVGElement} svgElement - Target <svg> element.
 * @param {object} [options]
 * @param {number} [options.width=20] - Grid column count.
 * @param {number} [options.height=20] - Grid row count.
 * @param {Function} [options.onCellSelect] - Callback invoked as (x, y, meta).
 */
function applyViewBox() {
  if (!state.svg) {
    return;
  }
  const viewWidth = state.baseViewWidth / state.zoom;
  const viewHeight = state.baseViewHeight / state.zoom;
  const maxPanX = Math.max(0, state.baseViewWidth - viewWidth);
  const maxPanY = Math.max(0, state.baseViewHeight - viewHeight);

  state.panX = clamp(state.panX, 0, maxPanX);
  state.panY = clamp(state.panY, 0, maxPanY);

  state.svg.setAttribute(
    "viewBox",
    `${state.panX.toFixed(2)} ${state.panY.toFixed(2)} ${viewWidth.toFixed(2)} ${viewHeight.toFixed(2)}`
  );
  state.svg.classList.toggle("is-zoomed", state.zoom > 1);

  if (typeof state.onZoomChange === "function") {
    state.onZoomChange(getMapZoomState());
  }
}

export function getMapZoomState() {
  return {
    zoom: state.zoom,
    minZoom: 1,
    maxZoom: 3,
    panX: state.panX,
    panY: state.panY,
  };
}

export function setMapZoom(nextZoom) {
  const clampedZoom = clamp(Math.round(nextZoom * 2) / 2, 1, 3);
  if (clampedZoom === state.zoom) {
    return getMapZoomState();
  }

  const prevViewW = state.baseViewWidth / state.zoom;
  const prevViewH = state.baseViewHeight / state.zoom;
  const centerX = state.panX + prevViewW / 2;
  const centerY = state.panY + prevViewH / 2;

  state.zoom = clampedZoom;
  const nextViewW = state.baseViewWidth / state.zoom;
  const nextViewH = state.baseViewHeight / state.zoom;
  state.panX = centerX - nextViewW / 2;
  state.panY = centerY - nextViewH / 2;

  applyViewBox();
  return getMapZoomState();
}

export function zoomInMap() {
  return setMapZoom(state.zoom + 0.5);
}

export function zoomOutMap() {
  return setMapZoom(state.zoom - 0.5);
}

export function resetMapZoom() {
  state.zoom = 1;
  state.panX = 0;
  state.panY = 0;
  applyViewBox();
  return getMapZoomState();
}

function handleSvgPointerDown(event) {
  if (state.zoom <= 1 || event.button !== 0) {
    return;
  }
  state.isPanning = true;
  state.suppressNextClick = false;
  state.panStartClientX = event.clientX;
  state.panStartClientY = event.clientY;
  state.panStartX = state.panX;
  state.panStartY = state.panY;
  state.svg.classList.add("is-panning");
}

function handleSvgPointerMove(event) {
  if (!state.isPanning || state.zoom <= 1 || !state.svg) {
    return;
  }
  const rect = state.svg.getBoundingClientRect();
  if (!rect.width || !rect.height) {
    return;
  }

  const dxPx = event.clientX - state.panStartClientX;
  const dyPx = event.clientY - state.panStartClientY;
  if (Math.abs(dxPx) > 6 || Math.abs(dyPx) > 6) {
    state.suppressNextClick = true;
  }

  const viewWidth = state.baseViewWidth / state.zoom;
  const viewHeight = state.baseViewHeight / state.zoom;
  state.panX = state.panStartX - (dxPx / rect.width) * viewWidth;
  state.panY = state.panStartY - (dyPx / rect.height) * viewHeight;
  applyViewBox();
}

function handleSvgPointerUp() {
  if (!state.isPanning) {
    return;
  }
  state.isPanning = false;
  state.svg?.classList.remove("is-panning");
}

export function initMap(
  svgElement,
  { width = 20, height = 20, onCellSelect = null, onZoomChange = null } = {}
) {
  if (!svgElement) {
    throw new Error("initMap requires a valid SVG element.");
  }

  state.svg = svgElement;
  state.width = width;
  state.height = height;
  state.onCellSelect = onCellSelect;
  state.onZoomChange = onZoomChange;
  state.cellRects = [];
  state.cellTitles = [];
  state.hazardRects = [];
  state.spiceOverlayRects = [];
  state.threatOverlayRects = [];
  state.selectedCoord = null;
  state.currentThreatGrid = null;

  const viewWidth = PADDING + width * CELL_SIZE;
  const viewHeight = PADDING + height * CELL_SIZE;
  state.baseViewWidth = viewWidth;
  state.baseViewHeight = viewHeight;
  state.zoom = 1;
  state.panX = 0;
  state.panY = 0;
  applyViewBox();
  svgElement.replaceChildren();

  svgElement.appendChild(buildDefs());
  svgElement.appendChild(buildAxes(width, height));

  const cellsLayer = createSvgElement("g", { id: "layer-cells" });
  // Non-interactive overlay layers guarantee clicks always reach the cells underneath.
  const hazardLayer = createSvgElement("g", { id: "layer-hazard-overlay", "pointer-events": "none" });
  const spiceLayer = createSvgElement("g", { id: "layer-spice-overlay", "pointer-events": "none" });
  const threatLayer = createSvgElement("g", { id: "layer-threat-overlay", "pointer-events": "none" });
  const recommendationLayer = createSvgElement("g", {
    id: "layer-recommendation",
    "pointer-events": "none",
  });
  const stormLayer = createSvgElement("g", {
    id: "layer-storm",
    "pointer-events": "none",
    visibility: "hidden",
  });
  const trailLayer = createSvgElement("g", {
    id: "layer-trail",
    "pointer-events": "none",
    visibility: "hidden",
  });
  const routeLayer = createSvgElement("g", {
    id: "layer-route",
    "pointer-events": "none",
    visibility: "hidden",
  });
  const survivalMarkersLayer = createSvgElement("g", {
    id: "layer-survival-markers",
    "pointer-events": "none",
    visibility: "hidden",
  });
  const markersLayer = createSvgElement("g", { id: "layer-markers", "pointer-events": "none" });
  const selectionLayer = createSvgElement("g", { id: "layer-selection", "pointer-events": "none" });

  for (let y = 0; y < height; y += 1) {
    const rectRow = [];
    const titleRow = [];
    const hazardRow = [];
    const spiceRow = [];
    const threatRow = [];

    for (let x = 0; x < width; x += 1) {
      const px = PADDING + x * CELL_SIZE;
      const py = PADDING + y * CELL_SIZE;

      const cellRect = createSvgElement("rect", {
        class: "terrain-cell",
        x: px,
        y: py,
        width: CELL_SIZE,
        height: CELL_SIZE,
        fill: "#261f1a",
        stroke: "rgba(15, 12, 10, 0.42)",
        "stroke-width": 0.75,
        "data-x": x,
        "data-y": y,
        role: "button",
        tabindex: x === 0 && y === 0 ? "0" : "-1",
        "aria-label": `Cell ${x}, ${y}`,
      });

      const titleEl = createSvgElement("title");
      titleEl.textContent = `(${x}, ${y})`;
      cellRect.appendChild(titleEl);
      cellsLayer.appendChild(cellRect);

      const hazardRect = createSvgElement("rect", {
        x: px,
        y: py,
        width: CELL_SIZE,
        height: CELL_SIZE,
        fill: "url(#hazard-hatch)",
        opacity: "0",
      });
      hazardLayer.appendChild(hazardRect);

      const spiceRect = createSvgElement("rect", {
        x: px,
        y: py,
        width: CELL_SIZE,
        height: CELL_SIZE,
        fill: "#e59a2e",
        opacity: "0",
      });
      spiceLayer.appendChild(spiceRect);

      const threatRect = createSvgElement("rect", {
        x: px,
        y: py,
        width: CELL_SIZE,
        height: CELL_SIZE,
        fill: "#18343a",
        opacity: "0",
      });
      threatLayer.appendChild(threatRect);

      rectRow.push(cellRect);
      titleRow.push(titleEl);
      hazardRow.push(hazardRect);
      spiceRow.push(spiceRect);
      threatRow.push(threatRect);
    }

    state.cellRects.push(rectRow);
    state.cellTitles.push(titleRow);
    state.hazardRects.push(hazardRow);
    state.spiceOverlayRects.push(spiceRow);
    state.threatOverlayRects.push(threatRow);
  }

  // Emerald halo around the recommended extraction site stays visible in every view mode.
  const recHaloOuter = createSvgElement("circle", {
    cx: PADDING,
    cy: PADDING,
    r: 13.5,
    fill: "none",
    stroke: "#0b1713",
    "stroke-width": 4.2,
    visibility: "hidden",
  });
  const recHaloInner = createSvgElement("circle", {
    cx: PADDING,
    cy: PADDING,
    r: 13.5,
    fill: "none",
    stroke: "#34d399",
    "stroke-width": 2.2,
    visibility: "hidden",
  });
  recommendationLayer.appendChild(recHaloOuter);
  recommendationLayer.appendChild(recHaloInner);

  // Two-stroke selection border stays visible on dark, bright, and crimson tiles.
  const selectionOuter = createSvgElement("rect", {
    x: PADDING,
    y: PADDING,
    width: CELL_SIZE,
    height: CELL_SIZE,
    fill: "none",
    stroke: "#0f0c0a",
    "stroke-width": 4.2,
    rx: 2,
    visibility: "hidden",
  });
  const selectionInner = createSvgElement("rect", {
    x: PADDING,
    y: PADDING,
    width: CELL_SIZE,
    height: CELL_SIZE,
    fill: "none",
    stroke: "#ffffff",
    "stroke-width": 2,
    rx: 2,
    visibility: "hidden",
  });
  selectionLayer.appendChild(selectionOuter);
  selectionLayer.appendChild(selectionInner);

  // Two delegated listeners handle all 400 cells cleanly.
  cellsLayer.addEventListener("click", handleLayerClick);
  cellsLayer.addEventListener("keydown", handleLayerKeyDown);

  if (!svgElement.dataset.panBound) {
    svgElement.addEventListener("pointerdown", handleSvgPointerDown);
    window.addEventListener("pointermove", handleSvgPointerMove);
    window.addEventListener("pointerup", handleSvgPointerUp);
    window.addEventListener("pointercancel", handleSvgPointerUp);
    svgElement.dataset.panBound = "true";
  }

  svgElement.appendChild(cellsLayer);
  svgElement.appendChild(hazardLayer);
  svgElement.appendChild(spiceLayer);
  svgElement.appendChild(threatLayer);
  svgElement.appendChild(stormLayer);
  svgElement.appendChild(trailLayer);
  svgElement.appendChild(routeLayer);
  svgElement.appendChild(recommendationLayer);
  svgElement.appendChild(markersLayer);
  svgElement.appendChild(survivalMarkersLayer);
  svgElement.appendChild(selectionLayer);

  state.recHaloOuter = recHaloOuter;
  state.recHaloInner = recHaloInner;
  state.recommendationLayer = recommendationLayer;
  state.stormLayer = stormLayer;
  state.trailLayer = trailLayer;
  state.routeLayer = routeLayer;
  state.survivalMarkersLayer = survivalMarkersLayer;
  state.markersLayer = markersLayer;
  state.selectionLayer = selectionLayer;
  state.selectionOuter = selectionOuter;
  state.selectionInner = selectionInner;
}

/**
 * Render terrain data into the existing SVG grid and update site markers.
 *
 * @param {object} terrainData - Response payload from GET /api/terrain.
 * @param {"terrain"|"spice"|"combined"|"threat"} [viewMode] - Optional visualization mode.
 */
export function renderTerrain(terrainData, viewMode = state.currentViewMode) {
  if (!state.svg) {
    throw new Error("Call initMap() before renderTerrain().");
  }
  if (!terrainData || !Array.isArray(terrainData.grid)) {
    throw new Error("renderTerrain() expected a valid terrain payload with grid[y][x].");
  }

  state.currentTerrain = terrainData;
  if (VALID_VIEW_MODES.has(viewMode)) {
    state.currentViewMode = viewMode;
  }

  paintGrid();
  renderMarkers(terrainData);
}

/**
 * Update the threat overlay from a 2D numeric grid matching the active timestep.
 *
 * @param {number[][]|null} threatGrid - 20x20 numeric grid of threat values (0..100).
 * @param {object} [thresholds] - Zone thresholds from the backend response.
 */
export function renderThreat(
  threatGrid,
  thresholds = DEFAULT_THRESHOLDS,
  { isForecast = false } = {}
) {
  if (!state.svg) {
    return;
  }
  state.currentThreatGrid = Array.isArray(threatGrid) ? threatGrid : null;
  state.currentThresholds = thresholds || DEFAULT_THRESHOLDS;
  state.currentThreatIsForecast = Boolean(isForecast);
  paintGrid();
}

/**
 * Immediately clear cached threat overlay values so stale seed data never displays.
 */
export function clearThreat() {
  state.currentThreatGrid = null;
  state.currentThreatIsForecast = false;
  paintGrid();
}

/**
 * Highlight the recommended extraction site with a non-interactive emerald halo.
 * Pass null to hide the halo when no site is feasible or while changing seeds.
 *
 * @param {{ x: number, y: number }|null} siteCoord
 */
export function setRecommendedSite(siteCoord) {
  if (!state.recHaloOuter || !state.recHaloInner) {
    return;
  }

  if (
    !siteCoord ||
    typeof siteCoord.x !== "number" ||
    typeof siteCoord.y !== "number" ||
    siteCoord.x < 0 ||
    siteCoord.x >= state.width ||
    siteCoord.y < 0 ||
    siteCoord.y >= state.height
  ) {
    clearRecommendedSite();
    return;
  }

  const cx = String(PADDING + siteCoord.x * CELL_SIZE + CELL_SIZE / 2);
  const cy = String(PADDING + siteCoord.y * CELL_SIZE + CELL_SIZE / 2);

  state.recHaloOuter.setAttribute("cx", cx);
  state.recHaloOuter.setAttribute("cy", cy);
  state.recHaloOuter.setAttribute("visibility", "visible");

  state.recHaloInner.setAttribute("cx", cx);
  state.recHaloInner.setAttribute("cy", cy);
  state.recHaloInner.setAttribute("visibility", "visible");
}

/**
 * Hide the recommended extraction site halo ring.
 */
export function clearRecommendedSite() {
  if (!state.recHaloOuter || !state.recHaloInner) {
    return;
  }
  state.recHaloOuter.setAttribute("visibility", "hidden");
  state.recHaloInner.setAttribute("visibility", "hidden");
}

function cellCenter(x, y) {
  return {
    cx: PADDING + x * CELL_SIZE + CELL_SIZE / 2,
    cy: PADDING + y * CELL_SIZE + CELL_SIZE / 2,
  };
}

/**
 * Show or hide Survival Mode SVG layers without disturbing Mission layers.
 */
export function setSurvivalLayersVisible(visible) {
  const survivalValue = visible ? "visible" : "hidden";
  const missionValue = visible ? "hidden" : "visible";
  if (state.stormLayer) state.stormLayer.setAttribute("visibility", survivalValue);
  if (state.trailLayer) state.trailLayer.setAttribute("visibility", survivalValue);
  if (state.routeLayer) state.routeLayer.setAttribute("visibility", survivalValue);
  if (state.survivalMarkersLayer) state.survivalMarkersLayer.setAttribute("visibility", survivalValue);
  if (state.markersLayer) state.markersLayer.setAttribute("visibility", missionValue);
  if (state.recommendationLayer) state.recommendationLayer.setAttribute("visibility", missionValue);
  if (state.selectionLayer) state.selectionLayer.setAttribute("visibility", missionValue);
}

/**
 * Clear all Survival Mode SVG overlay content.
 */
export function clearSurvivalOverlay() {
  state.stormLayer?.replaceChildren();
  state.trailLayer?.replaceChildren();
  state.routeLayer?.replaceChildren();
  state.survivalMarkersLayer?.replaceChildren();
}

/**
 * Render simulated storm cells, recorded trail, selected A* route, and survival
 * markers (water points, shelters, Base Camp, and crew) from actual API data.
 */
export function renderSurvivalOverlay({
  stormCells = [],
  trail = [],
  routePath = [],
  tracebackData = null,
  waterPoints = [],
  shelters = [],
  baseCamp = null,
  crewPosition = null,
  selectedDestination = null,
} = {}) {
  if (!state.svg) {
    return;
  }

  // 1. Storm layer (impassable simulated storm cells)
  state.stormLayer.replaceChildren();
  for (const cell of stormCells) {
    const px = PADDING + cell.x * CELL_SIZE;
    const py = PADDING + cell.y * CELL_SIZE;
    state.stormLayer.appendChild(
      createSvgElement("rect", {
        x: px,
        y: py,
        width: CELL_SIZE,
        height: CELL_SIZE,
        fill: "#4c3f73",
        "fill-opacity": 0.78,
        stroke: "#b8a8eb",
        "stroke-width": 1.1,
      })
    );
  }

  // 2. Recorded trail layer (or highlighted Trace Back return trail when active)
  state.trailLayer.replaceChildren();
  const activeTrail =
    tracebackData && Array.isArray(tracebackData.reversed_trail) && tracebackData.reversed_trail.length > 0
      ? tracebackData.reversed_trail
      : trail;
  const trailStroke =
    tracebackData && tracebackData.blocked
      ? "#ef4444"
      : tracebackData && Array.isArray(tracebackData.danger_cells) && tracebackData.danger_cells.length > 0
        ? "#e59a2e"
        : "#f4be66";

  if (Array.isArray(activeTrail) && activeTrail.length > 1) {
    const points = activeTrail
      .map((pt) => {
        const { cx, cy } = cellCenter(pt.x, pt.y);
        return `${cx},${cy}`;
      })
      .join(" ");
    state.trailLayer.appendChild(
      createSvgElement("polyline", {
        points,
        fill: "none",
        stroke: trailStroke,
        "stroke-width": tracebackData ? 3.0 : 2.4,
        "stroke-dasharray": "4 3",
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        opacity: 0.92,
      })
    );
  }
  if (Array.isArray(activeTrail)) {
    for (const pt of activeTrail) {
      const { cx, cy } = cellCenter(pt.x, pt.y);
      state.trailLayer.appendChild(
        createSvgElement("circle", {
          cx,
          cy,
          r: 2.8,
          fill: trailStroke,
          opacity: 0.9,
        })
      );
    }
  }

  // Distinctly mark Trace Back storm-blocked and danger cells when present.
  if (tracebackData) {
    for (const cell of tracebackData.danger_cells || []) {
      const px = PADDING + cell.x * CELL_SIZE + 2;
      const py = PADDING + cell.y * CELL_SIZE + 2;
      state.trailLayer.appendChild(
        createSvgElement("rect", {
          x: px,
          y: py,
          width: CELL_SIZE - 4,
          height: CELL_SIZE - 4,
          fill: "none",
          stroke: "#e59a2e",
          "stroke-width": 2,
          rx: 3,
        })
      );
    }
    for (const cell of tracebackData.blocked_cells || []) {
      const px = PADDING + cell.x * CELL_SIZE;
      const py = PADDING + cell.y * CELL_SIZE;
      state.trailLayer.appendChild(
        createSvgElement("line", {
          x1: px + 5,
          y1: py + 5,
          x2: px + CELL_SIZE - 5,
          y2: py + CELL_SIZE - 5,
          stroke: "#ff6b6b",
          "stroke-width": 2.6,
          "stroke-linecap": "round",
        })
      );
      state.trailLayer.appendChild(
        createSvgElement("line", {
          x1: px + CELL_SIZE - 5,
          y1: py + 5,
          x2: px + 5,
          y2: py + CELL_SIZE - 5,
          stroke: "#ff6b6b",
          "stroke-width": 2.6,
          "stroke-linecap": "round",
        })
      );
    }
  }

  // 3. Selected A* route layer (differentiates safe vs risky/hazard-crossing routes)
  state.routeLayer.replaceChildren();
  if (Array.isArray(routePath) && routePath.length > 1) {
    const isRiskyRoute = Boolean(
      selectedDestination?.crosses_danger_zone ||
        (selectedDestination?.hazard_exposure && selectedDestination.hazard_exposure > 0)
    );
    const routeColor = isRiskyRoute ? "#f59e0b" : "#34d399";
    const points = routePath
      .map((pt) => {
        const { cx, cy } = cellCenter(pt.x, pt.y);
        return `${cx},${cy}`;
      })
      .join(" ");
    state.routeLayer.appendChild(
      createSvgElement("polyline", {
        points,
        fill: "none",
        stroke: "#09131c",
        "stroke-width": 5.4,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        opacity: 0.88,
      })
    );
    state.routeLayer.appendChild(
      createSvgElement("polyline", {
        points,
        fill: "none",
        stroke: routeColor,
        "stroke-width": 3.1,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        ...(isRiskyRoute ? { "stroke-dasharray": "6 3" } : {}),
      })
    );

    // Waypoint markers make replanned detours around storm patches easy to trace.
    for (let i = 1; i < routePath.length - 1; i += 1) {
      const { cx, cy } = cellCenter(routePath[i].x, routePath[i].y);
      state.routeLayer.appendChild(
        createSvgElement("circle", {
          cx,
          cy,
          r: 2.1,
          fill: routeColor,
          stroke: "#09131c",
          "stroke-width": 0.7,
        })
      );
    }
  }

  // 4. Survival markers (water caches, shelters, selected destination ring, crew)
  state.survivalMarkersLayer.replaceChildren();

  if (selectedDestination) {
    const { cx, cy } = cellCenter(selectedDestination.x, selectedDestination.y);
    state.survivalMarkersLayer.appendChild(
      createSvgElement("circle", {
        cx,
        cy,
        r: 13.5,
        fill: "none",
        stroke: "#34d399",
        "stroke-width": 2.4,
      })
    );
  }

  waterPoints.forEach((wp, idx) => {
    const { cx, cy } = cellCenter(wp.x, wp.y);
    state.survivalMarkersLayer.appendChild(
      createSvgElement("circle", {
        cx,
        cy,
        r: 9.5,
        fill: "#0c4a6e",
        stroke: "#38bdf8",
        "stroke-width": 2,
      })
    );
    const text = createSvgElement("text", {
      x: cx,
      y: cy + 0.5,
      fill: "#e0f2fe",
      "font-family": "Consolas, 'Courier New', monospace",
      "font-size": 8.5,
      "font-weight": 700,
      "text-anchor": "middle",
      "dominant-baseline": "central",
    });
    text.textContent = `W${idx + 1}`;
    state.survivalMarkersLayer.appendChild(text);
  });

  shelters.forEach((sh, idx) => {
    const { cx, cy } = cellCenter(sh.x, sh.y);
    state.survivalMarkersLayer.appendChild(
      createSvgElement("rect", {
        x: cx - 9,
        y: cy - 9,
        width: 18,
        height: 18,
        rx: 3,
        fill: "#064e3b",
        stroke: "#34d399",
        "stroke-width": 2,
      })
    );
    const text = createSvgElement("text", {
      x: cx,
      y: cy + 0.5,
      fill: "#d1fae5",
      "font-family": "Consolas, 'Courier New', monospace",
      "font-size": 8.5,
      "font-weight": 700,
      "text-anchor": "middle",
      "dominant-baseline": "central",
    });
    text.textContent = `H${idx + 1}`;
    state.survivalMarkersLayer.appendChild(text);
  });

  if (baseCamp) {
    const { cx, cy } = cellCenter(baseCamp.x, baseCamp.y);
    const r = 10;
    const points = `${cx},${cy - r} ${cx + r},${cy} ${cx},${cy + r} ${cx - r},${cy}`;
    state.survivalMarkersLayer.appendChild(
      createSvgElement("polygon", {
        points,
        fill: "#38bdf8",
        stroke: "#09131c",
        "stroke-width": 2.2,
      })
    );
    const text = createSvgElement("text", {
      x: cx,
      y: cy + 0.5,
      fill: "#09131c",
      "font-family": "Consolas, 'Courier New', monospace",
      "font-size": 9,
      "font-weight": 700,
      "text-anchor": "middle",
      "dominant-baseline": "central",
    });
    text.textContent = "B";
    state.survivalMarkersLayer.appendChild(text);
  }

  if (crewPosition) {
    const { cx, cy } = cellCenter(crewPosition.x, crewPosition.y);
    state.survivalMarkersLayer.appendChild(
      createSvgElement("circle", {
        cx,
        cy,
        r: 9.5,
        fill: "#0f0c0a",
        stroke: "#ffffff",
        "stroke-width": 2.5,
      })
    );
    const text = createSvgElement("text", {
      x: cx,
      y: cy + 0.5,
      fill: "#f4be66",
      "font-family": "Consolas, 'Courier New', monospace",
      "font-size": 9,
      "font-weight": 700,
      "text-anchor": "middle",
      "dominant-baseline": "central",
    });
    text.textContent = "C";
    state.survivalMarkersLayer.appendChild(text);
  }
}

/**
 * Switch the active map visualization mode without rebuilding SVG nodes.
 *
 * @param {"terrain"|"spice"|"combined"|"threat"} viewMode
 */
export function setViewMode(viewMode) {
  if (!VALID_VIEW_MODES.has(viewMode)) {
    throw new Error(`Unsupported view mode '${viewMode}'.`);
  }
  state.currentViewMode = viewMode;
  paintGrid();
}

/**
 * Move the selection outline to (x, y) and update roving keyboard tabindex.
 *
 * @param {number} x - Column index (0..width-1).
 * @param {number} y - Row index (0..height-1).
 * @param {object} [options]
 * @param {boolean} [options.focus=false] - Focus the cell element for keyboard users.
 */
export function highlightCell(x, y, { focus = false } = {}) {
  if (!state.svg) {
    return;
  }
  if (x < 0 || x >= state.width || y < 0 || y >= state.height) {
    return;
  }

  if (state.selectedCoord) {
    const prevRect = state.cellRects[state.selectedCoord.y]?.[state.selectedCoord.x];
    if (prevRect) {
      prevRect.setAttribute("tabindex", "-1");
      prevRect.removeAttribute("aria-current");
    }
  } else {
    // Clear the initial roving tabindex placed on (0, 0) during initMap().
    state.cellRects[0]?.[0]?.setAttribute("tabindex", "-1");
  }

  const nextRect = state.cellRects[y][x];
  nextRect.setAttribute("tabindex", "0");
  nextRect.setAttribute("aria-current", "true");

  const px = PADDING + x * CELL_SIZE;
  const py = PADDING + y * CELL_SIZE;
  state.selectionOuter.setAttribute("x", String(px));
  state.selectionOuter.setAttribute("y", String(py));
  state.selectionOuter.setAttribute("visibility", "visible");

  state.selectionInner.setAttribute("x", String(px));
  state.selectionInner.setAttribute("y", String(py));
  state.selectionInner.setAttribute("visibility", "visible");

  state.selectedCoord = { x, y };

  if (focus) {
    nextRect.focus();
  }
}
