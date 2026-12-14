/* Independent all-folder historical batches. Text from sources is always textContent. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const terminal = state => ["completed", "completed-with-blockers", "blocked", "failed", "cancelled", "interrupted"].includes(state);
  const state = {sources: [], catalogSources: [], batch: null, selected: null, detail: null, tab: "positions", next: null,
    epoch: 0, tableEpoch: 0, pollBusy: false, rows: [], loadedMore: false, submitting: false,
    recordsKey: null, recordsFinal: false,
    pendingSubmission: null, folderSignature: null, doc: "writeup",
    harness: null, importReady: false, importing: false};
  const label = value => String(value || "").replaceAll("-", " ");
  const clock = () => typeof window.__experimentClock === "function" ? window.__experimentClock() : new Date();
  function zoneParts(timeZone) {
    const parts = {};
    new Intl.DateTimeFormat("en-US", {timeZone, year:"numeric", month:"2-digit", day:"2-digit",
      hour:"2-digit", minute:"2-digit", hourCycle:"h23"}).formatToParts(clock())
      .forEach(part => { if (part.type !== "literal") parts[part.type] = part.value; });
    return parts;
  }
  const padIso = parts => `${parts.year}-${parts.month}-${parts.day}`;
  function addDays(iso, days) {
    const [year, month, day] = iso.split("-").map(Number);
    return new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
  }
  function isWeekday(iso) {
    const [year, month, day] = iso.split("-").map(Number);
    const weekday = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
    return weekday !== 0 && weekday !== 6;
  }
  function previousWeekday(iso) {
    let day = addDays(iso, -1);
    while (!isWeekday(day)) day = addDays(day, -1);
    return day;
  }
  function lastClosedSession(market) {
    const ph = market === "ph";
    const parts = zoneParts(ph ? "Asia/Manila" : "America/New_York");
    let iso = padIso(parts);
    const minutes = Number(parts.hour) * 60 + Number(parts.minute);
    const weekend = !isWeekday(iso);
    // US cash close is 16:00 ET. PSE's cash session is closed before 09:00 and from 15:00.
    const closed = ph ? weekend || minutes < 9 * 60 || minutes >= 15 * 60 : weekend || minutes >= 16 * 60;
    if (!closed) iso = addDays(iso, -1);
    while (!isWeekday(iso)) iso = addDays(iso, -1);
    return iso;
  }
  function evaluableSession(market, end) {
    const final = isWeekday(end) ? end : previousWeekday(end);
    const closed = lastClosedSession(market);
    return final <= closed ? final : closed;
  }
  function currentMark(record) {
    const end = state.batch?.request?.end_date;
    return record.valuation === "stale; security status unresolved" && Boolean(end) &&
      record.mark_date >= evaluableSession(state.batch.request.market, end);
  }
  function shownValuation(record) {
    return currentMark(record) ? "last traded close" : (record.valuation ?? "—");
  }
  function shownLiquidation(record) {
    if (!currentMark(record) || record.liquidation_pnl_estimate != null) return record.liquidation_pnl_estimate;
    const req = state.batch.request;
    const qty = record.qty, current = record.current, unrealized = record.unrealized_pnl;
    if ((req.market === "ph" && req.txn_cost_pct == null) ||
        ![qty, current, unrealized].every(value => typeof value === "number")) return null;
    const short = record.action === "SELL";
    const slip = Number(req.slippage_pct) || 0;
    const price = current * (short ? 1 + slip : 1 - slip);
    const feeRate = req.txn_cost_pct == null ? 0.001 : Number(req.txn_cost_pct);
    const signed = short ? -qty : qty;
    return unrealized + signed * (price - current) - price * qty * feeRate;
  }
  const paintedDocs = new Map();
  let writeup = {};
  let workspaceDocs = {};
  const sourcePath = id => "/api/experiments/sources/" + encodeURIComponent(id);
  const importPath = id => "/api/experiments/imports/" + encodeURIComponent(id);
  const importTerminal = value => ["completed", "blocked", "failed", "interrupted", "cancelled"].includes(value);
  const importParked = value => value === "awaiting_partial_decision";
  const importActive = value => Boolean(value) && !importTerminal(value) && !importParked(value);
  const unpublishedImport = source => Boolean(source?.import_state && source.import_state !== "completed");
  // Generation providers report milestones without progress within a stage.
  const importStagePercent = new Map([
    ["queued", 0], ["preparing", 5], ["downloading", 10], ["verifying", 15],
    ["sampling-frames", 20], ["transcribing", 30], ["evidence-ready", 40],
    ["video-analyzer", 40], ["analyzing", 80], ["additional-frames", 80],
  ]);
  function importStatus(source) {
    const stage = source.import_state === source.import_stage ? label(source.import_state)
      : `${label(source.import_state)} · ${label(source.import_stage)}`;
    if (source.import_state === "completed") return `${stage} · 100%`;
    const estimate = importStagePercent.get(source.import_stage);
    return !importTerminal(source.import_state) && estimate !== undefined ? `${stage} · ${estimate}% estimated` : stage;
  }
  const writeupPath = () => sourcePath(state.selected) + "/writeup";
  const workspaceDoc = name => workspaceDocs.show ? workspaceDocs.documents?.[name] : null;
  const visibleWriteup = source => state.batch ? source.writeup
    : (workspaceDoc("writeup")?.content ?? writeup.view?.content ?? writeup.current?.content ?? source.writeup);
  const visiblePlan = source => state.batch ? source.plan : (workspaceDoc("plan")?.content ?? source.plan);
  const videoPositions = new Map();
  const number = (value, digits = 2) => value == null || !Number.isFinite(Number(value)) ? "—" :
    Number(value).toLocaleString(undefined, {maximumFractionDigits: digits});
  const percent = value => value == null ? "—" : number(value) + "%";
  function node(tag, text, className) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = String(text);
    if (className) el.className = className;
    return el;
  }
  function message(error) {
    $("exp-error").hidden = !error;
    $("exp-error").textContent = error?.message || error || "";
  }
  function path(suffix = "") {
    return "/api/experiments/runs/" + encodeURIComponent(state.batch.id) + "/folders/" +
      encodeURIComponent(state.selected) + suffix;
  }
  const xauSource = "048-the-xau-cartel-1E25NS4grY";
  function performanceLabel(id, name) {
    if (id !== xauSource) return name;
    if (name === "fvg-30m-dale-limit") return "30m FVG · Trader Dale · candle 1 limit";
    const match = /^fvg-(1h|4h)(-midpoint-limit)?-sweep-bos$/.exec(name);
    return match ? match[1] + " FVG · " + (match[2] ? "50% limit" : "15m rejection") : name;
  }
  // Saved 048 runs can include an unfiltered control alongside each qualified setup.
  // Keep the frozen records intact and use the same subset for all performance figures.
  function performanceSummary(id, summary) {
    if (id !== xauSource || !summary?.variants) return summary;
    const names = Object.keys(summary.variants);
    const controls = new Set(names.filter(name => /^fvg-(1h|4h)(-midpoint-limit)?$/.test(name) &&
      Object.hasOwn(summary.variants, name + "-sweep-bos")));
    if (!controls.size) return summary;
    const keep = values => Object.fromEntries(Object.entries(values || {}).filter(([name]) => !controls.has(name)));
    const variants = keep(summary.variants);
    const sum = read => Object.values(variants).reduce((total, v) => total + (read(v) ?? 0), 0);
    return {...summary, variants, equity:keep(summary.equity), hiddenControls:controls,
      signal_count:sum(v => v.funnel?.raw), trade_count:sum(v => v.trade_count), open_count:sum(v => v.open_count)};
  }
  function runFor(id) {
    const run = state.batch?.runs.find(run => run.source === id);
    const summary = performanceSummary(id, run?.summary);
    return summary === run?.summary ? run : {...run, summary};
  }
  function hasCustomCode(source, market) {
    return source.native?.label === "custom code" &&
      (!source.native.markets || source.native.markets.includes(market));
  }
  function availability(source) {
    const market = state.batch?.request.market || $("exp-market").value;
    const borrow = state.batch?.request.short_policy || $("exp-shorts").value || "exclude";
    if (source.requires_borrow && borrow === "exclude") return "blocked";
    const markets = source.native?.markets || source.markets;
    return source.availability === "ready" && markets.includes(market) ? "ready" : "blocked";
  }
  function badge(status) {
    const el = node("span", label(status), "exp-badge"); el.dataset.state = status; return el;
  }
  function variantCount(id) {
    return Object.keys(runFor(id)?.summary?.variants || {}).length;
  }
  function variantWinRate(variant) {
    if (!variant || variant.kind !== "trades") return null;
    const trades = Number(variant.trade_count);
    if (!Number.isFinite(trades) || trades <= 0) return null;
    if (Number.isFinite(variant.wins)) return {value: 100 * variant.wins / trades, trades};
    if (Number.isFinite(variant.win_rate)) return {value: 100 * variant.win_rate, trades};
    return null;
  }
  // Pool closed trades across a folder's trade variants. Averaging the variant
  // percentages would over-weight books that traded less.
  function folderWinRate(summary) {
    let wins = 0, trades = 0;
    for (const variant of Object.values(summary?.variants || {})) {
      if (variant?.kind !== "trades") continue;
      const count = Number(variant.trade_count);
      if (!Number.isFinite(count) || count <= 0) continue;
      const rate = variantWinRate(variant);
      // Never divide a count we cannot classify: that would disagree with the
      // folder's visible Closed trades figure.
      if (!rate) return null;
      wins += Number.isFinite(variant.wins) ? variant.wins : rate.value * count / 100;
      trades += count;
    }
    return trades ? {value: 100 * wins / trades, wins, trades} : null;
  }
  function netPnl(id) {
    const variants = Object.entries(runFor(id)?.summary?.variants || {});
    let best = null;
    for (const [name, variant] of variants) {
      if (!Number.isFinite(variant.net_pnl)) continue;
      if (!best || variant.net_pnl > best.value) {
        best = {name, value: variant.net_pnl,
          peakBasis: variant.account_model === "independent-fixed-notional" ? variant.peak_committed_basis : null};
      }
    }
    return best;
  }
  function pnlText(id) {
    const best = netPnl(id);
    if (!best) return null;
    const currency = runFor(id)?.summary?.currency;
    const multiple = variantCount(id) > 1;
    const winRate = folderWinRate(runFor(id)?.summary);
    return "Net P&L " + number(best.value) + (currency ? " " + currency : "") +
      (best.peakBasis > 0 ? " · " + percent(100 * best.value / best.peakBasis) +
        " of " + number(best.peakBasis) + " peak concurrent entry cost" : "") +
      (winRate ? " · " + percent(winRate.value) + " win rate on " +
        number(winRate.trades, 0) + " closed" : "") +
      (multiple ? " · best of " + variantCount(id) + ": " + performanceLabel(id, best.name) : "");
  }
  function renderFolders() {
    const search = $("exp-search").value.toLowerCase();
    const filter = $("exp-filter").value;
    const market = state.batch?.request.market || $("exp-market").value;
    const signature = JSON.stringify([search,filter,state.selected,$("exp-market").value,
      $("exp-shorts").value,state.batch?.request.short_policy,state.batch?.request.market,state.sources.map(s=>[s.id,s.native?.label,s.native?.markets,Boolean(s.revision),availability(s),runFor(s.id)?.state,variantCount(s.id),netPnl(s.id),folderWinRate(runFor(s.id)?.summary)])]);
    if(signature === state.folderSignature) return;
    state.folderSignature = signature;
    const visible = state.sources.filter(source => {
      const status = runFor(source.id)?.state || availability(source);
      if (!(source.id + " " + source.title).toLowerCase().includes(search)) return false;
      if (filter === "ready") return availability(source) === "ready";
      if (filter === "source-rules") {
        return availability(source) === "ready" && hasCustomCode(source, market) && !source.revision;
      }
      return filter === "all" || status === filter;
    });
    const catalogOrder = new Map(state.sources.map((source, index) => [source.id, index]));
    visible.sort((left, right) => {
      const a = netPnl(left.id), b = netPnl(right.id);
      if (a && b) return b.value - a.value || catalogOrder.get(left.id) - catalogOrder.get(right.id);
      if (a || b) return a ? -1 : 1;
      return catalogOrder.get(left.id) - catalogOrder.get(right.id);
    });
    const fragment = document.createDocumentFragment();
    visible.forEach(source => {
      const button = node("button", null, "exp-folder"); button.type = "button";
      button.setAttribute("aria-pressed", String(source.id === state.selected));
      const status = source.import_state && !importTerminal(source.import_state) ? source.import_state
        : runFor(source.id)?.state || availability(source);
      button.append(node("strong", source.title), badge(status),
        node("small", source.id));
      if (source.native) button.append(node("small", source.native.label, "exp-custom-label"));
      if (source.import_state) button.append(node("small", importStatus(source), "exp-import-status-line"));
      const pnl = pnlText(source.id);
      if (pnl) button.append(node("small", pnl, "exp-pnl"));
      const tested = state.batch ? runFor(source.id)?.summary?.tested_label : source.native?.scope || source.tested_label;
      if (tested) button.append(node("small", tested));
      const count = variantCount(source.id);
      if (count) button.append(node("small", count + (count === 1 ? " variant" : " variants")));
      button.addEventListener("click", () => selectSource(source.id));
      fragment.append(button);
    });
    const list = $("exp-folders"), scroll = list.scrollTop;
    list.replaceChildren(fragment);
    list.scrollTop = scroll;
    $("exp-visible-count").textContent = `${visible.length} of ${state.sources.length} folders`;
    const ready = state.sources.filter(s => availability(s) === "ready").length;
    $("exp-catalog-count").textContent = `${state.sources.length} ${state.sources.length === 1 ? "folder" : "folders"} · ${ready} runnable · ${state.sources.length - ready} blocked`;
  }
  function renderBatch() {
    if (!state.batch) return;
    const batch = state.batch, progress = batch.progress || {};
    state.sources = batch.sources || state.catalogSources.filter(s => batch.runs.some(r => r.source === s.id));
    const total = progress.total_symbols, done = progress.completed_symbols || 0;
    $("exp-status").textContent = `${label(batch.state)}${batch.cancel && !terminal(batch.state) ? " (cancelling…)" : ""} · ${batch.request.market.toUpperCase()} · ` +
      Object.entries(batch.counts).map(([key, count]) => `${count} ${label(key)}`).join(" / ");
    $("exp-progress").value = terminal(batch.state) && !["failed","cancelled","interrupted"].includes(batch.state) ? 100 : total ? 100 * done / total : 0;
    const pace = progress.inflight > 1 ? ` · ${progress.inflight} scanning at once` : "";
    $("exp-progress-label").textContent = total ? `${done} / ${total} symbols${progress.current_symbol ? " · " + progress.current_symbol : ""}${pace}` : label(progress.stage);
    $("exp-run-id").textContent = `${batch.id} · ${batch.request.start_date} → ${batch.request.end_date}`;
    $("exp-cancel").disabled = terminal(batch.state) || Boolean(batch.cancel);
    $("exp-run").disabled = !terminal(batch.state) || state.submitting;
    renderRunScope();
    const errors = progress.data_errors || [];
    $("exp-data-errors").hidden = !errors.length;
    $("exp-data-errors").querySelector("pre").textContent = errors.map(e => `${e.symbol}: ${e.reason}`).join("\n");
    $("exp-frozen").hidden = false;
    const {idempotency_key, symbols: requestedSymbols, ...settings} = batch.request;
    const {symbols, data_errors, ...resolved} = progress;
    $("exp-frozen-settings").textContent = JSON.stringify({settings, resolved,
      requested_symbols: requestedSymbols?.length || (batch.request.n_symbols ? `top ${batch.request.n_symbols}` : "all"),
      enumerated_symbols: symbols?.length,
      failed_symbols: data_errors?.length}, null, 2);
    $("exp-universe").textContent = (symbols || []).join(", ");
    const quality = progress.stage === "queued" ? "" : progress.tape_version ? " · " + (progress.quarantined_rows || 0) + " quarantined history rows"
      : " · Legacy tape: interval, session and fill quality were unverified";
    $("exp-run-id").textContent += quality;
    if (batch.error) message(batch.error);
    renderFolders();
  }
  function stats(summary) {
    const winRate = folderWinRate(summary);
    const values = [[summary.kind === "trades" && state.batch?.progress.tape_version ? "Entry triggers" : "Saved signal records", summary.signal_count], ["Closed trades", summary.trade_count],
      ["Win rate", winRate ? percent(winRate.value) : null, true],
      ["Open positions", summary.open_count], ["Evaluated symbols", summary.coverage?.evaluated_symbols]];
    $("exp-stats").replaceChildren(...values.map(([title, value, formatted]) => {
      const el = node("div", null, "exp-stat");
      el.append(node("span", title), node("strong", value == null ? "—" : formatted ? value : number(value, 0)));
      return el;
    }));
    const coverage = Object.entries(summary.coverage || {}).map(([key,value]) => `${label(key.replaceAll("_", "-"))}: ${value}`);
    for (const [interval, counts] of Object.entries(summary.native_intervals || {})) {
      coverage.push(`${interval}: ${counts.symbols_with_bars} covered, ${counts.symbols_without_bars} unavailable, ${counts.missing_bars} missing bars`);
    }
    for (const [reason, count] of Object.entries(summary.unavailable_reasons || {})) {
      coverage.push(`${reason} (${count} ${count === 1 ? "symbol" : "symbols"})`);
    }
    $("exp-coverage").textContent = coverage.join(" · ") || "No run results yet.";
  }
  function selectedSummary() {
    const summary = state.detail?.run?.summary || {};
    const sample = state.batch?.request.holdout_start && $("exp-sample").value === "holdout" ? summary.holdout || {} : summary;
    return performanceSummary(state.selected, sample);
  }
  function renderDetail(detail) {
    state.detail = detail;
    const source = detail.source, run = detail.run;
    $("exp-empty").hidden = true; $("exp-selected").hidden = false;
    $("exp-title").textContent = source.title;
    $("exp-folder-id").textContent = source.id;
    $("exp-implementation").textContent = source.native?.label || "";
    $("exp-implementation").hidden = !source.native;
    const historicalProxy = !source.native && !source.revision && source.policy_id === "research-hold20-v3" &&
      ["experiments-v3", "experiments-v5"].includes(source.adapter_version);
    $("exp-scope").textContent = (historicalProxy ? "Historical proxy · " : "") +
      (source.native?.scope || source.tested_label || source.scope || source.overview) +
      (source.native?.kind === "trades" ? " · Trade entries and exits follow this folder’s strategy code." : "");
    $("exp-folder-state").textContent = label(run?.state || availability(source));
    $("exp-folder-state").dataset.state = run?.state || availability(source);
    const market = state.batch?.request.market || $("exp-market").value;
    const marketBlocker = source.native && !hasCustomCode(source, market) ?
      "Custom code is unavailable for the selected market" : "Source universe is unsupported in this market.";
    const blocker = run?.error || source.blocker || (availability(source) === "blocked" ? marketBlocker : "");
    $("exp-blocker").textContent = blocker; $("exp-blocker").hidden = !blocker;
    const parkedImport = importParked(source.import_state);
    const pendingImport = importActive(source.import_state);
    $("exp-import-state").hidden = !source.import_state;
    $("exp-import-detail-status").textContent = source.import_state ? importStatus(source) : "";
    $("exp-import-cancel").hidden = !pendingImport && !parkedImport;
    $("exp-import-retry").hidden = !source.import_state ||
      !(["failed", "blocked", "interrupted", "cancelled"].includes(source.import_state) || parkedImport);
    $("exp-import-retry").textContent = parkedImport ? "Retry incomplete sources" : "Retry generation";
    $("exp-import-publish").hidden = !parkedImport;
    $("exp-import-publish").disabled = false;
    $("exp-import-cancel").disabled = false;
    $("exp-import-retry").disabled = false;
    renderImportMembers(source);
    $("exp-delete").hidden = !state.selected || pendingImport;
    document.querySelectorAll("[data-exp-tab]").forEach(tab => { tab.hidden = pendingImport; });
    $("exp-rules").hidden = pendingImport; $("exp-stats").hidden = pendingImport;
    const nativeParameters = source.native && {timeframes: source.native.requirements, code_version: source.native.version,
      example_instrument: source.native.example_instrument};
    $("exp-parameters").textContent = JSON.stringify(nativeParameters || source.parameters || {}, null, 2);
    $("exp-assumptions").replaceChildren(...(source.native?.assumptions || source.assumptions || []).map(text => node("li", text)));
    $("exp-limitations").replaceChildren(...(source.native?.limitations || source.limitations || []).map(text => node("li", text)));
    renderVideo(source);
    renderDocuments(source);
    renderProvenance(source);
    $("exp-export").hidden = !state.batch || !run || !terminal(run.state);
    $("exp-export").textContent = run?.state === "blocked" ? "Export source and blocker" :
      ["failed","cancelled","interrupted"].includes(run?.state) ? "Export retained partial results" : "Export complete results";
    if (state.batch) $("exp-export").href = path("/export");
    $("exp-sample-label").hidden = !state.batch?.request.holdout_start;
    stats(selectedSummary());
    if(run?.state === "blocked" && !source.native) $("exp-coverage").textContent = "Blocked for this run; no simulated trading results were produced.";
    const symbols = selectedSummary().chart_symbols || [];
    $("exp-native-chart").hidden = !source.native || !symbols.length;
    const chartSymbol = $("exp-chart-symbol");
    const previous = chartSymbol.value;
    chartSymbol.replaceChildren(...symbols.map(symbol => {
      const option = node("option", symbol);
      option.value = symbol;
      return option;
    }));
    chartSymbol.value = symbols.includes(previous) ? previous : (symbols[0] || "");
    renderPerformance(selectedSummary());
    if (state.tab === "adjustments") renderHarness();
  }
  function formatClock(seconds) {
    const whole = Math.max(0, Math.round(Number(seconds) || 0));
    const minutes = Math.floor(whole / 60);
    const remain = whole % 60;
    if (minutes >= 60) {
      const hours = Math.floor(minutes / 60);
      return `${hours}:${String(minutes % 60).padStart(2, "0")}:${String(remain).padStart(2, "0")}`;
    }
    return `${minutes}:${String(remain).padStart(2, "0")}`;
  }
  function renderVideo(source) {
    const player = $("exp-source-video");
    const src = source.video_url || "";
    const changed = player.dataset.source !== src;
    if (changed) {
      const previous = player.dataset.folder;
      if (previous && Number.isFinite(Number(player.currentTime)) && player.currentTime > 0.5)
        videoPositions.set(previous, player.currentTime);
      player.pause?.();
      player.dataset.source = src;
      player.dataset.folder = source.id || "";
      if (src) player.src = src;
      else { player.removeAttribute?.("src"); player.load?.(); }
      $("exp-video-status").textContent = src ? "Loading video…" : "";
    }
    player.hidden = !src;
    player.setAttribute("aria-label", source.title ? `Source video: ${source.title}` : "Source video");
    $("exp-video-empty").hidden = Boolean(src);
    $("exp-video-tools").hidden = !src;
    $("exp-watch").hidden = !src;
    const open = $("exp-video-open");
    open.hidden = !src;
    if (src) open.href = src;
  }
  function matchCount(text, query) {
    const hay = String(text || "").toLowerCase();
    const needle = query.toLowerCase();
    let count = 0, index = 0;
    while ((index = hay.indexOf(needle, index)) !== -1) {
      count += 1;
      index += needle.length;
      if (count >= 1000) return count;
    }
    return count;
  }
  function paintDoc(el, text) {
    const raw = text || "";
    const query = ($("exp-doc-find").value || "").trim();
    const token = query + "\n" + raw;
    const slot = el.id || el;
    if (paintedDocs.get(slot) === token) return false;
    paintedDocs.set(slot, token);
    if (!query) {
      const span = node("span", raw);
      el.replaceChildren(span);
      return true;
    }
    const hay = raw.toLowerCase();
    const needle = query.toLowerCase();
    const nodes = [];
    let start = 0, found = 0, index = hay.indexOf(needle);
    while (index !== -1 && found < 300) {
      if (index > start) nodes.push(node("span", raw.slice(start, index)));
      nodes.push(node("mark", raw.slice(index, index + query.length)));
      start = index + needle.length;
      index = hay.indexOf(needle, start);
      found += 1;
    }
    if (start < raw.length) nodes.push(node("span", raw.slice(start)));
    el.replaceChildren(...nodes);
    return true;
  }
  function renderProvenance(source) {
    $("exp-provenance").hidden = unpublishedImport(source);
    if (unpublishedImport(source)) return;
    const implementation = source.native ? `Code ${source.native.code_sha256} · Video ${source.native.video_sha256}` :
      `Adapter ${source.adapter_version || "blocked"}`;
    const writeupHash = workspaceDoc("writeup")?.sha256 ?? writeup.view?.sha256 ?? writeup.current?.sha256 ?? source.writeup_sha256;
    const planHash = workspaceDoc("plan")?.sha256 ?? source.plan_sha256;
    const hashes = [source.evidence_sha256 ? `Evidence ${source.evidence_sha256}` : null,
      source.findings_sha256 ? `Findings ${source.findings_sha256}` : null,
      source.coverage ? `Coverage ${source.coverage}` : null].filter(Boolean).join(" · ");
    $("exp-provenance").textContent = `Writeup ${writeupHash} · Plan ${planHash} · ${implementation}`
      + (hashes ? ` · ${hashes}` : "");
  }
  function writeupLabel(version) {
    const saved = version.saved_at ? new Date(version.saved_at).toLocaleString() : "Original source";
    return [`Version ${version.version}`, version.author, saved].filter(Boolean).join(" · ");
  }
  function renderWriteupActions() {
    const current = writeup.current || state.detail?.source.writeup_version;
    const view = writeup.view || current;
    const older = view && current && view.version !== current.version;
    $("exp-writeup-tools").hidden = Boolean(state.batch) || state.doc !== "writeup" || unpublishedImport(state.detail?.source) || Boolean(workspaceDoc("writeup"));
    $("exp-writeup-status").textContent = state.batch ? "Documents used for this run · read-only"
      : (view ? `${writeupLabel(view)}${older ? " · Read-only" : " · Current"}` : "");
    $("exp-writeup-edit").hidden = Boolean(writeup.mode || older);
    $("exp-writeup-edit").disabled = !writeup.current || Boolean(writeup.busy);
    $("exp-writeup-restore").hidden = !older || Boolean(writeup.mode);
    $("exp-writeup-restore").disabled = Boolean(writeup.busy);
    $("exp-writeup-history-toggle").disabled = Boolean(writeup.mode || writeup.busy);
    $("exp-writeup-history-toggle").setAttribute("aria-expanded", String(Boolean(writeup.historyOpen)));
    $("exp-writeup-history").hidden = !writeup.historyOpen || Boolean(writeup.mode);
    $("exp-writeup-form").hidden = !writeup.mode;
    $("exp-workspace-documents-toggle").disabled = Boolean(writeup.mode);
    $("exp-writeup-markdown-label").hidden = writeup.mode !== "edit";
    $("exp-writeup-save").textContent = writeup.mode === "restore" ? "Restore as new version" : "Save";
    $("exp-writeup-save").disabled = Boolean(writeup.busy);
    $("exp-writeup-cancel").disabled = Boolean(writeup.busy);
    $("exp-writeup-compare").disabled = !writeup.versions || Boolean(writeup.busy);
    $("exp-writeup-error").textContent = writeup.error || "";
    $("exp-writeup-error").hidden = !writeup.error;
  }
  function renderWriteupHistory() {
    const versions = writeup.versions || [];
    const current = writeup.current?.version;
    const chosen = writeup.view?.version || current;
    $("exp-writeup-versions").replaceChildren(...versions.map(version => {
      const row = node("li");
      const button = node("button", `Version ${version.version}${version.version === current ? " · Current" : ""}`, "btn");
      button.type = "button";
      button.setAttribute("aria-pressed", String(version.version === chosen));
      button.addEventListener("click", () => readWriteupVersion(version.version));
      const saved = version.saved_at ? new Date(version.saved_at).toLocaleString() : "Original source";
      row.append(button, node("span", [version.author, saved, version.saved_at && version.note,
        `${version.chars.toLocaleString()} chars · ${version.lines.toLocaleString()} lines`].filter(Boolean).join(" · "), "small muted"));
      return row;
    }));
    for (const [side, value] of [["from", chosen], ["to", current]]) {
      const select = $("exp-writeup-" + side);
      select.replaceChildren(...versions.map(version => {
        const option = node("option", `Version ${version.version}${version.version === current ? " · Current" : ""}`);
        option.value = String(version.version);
        return option;
      }));
      select.value = value == null ? "" : String(value);
    }
    $("exp-writeup-diff").hidden = true;
  }
  async function writeupRequest(action) {
    const active = writeup;
    if (!state.detail || unpublishedImport(state.detail.source) || active.busy) return;
    active.busy = true;
    active.error = null;
    renderWriteupActions();
    try { await action(active, writeupPath()); }
    catch (error) { if (active === writeup) active.error = error.message; }
    finally {
      active.busy = false;
      if (active === writeup && state.detail) {
        renderDocuments(state.detail.source);
        renderProvenance(state.detail.source);
      }
    }
  }
  async function loadWriteup(active, path) {
    const history = await api(path + "/versions");
    const current = await api(path + "/versions/" + history.current_version);
    if (active !== writeup) return;
    active.versions = history.versions;
    active.current = current;
    renderWriteupHistory();
  }
  function ensureWriteup() {
    if (state.batch) return;
    if (!workspaceDoc("writeup") && !writeup.current && state.detail) return writeupRequest(loadWriteup);
  }
  async function loadSourceDocuments() {
    if (!state.detail || unpublishedImport(state.detail.source)) return;
    const view = workspaceDocs;
    const request = ++view.request;
    try {
      const documents = await api(sourcePath(state.selected) + "/harness/documents");
      if (view !== workspaceDocs || request !== view.request) return;
      view.documents = documents;
      view.error = null;
      if (view.show == null && Object.keys(documents).length) view.show = !state.batch;
    } catch (error) {
      if (view !== workspaceDocs || request !== view.request) return;
      view.error = error.message || String(error);
    }
    if (state.tab !== "source") return;
    renderDocuments(state.detail.source);
    renderProvenance(state.detail.source);
    if (state.doc === "writeup") return ensureWriteup();
  }
  function readWriteupVersion(version) {
    return writeupRequest(async (active, path) => {
      const item = version === active.current?.version ? null : await api(path + "/versions/" + version);
      if (active !== writeup) return;
      active.view = item;
      renderWriteupHistory();
    });
  }
  function editWriteup(mode) {
    writeup.mode = mode;
    writeup.error = null;
    $("exp-writeup-markdown").value = writeup.current.content;
    $("exp-writeup-note").value = "";
    renderDocuments(state.detail.source);
    $(mode === "edit" ? "exp-writeup-markdown" : "exp-writeup-author").focus();
  }
  function saveWriteup(event) {
    event.preventDefault();
    return writeupRequest(async (active, path) => {
      const body = {author: $("exp-writeup-author").value, note: $("exp-writeup-note").value};
      let url = path + "/versions";
      if (active.mode === "restore") url += `/${active.view.version}/restore`;
      else body.content = $("exp-writeup-markdown").value;
      const saved = await api(url, {method:"POST", body:JSON.stringify(body)});
      if (active !== writeup) return;
      active.current = saved;
      active.view = null;
      active.mode = null;
      active.versions = null;
      renderWriteupHistory();
      await Promise.all([loadWriteup(active, path), refreshCatalog()]);
      if (active === writeup && !state.batch) {
        const latest = state.catalogSources.find(source => source.id === state.selected);
        if (latest) {
          const source = {...state.detail.source, native: null, ...latest,
            writeup: active.current.content, writeup_version: active.current};
          renderDetail({source, run: null});
        }
      }
    });
  }
  function compareWriteups() {
    return writeupRequest(async (active, path) => {
      const from = $("exp-writeup-from").value, to = $("exp-writeup-to").value;
      const {diff} = await api(`${path}/diff?from=${from}&to=${to}`);
      if (active !== writeup) return;
      const panel = $("exp-writeup-diff");
      let left = 0, right = 0, inHunk = false;
      const rows = diff ? diff.slice(0, -1).split("\n").map(line => {
        const hunk = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
        if (hunk) {
          [left, right] = hunk.slice(1).map(Number);
          inHunk = true;
          return node("span", line, "hunk");
        }
        const mark = line[0];
        if (!inHunk || mark === "\\") return node("span", line);
        const row = node("span", null, mark === "+" ? "added" : mark === "-" ? "removed" : "");
        const oldLine = mark === "+" ? "" : String(left++);
        const newLine = mark === "-" ? "" : String(right++);
        row.append(node("span", `${oldLine.padStart(6)} ${newLine.padStart(6)} `, "exp-writeup-lines"), node("span", line));
        return row;
      }) : [node("span", "No differences.")];
      const fragment = document.createDocumentFragment();
      for (const row of rows) fragment.append(row);
      panel.replaceChildren(fragment);
      panel.hidden = false;
    });
  }
  function renderDocStatus() {
    const query = ($("exp-doc-find").value || "").trim();
    const el = $("exp-doc-count");
    if (!query || !state.detail) { el.textContent = ""; return; }
    const text = state.doc === "plan" ? visiblePlan(state.detail.source) : visibleWriteup(state.detail.source);
    const count = matchCount(text, query);
    el.textContent = count === 0 ? "No matches in this document." :
      count >= 1000 ? "1,000+ matches. Use a longer phrase to jump more precisely." :
      count === 1 ? "1 match" : `${count.toLocaleString()} matches`;
  }
  function revealDocMatch() {
    const query = ($("exp-doc-find").value || "").trim();
    if (!query) return;
    const panel = state.doc === "plan" ? $("exp-plan") : $("exp-writeup");
    panel.querySelector?.("mark")?.scrollIntoView?.({block: "nearest"});
  }
  function showDoc(name) {
    state.doc = name === "plan" ? "plan" : "writeup";
    const showingWriteup = state.doc === "writeup";
    $("exp-doc-writeup").classList.toggle("active", showingWriteup);
    $("exp-doc-writeup").setAttribute("aria-selected", String(showingWriteup));
    $("exp-doc-plan").classList.toggle("active", !showingWriteup);
    $("exp-doc-plan").setAttribute("aria-selected", String(!showingWriteup));
    $("exp-writeup").hidden = !showingWriteup || (!workspaceDoc("writeup") && writeup.mode === "edit");
    $("exp-plan").hidden = showingWriteup;
    const available = Boolean(Object.keys(workspaceDocs.documents || {}).length);
    $("exp-workspace-documents").hidden = !available && !workspaceDocs.error;
    const toggle = $("exp-workspace-documents-toggle");
    toggle.hidden = !available;
    toggle.textContent = workspaceDocs.show ? "Show published documents" : "Show workspace documents";
    $("exp-workspace-documents-status").textContent = workspaceDocs.error ||
      (workspaceDoc(state.doc) ? "Workspace draft · edit in Adjustments" : "Published source");
    renderDocStatus();
    renderWriteupActions();
  }
  function renderDocuments(source) {
    const waiting = unpublishedImport(source);
    const unavailable = waiting && importTerminal(source.import_state);
    const writeChanged = paintDoc($("exp-writeup"), waiting
      ? (unavailable ? "No writeup was generated." : "The writeup will appear here when generation finishes.")
      : visibleWriteup(source) || "");
    const planChanged = paintDoc($("exp-plan"), waiting
      ? (unavailable ? "No integration plan was generated." : "The integration plan will appear here when generation finishes.")
      : visiblePlan(source) || "");
    showDoc(state.doc);
    if ((state.doc === "plan" && planChanged) || (state.doc !== "plan" && writeChanged)) revealDocMatch();
  }
  function renderHarness() {
    const harness = state.harness;
    $("exp-harness-status").textContent = harness?.message || (!harness ? "Choose an experiment." : "");
    $("exp-harness-reload").hidden = !harness?.retry;
    $("exp-harness-backtest").disabled = !harness?.ready || harness.backtesting ||
      state.submitting || Boolean(state.batch && !terminal(state.batch.state));
  }
  function loadHarness(reload = false) {
    const source = state.sources.some(item => item.id === state.selected) ? state.selected : null;
    if (!reload && state.harness?.source === source) return;
    clearTimeout(state.harness?.timer);
    state.harness = null;
    $("exp-harness-host").replaceChildren();
    if (source) {
      const frame = node("iframe", null, "exp-harness-frame");
      frame.title = "DeepSeek Harness for " + source;
      frame.hidden = true;
      frame.src = "/deepseek/#experiment=" + encodeURIComponent(source);
      const harness = {source, frame, message: "Loading DeepSeek Harness…", ready: false, retry: false};
      state.harness = harness;
      harness.timer = setTimeout(() => {
        if (state.harness !== harness || harness.ready) return;
        harness.message = "DeepSeek Harness did not connect. Check the harness service and reload.";
        harness.retry = true;
        renderHarness();
      }, 15000);
      $("exp-harness-host").append(frame);
    }
    renderHarness();
  }
  window.addEventListener("message", event => {
    const harness = state.harness;
    const data = event.data;
    if (!harness || event.origin !== window.location.origin || event.source !== harness.frame.contentWindow ||
        data?.type !== "experiment-harness" || data.source !== harness.source) return;
    if (data.status !== "ready" && data.status !== "error") return;
    clearTimeout(harness.timer);
    harness.ready = data.status === "ready";
    harness.retry = !harness.ready;
    harness.message = harness.ready ? "" : data.error || "Could not open the experiment workspace.";
    harness.frame.hidden = !harness.ready;
    renderHarness();
  });
  async function backtestHarness() {
    if ($("exp-harness-backtest").disabled) return;
    const harness = state.harness;
    harness.backtesting = true;
    harness.message = "";
    renderHarness();
    try {
      const revision = await api(sourcePath(harness.source) + "/harness/revision", {method: "POST"});
      if (state.harness === harness && state.selected === harness.source) await startExperiment(revision);
    } catch (error) {
      if (state.harness === harness) harness.message = error.message || String(error);
    } finally {
      harness.backtesting = false;
      if (state.harness === harness) renderHarness();
    }
  }
  function showTab(name) {
    state.tab = name;
    const url = new URL(window.location.href);
    if (["adjustments", "performance", "trades"].includes(name)) url.searchParams.set("tab", name);
    else url.searchParams.delete("tab");
    window.history.replaceState(null, "", url);
    ++state.tableEpoch;
    document.querySelectorAll("[data-exp-tab]").forEach(el => {
      const on = el.dataset.expTab === name;
      el.classList.toggle("active", on);
      el.setAttribute("aria-selected", String(on));
    });
    $("exp-table-wrap").hidden = !columns[state.tab];
    $("exp-performance").hidden = state.tab !== "performance";
    $("exp-source-text").hidden = state.tab !== "source";
    $("exp-adjustments").hidden = state.tab !== "adjustments";
    refreshCashPortfolios();
    if (state.tab === "source") return loadSourceDocuments();
    if (state.tab === "performance") drawEquity(selectedSummary().equity || {});
    else if (state.tab === "adjustments") loadHarness();
    else return loadRows(false);
  }
  async function selectSource(id) {
    if (id !== state.selected && $("exp-chart-dialog").open) $("exp-chart-dialog").close();
    writeup = {};
    workspaceDocs = {request: 0};
    renderWriteupHistory();
    state.selected = id; state.detail = null; state.loadedMore = false;
    refreshCashPortfolios();
    const epoch = ++state.epoch; ++state.tableEpoch;
    renderFolders(); message(null);
    if (state.tab === "adjustments") loadHarness();
    try {
      let detail;
      if (state.batch) detail = await api(path());
      else {
        const source = await api(sourcePath(id));
        detail = {source, run: null};
      }
      if (epoch !== state.epoch) return;
      renderDetail(detail);
      if (unpublishedImport(detail.source) && state.tab !== "source") await showTab("source");
      else if (state.tab === "source") await loadSourceDocuments();
      if (state.tab !== "adjustments") await loadRows(false);
      if (epoch !== state.epoch) return;
      const url = new URL(window.location.href);
      url.searchParams.set("folder", id);
      url.searchParams.delete("session");
      if (state.batch) url.searchParams.set("batch", state.batch.id);
      else url.searchParams.delete("batch");
      window.history.replaceState(null, "", url);
    } catch (error) { if (epoch === state.epoch) message(error); }
  }
  const columns = {
    positions: [["Symbol","symbol"],["Variant","variant"],["Side","action"],["Qty","qty"],["Entry","entry_price"],["Mark","current"],["Mark date","mark_date"],["Age (days)","mark_age_days"],["Valuation","valuation"],["Net mark return / entry notional (%)","unrealized_pct"],["Close-mark P&L","unrealized_pnl"],["Est. liquidation P&L","liquidation_pnl_estimate"],["Observed bars","bars"],["Exchange sessions","elapsed_sessions"],["Gross value","value"],["Signed exposure","signed_exposure"],["Stop","stop_loss"],["Target","take_profit"]],
    trades: [["Symbol","symbol"],["Variant","variant"],["Entry → Exit","trade_sides"],["Entry date","entry_date"],["Exit date","exit_date"],["Qty","qty"],["Entry","entry_price"],["Exit","exit_price"],["P&L","pnl"],["Net return / entry notional (%)","pnl_pct"],["R","r"],["Observed bars","bars"],["Exchange sessions","elapsed_sessions"],["Fees","fees"],["Reason","exit_reason"]],
    signals: [["Date","date"],["Symbol","symbol"],["Variant","variant"],["Action","action"],["Status","status"],["Reason","reason"],["Evidence","evidence"]],
    outcomes: [["Date","date"],["Symbol","symbol"],["Variant","variant"],["Horizon","horizon"],["Complete","complete"],["Return %","return_pct"],["MAE %","mae_pct"],["MFE %","mfe_pct"]],
    logs: [["Date","date"],["Symbol","symbol"],["Variant","variant"],["Status","status"],["Reason","reason"]],
  };
  function renderTable(total) {
    if (!columns[state.tab]) return;
    const batchId = state.batch?.id, folder = state.selected, tab = state.tab;
    const tradeSample = tab === "trades"
      ? (state.batch?.request.holdout_start && $("exp-sample").value === "holdout" ? "holdout" : "training")
      : null;
    const intraday = state.detail?.source.native?.requirements?.some(interval => interval !== "1d");
    const times = {date:["Known at","timestamp"], entry_date:["Entry time","entry_time"],
      exit_date:["Exit time","exit_time"], mark_date:["Mark time","mark_time"]};
    const fields = columns[state.tab].map(([title, key]) => intraday && times[key] ? [...times[key], key] : [title, key]);
    const heading = node("tr"); fields.forEach(([title]) => heading.append(node("th",title)));
    $("exp-table").querySelector("thead").replaceChildren(heading);
    const fragment = document.createDocumentFragment();
    state.rows.forEach(record => {
      const row = node("tr");
      fields.forEach(([, key, dateKey]) => {
        const td = node("td");
        if (key === "symbol") {
          const button = node("button", record.symbol, "exp-row-chart"); button.type = "button";
          button.addEventListener("click", () => {
            if (batchId === state.batch?.id && folder === state.selected && tab === state.tab) {
              return showChart(record, tradeSample);
            }
          });
          td.append(button);
        } else if (key === "trade_sides") {
          td.textContent = record.action === "BUY" ? "BUY → SELL" : record.action === "SELL" ? "SELL → BUY" : "—";
        } else if (dateKey) td.textContent = record[key] == null ? record[dateKey] : marketTimestamp(record[key]);
        else if (key === "evidence") td.textContent = JSON.stringify(record.evidence || {});
        else if (key === "valuation") td.textContent = shownValuation(record);
        else if (key === "liquidation_pnl_estimate") td.textContent = number(shownLiquidation(record));
        else if (typeof record[key] === "boolean") td.textContent = record[key] ? "yes" : "censored";
        else if (["entry_price","exit_price","stop_loss","take_profit","current"].includes(key) && typeof record[key] === "number") {
          td.textContent = record[key].toLocaleString(undefined,{maximumSignificantDigits:9});
          td.title = String(record[key]);
        } else td.textContent = typeof record[key] === "number" ? number(record[key]) : record[key] ?? "—";
        if (["pnl","unrealized_pnl","return_pct"].includes(key)) td.className = record[key] > 0 ? "exp-positive" : record[key] < 0 ? "exp-negative" : "";
        row.append(td);
      }); fragment.append(row);
    });
    $("exp-table").querySelector("tbody").replaceChildren(fragment);
    const scope = state.detail?.source.kind;
    $("exp-table-note").textContent = `${state.rows.length}${total == null ? "" : " of " + total} rows` +
      (state.detail?.run?.state === "blocked" ? " · Blocked: see the requirements above." :
        state.tab === "outcomes" && scope === "trades" && !state.detail?.source.parameters?.outcome_basis ? " · No trigger outcomes were recorded for this run." :
        state.tab === "outcomes" && scope === "trades" ? " · Gross open-to-open moves for all eligible triggers, including overlaps." :
        state.detail?.run && scope !== "trades" && scope !== "indicator" ? " · This saved run predates trade simulation for this folder." :
        " · Click a symbol for the saved chart.");
    $("exp-more").hidden = state.next == null;
  }
  async function loadRows(more, {quiet = false} = {}) {
    if (!columns[state.tab]) return;
    const key = `${state.batch?.id || ""}|${state.selected || ""}|${state.tab}|${$("exp-sample").value}`;
    const finished = terminal(state.batch?.state);
    if (!more && quiet && state.recordsKey === key && (state.recordsFinal || !finished)) return;
    const epoch = ++state.tableEpoch, selectedEpoch = state.epoch;
    if (!more) { state.rows = []; state.next = null; state.loadedMore = false; }
    if (!state.batch || !state.detail?.run) { renderTable(0); return; }
    try {
      const sample = state.batch?.request.holdout_start && $("exp-sample").value === "holdout" ? "holdout-" : "";
      const result = await api(path(`/records?kind=${sample}${state.tab}&after=${more ? state.next : 0}&limit=100&chronological=${state.batch?.progress.tape_version >= 2}`));
      if (epoch !== state.tableEpoch || selectedEpoch !== state.epoch) return;
      state.rows = more ? [...state.rows, ...result.rows] : result.rows; state.next = result.next;
      if (more) state.loadedMore = true;
      else { state.recordsKey = key; state.recordsFinal = finished; }
      renderTable(result.total);
    } catch (error) { if (epoch === state.tableEpoch) message(error); }
  }
  let cashRequest = null;
  async function refreshCashPortfolios() {
    const section = $("exp-cash-portfolios"), output = $("exp-cash-results");
    const available = state.tab === "performance" && state.detail?.run?.state === "completed" &&
      Object.values(selectedSummary().variants || {}).some(v => v.account_model === "independent-fixed-notional" && v.kind === "trades");
    section.hidden = !available;
    if (!available) { cashRequest = null; return; }
    const holdout = Boolean(state.batch.request.holdout_start && $("exp-sample").value === "holdout");
    const url = path("/cash-portfolios?holdout=" + holdout);
    if (cashRequest === url) return;
    cashRequest = url;
    const currency = selectedSummary().currency || state.batch.progress.currency || "";
    $("exp-cash-policy").textContent = "Each variant starts with " + number(state.batch.request.initial_capital) + " " + currency +
      " and reserves " + number(state.batch.request.position_notional) + " per queued BUY at the signal close. " +
      "Simultaneous orders use alphabetical symbol order. The Trades and Positions tabs show all research fills.";
    output.replaceChildren(node("p", "Calculating from saved orders…"));
    try {
      const data = await api(url);
      if (url !== cashRequest) return;
      const table = node("table"), head = node("thead"), heading = node("tr"), body = node("tbody");
      const fields = [["Ending equity","ending_equity"],["Net P&L","net_pnl"],["Return","return_pct"],
        ["Realized","realized_pnl"],["Unrealized","unrealized_pnl"],["Cash","ending_cash"],["Open value","open_value"],
        ["Closed trades","closed"],["Open positions","open"],["Skipped for cash","skipped_cash"],["Reserved, unfilled","unfilled"]];
      heading.append(node("th", "Variant"), ...fields.map(([title]) => node("th", title)));
      const hiddenControls = selectedSummary().hiddenControls;
      for (const [name, account] of Object.entries(data.variants)) {
        if (hiddenControls?.has(name)) continue;
        const row = node("tr"); row.append(node("th", performanceLabel(state.selected, name)));
        fields.forEach(([,key]) => row.append(node("td", key === "return_pct" ? percent(account[key]) : number(account[key]))));
        body.append(row);
      }
      head.append(heading); table.append(head, body); output.replaceChildren(table);
    } catch (error) {
      if (url === cashRequest) { output.replaceChildren(node("p", error.message, "exp-error")); cashRequest = null; }
    }
  }
  function renderPerformance(summary) {
    refreshCashPortfolios();
    const groups = [];
    if (summary.hiddenControls) groups.push(node("p",
      "Performance shows setups with a sweep and structure break. Saved records and exports still include the original controls.", "muted"));
    for (const [name, metrics] of Object.entries(summary.variants || {})) {
      const section = node("div", null, "exp-metric-group");
      section.append(node("h3", performanceLabel(state.selected, name)));
      if (metrics.kind === "indicator") {
        section.append(node("p", `${metrics.funnel.raw} indicator signals`, "muted"));
      } else if (metrics.kind !== "trades") {
        section.append(node("p", `${metrics.signal_count} saved signal records. This run predates trade simulation for this folder.`, "muted"));
        for(const [horizon,outcome] of Object.entries(metrics.outcomes || {})) {
          section.append(node("p", `${horizon} sessions · ${outcome.complete} complete / ${outcome.censored} censored · Mean return ${percent(outcome.mean_return_pct)} · Mean MAE ${percent(outcome.mean_mae_pct)} · Mean MFE ${percent(outcome.mean_mfe_pct)} · Positive outcomes ${percent(outcome.positive_fraction == null ? null : outcome.positive_fraction*100)}`, "muted small"));
        }
      }
      else {
        for (const [horizon, sample] of Object.entries(metrics.outcomes || {})) {
          section.append(node("p", "All eligible triggers · " + horizon + " sessions open to open · " +
            sample.complete + " measured / " + sample.censored + " unavailable · mean gross move " +
            percent(sample.mean_return_pct), "muted small"));
        }
        if (metrics.benchmark) {
          const b = metrics.benchmark;
          section.append(node("p", b.name + (b.filled ? " · gross " + number(b.gross_pnl) + " · net " + number(b.net_pnl) +
            " · strategy minus benchmark " + number(b.net_difference) + " · drawdown " + number(b.max_drawdown_cash) +
            " · peak entry cost " + number(b.peak_committed_basis) + " · fees " + number(b.fees) +
            " · slippage " + number(b.execution_shortfall) : " · unavailable (no supported fill)")));
        }
        const interval = metrics.uncertainty;
        const intervalText = interval?.mean_daily_pnl_95?.map(x => number(x)).join(" to ");
        const dl = node("dl");
        [["Account", metrics.account_model],["Currency",summary.currency],["Gross P&L",number(metrics.gross_pnl)],["Net P&L",number(metrics.net_pnl)],["Execution shortfall",number(metrics.execution_shortfall)],
          ["Realized",number(metrics.realized_pnl)],["Unrealized",number(metrics.unrealized_pnl)],
          ["Eligible symbol-days",number(metrics.eligible_symbol_days,0)],["Variant symbols",number(metrics.evaluated_symbols,0)],
          ...Object.entries(metrics.funnel || {}).map(([k,v])=>[label(k.replaceAll("_","-")),number(v,0)]),
          ["Closed trades",number(metrics.trade_count, 0)],["Win rate",percent(variantWinRate(metrics)?.value)],
          ["Profit factor",metrics.profit_factor == null ? (metrics.profit_factor_status || "—") : number(metrics.profit_factor)],["Max drawdown (currency)",number(metrics.max_drawdown_cash)],
          ...(metrics.account_model === "finite-cash" ? [["Max NAV drawdown",percent(metrics.max_drawdown_pct)]] : []),
          ["Stale gross exposure",number(metrics.stale_exposure)],["Gross exposure",number(metrics.gross_exposure)],["Net exposure",number(metrics.net_exposure)],
          ["Peak concurrent entry cost (close)",number(metrics.peak_committed_basis)],
          ["95% block interval, mean daily P&L",intervalText ?
            intervalText + (interval.unused_tail ? ` (last ${interval.unused_tail} sessions excluded)` : "") :
            interval ? "Requires four 20-session blocks" : "—"],
          ["Mean net P&L / close",number(metrics.expectancy)],["Median trade",number(metrics.median_pnl)],
          ["5th / 95th percentile",[number(metrics.p05_pnl),number(metrics.p95_pnl)].join(" / ")],
          ["Top realized contributors",Object.entries(metrics.best_symbols || {}).map(([s,p])=>s+" "+number(p)).join(", ") || "—"],
          ["Worst contributor",Object.entries(metrics.worst_symbol || {}).map(([s,p])=>s+" "+number(p)).join(", ") || "—"],
          ["Realized excluding top three symbols",number(metrics.realized_without_best_three)],["Average R",number(metrics.average_r)],
          ...(metrics.r_count && metrics.loss_r_0_to_1 != null ? [["Losing trades (≤1R / >1–2R / >2R)",
            [metrics.loss_r_0_to_1, metrics.loss_r_1_to_2, metrics.loss_r_over_2].join(" / ")]] : []),
          ["Long P&L",number(metrics.long_pnl)],["Short P&L",number(metrics.short_pnl)],["Borrow cost",number(metrics.borrow_fees)],["Fees",number(metrics.fees)],["Gross traded value",number(metrics.turnover)]].forEach(([key,value]) => {
          const pair = node("div"); pair.append(node("dt",key),node("dd",value)); dl.append(pair);
        }); section.append(dl);
      } groups.push(section);
    }
    $("exp-equity-controls").hidden = summary.kind !== "trades";
    if (!groups.length) groups.push(node("p", "No performance results yet. Blocked folders retain their reason and source plan.", "muted"));
    $("exp-metrics").replaceChildren(...groups);
    $("exp-equity-data").textContent = JSON.stringify(summary.equity || {}, null, 2);
    drawEquity(summary.equity || {});
  }
  function drawEquity(curves) {
    const canvas = $("exp-equity"), ctx = canvas.getContext("2d");
    if (!ctx) return;
    const width = Math.max(canvas.clientWidth || 600, 300), height = 260;
    canvas.width = width * (window.devicePixelRatio || 1); canvas.height = height * (window.devicePixelRatio || 1);
    ctx.scale(window.devicePixelRatio || 1, window.devicePixelRatio || 1); ctx.clearRect(0,0,width,height);
    const variants = selectedSummary().variants || {};
    const measure = $("exp-chart-measure").value || "performance";
    const series = Object.entries(curves).map(([name, curve]) => {
      const fixed = variants[name]?.account_model === "independent-fixed-notional";
      const field = measure === "performance" ? (fixed ? "pnl" : "equity") : measure;
      const unit = measure === "performance" ? (fixed ? "cumulative P&L" : "NAV") : measure.replaceAll("_"," ");
      const points = curve.filter(p => Number.isFinite(p[field])).map(p => ({date:p.date, value:p[field]}));
      return {name, unit, points};
    }).filter(s => s.points.length);
    const all = series.flatMap(s => s.points);
    if (!all.length) return;
    const dates = [...new Set(all.map(p => p.date))].sort(), first = Date.parse(dates[0]), duration = Date.parse(dates.at(-1)) - first;
    const lo = all.reduce((v,p)=>Math.min(v,p.value),Infinity), hi = all.reduce((v,p)=>Math.max(v,p.value),-Infinity);
    const x = day => duration ? 65 + (width-80)*(Date.parse(day)-first)/duration : width/2;
    const y = value => hi > lo ? 20 + (height-55)*(hi-value)/(hi-lo) : height/2;
    ctx.fillStyle = "#8b9aab"; ctx.font = "11px monospace";
    ctx.fillText(number(hi),0,y(hi)); if (hi > lo) ctx.fillText(number(lo),0,y(lo));
    ctx.fillText(dates[0],duration ? 60 : width/2-30,height-2);
    if (duration) ctx.fillText(dates.at(-1),width-95,height-2);
    const colors = ["#3d8bfd","#3dd68c","#d4a017","#ca95ed"];
    series.forEach(({name, unit, points}, i) => {
      ctx.fillStyle = ctx.strokeStyle = colors[i % colors.length];
      ctx.beginPath();
      points.forEach((p,j) => { if(j) ctx.lineTo(x(p.date),y(p.value)); else ctx.moveTo(x(p.date),y(p.value)); });
      ctx.stroke();
      if (points.length === 1) ctx.fillRect(x(points[0].date)-2,y(points[0].value)-2,4,4);
      ctx.fillText(performanceLabel(state.selected, name) + " · " + unit,75,15+i*14);
    });
  }
  let chartRequest = 0;
  let experimentChart;
  function marketTimestamp(stamp) {
    const timeZone = state.batch?.request.market === "ph" ? "Asia/Manila" : "America/New_York";
    return new Intl.DateTimeFormat(undefined, {dateStyle:"medium", timeStyle:"short", timeZone}).format(stamp * 1000);
  }
  function chartStatus(record, payload) {
    const lines = payload.custom_chart ? [] : [payload.study_label || "Frozen history"];
    const fills = [];
    const intraday = payload.custom_chart?.timeframes.some(interval => interval !== "1d");
    const at = (day, time) => intraday && time != null ? marketTimestamp(time) : day;
    if (record.signal_date) fills.push(`Signal ${at(record.signal_date, record.signal_time)}`);
    if (record.entry_date) fills.push(`${record.action} ${number(record.entry_price, 4)} on ${at(record.entry_date, record.entry_time)}`);
    if (record.exit_date) fills.push(`${record.action === "SELL" ? "BUY" : "SELL"} ${number(record.exit_price, 4)} on ${at(record.exit_date, record.exit_time)} (${label(record.exit_reason)})`);
    if (fills.length) lines.push(fills.join(" · "));
    else if (record.date) lines.push([record.timestamp && payload.custom_chart?.timeframes.some(i=>i !== "1d") ?
      marketTimestamp(record.timestamp) : record.date, record.action, label(record.status)].filter(Boolean).join(" · "));
    if (payload.exit_note) lines.push(payload.exit_note);
    if (payload.coverage?.reason && payload.custom_chart) lines.push(payload.coverage.reason);
    return lines.join("\n");
  }
  /* Custom chart payloads can carry every setup in a run: months of candles and
   * hundreds of zones, numbered formation bars and retest rings. A saved trade
   * link should land on its own setup instead, with the rest one choice away. */
  const CUSTOM_CHART_WINDOWS = {setup: [-10 * 86400, 2 * 86400], wide: [-30 * 86400, 7 * 86400]};
  function customChartFocus(record) {
    const evidence = record?.evidence || {};
    const time = evidence.formed_at ?? evidence["4h_time"] ?? record?.entry_time ?? record?.time ?? record?.timestamp;
    return {zoneId: evidence.zone_id || null, time: Number.isFinite(time) ? time : null};
  }
  function organizeCustomChart(chart, record, view) {
    const focus = customChartFocus(record);
    const filtering = view.scope === "focus" && Boolean(focus.zoneId);
    const original = chart.panels || [];
    let panels = original.map(panel => filtering ? {...panel,
      zones: (panel.zones || []).filter(zone => zone.zone_id === focus.zoneId),
      markers: (panel.markers || []).filter(marker => marker.zone_id == null || marker.zone_id === focus.zoneId),
    } : panel);
    if (view.panel !== "all") {
      panels = view.panel === "relevant" ?
        panels.filter(panel => (panel.zones?.length || 0) + (panel.markers?.length || 0) > 0) :
        panels.filter(panel => panel.interval === view.panel);
    }
    let candles = chart.candles;
    if (view.range !== "run" && focus.time != null) {
      const [before, after] = CUSTOM_CHART_WINDOWS[view.range] || [0, 0];
      const end = Number.isFinite(record?.exit_time) ? record.exit_time : focus.time;
      candles = Object.fromEntries(Object.entries(chart.candles || {}).map(([interval, bars]) =>
        [interval, (bars || []).filter(bar => bar.time >= focus.time + before && bar.time <= end + after)]));
    }
    const overlays = panels.reduce((total, panel) =>
      total + (panel.zones?.length || 0) + (panel.markers?.length || 0), 0);
    return {spec: {...chart, panels, ...(candles === chart.candles ? {} : {candles})}, panels: panels.length, overlays};
  }
  function mountOrganizedCustomChart(chart, record) {
    const host = $("exp-chart"), tools = $("exp-chart-tools");
    const focus = customChartFocus(record);
    const intervals = [...new Set((chart.panels || []).map(panel => panel.interval).filter(Boolean))];
    const view = {scope: "focus", panel: "relevant", range: "setup"};
    host.dataset.custom = "true";
    function draw() {
      const organized = organizeCustomChart(chart, record, view);
      experimentChart.mountCustom(host, organized.spec, record);
      summary.textContent = `${organized.panels} ${organized.panels === 1 ? "panel" : "panels"} · ` +
        `${organized.overlays} ${organized.overlays === 1 ? "annotation" : "annotations"} · ` +
        (view.scope === "focus" ? "this trade setup" : "all setups");
    }
    function select(title, choices, value, changed) {
      const label = node("label", null, "exp-chart-organizer-option");
      label.append(node("span", title));
      const control = node("select");
      control.setAttribute("aria-label", title);
      for (const [optionValue, optionLabel] of choices) {
        const option = node("option", optionLabel); option.value = optionValue; control.append(option);
      }
      control.value = value;
      control.addEventListener("change", () => changed(control.value));
      label.append(control);
      return label;
    }
    const summary = node("span", null, "exp-chart-organizer-summary muted small");
    function paint() {
      const scope = [
        ["focus", "This trade setup"],
        ...(focus.zoneId ? [["all", "Every setup"]] : []),
      ];
      const panels = [["relevant", "Relevant panels"], ["all", "All panels"],
        ...intervals.map(interval => [interval, interval + " only"])];
      const ranges = [["setup", "Trade window"], ["wide", "Wider context"], ["run", "Full saved range"]];
      tools.replaceChildren(select("Show", scope, view.scope, value => {
        view.scope = value; view.panel = value === "focus" ? "relevant" : "all";
        view.range = value === "focus" ? "setup" : "run";
        paint();
      }), select("Panels", panels, view.panel, value => { view.panel = value; draw(); }),
      select("Range", ranges, view.range, value => { view.range = value; draw(); }), summary);
      draw();
    }
    paint();
  }
  async function showChart(record, tradeSample = null) {
    const request = ++chartRequest;
    const symbol = record.symbol;
    const batch = state.batch.id, folder = state.selected;
    const dialog = $("exp-chart-dialog");
    const host = $("exp-chart");
    const entry = $("exp-chart-entry");
    const entryJump = $("exp-chart-entry-jump");
    const entryList = $("exp-chart-entry-list");
    const entryMissing = $("exp-chart-entry-missing");
    experimentChart?.unmount();
    host.replaceChildren();
    host.dataset.custom = "false";
    entry.hidden = true;
    entryJump.hidden = true;
    entryList.replaceChildren();
    entryMissing.hidden = true;
    const link = $("exp-chart-link");
    link.value = "";
    link.hidden = true;
    $("exp-chart-link-status").textContent = "";
    if (tradeSample && record.cursor) {
      const url = new URL(window.location.href);
      url.search = new URLSearchParams({
        batch, folder, tab: "trades", sample: tradeSample, symbol, record: record.cursor,
      });
      url.hash = "";
      link.value = url.href;
    }
    $("exp-chart-copy-link").hidden = !link.value;
    const tradeData = $("exp-chart-trade-data");
    tradeData.hidden = true;
    tradeData.open = false;
    $("exp-chart-record").textContent = "";
    $("exp-chart-tools").replaceChildren();
    $("exp-chart-title").textContent = `${symbol} · frozen batch history`;
    $("exp-chart-status").textContent = "Loading saved OHLCV…";
    const evidence = $("exp-chart-evidence");
    evidence.hidden = true;
    evidence.open = false;
    dialog.showModal();
    dialog.scrollTop = 0;
    try {
      const query = new URLSearchParams({symbol});
      if (record.cursor) query.set("record", record.cursor);
      if (record.sample) query.set("sample", record.sample);
      const payload = await api(path("/chart?" + query));
      if (request !== chartRequest || !dialog.open || batch !== state.batch?.id || folder !== state.selected) return;
      const savedRecord = payload.record?.symbol ? payload.record : record;
      if (link.value) {
        $("exp-chart-record").textContent = JSON.stringify(savedRecord, null, 2);
        tradeData.hidden = false;
      }
      experimentChart ??= window.TVChart.create({viewKey:"experiment-chart-view", defaults:{vwap:false, rsi:false, dii:false}});
      if (payload.custom_chart) {
        const chart = payload.custom_chart;
        $("exp-chart-title").textContent = [symbol, chart.timeframes.join(" / "), chart.sample,
          savedRecord.variant, chart.implementation].filter(Boolean).join(" · ");
        host.dataset.custom = "true";
        const saved = payload.record || record;
        if (customChartFocus(saved).zoneId) mountOrganizedCustomChart(chart, saved);
        else experimentChart.mountCustom(host, chart, saved);
      } else if (payload.coverage) {
        throw new Error(payload.coverage.reason || "Saved chart is unavailable for this sample.");
      } else {
        experimentChart.mount(host, payload, {readOnly:true, toolsEl:$("exp-chart-tools")});
      }
      $("exp-chart-status").textContent = chartStatus(savedRecord, payload);
      if (payload.entry_conditions) {
        entryList.replaceChildren(...payload.entry_conditions.map(({label, detail}) => {
          const row = node("div");
          row.append(node("dt", label), node("dd", detail));
          return row;
        }));
        entryMissing.hidden = payload.entry_conditions.length > 0;
        entry.hidden = false;
        entryJump.hidden = false;
      }
      const readings = Object.entries(payload.event_evidence || {});
      if (readings.length) {
        evidence.querySelector("dl").replaceChildren(...readings.flatMap(([key, value]) => [
          node("dt", key.replaceAll("_", " ")),
          node("dd", typeof value === "number" ? number(value, 5) : value == null ? "—" :
            typeof value === "object" ? JSON.stringify(value) : value),
        ]));
        evidence.hidden = false;
      }
    } catch(error) { if (request === chartRequest && dialog.open) $("exp-chart-status").textContent = error.message; }
  }
  function batchOption(batch) {
    const option = node("option", `${batch.request.market.toUpperCase()} · ${batch.request.start_date} → ${batch.request.end_date} · ${label(batch.state)}`);
    option.value = batch.id;
    return option;
  }
  function selectHistoryBatch(batch) {
    const select = $("exp-history");
    if (![...select.children].some(option => option.value === batch.id)) select.append(batchOption(batch));
    select.value = batch.id;
  }
  async function savedBatches() {
    const result = await api("/api/experiments/runs");
    const select = $("exp-history");
    select.replaceChildren(node("option","New batch")); select.firstChild.value = "";
    select.append(...result.batches.map(batchOption));
    if (state.batch) selectHistoryBatch(state.batch);
    return result.batches;
  }
  async function openBatch(id, linkedFolder = null) {
    const epoch = ++state.epoch; ++state.tableEpoch;
    const batch = await api("/api/experiments/runs/" + encodeURIComponent(id));
    if(epoch !== state.epoch) return;
    if (linkedFolder) {
      if (!batch.runs.some(run => run.source === linkedFolder)) throw new Error("The linked folder is unavailable in this batch.");
      state.selected = linkedFolder;
    }
    state.batch = batch; renderBatch();
    $("exp-run-scope").value=batch.request.source_ids?.length === 1 ? "selected" : "all";
    renderRunScope();
    selectHistoryBatch(batch);
    try { localStorage.setItem("experiments-last-batch",id); } catch (_) {}
    if (!linkedFolder && !state.sources.some(s => s.id === state.selected)) state.selected = state.sources[0]?.id || null;
    if (state.selected) await selectSource(state.selected);
  }
  function mergeStatus(status) {
    const runs = new Map((state.batch.runs || []).map(run => [run.source, run]));
    (status.runs || []).forEach(run => runs.set(run.source, {...(runs.get(run.source) || {}), ...run}));
    state.batch = {...state.batch, ...status, runs: [...runs.values()]};
  }
  async function poll() {
    if (!state.batch || terminal(state.batch.state) || state.pollBusy) return;
    const batchId = state.batch.id; state.pollBusy = true;
    try {
      const status = await api("/api/experiments/runs/" + encodeURIComponent(batchId) + "/status");
      if (state.batch?.id !== batchId) return;
      mergeStatus(status); renderBatch();
      if (state.selected) {
        const epoch = state.epoch, detail = await api(path());
        if(epoch === state.epoch && state.batch.id === batchId) {
          renderDetail(detail);
          if (state.tab !== "adjustments" && !state.loadedMore) await loadRows(false, {quiet: true});
        }
      }
      if (terminal(status.state)) {
        await savedBatches();
        const full = await api("/api/experiments/runs/" + encodeURIComponent(batchId));
        if (state.batch?.id === batchId) { state.batch = full; renderBatch(); }
      }
    } catch(error) { message(error); } finally { state.pollBusy=false; }
  }
  async function startExperiment(revision = null) {
    if(state.submitting || (state.batch && !terminal(state.batch.state))) return;
    message(null);
    if($("exp-start").value > $("exp-end").value) { message("Start date must be on or before end date."); return; }
    state.submitting=true; $("exp-run").disabled=true;
    if (revision) renderHarness();
    try {
      const symbols = $("exp-symbols").value.split(/[\s,]+/).filter(Boolean);
      const draft = {market:$("exp-market").value, start_date:$("exp-start").value, end_date:$("exp-end").value,
        symbols, n_symbols: symbols.length ? null : Number($("exp-n").value),
        initial_capital:Number($("exp-capital").value),
        position_notional:Number($("exp-notional").value), slippage_pct:Number($("exp-slippage").value)/100,
        txn_cost_pct:$("exp-cost").value === "" ? null : Number($("exp-cost").value)/100,
        holdout_start:$("exp-holdout").value || null, short_policy:$("exp-shorts").value || "exclude", borrow_rate:Number($("exp-borrow").value || 3)/100,
        end_policy:$("exp-end-policy").value};
      if (revision) draft.source_ids = [revision.source_id];
      else if ($("exp-run-scope").value === "selected") {
        if (!state.selected) throw new Error("Choose an experiment first.");
        draft.source_ids = [state.selected];
      } else if ($("exp-run-scope").value === "custom") {
        draft.source_ids = customSourceIds();
        if (!draft.source_ids.length) throw new Error("Custom code is unavailable in this catalog.");
      }
      if (revision) draft.revision = revision;
      const signature=JSON.stringify(draft);
      if(state.pendingSubmission?.signature !== signature) {
        const key=crypto.randomUUID ? crypto.randomUUID() : Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
        state.pendingSubmission={signature,key};
      }
      const payload={...draft,idempotency_key:state.pendingSubmission.key};
      state.batch = await api("/api/experiments/runs", {method:"POST", body:JSON.stringify(payload)});
      state.pendingSubmission=null;
      renderBatch(); await savedBatches(); if(state.selected) await selectSource(state.selected);
    } catch(error) { message(error); } finally {
      state.submitting=false; renderRunScope();
      if (state.tab === "adjustments") renderHarness();
    }
  }
  $("exp-form").addEventListener("submit", event => {
    event.preventDefault(); return startExperiment();
  });
  $("exp-cancel").addEventListener("click", async () => {
    if(!state.batch) return;
    try { state.batch = await api("/api/experiments/runs/"+encodeURIComponent(state.batch.id)+"/cancel",{method:"POST"}); renderBatch(); } catch(error) { message(error); }
  });
  $("exp-search").addEventListener("input",renderFolders); $("exp-filter").addEventListener("change",renderFolders);
  $("exp-shorts").addEventListener("change",renderFolders);
  const customSourceIds = () => state.catalogSources.filter(source =>
    hasCustomCode(source, $("exp-market").value)).map(source => source.id);
  function renderRunScope() {
    const scope = $("exp-run-scope").value;
    const unavailable = scope === "custom" && !customSourceIds().length;
    $("exp-run").textContent = scope === "selected" ? "Start selected experiment" :
      scope === "custom" ? unavailable ? "Custom code unavailable" : "Start custom code" : "Start all folders";
    $("exp-run").disabled = unavailable || state.submitting || Boolean(state.batch && !terminal(state.batch.state));
    if (state.tab === "adjustments") renderHarness();
  }
  $("exp-run-scope").addEventListener("change",renderRunScope);
  $("exp-market").addEventListener("change", () => {
    const ph=$("exp-market").value==="ph"; $("exp-capital").value=ph?"1000000":"100000"; $("exp-notional").value=ph?"100000":"10000";
    const count=$("exp-n");
    if(count.value===count.dataset.us || count.value===count.dataset.ph) count.value=ph?count.dataset.ph:count.dataset.us;
    renderRunScope();
    if(!state.batch) { renderFolders(); if(state.detail) renderDetail(state.detail); }
  });
  function resetDraft() {
        ++state.epoch; ++state.tableEpoch;
        state.batch=null; state.sources=state.catalogSources; state.folderSignature=null;
        $("exp-run").disabled=false; $("exp-cancel").disabled=true;
        $("exp-status").textContent="Ready to configure a batch."; $("exp-progress").value=0;
        $("exp-progress-label").textContent=""; $("exp-run-id").textContent="";
        $("exp-frozen").hidden=true; $("exp-data-errors").hidden=true; message(null);
        try { localStorage.removeItem("experiments-last-batch"); } catch (_) {}
        renderRunScope();
  }
  $("exp-history").addEventListener("change", async () => {
    try { if($("exp-history").value) await openBatch($("exp-history").value);
      else { resetDraft(); renderFolders(); if(state.selected) await selectSource(state.selected); }
    } catch(error) { message(error); }
  });
  document.querySelectorAll("[data-exp-tab]").forEach(button => button.addEventListener("click", () => showTab(button.dataset.expTab)));
  $("exp-harness-reload").addEventListener("click", () => loadHarness(true));
  $("exp-harness-backtest").addEventListener("click", backtestHarness);
  $("exp-workspace-documents-toggle").addEventListener("click", () => {
    workspaceDocs.show = !workspaceDocs.show;
    renderDocuments(state.detail.source);
    renderProvenance(state.detail.source);
    if (state.doc === "writeup") return ensureWriteup();
  });
  $("exp-doc-writeup").addEventListener("click", () => { showDoc("writeup"); revealDocMatch(); return ensureWriteup(); });
  $("exp-doc-plan").addEventListener("click", () => { showDoc("plan"); revealDocMatch(); });
  $("exp-writeup-history-toggle").addEventListener("click", () => {
    writeup.historyOpen = !writeup.historyOpen;
    renderWriteupActions();
    if (writeup.historyOpen && !writeup.versions) return writeupRequest(loadWriteup);
  });
  $("exp-writeup-edit").addEventListener("click", () => editWriteup("edit"));
  $("exp-writeup-restore").addEventListener("click", () => editWriteup("restore"));
  $("exp-writeup-cancel").addEventListener("click", () => {
    writeup.mode = null;
    writeup.error = null;
    renderDocuments(state.detail.source);
  });
  $("exp-writeup-form").addEventListener("submit", saveWriteup);
  $("exp-writeup-compare").addEventListener("click", compareWriteups);
  $("exp-doc-find").addEventListener("input", () => { if (state.detail) renderDocuments(state.detail.source); });
  $("exp-watch").addEventListener("click", () => {
    showTab("source");
    const player = $("exp-source-video");
    player.focus?.();
    player.play?.()?.catch?.(() => {});
  });
  $("exp-video-speed").addEventListener("change", () => {
    const rate = Number($("exp-video-speed").value);
    if (Number.isFinite(rate)) $("exp-source-video").playbackRate = rate;
  });
  $("exp-video-restart").addEventListener("click", () => {
    const player = $("exp-source-video");
    if (!player.dataset.source) return;
    try { player.currentTime = 0; } catch (_) {}
    videoPositions.delete(player.dataset.folder);
    player.play?.()?.catch?.(() => {});
  });
  const sourcePlayer = $("exp-source-video");
  sourcePlayer.addEventListener("loadedmetadata", () => {
    const duration = Number(sourcePlayer.duration);
    $("exp-video-status").textContent = Number.isFinite(duration) ? `Duration ${formatClock(duration)}` : "Ready";
    const rate = Number($("exp-video-speed").value);
    if (Number.isFinite(rate)) sourcePlayer.playbackRate = rate;
    const saved = videoPositions.get(sourcePlayer.dataset.folder);
    if (Number.isFinite(saved) && saved > 0.5 && (!Number.isFinite(duration) || saved < duration - 0.5))
      sourcePlayer.currentTime = saved;
  });
  sourcePlayer.addEventListener("error", () => {
    if (sourcePlayer.dataset.source) $("exp-video-status").textContent = "This video could not be played. Use Open video or try another browser.";
  });
  $("exp-sample").addEventListener("change",async()=>{ if (state.detail) { renderDetail(state.detail); await loadRows(false); } });
  $("exp-chart-measure").addEventListener("change",()=>drawEquity(selectedSummary().equity || {}));
  $("exp-chart-open").addEventListener("click", () => {
    const symbol = $("exp-chart-symbol").value;
    if (symbol) return showChart({symbol, sample: $("exp-sample").value || "training"});
  });
  $("exp-more").addEventListener("click",()=>loadRows(true));
  $("exp-chart-entry-jump").addEventListener("click", () => {
    const entry = $("exp-chart-entry");
    entry.focus({preventScroll:true});
    entry.scrollIntoView({block:"start"});
  });
  $("exp-chart-close").addEventListener("click",()=>$("exp-chart-dialog").close());
  $("exp-chart-copy-link").addEventListener("click", async () => {
    const link = $("exp-chart-link");
    const status = $("exp-chart-link-status");
    const request = chartRequest;
    try {
      await navigator.clipboard.writeText(link.value);
      if (request !== chartRequest || !$("exp-chart-dialog").open) return;
      link.hidden = true;
      status.textContent = "Trade link copied.";
    } catch (_) {
      if (request !== chartRequest || !$("exp-chart-dialog").open) return;
      status.textContent = "Copy the selected trade link.";
      link.hidden = false;
      link.focus();
      link.select();
    }
  });
  $("exp-chart-dialog").addEventListener("close", () => {
    if ($("exp-chart-dialog").open) return;
    ++chartRequest;
    experimentChart?.unmount();
    const url = new URL(window.location.href);
    if (url.searchParams.get("tab") === "trades" && url.searchParams.has("record")) {
      ["record", "symbol", "sample"].forEach(key => url.searchParams.delete(key));
      window.history.replaceState(null, "", url);
    }
  });
  window.addEventListener("resize",()=>drawEquity(selectedSummary().equity || {}));

  function importError(error) {
    const box = $("exp-import-error");
    if (!error) { box.hidden = true; box.replaceChildren(); return; }
    const errors = Array.isArray(error.errors) ? error.errors : [];
    box.hidden = false;
    if (!errors.length) { box.textContent = error.message || String(error); return; }
    box.replaceChildren(
      node("p", `${errors.length} source link${errors.length === 1 ? "" : "s"} need attention:`),
      ...errors.map(item => node("p",
        `Slot ${item.slot}: ${item.reason}${item.value ? ` — ${item.value}` : ""}`)));
  }
  const playbackKey = (id, member) => `${id}|${member}`;
  const storedPosition = key => {
    try {
      const value = typeof sessionStorage !== "undefined" ? sessionStorage.getItem(`exp-video:${key}`) : null;
      return value == null ? null : Number(value);
    } catch { return null; }
  };
  const storePosition = (key, value) => {
    try { if (typeof sessionStorage !== "undefined") sessionStorage.setItem(`exp-video:${key}`, String(value)); }
    catch { /* storage is optional */ }
  };
  function renderImportMembers(source) {
    const members = source.sources || [];
    $("exp-import-members").replaceChildren(...members.map(member => {
      const line = node("div",
        `${member.member_id} · ${label(member.kind)} · ${label(member.state)}`
        + `${member.url ? ` · ${member.url}` : ""}`
        + `${member.error ? ` — ${member.error}` : member.message ? ` — ${member.message}` : ""}`);
      if (source.id && member.artifact_dir) {
        for (const [name, path] of [["draft", `${member.artifact_dir}/video-analysis.md`],
                                    ["transcript", `${member.artifact_dir}/transcript.txt`],
                                    ["Pine", `${member.artifact_dir}/source.pine`],
                                    ["manifest", `${member.artifact_dir}/manifest.json`]]) {
          const link = node("a", ` · ${name}`);
          link.href = importPath(source.id) + "/files/" + path;
          line.append(link);
        }
      }
      if (source.id && member.kind === "video" && member.media?.path) {
        const folder = member.artifact_dir && member.artifact_dir !== "." ? member.artifact_dir + "/" : "";
        const key = playbackKey(source.id, member.member_id);
        const start = storedPosition(key) ?? Number(member.locators?.start ?? 0);
        const play = node("button", `Play ${member.member_id}`);
        play.type = "button";
        play.className = "btn";
        play.addEventListener("click", () => {
          const player = $("exp-source-video");
          videoPositions.set(key, start);
          storePosition(key, start);
          player.src = importPath(source.id) + "/files/" + folder + member.media.path;
          player.hidden = false;
          player.currentTime = start;
          player.play?.();
        });
        line.append(play);
        line.append(node("span", ` · seek ${start.toFixed(1)}s`));
      }
      if (source.id && member.kind === "pine" && member.artifact_dir) {
        const view = node("button", "View Pine lines");
        view.type = "button";
        view.className = "btn";
        view.addEventListener("click", async () => {
          const pre = node("pre", "Loading Pine source…");
          line.append(pre);
          const info = [member.metadata?.revision != null ? `revision ${member.metadata.revision}` : null,
                        member.metadata?.visibility ? `visibility ${member.metadata.visibility}` : null,
                        member.metadata?.language_version ? `Pine v${member.metadata.language_version}` : null]
            .filter(Boolean).join(" · ");
          try {
            if (typeof fetch !== "function") throw new Error("unavailable");
            const response = await fetch(importPath(source.id) + "/files/" + member.artifact_dir + "/source.pine");
            if (!response.ok) throw new Error("unavailable");
            const text = await response.text();
            pre.textContent = `${info ? info + "\n" : ""}`
              + text.split("\n").map((lineText, index) => `${index + 1}: ${lineText}`).join("\n");
          } catch {
            pre.textContent = `Pine source unavailable${info ? ` · ${info}` : ""}`;
          }
        });
        line.append(view);
      }
      return line;
    }));
  }
  async function refreshCatalog() {
    const snapshot = new Map(state.catalogSources.map(source =>
      [source.id, `${source.import_state}|${source.import_stage}|${source.progress_revision ?? ''}`]));
    const result = await api("/api/experiments/catalog");
    state.catalogSources = result.sources.map(source => ({...source}));
    if (!state.batch) state.sources = state.catalogSources;
    state.folderSignature = null;
    renderFolders();
    return snapshot;
  }
  let importPollBusy = false;
  async function pollImports() {
    if (importPollBusy) return;
    importPollBusy = true;
    try {
      const before = await refreshCatalog();
      const current = state.catalogSources.find(source => source.id === state.selected);
      const pending = current?.import_state && importActive(current.import_state);
      const changed = current?.import_state && before.get(current.id) !== `${current.import_state}|${current.import_stage}|${current.progress_revision ?? ''}`;
      const published = current?.import_state === "completed" && unpublishedImport(state.detail?.source);
      if (!state.batch && (changed || pending || published)) await selectSource(current.id).catch(message);
      if (!state.importReady) importError(null);
      state.importReady = true;
    } catch (error) {
      state.importReady = false;
      importError(error);
    } finally { importPollBusy = false; }
  }
  function importNotice(text) {
    const box = $("exp-import-capabilities");
    if (!box) return;
    box.textContent = text || "";
    box.hidden = !text;
  }
  function importNoticeText(result) {
    const jobs = result.jobs || [];
    const reused = result.reused || [];
    const parts = [];
    if (jobs.length > 1) parts.push(`${jobs.length} folders queued`);
    if (reused.length) parts.push(`${reused.length} link${reused.length === 1 ? "" : "s"} already imported`
      + ` — showing ${reused[0].member_id} of ${reused[0].import_id}`);
    return parts.join(" · ");
  }
  let pendingImport = 0;
  function pendingFolder(text) {
    const title = text.split(/\r?\n/).map(line => line.trim()).filter(Boolean)[0] || "New folder";
    return {id: `pending-${++pendingImport}`, number: 0, title: title.slice(0, 120), origin: "url",
      availability: "blocked", kind: "blocked", markets: [], parameters: {}, assumptions: [], limitations: [],
      blocker: "Queued", import_state: "queued", import_stage: "queued", pending: true, retryable: false};
  }
  $("exp-import-form").addEventListener("submit",async event=>{
    event.preventDefault(); if(state.importing) return;
    const text=$("exp-import-url").value.trim();
    if(!text) { importError("Enter at least one source link."); return; }
    const groups=text.split(/\r?\n\s*\r?\n/).map(group=>group.trim()).filter(Boolean);
    const body=groups.length > 1 ? {batches:text} : {urls:text};
    if($("exp-import-reuse")?.checked) body.reuse = true;
    state.importing=true; $("exp-import-submit").disabled=true; importError(null); importNotice(null);
    const queued = pendingFolder(text);
    if(!state.batch) { state.catalogSources.unshift(queued); state.sources = state.catalogSources; renderFolders(); }
    try {
      const result=await api("/api/experiments/imports",{method:"POST",body:JSON.stringify(body)});
      await refreshCatalog();
      $("exp-import-url").value="";
      importNotice(importNoticeText(result));
      const job=result.jobs ? result.jobs[0] : result;
      if(state.batch) return;
      $("exp-history").value="";
      resetDraft();
      $("exp-search").value=""; $("exp-filter").value="all";
      state.selected=job.id; $("exp-run-scope").value="selected"; renderRunScope();
      await selectSource(job.id);
    } catch(error) { importError(error); }
    finally {
      state.importing=false; $("exp-import-submit").disabled=false;
      if(!state.batch && state.catalogSources.includes(queued)) {
        state.catalogSources = state.catalogSources.filter(source => source !== queued);
        if(!state.sources.includes(queued)) state.sources = state.catalogSources;
      }
    }
  });
  async function deleteSource(id) {
    const source = state.catalogSources.find(item => item.id === id);
    const generated = Boolean(source?.import_state) || Boolean(source?.origin === "url");
    const name = source?.title || id;
    const prompt = generated
      ? `Delete “${name}”? Its saved video, generated documents, workspace and writeup versions are removed permanently. Saved batches keep their frozen results.`
      : `Hide “${name}” from the folder list? This archived source ships with the app, so it is hidden rather than deleted.`;
    if (!window.confirm(prompt)) return;
    const result = await api(sourcePath(id), {method: "DELETE"});
    state.selected = null; state.detail = null;
    await refreshCatalog();
    $("exp-selected").hidden = true; $("exp-empty").hidden = false;
    const url = new URL(window.location.href); url.searchParams.delete("folder");
    window.history.replaceState(null, "", url);
    const next = state.sources[0]?.id;
    if (next) await selectSource(next);
    return result;
  }
  $("exp-delete").addEventListener("click", () => {
    if (state.selected) deleteSource(state.selected).catch(message);
  });
  async function importAction(path, button) {
    if (!state.selected) return;
    button.disabled = true;
    try { await api(importPath(state.selected) + path, {method:"POST"}); }
    catch (error) { message(error); button.disabled = false; return; }
    await refreshCatalog();
    await selectSource(state.selected).catch(message);
  }
  $("exp-import-cancel").addEventListener("click", () => importAction("/cancel", $("exp-import-cancel")));
  $("exp-import-retry").addEventListener("click", () => importAction("/retry", $("exp-import-retry")));
  $("exp-import-publish").addEventListener("click", async () => {
    const source = state.detail?.source;
    if (!source || !importParked(source.import_state)) return;
    const button = $("exp-import-publish");
    button.disabled = true;
    try {
      await api(importPath(source.id) + "/publish-partial", {method:"POST",
        body: JSON.stringify({attempt: source.attempt, progress_revision: source.progress_revision})});
    } catch (error) { message(error); button.disabled = false; return; }
    await refreshCatalog();
    await selectSource(source.id).catch(message);
  });
  async function init() {
    const params=new URLSearchParams(window.location.search);
    const tab = params.get("tab");
    const linkedTrade = tab === "trades" && params.has("record");
    if (!linkedTrade) state.selected = params.get("folder");
    try {
      if($("exp-market").value === "ph") { $("exp-capital").value="1000000"; $("exp-notional").value="100000"; }
      await refreshCatalog(); $("exp-run").disabled=false;
      const batches=await savedBatches();
      const requested = params.get("batch");
      if (linkedTrade) {
        const folder = params.get("folder"), symbol = params.get("symbol"), cursor = params.get("record");
        if (!requested || !folder || !symbol || !/^[1-9]\d*$/.test(cursor)) {
          throw new Error("This trade link is incomplete or invalid.");
        }
        const sample = params.get("sample") === "holdout" ? "holdout" : "training";
        $("exp-sample").value = sample;
        await showTab("trades");
        await openBatch(requested, folder);
        if (state.batch?.id === requested && state.selected === folder && state.tab === "trades" && state.detail?.run) {
          await showChart({symbol, cursor}, sample);
        }
        return;
      }
      const linkedSource = state.catalogSources.find(source => source.id === state.selected);
      const folderLink = linkedSource && (tab === "adjustments" || linkedSource.origin === "url");
      let saved=requested;
      if(!saved) { try { saved=localStorage.getItem("experiments-last-batch"); } catch (_) {} }
      const active=batches.find(b=>!terminal(b.state));
      const explicit = requested && batches.some(b => b.id === requested);
      if(explicit || (!folderLink && (active || (saved && batches.some(b=>b.id===saved))))) {
        await openBatch(explicit ? requested : active?.id || saved);
      }
      else if(state.selected) await selectSource(state.selected);
      else if(state.sources.length) await selectSource(state.sources.find(s=>availability(s)==="ready")?.id || state.sources[0].id);
      if (!unpublishedImport(state.detail?.source) && ["adjustments", "performance", "trades"].includes(tab)) await showTab(tab);
    } catch(error) { message(error); }
  }
  init();
  pollImports();
  const timer = setInterval(() => Promise.all([poll(), pollImports()]), 5000);
  window.addEventListener("pagehide", () => {
    clearInterval(timer);
    clearTimeout(state.harness?.timer);
  });
})();
