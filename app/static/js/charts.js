/**
 * Lightweight, offline-safe pure SVG/CSS comparison charts for Arrakis Pulse.
 *
 * Uses zero external libraries or CDNs. Displays backend-computed metrics on
 * separate, honest scales:
 *   1. Score & Threat (0 - 100 scale)
 *   2. Estimated Water vs. Water Budget (L scale, 1 WU = 1 L)
 *   3. Expected Spice Yield (separate yield scale)
 */

const SVG_NS = "http://www.w3.org/2000/svg";

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

function createSvgElement(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) {
    el.setAttribute(key, String(value));
  }
  return el;
}

/**
 * Create a single chart panel with an accessible heading and SVG bar chart.
 */
function buildChartCard(title, scaleLabel, rows, { maxScale, referenceLine = null, ariaLabel }) {
  const card = document.createElement("div");
  card.className = "chart-card";

  const header = document.createElement("div");
  header.className = "chart-card-header";

  const heading = document.createElement("h3");
  heading.textContent = title;

  const scale = document.createElement("span");
  scale.className = "chart-scale-label";
  scale.textContent = scaleLabel;

  header.appendChild(heading);
  header.appendChild(scale);
  card.appendChild(header);

  const labelWidth = 108;
  const barAreaWidth = 220;
  const valueWidth = 64;
  const rowHeight = 28;
  const topPad = 14;
  const bottomPad = 16;
  const totalWidth = labelWidth + barAreaWidth + valueWidth;
  const totalHeight = topPad + rows.length * rowHeight + bottomPad;

  const svg = createSvgElement("svg", {
    class: "comparison-chart-svg",
    viewBox: `0 0 ${totalWidth} ${totalHeight}`,
    role: "img",
    "aria-label": ariaLabel,
  });

  // Subtle background track area
  svg.appendChild(
    createSvgElement("rect", {
      x: labelWidth,
      y: topPad - 4,
      width: barAreaWidth,
      height: rows.length * rowHeight + 4,
      rx: 4,
      fill: "var(--chart-track-area, rgba(255, 255, 255, 0.03))",
    })
  );

  rows.forEach((row, index) => {
    const cy = topPad + index * rowHeight + rowHeight / 2;
    const barY = cy - 7;

    const label = createSvgElement("text", {
      x: labelWidth - 8,
      y: cy,
      "text-anchor": "end",
      "dominant-baseline": "central",
      class: "chart-label-text",
    });
    label.textContent = row.label;
    svg.appendChild(label);

    const track = createSvgElement("rect", {
      x: labelWidth,
      y: barY,
      width: barAreaWidth,
      height: 14,
      rx: 3,
      fill: "var(--chart-track-bar, rgba(255, 255, 255, 0.06))",
    });
    svg.appendChild(track);

    if (row.unavailable) {
      const naText = createSvgElement("text", {
        x: labelWidth + barAreaWidth + 8,
        y: cy,
        "dominant-baseline": "central",
        class: "chart-value-text is-muted",
      });
      naText.textContent = "N/A";
      svg.appendChild(naText);
      return;
    }

    const ratio = maxScale > 0 ? clamp(row.value / maxScale, 0, 1) : 0;
    const fillWidth = Math.max(ratio > 0 ? 2 : 0, ratio * barAreaWidth);

    const bar = createSvgElement("rect", {
      x: labelWidth,
      y: barY,
      width: fillWidth.toFixed(1),
      height: 14,
      rx: 3,
      fill: row.color,
    });
    const titleEl = createSvgElement("title");
    titleEl.textContent = `${row.label}: ${row.valueText}`;
    bar.appendChild(titleEl);
    svg.appendChild(bar);

    const valueText = createSvgElement("text", {
      x: labelWidth + barAreaWidth + 8,
      y: cy,
      "dominant-baseline": "central",
      class: "chart-value-text",
    });
    valueText.textContent = row.valueText;
    svg.appendChild(valueText);
  });

  if (referenceLine && maxScale > 0) {
    const refRatio = clamp(referenceLine.value / maxScale, 0, 1);
    const refX = labelWidth + refRatio * barAreaWidth;
    svg.appendChild(
      createSvgElement("line", {
        x1: refX.toFixed(1),
        y1: topPad - 6,
        x2: refX.toFixed(1),
        y2: topPad + rows.length * rowHeight + 2,
        stroke: "var(--chart-ref-line, #f4be66)",
        "stroke-width": 1.6,
        "stroke-dasharray": "4 3",
      })
    );
    const refLabel = createSvgElement("text", {
      x: refX.toFixed(1),
      y: topPad + rows.length * rowHeight + 13,
      "text-anchor": refRatio > 0.78 ? "end" : "middle",
      class: "chart-ref-text",
    });
    refLabel.textContent = referenceLine.label;
    svg.appendChild(refLabel);
  }

  card.appendChild(svg);
  return card;
}

/**
 * Clear rendered comparison charts.
 */
export function clearComparisonCharts(container) {
  if (container) {
    container.replaceChildren();
  }
}

/**
 * Render separate-scale comparison charts from the /api/scenarios/compare response.
 * Preserves the exact scenario order returned by the backend.
 *
 * @param {HTMLElement} container - Target container element.
 * @param {object} comparisonData - Response payload from GET /api/scenarios/compare.
 */
export function renderComparisonCharts(container, comparisonData) {
  if (!container) {
    return;
  }
  container.replaceChildren();

  const scenarios = comparisonData?.scenarios;
  if (!Array.isArray(scenarios) || scenarios.length === 0) {
    return;
  }

  const budget = Number(comparisonData?.constraints?.water_budget ?? 100);

  // 1. Score & Threat (0-100 scale)
  const scoreRows = scenarios.map((item) => {
    const available = Boolean(item.available && item.scores);
    return {
      label: item.label,
      value: available ? Number(item.scores.total_score) : 0,
      valueText: available ? `${Number(item.scores.total_score).toFixed(1)}` : "N/A",
      color: item.outcome === "viable_optimal" ? "#D95B35" : "#D99A45",
      unavailable: !available,
    };
  });

  const threatRows = scenarios.map((item) => {
    const available = Boolean(item.available && item.metrics);
    const threat = available ? Number(item.metrics.threat_level) : 0;
    const zone = item.metrics?.threat_zone;
    const color =
      zone === "danger" ? "#D95B35" : zone === "caution" ? "#D99A45" : "#2d7a82";
    return {
      label: item.label,
      value: threat,
      valueText: available ? `${threat.toFixed(1)}` : "N/A",
      color,
      unavailable: !available,
    };
  });

  // 2. Estimated Water vs. Water Budget (L scale, 1 WU = 1 L — separate from yield)
  const maxWaterValue = Math.max(
    budget,
    ...scenarios
      .filter((item) => item.available && item.metrics)
      .map((item) => Number(item.metrics.estimated_water))
  );
  const waterScale = Math.max(10, Math.ceil((maxWaterValue * 1.1) / 10) * 10);
  const waterRows = scenarios.map((item) => {
    const available = Boolean(item.available && item.metrics);
    const water = available ? Number(item.metrics.estimated_water) : 0;
    return {
      label: item.label,
      value: water,
      valueText: available ? `${water.toFixed(1)} L` : "N/A",
      color: water > budget ? "#D95B35" : "#D99A45",
      unavailable: !available,
    };
  });

  // 3. Expected Spice Yield (separate yield scale)
  const maxYieldValue = Math.max(
    1,
    ...scenarios
      .filter((item) => item.available && item.metrics)
      .map((item) => Number(item.metrics.expected_yield))
  );
  const yieldScale = Math.max(20, Math.ceil((maxYieldValue * 1.15) / 10) * 10);
  const yieldRows = scenarios.map((item) => {
    const available = Boolean(item.available && item.metrics);
    const expectedYield = available ? Number(item.metrics.expected_yield) : 0;
    return {
      label: item.label,
      value: expectedYield,
      valueText: available ? `${expectedYield.toFixed(1)}` : "N/A",
      color: "#D99A45",
      unavailable: !available,
    };
  });

  container.appendChild(
    buildChartCard("Total Score", "Scale: 0–100 pts", scoreRows, {
      maxScale: 100,
      ariaLabel: "Total weighted mission score comparison from 0 to 100.",
    })
  );
  container.appendChild(
    buildChartCard("Threat Exposure", "Scale: 0–100", threatRows, {
      maxScale: 100,
      ariaLabel: "Threat exposure comparison across scenarios from 0 to 100.",
    })
  );
  container.appendChild(
    buildChartCard("Estimated Water", `Scale: 0–${waterScale} L`, waterRows, {
      maxScale: waterScale,
      referenceLine: { value: budget, label: `Budget ${budget.toFixed(0)} L` },
      ariaLabel: `Estimated water consumption in litres compared against budget ${budget} L.`,
    })
  );
  container.appendChild(
    buildChartCard("Expected Spice Yield", `Scale: 0–${yieldScale} units`, yieldRows, {
      maxScale: yieldScale,
      ariaLabel: "Expected simulated spice yield comparison on its own unit scale.",
    })
  );
}

/**
 * Clear the Survival Mode water-consumption chart.
 */
export function clearWaterChart(container) {
  if (container) {
    container.replaceChildren();
  }
}

/**
 * Render a pure SVG/CSS water consumption over-time line chart from the backend's
 * `water_survival.series` array ([{ hour, water_litres }, ...]).
 */
export function renderWaterOverTimeChart(container, waterSurvival) {
  if (!container) {
    return;
  }
  container.replaceChildren();

  const series = waterSurvival?.series;
  if (!Array.isArray(series) || series.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted-value";
    empty.textContent = "Water consumption time-series is unavailable.";
    container.appendChild(empty);
    return;
  }

  const validPoints = series.filter(
    (pt) =>
      pt &&
      typeof pt.hour === "number" &&
      Number.isFinite(pt.hour) &&
      typeof pt.water_litres === "number" &&
      Number.isFinite(pt.water_litres)
  );
  if (validPoints.length === 0) {
    const invalid = document.createElement("p");
    invalid.className = "muted-value";
    invalid.textContent = "Water consumption time-series is invalid.";
    container.appendChild(invalid);
    return;
  }

  const width = 420;
  const height = 165;
  const padLeft = 44;
  const padRight = 16;
  const padTop = 14;
  const padBottom = 30;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const maxHour = Math.max(1, validPoints[validPoints.length - 1].hour);
  const maxWater = Math.max(
    1,
    Number(waterSurvival.water_litres || 0),
    ...validPoints.map((p) => p.water_litres)
  );

  const statusColor =
    waterSurvival.status === "safe"
      ? "#059669"
      : waterSurvival.status === "caution"
        ? "#D99A45"
        : "#D95B35";

  const svg = createSvgElement("svg", {
    class: "water-chart-svg",
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": `Water remaining over ${maxHour} hours starting at ${maxWater.toFixed(1)} litres.`,
  });

  // Horizontal gridlines + Y-axis labels (Litres)
  for (const frac of [0, 0.5, 1]) {
    const y = padTop + plotH * (1 - frac);
    const val = maxWater * frac;
    svg.appendChild(
      createSvgElement("line", {
        x1: padLeft,
        y1: y.toFixed(1),
        x2: padLeft + plotW,
        y2: y.toFixed(1),
        stroke: "var(--chart-gridline, rgba(255, 255, 255, 0.1))",
        "stroke-width": 1,
      })
    );
    const label = createSvgElement("text", {
      x: padLeft - 6,
      y: y.toFixed(1),
      "text-anchor": "end",
      "dominant-baseline": "central",
      class: "chart-label-text",
    });
    label.textContent = `${val.toFixed(1)}L`;
    svg.appendChild(label);
  }

  // X-axis ticks (Hours)
  const tickHours = Array.from(new Set([0, Math.round(maxHour / 2), maxHour]));
  for (const hr of tickHours) {
    const x = padLeft + (hr / maxHour) * plotW;
    const tick = createSvgElement("text", {
      x: x.toFixed(1),
      y: padTop + plotH + 14,
      "text-anchor": hr === 0 ? "start" : hr === maxHour ? "end" : "middle",
      class: "chart-label-text",
    });
    tick.textContent = `${hr}h`;
    svg.appendChild(tick);
  }

  const coords = validPoints.map((pt) => {
    const px = padLeft + (pt.hour / maxHour) * plotW;
    const py = padTop + (1 - clamp(pt.water_litres / maxWater, 0, 1)) * plotH;
    return { px, py, pt };
  });

  const polylinePoints = coords.map((c) => `${c.px.toFixed(1)},${c.py.toFixed(1)}`).join(" ");
  svg.appendChild(
    createSvgElement("polyline", {
      points: polylinePoints,
      fill: "none",
      stroke: statusColor,
      "stroke-width": 2.4,
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
    })
  );

  // Endpoint marker
  const last = coords[coords.length - 1];
  svg.appendChild(
    createSvgElement("circle", {
      cx: last.px.toFixed(1),
      cy: last.py.toFixed(1),
      r: 3.5,
      fill: statusColor,
    })
  );

  const axisCaption = createSvgElement("text", {
    x: padLeft + plotW / 2,
    y: height - 4,
    "text-anchor": "middle",
    class: "chart-scale-label",
  });
  axisCaption.textContent = "Elapsed Time (Hours) · Simulated";
  svg.appendChild(axisCaption);

  container.appendChild(svg);
}
