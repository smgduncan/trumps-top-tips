import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
const data = JSON.parse(readFileSync(new URL('./public/events.json', import.meta.url)));
test('all reactions resolve to a statement, with public sources', () => {
  const ids = new Set(data.statements.map(s => s.statement_id));
  assert.equal(ids.size, data.statements.length);
  assert(data.statements.length && data.reactions.length);
  for (const r of data.reactions) assert(ids.has(r.statement_id));
  for (const row of [...data.statements, ...data.reactions]) assert.equal(new URL(row.source_url).protocol, 'https:');
});

const elements = new Map();
const context = vm.createContext({
  Intl, Date, Number, String, Set,
  document: {querySelector: selector => {
    if (!elements.has(selector)) elements.set(selector, {innerHTML:'', setAttribute() {}});
    return elements.get(selector);
  }},
});
const app = readFileSync(new URL('./public/app.js', import.meta.url), 'utf8');
vm.runInContext(app.slice(0, app.indexOf('let refreshInFlight')), context);
test('live data uses Atlas API with a deployed snapshot fallback', async () => {
  const calls = [];
  context.fetch = async (url) => {
    calls.push(url);
    return {ok:true, json:async () => ({source:'atlas'})};
  };
  assert.equal((await vm.runInContext("loadLive('posts.json')", context)).source, 'atlas');
  assert.deepEqual(calls, ['/api/journal?name=posts']);
  calls.length = 0;
  context.fetch = async (url) => {
    calls.push(url);
    return {ok:!url.startsWith('/api/'), json:async () => ({source:'snapshot'})};
  };
  assert.equal((await vm.runInContext("loadLive('health.json')", context)).source, 'snapshot');
  assert.deepEqual(calls, ['/api/journal?name=health', 'health.json']);
});
const now = Date.parse('2026-12-02T10:00:00Z');
const status = {
  last_success_at: new Date(now).toISOString(), watch_success_at: new Date(now).toISOString(),
  smart_success_at: new Date(now).toISOString(), latest_post_at: new Date(now).toISOString(),
  errors: [], run_max_minutes:120, source_max_hours:72,
};
test('freshness uses wall clock, including missed runs and source lag', () => {
  assert.equal(context.freshness(status, now).length, 0);
  assert.equal(context.freshness(status, now + 120 * 60000).length, 0);
  assert.equal(context.freshness(status, now + 120 * 60000 + 1).length, 3);
  assert.equal(context.freshness(status, now + 73 * 3600000).length, 4);
  assert.equal(context.freshness(null, now).length, 1);
});
test('health and live-post renderers escape provider text', () => {
  context.renderHealth({...status, errors:['<img src=x onerror=alert(1)>']});
  assert(!elements.get('#feed-health').innerHTML.includes('<img'));
  context.renderPosts({posts:[{text:'<script>alert(1)</script>', published_at:status.latest_post_at}]});
  assert(!elements.get('#recent-posts').innerHTML.includes('<script>'));
});
test('Smart Money shows origin, timestamps, and partial data without inventing values', () => {
  context.renderSmart({as_of:status.last_success_at, rows:[{
    headline:'Intel met today', asset:'INTC', published_at:status.latest_post_at,
    origin:'live', data_status:'partial', errors:['Provider unavailable'],
  }]});
  const html = elements.get('#smart-rows').innerHTML;
  assert(html.includes('Collected post'));
  assert(html.includes('partial'));
  assert(html.includes('Provider unavailable'));
  assert(html.includes('Outcome not yet measured'));
  assert(html.includes('—'));
});
test('scorecard renders empty and populated states, escaping verdict text', () => {
  context.renderScore(null);
  assert(elements.get('#score-rows').innerHTML.includes('not computed'));
  const s = {n:2, mean_pct:2, median_pct:2, hit_rate_pct:100, net_mean_pct:1.9, t_stat:null, verdict:'<b>x</b>'};
  const empty = {n:0};
  context.renderScore({as_of:status.last_success_at, cost_bps:10, min_events:20,
    signal_edge:{close:{raw:s, vs_sector:s, break_even_cost_bps:200}, t2:{raw:s, vs_sector:s, break_even_cost_bps:null}},
    priced_in:{live:empty, all:empty}, unusual_volume:{live:empty, all:empty}, latency:{n:0, note:'Only backfilled'},
    opportunity:{days:7, posts:3}, curated_archive:s});
  const html = elements.get('#score-rows').innerHTML;
  assert(html.includes('200 bp') && html.includes('Only backfilled') && html.includes('+1.90%'));
  assert(!html.includes('<b>x</b>'));
});
