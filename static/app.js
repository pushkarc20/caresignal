// CareSignal front end: plain JavaScript against the FastAPI backend.
{
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LV = {red:'r', amber:'a', green:'g'};
const LN = {red:'Call now', amber:'Review today', green:'Self-care'};
const SLA = {red:'Call within 1 hour', amber:'Review by end of day', green:'Advice sent, review weekly'};

const st = {patients:[], symptoms:[], pid:null, scr:'pick', sel:[], ans:{}, last:null, tab:'open', err:''};

async function api(path, opts={}) {
  const r = await fetch(path, {headers:{'Content-Type':'application/json'}, ...opts});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed');
  return data;
}
const pat = () => st.patients.find(p => p.id === st.pid);
const ago = t => { const m = Math.round((Date.now() - new Date(t)) / 60000);
  return m < 1 ? 'just now' : m < 60 ? m + ' min ago' : m < 1440 ? Math.round(m/60) + ' h ago' : Math.round(m/1440) + ' d ago'; };

function phone() {
  const p = pat(); if (!p) return '';
  const tx = p.treatment === 'chemo' ? 'cycle day' : 'treatment day';
  const ctx = `<div class="ctx">${esc(p.name)}, ${esc(p.age)} · ${esc(p.diagnosis)}<br>${esc(p.plan)}, ${tx} ${esc(p.cycle_day)}</div>`;
  const steps = n => `<div class="step">${[0,1,2].map(i => `<i class="${i<=n?'on':''}"></i>`).join('')}</div>`;
  const err = st.err ? `<p class="err">${esc(st.err)}</p>` : '';
  if (!p.activated) return `${ctx}<h3>Welcome to CareSignal</h3>
    <p style="font-size:15px">Your care team invited you so they can spot side effects early, between visits.</p>
    <div class="tour"><b>Check in when something changes</b>Or at least once a week. It takes under two minutes.</div>
    <div class="tour"><b>A nurse reads every report</b>Urgent ones are seen first, usually within the hour.</div>
    <div class="tour"><b>In an emergency, call</b>Chest pain, fainting or heavy bleeding: call your emergency number, don't use the app.</div>
    ${err}<button class="pri" id="go">I understand, start</button>`;
  if (st.scr === 'pick') return `${ctx}${steps(0)}<h3>How are you feeling today?</h3>
    <p style="font-size:14px;color:var(--mute);margin:0">Tap everything that is new or worse.</p>
    <div class="chips">${st.symptoms.map(s => `<button class="chip" data-s="${s.key}" aria-pressed="${st.sel.includes(s.key)}">${esc(s.title)}</button>`).join('')}</div>
    <button class="pri" id="next" ${st.sel.length?'':'disabled style="opacity:.5"'}>Next</button>`;
  if (st.scr === 'q') {
    const qs = st.symptoms.filter(s => st.sel.includes(s.key));
    const ready = qs.every(s => st.ans[s.key] != null);
    return `${ctx}${steps(1)}${qs.map(s => `<div class="q"><h4>${esc(s.title)}: ${esc(s.question)}</h4>${
      s.kind === 'temperature' ? `<input type="number" id="in-temp" step="0.1" min="34" max="43" inputmode="decimal" placeholder="e.g. 37.0" value="${esc(st.ans.fever ?? '')}"> °C` :
      s.kind === 'scale' ? `<input type="range" id="in-pain" min="0" max="10" value="${st.ans.pain ?? 0}" aria-label="Pain score"><div style="font-size:14px">Score: <b id="pv">${st.ans.pain ?? 0}</b></div>` :
      s.options.map((o,i) => `<button class="opt" data-k="${s.key}" data-i="${i}" aria-pressed="${st.ans[s.key]===i}">${esc(o)}</button>`).join('')}</div>`).join('')}
      ${err}<button class="pri" id="send" ${ready?'':'disabled style="opacity:.5"'}>Send to my care team</button>
      <button class="ghost" id="back">Back</button>`;
  }
  const r = st.last;
  const msg = {red:['Call the clinic now','A nurse has been alerted and will call you. Don\u2019t wait for the call if you feel worse.'],
    amber:['A nurse will review this today','You\u2019ll hear back before the end of the day. Check in again if anything changes.'],
    green:['This looks manageable at home','We\u2019ve sent tips for these symptoms. Your care team can see your report.']}[r.level];
  return `${ctx}${steps(2)}<div class="out ${LV[r.level]}"><h3>${msg[0]}</h3><p style="margin:6px 0 0;font-size:15px">${msg[1]}</p>
    <ul>${r.findings.map(f => `<li>${esc(f.reason)}</li>`).join('')}</ul></div>
    <button class="ghost" id="again">New check-in</button>`;
}

async function loadQueue() {
  const [reps, m] = await Promise.all([api('/api/reports?status=' + (st.tab === 'open' ? 'open' : 'reviewed')), api('/api/metrics')]);
  $('cnt').innerHTML = ['red','amber','green'].map(l => `<span class="pill ${LV[l]}">${m.open[l]} ${LN[l].toLowerCase()}</span>`).join('');
  $('tOpen').setAttribute('aria-pressed', st.tab === 'open'); $('tDone').setAttribute('aria-pressed', st.tab !== 'open');
  $('list').innerHTML = reps.length ? reps.map(r => `<div class="item ${st.last && r.id === st.last.id && st.tab==='open' ? 'new' : ''}"><div class="sev ${LV[r.level]}"></div>
    <div><div class="who">${esc(r.patient_name)} <span class="meta">· ${esc(r.diagnosis)} · ${esc(r.plan)}, day ${esc(r.cycle_day)}</span></div>
    <div class="meta">Reported ${ago(r.created_at)} · ${r.reviewed_at
      ? `Reviewed: ${esc(r.action)}${r.nurse_level && r.nurse_level !== r.level ? ' (nurse graded ' + esc(r.nurse_level) + ')' : ''}`
      : `<span class="sla ${LV[r.level]}">${SLA[r.level]}</span>${r.overdue ? ' · <span class="ovd">Overdue</span>' : ''}`}</div>
    <ul>${r.findings.map(f => `<li>${esc(f.reason)}</li>`).join('')}</ul></div>
    <div class="acts">${r.reviewed_at ? `<button class="ghost" data-reopen="${r.id}">Reopen</button>` :
      `<select class="dg" id="dg-${r.id}" aria-label="Nurse grade"><option value="">Agree with ${esc(r.level)}</option>${['red','amber','green'].filter(l=>l!==r.level).map(l=>`<option value="${l}">Regrade ${l}</option>`).join('')}</select>` +
      (r.level === 'green' ? `<button class="ghost" data-rev="${r.id}" data-a="Acknowledged">Acknowledge</button>`
        : `<button class="ghost" data-rev="${r.id}" data-a="Called patient">Log call</button><button class="ghost" data-rev="${r.id}" data-a="Advice sent">Send advice</button>`)}</div></div>`).join('')
    : `<div class="empty">${st.tab === 'open' ? 'Queue clear.' : 'Nothing reviewed yet.'}</div>`;
  const pct = v => v == null ? '–' : Math.round(v * 100) + '%';
  $('kpis').innerHTML = [
    [pct(m.activation_rate), `Activation (${m.activated} of ${m.invited} invited)`],
    [pct(m.weekly_adherence), 'Active patients who checked in this week'],
    [m.median_minutes_to_review_red == null ? '–' : m.median_minutes_to_review_red + ' min', 'Median time to review a red report'],
    [pct(m.over_triage_rate), 'Red reports the nurse downgraded'],
  ].map(([v,k]) => `<div><b>${v}</b><span>${k}</span></div>`).join('');
}

function render() { $('pt').value = st.pid; $('ph').innerHTML = phone(); }
function setSend() { const s = $('send'); if (!s) return; const ok = st.sel.every(k => st.ans[k] != null); s.disabled = !ok; s.style.opacity = ok ? 1 : .5; }

document.addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return;
  st.err = '';
  try {
    if (b.id === 'go') { const p = await api(`/api/patients/${st.pid}/activate`, {method:'POST'}); Object.assign(pat(), p); st.scr = 'pick'; loadQueue(); }
    else if (b.dataset.s) { const k = b.dataset.s; st.sel = st.sel.includes(k) ? st.sel.filter(x => x !== k) : [...st.sel, k]; }
    else if (b.id === 'next') { st.scr = 'q'; if (st.sel.includes('pain') && st.ans.pain == null) st.ans.pain = 0; }
    else if (b.id === 'back') st.scr = 'pick';
    else if (b.dataset.k) st.ans[b.dataset.k] = +b.dataset.i;
    else if (b.id === 'send') {
      const answers = Object.fromEntries(st.sel.map(k => [k, +st.ans[k]]));
      st.last = await api('/api/reports', {method:'POST', body: JSON.stringify({patient_id: st.pid, answers})});
      st.scr = 'res'; st.tab = 'open'; loadQueue();
    }
    else if (b.id === 'again') { st.scr = 'pick'; st.sel = []; st.ans = {}; }
    else if (b.id === 'tOpen' || b.id === 'tDone') { st.tab = b.id === 'tOpen' ? 'open' : 'reviewed'; return loadQueue(); }
    else if (b.dataset.rev) {
      const nl = $('dg-' + b.dataset.rev).value || null;
      await api(`/api/reports/${b.dataset.rev}/review`, {method:'POST', body: JSON.stringify({action: b.dataset.a, nurse_level: nl})});
      return loadQueue();
    }
    else if (b.dataset.reopen) { await api(`/api/reports/${b.dataset.reopen}/reopen`, {method:'POST'}); return loadQueue(); }
    else return;
  } catch (x) { st.err = x.message; }
  render();
});
document.addEventListener('input', e => {
  if (e.target.id === 'in-temp') { const v = e.target.value; st.ans.fever = v && +v >= 34 && +v <= 43 ? v : null; setSend(); }
  if (e.target.id === 'in-pain') { st.ans.pain = +e.target.value; $('pv').textContent = e.target.value; setSend(); }
});
$('pt').addEventListener('change', e => { st.pid = e.target.value; st.scr = 'pick'; st.sel = []; st.ans = {}; st.err = ''; render(); });

// ---------- rule-change simulator ----------
let RULES = null, lastSim = null;
const simBody = () => {
  const f = $('simf'), changes = {};
  for (const el of f.elements) {
    if (!el.name || el.name === 'dataset') continue;
    const v = el.tagName === 'SELECT' ? el.value : +el.value;
    el.classList.toggle('chg', v !== RULES[el.name]);
    if (v !== RULES[el.name]) changes[el.name] = v;
  }
  return {changes, dataset: f.elements.dataset.value};
};
function simFill() { for (const el of $('simf').elements) if (el.name && el.name in RULES) { el.value = RULES[el.name]; el.classList.remove('chg'); } }
async function simRun() {
  $('simerr').textContent = '';
  try { lastSim = await api('/api/simulate', {method:'POST', body: JSON.stringify(simBody())}); }
  catch (x) { $('simerr').textContent = x.message; return; }
  const r = lastSim, b = r.baseline, p = r.proposed;
  const pct = v => v == null ? '–' : Math.round(v * 100) + '%';
  const cell = (a, c, worseUp, show = v => v) => `<td>${show(a)}</td><td class="${c === a || a == null || c == null || worseUp == null ? '' : (c > a) === worseUp ? 'up' : 'dn'}">${show(c)}</td>`;
  const rows = [
    ['Red reports (call within 1 hour)', b.counts.red, p.counts.red, true],
    ['Amber reports (review today)', b.counts.amber, p.counts.amber, null],
    ['Green reports (self-care)', b.counts.green, p.counts.green, null],
    ['Red reports per week', b.red_per_week, p.red_per_week, true],
  ];
  $('simout').innerHTML = `
    <div class="gate ${r.safety.status}">${r.safety.status === 'pass'
      ? 'Safety gate passed: no nurse-confirmed red report loses its red flag.'
      : `Blocked: ${r.safety.newly_missed_confirmed_red} report(s) a nurse confirmed as red would no longer be flagged red.`}</div>
    <p class="foot">${esc(r.dataset)}: ${r.reports} reports over ${r.weeks} weeks, ${r.reviewed} with a nurse grade. ${r.changed_total} would change level${
      Object.keys(r.transitions).length ? ' (' + Object.entries(r.transitions).map(([k,v]) => esc(k.replace('->',' → ')) + ' ' + v).join(', ') + ')' : ''}.</p>
    <div class="scroll"><table><thead><tr><th>Measure</th><th>Rules in force (${esc(b.version)})</th><th>Proposal</th></tr></thead><tbody>
    ${rows.map(([k,a,c,w]) => `<tr><td>${k}</td>${cell(a,c,w)}</tr>`).join('')}
    <tr><td>Over-triage (red the nurse downgraded)</td>${cell(b.over_triage_rate, p.over_triage_rate, true, pct)}</tr>
    <tr><td>Nurse-confirmed red not flagged red</td>${cell(b.missed_confirmed_red, p.missed_confirmed_red, true)}</tr>
    <tr><td>Reports the nurse graded higher than the engine</td>${cell(b.under_triaged, p.under_triaged, true)}</tr>
    </tbody></table></div>
    ${r.changed.length ? `<details><summary>Reports that change level (first ${r.changed.length} of ${r.changed_total})</summary><div class="scroll"><table>
      <thead><tr><th>Report</th><th>Context</th><th>Change</th><th>Nurse grade</th><th>Why</th></tr></thead><tbody>
      ${r.changed.map(c => `<tr><td>${esc(c.id)}</td><td>${esc(c.treatment)}, day ${esc(c.cycle_day)}</td><td>${esc(c.from)} → ${esc(c.to)}</td><td>${esc(c.nurse_level ?? '–')}</td><td>${esc(c.reason_proposed)}</td></tr>`).join('')}
      </tbody></table></div></details>` : ''}`;
}
document.addEventListener('click', async e => {
  const id = e.target.closest('button')?.id;
  if (id === 'simrun') simRun();
  else if (id === 'simreset') { simFill(); simRun(); }
  else if (id === 'simmd') {
    const r = await fetch('/api/simulate/report', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(simBody())});
    const t = await r.text();
    if (!r.ok) { $('simerr').textContent = 'Could not build the summary'; return; }
    try { await navigator.clipboard.writeText(t); $('simerr').textContent = 'Change summary copied as Markdown.'; }
    catch { $('simerr').textContent = 'Clipboard blocked. Use POST /api/simulate/report instead.'; }
  }
});
document.addEventListener('change', e => { if (e.target.closest('#simf')) simBody(); });

(async () => {
  RULES = await api('/api/rules'); simFill();
  // A proposal can be shared as a link: #sim=fever_threshold_c:38.3,pain_red_from:8
  const m = location.hash.match(/^#sim=(.+)$/);
  if (m) for (const kv of decodeURIComponent(m[1]).split(',')) {
    const [k, v] = kv.split(':'); const el = $('simf').elements[k]; if (el && v != null) el.value = v;
  }
  simRun(); if (m) simBody();
  [st.patients, st.symptoms] = await Promise.all([api('/api/patients'), api('/api/symptoms')]);
  $('pt').innerHTML = st.patients.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.activated ? '' : ' (new)'}</option>`).join('');
  st.pid = st.patients[0].id;
  render(); loadQueue();
  setInterval(loadQueue, 30000);
})();
}
