// Exercise the actual client against a small fake DOM/API, including stale reads.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor(tag = 'div') {
    this.tag = tag; this.children = []; this.events = {}; this.dataset = {};
    this.attributes = {}; this.value = ''; this.hidden = false; this.disabled = false;
    if (tag === 'iframe') this.contentWindow = {};
    this.textContent = ''; this.style = {}; this.classList = {toggle() {}};
  }
  addEventListener(name, callback) { this.events[name] = callback; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  focus() { this.focused = true; }
  select() { this.selected = true; }
  scrollIntoView(options) { this.scrollOptions = options; }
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
let deferred, poll, failPost = false, keyCounter = 0, frozenRevision = null;
const positionRows = [];
const chartResponses = new Map();
const writeupVersions = new Map();
const workspaceDocuments = new Map();
async function api(url, options={}) {
  calls.push({url,options});
  if(url==='/api/experiments/imports' && !options.method) return {imports:importJobs.map(j=>({...j})),capabilities:{ready:true,message:'Ready'}};
  if(url==='/api/experiments/imports' && options.method==='POST') {
    const body=JSON.parse(options.body);
    if(String(body.urls || '').includes('bad')) {
      const error=new Error('Some links could not be used');
      error.errors=[{slot:2, value:'bad', reason:'Enter a video or TradingView link'}];
      throw error;
    }
    if(body.batches) {
      const created=body.batches.split(/\n\s*\n/).map((group,index)=>({id:`url-batch-${index+1}`,url:group.trim(),
        state:'queued',stage:'queued',message:'Waiting',files:[]}));
      importJobs.push(...created);
      created.forEach(job=>sources.push(source(job.id,0,{import_state:'queued',import_stage:'queued',
        pending:true,availability:'blocked',blocker:'Waiting'})));
      return {jobs:created.map(job=>({...job})),reused:[]};
    }
    if(body.reuse && importJobs.length) return {...importJobs[0],
      reused:[{identity:'youtube:one',import_id:importJobs[0].id,member_id:'s01',state:'published'}],reused_only:true};
    if(!importJobs.length) { importJobs.push({id:'url-new',url:body.url ?? body.urls,state:'queued',stage:'queued',message:'Waiting',files:[]}); }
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
  if(url.endsWith('/harness/revision')) {
    const id = url.split('/').at(-3);
    return {source_id: id, revision_id: 'draft-' + id, bundle_hash: 'frozen-hash'};
  }
  if(url.endsWith('/harness/documents')) return workspaceDocuments.get(url.split('/').at(-3)) || {};
  if(url.includes('/writeup/')) {
    const id=url.split('/')[4];
    const status = sources.find(source => source.id === id)?.import_state;
    if (status && status !== 'completed') throw new Error('Unknown experiment folder');
    const versions=writeupVersions.get(id) || [{version:1,content:'source text',sha256:'original',chars:11,lines:1}];
    if(url.includes('/diff?')) return {diff:'--- a/writeup.md\n+++ b/writeup.md\n@@ -1 +1 @@\n-source text\n+Revised\n\\ No newline at end of file\n'};
    const target=Number(url.split('/')[7]);
    if(options.method==='POST') {
      const body=JSON.parse(options.body);
      const item={...body,version:versions.length+1,sha256:'edited',saved_at:'2026-12-03T00:00:00Z',
        content:body.content || versions.find(v=>v.version===target).content};
      item.chars=item.content.length; item.lines=1;
      versions.unshift(item);
      writeupVersions.set(id, versions);
      return item;
    }
    if(target) return versions.find(v=>v.version===target);
    return {current_version:versions[0].version,versions};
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
  if(url.includes('/records?kind=holdout-trades')) return {rows:[{symbol:'NVDA',cursor:201},{symbol:'NVDA',cursor:202}],total:2,next:null};
  if(url.includes('/records?')) {
    if(url.includes('kind=positions')) return {rows: positionRows, next:null, total:positionRows.length};
    return {rows:[{cursor:1,symbol:'SPY',date:'2020-06-01',variant:'ema-10-50',status:'observed',evidence:{}}],next:null,total:1};
  }
  if(url.includes('/048-the-xau-cartel-1E25NS4grY/cash-portfolios?')) return {variants:batch.runs.at(-1).summary.variants};
  if(url.includes('/cash-portfolios?')) return {variants:{book:{ending_equity:86500,net_pnl:-13500,return_pct:-13.5}}};
  const id=url.split('/folders/')[1];
  if(id) return {source:{...sources.find(s=>s.id===id),revision:frozenRevision},run:batch.runs.find(s=>s.source===id)};
  return batch;
}
const windowEvents = {};
const sessionStore = new Map([['exp-video:406-ema|s01', '7']]);
const context = {
  Date, Intl,
  document:{getElementById:get,createElement:tag=>new Element(tag),createDocumentFragment:()=>new Element('fragment'),querySelectorAll:()=>tabs},
  window:{location:{href:'http://localhost/experiments',origin:'http://localhost',search:''},history:{replaceState(){}},addEventListener(name, callback){windowEvents[name] = callback;},requestAnimationFrame(callback){callback()},devicePixelRatio:1},
  localStorage:{getItem(){return null;},setItem(){}},
  URL,URLSearchParams,crypto:{randomUUID:()=> 'browser-request-key-'+(++keyCounter)},api,
  fetch:async()=>({ok:true,text:async()=>'line one\nline two'}),
  sessionStorage:{getItem:key=>sessionStore.get(key) ?? null,setItem:(key,value)=>sessionStore.set(key,String(value))},
  setInterval(fn){poll=fn; return 1;},clearInterval(){},setTimeout(){return 2;},clearTimeout(){},console,
};
const flush = async()=>{for(let i=0;i<8;i++) await new Promise(resolve=>setImmediate(resolve));};
const descendants = el => [el,...el.children.flatMap(descendants)];
const folder = id => descendants(get('exp-folders')).find(el=>el.tag==='button' && descendants(el).some(c=>c.textContent===id));
const harnessFrame = () => get('exp-harness-host').firstChild;
const reportHarness = (frame, source, status = 'ready', error) => windowEvents.message({
  origin: 'http://localhost', source: frame.contentWindow, data: {type: 'experiment-harness', source, status, error},
});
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
  workspaceDocuments.set('442-repaint', {writeup:{content:'Workspace writeup',sha256:'draft-writeup'},
    plan:{content:'Workspace plan',sha256:'draft-plan'}});
  const sourceTab = tabs.find(tab => tab.dataset.expTab === 'source');
  await sourceTab.events.click();
  assert.ok(descendants(get('exp-writeup')).some(el => el.textContent === 'Workspace writeup'));
  assert.equal(get('exp-writeup-tools').hidden, true);
  await get('exp-doc-plan').events.click();
  assert.ok(descendants(get('exp-plan')).some(el => el.textContent === 'Workspace plan'));
  assert.match(get('exp-provenance').textContent, /Plan draft-plan/);
  await get('exp-workspace-documents-toggle').events.click();
  assert.ok(descendants(get('exp-plan')).some(el => el.textContent === 'plan text'));
  await get('exp-doc-writeup').events.click();
  get('exp-writeup-edit').events.click();
  assert.equal(get('exp-writeup-markdown').value, 'source text');
  assert.equal(get('exp-writeup').hidden, true);
  get('exp-writeup-cancel').events.click();
  assert.equal(get('exp-writeup').hidden, false);
  get('exp-writeup-edit').events.click();
  get('exp-writeup-author').value = 'Ada';
  get('exp-writeup-markdown').value = 'Revised';
  await get('exp-writeup-form').events.submit({preventDefault(){}});
  assert.match(get('exp-writeup-status').textContent, /Version 2 · Ada.*Current/);
  assert.ok(descendants(get('exp-writeup')).some(el => el.textContent === 'Revised'));
  await get('exp-writeup-history-toggle').events.click();
  const original = descendants(get('exp-writeup-versions')).find(el => el.tag==='button' && el.textContent==='Version 1');
  await original.events.click();
  assert.match(get('exp-writeup-status').textContent, /Version 1.*Read-only/);
  assert.equal(get('exp-writeup-from').value, '1');
  assert.equal(get('exp-writeup-to').value, '2');
  await get('exp-writeup-compare').events.click();
  assert.ok(descendants(get('exp-writeup-diff')).some(el=>el.className==='removed'));
  assert.ok(descendants(get('exp-writeup-diff')).some(el=>el.className==='added'));
  get('exp-writeup-restore').events.click();
  await get('exp-writeup-form').events.submit({preventDefault(){}});
  assert.match(get('exp-writeup-status').textContent, /Version 3.*Current/);
  assert.ok(descendants(get('exp-writeup')).some(el => el.textContent === 'source text'));
  assert.equal(get('exp-blocker').textContent,'Repainting formula missing');
  assert.equal(get('exp-folder-state').textContent,'blocked');
  await folder('167-stochastic').events.click(); await flush();
  assert.equal(get('exp-title').textContent,'<img src=x onerror=alert(1)>');
  assert.ok(!descendants(get('exp-selected')).some(el=>el.tag==='img'));

  // A per-member video seek switches the shared player and keeps its own position.
  sources[0].sources = [{member_id:'s01', kind:'video', state:'published', artifact_dir:'evidence/s01',
    media:{path:'video.mp4'}, locators:{start:4}, url:'https://youtu.be/a'},
    {member_id:'s02', kind:'pine', state:'published', artifact_dir:'evidence/s02',
     metadata:{revision:2, visibility:'open', language_version:6}, url:'https://www.tradingview.com/script/x/'}];
  // A late source response must not replace a newer selection.
  let resolve;
  deferred={id:'442-repaint',promise:new Promise(r=>resolve=r)};
  const late=folder('442-repaint').events.click();
  await folder('406-ema').events.click(); await flush();
  resolve(sources[1]); await late; await flush(); deferred=null;
  assert.equal(get('exp-title').textContent,'Source 406');
  const memberPlay = descendants(get('exp-import-members')).find(el => el.tag === 'button' && el.textContent === 'Play s01');
  await memberPlay.events.click(); await flush();
  assert.equal(get('exp-source-video').src, '/api/experiments/imports/406-ema/files/evidence/s01/video.mp4');
  // A member's saved playback position takes precedence over its start locator.
  assert.equal(get('exp-source-video').currentTime, 7);
  assert.equal(sessionStore.get('exp-video:406-ema|s01'), '7');
  const pineView = descendants(get('exp-import-members')).find(el => el.tag === 'button' && el.textContent === 'View Pine lines');
  pineView.events.click(); await flush();
  assert.ok(descendants(get('exp-import-members')).some(el => el.tag === 'pre' && /1: line one/.test(el.textContent)));
  assert.ok(descendants(get('exp-import-members')).some(el => /revision 2 · visibility open · Pine v6/.test(el.textContent)));

  await tabs.find(t=>t.dataset.expTab==='adjustments').events.click();
  const firstFrame = harnessFrame();
  assert.equal(firstFrame.src, '/deepseek/#experiment=406-ema');
  assert.equal(firstFrame.hidden, true);
  await folder('167-stochastic').events.click();
  const secondFrame = harnessFrame();
  assert.equal(secondFrame.src, '/deepseek/#experiment=167-stochastic');
  reportHarness(firstFrame, '167-stochastic');
  assert.equal(secondFrame.hidden, true);
  reportHarness(secondFrame, '167-stochastic', 'error', 'Workspace unavailable');
  assert.equal(get('exp-harness-status').textContent, 'Workspace unavailable');
  assert.equal(get('exp-harness-reload').hidden, false);
  get('exp-harness-reload').events.click();
  const reloadedFrame = harnessFrame();
  assert.notEqual(reloadedFrame, secondFrame);
  reportHarness(reloadedFrame, '167-stochastic');
  assert.equal(reloadedFrame.hidden, false);
  assert.equal(get('exp-harness-backtest').disabled, false);
  await tabs.find(t=>t.dataset.expTab==='positions').events.click();
  await tabs.find(t=>t.dataset.expTab==='adjustments').events.click();
  assert.equal(harnessFrame(), reloadedFrame);
  await folder('406-ema').events.click();
  assert.equal(harnessFrame().src, firstFrame.src);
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
    else chartResponses.get('UNH').resolve({symbol:'UNH', entry_conditions:[{label:'Stale', detail:'Stale result'}]});
    await firstChart;
    assert.match(get('exp-chart-title').textContent,/NVDA/);
    assert.match(get('exp-chart-status').textContent, /^Selected NVDA trade/);
    assert.equal(get('exp-chart-evidence').hidden,false);
    assert.equal(get('exp-chart-entry').hidden,true);
    assert.deepEqual(get('exp-chart-evidence').parts.dl.children.map(c=>c.textContent),['resistance','26.11']);
    get('exp-chart-close').events.click();
  }
  assert.deepEqual(mounted,['NVDA','NVDA']);

  batch.request.holdout_start = '2020-10-01';
  get('exp-sample').value = 'holdout';
  await get('exp-sample').events.change();
  const holdoutTrades = descendants(get('exp-table').parts.tbody).filter(el => el.tag === 'button');
  const holdoutChart = holdoutTrades[1].events.click();
  assert.equal(get('exp-chart-copy-link').hidden, false);
  let tradeUrl;
  context.navigator = {clipboard:{async writeText(value) { tradeUrl = value; }}};
  await get('exp-chart-copy-link').events.click();
  assert.equal(get('exp-chart-link-status').textContent, 'Trade link copied.');
  assert.deepEqual(Object.fromEntries(new URL(tradeUrl).searchParams), {
    batch:'batch-one', folder:'406-ema', tab:'trades', sample:'holdout', symbol:'NVDA', record:'202',
  });
  context.navigator.clipboard.writeText = async () => { throw new Error('Clipboard denied'); };
  await get('exp-chart-copy-link').events.click();
  assert.equal(get('exp-chart-link').hidden, false);
  assert.equal(get('exp-chart-link').selected, true);
  assert.equal(get('exp-chart-link').value, tradeUrl);

  const savedTrade = {symbol:'NVDA', cursor:202, record_kind:'holdout-trades',
    action:'BUY', entry_date:'2020-11-02', entry_price:125, qty:10};
  chartResponses.get('NVDA').resolve({symbol:'NVDA', record:savedTrade});
  await holdoutChart;
  assert.deepEqual(JSON.parse(get('exp-chart-record').textContent), savedTrade);
  get('exp-chart-dialog').close();
  get('exp-sample').value = 'training';

  const linkedElements = new Map();
  const linked = id => {
    if (!linkedElements.has(id)) linkedElements.set(id, new Element());
    return linkedElements.get(id);
  };
  linked('exp-table').parts = {thead:new Element('thead'), tbody:new Element('tbody')};
  linked('exp-data-errors').parts = {pre:new Element('pre')};
  linked('exp-market').value = 'us';
  linked('exp-filter').value = 'all';
  const linkedWindow = {...context.window, location:new URL(tradeUrl), addEventListener(){},
    history:{replaceState(_state, _title, url) { linkedWindow.location = new URL(url); }}};
  const linkedCalls = [];
  vm.runInNewContext(fs.readFileSync(__dirname+'/static/experiments.js','utf8'), {
    ...context,
    document:{...context.document, getElementById:linked, querySelectorAll:()=>[]},
    window:linkedWindow,
    setInterval(){},
    api(url, options) {
      linkedCalls.push(url);
      if (url.endsWith('/folders/406-ema')) {
        return Promise.resolve({source:{...sources[0], revision:frozenRevision,
          video_url:null, media_available:false}, run:batch.runs.find(r=>r.source==='406-ema')});
      }
      if (url.includes('/records?kind=holdout-trades')) {
        return Promise.resolve({rows:[{symbol:'NVDA', cursor:201}], total:2, next:201});
      }
      return api(url, options);
    },
  });
  await flush();
  assert.equal(linked('exp-chart-dialog').open, true);
  assert.equal(linked('exp-sample').value, 'holdout');
  assert.equal(linked('exp-history').children.at(-1).value, 'batch-one');
  assert.ok(linkedCalls.includes('/api/experiments/runs/batch-one/folders/406-ema/chart?symbol=NVDA&record=202'));
  assert.equal(linkedCalls.filter(url => url.includes('/records?')).length, 1);
  // A frozen batch shows the committed document, not the live writeup editor.
  await linked('exp-doc-writeup').events.click(); await flush();
  assert.ok(descendants(linked('exp-writeup')).some(el => el.textContent === 'source text'));
  assert.equal(linked('exp-writeup-tools').hidden, true);
  assert.match(linked('exp-writeup-status').textContent, /Documents used for this run/);
  assert.ok(!linkedCalls.some(url => url.includes('/writeup/')));
  // Missing or tampered frozen media hides the player but keeps the documents.
  assert.equal(linked('exp-source-video').hidden, true);
  assert.equal(linked('exp-video-empty').hidden, false);
  assert.ok(descendants(linked('exp-writeup')).some(el => el.textContent === 'source text'));
  chartResponses.get('NVDA').resolve({symbol:'NVDA', record:savedTrade});
  await flush();
  assert.match(linked('exp-chart-status').textContent, /BUY 125 on 2020-11-02/);
  assert.deepEqual(JSON.parse(linked('exp-chart-record').textContent), savedTrade);
  linked('exp-chart-dialog').close();
  assert.equal(linkedWindow.location.searchParams.get('tab'), 'trades');
  assert.equal(linkedWindow.location.searchParams.has('record'), false);
  delete batch.request.holdout_start;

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
  await tabs.find(t=>t.dataset.expTab==='adjustments').events.click(); await flush();
  assert.equal(harnessFrame().src, '/deepseek/#experiment=167-stochastic');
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
  // One URL adds a folder that shows generation state, retries in place, then runs.
  const runsBefore=calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST').length;
  sources.push({id:'url-new',number:0,title:'https://youtube.com/watch?v=example',origin:'url',availability:'blocked',
    kind:'blocked',scope:'Generated source and integration plan',blocker:'Waiting',parameters:{},assumptions:[],limitations:[],
    import_state:'queued',import_stage:'queued',pending:true,retryable:false,video_url:null});
  get('exp-import-url').value='https://youtube.com/watch?v=example';
  await get('exp-import-form').events.submit({preventDefault(){}}); await flush();
  assert.equal(get('exp-import-submit').disabled,false);
  assert.deepEqual(JSON.parse(calls.find(c=>c.url==='/api/experiments/imports' && c.options.method==='POST').options.body),{urls:'https://youtube.com/watch?v=example'});
  assert.equal(calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST').length,runsBefore);
  assert.ok(descendants(folder('url-new')).some(el=>el.textContent==='queued · 0% estimated'));
  assert.equal(get('exp-import-state').hidden,false);
  assert.equal(get('exp-import-cancel').hidden,false);
  assert.equal(get('exp-delete').hidden,true);
  Object.assign(sources.at(-1),{availability:'blocked',blocker:'Source not accessible',import_state:'blocked',import_stage:'failed',
    import_message:'Source not accessible',pending:false,retryable:true});
  await folder('406-ema').events.click(); await flush();
  await folder('url-new').events.click(); await flush();
  assert.equal(get('exp-blocker').textContent,'Source not accessible');
  assert.equal(get('exp-import-cancel').hidden,true);
  assert.equal(get('exp-import-retry').hidden,false);
  assert.equal(get('exp-writeup-tools').hidden,true);
  assert.ok(descendants(get('exp-writeup')).some(el=>el.textContent==='No writeup was generated.'));
  await get('exp-import-retry').events.click(); await flush();
  assert.ok(calls.some(c=>c.url.endsWith('/imports/url-new/retry')));
  Object.assign(sources.at(-1),{availability:'ready',kind:'trades',markets:['us','ph'],blocker:null,
    rule_spec:{version:1},import_state:'completed',import_stage:'completed',pending:false,retryable:false,
    title:'<svg onload=alert(1)>',video_url:'/api/experiments/sources/url-new/video',writeup:'generated text',
    plan:'generated plan',writeup_sha256:'w',plan_sha256:'p',parameters:{},assumptions:[],limitations:[]});
  await folder('url-new').events.click(); await flush();
  assert.equal(get('exp-title').textContent,'<svg onload=alert(1)>');
  assert.equal(get('exp-source-video').hidden,false);
  assert.equal(get('exp-source-video').src,'/api/experiments/sources/url-new/video');
  assert.equal(get('exp-run-scope').value,'selected');
  assert.equal(get('exp-run').textContent,'Start selected experiment');
  assert.equal(get('exp-import-state').hidden,false);
  assert.ok(!descendants(get('exp-selected')).some(el=>el.tag==='svg'));
  await get('exp-form').events.submit({preventDefault(){}}); await flush();
  const selectedPost=calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST').at(-1);
  assert.deepEqual(JSON.parse(selectedPost.options.body).source_ids,['url-new']);
  assert.deepEqual(folderIds(),['url-new']);
  await tabs.find(t=>t.dataset.expTab==='adjustments').events.click(); await flush();
  reportHarness(harnessFrame(), 'url-new');
  assert.equal(get('exp-harness-backtest').disabled,false);
  get('exp-run-scope').value='all'; get('exp-run-scope').events.change();
  await get('exp-harness-backtest').events.click(); await flush();
  const backtest = calls.filter(c=>c.url==='/api/experiments/runs' && c.options.method==='POST').at(-1);
  assert.deepEqual(JSON.parse(backtest.options.body).revision,{source_id:'url-new',revision_id:'draft-url-new',bundle_hash:'frozen-hash'});
  assert.deepEqual(JSON.parse(backtest.options.body).source_ids,['url-new']);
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
  assert.equal(get('exp-chart-entry').hidden,true);
  assert.equal(get('exp-chart-entry-jump').hidden,true);
  assert.equal(get('exp-chart-copy-link').hidden,true);
  assert.equal(get('exp-chart-trade-data').hidden,true);
  get('exp-chart-dialog').close();

  // A saved trade lands on its own setup: other zones, and the months of
  // candles around them, are one selector away instead of painted at once.
  const organizedSpec = {implementation:'custom code', timeframes:['1h','15m'], sample:'training', panels:[
    {id:'fvg-1h', title:'1h formation', interval:'1h', zones:[{zone_id:'z-1'},{zone_id:'z-2'}],
      markers:[{zone_id:'z-1'},{zone_id:'z-2'}]},
    {id:'fvg-retests', title:'15m returns', interval:'15m', zones:[{zone_id:'z-1'}], markers:[{zone_id:'z-1'}]},
  ], candles:{'1h':[1,9,11,13,20].map(day=>({time:day*86400}))}};
  const savedTradeChart = get('exp-chart-open').events.click(); await flush();
  chartResponses.get('SPY').resolve({custom_chart:organizedSpec, record:{symbol:'SPY', entry_time:11*86400, exit_time:12*86400,
    evidence:{zone_id:'z-1', formed_at:10*86400}}, coverage:{}});
  await savedTradeChart;
  const organized = customMounted.at(-1).spec;
  assert.deepEqual(organized.panels.map(panel=>[panel.zones.length, panel.markers.length]), [[1,1],[1,1]]);
  assert.deepEqual(organized.candles['1h'].map(bar=>bar.time), [1,9,11,13].map(day=>day*86400));
  const organizerSummary = descendants(get('exp-chart-tools')).find(el=>String(el.className).includes('exp-chart-organizer-summary'));
  assert.match(organizerSummary.textContent, /2 panels · 4 annotations · this trade setup/);
  const [showSelect, panelSelect, rangeSelect] = descendants(get('exp-chart-tools')).filter(el=>el.tag==='select');
  panelSelect.value='1h'; panelSelect.events.change();
  assert.deepEqual(customMounted.at(-1).spec.panels.map(panel=>panel.id), ['fvg-1h']);
  rangeSelect.value='run'; rangeSelect.events.change();
  assert.equal(customMounted.at(-1).spec.candles['1h'].length, 5);
  showSelect.value='all'; showSelect.events.change();
  assert.deepEqual(customMounted.at(-1).spec.panels.map(panel=>panel.zones.length), [2,1]);
  get('exp-chart-dialog').close();
  await tabs.find(t=>t.dataset.expTab==='trades').events.click(); await flush();
  const tradeEntry = descendants(get('exp-table').parts.tbody).filter(el=>el.tag==='button');
  const showTrade = tradeEntry[0].events.click();
  assert.match(calls.at(-1).url, /chart\?symbol=UNH&record=101$/);
  chartResponses.get('UNH').resolve({custom_chart:spec, record:{symbol:'UNH'}, coverage:{},
    entry_conditions:[{label:'Gap formation', detail:'A bullish gap formed.'},
      {label:'Midpoint limit', detail:'The 15m candle reached the limit.'}]});
  await showTrade;
  assert.equal(get('exp-chart-entry').hidden,false);
  assert.equal(get('exp-chart-entry-jump').hidden,false);
  get('exp-chart-entry-jump').events.click();
  assert.equal(get('exp-chart-entry').focused,true);
  assert.equal(get('exp-chart-entry').scrollOptions.block,'start');
  assert.equal(get('exp-chart-entry-missing').hidden,true);
  assert.deepEqual(get('exp-chart-entry-list').children.map(row=>row.children.map(cell=>cell.textContent)), [
    ['Gap formation','A bullish gap formed.'], ['Midpoint limit','The 15m candle reached the limit.'],
  ]);
  get('exp-chart-dialog').close();
  const missingEntry = tradeEntry[1].events.click();
  assert.equal(get('exp-chart-entry').hidden,true);
  assert.equal(get('exp-chart-entry-jump').hidden,true);
  assert.deepEqual(get('exp-chart-entry-list').children, []);
  chartResponses.get('NVDA').resolve({custom_chart:spec, record:{symbol:'NVDA'}, coverage:{}, entry_conditions:[]});
  await missingEntry;
  assert.equal(get('exp-chart-entry').hidden,false);
  assert.equal(get('exp-chart-entry-missing').hidden,false);
  get('exp-chart-dialog').close();
  delete sources[0].native;
  await poll(); await flush();
  get('exp-run-scope').value='custom'; get('exp-run-scope').events.change();
  assert.equal(get('exp-run').disabled,true);
  assert.equal(get('exp-run').textContent,'Custom code unavailable');
  const custom = ['048','056','110','145','353','406'].map(id=>source(id+'-custom',Number(id),{native:{label:'custom code'}}));
  sources.push(...custom);
  await poll(); await flush();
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
  // Older 048 batches retain their raw books, but performance uses the qualified pairs only.
  const xau = source('048-the-xau-cartel-1E25NS4grY',48);
  const saved = summary(null);
  for (const interval of ['1h','4h']) for (const entry of ['','-midpoint-limit']) {
    const name = 'fvg-' + interval + entry;
    const qualified = name + '-sweep-bos';
    saved.variants[name] = {kind:'trades',net_pnl:999,trade_count:9,wins:9};
    saved.variants[qualified] = {kind:'trades',net_pnl:10,trade_count:2,wins:1,account_model:'independent-fixed-notional'};
    saved.equity[name] = saved.equity[qualified] = [{date:'2020-06-01',pnl:10}];
  }
  sources.push(xau);
  batch.runs.push({source:xau.id,state:'completed',summary:saved});
  batch.sources = (batch.sources || []).concat(xau);
  get('exp-filter').value='all';
  get('exp-history').value=batch.id; await get('exp-history').events.change(); await flush();
  await poll(); await flush();
  await folder(xau.id).events.click(); await flush();
  await tabs.find(t=>t.dataset.expTab==='performance').events.click(); await flush();
  const qualifiedNames = Object.keys(saved.variants).filter(n=>n.endsWith('-sweep-bos'));
  const visibleLabels = ['1h FVG · 15m rejection','1h FVG · 50% limit','4h FVG · 15m rejection','4h FVG · 50% limit'];
  assert.deepEqual(descendants(get('exp-metrics')).filter(e=>e.tag==='h3').map(e=>e.textContent),visibleLabels);
  assert.deepEqual(Object.keys(JSON.parse(get('exp-equity-data').textContent)),qualifiedNames);
  assert.deepEqual(descendants(get('exp-cash-results')).filter(e=>e.tag==='th' && e.textContent.includes(' FVG · ')).map(e=>e.textContent),visibleLabels);
  assert.equal(statValue('Closed trades'),'8');
  assert.equal(statValue('Win rate'),'50%');
  assert.ok(descendants(folder(xau.id)).some(e=>String(e.textContent).includes('best of 4: 1h FVG · 15m rejection')));
  assert.equal(Object.keys(saved.variants).length,8);

  const activeImport = {id:'url-active',number:0,title:'https://youtu.be/active',origin:'url',availability:'blocked',
    kind:'blocked',scope:'Generated source and integration plan',blocker:'Drafting the writeup',parameters:{},
    assumptions:[],limitations:[],import_state:'generating',import_stage:'video-analyzer',
    import_message:'Drafting the writeup',pending:true,retryable:false,video_url:null};
  sources.push(activeImport);
  const reloadedElements = new Map();
  const reloaded = id => {
    if (!reloadedElements.has(id)) reloadedElements.set(id,new Element());
    return reloadedElements.get(id);
  };
  Object.entries({'exp-market':'us','exp-start':'2020-01-01','exp-end':'2021-01-01','exp-capital':'100000',
    'exp-notional':'10000','exp-slippage':'0.05','exp-cost':'','exp-symbols':'','exp-end-policy':'keep-open',
    'exp-filter':'all','exp-run-scope':'all'}).forEach(([k,v])=>reloaded(k).value=v);
  let reloadPoll, catalogCalls=0;
  vm.runInNewContext(fs.readFileSync(__dirname+'/static/experiments.js','utf8'),{
    ...context,
    document:{...context.document,getElementById:reloaded,querySelectorAll:()=>[]},
    window:{...context.window, location:{href:'http://localhost/experiments',origin:'http://localhost',
      search:'?folder=url-active'},history:{replaceState(){}}},
    localStorage:{getItem:()=> batch.id,setItem(){}},
    setInterval(fn){reloadPoll=fn; return 2;},
    api(url,options) {
      catalogCalls += url === '/api/experiments/catalog' ? 1 : 0;
      if (url === '/api/experiments/runs' && !options?.method) return Promise.resolve({batches:[batch]});
      return api(url,options);
    },
  });
  await flush();
  assert.equal(reloaded('exp-title').textContent,'https://youtu.be/active');
  assert.equal(reloaded('exp-import-state').hidden,false);
  assert.match(reloaded('exp-import-detail-status').textContent,/generating · video analyzer · 40% estimated/i);
  assert.equal(reloaded('exp-import-cancel').hidden,false);
  assert.equal(reloaded('exp-delete').hidden,true);
  assert.equal(reloaded('exp-source-text').hidden,false);
  assert.equal(reloaded('exp-writeup-tools').hidden,true);
  assert.equal(reloaded('exp-writeup-error').hidden,true);
  assert.ok(descendants(reloaded('exp-writeup')).some(el => /writeup will appear here/.test(el.textContent)));
  await reloaded('exp-doc-plan').events.click();
  assert.ok(descendants(reloaded('exp-plan')).some(el => /integration plan will appear here/.test(el.textContent)));
  await reloaded('exp-doc-writeup').events.click();
  assert.ok(!calls.some(c=>c.url.startsWith('/api/experiments/sources/url-active/')));
  assert.ok(descendants(reloaded('exp-folders')).some(el=>el.textContent==='generating · video analyzer · 40% estimated'));
  Object.assign(activeImport,{import_state:'preparing',import_stage:'additional-frames'});
  await reloadPoll(); await flush();
  assert.match(reloaded('exp-import-detail-status').textContent,/additional frames · 80% estimated/);
  Object.assign(activeImport,{import_state:'completed',import_stage:'completed',availability:'ready',kind:'trades',
    markets:['us','ph'],blocker:null,import_message:'Generated',pending:false,retryable:false,
    writeup:'Published video writeup',plan:'Published integration plan'});
  writeupVersions.set('url-active',[{version:1,content:activeImport.writeup,sha256:'published',chars:23,lines:1}]);
  await reloadPoll(); await flush();
  assert.match(reloaded('exp-import-detail-status').textContent,/completed · 100%$/);
  assert.equal(reloaded('exp-import-cancel').hidden,true);
  assert.equal(reloaded('exp-delete').hidden,false);
  assert.equal(reloaded('exp-writeup-tools').hidden,false);
  assert.match(reloaded('exp-writeup-status').textContent,/Version 1.*Current/);
  assert.ok(descendants(reloaded('exp-writeup')).some(el => el.textContent === 'Published video writeup'));
  await reloaded('exp-doc-plan').events.click();
  assert.ok(descendants(reloaded('exp-plan')).some(el => el.textContent === 'Published integration plan'));
  Object.assign(activeImport,{import_state:'awaiting_partial_decision',import_stage:'parked',availability:'blocked',
    blocker:'1 of 2 sources ready',message:'1 of 2 sources ready',attempt:2,progress_revision:7,
    sources:[{member_id:'s01',kind:'video',state:'ready',url:'https://youtu.be/a'},
      {member_id:'s02',kind:'pine',state:'failed',url:'https://www.tradingview.com/script/x/',error:'Pine source unavailable'}]});
  await reloadPoll(); await flush();
  assert.equal(reloaded('exp-import-publish').hidden,false);
  assert.equal(reloaded('exp-import-retry').textContent,'Retry incomplete sources');
  assert.ok(descendants(reloaded('exp-import-members')).some(el=>/s02 · pine · failed/.test(el.textContent)));
  await reloaded('exp-import-publish').events.click(); await flush();
  const publishCall=calls.find(c=>c.url.endsWith('/publish-partial'));
  assert.deepEqual(JSON.parse(publishCall.options.body),{attempt:2,progress_revision:7});
  // Paste ergonomics: a blank line starts a folder, reuse is an explicit checkbox.
  const lastImportPost = () => calls.filter(c=>c.url==='/api/experiments/imports' && c.options.method==='POST').at(-1);
  get('exp-import-reuse').checked=true;
  get('exp-import-url').value='https://youtu.be/one\n\nhttps://youtu.be/two';
  await get('exp-import-form').events.submit({preventDefault(){}}); await flush();
  assert.deepEqual(JSON.parse(lastImportPost().options.body),
    {batches:'https://youtu.be/one\n\nhttps://youtu.be/two',reuse:true});
  assert.match(get('exp-import-capabilities').textContent,/2 folders queued/);
  assert.equal(get('exp-import-capabilities').hidden,false);
  assert.ok(folderIds().every(id=>!id.startsWith('pending-')),'the queued row is replaced by the catalog');
  get('exp-import-url').value='https://youtu.be/one';
  await get('exp-import-form').events.submit({preventDefault(){}}); await flush();
  assert.deepEqual(JSON.parse(lastImportPost().options.body),{urls:'https://youtu.be/one',reuse:true});
  assert.match(get('exp-import-capabilities').textContent,/1 link already imported/);
  get('exp-import-url').value='https://youtu.be/one\n2. bad';
  await get('exp-import-form').events.submit({preventDefault(){}}); await flush();
  assert.equal(get('exp-import-error').hidden,false);
  assert.ok(descendants(get('exp-import-error'))
    .some(el=>/Slot 2: Enter a video or TradingView link/.test(el.textContent)));
  console.log('Experiments client: archive, video folders, delete, reload, selected replay, workspace and stale-response checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
