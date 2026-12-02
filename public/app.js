const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const SYDNEY = new Intl.DateTimeFormat('en-AU',{timeZone:'Australia/Sydney',day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
const syd = (v) => {
  if (!v) return '—';
  const iso = String(v).replace(' ', 'T');
  const dated = /(?:Z|[+-]\d{2}:\d{2})$/.test(iso) ? iso : iso + 'Z';
  const d = new Date(dated);
  return Number.isNaN(d.getTime()) ? '—' : SYDNEY.format(d);
};
const pct = (v) => v == null ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(2)}%`;
const price = (v) => v == null ? '—' : Number(v).toFixed(2);
const oneK = (v) => v == null ? '—' : '$' + Math.round(1000 * (1 + Number(v) / 100)).toLocaleString('en-AU');
const dollars = (v) => v == null ? '—' : '$' + Number(v).toLocaleString('en-AU');
const num = (v) => v == null ? '—' : Number(v).toLocaleString('en-AU');
const rate = (v) => v == null ? '—' : Number(v).toFixed(4);
const link = (u, label) => u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>` : '';
const load = async (url) => { try { const r = await fetch(url, {cache:'no-store'}); return r.ok ? await r.json() : null; } catch { return null; } };
// Live journals are published to MongoDB Atlas by the home server and served
// by the /api/journal function, falling back to the deployed copy.
const LIVE = (name) => `/api/journal?name=${name.replace(/\.json$/, '')}`;
const loadLive = async (name) => (await load(LIVE(name))) || load(name);
let events = {statements:[],reactions:[]}, state = {q:'', id:null};

function freshness(data, now = Date.now()) {
  if (!data) return ['Feed status could not be loaded.'];
  const issues = [...(data.errors || [])];
  const maxMinutes = Number(data.run_max_minutes || 120);
  for (const [key, label] of [['last_success_at','Post collection'],['watch_success_at','Signal watch'],['smart_success_at','Smart Money']]) {
    const time = Date.parse(data[key] || '');
    if (!Number.isFinite(time) || now - time > maxMinutes * 60000)
      issues.push(`${label} has not succeeded in the last ${maxMinutes} minutes.`);
  }
  const latest = Date.parse(data.latest_post_at || '');
  const maxHours = Number(data.source_max_hours || 72);
  if (!Number.isFinite(latest) || now - latest > maxHours * 3600000)
    issues.push(`Archive has no post within ${maxHours} hours. Publication lag or a quiet account is possible.`);
  return [...new Set(issues)];
}
function renderHealth(data) {
  const issues = freshness(data);
  const el = $('#feed-health');
  el.className = issues.length ? 'feed-health warning' : 'feed-health';
  el.setAttribute('role', issues.length ? 'alert' : 'status');
  el.innerHTML = `<strong>${issues.length ? 'Feed needs attention' : 'Feed checks are current'}</strong>
    <p class="meta">Last successful collection: ${esc(syd(data?.last_success_at))} · Latest archived post: ${esc(syd(data?.latest_post_at))} · ${num(data?.post_count)} collected posts</p>
    ${issues.length ? `<ul>${issues.map(issue => `<li>${esc(issue)}</li>`).join('')}</ul>` : ''}
    <p class="meta">RSS collected every minute on the M1Pro home server; price analysis every 15 minutes. Live journals are served from MongoDB Atlas. The independent archive has unknown publication lag.</p>`;
}
function renderPosts(data) {
  const posts = Array.isArray(data?.posts) ? data.posts : [];
  $('#recent-posts').innerHTML = `<details><summary>Recent collected posts (${posts.length} retained)</summary>
    <p class="meta">All fetched posts are retained, including posts that do not match a tracked company. Image/video text is not transcribed.</p>
    ${posts.slice(-10).reverse().map(p => `<p><strong>${esc(syd(p.published_at))}</strong> ${esc(p.text)} ${link(p.url,'Source ↗')}<br><span class="meta">First collected: ${esc(syd(p.first_seen_at))}</span></p>`).join('')}
    </details>`;
}
function renderList() {
  const q = state.q.trim().toLowerCase();
  const rows = events.statements.filter(s => !q || [s.headline,s.excerpt,s.channel,s.topic,(s.tickers||[]).join(' ')].join(' ').toLowerCase().includes(q));
  $('#count').textContent = `${rows.length} statement${rows.length === 1 ? '' : 's'} · ${events.reactions.length} logged reactions · Sydney time`;
  $('#list').innerHTML = rows.map(s => `<a class="record" href="#${esc(s.statement_id)}" data-id="${esc(s.statement_id)}" aria-current="${s.statement_id === state.id}">
    <strong>${esc(s.headline)}</strong><span class="meta">${esc(syd(s.stated_at))} · ${esc(s.topic)} · ${esc((s.tickers||[]).join(', '))}</span></a>`).join('');
  $('#list').querySelectorAll('.record').forEach(a => a.addEventListener('click', () => select(a.dataset.id)));
}
function select(id) {
  state.id = id;
  const s = events.statements.find(x => x.statement_id === id);
  if (!s) return;
  const tone = s.sentiment > 0 ? 'Bullish' : s.sentiment < 0 ? 'Bearish' : 'Mixed';
  const rs = events.reactions.filter(r => r.statement_id === id);
  $('#detail').innerHTML = `<h3>${esc(s.headline)}</h3><p class="meta">${esc(syd(s.stated_at))} · ${esc(s.channel)} · ${tone} (confidence ${esc(s.confidence)})</p>
    <p>${esc(s.excerpt)}</p>${s.evidence_quote ? `<blockquote>“${esc(s.evidence_quote)}”</blockquote>` : ''}
    <p class="meta">${esc(s.notes)} ${link(s.source_url,'Source ↗')}</p>
    <h4>Recorded reactions</h4>${rs.length ? rs.map(r => `<details><summary>${esc(r.asset)} · ${esc(r.horizon)} · <b class="${Number(r.return_pct)>0?'up':Number(r.return_pct)<0?'down':''}">${pct(r.return_pct)}</b></summary>
      <dl><dt>Entry basis</dt><dd>${esc(r.entry_basis)}</dd><dt>Price proxy</dt><dd>${esc(price(r.entry_price))} → ${esc(price(r.exit_price))}${r.executable ? '' : ' · study figure, not a trade'}</dd>
      <dt>Source</dt><dd>${link(r.source_url,'Read ↗')}</dd><dt>Note</dt><dd>${esc(r.notes)}${r.evidence_quote ? ` “${esc(r.evidence_quote)}”` : ''}</dd></dl></details>`).join('') : '<p>No reactions logged.</p>'}`;
  $('#detail').focus({preventScroll:true});
}
function renderWatch(data) {
  const signals = Array.isArray(data?.signals) ? data.signals : [];
  $('#signals').innerHTML = `<p class="meta">${data?.as_of ? `Checked ${esc(syd(data.as_of))}` : 'No successful watch run yet'}</p>` + (signals.length ? `<div class="table-wrap"><table><thead><tr><th>Observed</th><th>Asset</th><th>Direction</th><th>Entry</th><th>Close</th><th>T+2</th><th>$1k close / T+2</th><th>Status</th><th>Post</th></tr></thead><tbody>${signals.slice().reverse().map(s => `<tr>
    <td>${esc(syd(s.observed_at))}</td><td>${esc(s.asset)}</td><td>${esc(s.direction)}</td><td>${esc(price(s.entry_price))}</td>
    <td class="${Number(s.close_return_pct)>0?'up':Number(s.close_return_pct)<0?'down':''}">${pct(s.close_return_pct)}</td>
    <td class="${Number(s.t2_return_pct)>0?'up':Number(s.t2_return_pct)<0?'down':''}">${pct(s.t2_return_pct)}</td>
    <td>${oneK(s.close_return_pct)} / ${oneK(s.t2_return_pct)}</td>
    <td>${esc(s.status)}</td><td>${link(s.post_url,'↗')}</td></tr>`).join('')}</tbody></table></div>
    <p class="meta">Paper observations only. Entry is a quote at or after publication + five minutes, or the next session open; no orders are placed.</p>` : '<p>Watch desk idle: no public statement has met the pre-registered filter yet.</p>');
}
function renderHistory(data) {
  const rows = Array.isArray(data?.rows) ? data.rows : [];
  $('#rows').innerHTML = `<p class="meta">${rows.length ? `As of ${esc(syd(data.as_of))}` : 'No backfill yet'}</p>` + (rows.length ? `<div class="table-wrap"><table><thead><tr><th>Statement</th><th>Asset</th><th>Window</th><th>Asset</th><th>Sector</th><th>Excess</th><th>$1k end → now</th><th>Verdict</th><th>Source</th></tr></thead><tbody>${rows.map(r => `<tr>
    <td>${esc(r.headline)}</td><td>${esc(r.asset)}</td><td>${esc(r.horizon)}</td>
    <td class="${Number(r.asset_return_pct)>0?'up':Number(r.asset_return_pct)<0?'down':''}">${pct(r.asset_return_pct)}</td>
    <td>${pct(r.benchmark_return_pct)}</td><td class="${Number(r.excess_return_pct)>0?'up':Number(r.excess_return_pct)<0?'down':''}">${pct(r.excess_return_pct)}</td>
    <td>${dollars(r.value_1000_at_end)} → ${dollars(r.value_1000_now)}<div class="meta">now: ${esc(r.latest_date || '—')}</div></td>
    <td>${esc(r.verdict)}${r.data_mismatch ? ' ⚠' : ''}</td><td title="${esc(r.note)}">${link(r.source_url,'src ↗')}</td></tr>`).join('')}</tbody></table></div>
    <p class="meta">Daily closes from Yahoo Finance, matched to the same window; not proof that a trade was available at the quoted price.</p>` : '<p>History feed empty.</p>');
}
function renderSmart(data) {
  const rows = Array.isArray(data?.rows) ? data.rows : [];
  $('#smart-rows').innerHTML = `<p class="meta">${rows.length ? `As of ${esc(syd(data.as_of))}` : 'No smart-money data yet'}</p>` + (rows.length ? `<div class="table-wrap"><table><thead><tr><th>Statement</th><th>Asset</th><th>5m vol ×typical</th><th>1h vol ×typical</th><th>Prior session vol</th><th>Pre-5m move</th><th>Pre-1h up-vol</th><th>Buy $1k before → after</th><th>Short $1k before → after</th><th>Score</th><th>Data</th><th>Source</th></tr></thead><tbody>${rows.map(r => `<tr>
    <td>${esc(r.headline)}<div class="meta">${esc(syd(r.published_at))} · ${r.origin === 'live' ? 'Collected post' : 'Curated archive'}</div>${r.time_estimated ? ' <span class="meta">(time proxy)</span>' : ''}</td><td>${esc(r.asset)}</td>
    <td>${num(r.pre_5m_vs_typical)}${r.pre_5m_volume == null ? '' : `<div class="meta">${num(r.pre_5m_volume)} shares</div>`}</td>
    <td>${num(r.pre_1h_vs_typical)}${r.pre_1h_volume == null ? '' : `<div class="meta">${num(r.pre_1h_volume)} shares</div>`}</td>
    <td>${num(r.prior_day_volume)}</td><td>${pct(r.pre_5m_move_pct)}</td>
    <td>${r.pre_1h_up_volume_share == null ? '—' : `${Number(r.pre_1h_up_volume_share).toFixed(1)}%`}</td>
    <td>${dollars(r.buy_1000_before)} → ${dollars(r.buy_1000_after)}</td>
    <td>${dollars(r.short_1000_before)} → ${dollars(r.short_1000_after)}</td>
    <td>${r.smart_score == null ? '—' : Number(r.smart_score)}</td>
    <td>${esc(r.data_status || 'historical snapshot')}<div class="meta">${esc(r.exit_basis || (r.exit_price != null ? 'Curated exit price' : 'Outcome not yet measured'))}</div>${r.errors?.length ? `<div class="meta">${esc(r.errors.join('; '))}</div>` : ''}</td><td>${link(r.source_url,'src ↗')}<div class="meta" title="${esc(r.note)}">${esc(r.note)}</div></td></tr>`).join('')}</tbody></table></div>
    <p class="meta">Score is a descriptive blend of pre-event volume ratios, not a prediction. Short figures show the net cash from selling $1,000 of stock then covering at the measured close.</p>` : '<p>Smart money feed empty.</p>');
}
function renderScore(data) {
  const el = $('#score-rows');
  if (!data?.signal_edge) { el.innerHTML = '<p>Scorecard not computed yet.</p>'; return; }
  const e = data.signal_edge, cost = data.cost_bps;
  const share = (x) => x == null ? '—' : `${Number(x).toFixed(1)}%`;
  const row = (label, s, be) => `<tr><td>${esc(label)}</td><td>${num(s.n)}</td><td>${pct(s.mean_pct)}</td><td>${pct(s.median_pct)}</td>
    <td>${share(s.hit_rate_pct)}</td><td>${pct(s.net_mean_pct)}</td><td>${s.t_stat == null ? '—' : Number(s.t_stat).toFixed(2)}</td>
    <td>${be === undefined ? '' : be == null ? '—' : `${num(be)} bp`}</td><td>${esc(s.verdict)}</td></tr>`;
  const p = data.priced_in, v = data.unusual_volume, l = data.latency, o = data.opportunity, c = data.curated_archive;
  el.innerHTML = `<p class="meta">As of ${esc(syd(data.as_of))} · assumed round-trip cost ${num(cost)} bp · verdicts need ${num(data.min_events)} independent events</p>
    <div class="table-wrap"><table><thead><tr><th>Follow the signal</th><th>Events</th><th>Mean</th><th>Median</th><th>Hit rate</th><th>Mean after cost</th><th>t-stat</th><th>Break-even cost</th><th>Verdict</th></tr></thead><tbody>
    ${row('Entry → same-day close', e.close.raw, e.close.break_even_cost_bps)}${row('Entry → close, vs sector ETF', e.close.vs_sector)}
    ${row('Entry → T+2 close', e.t2.raw, e.t2.break_even_cost_bps)}${row('Entry → T+2, vs sector ETF', e.t2.vs_sector)}
    ${row('Curated archive, vs sector (hindsight)', c)}</tbody></table></div>
    <dl class="score-facts">
      <dt>Already priced in</dt><dd>Live posts: median adverse gap of ${pct(p.live.median_entry_gap_pct)} between the last pre-post bar and a t+5m entry, with ${share(p.live.median_move_left_pct)} of the move to the close still available (${num(p.live.n)} rows). Including the archive: ${pct(p.all.median_entry_gap_pct)} gap, ${share(p.all.median_move_left_pct)} left (${num(p.all.n)} rows). Over 100% means the t+5m entry got a better price than the pre-post bar.</dd>
      <dt>Unusual pre-post volume</dt><dd>Median pre-hour volume ${num(v.all.median_pre_1h_ratio)}× typical; ${share(v.all.share_above_2x_pct)} of ${num(v.all.n)} rows above 2×.</dd>
      <dt>Our collection delay</dt><dd>${l.n ? `Median ${num(l.median_minutes)} min, 90th percentile ${num(l.p90_minutes)} min, ${share(l.within_15_minutes_pct)} within 15 min (${num(l.n)} posts).` : esc(l.note || 'No new posts measured yet.')}</dd>
      <dt>Opportunity rate (${num(o.days)} days)</dt><dd>${num(o.posts)} posts (${num(o.posts_per_day)}/day); ${num(o.company_mentions)} name a tracked company, ${num(o.mentions_in_session)} during US trading hours; ${num(o.signals)} signals.</dd>
    </dl>
    <p class="meta">Signals that share an asset and entry time count as one event. "Avoid" is scored as a short. The curated archive is hand-picked with hindsight and is not evidence of an edge. Paper research only.</p>`;
}function renderFx(data) {
  const rows = Array.isArray(data?.rows) ? data.rows : [];
  $('#fx-rows').innerHTML = rows.length ? `<div class="table-wrap"><table><thead><tr><th>Statement</th><th>Asset</th><th>AUD/USD before → after</th><th>Move</th><th>A$1k → US$ before / after</th><th>GBP/USD before → after</th><th>Move</th><th>£1k → US$ before / after</th></tr></thead><tbody>${rows.map(r => `<tr>
    <td>${esc(r.headline)}</td><td>${esc(r.asset)}</td>
    <td>${rate(r.audusd_before)} → ${rate(r.audusd_after)}</td><td>${pct(r.audusd_move_pct)}</td>
    <td>${dollars(r.aud1000_to_usd_before)} / ${dollars(r.aud1000_to_usd_after)}</td>
    <td>${rate(r.gbpusd_before)} → ${rate(r.gbpusd_after)}</td><td>${pct(r.gbpusd_move_pct)}</td>
    <td>${dollars(r.gbp1000_to_usd_before)} / ${dollars(r.gbp1000_to_usd_after)}</td></tr>`).join('')}</tbody></table></div>
    <p class="meta">Quotes are Yahoo 5-minute or hourly FX bars at the same before/after points. AUD/USD and GBP/USD are USD per unit of local currency; rates are rounded to four decimals.</p>` : '<p>FX feed empty.</p>';
}
let refreshInFlight = false;
let feedHealth = null;
async function refreshDashboard() {
  if (refreshInFlight) return;
  refreshInFlight = true;
  try {
    const [ev, watch, hist, smart, posts, health, score] = await Promise.all([
      load('events.json'), loadLive('watch.json'), load('history.json'),
      loadLive('smart.json'), loadLive('posts.json'), loadLive('health.json'), loadLive('scorecard.json'),
    ]);
    events = ev && Array.isArray(ev.statements) ? ev : {statements:[],reactions:[]};
    feedHealth = health;
    renderList(); renderWatch(watch); renderSmart(smart); renderFx(smart);
    renderHistory(hist); renderPosts(posts); renderHealth(health); renderScore(score);
    const hash = location.hash.slice(1);
    if (hash && events.statements.some(s => s.statement_id === hash)) select(hash);
  } finally {
    refreshInFlight = false;
  }
}
$('#filters').querySelector('input').addEventListener('input', (e) => { state.q = e.target.value; renderList(); });
window.addEventListener('hashchange', () => { const id = location.hash.slice(1); if (id) select(id); });
refreshDashboard();
// Refresh the data and the wall-clock stale warning without requiring a reload.
setInterval(refreshDashboard, 60000);
