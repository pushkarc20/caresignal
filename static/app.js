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

(async () => {
  [st.patients, st.symptoms] = await Promise.all([api('/api/patients'), api('/api/symptoms')]);
  $('pt').innerHTML = st.patients.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.activated ? '' : ' (new)'}</option>`).join('');
  st.pid = st.patients[0].id;
  render(); loadQueue();
  setInterval(loadQueue, 30000);
})();
}
