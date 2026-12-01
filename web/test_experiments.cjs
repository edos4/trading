// Exercise the actual client against a small fake DOM/API, including stale reads.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor(tag = 'div') {
    this.tag = tag; this.children = []; this.events = {}; this.dataset = {};
    this.attributes = {}; this.value = ''; this.hidden = false; this.disabled = false;
    this.textContent = ''; this.style = {}; this.classList = {toggle() {}};
  }
  addEventListener(name, callback) { this.events[name] = callback; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  showModal() { this.open = true; }
  close() { this.open = false; this.events.close?.(); }
  get firstChild() { return this.children[0]; }
  setAttribute(key, value) { this.attributes[key] = value; }
  querySelector(selector) { return this.parts?.[selector]; }
  getContext() { return {scale(){},clearRect(){},fillText(){},fillRect(){},beginPath(){},lineTo(){},moveTo(){},stroke(){}}; }
  set innerHTML(_) { throw new Error('Client must not render source text with innerHTML'); }
}
const elements = new Map();
const get = id => { if(!elements.has(id)) elements.set(id,new Element()); return elements.get(id); };
get('exp-table').parts = {thead:new Element('thead'), tbody:new Element('tbody')};
get('exp-data-errors').parts = {pre:new Element('pre')};
get('exp-chart-evidence').parts = {dl:new Element('dl')};
const tabs = ['positions','trades','signals','performance','outcomes','logs','source','adjustments'].map(name => {
  const el = new Element('button'); el.dataset.expTab = name; return el;
});
Object.entries({'exp-market':'us','exp-start':'2020-01-01','exp-end':'2021-01-01','exp-capital':'100000',
  'exp-notional':'10000','exp-slippage':'0.05','exp-cost':'','exp-symbols':'','exp-end-policy':'keep-open','exp-filter':'all',
  'exp-run-scope':'all'}).forEach(([k,v])=>get(k).value=v);
const source = (id,number,extra={})=>({id,number,title:`Source ${number}`,availability:'ready',markets:['us','ph'],
  parameters:{},assumptions:[],limitations:[],kind:'trades',writeup:'source text',plan:'plan text',...extra});
const sources = [source('406-ema',406,{source_strategy_implemented:true,native:{label:'custom code'},video_url:'/api/experiments/sources/406-ema/video'}),source('442-repaint',442,{availability:'blocked',blocker:'Repainting formula missing'}),
  source('167-stochastic',167,{kind:'event-study',title:'<img src=x onerror=alert(1)>'})];
const summary = pnl => ({kind:'trades',signal_count:2,trade_count:1,open_count:0,coverage:{evaluated_symbols:1},currency:'USD',
  variants: pnl == null ? {} : {book:{kind:'trades',net_pnl:pnl},other:{kind:'trades',net_pnl:pnl}},equity:{}});
const batch = {id:'batch-one',state:'completed-with-blockers',request:{market:'us',start_date:'2020-01-01',end_date:'2021-01-01'},
  progress:{total_symbols:1,completed_symbols:1},counts:{completed:2,blocked:1},
  runs:[{source:'406-ema',state:'completed',summary:summary(10)},{source:'442-repaint',state:'blocked',summary:null},
    {source:'167-stochastic',state:'completed',summary:summary(40)}]};
const calls = [];
const importJobs = [];
let deferred, pendingWorkspace, poll, failPost = false, keyCounter = 0, frozenRevision = null;
const positionRows = [];
const chartResponses = new Map();
const codingJobs = [];
const draftIds = new Map();
const workspace = id => ({source_id:id,draft_id:draftIds.get(id) || `draft-${id}`,baseline_id:`seed-${id}`,
  checkpoints:[{revision_id:`seed-${id}`,name:'Source seed'}],draft:{revision_id:draftIds.get(id) || `draft-${id}`,parent_id:`seed-${id}`,bundle_hash:'frozen-hash',
    files:{'notes.md':`Draft for ${id}`},messages:[{role:'user',content:'<script>strategy</script>'}],diff:{'notes.md':'+Draft'}}});
async function api(url, options={}) {
  calls.push({url,options});
  if(url==='/api/experiments/imports' && !options.method) return {imports:importJobs.map(j=>({...j})),capabilities:{ready:true,message:'Ready'}};
  if(url==='/api/experiments/imports' && options.method==='POST') {
    if(!importJobs.length) importJobs.push({id:'url-new',url:JSON.parse(options.body).url,state:'queued',stage:'queued',message:'Waiting',files:[]});
    return {...importJobs[0]};
  }
  if(url.startsWith('/api/experiments/imports/')) {
    const job=importJobs.find(j=>j.id===url.split('/')[4]);
    if(url.endsWith('/retry')) Object.assign(job,{state:'queued',stage:'queued',error:null});
    if(url.endsWith('/cancel')) Object.assign(job,{state:'cancelled',stage:'cancelled'});
    return {...job};
  }
  if(url==='/api/experiments/catalog') return {sources};
  if(url==='/api/experiments/runs' && !options.method) return {batches:[]};
  if(url==='/api/experiments/runs' && options.method==='POST') {
    if(failPost) { failPost=false; throw new Error('simulated lost response'); }
    if(JSON.parse(options.body).source_ids) {
      const payload=JSON.parse(options.body);
      const selected=sources.find(s=>s.id===payload.source_ids[0]);
      frozenRevision=payload.revision || null;
      return {...batch,id:'selected-run',sources:[selected],runs:[{source:selected.id,state:'completed',summary:summary(5)}]};
    }
    return batch;
  }
  if(url.endsWith('/workspace')) {
    const id=url.split('/').at(-2);
    if(pendingWorkspace?.id===id) return pendingWorkspace.promise;
    return workspace(id);
  }
  if(url.endsWith('/workspace/jobs')) {
    const id=url.split('/').at(-3);
    if(options.method==='POST') {
      const job={id:'coding-one',source_id:id,state:'queued',attempt:1};
      codingJobs.push(job); return {...job};
    }
    return {jobs:codingJobs.filter(job=>job.source_id===id).map(job=>({...job})),
      account:{model:'gpt-6.2-sol',state:'configured',masked_key:'••••1234',balance:{state:'unavailable'}}};
  }
  if(url.startsWith('/api/experiments/sources/')) {
    const id=url.split('/').at(-1);
    if(deferred?.id===id) return deferred.promise;
    return sources.find(s=>s.id===id);
  }
  if(url.endsWith('/cancel')) return {...batch,state:'cancelled',cancel:1};
  if(url.includes('/chart?')) {
    const symbol = new URL(url, 'http://localhost').searchParams.get('symbol');
    return new Promise((resolve, reject) => chartResponses.set(symbol, {resolve, reject}));
  }
  if(url.includes('/records?kind=trades')) return {rows:[{symbol:'UNH',action:'BUY',cursor:101},{symbol:'NVDA',action:'SELL',cursor:102}],total:2,next:null};
  if(url.includes('/records?')) {
    if(url.includes('kind=positions')) return {rows: positionRows, next:null, total:positionRows.length};
    return {rows:[{cursor:1,symbol:'SPY',date:'2020-06-01',variant:'ema-10-50',status:'observed',evidence:{}}],next:null,total:1};
  }
  if(url.includes('/cash-portfolios?')) return {variants:{book:{ending_equity:86500,net_pnl:-13500,return_pct:-13.5}}};
  if(url.endsWith('/comparison')) {
    const source_id=url.split('/').at(-2);
    const run = (run_id, revision_id) => ({run_id,revision_id,state:'completed',assumptions:[],limitations:[]});
    return {source_id,state:'ready',can_start:true,selected_baseline_id:'seed-url-new',selected_baseline_name:'Saved proxy',
      candidate:run('selected-run','draft-url-new'),baseline:run('baseline-run','seed-url-new'),
      samples:[{name:'training',currency:'USD',candidate_coverage:{evaluated_symbols:1},baseline_coverage:{evaluated_symbols:1},partial:true,
        variants:[{name:'sma-pair',candidate:{net_pnl:5,account_model:'independent-fixed-notional'},
          baseline:{net_pnl:2,account_model:'independent-fixed-notional'},delta:{net_pnl:3}}]}]};
  }
  const id=url.split('/folders/')[1];
  if(id) return {source:{...sources.find(s=>s.id===id),revision:frozenRevision},run:batch.runs.find(s=>s.source===id)};
  return batch;
}
const context = {
  Date, Intl,
  document:{getElementById:get,createElement:tag=>new Element(tag),createDocumentFragment:()=>new Element('fragment'),querySelectorAll:()=>tabs},
  window:{location:{href:'http://localhost/experiments',search:''},history:{replaceState(){}},addEventListener(){},devicePixelRatio:1},
  localStorage:{getItem(){return null;},setItem(){}},
  URL,URLSearchParams,crypto:{randomUUID:()=> 'browser-request-key-'+(++keyCounter)},api,
  setInterval(fn){poll=fn; return 1;},clearInterval(){},console,
};
const flush = async()=>{for(let i=0;i<8;i++) await new Promise(resolve=>setImmediate(resolve));};
const descendants = el => [el,...el.children.flatMap(descendants)];
const folder = id => descendants(get('exp-folders')).find(el=>el.tag==='button' && descendants(el).some(c=>c.textContent===id));
const folderIds = () => descendants(get('exp-folders')).filter(el=>el.tag==='button').map(el=>descendants(el).find(c=>c.tag==='small').textContent);
vm.runInNewContext(fs.readFileSync(__dirname+'/static/experiments.js','utf8'),context);

(async()=>{
  await flush();
  assert.match(get('exp-catalog-count').textContent,/3 folders · 2 runnable · 1 blocked/);
  assert.deepEqual(folderIds(),['406-ema','442-repaint','167-stochastic']);
  get('exp-filter').value='source-rules'; get('exp-filter').events.change();
  assert.deepEqual(folderIds(),['406-ema']);
  get('exp-filter').value='all'; get('exp-filter').events.change();
  assert.equal(get('exp-title').textContent,'Source 406');
  assert.equal(get('exp-source-video').hidden,false);
  assert.equal(get('exp-source-video').src,'/api/experiments/sources/406-ema/video');
  assert.equal(get('exp-watch').hidden,false);
  assert.equal(get('exp-video-empty').hidden,true);
  assert.ok(descendants(get('exp-writeup')).some(el => el.textContent === 'source text'));
  await folder('442-repaint').events.click(); await flush();
  assert.equal(get('exp-source-video').hidden,true);
  assert.equal(get('exp-source-video').dataset.source,'');
  assert.equal(get('exp-watch').hidden,true);
  assert.equal(get('exp-video-empty').hidden,false);
  get('exp-doc-find').value = 'source';
  await get('exp-doc-find').events.input();
  assert.ok(descendants(get('exp-writeup')).some(el => el.tag === 'mark' && el.textContent === 'source'));
  assert.match(get('exp-doc-count').textContent,/1 match/);
  await get('exp-doc-plan').events.click();
  assert.equal(get('exp-writeup').hidden,true);
  assert.equal(get('exp-plan').hidden,false);
  assert.match(get('exp-doc-count').textContent,/No matches/);
  get('exp-doc-find').value = '';
  await get('exp-doc-find').events.input();
  assert.equal(get('exp-doc-count').textContent,'');
  await get('exp-doc-writeup').events.click();
  assert.equal(get('exp-writeup').hidden,false);
  assert.equal(get('exp-blocker').textContent,'Repainting formula missing');
  assert.equal(get('exp-folder-state').textContent,'blocked');
  await folder('167-stochastic').events.click(); await flush();
  assert.equal(get('exp-title').textContent,'<img src=x onerror=alert(1)>');
  assert.ok(!descendants(get('exp-selected')).some(el=>el.tag==='img'));

  // A late source response must not replace a newer selection.
  let resolve;
  deferred={id:'442-repaint',promise:new Promise(r=>resolve=r)};
  const late=folder('442-repaint').events.click();
  await folder('406-ema').events.click(); await flush();
  resolve(sources[1]); await late; await flush(); deferred=null;
  assert.equal(get('exp-title').textContent,'Source 406');

  pendingWorkspace={id:'406-ema',promise:new Promise(r=>resolve=r)};
  const lateWorkspace=tabs.find(t=>t.dataset.expTab==='adjustments').events.click();
  await folder('167-stochastic').events.click(); await flush();
  resolve(workspace('406-ema')); await lateWorkspace; await flush(); pendingWorkspace=null;
  assert.equal(get('exp-workspace-notes').textContent,'Draft for 167-stochastic');
  assert.ok(descendants(get('exp-workspace-conversation')).some(el=>el.textContent==='<script>strategy</script>'));
  assert.ok(!descendants(get('exp-workspace-conversation')).some(el=>el.tag==='script'));
  assert.equal(get('exp-workspace-status').textContent,'');
  assert.equal(get('exp-workspace-save').disabled,false);
  assert.equal(get('exp-coding-prompt').disabled,false);
  assert.equal(get('exp-coding-generate').disabled,false);
  const beforeSave=calls.length;
  await get('exp-workspace-save').events.click();
  assert.equal(calls.length,beforeSave);
  assert.match(get('exp-workspace-error').textContent,/Enter a revision name/);
  get('exp-coding-prompt').value='Change this trigger';
  await get('exp-coding-prompt').events.input();
  await get('exp-coding-generate').events.click();
  const submitted = calls.find(call=>call.url.endsWith('/workspace/jobs') && call.options.method==='POST');
  assert.deepEqual(JSON.parse(submitted.options.body),{revision_id:'draft-167-stochastic',instruction:'Change this trigger',fix:false});
  assert.equal(get('exp-coding-prompt').value,'');
  Object.assign(codingJobs[0], {state:'completed', selected:1, candidate_id:'generated-167'});
  draftIds.set('167-stochastic','generated-167');
  await poll(); await flush();
  assert.match(get('exp-workspace-revision').textContent,/generated-167/);
  assert.ok(descendants(get('exp-coding-jobs')).some(el=>el.textContent==='Redo'));
  get('exp-run-scope').value='all'; get('exp-run-scope').events.change();
  await folder('406-ema').events.click();
  assert.equal(get('exp-workspace-notes').textContent,'Draft for 406-ema');
  await tabs.find(t=>t.dataset.expTab==='positions').events.click();

  get('exp-start').value='2022-01-01';
  const before=calls.length;
  await get('exp-form').events.submit({preventDefault(){}});
  assert.equal(calls.length,before); assert.match(get('exp-error').textContent,/Start date/);
  get('exp-start').value='2020-01-01'; get('exp-symbols').value='SPY, AAPL';
  failPost=true;
  await get('exp-form').events.submit({preventDefault(){}}); await flush();
  await get('exp-form').events.submit({preventDefault(){}}); await flush();
  const posts=calls.filter(call=>call.url==='/api/experiments/runs' && call.options.method==='POST');
  assert.equal(posts.length,2);
  assert.equal(JSON.parse(posts[0].options.body).idempotency_key,JSON.parse(posts[1].options.body).idempotency_key);
  assert.equal(keyCounter,1);
  const posted=JSON.parse(posts[0].options.body);
  assert.deepEqual(posted.symbols,['SPY','AAPL']); assert.equal(posted.market,'us');
  assert.equal(posted.start_date,'2020-01-01'); assert.equal(posted.end_date,'2021-01-01');
  assert.equal(posted.slippage_pct,.0005); assert.equal(posted.txn_cost_pct,null);
  assert.ok(!('experiment_id' in posted) && !('source_ids' in posted));
  await tabs.find(t=>t.dataset.expTab==='trades').events.click(); await flush();
  const sideIndex=get('exp-table').parts.thead.firstChild.children.findIndex(cell=>cell.textContent==='Entry → Exit');
  const tradeRows=get('exp-table').parts.tbody.firstChild.children;
  assert.deepEqual(tradeRows.map(row=>row.children[sideIndex].textContent),['BUY → SELL','SELL → BUY']);
  const tradeButtons=descendants(get('exp-table').parts.tbody).filter(el=>el.tag==='button');
  const mounted = [];
  const customMounted = [];
  context.window.TVChart = {create(options){
    assert.deepEqual({...options.defaults},{vwap:false,rsi:false,dii:false});
    return {mount(el, data){mounted.push(data.symbol);},
      mountCustom(_host, spec, record) { customMounted.push({spec, record}); }, unmount(){}};
  }};
  for (const lateFailure of [false, true]) {
    const firstChart=tradeButtons.find(el=>el.textContent==='UNH').events.click();
    get('exp-chart-close').events.click();
    const currentChart=tradeButtons.find(el=>el.textContent==='NVDA').events.click();
    chartResponses.get('NVDA').resolve({symbol:'NVDA',study_label:'Selected NVDA trade',event_evidence:{resistance:26.11000061}}); await currentChart;
    if (lateFailure) chartResponses.get('UNH').reject(new Error('Stale error'));
    else chartResponses.get('UNH').resolve({symbol:'UNH'});
    await firstChart;
    assert.match(get('exp-chart-title').textContent,/NVDA/);
    assert.match(get('exp-chart-status').textContent, /^Selected NVDA trade/);
    assert.equal(get('exp-chart-evidence').hidden,false);
    assert.deepEqual(get('exp-chart-evidence').parts.dl.children.map(c=>c.textContent),['resistance','26.11']);
    get('exp-chart-close').events.click();
  }
  assert.deepEqual(mounted,['NVDA','NVDA']);

  // Folder runs sort by descending Net P&L; unrun folders follow in catalog order.
  assert.deepEqual(folderIds(),['167-stochastic','406-ema','442-repaint']);
  assert.ok(descendants(folder('406-ema')).some(el=>el.textContent==='Net P&L 10 USD · best of 2: book'));
  assert.ok(descendants(folder('167-stochastic')).some(el=>el.textContent==='Net P&L 40 USD · best of 2: book'));
  assert.ok(!descendants(folder('442-repaint')).some(el=>String(el.textContent).startsWith('Net P&L')));
  assert.ok(descendants(folder('406-ema')).some(el=>el.textContent==='2 variants'));
  Object.assign(batch.runs[0].summary.variants.book, {account_model:'independent-fixed-notional',peak_committed_basis:80});
  batch.state='processing';
  batch.runs[0].summary.variants.duplicate = {...batch.runs[0].summary.variants.book};
  await poll(); await flush();
  assert.deepEqual(folderIds(),['167-stochastic','406-ema','442-repaint']);
  assert.ok(descendants(folder('406-ema')).some(el=>el.textContent==='3 variants'));
  assert.ok(descendants(folder('406-ema')).some(el=>String(el.textContent).includes('12.5% of 80 peak concurrent entry cost')));
  // Win rate uses closed-trade wins over closed-trade count, never an average of
  // variant percentages. The sidebar reports the named best variant; the stat
  // grid pools every closed trade in the folder.
  Object.assign(batch.runs[0].summary.variants.book, {trade_count:4, wins:3, win_rate:0.75});
  Object.assign(batch.runs[0].summary.variants.other, {trade_count:6, wins:1, win_rate:1/6});
  Object.assign(batch.runs[0].summary.variants.duplicate, {trade_count:2, wins:2, win_rate:1});
  batch.runs[0].summary.trade_count = 12;  // same invariant as saved runs: folder count = summed variants
  await poll(); await flush();
  assert.ok(descendants(folder('406-ema')).some(el=>String(el.textContent)===
    'Net P&L 10 USD · 12.5% of 80 peak concurrent entry cost · 50% win rate on 12 closed · best of 3: book'));
  const statValue = title => descendants(get('exp-stats')).find(el=>el.tag==='div'&&el.children[0]?.textContent===title)?.children[1]?.textContent;
  assert.equal(statValue('Win rate'),'50%');
  assert.equal(statValue('Closed trades'),'12');
  // A folder with no closed trades reports no win rate rather than 0%.
  Object.assign(batch.runs[0].summary.variants.book, {trade_count:0, wins:0, win_rate:null});
  Object.assign(batch.runs[0].summary.variants.other, {trade_count:0, wins:0, win_rate:null});
  Object.assign(batch.runs[0].summary.variants.duplicate, {trade_count:0, wins:0, win_rate:null});
  await poll(); await flush();
  assert.equal(statValue('Win rate'),'—');
  assert.ok(!descendants(folder('406-ema')).some(el=>String(el.textContent).includes('win rate on')));
  // A closed count we cannot classify suppresses the rate instead of silently
  // shrinking the denominator below the visible Closed trades figure.
  Object.assign(batch.runs[0].summary.variants.book, {trade_count:4, wins:undefined, win_rate:undefined});
  Object.assign(batch.runs[0].summary.variants.other, {trade_count:6, wins:1, win_rate:1/6});
  await poll(); await flush();
  assert.equal(statValue('Win rate'),'—');
  assert.ok(!descendants(folder('406-ema')).some(el=>String(el.textContent).includes('win rate on')));
  await tabs.find(t=>t.dataset.expTab==='performance').events.click(); await flush();
  assert.ok(calls.some(call=>call.url.endsWith('/406-ema/cash-portfolios?holdout=false')));
  assert.equal(get('exp-cash-portfolios').hidden,false);
  assert.ok(descendants(get('exp-cash-results')).some(el=>el.textContent==='-13.5%'));
  // Saved summaries may have counts without a derived rate. Each book owns its curve.
  const sample = batch.runs[0].summary;
  Object.assign(sample.variants.book, {wins: 1, trade_count: 4, win_rate: undefined,
    uncertainty: {mean_daily_pnl_95: [-1, 3], unused_tail: 2}});
  sample.variants.other.account_model = 'finite-cash';
  sample.equity = {book:[{date:'2020-06-01',pnl:-2,equity:null}], other:[{date:'2020-06-01',pnl:1,equity:101}]};
  const labels = [];
  const ctx = get('exp-equity').getContext();
  ctx.fillText = text => labels.push(text);
  get('exp-equity').getContext = () => ctx;
  await poll(); await flush();
  const bookMetrics = descendants(get('exp-metrics').children[0]);
  assert.ok(bookMetrics.some(el => el.textContent === '25%'));
  assert.ok(bookMetrics.some(el => el.textContent === '-1 to 3 (last 2 sessions excluded)'));
  for (const label of ['book · cumulative P&L', 'other · NAV', '101', '-2']) assert.ok(labels.includes(label), label);
  batch.state='completed-with-blockers';
  await tabs.find(t=>t.dataset.expTab==='signals').events.click(); await flush();
  assert.match(get('exp-table-note').textContent,/1 of 1 rows/);
  assert.ok(calls.some(c=>c.url.includes('/folders/406-ema/records?kind=signals')));
  await folder('167-stochastic').events.click(); await flush();
  assert.match(get('exp-table-note').textContent,/predates trade simulation/);
  assert.equal(get('exp-export').hidden,false);
  const beforeFrozen=calls.length;
  await tabs.find(t=>t.dataset.expTab==='adjustments').events.click(); await flush();
  assert.ok(calls.length>beforeFrozen);
  assert.equal(get('exp-workspace-frozen').hidden,false);
  assert.match(get('exp-workspace-frozen-pins').textContent,/Source adapter.*Writeup.*Plan/);
  assert.equal(get('exp-workspace-notes').textContent,'Draft for 167-stochastic');
  assert.equal(get('exp-coding-prompt').disabled,false);
  // 2026-11-18 02:30 UTC is 21:30 in New York on 2026-11-17, after the cash close.
  context.window.__experimentClock = () => new Date('2026-11-18T02:30:00Z');
  Object.assign(batch.request, {market:'us', end_date:'2026-11-18', slippage_pct:0.0005, txn_cost_pct:null});
  positionRows.splice(0, positionRows.length,
    {cursor:1, symbol:'AA', action:'BUY', qty:10, current:100, unrealized_pnl:5,
     valuation:'stale; security status unresolved', mark_date:'2026-11-17', liquidation_pnl_estimate:null},
    {cursor:2, symbol:'OLD', action:'BUY', qty:1, current:10, unrealized_pnl:0,
     valuation:'stale; security status unresolved', mark_date:'2026-11-16', liquidation_pnl_estimate:null});
  await tabs.find(t=>t.dataset.expTab==='positions').events.click(); await flush();
  const cells = descendants(get('exp-table').parts.tbody).filter(el => el.tag==='td').map(el => el.textContent);
  assert.ok(cells.includes('last traded close'));
  assert.ok(cells.includes('stale; security status unresolved'));
  assert.ok(cells.some(text => text.startsWith('3.5')));
  get('exp-history').value=''; await get('exp-history').events.change(); await flush();
  assert.deepEqual(folderIds(),['406-ema','442-repaint','167-stochastic']);
  assert.equal(get('exp-progress').value,0);
  assert.equal(get('exp-frozen').hidden,true);
  assert.equal(get('exp-run-id').textContent,'');
  assert.equal(get('exp-export').hidden,true);
  // One URL schedules generation, retains errors/retry, then exposes a selected-source run.
  const runsBefore=calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST').length;
  get('exp-import-url').value='https://youtube.com/watch?v=example';
  await get('exp-import-form').events.submit({preventDefault(){}}); await flush();
  assert.equal(get('exp-import-submit').disabled,false);
  assert.match(get('exp-import-status').textContent,/queued/);
  assert.deepEqual(JSON.parse(calls.find(c=>c.url==='/api/experiments/imports' && c.options.method==='POST').options.body),{url:'https://youtube.com/watch?v=example'});
  assert.equal(calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST').length,runsBefore);
  Object.assign(importJobs[0],{state:'blocked',stage:'failed',error:'Source not accessible'});
  await poll(); await flush();
  assert.equal(get('exp-import-message').textContent,'Source not accessible');
  const retry=descendants(get('exp-import-list')).find(el=>el.tag==='button' && el.textContent==='Retry');
  assert.ok(retry); await retry.events.click(); await flush();
  assert.ok(calls.some(c=>c.url.endsWith('/imports/url-new/retry')));
  sources.push(source('url-new',0,{title:'<svg onload=alert(1)>',rule_spec:{version:1},
    video_url:'/api/experiments/sources/url-new/video'}));
  Object.assign(importJobs[0],{state:'completed',stage:'completed',error:null,source_id:'url-new',
    files:['writeup.md','33ai-integration.md','video.mp4'],message:'Generated'});
  await poll(); await flush();
  assert.equal(get('exp-import-open').hidden,false);
  assert.equal(get('exp-import-video').hidden,false);
  assert.equal(get('exp-import-files').children[0].href,'/api/experiments/imports/url-new/files/writeup.md');
  await get('exp-import-open').events.click(); await flush();
  assert.equal(get('exp-title').textContent,'<svg onload=alert(1)>');
  assert.equal(get('exp-source-video').hidden,false);
  assert.equal(get('exp-source-video').src,'/api/experiments/sources/url-new/video');
  assert.equal(get('exp-run-scope').value,'selected');
  assert.equal(get('exp-run').textContent,'Start selected experiment');
  assert.ok(!descendants(get('exp-selected')).some(el=>el.tag==='svg'));
  await get('exp-form').events.submit({preventDefault(){}}); await flush();
  const selectedPost=calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST').at(-1);
  assert.deepEqual(JSON.parse(selectedPost.options.body).source_ids,['url-new']);
  assert.deepEqual(folderIds(),['url-new']);
  await tabs.find(t=>t.dataset.expTab==='adjustments').events.click(); await flush();
  assert.equal(get('exp-coding-prompt').disabled,false);
  assert.equal(get('exp-workspace-backtest').disabled,false);
  get('exp-run-scope').value='all'; get('exp-run-scope').events.change();
  await get('exp-workspace-backtest').events.click(); await flush();
  const backtest = calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST').at(-1);
  assert.deepEqual(JSON.parse(backtest.options.body).revision,{source_id:'url-new',revision_id:'draft-url-new',bundle_hash:'frozen-hash'});
  assert.deepEqual(JSON.parse(backtest.options.body).source_ids,['url-new']);
  assert.ok(descendants(get('exp-comparison-results')).some(el=>el.textContent==='Partial symbol coverage'));
  assert.ok(descendants(get('exp-comparison-results')).some(el=>el.textContent==='sma-pair'));
  assert.ok(descendants(get('exp-comparison-links')).some(el=>el.href==='/experiments?batch=baseline-run&folder=url-new'));
  await get('exp-comparison-start').events.click();
  assert.equal(JSON.parse(calls.find(c=>c.url.endsWith('/comparison') && c.options.method==='POST').options.body).baseline_id,'seed-url-new');
  const submitCount = () => calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST');
  const savedNative = {label:'custom code', kind:'trades', scope:'Frozen native fixture',
    code_sha256:'pinned', requirements:['1h']};
  sources[0].native = savedNative;
  batch.runs[0].summary.chart_symbols = ['SPY'];
  get('exp-run-scope').value='all'; get('exp-run-scope').events.change();
  await get('exp-form').events.submit({preventDefault(){}});
  await folder('406-ema').events.click();
  assert.ok(descendants(folder('406-ema')).some(el=>el.textContent==='custom code'));
  assert.equal(get('exp-implementation').textContent,'custom code');
  assert.match(get('exp-scope').textContent,/Trade entries and exits follow this folder’s strategy code/);
  assert.equal(get('exp-native-chart').hidden,false);
  const openSaved = get('exp-chart-open').events.click(); await flush();
  assert.match(calls.at(-1).url, /chart\?symbol=SPY&sample=training$/);
  const spec = {implementation:'custom code', timeframes:['1h'], sample:'training', panels:[{id:'alignment'}]};
  chartResponses.get('SPY').resolve({custom_chart:spec, record:{}, coverage:{}});
  await openSaved;
  assert.deepEqual(customMounted, [{spec, record:{}}]);
  assert.match(get('exp-chart-title').textContent,/SPY · 1h · training · custom code/);
  get('exp-chart-dialog').close();
  delete sources[0].native;
  get('exp-run-scope').value='custom'; get('exp-run-scope').events.change();
  assert.equal(get('exp-run').disabled,true);
  assert.equal(get('exp-run').textContent,'Custom code unavailable');
  const custom = ['048','056','110','145','353','406'].map(id=>source(id+'-custom',Number(id),{native:{label:'custom code'}}));
  sources.push(...custom);
  get('exp-search').value='nonmatching folder'; get('exp-search').events.input();
  get('exp-run-scope').value='all'; get('exp-run-scope').events.change();
  assert.equal(get('exp-run').textContent,'Start all folders');
  let previous=submitCount().length;
  await get('exp-form').events.submit({preventDefault(){}});
  assert.equal(submitCount().length,previous+1);
  assert.ok(!('source_ids' in JSON.parse(submitCount().at(-1).options.body)));
  get('exp-run-scope').value='custom'; get('exp-run-scope').events.change();
  assert.equal(get('exp-run').textContent,'Start custom code');
  previous=submitCount().length;
  await get('exp-form').events.submit({preventDefault(){}});
  assert.equal(submitCount().length,previous+1);
  assert.deepEqual(JSON.parse(submitCount().at(-1).options.body).source_ids,custom.map(item=>item.id));
  sources.push(source('040-adapter',40,{source_strategy_implemented:true}));
  custom.forEach(item => { item.native.markets = item.number === 406 ? ['us','ph'] : ['us']; });
  get('exp-history').value=''; await get('exp-history').events.change();
  get('exp-search').value=''; get('exp-search').events.input();
  get('exp-filter').value='source-rules'; get('exp-filter').events.change();
  assert.deepEqual(folderIds(),custom.map(item=>item.id));
  get('exp-market').value='ph'; get('exp-market').events.change();
  assert.deepEqual(folderIds(),['406-custom']);
  get('exp-filter').value='blocked'; get('exp-filter').events.change();
  assert.ok(custom.filter(item => item.number !== 406).every(item => folderIds().includes(item.id)));
  console.log('Experiments client: archive, URL generation/retry, selected replay, workspace and stale-response checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
