/* Independent all-folder historical batches. Text from sources is always textContent. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const terminal = state => ["completed", "completed-with-blockers", "blocked", "failed", "cancelled", "interrupted"].includes(state);
  const state = {sources: [], catalogSources: [], batch: null, selected: null, detail: null, tab: "positions", next: null,
    epoch: 0, tableEpoch: 0, pollBusy: false, rows: [], loadedMore: false, submitting: false,
    recordsKey: null, recordsFinal: false,
    pendingSubmission: null, folderSignature: null, doc: "writeup",
    workspace: null, workspaceEpoch: 0, workspaceBusy: false, workspaceError: null,
    coding: {jobs: [], account: null, busy: false, check: null}, codingPrompts: new Map(), codingReplies: new Map(), adjustmentSessions: new Map(),
    comparison: {busy: false, data: null, error: null, pendingKey: null},
    gitCapability: null, commit: {busy: false, preview: null, error: null},
    imports: [], importSelected: null, importDetail: null, importEpoch: 0, importBusy: false, importing: false};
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
  const sourcePath = id => "/api/experiments/sources/" + encodeURIComponent(id);
  const writeupPath = () => sourcePath(state.selected) + "/writeup";
  const visibleWriteup = source => writeup.view?.content ?? writeup.current?.content ?? source.writeup;
  const visibleWriteupHash = source => writeup.view?.sha256 ?? writeup.current?.sha256 ?? source.writeup_sha256;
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
      button.append(node("strong", source.title), badge(runFor(source.id)?.state || availability(source)),
        node("small", source.id));
      if (source.native) button.append(node("small", source.native.label, "exp-custom-label"));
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
    if (state.tab === "adjustments") renderWorkspace();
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
    const implementation = source.native ? `Code ${source.native.code_sha256} · Video ${source.native.video_sha256}` :
      `Adapter ${source.adapter_version || "blocked"}`;
    $("exp-provenance").textContent = `Writeup ${visibleWriteupHash(source)} · Plan ${source.plan_sha256} · ${implementation}`;
  }
  function writeupLabel(version) {
    const saved = version.saved_at ? new Date(version.saved_at).toLocaleString() : "Original source";
    return [`Version ${version.version}`, version.author, saved].filter(Boolean).join(" · ");
  }
  function renderWriteupActions() {
    const current = writeup.current || state.detail?.source.writeup_version;
    const view = writeup.view || current;
    const older = view && current && view.version !== current.version;
    $("exp-writeup-tools").hidden = state.doc !== "writeup";
    $("exp-writeup-status").textContent = view ? `${writeupLabel(view)}${older ? " · Read-only" : " · Current"}` : "";
    $("exp-writeup-edit").hidden = Boolean(writeup.mode || older);
    $("exp-writeup-edit").disabled = !writeup.current || Boolean(writeup.busy);
    $("exp-writeup-restore").hidden = !older || Boolean(writeup.mode);
    $("exp-writeup-restore").disabled = Boolean(writeup.busy);
    $("exp-writeup-history-toggle").disabled = Boolean(writeup.mode || writeup.busy);
    $("exp-writeup-history-toggle").setAttribute("aria-expanded", String(Boolean(writeup.historyOpen)));
    $("exp-writeup-history").hidden = !writeup.historyOpen || Boolean(writeup.mode);
    $("exp-writeup-form").hidden = !writeup.mode;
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
    if (!state.detail || active.busy) return;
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
    if (!writeup.current && state.detail) return writeupRequest(loadWriteup);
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
    const text = state.doc === "plan" ? state.detail.source.plan : visibleWriteup(state.detail.source);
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
    $("exp-writeup").hidden = !showingWriteup || writeup.mode === "edit";
    $("exp-plan").hidden = showingWriteup;
    renderDocStatus();
    renderWriteupActions();
  }
  function renderDocuments(source) {
    const writeChanged = paintDoc($("exp-writeup"), visibleWriteup(source) || "");
    const planChanged = paintDoc($("exp-plan"), source.plan || "");
    showDoc(state.doc);
    if ((state.doc === "plan" && planChanged) || (state.doc !== "plan" && writeChanged)) revealDocMatch();
  }
  function workspacePath() {
    return `/api/experiments/sources/${encodeURIComponent(state.selected)}/workspace`;
  }
  const adjustmentSession = () => state.adjustmentSessions.get(state.selected) || "";
  const conversationKey = () => `${state.selected}/${adjustmentSession()}`;
  function sessionEndpoint(path) {
    const session = adjustmentSession();
    return session ? `${path}?session_id=${encodeURIComponent(session)}` : path;
  }
  function writeSessionUrl(url) {
    const session = adjustmentSession();
    if (session) url.searchParams.set("session", session);
    else url.searchParams.delete("session");
  }
  function renderSessions(workspace) {
    const list = $("exp-adjustment-sessions");
    const sessions = workspace.sessions || [];
    const rows = sessions.map((session, index) => {
      const title = (session.title || "").replace(/\s+/g, " ").trim();
      return {id: session.id, title: title ? Array.from(title).slice(0, 72).join("") : `Session ${index + 2}`};
    }).reverse();
    rows.push({id: "", title: "Original session"});
    const signature = JSON.stringify(rows);
    if (list.dataset.sessions !== signature) {
      list.dataset.sessions = signature;
      list.replaceChildren(...rows.map(({id, title}) => {
        const button = node("button", title, "exp-session-button");
        button.type = "button";
        button.title = title;
        button.dataset.session = id;
        button.addEventListener("click", () => switchSession(id));
        return button;
      }));
    }
    const activeSession = adjustmentSession();
    $("exp-chat-title").textContent = rows.find(row => row.id === activeSession)?.title || "Adjustments";
    for (const button of list.children) {
      button.setAttribute("aria-current", button.dataset.session === activeSession ? "true" : "false");
      button.disabled = state.workspaceBusy;
    }
    $("exp-adjustment-new-session").disabled = state.workspaceBusy;
    filterSessions();
  }
  function filterSessions() {
    const query = $("exp-session-search").value.trim().toLowerCase();
    const buttons = Array.from($("exp-adjustment-sessions").children);
    for (const button of buttons) button.hidden = !button.textContent.toLowerCase().includes(query);
    $("exp-session-no-match").hidden = buttons.some(button => !button.hidden);
  }
  function showAdjustmentFolders(open) {
    $("exp-layout").dataset.folderRail = open ? "open" : "closed";
    $("exp-adjustment-folders").setAttribute("aria-expanded", String(open));
  }
  async function switchSession(session, create = false) {
    if (state.workspaceBusy || (create && !state.workspace) ||
        (!create && state.workspace && session === adjustmentSession())) return;
    if (create) {
      const epoch = state.workspaceEpoch;
      state.workspaceBusy = true;
      state.workspaceError = null;
      renderWorkspace();
      try {
        const result = await api(sessionEndpoint(workspacePath() + "/sessions"), {method:"POST"});
        if (state.workspaceEpoch !== epoch) return;
        session = result.session_id;
      } catch (error) {
        if (state.workspaceEpoch === epoch) state.workspaceError = error.message || String(error);
        return;
      } finally {
        if (state.workspaceEpoch === epoch) { state.workspaceBusy = false; renderWorkspace(); }
      }
    }
    if (create) $("exp-session-search").value = "";
    state.adjustmentSessions.set(state.selected, session);
    const url = new URL(window.location.href);
    writeSessionUrl(url);
    window.history.replaceState(null, "", url);
    resetWorkspaceView();
    renderWorkspace();
    return workspaceRequest();
  }
  function canEditWorkspace() {
    return Boolean(state.workspace?.source_id === state.selected && !state.workspaceBusy);
  }
  function renderWorkspace() {
    const valid = state.sources.some(source => source.id === state.selected);
    const saved = state.batch && state.detail?.source;
    const workspace = state.workspace;
    $("exp-workspace-frozen").hidden = !saved;
    if (saved) {
      const revision = saved.revision ? `Revision ${saved.revision.revision_id} · Bundle ${saved.revision.bundle_hash}` : "Source adapter";
      $("exp-workspace-frozen-pins").textContent = `${revision} · Writeup ${saved.writeup_sha256 || "—"} · Plan ${saved.plan_sha256 || "—"}`;
    }
    $("exp-workspace-open").hidden = !saved || Boolean(workspace);
    $("exp-workspace-open").disabled = state.workspaceBusy;
    $("exp-workspace-review").hidden = !workspace;
    $("exp-adjustment-original").hidden = !adjustmentSession() || Boolean(workspace) ||
      state.workspaceBusy || !state.workspaceError;
    $("exp-workspace-status").textContent = !valid ? "Select a folder to edit its strategy." :
      state.workspaceBusy ? "Loading workspace…" : saved && !workspace ?
      "Open the workspace to edit this folder's strategy." : "";
    $("exp-workspace-error").hidden = !state.workspaceError;
    $("exp-workspace-error").textContent = state.workspaceError || "";
    const editable = canEditWorkspace();
    $("exp-workspace-name").disabled = !editable;
    $("exp-workspace-save").disabled = !editable;
    $("exp-workspace-discard").disabled = !editable || workspace.draft_id === workspace.baseline_id;
    $("exp-workspace-checkpoint").disabled = !editable;
    $("exp-workspace-restore").disabled = !editable || !workspace.checkpoints.length;
    $("exp-workspace-backtest").disabled = !editable || state.submitting || Boolean(state.batch && !terminal(state.batch.state))
      || workspace.draft.format === "notes-only" || ["invalid", "ineligible"].includes(workspace.draft.validation?.status);
    renderComparison();
    renderCommit();
    if (!workspace) return;
    renderSessions(workspace);
    const draft = workspace.draft;
    const checkpoint = workspace.checkpoints.find(item => item.revision_id === workspace.baseline_id);
    $("exp-workspace-revision").textContent = `${workspace.source_id} · Draft ${draft.revision_id} · Parent ${draft.parent_id || "Source seed"} · Saved baseline ${checkpoint?.name || "—"}`;
    const input = $("exp-workspace-name");
    if (input.dataset.revision !== draft.revision_id) {
      input.dataset.revision = draft.revision_id;
      input.value = workspace.checkpoints.find(item => item.revision_id === draft.revision_id)?.name || "";
    }
    const select = $("exp-workspace-checkpoint"), selected = select.value;
    select.replaceChildren(...workspace.checkpoints.map(item => {
      const option = node("option", item.name); option.value = item.revision_id; return option;
    }));
    select.value = workspace.checkpoints.some(item => item.revision_id === selected) ? selected : workspace.baseline_id;
    $("exp-workspace-notes").textContent = draft.files["notes.md"];
    renderConversation(draft);
    const changes = Object.entries(draft.diff).map(([file, patch]) => {
      const block = node("div"); block.append(node("strong", file), node("pre", patch || "Empty file")); return block;
    });
    $("exp-workspace-diff").replaceChildren(...(changes.length ? changes : [node("p", "No changes from the parent.", "muted")]));
    renderCoding();
  }
  function renderConversation(draft) {
    const conversation = $("exp-workspace-conversation");
    const signature = `${conversationKey()}/${draft.revision_id}/${draft.messages.at(-1)?.message_id || ""}`;
    if (conversation.dataset.revision === signature) return;
    const scroll = $("exp-chat-scroll");
    const key = conversationKey();
    const follow = conversation.dataset.session !== key || scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 80;
    conversation.dataset.session = key;
    conversation.dataset.revision = signature;
    $("exp-chat-empty").hidden = draft.messages.length > 0;
    const latest = draft.messages.findLast(item => item.role === "assistant");
    const questionPrefix = "Open question — ";
    conversation.replaceChildren(...draft.messages.map(item => {
      const user = item.role === "user";
      const block = node("article", null, user ? "exp-chat-message exp-chat-user" : "exp-chat-message");
      block.append(node("strong", user ? "You" : "Assistant"));
      for (const paragraph of (user ? [item.content] : item.content.split("\n\n"))) {
        if (!paragraph.startsWith(questionPrefix) || user) {
          block.append(node("p", paragraph));
          continue;
        }
        const question = paragraph.slice(questionPrefix.length);
        const card = node("div", null, "exp-chat-question");
        card.append(node("strong", item === latest ? "Open question" : "Question"), node("p", question));
        if (item === latest) {
          const button = node("button", "Reply", "btn");
          button.type = "button";
          button.addEventListener("click", () => {
            state.codingReplies.set(conversationKey(), {revision: draft.revision_id, question});
            renderCoding();
            $("exp-coding-prompt").focus();
          });
          card.append(button);
        }
        block.append(card);
      }
      return block;
    }));
    if (follow) window.requestAnimationFrame(() => {
      if (conversation.dataset.revision === signature) scroll.scrollTop = scroll.scrollHeight;
    });
  }
  function renderReply() {
    const reply = state.codingReplies.get(conversationKey());
    $("exp-coding-reply").hidden = !reply;
    $("exp-coding-question").textContent = reply?.question || "";
    $("exp-coding-prompt").placeholder = reply ? "Write your answer…" : "Ask about the strategy or describe a change…";
    return reply;
  }
  function renderCommit() {
    const commit = state.commit, workspace = state.workspace, capability = state.gitCapability;
    const preview = commit.preview?.revision_id === workspace?.baseline_id ? commit.preview : null;
    const sha = preview?.sha || workspace?.commit_sha;
    const ready = canEditWorkspace() && capability?.available && workspace?.commit_available && !commit.busy && !sha;
    $("exp-commit-preview").disabled = !ready;
    $("exp-commit-review").hidden = !preview || Boolean(sha);
    $("exp-commit-confirm").disabled = !ready || !preview;
    $("exp-commit-confirm").textContent = preview?.state === "recovery" ? "Resume commit" : "Commit saved revision";
    $("exp-commit-status").textContent = commit.error || (sha ? `Committed ${sha}` : commit.busy ? "Checking the Git export…" :
      !capability?.available ? capability?.message || "" : !workspace?.commit_available ? "Save a validated revision with a completed backtest to enable commit." : "");
    if (!preview || sha) return;
    const coverage = Object.entries(preview.backtest.coverage || {}).map(([key, value]) => `${label(key.replaceAll("_", "-"))} ${value}`).join(" · ");
    $("exp-commit-provenance").textContent = `Branch ${preview.branch} · Revision ${preview.revision_id} · Run ${preview.backtest.batch_id} · Closed trades ${preview.backtest.closed_trades}${coverage ? ` · ${coverage}` : ""}`;
    $("exp-commit-diff").replaceChildren(...Object.entries(preview.diff).map(([file, patch]) => {
      const block = node("div"); block.append(node("strong", file), node("pre", patch)); return block;
    }));
    const message = $("exp-commit-message");
    if (message.dataset.token !== preview.preview_token) {
      message.dataset.token = preview.preview_token;
      message.value = preview.message;
    }
    message.disabled = preview.state === "recovery" || !ready;
  }
  async function loadGitCapability() {
    if (state.gitCapability) return;
    try { state.gitCapability = await api("/api/experiments/commit-capability"); }
    catch (error) { state.gitCapability = {available:false, message:error.message || String(error)}; }
    renderCommit();
  }
  async function commitAction(confirm = false) {
    if ($(confirm ? "exp-commit-confirm" : "exp-commit-preview").disabled) return;
    const commit = state.commit, revision = state.workspace.baseline_id;
    const root = `${workspacePath()}/revisions/${encodeURIComponent(revision)}`;
    commit.busy = true; commit.error = null; renderCommit();
    try {
      if (confirm) {
        const preview = commit.preview;
        const body = {preview_token:preview.preview_token, run_id:preview.backtest.batch_id, message:$("exp-commit-message").value};
        const result = await api(sessionEndpoint(root + "/commit"), {method:"POST",body:JSON.stringify(body)});
        if (state.commit === commit) commit.preview = {...preview, ...result};
      } else {
        const preview = await api(sessionEndpoint(root + "/commit-preview"));
        if (state.commit === commit) commit.preview = preview;
      }
    } catch (error) {
      if (state.commit === commit) commit.error = error.message || String(error);
    } finally {
      if (state.commit === commit) { commit.busy = false; renderCommit(); }
    }
  }
  function comparisonTarget() {
    return state.detail?.source.revision && state.batch ? state.batch.id : state.workspace?.latest_run?.batch_id;
  }
  const compareMetrics = [
    ["net_pnl", "Net P&L"], ["max_drawdown_cash", "Cash drawdown"], ["trade_count", "Closed trades"],
    ["win_rate", "Win rate"], ["profit_factor", "Profit factor"], ["fees", "Fees"], ["open_count", "Open positions"],
    ["max_drawdown_pct", "Drawdown (%)"], ["gross_exposure", "Gross exposure"], ["net_exposure", "Net exposure"],
    ["peak_committed_basis", "Peak committed capital"],
  ];
  function compareNumber(value, key, currency) {
    if (value == null) return "—";
    if (["trade_count", "open_count"].includes(key)) return number(value, 0);
    if (key === "win_rate" || key === "max_drawdown_pct") return number(value * (key === "win_rate" ? 100 : 1), 2) + "%";
    return number(value, 2) + (key !== "profit_factor" && currency ? " " + currency : "");
  }
  function renderComparison() {
    const compare = state.comparison, data = compare.data, target = comparisonTarget();
    $("exp-comparison").hidden = !target;
    $("exp-comparison-start").disabled = !data?.can_start || compare.busy;
    $("exp-comparison-start").textContent = data?.selected_baseline_name ? `Replay ${data.selected_baseline_name}` : "Replay saved baseline";
    const earlier = state.workspace && data?.candidate.revision_id !== state.workspace.draft_id;
    const include = $("exp-coding-run"), previous = include.value;
    const choices = data && !earlier && data.candidate.state === "completed" ? data.samples.flatMap(sample =>
      sample.variants.filter(item => item.candidate).map(item => {
        const option = node("option", `${label(sample.name)} · ${item.name}`);
        option.value = JSON.stringify({batch_id:data.candidate.run_id, variant:item.name, sample:sample.name});
        return option;
      })) : [];
    include.replaceChildren(node("option", "No run summary"), ...choices);
    include.children[0].value = "";
    include.value = choices.some(item => item.value === previous) ? previous : "";
    $("exp-coding-run-label").hidden = !choices.length;
    $("exp-comparison-status").textContent = [compare.error || (compare.busy ? "Loading revision results…" : data?.message),
      data && earlier ? "These results belong to an earlier revision." : "", data?.candidate.error, data?.baseline?.error].filter(Boolean).join(" ");
    if (!data) { $("exp-comparison-links").replaceChildren(); $("exp-comparison-results").replaceChildren(); return; }
    const links = [["Candidate", data.candidate], ["Baseline", data.baseline]].flatMap(([name, run]) => {
      if (!run) return [];
      const link = node("a", `Open ${name.toLowerCase()} results`, "btn");
      link.href = `/experiments?batch=${encodeURIComponent(run.run_id)}&folder=${encodeURIComponent(data.source_id)}`;
      return [link, node("small", `${name} ${run.revision_id} · Run ${run.run_id}`, "muted")];
    });
    $("exp-comparison-links").replaceChildren(...links);
    const pages = data.samples.map(sample => {
      const section = node("section", null, "exp-metric-group");
      const coverage = values => Object.entries(values).map(([key, value]) => `${label(key.replaceAll("_", "-"))} ${value}`).join(" · ");
      section.append(node("h4", sample.name === "holdout" ? "Reserved holdout" : "Development window"));
      if (sample.partial) section.append(node("p", "Partial symbol coverage", "muted small"));
      if (Object.keys(sample.candidate_coverage).length) section.append(node("p", `Candidate · ${coverage(sample.candidate_coverage)}`, "muted small"));
      if (Object.keys(sample.baseline_coverage).length) section.append(node("p", `Baseline · ${coverage(sample.baseline_coverage)}`, "muted small"));
      for (const variant of sample.variants) {
        const table = node("table"), heading = node("tr"), thead = node("thead"), body = node("tbody");
        for (const column of ["Metric", "Baseline", "Candidate", "Difference"]) heading.append(node("th", column));
        thead.append(heading);
        const basis = node("tr");
        basis.append(node("th", "Accounting basis"), node("td", variant.baseline?.account_model || "—"),
          node("td", variant.candidate?.account_model || "—"), node("td", "—"));
        body.append(basis);
        for (const [key, title] of compareMetrics) {
          if (variant.baseline?.[key] == null && variant.candidate?.[key] == null) continue;
          const row = node("tr"); row.append(node("th", title));
          for (const side of ["baseline", "candidate", "delta"]) row.append(node("td", compareNumber(variant[side]?.[key], key, sample.currency)));
          body.append(row);
        }
        table.append(thead, body);
        const wrap = node("div", null, "table-wrap"); wrap.append(table);
        section.append(node("h5", variant.name));
        if (variant.reason) section.append(node("p", variant.reason, "muted small"));
        section.append(wrap);
      }
      return section;
    });
    for (const [label_, run] of [["Candidate", data.candidate], ["Baseline", data.baseline]]) {
      if (!run || !(run.label || run.assumptions.length || run.limitations.length)) continue;
      const scope = node("details"), collection = node("ul");
      for (const line of [run.label, ...run.assumptions, ...run.limitations].filter(Boolean)) collection.append(node("li", line));
      scope.append(node("summary", `${label_} execution assumptions`), collection); pages.push(scope);
    }
    $("exp-comparison-results").replaceChildren(...pages);
  }
  async function refreshComparison(start = false) {
    const target = comparisonTarget(), compare = state.comparison;
    if (!target || compare.busy || state.tab !== "adjustments") { renderComparison(); return; }
    const path = `/api/experiments/runs/${encodeURIComponent(target)}/folders/${encodeURIComponent(state.selected)}/comparison`;
    compare.busy = true; compare.error = null; renderComparison();
    try {
      let options;
      if (start) {
        const baseline = compare.data.selected_baseline_id, signature = `${target}:${baseline}`;
        if (compare.pendingKey?.signature !== signature) compare.pendingKey = {signature, key:crypto.randomUUID()};
        options = {method:"POST", body:JSON.stringify({baseline_id:baseline, idempotency_key:compare.pendingKey.key})};
      }
      const data = await api(sessionEndpoint(path), options);
      if (state.comparison === compare && target === comparisonTarget()) {
        compare.data = data;
        if (start) compare.pendingKey = null;
      }
    } catch (error) {
      if (state.comparison === compare) compare.error = error.message || String(error);
    } finally {
      if (state.comparison === compare) { compare.busy = false; renderComparison(); }
    }
  }
  const jobActive = job => ["queued", "running"].includes(job.state);
  function spend(value) {
    return value == null ? "Usage unknown" : `~$${Number(value).toFixed(value > 0 && value < .01 ? 4 : 2)}`;
  }
  function renderCoding() {
    const coding = state.coding, account = coding.account, validation = state.workspace?.draft.validation;
    const editable = canEditWorkspace() && !coding.busy;
    const permitted = account?.state === "configured";
    const active = coding.jobs.some(jobActive);
    const reply = renderReply();
    const staleReply = reply && reply.revision !== state.workspace?.draft_id;
    $("exp-coding-prompt").disabled = !canEditWorkspace();
    $("exp-coding-generate").disabled = !editable || !permitted || active || Boolean(staleReply);
    $("exp-coding-status").textContent = staleReply ? "The draft changed. Clear this reply or select a question from the current thread." :
      active ? "Assistant is working…" :
      !account ? "Loading model connection…" : !permitted ? "Configure an OpenAI key in Settings to send messages." : "";
    $("exp-coding-fix").hidden = validation?.status !== "invalid";
    $("exp-coding-fix").disabled = $("exp-coding-generate").disabled;
    $("exp-workspace-validation").textContent = validation ? `${label(validation.status)}${validation.diagnostic ? ` · ${validation.diagnostic}` : ""}` : "";
    $("exp-coding-check").disabled = coding.busy;
    $("exp-coding-snapshot").disabled = coding.busy || !permitted;
    if (account) {
      $("exp-coding-connection").textContent = `${account.model} · ${coding.check?.message ||
        (permitted ? `Key ${account.masked_key} configured` : "Configure an OpenAI key in Settings")}`;
      $("exp-coding-spend").textContent = [account.last && `Last request ${spend(account.last.estimated_usd)}`,
        account.folder && `Folder ${spend(account.folder.estimated_usd)}${account.folder.partial ? " (partial)" : ""}`,
        account.app && `App ${spend(account.app.estimated_usd)}${account.app.partial ? " (partial)" : ""}`].filter(Boolean).join(" · ");
      const balance = account.balance;
      $("exp-coding-balance").textContent = balance?.state === "estimated" ?
        `Estimated credits ${spend(balance.estimated_usd)}${balance.low ? " · Low credits" : ""}${balance.partial ? " · Partial usage" : ""}. Manual snapshot ${new Date(balance.recorded_at * 1000).toLocaleString()}. Other apps, expiry and account changes can affect actual credits.` : "Balance unavailable";
    }
    $("exp-coding-jobs").replaceChildren(...coding.jobs.map(job => {
      const card = node("div", null, "exp-workspace-card");
      card.append(node("strong", `${label(job.state)} · Attempt ${job.attempt}`));
      if (job.error) card.append(node("p", job.error));
      const tools = node("div", null, "toolbar exp-workspace-actions");
      const actions = jobActive(job) ? [["cancel", "Cancel"]] : job.state === "completed" ? [["redo", "Redo"]] : [["retry", "Retry"]];
      if (job.candidate_id && job.candidate_id !== state.workspace.draft_id) actions.push(["select", "Select candidate"]);
      for (const [action, title] of actions) {
        const button = node("button", title, "btn"); button.type = "button";
        button.disabled = !editable;
        button.addEventListener("click", () => action === "select"
          ? workspaceRequest("select", {revision_id:state.workspace.draft_id, candidate_id:job.candidate_id})
          : codingAction(`jobs/${encodeURIComponent(job.id)}/${action}`));
        tools.append(button);
      }
      card.append(tools); return card;
    }));
  }
  async function refreshCoding() {
    if (state.tab !== "adjustments" || !state.workspace || state.coding.busy) return;
    const coding = state.coding, old = new Map(coding.jobs.map(job => [job.id, job.state]));
    coding.busy = true; renderCoding();
    try {
      const result = await api(sessionEndpoint(workspacePath() + "/jobs"));
      if (state.coding !== coding) return;
      coding.jobs = result.jobs || []; coding.account = result.account;
      if (coding.jobs.some(job => job.state === "completed" && job.selected && old.get(job.id) !== "completed"
          && job.candidate_id !== state.workspace?.draft_id)) await workspaceRequest(undefined, undefined, false);
    } catch (error) {
      if (state.coding === coding) state.workspaceError = error.message || String(error);
    } finally {
      if (state.coding === coding) { coding.busy = false; renderWorkspace(); }
    }
  }
  async function codingAction(action, payload) {
    const folderBound = !action.startsWith("/");
    if (!state.workspace || state.coding.busy || (folderBound && !canEditWorkspace())) return;
    const coding = state.coding;
    const submittedPrompt = state.codingPrompts.get(conversationKey());
    const submittedReply = state.codingReplies.get(conversationKey());
    const endpoint = folderBound ? sessionEndpoint(workspacePath() + "/" + action) : "/api/experiments/coding" + action;
    coding.busy = true; state.workspaceError = null; renderWorkspace();
    try {
      const result = await api(endpoint, {method:"POST", body:payload ? JSON.stringify(payload) : undefined});
      if (state.coding !== coding) return;
      if (action === "/check") coding.check = result;
      else if (action === "/credit-snapshot") $("exp-coding-credit").value = "";
      else if (action === "jobs") {
        if (state.codingPrompts.get(conversationKey()) === submittedPrompt) {
          state.codingPrompts.delete(conversationKey());
          $("exp-coding-prompt").value = "";
        }
        if (state.codingReplies.get(conversationKey()) === submittedReply) state.codingReplies.delete(conversationKey());
        if (jobActive(result)) coding.jobs = [result, ...coding.jobs];
      }
    } catch (error) {
      if (state.coding === coding) state.workspaceError = error.message || String(error);
    } finally {
      if (state.coding === coding) { coding.busy = false; renderWorkspace(); }
    }
    if (state.coding === coding) await refreshCoding();
  }
  function generateChange(fix) {
    if ($("exp-coding-generate").disabled) return;
    const message = $("exp-coding-prompt").value.trim();
    const question = state.codingReplies.get(conversationKey())?.question;
    if (!message && (!fix || question)) {
      state.workspaceError = question ? "Write your answer before sending." : "Write a message before sending.";
      renderWorkspace();
      $("exp-coding-prompt").focus();
      return;
    }
    const instruction = question ? `Reply to the open question:\n${question}\n\nMy answer:\n${message}` :
      message || "Fix the selected draft's validation issue.";
    if (instruction.length > $("exp-coding-prompt").maxLength) {
      state.workspaceError = "Shorten your message so it fits with the quoted question.";
      renderWorkspace();
      return;
    }
    const payload = {revision_id:state.workspace.draft_id, instruction, fix};
    if ($("exp-coding-run").value) payload.run = JSON.parse($("exp-coding-run").value);
    return codingAction("jobs", payload);
  }
  async function workspaceRequest(action, payload, loadCoding = true) {
    if (state.workspaceBusy) return;
    if (!state.sources.some(source => source.id === state.selected)) { renderWorkspace(); return; }
    const epoch = ++state.workspaceEpoch;
    const endpoint = sessionEndpoint(workspacePath() + (action ? `/${action}` : ""));
    state.workspaceBusy = true; state.workspaceError = null; renderWorkspace();
    try {
      const workspace = await api(endpoint, action ? {method:"POST", body:JSON.stringify(payload)} : undefined);
      if (state.workspaceEpoch === epoch) state.workspace = workspace;
    } catch (error) {
      if (state.workspaceEpoch === epoch) state.workspaceError = error.message || String(error);
    } finally {
      if (state.workspaceEpoch === epoch) { state.workspaceBusy = false; renderWorkspace(); }
    }
    if (loadCoding && state.workspaceEpoch === epoch) await refreshCoding();
    if (state.workspaceEpoch === epoch) await refreshComparison();
    if (state.workspaceEpoch === epoch) await loadGitCapability();
  }
  function workspaceAction(action) {
    if (!canEditWorkspace()) return;
    const payload = {revision_id:state.workspace.draft_id};
    if (action === "save") {
      payload.name = $("exp-workspace-name").value.trim();
      if (!payload.name) { state.workspaceError = "Enter a revision name."; renderWorkspace(); return; }
    } else if (action === "restore") {
      payload.checkpoint_id = $("exp-workspace-checkpoint").value;
    }
    return workspaceRequest(action, payload);
  }
  function showTab(name) {
    state.tab = name;
    $("exp-layout").dataset.view = name;
    showAdjustmentFolders(false);
    const url = new URL(window.location.href);
    if (name === "adjustments" || name === "performance") url.searchParams.set("tab", name);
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
    if (state.tab === "source" && state.doc === "writeup") return ensureWriteup();
    if (state.tab === "performance") drawEquity(selectedSummary().equity || {});
    else if (state.tab === "adjustments") return Promise.all([workspaceRequest(), refreshComparison()]);
    else return loadRows(false);
  }
  function resetWorkspaceView() {
    ++state.workspaceEpoch;
    state.workspace = null; state.workspaceBusy = false; state.workspaceError = null;
    state.coding = {jobs: [], account: null, busy: false, check: null};
    state.comparison = {busy:false, data:null, error:null, pendingKey:null};
    state.commit = {busy:false, preview:null, error:null};
    $("exp-coding-prompt").value = state.codingPrompts.get(conversationKey()) || "";
    $("exp-coding-connection").textContent = "";
    $("exp-coding-spend").textContent = "";
    $("exp-coding-balance").textContent = "Balance unavailable";
  }
  async function selectSource(id) {
    if (id !== state.selected && $("exp-chart-dialog").open) $("exp-chart-dialog").close();
    writeup = {};
    renderWriteupHistory();
    if (id !== state.selected) $("exp-session-search").value = "";
    if (state.tab === "adjustments") showAdjustmentFolders(false);
    state.selected = id; state.detail = null; state.loadedMore = false;
    refreshCashPortfolios();
    const epoch = ++state.epoch; ++state.tableEpoch;
    resetWorkspaceView();
    renderFolders(); message(null);
    if (state.tab === "adjustments") renderWorkspace();
    try {
      let detail;
      if (state.batch) detail = await api(path());
      else {
        const source = await api(sourcePath(id));
        detail = {source, run: null};
      }
      if (epoch !== state.epoch) return;
      renderDetail(detail);
      if (state.tab === "source" && state.doc === "writeup") ensureWriteup();
      if (state.tab === "adjustments") await Promise.all([workspaceRequest(), refreshComparison()]);
      else await loadRows(false);
      if (epoch !== state.epoch) return;
      const url = new URL(window.location.href);
      url.searchParams.set("folder", id);
      writeSessionUrl(url);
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
          button.addEventListener("click", () => showChart(record)); td.append(button);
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
  async function showChart(record) {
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
      experimentChart ??= window.TVChart.create({viewKey:"experiment-chart-view", defaults:{vwap:false, rsi:false, dii:false}});
      if (payload.custom_chart) {
        const chart = payload.custom_chart;
        $("exp-chart-title").textContent = [symbol, chart.timeframes.join(" / "), chart.sample,
          record.variant, chart.implementation].filter(Boolean).join(" · ");
        host.dataset.custom = "true";
        experimentChart.mountCustom(host, chart, payload.record || record);
      } else if (payload.coverage) {
        throw new Error(payload.coverage.reason || "Saved chart is unavailable for this sample.");
      } else {
        experimentChart.mount(host, payload, {readOnly:true, toolsEl:$("exp-chart-tools")});
      }
      $("exp-chart-status").textContent = chartStatus(record, payload);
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
  async function savedBatches() {
    const result = await api("/api/experiments/runs");
    const select = $("exp-history");
    select.replaceChildren(node("option","New batch")); select.firstChild.value = "";
    result.batches.forEach(batch => { const option = node("option", `${batch.request.market.toUpperCase()} · ${batch.request.start_date} → ${batch.request.end_date} · ${label(batch.state)}`); option.value=batch.id; select.append(option); });
    if(state.batch) select.value=state.batch.id;
    return result.batches;
  }
  async function openBatch(id) {
    const epoch = ++state.epoch; ++state.tableEpoch;
    const batch = await api("/api/experiments/runs/" + encodeURIComponent(id));
    if(epoch !== state.epoch) return;
    state.batch = batch; renderBatch();
    $("exp-run-scope").value=batch.request.source_ids?.length === 1 ? "selected" : "all";
    renderRunScope();
    $("exp-history").value = id;
    try { localStorage.setItem("experiments-last-batch",id); } catch (_) {}
    if (!state.sources.some(s => s.id === state.selected)) state.selected = state.sources[0]?.id || null;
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
          if (state.tab === "adjustments") await refreshComparison();
          else if (!state.loadedMore) await loadRows(false, {quiet: true});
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
    if (revision) renderWorkspace();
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
      if (state.tab === "adjustments") renderWorkspace();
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
    if (state.tab === "adjustments") renderWorkspace();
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
  $("exp-workspace-open").addEventListener("click", () => workspaceRequest());
  $("exp-comparison-start").addEventListener("click", () => {
    if (!$("exp-comparison-start").disabled) return refreshComparison(true);
  });
  $("exp-commit-preview").addEventListener("click", () => commitAction());
  $("exp-commit-confirm").addEventListener("click", () => commitAction(true));
  $("exp-workspace-backtest").addEventListener("click", () => {
    if (!canEditWorkspace() || $("exp-workspace-backtest").disabled) return;
    const draft = state.workspace.draft;
    return startExperiment({source_id:state.selected, revision_id:draft.revision_id, bundle_hash:draft.bundle_hash});
  });
  $("exp-adjustment-original").addEventListener("click", () => switchSession(""));
  $("exp-session-search").addEventListener("input", filterSessions);
  $("exp-adjustment-folders").addEventListener("click", () => {
    showAdjustmentFolders($("exp-layout").dataset.folderRail !== "open");
  });
  $("exp-adjustment-new-session").addEventListener("click", () => switchSession("", true));
  $("exp-coding-prompt").addEventListener("input", () => state.codingPrompts.set(conversationKey(), $("exp-coding-prompt").value));
  $("exp-coding-form").addEventListener("submit", event => {
    event.preventDefault();
    return generateChange(false);
  });
  $("exp-coding-prompt").addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && !event.repeat) {
      event.preventDefault();
      return generateChange(false);
    }
  });
  $("exp-coding-clear-reply").addEventListener("click", () => {
    state.codingReplies.delete(conversationKey());
    renderCoding();
    $("exp-coding-prompt").focus();
  });
  $("exp-coding-fix").addEventListener("click", () => generateChange(true));
  $("exp-coding-check").addEventListener("click", () => codingAction("/check"));
  $("exp-coding-snapshot").addEventListener("click", () => {
    const raw = $("exp-coding-credit").value, amount = Number(raw);
    if (!raw || !Number.isFinite(amount) || amount < 0 || amount > 100000000) {
      state.workspaceError = "Enter a valid USD credit amount."; renderWorkspace(); return;
    }
    return codingAction("/credit-snapshot", {amount_usd:amount});
  });
  for (const action of ["save", "discard", "restore"]) {
    $("exp-workspace-" + action).addEventListener("click", () => workspaceAction(action));
  }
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
  $("exp-chart-dialog").addEventListener("close",()=>{ if (!$("exp-chart-dialog").open) { ++chartRequest; experimentChart?.unmount(); } });
  window.addEventListener("resize",()=>drawEquity(selectedSummary().equity || {}));

  const importTerminal = value => ["completed", "blocked", "failed", "interrupted", "cancelled"].includes(value);
  const importPath = id => "/api/experiments/imports/" + encodeURIComponent(id);
  function importError(error) {
    $("exp-import-error").hidden = !error;
    $("exp-import-error").textContent = error?.message || error || "";
  }
  async function refreshCatalog() {
    const result = await api("/api/experiments/catalog");
    state.catalogSources = result.sources;
    if (!state.batch) state.sources = state.catalogSources;
    state.folderSignature = null;
    renderFolders();
  }
  function renderImports(capabilities) {
    if (capabilities) $("exp-import-capabilities").textContent = capabilities.message;
    const fragment = document.createDocumentFragment();
    state.imports.forEach(job => {
      const row = node("div", null, "exp-import-row");
      const choose = node("button", job.url, "exp-import-url"); choose.type = "button";
      choose.setAttribute("aria-pressed", String(job.id === state.importSelected));
      choose.addEventListener("click", () => selectImport(job.id).catch(importError));
      row.append(choose, badge(job.state));
      if (["failed", "blocked", "interrupted", "cancelled"].includes(job.state)) {
        const retry = node("button", "Retry", "btn"); retry.type = "button";
        retry.addEventListener("click", async () => {
          retry.disabled = true; importError(null);
          try { await api(importPath(job.id) + "/retry", {method:"POST"}); await loadImports(); await selectImport(job.id); }
          catch(error) { importError(error); retry.disabled=false; }
        }); row.append(retry);
      } else if (!importTerminal(job.state)) {
        const cancel = node("button", "Cancel", "btn"); cancel.type = "button";
        cancel.addEventListener("click", async () => {
          cancel.disabled=true;
          try { await api(importPath(job.id) + "/cancel", {method:"POST"}); await loadImports(); await selectImport(job.id); }
          catch(error) { importError(error); cancel.disabled=false; }
        }); row.append(cancel);
      }
      fragment.append(row);
    });
    $("exp-import-list").replaceChildren(fragment);
  }
  async function selectImport(id) {
    state.importSelected=id; const epoch=++state.importEpoch;
    const job = await api(importPath(id));
    if (epoch !== state.importEpoch) return;
    state.importDetail=job;
    $("exp-import-detail").hidden=false;
    $("exp-import-status").textContent=job.state === job.stage ? label(job.state) : `${label(job.state)} · ${label(job.stage)}`;
    $("exp-import-message").textContent=job.error || job.message;
    $("exp-import-open").hidden=!job.source_id;
    const files=(job.files || []).filter(name => name !== "progress.json");
    const links=files.map(name => {
      const a=node("a",name); a.href=importPath(id)+"/files/"+name.split("/").map(encodeURIComponent).join("/");
      return a;
    });
    $("exp-import-files").replaceChildren(...links);
    const video=files.find(name=>/^video\.(mp4|webm)$/.test(name));
    const player=$("exp-import-video");
    const src=video ? importPath(id)+"/files/"+encodeURIComponent(video) : "";
    if (player.dataset.source !== src) {
      player.dataset.source=src;
      if (src) player.src=src;
      else { player.pause?.(); player.removeAttribute?.("src"); player.load?.(); }
    }
    player.hidden=!video;
    $("exp-import-preview").hidden=!video;
    renderImports();
  }
  async function loadImports() {
    const result=await api("/api/experiments/imports");
    const previous=new Map(state.imports.map(job=>[job.id,job.state]));
    state.imports=result.imports || [];
    renderImports(result.capabilities);
    if (state.imports.some(job=>job.state === "completed" && previous.get(job.id) !== "completed")) await refreshCatalog();
    return state.imports;
  }
  async function pollImports() {
    if (state.importBusy || !state.imports.some(job=>!importTerminal(job.state))) return;
    state.importBusy=true;
    try { await loadImports(); if (state.importSelected) await selectImport(state.importSelected); }
    catch(error) { importError(error); } finally { state.importBusy=false; }
  }
  $("exp-import-form").addEventListener("submit",async event=>{
    event.preventDefault(); if(state.importing) return;
    const url=$("exp-import-url").value.trim();
    if(!url) { importError("Enter a video URL."); return; }
    state.importing=true; $("exp-import-submit").disabled=true; importError(null);
    try {
      const job=await api("/api/experiments/imports",{method:"POST",body:JSON.stringify({url})});
      await loadImports(); await selectImport(job.id);
      if(job.state === "completed" && job.source_id && !state.batch) await openImportedSource();
    } catch(error) { importError(error); }
    finally { state.importing=false; $("exp-import-submit").disabled=false; }
  });
  async function openImportedSource() {
    const id=state.importDetail?.source_id;
    if(!id) return;
    await refreshCatalog();
    $("exp-history").value="";
    resetDraft();
    $("exp-search").value=""; $("exp-filter").value="all";
    state.selected=id; $("exp-run-scope").value="selected"; renderRunScope();
    await selectSource(id);
  }
  $("exp-import-open").addEventListener("click",()=>openImportedSource().catch(importError));
  async function init() {
    try {
      if($("exp-market").value === "ph") { $("exp-capital").value="1000000"; $("exp-notional").value="100000"; }
      await refreshCatalog(); $("exp-run").disabled=false;
      const batches=await savedBatches(), params=new URLSearchParams(window.location.search);
      state.selected=params.get("folder");
      if (state.selected && params.get("session")) state.adjustmentSessions.set(state.selected, params.get("session"));
      const requested = params.get("batch");
      let saved=requested;
      if(!saved) { try { saved=localStorage.getItem("experiments-last-batch"); } catch (_) {} }
      const active=batches.find(b=>!terminal(b.state));
      const explicit = requested && batches.some(b => b.id === requested);
      if(explicit || active || (saved && batches.some(b=>b.id===saved))) await openBatch(explicit ? requested : active?.id || saved);
      else if(state.selected) await selectSource(state.selected);
      else if(state.sources.length) await selectSource(state.sources.find(s=>availability(s)==="ready")?.id || state.sources[0].id);
      const tab = params.get("tab");
      if (tab === "adjustments" || tab === "performance") await showTab(tab);
      try { await loadImports(); if(state.imports.length) await selectImport(state.imports[0].id); }
      catch(error) { importError(error); }
    } catch(error) { message(error); }
  }
  init(); const timer=setInterval(()=>Promise.all([poll(),pollImports(),
    state.coding.jobs.some(jobActive) ? refreshCoding() : null,
    state.comparison.data?.state === "waiting" ? refreshComparison() : null]),5000); window.addEventListener("pagehide",()=>clearInterval(timer));
})();
