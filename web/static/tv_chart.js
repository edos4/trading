/* TradingView Lightweight Charts wrapper for paper trade rows. */

window.TVChart = (function createTVChart(preferences = {}) {
  const BG = "#131722";
  const GRID = "#2a2e39";
  const TEXT = "#d1d4dc";
  const DIM = "#787b86";
  const UP = "#26a69a";
  const DOWN = "#ef5350";
  const RSI = "#7e57c2";

  /* Vertical bands as fractions of the price chart, top to bottom: candles,
   * then volume. RSI gets its own chart underneath (see mount). */
  const PRICE_BAND = { top: 0.10, bottom: 0.70 };
  const VOLUME_BAND = { top: 0.80, bottom: 1 };
  const RSI_PANE_HEIGHT = 170;
  const RSI_OVERBOUGHT = 70;
  const RSI_OVERSOLD = 30;
  /* A hair either side of 0-100 so the line and guides never touch the edge. */
  const RSI_FLOOR = -2;
  const RSI_CEILING = 102;

  const margins = band => ({ top: band.top, bottom: 1 - band.bottom });

  let chart = null;
  let rsiChart = null;
  let diiChart = null;
  let diiLegend = null;
  let cleanup = [];
  let tools = null;
  let currentDraftKey = null;
  let preview = false;
  const drafts = preferences.drafts || new Map();
  /* Overlays the reader can hide. The state lives here rather than in the
   * panes, so hiding a pane and re-mounting the chart are the same operation
   * and the choice sticks for every chart opened afterwards, including after a
   * reload or a jump to another tab. */
  const viewKey = preferences.viewKey || "chart-view";
  const view = { patterns: true, vwap: true, rsi: true, dii: true, ...preferences.defaults };
  try {
    const saved = JSON.parse(localStorage.getItem(viewKey) || "null");
    for (const key of Object.keys(view)) {
      if (typeof saved?.[key] === "boolean") view[key] = saved[key];
    }
  } catch (_) { /* storage unavailable: start with every overlay shown */ }
  let vwapMode = "session";
  try {
    const saved = localStorage.getItem("chart-vwap-mode");
    if (["session", "anchored", "rolling"].includes(saved)) vwapMode = saved;
  } catch (_) { /* use the session default */ }
  if (preferences.view) Object.assign(view, preferences.view);
  if (preferences.vwapMode) vwapMode = preferences.vwapMode;

  function vwapSelection(data) {
    return data.vwap_variants?.[vwapMode] || {
      label: "VWAP", data: data.vwap || [], description: "VWAP from saved chart data",
    };
  }

  let lastMount = null;

  function unmount() {
    cleanup.forEach(fn => fn()); cleanup = [];
    lastMount = null;
    tools = null;
    diiLegend = null;
    preview = false;
    if (rsiChart) {
      rsiChart.remove();
      rsiChart = null;
    }
    if (diiChart) { diiChart.remove(); diiChart = null; }
    if (chart) {
      chart.remove();
      chart = null;
    }
  }

  /* Matching logical ranges also need matching plot widths: each chart sizes
   * its price axis from its own labels, otherwise the same bar has a different
   * pixel x in each pane. Recheck after labels or the host size change. */
  function linkTimeScales(...charts) {
    let syncing = false, aligning = false;
    const scales = charts.map(chart => chart.timeScale());
    const widths = charts.map(chart => chart.paneSize().width);
    const pending = new Map();
    const sameRange = (a, b) => a && b &&
      Math.abs(a.from - b.from) < 1e-9 && Math.abs(a.to - b.to) < 1e-9;
    let linkedRange = scales[0].getVisibleLogicalRange();
    function syncRange(scale, range, force = false) {
      if (!range || syncing || aligning) return;
      const current = scale.getVisibleLogicalRange();
      const queued = pending.get(scale);
      if (!force && (sameRange(queued, range) || (!queued && sameRange(current, range)))) return;
      pending.set(scale, range);
      syncing = true;
      try { scale.setVisibleLogicalRange(range); } finally { syncing = false; }
    }
    function alignWidths() {
      if (aligning) return;
      aligning = true;
      try {
        const axes = charts.map(chart => chart.priceScale("right"));
        const width = Math.max(...axes.map(axis => axis.width()));
        if (width > 0) for (const axis of axes) {
          if (axis.options().minimumWidth < width) axis.applyOptions({minimumWidth: width});
        }
        charts.forEach((chart, index) => { widths[index] = chart.paneSize().width; });
      } finally { aligning = false; }
      scales.forEach(scale => syncRange(scale, linkedRange));
    }
    const handlers = charts.map((chart, index) => range => {
      if (!range || syncing || aligning) return;
      const width = chart.paneSize().width;
      const queued = pending.get(scales[index]);
      const reflected = sameRange(queued, range);
      pending.delete(scales[index]);
      // Axis/host resizing changes the native range at the old bar spacing.
      // Keep the user's last range while both panes adopt their new widths.
      // A mirrored API range is applied on a later paint; its callback must
      // not replace a newer user pan on the other pane.
      if (!reflected && (width === widths[index] || !linkedRange)) linkedRange = range;
      widths[index] = width;
      alignWidths();
      // A user can move this pane before its queued mirror has painted.
      // Replace that older action even when the current range already fits.
      if (queued && !reflected) syncRange(scales[index], linkedRange, true);
    });
    scales.forEach((scale, index) => scale.subscribeVisibleLogicalRangeChange(handlers[index]));
    alignWidths();
    return () => {
      scales.forEach((scale, index) => scale.unsubscribeVisibleLogicalRangeChange(handlers[index]));
    };
  }

  // Canvas primitives share the chart's coordinates, resize and screenshot lifecycle.
  function attachPainter(series, paint, zOrder = "normal") {
    const primitive = {
      attached() {}, detached() {}, updateAllViews() {},
      paneViews: () => [{ zOrder: () => zOrder, renderer: () => ({
        draw: target => target.useMediaCoordinateSpace(scope => {
          scope.context.save();
          try { paint(scope); } finally { scope.context.restore(); }
        }),
      }) }],
    };
    series.attachPrimitive(primitive);
    cleanup.push(() => series.detachPrimitive(primitive));
  }

  function paintImbalance(context, points, upSeries, timeScale) {
    const polygon = (a, b) => {
      const orange = a.up + b.up > a.down + b.down;
      const y = [a.up, b.up, b.down, a.down].map(value => upSeries.priceToCoordinate(value));
      if (y.some(value => value == null) || Math.max(...y) === Math.min(...y)) return;
      const gradient = context.createLinearGradient(0, Math.min(...y), 0, Math.max(...y));
      gradient.addColorStop(0, orange ? "rgba(251,140,0,0.55)" : "rgba(41,98,255,0.55)");
      gradient.addColorStop(1, orange ? "rgba(251,140,0,0.02)" : "rgba(41,98,255,0.02)");
      context.fillStyle = gradient;
      context.beginPath(); context.moveTo(a.x, y[0]); context.lineTo(b.x, y[1]);
      context.lineTo(b.x, y[2]); context.lineTo(a.x, y[3]); context.closePath(); context.fill();
    };
    let previous = null;
    for (const row of points) {
      const x = timeScale.timeToCoordinate(row.time);
      if (x == null || !Number.isFinite(row.up) || !Number.isFinite(row.down)) { previous = null; continue; }
      const point = {x, up: row.up, down: row.down};
      if (previous) {
        const a = previous.up - previous.down, b = point.up - point.down;
        if (a * b < 0) {
          const fraction = a / (a - b);
          const value = previous.up + fraction * (point.up - previous.up);
          const cross = {x: previous.x + fraction * (point.x - previous.x), up: value, down: value};
          polygon(previous, cross); polygon(cross, point);
        } else polygon(previous, point);
      }
      previous = point;
    }
  }

  function fmtTime(time) {
    if (time == null) return "";
    if (typeof time === "string") return time;
    if (typeof time === "number") {
      return new Date(time * 1000).toISOString().slice(0, 10);
    }
    if (time.year) {
      const m = String(time.month).padStart(2, "0");
      const d = String(time.day).padStart(2, "0");
      return `${time.year}-${m}-${d}`;
    }
    return String(time);
  }

  /* A rail has only its two endpoint samples. Lightweight Charts autoscales
   * samples inside the viewport, so zooming between both endpoints otherwise
   * omits the visible rail entirely and can clip it off the price pane. Include
   * its interpolated visible extent without extending the line. Clip in pixel
   * coordinates: logical ranges describe bar slots, while the physical plot
   * edges include part of the adjacent slots. */
  function railAutoscale(chart, points) {
    const timeScale = chart.timeScale();
    return original => {
      const info = original();
      // timeScale.width() is zero while this pane's date axis is hidden.
      const width = chart.paneSize().width;
      if (!(width > 0)) return info;
      // The original range rounds to bar slots and can include an endpoint
      // already outside the physical plot. Only visible geometry sets bounds.
      let minValue = Infinity, maxValue = -Infinity;
      for (let i = 1; i < points.length; i++) {
        const a = points[i - 1], b = points[i];
        const x0 = timeScale.timeToCoordinate(a.time), x1 = timeScale.timeToCoordinate(b.time);
        if (x0 == null || x1 == null) continue;
        if (x1 <= x0) continue;
        const left = Math.max(0, x0), right = Math.min(width, x1);
        if (left > right) continue;
        const valueAt = x => a.value + (b.value - a.value) * (x - x0) / (x1 - x0);
        const first = valueAt(left), last = valueAt(right);
        minValue = Math.min(minValue, first, last);
        maxValue = Math.max(maxValue, first, last);
      }
      if (!Number.isFinite(minValue) || !Number.isFinite(maxValue)) return null;
      return {...info, priceRange: {minValue, maxValue}};
    };
  }

  /* Rails are fitted in actual-candle indices. An overlay can introduce an
   * intervening date into the library's shared time scale; preserve the fitted
   * price at every candle rather than letting that date shift the whole rail. */
  function railSamples(points, candles, candleIndices, extraTimes) {
    if (!extraTimes.some(time => points[0].time < time && time < points.at(-1).time)) return points;
    const sampled = [];
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1], b = points[i];
      const start = candleIndices.get(a.time), end = candleIndices.get(b.time);
      if (start == null || end == null || end <= start) return points;
      if (!sampled.length) sampled.push(a);
      for (let j = start + 1; j < end; j++) sampled.push({
        time: candles[j].time, value: a.value + (b.value - a.value) * (j - start) / (end - start),
      });
      sampled.push(b);
    }
    return sampled;
  }

  /* Hiding an overlay keeps its data: re-mount the same payload with the
   * toggled flag, preserving the visible bar range so the view does not jump. */
  function toggleView(key) {
    const target = lastMount;
    if (!target) return;
    const range = chart ? chart.timeScale().getVisibleLogicalRange() : null;
    view[key] = !view[key];
    try { localStorage.setItem(viewKey, JSON.stringify(view)); }
    catch (_) { /* storage unavailable: the choice lasts for this page */ }
    mount(target.el, target.data, target.hooks, range);
  }

  function viewToggles(host, available, data) {
    const items = [
      ["patterns", data.study_label ? "Study lines" : "Patterns",
        data.study_label ? "Show or hide study lines" : "Show or hide pattern overlays and corrections", available.patterns],
      ["vwap", "VWAP", "Show or hide the selected VWAP overlay", available.vwap],
      ["rsi", "RSI", "Show or hide the RSI(14) pane", available.rsi],
      ["dii", "DII", "Show or hide the Directional Imbalance Index pane", available.dii],
    ].filter(item => item[3]);
    if (!items.length) return null;
    const bar = host.ownerDocument.createElement("div");
    bar.className = "chart-view-toggles";
    bar.style.cssText = "display:flex;gap:4px";
    for (const [key, label, hint] of items) {
      const button = host.ownerDocument.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.title = hint;
      button.className = "btn";
      button.style.cssText = "font:11px sans-serif;padding:2px 6px";
      const on = view[key];
      button.setAttribute("aria-pressed", String(on));
      if (on) { button.style.backgroundColor = "#42a5f5"; button.style.color = "#131722"; }
      button.addEventListener("click", () => toggleView(key));
      bar.appendChild(button);
    }
    if (data.vwap_variants) {
      const select = host.ownerDocument.createElement("select");
      select.setAttribute("aria-label", "VWAP calculation");
      select.className = "btn";
      select.style.cssText = "font:11px sans-serif;padding:2px 6px;max-width:300px";
      for (const [mode, variant] of Object.entries(data.vwap_variants)) {
        const option = host.ownerDocument.createElement("option");
        option.value = mode;
        option.textContent = variant.label;
        option.title = variant.description;
        select.appendChild(option);
      }
      select.value = vwapMode;
      select.title = vwapSelection(data).description;
      select.addEventListener("change", () => {
        if (!data.vwap_variants[select.value]) return;
        const target = lastMount;
        if (!target) return;
        const range = chart ? chart.timeScale().getVisibleLogicalRange() : null;
        vwapMode = select.value;
        try { localStorage.setItem("chart-vwap-mode", vwapMode); } catch (_) { /* page-only choice */ }
        mount(target.el, target.data, target.hooks, range);
        if (typeof target.hooks?.onCandle === "function") target.hooks.onCandle(null);
      });
      bar.appendChild(select);
    }
    return bar;
  }

  function paintCustomPrice(context, chart, series, panel, selectedTime, tradeZones) {
    const time = chart.timeScale();
    const x = stamp => time.timeToCoordinate(stamp);
    const y = price => series.priceToCoordinate(price);
    const width = time.options().barSpacing;
    const labels = [];
    const rectangle = (left, right, low, high, color, middle, label, alpha = "2b") => {
      const bottom = y(low), top = y(high);
      if ([left, right, bottom, top].some(value => value == null)) return;
      context.fillStyle = color + alpha;
      context.strokeStyle = color;
      context.setLineDash([]);
      context.fillRect(left, top, right-left, bottom-top);
      context.strokeRect(left, top, right-left, bottom-top);
      if (middle != null) {
        context.strokeStyle = panel.midpoint_color || color;
        context.setLineDash(panel.midpoint_style === "dotted" ? [2, 4] : [6, 4]);
        context.beginPath();
        context.moveTo(left, y(middle));
        context.lineTo(right, y(middle));
        context.stroke();
      }
      if (label) {
        context.fillStyle = color;
        const start = Math.max(2, left+5), end = start+context.measureText(label).width;
        let baseline = top-5;
        while (labels.some(item => Math.abs(item.y-baseline) < 12 && item.start < end && item.end > start)) {
          baseline -= 13;
        }
        labels.push({start, end, y:baseline});
        context.fillText(label, start, baseline);
      }
    };
    context.font = "11px sans-serif";
    const pair = panel.daily_pairs;
    const rows = pair?.snapshots;
    const snapshot = pair?.continuous_box || selectedTime == null ? rows?.at(-1) :
      rows?.findLast(item => item.time <= selectedTime);
    for (const zone of [...(panel.zones || []), ...tradeZones]) {
      const left = x(zone.start), right = x(zone.end);
      if (left == null || right == null) continue;
      if (pair?.continuous_box && zone.middle != null) {
        const extension = snapshot?.time === zone.end ? (pair.offset + pair.width) * width : 0;
        rectangle(left, right + extension, zone.low, zone.high, zone.color, zone.middle, zone.label, "0d");
      } else {
        rectangle(left-width/2, right+width/2, zone.low, zone.high, zone.color, zone.middle, zone.label);
      }
    }
    if (snapshot?.previous) {
      const anchor = x(snapshot.time);
      const left = anchor == null ? null : anchor+pair.offset*width;
      const right = left == null ? null : left+pair.width*width;
      const prior = snapshot.previous;
      const zone = (panel.zones || []).find(item => item.start <= snapshot.time && snapshot.time <= item.end);
      if (!pair.continuous_box) rectangle(left, right, prior.low, prior.high, pair.border, snapshot.midpoint ?? zone?.middle, "");
      if (left != null) {
        [prior, snapshot.developing].forEach((bar, index) => {
          const offset = pair.continuous_box ? Math.round(pair.width * (index ? .7 : .3)) : (index+1)*pair.width/3;
          const center = left + offset * width;
          const halfBody = width * (pair.continuous_box ? 2 : 1.4);
          const color = bar.close >= bar.open ? pair.up : pair.down;
          context.setLineDash([]);
          context.fillStyle = context.strokeStyle = color;
          context.beginPath();
          context.lineWidth = pair.continuous_box ? 2 : 1;
          context.moveTo(center, y(bar.high));
          context.lineTo(center, y(bar.low));
          context.stroke();
          context.lineWidth = 1;
          context.fillRect(center-halfBody, y(Math.max(bar.open,bar.close)),
                           2*halfBody, Math.max(1, y(Math.min(bar.open,bar.close))-y(Math.max(bar.open,bar.close))));
          const label = !index ? "Previous" : snapshot.complete_so_far === false ? "Developing (partial)" : "Developing";
          if (!pair.continuous_box) context.fillText(label, center-width*3, y(bar.high)-7);
        });
      }
    }
    for (const item of panel.markers || []) {
      const center = x(item.time), level = item.price == null ? null : y(item.price);
      if (center == null || level == null) continue;
      context.strokeStyle = context.fillStyle = item.color;
      context.setLineDash([]);
      context.beginPath();
      if (item.shape === "number") {
        const offset = item.text === "3" ? -13 : 13;
        context.arc(center, level+offset, 8, 0, 2*Math.PI);
        context.fill();
        context.fillStyle = "#161913";
        context.textAlign = "center";
        context.fillText(item.text, center, level+offset+4);
        context.textAlign = "start";
      } else if (item.shape === "triangleUp" || item.shape === "triangleDown") {
        const side = item.shape === "triangleUp" ? 1 : -1;
        context.moveTo(center, level + side*4);
        context.lineTo(center+5, level+side*12);
        context.lineTo(center-5, level+side*12);
        context.fill();
      } else {
        context.arc(center, level, item.shape === "ring" ? 7 : 4, 0, 2*Math.PI);
        context.stroke();
      }
      if (item.text && item.shape !== "number" && !pair?.continuous_box) context.fillText(item.text, center+8, level-6);
    }
  }

  function mountOscillator(card, panel, scaleOptions, selectedTime, sessionZone) {
    const osc = panel.oscillator;
    const host = card.ownerDocument.createElement("div");
    host.className = "exp-custom-pane exp-oscillator";
    card.append(host);
    const table = card.ownerDocument.createElement("table");
    table.className = "exp-oscillator-table";
    table.setAttribute("aria-label", "Oscillator readings");
    const caption = panel.trade_focus ? table.createCaption() : null;
    const formatClose = caption && new Intl.DateTimeFormat(undefined, {timeZone: sessionZone,
      month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short"});
    const headings = table.createTHead().insertRow();
    for (const heading of osc.table.columns) {
      const cell = card.ownerDocument.createElement("th");
      cell.scope = "col";
      cell.textContent = heading;
      headings.append(cell);
    }
    const body = table.createTBody();
    const cells = osc.table.rows.at(-1).metrics.map(metric => {
      const row = body.insertRow();
      row.insertCell().textContent = metric.name;
      return [row.insertCell(), row.insertCell(), row.insertCell()];
    });
    host.append(table);
    const band = osc.bands;
    const quantAlgo = osc.style === "quantalgo";
    const positive = value => quantAlgo ? value > 0 : value >= 0;
    const pane = LightweightCharts.createChart(host, scaleOptions);
    const columnOptions = {color: band.up_column, priceLineVisible: false, lastValueVisible: false};
    let columns = quantAlgo ? pane.addHistogramSeries(columnOptions) : null;
    const z = pane.addLineSeries({color: band.positive, lineWidth: quantAlgo ? 3 : 2, priceLineVisible: false, lastValueVisible: false});
    columns ??= pane.addHistogramSeries(columnOptions);
    z.setData(osc.line.data.map(row => ({...row, color: positive(row.value) ? band.positive : band.negative})));
    columns.setData(osc.histogram.data.map(row => row.value == null ? {time: row.time} :
      {...row, color: positive(row.value) ? band.up_column : band.down_column}));
    for (const guide of panel.guides || []) {
      pane.addLineSeries({color: "#f1cb70", lineWidth: 2, priceLineVisible: false, lastValueVisible: false})
        .setData(guide.z);
    }
    const levels = [[0, band.zero]];
    if (!quantAlgo) levels.push([band.upper, band.positive], [band.lower, band.negative]);
    for (const [price, color] of levels) {
      z.createPriceLine({price, color, lineStyle: 2, lineWidth: 1, axisLabelVisible: true});
    }
    for (const level of osc.trade_levels || []) {
      z.createPriceLine({...level, lineStyle: 2, lineWidth: 1, axisLabelVisible: true});
    }
    const overlay = (series, paint) => attachPainter(series, paint, "bottom");
    overlay(z, ({context, mediaSize}) => {
      const upper = z.priceToCoordinate(band.upper), lower = z.priceToCoordinate(band.lower);
      if (upper == null || lower == null) return;
      if (quantAlgo) {
        const scale = pane.timeScale();
        const left = scale.timeToCoordinate(osc.line.data[0].time);
        const right = scale.timeToCoordinate(osc.line.data.at(-1).time);
        if (left == null || right == null) return;
        for (const [edge, limit, color] of [[upper, osc.band_limit, band.positive], [lower, -osc.band_limit, band.negative]]) {
          const outer = z.priceToCoordinate(limit);
          if (outer == null || outer === edge) continue;
          const fade = context.createLinearGradient(0, edge, 0, outer);
          fade.addColorStop(0, color + "66");
          fade.addColorStop(1, color + "00");
          context.fillStyle = fade;
          context.fillRect(left, edge, right - left, outer - edge);
        }
        return;
      }
      context.fillStyle = band.positive + "18";
      context.fillRect(0, 0, mediaSize.width, upper);
      context.fillStyle = band.negative + "18";
      context.fillRect(0, lower, mediaSize.width, mediaSize.height-lower);
    });
    const readings = new Map(osc.table.rows.map(row => [row.time, row]));
    const select = time => {
      const row = readings.get(time) || readings.get(selectedTime) || osc.table.rows.at(-1);
      if (caption) {
        const label = row.time === panel.trade_focus.time ? panel.trade_focus.label : "4h close";
        caption.textContent = label + " · " + formatClose.format(row.first_known_at * 1000);
      }
      row.metrics.forEach((metric, index) => {
        const sign = (value, isChange) => {
          if (value == null || (!quantAlgo && value === 0)) return band.zero;
          return (isChange ? value >= 0 : value > 0) ? band.positive : band.negative;
        };
        const value = n => n == null ? "—" : n.toFixed(2);
        const trend = metric.value == null || (!quantAlgo && metric.value === 0) ? "—" : metric.value > 0 ? "↑" : "↓";
        const items = [value(metric.value), trend,
          (metric.change > 0 || (quantAlgo && metric.change === 0) ? "+" : "") + value(metric.change)];
        cells[index].forEach((cell, column) => {
          cell.style.color = sign(column === 2 ? metric.change : metric.value, column === 2);
          cell.textContent = items[column];
        });
      });
    };
    select(selectedTime);
    pane.timeScale().fitContent();
    return {pane, series: z, select, interval: panel.interval,
      levels: new Map(osc.line.data.map(row => [row.time, row.value]))};
  }

  function mountCustom(el, spec, record = {}, selectedGap) {
    unmount();
    const grid = el.ownerDocument.createElement("div");
    grid.className = spec.layout === "poster-grid" ? "exp-custom-chart exp-custom-poster" : "exp-custom-chart";
    el.replaceChildren(grid);
    const charts = [];
    const focus = spec.panels.find(panel => panel.trade_focus)?.trade_focus;
    const selectedTime = focus?.time ?? record.evidence?.["4h_time"] ?? record.time ?? record.entry_bar_time ?? record.entry_time;
    let gap;
    if (spec.source_id === "048-the-xau-cartel-1E25NS4grY") {
      const gaps = spec.panels.filter(panel => panel.id !== "fvg-retests").flatMap(panel =>
        (panel.zones || []).map(zone => ({...zone, interval: panel.interval,
          key: zone.zone_id ?? `${panel.interval}-${zone.first_known_at}`})));
      gaps.sort((a, b) => b.first_known_at - a.first_known_at);
      const evidence = record.evidence || {};
      gap = gaps.find(item => item.key === selectedGap) ||
        gaps.find(item => item.key === evidence.zone_id ||
          (item.first_known_at === evidence.formed_at && item.interval === evidence.formation)) ||
        gaps.find(item => selectedTime == null || item.first_known_at <= selectedTime) || gaps.at(-1);
      if (gap) {
        const label = el.ownerDocument.createElement("label");
        label.textContent = "Fair value gap ";
        const select = el.ownerDocument.createElement("select");
        const format = new Intl.DateTimeFormat(undefined, {
          timeZone: spec.session_tz, dateStyle: "medium", timeStyle: "short",
        });
        for (const item of gaps) {
          const option = el.ownerDocument.createElement("option");
          option.value = item.key;
          option.textContent = `${item.interval} · ${item.label} · ${format.format(item.first_known_at * 1000)}`;
          select.append(option);
        }
        select.value = gap.key;
        select.addEventListener("change", () => mountCustom(el, spec, {}, select.value));
        label.append(select);
        el.replaceChildren(label, grid);
      }
    }
    let moving = false;
    for (const original of spec.panels) {
      if (gap && original.interval !== gap.interval && original.id !== "fvg-retests") continue;
      let panel = original;
      if (gap) {
        const retests = original.id === "fvg-retests";
        const zones = (original.zones || []).filter(zone => zone.zone_id ? zone.zone_id === gap.key :
          retests ? zone.label.startsWith(gap.interval + " ") && zone.low === gap.low && zone.high === gap.high &&
            zone.first_known_at >= gap.first_known_at : zone.first_known_at === gap.first_known_at);
        const markers = (original.markers || []).filter(marker => marker.zone_id ? marker.zone_id === gap.key :
          !retests && marker.first_known_at === gap.first_known_at);
        panel = {...original, zones, markers};
      }
      const marksTrade = panel.trade_variants ? panel.trade_variants.includes(record.variant) : record.variant === panel.id;
      const card = el.ownerDocument.createElement("section");
      card.className = "exp-custom-panel";
      card.dataset.variant = panel.id;
      card.dataset.selected = String(record.variant === panel.id || marksTrade);
      const heading = el.ownerDocument.createElement("h3");
      heading.textContent = panel.title;
      const legend = el.ownerDocument.createElement("div");
      legend.className = "exp-custom-legend";
      const host = el.ownerDocument.createElement("div");
      host.className = "exp-custom-pane";
      card.append(heading, legend, host);
      grid.append(card);
      const localDate = new Intl.DateTimeFormat(undefined, {timeZone: spec.session_tz, month:"short", day:"numeric"});
      const localTime = new Intl.DateTimeFormat(undefined, {
        timeZone: spec.session_tz, hour:"2-digit", minute:"2-digit", hourCycle:"h23"});
      const options = {
        autoSize: true,
        layout: {background: {color: panel.palette.background}, textColor: TEXT},
        grid: {vertLines: {color: "#20282a"}, horzLines: {color: "#20282a"}},
        localization: {timeFormatter: stamp => panel.interval === "1d" ? localDate.format(stamp*1000) :
          `${localDate.format(stamp*1000)} ${localTime.format(stamp*1000)}`},
        timeScale: {timeVisible: panel.interval !== "1d", secondsVisible: false,
          rightOffset: panel.daily_pairs ? panel.daily_pairs.offset + panel.daily_pairs.width : 0,
          minBarSpacing: 1,
          tickMarkFormatter: (stamp, type) => (type >= 3 && panel.interval !== "1d" ? localTime : localDate).format(stamp*1000)},
        crosshair: {mode: LightweightCharts.CrosshairMode.Normal},
      };
      const pane = LightweightCharts.createChart(host, options);
      const bars = spec.candles[panel.interval] || [];
      const entryBar = record.entry_bar_time ?? record.entry_time;
      const tradeZones = marksTrade && panel.show_trade_bracket && entryBar != null &&
        [record.entry_price, record.stop_loss, record.take_profit].every(Number.isFinite)
        ? [[record.stop_loss, "Stop", "#ff4961"], [record.take_profit, "Target", "#19f4b4"]].map(([level, label, color]) => ({
            start: entryBar, end: record.exit_time ? record.time ?? record.exit_time : bars.at(-1)?.time,
            low: Math.min(level, record.entry_price), high: Math.max(level, record.entry_price), label, color,
          })) : [];
      const pair = panel.daily_pairs?.snapshots;
      const snapshot = pair && (panel.daily_pairs.continuous_box || record.time == null ? pair.at(-1) : pair.findLast(item => item.time <= record.time));
      const overlays = [...(panel.zones || []), ...tradeZones, snapshot?.previous, snapshot?.developing].filter(Boolean);
      const low = overlays.reduce((level, item) => Math.min(level, item.low), Infinity);
      const high = overlays.reduce((level, item) => Math.max(level, item.high), -Infinity);
      const price = pane.addCandlestickSeries({
        upColor: panel.palette.up, wickUpColor: panel.palette.up,
        downColor: panel.palette.down, wickDownColor: panel.palette.down,
        borderVisible: false, priceLineVisible: false, lastValueVisible: false,
        autoscaleInfoProvider: original => {
          const info = original();
          if (!info?.priceRange || !overlays.length) return info;
          return {...info, priceRange: {minValue: Math.min(low, info.priceRange.minValue),
                                      maxValue: Math.max(high, info.priceRange.maxValue)}};
        },
      });
      price.setData(bars);
      for (const guide of panel.guides || []) {
        pane.addLineSeries({color: "#f1cb70", lineWidth: 2, priceLineVisible: false, lastValueVisible: false})
          .setData(guide.price);
      }
      for (const item of panel.lines || []) {
        const key = el.ownerDocument.createElement("span");
        key.textContent = item.name;
        key.style.color = item.color;
        legend.append(key);
        const series = pane.addLineSeries({
          color: item.color, lineWidth: 2, title: item.name, priceLineVisible: false, lastValueVisible: false,
        });
        series.setData(item.data.map(point => point.value == null ? {time: point.time} : point));
      }
      const markers = (panel.markers || []).filter(marker => marker.price == null).map(marker => ({
        ...marker, shape: marker.shape === "triangleUp" ? "arrowUp" : marker.shape === "triangleDown" ? "arrowDown" : marker.shape,
      }));
      if (panel.trade_focus) {
        for (const marker of markers) {
          const key = el.ownerDocument.createElement("span");
          const shape = marker.shape === "circle" ? "●" : marker.shape === "arrowUp" ? "▲" : "▼";
          key.textContent = shape + " " + marker.text;
          key.style.color = marker.color;
          legend.append(key);
          marker.text = "";
        }
      } else if (marksTrade && (record.entry_time || record.exit_time || record.status === "filled")) {
        const entry = entryBar ?? record.timestamp;
        const short = record.action === "SELL";
        if (entry) markers.push({time: entry, shape: "circle", position: short ? "aboveBar" : "belowBar", color: "#77c9ff"});
        if (record.exit_time) {
          const last = record.time ?? (record.exit_reason === "end-date-liquidation" ?
            bars.findLast(bar => bar.time <= record.exit_time)?.time : record.exit_time);
          if (last) markers.push({time: last, shape: "circle", position: short ? "belowBar" : "aboveBar", color: "#ff9da9"});
        }
        const fills = [[short ? "Sell fill" : "Buy fill", "#77c9ff"]];
        if (record.exit_time) fills.push([short ? "Buy fill" : "Sell fill", "#ff9da9"]);
        for (const [caption, color] of fills) {
          const key = el.ownerDocument.createElement("span");
          key.textContent = caption;
          key.style.color = color;
          legend.append(key);
        }
      }
      price.setMarkers(markers.sort((a, b) => a.time - b.time));
      if (panel.zones || tradeZones.length || panel.daily_pairs || (panel.markers || []).some(marker => marker.price != null)) {
        attachPainter(price, ({context}) => paintCustomPrice(context, pane, price, panel, record.time, tradeZones));
      }
      pane.timeScale().fitContent();
      if (gap && bars.length) {
        const focus = panel.id === "fvg-retests" ? selectedTime ?? panel.markers[0]?.time ?? gap.first_known_at : gap.start;
        const index = bars.findIndex(bar => bar.time >= focus);
        const center = index < 0 ? bars.length - 1 : index;
        if (bars.length > 40) pane.timeScale().setVisibleLogicalRange({
          from: Math.max(0, Math.min(center - 16, bars.length - 40)),
          to: Math.min(bars.length - 1, Math.max(center + 23, 39)),
        });
      }
      charts.push({pane, series: price, interval: panel.interval,
        levels: new Map(bars.map(bar => [bar.time, bar.close])), bars});
      if (panel.oscillator) charts.push(mountOscillator(card, panel, options, selectedTime, spec.session_tz));
    }
    for (const current of charts) {
      const follow = event => {
        if (moving) return;
        current.select?.(event.time ?? selectedTime);
        moving = true;
        try {
          for (const target of charts) {
            if (target === current) continue;
            let stamp = event.time;
            if (stamp != null && !target.levels.has(stamp) && target.bars) {
              const containing = target.bars.findLast(bar => bar.time <= stamp && stamp < bar.first_known_at);
              stamp = containing?.time;
            }
            target.select?.(stamp ?? selectedTime);
            const value = target.levels.get(stamp);
            if (value == null) target.pane.clearCrosshairPosition();
            else target.pane.setCrosshairPosition(value, stamp, target.series);
          }
        } finally { moving = false; }
      };
      current.pane.subscribeCrosshairMove(follow);
      cleanup.push(() => current.pane.unsubscribeCrosshairMove(follow));
    }
    for (const interval of new Set(charts.map(item => item.interval))) {
      const aligned = charts.filter(item => item.interval === interval).map(item => item.pane);
      if (aligned.length > 1) cleanup.push(linkTimeScales(...aligned));
    }
    cleanup.push(() => charts.forEach(item => item.pane.remove()));
  }

  function mount(el, data, hooks, restoreRange) {
    unmount();
    if (!el || typeof LightweightCharts === "undefined") {
      throw new Error("TradingView chart library is not loaded");
    }
    const candles = data.candles || [];
    if (candles.length < 2) {
      throw new Error("not enough bars to chart");
    }
    lastMount = {el, data, hooks};
    el.innerHTML = "";
    el.style.display = "";
    el.style.flexDirection = "";
    el.style.position = "relative";
    const rsi = data.rsi14 || [];
    const selectedVwap = vwapSelection(data);
    const identity = data.trade_id || data.entry_time;
    const draftKey = identity ? 'pattern-draft-' + JSON.stringify([
      data.replay_id || 'paper', data.market, data.symbol, data.timeframe,
      data.pattern, data.pattern_version_id, identity,
    ]) : null;
    currentDraftKey = draftKey;
    preview = !!hooks?.readOnly;
    function correct() {
      if (!data.pattern) { window.alert('Select a chart with a target pattern to submit corrections.'); return; }
      if (tools?.pending()) { window.alert('Finish or cancel the current drawing first.'); return; }
      try {
        const key = 'pattern-chart-' + Date.now();
        sessionStorage.setItem(key, JSON.stringify({...data, manual_corrections: tools?.snapshot() || []}));
        window.location.href = '/patterns?chart=' + encodeURIComponent(key);
      } catch (err) { window.alert('Could not open pattern editor: ' + err.message); }
    }
    if (!hooks?.readOnly && view.patterns) {
      const menu = document.createElement("button");
      menu.type = "button";
      menu.textContent = "Correct pattern…";
      menu.className = "btn";
      menu.style.cssText = "position:fixed;z-index:10000";
      menu.hidden = true;
      document.body.appendChild(menu);
      const hide = () => { menu.hidden = true; };
      const context = (event) => {
        event.preventDefault();
        menu.style.left = Math.min(event.clientX, window.innerWidth - 160) + "px";
        menu.style.top = Math.min(event.clientY, window.innerHeight - 45) + "px";
        menu.hidden = false;
        menu.focus();
      };
      menu.onclick = correct;
      el.addEventListener("contextmenu", context);
      document.addEventListener("click", hide);
      menu.onkeydown = (event) => { if (event.key === "Escape") hide(); };
      cleanup.push(() => {
        el.removeEventListener("contextmenu", context);
        document.removeEventListener("click", hide);
        menu.remove();
      });
    }
    /* Lightweight Charts v4 has no sub-panes, so an RSI series needs its own
     * chart under the price chart. Only split the host when a pane is shown. */
    const showRsi = view.rsi && rsi.length > 0;
    const showDii = view.dii && !!data.dii;
    if (hooks?.priceHeight) {
      el.style.height = `${hooks.priceHeight + (showRsi ? RSI_PANE_HEIGHT : 0) + (showDii ? 220 : 0)}px`;
    }
    let priceEl = el;
    let rsiEl = null;
    let diiEl = null;
    if (showRsi || showDii) {
      el.innerHTML = "";
      el.style.display = "flex";
      el.style.flexDirection = "column";
      priceEl = el.ownerDocument.createElement("div");
      priceEl.style.cssText = "flex:1;min-height:0";
      el.appendChild(priceEl);
      if (showRsi) {
        rsiEl = el.ownerDocument.createElement("div");
        rsiEl.style.cssText = `height:${RSI_PANE_HEIGHT}px;flex:none`;
        el.appendChild(rsiEl);
      }
      if (showDii) {
        diiEl = el.ownerDocument.createElement("div");
        diiEl.style.cssText = "height:220px;flex:none;position:relative";
        el.appendChild(diiEl);
      }
      priceEl.style.minHeight = "240px";
      el.style.overflowY = "auto";
    }
    const markers = data.markers || [];
    const toggles = viewToggles(el, {
      patterns: !!((data.segments || []).length || (data.trendlines || []).length
        || markers.some(marker => marker.kind !== "trade" && marker.kind !== "event") || (data.manual_corrections || []).length || data.pattern),
      vwap: !!data.vwap_variants || (data.vwap || []).some(row => Number.isFinite(row.value)),
      rsi: rsi.length > 0,
      dii: !!data.dii,
    }, data);
    chart = LightweightCharts.createChart(priceEl, {
      autoSize: true,
      layout: {
        background: { color: BG },
        textColor: TEXT,
        fontFamily: "Trebuchet MS, Roboto, sans-serif",
        fontSize: 12,
      },
      grid: {
        vertLines: { color: GRID },
        horzLines: { color: GRID },
      },
      crosshair: {
        mode: LightweightCharts.CrosshairMode.Normal,
        vertLine: { color: DIM, width: 1, style: 3, labelBackgroundColor: "#363a45" },
        horzLine: { color: DIM, width: 1, style: 3, labelBackgroundColor: "#363a45" },
      },
      rightPriceScale: {
        borderColor: GRID,
        scaleMargins: margins(PRICE_BAND),
      },
      timeScale: {
        borderColor: GRID,
        rightOffset: 4,
        barSpacing: 8,
        minBarSpacing: 0.5,
        // The RSI pane below owns the date axis when it is present.
        visible: !rsiEl && !diiEl,
      },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true },
      handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
    });

    const showVwap = view.vwap && selectedVwap.data.some(row => Number.isFinite(row.value));
    const priceSeries = chart.addCandlestickSeries({
      upColor: UP,
      downColor: DOWN,
      wickUpColor: UP,
      wickDownColor: DOWN,
      borderVisible: false,
    });
    priceSeries.setData(candles);
    if (showVwap) {
      const vwapSeries = chart.addLineSeries({
        title: selectedVwap.label, color: "#ff9800", lineWidth: 2,
        priceLineVisible: false, lastValueVisible: true,
      });
      vwapSeries.setData(selectedVwap.data);
    }

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volumeSeries.priceScale().applyOptions({ scaleMargins: margins(VOLUME_BAND) });
    volumeSeries.setData(data.volume || []);

    for (const level of data.levels || []) {
      priceSeries.createPriceLine({
        price: level.price,
        color: level.color,
        lineWidth: 1,
        lineStyle: LightweightCharts.LineStyle.Dashed,
        axisLabelVisible: true,
        title: level.title,
      });
    }
    const candleMarkers = markers.filter(marker => marker.price == null && (view.patterns || marker.kind === "trade" || marker.kind === "event"));
    if (candleMarkers.length) priceSeries.setMarkers(candleMarkers);
    if (view.patterns) {
      for (const marker of markers.filter(marker => marker.price != null)) {
        const pivot = chart.addLineSeries({
          color: marker.color, lineVisible: false,
          priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        });
        pivot.setData([{ time: marker.time, value: marker.price }]);
        // Parts carrying a reason get their label from PatternNotes, which lays
        // it out together with the reason; the library would draw it alone.
        pivot.setMarkers([{ ...marker, text: marker.reason ? "" : (marker.text || "") }]);
      }
    }

    if (view.patterns && window.PatternNotes) {
      const notes = window.PatternNotes.collect(data);
      if (notes.length) priceSeries.attachPrimitive(window.PatternNotes.create(notes, PRICE_BAND));
    }

    const automaticRails = new Set(view.patterns ? data.trendlines || [] : []);
    const overlays = view.patterns ? [...(data.segments || []), ...automaticRails] : [];
    const candleIndices = new Map(candles.map((row, index) => [row.time, index]));
    const priceTimes = [...new Set(candles.concat(
      data.volume || [], data.pred_candles || [], data.forecast || [],
      view.patterns ? (data.markers || []).filter(marker => marker.price != null) : [],
      overlays.flatMap(segment => segment.data || []),
    ).map(row => row.time))].sort();
    const extraTimes = priceTimes.filter(time => !candleIndices.has(time));
    for (const segment of overlays) {
      if (!segment.data || segment.data.length < 2) continue;
      const points = automaticRails.has(segment)
        ? railSamples(segment.data, candles, candleIndices, extraTimes)
        : segment.data;
      const line = chart.addLineSeries({
        color: segment.color, lineWidth: Math.max(1, Math.min(4, Math.round(segment.width || 2))),
        ...(segment.step ? {lineType: LightweightCharts.LineType.WithSteps} : {}),
        lineStyle: segment.style === "--"
          ? LightweightCharts.LineStyle.Dashed
          : segment.style === ":"
            ? LightweightCharts.LineStyle.Dotted
            : LightweightCharts.LineStyle.Solid,
        priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        autoscaleInfoProvider: automaticRails.has(segment)
          ? railAutoscale(chart, points)
          : undefined,
      });
      line.setData(points);
      if (segment.label) {
        const point = segment.data[Math.floor((segment.data.length - 1) / 2)];
        line.setMarkers([{
          time: point.time,
          position: /lower|support/i.test(segment.label) ? "belowBar" : "aboveBar",
          shape: "circle", size: 0, color: segment.color,
          text: segment.reason ? "" : segment.label,
        }]);
      }
    }

    /* RSI starts after warm-up and forecasts can add dates without predicted
     * candles. Pad every price-pane date with whitespace so both panes use the
     * same logical indices when fitting, zooming or panning the chart. */
    const rsiValues = new Map(rsi.map((row) => [row.time, row.value]));
    const rsiData = priceTimes.map(time => {
      const value = rsiValues.get(time);
      return value == null ? {time} : {time, value};
    });

    let predSeries = null;
    let rsiSeries = null;
    if ((data.pred_candles || []).length) {
      predSeries = chart.addCandlestickSeries({
        upColor: "#ffeb3b",
        downColor: "#f9a825",
        wickUpColor: "#ffeb3b",
        wickDownColor: "#f9a825",
        borderVisible: false,
        title: "Forecast",
      });
      predSeries.setData(
        (data.pred_candles || []).map((row) => ({
          time: row.time,
          open: row.open,
          high: row.high,
          low: row.low,
          close: row.close,
        }))
      );
    }
    if ((data.forecast || []).length) {
      const forecast = chart.addLineSeries({
        color: data.forecast_color || "#ffeb3b",
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: true,
        title: "Forecast close",
      });
      forecast.setData(data.forecast);
    }
    chart.subscribeCrosshairMove((param) => {
      if (!hooks || typeof hooks.onCandle !== "function") return;
      if (!param || param.time == null) {
        hooks.onCandle(null);
        return;
      }
      const actualBar = param.seriesData.get(priceSeries);
      const bar = actualBar || (predSeries && param.seriesData.get(predSeries));
      if (!bar) {
        hooks.onCandle(null);
        return;
      }
      const predicted = !!(predSeries && param.seriesData.get(predSeries) && !actualBar);
      hooks.onCandle({
        time: fmtTime(param.time),
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
        predicted,
      });
    });
    chart.timeScale().fitContent();

    if (rsiEl) {
      rsiChart = LightweightCharts.createChart(rsiEl, {
        autoSize: true,
        layout: {
          background: { color: BG },
          textColor: TEXT,
          fontFamily: "Trebuchet MS, Roboto, sans-serif",
          fontSize: 11,
        },
        grid: { vertLines: { color: GRID }, horzLines: { color: GRID } },
        crosshair: {
          mode: LightweightCharts.CrosshairMode.Normal,
          vertLine: { color: DIM, width: 1, style: 3, labelBackgroundColor: "#363a45" },
          horzLine: { color: DIM, width: 1, style: 3, labelBackgroundColor: "#363a45" },
        },
        rightPriceScale: {
          borderColor: GRID,
          // The range is pinned just past 0-100, so the axis never prints
          // impossible values the way a stretched overlay scale would.
          scaleMargins: { top: 0, bottom: 0 },
        },
        timeScale: {
          visible: !diiEl,
          borderColor: GRID,
          rightOffset: 4,
          barSpacing: 8,
          minBarSpacing: 0.5,
        },
        handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true },
        handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
      });
      rsiSeries = rsiChart.addLineSeries({
        color: RSI,
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: true,
        crosshairMarkerVisible: false,
        priceFormat: { type: "price", precision: 1, minMove: 0.1 },
      });
      rsiSeries.applyOptions({
        autoscaleInfoProvider: () => ({
          priceRange: { minValue: RSI_FLOOR, maxValue: RSI_CEILING },
        }),
      });
      for (const level of [RSI_OVERBOUGHT, RSI_OVERSOLD]) {
        rsiSeries.createPriceLine({
          price: level,
          color: DIM,
          lineWidth: 1,
          lineStyle: LightweightCharts.LineStyle.Dashed,
          axisLabelVisible: true,
          title: String(level),
        });
      }
      rsiSeries.setData(rsiData);
      if (view.patterns) {
        for (const segment of data.rsi_segments || []) {
          if (!segment.data || segment.data.length < 2) continue;
          const line = rsiChart.addLineSeries({
            color: segment.color || RSI, lineWidth: 2,
            priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
          });
          line.setData(segment.data);
        }
      }
      rsiChart.timeScale().fitContent();
      if (!diiEl) cleanup.push(linkTimeScales(chart, rsiChart));
      // Hovering the oscillator still reports the candle under the cursor.
      rsiChart.subscribeCrosshairMove((param) => {
        if (!hooks || typeof hooks.onCandle !== "function") return;
        const time = param && param.time != null ? fmtTime(param.time) : null;
        const bar = time == null ? null : candles.find((c) => c.time === time);
        hooks.onCandle(bar ? { ...bar } : null);
      });
    }

    if (diiEl) {
      const dii = data.dii;
      const colors = { up: "#FB8C00", down: "#2962FF" };
      diiChart = LightweightCharts.createChart(diiEl, {
        autoSize: true,
        layout: { background: { color: BG }, textColor: TEXT, fontSize: 11 },
        grid: { vertLines: { visible: false }, horzLines: { visible: false } },
        rightPriceScale: { borderColor: GRID, scaleMargins: { top: 0.18, bottom: 0.12 } },
        timeScale: { borderColor: GRID, rightOffset: 4, barSpacing: 8, minBarSpacing: 0.5 },
        crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
      });
      const countSeries = {};
      for (const [field, color] of Object.entries(colors)) {
        const series = diiChart.addLineSeries({ color, lineWidth: 1, title: field, priceLineVisible: false,
          priceFormat: { type: "price", precision: 0, minMove: 1 }, lastValueVisible: false });
        series.setData(dii[field] || []);
        countSeries[field] = series;
        const band = chart.addLineSeries({ color, lineWidth: 1, priceLineVisible: false,
          lastValueVisible: false, crosshairMarkerVisible: false });
        band.setData(dii[field === "up" ? "upper" : "lower"] || []);
      }
      const downValues = new Map((dii.down || []).map(row => [row.time, row.value]));
      const countPoints = (dii.up || []).map(row => ({time: row.time, up: row.value, down: downValues.get(row.time)}));
      attachPainter(countSeries.up, ({context}) => {
        paintImbalance(context, countPoints, countSeries.up, diiChart.timeScale());
      }, "bottom");
      const lastTime = candles[candles.length - 1]?.time;
      const latest = field => (dii[field] || []).find(row => row.time === lastTime)?.value;
      attachPainter(countSeries.up, ({context, mediaSize}) => {
        const x = diiChart.timeScale().timeToCoordinate(lastTime);
        if (x == null || x < 0 || x > mediaSize.width) return;
        context.font = "11px sans-serif";
        for (const [field, percent] of [["up", "bulls"], ["down", "bears"]]) {
          const value = latest(field), share = latest(percent);
          if (!Number.isFinite(value)) continue;
          const y = countSeries[field].priceToCoordinate(value);
          if (y == null) continue;
          context.fillStyle = colors[field];
          context.fillText(Number.isFinite(share) ? `${share.toFixed(2)}%` : "—", Math.min(x + 8, mediaSize.width - 55),
            y + (latest("up") === latest("down") ? (field === "up" ? -7 : 13) : (value > latest(field === "up" ? "down" : "up") ? -7 : 13)));
        }
      });
      const extrema = Object.fromEntries(["upper", "lower"].map(field =>
        [field, new Map((dii[field] || []).map(row => [row.time, row.value]))]));
      attachPainter(priceSeries, ({context}) => {
        context.font = "10px sans-serif";
        context.textAlign = "center";
        // Like Pine's last-bar labels, mark only events in the displayed calculation period.
        for (const bar of candles.slice(-dii.period)) {
          const x = chart.timeScale().timeToCoordinate(bar.time);
          if (x == null) continue;
          for (const [field, price, extreme, offset] of [
            ["up", bar.high, extrema.upper.get(bar.time), -8],
            ["down", bar.low, extrema.lower.get(bar.time), 14],
          ]) {
            if (!Number.isFinite(extreme) || price !== extreme) continue;
            const y = priceSeries.priceToCoordinate(price);
            if (y == null) continue;
            context.fillStyle = colors[field]; context.fillText("+1", x, y + offset);
          }
        }
        context.textAlign = "start";
      });
      const legend = el.ownerDocument.createElement("div");
      legend.style.cssText = "position:absolute;left:8px;top:4px;z-index:2;color:#d1d4dc;pointer-events:none;font-size:11px";
      diiEl.appendChild(legend);
      diiLegend = legend;
      const readout = time => {
        const value = field => (dii[field] || []).find(row => row.time === time)?.value;
        const fmt = (field, percent = false) => Number.isFinite(value(field))
          ? value(field).toFixed(percent ? 1 : 0) + (percent ? "%" : "") : "—";
        const ready = Number.isFinite(value("up")) && Number.isFinite(value("down"));
        legend.textContent = `DII (${dii.length}, ${dii.period}) · ${time} · ${time === candles[candles.length - 1]?.time ? "last displayed bar · " : ""}Up ${fmt("up")} · Down ${fmt("down")} · Bulls ${fmt("bulls", true)} · Bears ${fmt("bears", true)}${ready ? "" : " · warmup / unavailable"}`;
      };
      readout(candles[candles.length - 1]?.time);
      diiChart.timeScale().fitContent();
      cleanup.push(linkTimeScales(...[chart, rsiChart, diiChart].filter(Boolean)));
      const paneCharts = [chart, rsiChart, diiChart].filter(Boolean);
      let syncingCrosshair = false;
      for (const source of paneCharts) {
        const handler = param => {
          if (syncingCrosshair) return;
          syncingCrosshair = true;
          try {
            const time = param?.time == null ? null : fmtTime(param.time);
            const bar = candles.find(row => row.time === time);
            readout(time || candles[candles.length - 1]?.time);
            if (source === diiChart && typeof hooks?.onCandle === "function") hooks.onCandle(bar || null);
            for (const target of paneCharts) {
              if (target === source) continue;
              if (!bar) target.clearCrosshairPosition();
              else if (target === chart) target.setCrosshairPosition(bar.close, time, priceSeries);
              else if (target === rsiChart) target.setCrosshairPosition(rsiValues.get(time) ?? 50, time, rsiSeries);
              else target.setCrosshairPosition((dii.up || []).find(row => row.time === time)?.value ?? 0, time, countSeries.up);
            }
          } finally { syncingCrosshair = false; }
        };
        source.subscribeCrosshairMove(handler);
        cleanup.push(() => source.unsubscribeCrosshairMove(handler));
      }
    }

    if (window.ChartDraw && view.patterns) {
      const panes = [{ el: priceEl, chart, series: priceSeries, pane: "price" }];
      if (rsiSeries) panes.push({ el: rsiEl, chart: rsiChart, series: rsiSeries, pane: "rsi" });
      let saved = data.manual_corrections || [];
      if ((!hooks?.readOnly || hooks?.includeDrafts) && draftKey) {
        try { saved = JSON.parse(sessionStorage.getItem(draftKey)) || drafts.get(draftKey) || saved; }
        catch (_) { saved = drafts.get(draftKey) || saved; }
      }
      tools = window.ChartDraw.attach({
        host: el,
        leading: toggles,
        panes,
        times: candles.map((row) => row.time),
        shapes: saved, readOnly: !!hooks?.readOnly, onCorrect: correct,
        toolbarHost: hooks?.toolbarHost || null,
        guidance: (data.trendlines || []).some(line => line.data?.length >= 2)
          ? 'Blue rails: solid confirmed · dashed broken · dotted <3 touches. Corrections have point handles.'
          : undefined,
        onChange(shapes) {
          if (!draftKey || hooks?.readOnly) return;
          drafts.set(draftKey, shapes);
          try { sessionStorage.setItem(draftKey, JSON.stringify(shapes)); }
          catch (_) { /* In-memory drafts still survive modal close/reopen. */ }
        },
      });
      const drawingTools = tools;
      cleanup.push(() => drawingTools.destroy());
      if (!draftKey && !hooks?.readOnly) {
        const warn = event => {
          if (drawingTools.snapshot().length) { event.preventDefault(); event.returnValue = ''; }
        };
        window.addEventListener('beforeunload', warn);
        cleanup.push(() => window.removeEventListener('beforeunload', warn));
      }
    }

    if (toggles && !tools) {
      if (hooks?.toolbarHost) {
        toggles.style.cssText += ";background:#131722;padding:4px 6px";
        hooks.toolbarHost.appendChild(toggles);
        cleanup.push(() => toggles.remove());
      } else {
        toggles.style.cssText += ";position:absolute;top:4px;left:6px;z-index:6;"
          + "background:#131722;padding:2px;border:1px solid " + GRID + ";border-radius:4px";
        el.appendChild(toggles);
      }
    }

    if (restoreRange) chart.timeScale().setVisibleLogicalRange(restoreRange);
  }

  /* Stack every visible pane, including primitives, with optional export text. */
  function captureCanvas(header = []) {
    const shots = [chart, rsiChart, diiChart].filter(Boolean).map(pane => pane.takeScreenshot());
    if (!shots.length) throw new Error("No chart is mounted");
    const out = document.createElement("canvas");
    out.width = Math.max(...shots.map(shot => shot.width));
    const ctx = out.getContext("2d");
    const cssWidth = chart.chartElement?.().clientWidth;
    const scale = cssWidth ? shots[0].width / cssWidth : 1;
    const lines = [];
    for (const row of header.filter(row => row.text)) {
      const font = `${row.bold ? "bold " : ""}${(row.size || 13) * scale}px sans-serif`;
      ctx.font = font;
      let line = "";
      for (const word of String(row.text).split(/\s+/)) {
        const next = line ? `${line} ${word}` : word;
        if (line && ctx.measureText(next).width > out.width - 24 * scale) {
          lines.push({...row, text: line, font});
          line = word;
        } else line = next;
      }
      if (line) lines.push({...row, text: line, font});
    }
    const headerHeight = lines.length
      ? (20 + lines.reduce((height, row) => height + (row.size || 13) + 7, 0)) * scale : 0;
    out.height = headerHeight + shots.reduce((height, shot) => height + shot.height, 0);
    if (headerHeight) {
      ctx.fillStyle = BG;
      ctx.fillRect(0, 0, out.width, headerHeight);
      ctx.textBaseline = "top";
      let top = 12 * scale;
      for (const row of lines) {
        ctx.fillStyle = row.color || TEXT;
        ctx.font = row.font;
        ctx.fillText(row.text, 12 * scale, top);
        top += ((row.size || 13) + 7) * scale;
      }
      ctx.textBaseline = "alphabetic";
    }
    let y = headerHeight;
    for (const shot of shots) { ctx.drawImage(shot, 0, y); y += shot.height; }
    if (diiLegend) {
      const top = headerHeight + shots.slice(0, -1).reduce((height, shot) => height + shot.height, 0);
      ctx.fillStyle = TEXT; ctx.font = `${11 * scale}px sans-serif`;
      ctx.fillText(diiLegend.textContent, 8 * scale, top + 14 * scale);
    }
    return out;
  }

  function capture(header) {
    return captureCanvas(header).toDataURL("image/png");
  }

  function captureBlob(header) {
    return new Promise((resolve, reject) => captureCanvas(header).toBlob(
      blob => blob ? resolve(blob) : reject(new Error("Could not encode chart image")), "image/png",
    ));
  }

  function canClose() {
    if (preview) return true;
    const count = tools ? tools.snapshot().length : 0;
    if (tools && tools.pending() && !window.confirm('Discard the unfinished drawing? Completed corrections are kept.')) return false;
    if (currentDraftKey || !count) return true;
    return window.confirm('This chart has no stable identity. Discard its corrections?');
  }
  // An export gets its own charts and lifecycle, leaving the modal intact.
  const create = (options) => createTVChart(options || {view: {...view}, vwapMode, drafts});
  return { mount, mountCustom, unmount, capture, captureBlob, canClose, vwapSelection, create };
})();
