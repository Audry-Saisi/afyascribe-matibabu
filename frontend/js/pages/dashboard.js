// ANALYTICS DASHBOARD: today/week, unconfirmed (RED), urgent referrals, triage counts,
// most common diagnosis, average visit time, 1 bar chart + 1 pie (donut) chart.
// Charts are plain SVG (no internet / chart library needed).
import { api } from '../api.js';
import { esc, fmtDate, statusBadge, triageBadge } from '../ui.js';
import { openScanner } from '../qr_scan.js';

const TRIAGE = [
  { key: 'RED', label: 'Emergency', color: 'var(--red)', icon: '&#9888;' },
  { key: 'YELLOW', label: 'See soon', color: '#d9a400', icon: '&#9650;' },
  { key: 'GREEN', label: 'Routine', color: 'var(--green)', icon: '&#10003;' },
];

function barChart(perDay) {
  const W = 520, H = 220, padL = 32, padB = 26, padT = 14, padR = 8;
  const max = Math.max(4, ...perDay.map((d) => d.count));
  const step = Math.ceil(max / 4);
  const top = step * 4;
  const plotW = W - padL - padR, plotH = H - padT - padB;
  const slot = plotW / perDay.length, bw = Math.min(42, slot - 10);
  const y = (v) => padT + plotH - (v / top) * plotH;
  const grid = [0, 1, 2, 3, 4].map((i) => {
    const v = i * step;
    return `<line x1="${padL}" x2="${W - padR}" y1="${y(v)}" y2="${y(v)}" class="grid-line"/>
      <text x="${padL - 6}" y="${y(v) + 4}" class="axis-text" text-anchor="end">${v}</text>`;
  }).join('');
  const bars = perDay.map((d, i) => {
    const x = padL + i * slot + (slot - bw) / 2;
    const h = Math.max(0, y(0) - y(d.count));
    const r = Math.min(4, h / 2);
    const isToday = i === perDay.length - 1;
    const path = h > 0
      ? `M${x},${y(0)} V${y(d.count) + r} Q${x},${y(d.count)} ${x + r},${y(d.count)} H${x + bw - r} Q${x + bw},${y(d.count)} ${x + bw},${y(d.count) + r} V${y(0)} Z`
      : '';
    return `<g class="bar-g" data-tip="${esc(d.label)} ${esc(d.date)}: ${d.count} patient${d.count === 1 ? '' : 's'}">
      <rect x="${padL + i * slot}" y="${padT}" width="${slot}" height="${plotH}" fill="transparent"/>
      <path d="${path}" class="bar ${isToday ? 'bar-today' : ''}"/>
      ${isToday && d.count ? `<text x="${x + bw / 2}" y="${y(d.count) - 5}" class="bar-label" text-anchor="middle">${d.count}</text>` : ''}
      <text x="${x + bw / 2}" y="${H - 8}" class="axis-text ${isToday ? 'axis-strong' : ''}" text-anchor="middle">${isToday ? 'Today' : esc(d.label)}</text></g>`;
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="Patients seen per day, last 7 days">${grid}
    <line x1="${padL}" x2="${W - padR}" y1="${y(0)}" y2="${y(0)}" class="base-line"/>${bars}</svg>`;
}

function donut(counts) {
  const total = TRIAGE.reduce((s, t) => s + counts[t.key], 0);
  const R = 80, r = 50, C = 100;
  if (!total) return '<div class="muted small" style="padding:2rem 0;text-align:center">No visits this week yet.</div>';
  let a0 = -Math.PI / 2;
  const arcs = TRIAGE.filter((t) => counts[t.key] > 0).map((t) => {
    const frac = counts[t.key] / total;
    const a1 = a0 + frac * Math.PI * 2;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    const p = (rad, ang) => `${C + rad * Math.cos(ang)},${C + rad * Math.sin(ang)}`;
    const d = frac >= 0.9999
      ? `M${C - R},${C} A${R},${R} 0 1 1 ${C + R},${C} A${R},${R} 0 1 1 ${C - R},${C} M${C - r},${C} A${r},${r} 0 1 0 ${C + r},${C} A${r},${r} 0 1 0 ${C - r},${C} Z`
      : `M${p(R, a0)} A${R},${R} 0 ${large} 1 ${p(R, a1)} L${p(r, a1)} A${r},${r} 0 ${large} 0 ${p(r, a0)} Z`;
    a0 = a1;
    return `<path d="${d}" fill="${t.color}" class="slice" fill-rule="evenodd"
      data-tip="${t.key} - ${t.label}: ${counts[t.key]} (${Math.round(frac * 100)}%)"/>`;
  }).join('');
  return `<svg viewBox="0 0 200 200" class="donut-svg" role="img" aria-label="Triage mix this week">${arcs}
    <text x="100" y="98" text-anchor="middle" class="donut-num">${total}</text>
    <text x="100" y="118" text-anchor="middle" class="axis-text">visits</text></svg>`;
}

function wireTooltips(root) {
  const tip = root.querySelector('#chart-tip');
  root.querySelectorAll('[data-tip]').forEach((el) => {
    el.addEventListener('mousemove', (e) => {
      tip.hidden = false;
      tip.textContent = el.dataset.tip;
      const box = root.getBoundingClientRect();
      tip.style.left = `${e.clientX - box.left + 12}px`;
      tip.style.top = `${e.clientY - box.top - 30}px`;
      el.classList.add('hover');
    });
    el.addEventListener('mouseleave', () => { tip.hidden = true; el.classList.remove('hover'); });
    el.addEventListener('click', () => { tip.hidden = false; tip.textContent = el.dataset.tip; });  // tap on phones
  });
}

export async function render(view, { state }) {
  const data = await api.get('/api/dashboard');
  // tolerate an older server that does not send the analytics fields yet
  const stats = { today: 0, week: 0, unconfirmed: 0, urgent_today: 0, urgent_week: 0, avg_visit_minutes: null, ...data.stats };
  stats.triage_week = stats.triage_week || { RED: 0, YELLOW: 0, GREEN: 0 };
  stats.triage_today = stats.triage_today || { RED: 0, YELLOW: 0, GREEN: 0 };
  const perDay = data.per_day || [];
  const topDx = data.top_diagnoses || [];
  const recent = data.recent || [];
  const u = state.user;
  const title = /^(dr|nurse|pharm)/i.test(u.full_name) ? u.full_name : `Dr. ${u.full_name}`;
  const tw = stats.triage_week, tt = stats.triage_today;
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
  view.innerHTML = `
    <div class="row between" style="margin-bottom:1rem">
      <div><h2 style="margin:0">Habari, ${esc(title)}</h2>
        <div class="muted">${new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}</div></div>
      <div class="row"><button class="btn btn-secondary" id="scan-qr">&#128247; Scan QR</button>
        <a href="#/visit" class="btn btn-lg">&#127908; Start Visit</a></div>
    </div>
    <div class="headline card">
      <b>${esc(title)}</b>, you saw <b>${plural(stats.today, 'patient')}</b> today,
      <span class="${stats.unconfirmed ? 'allergy' : ''}"><b>${plural(stats.unconfirmed, 'unconfirmed note')}</b></span>,
      <span class="${stats.urgent_today ? 'allergy' : ''}"><b>${plural(stats.urgent_today, 'urgent referral')}</b></span>.
      ${stats.unconfirmed ? ' <a href="#/history?status=unconfirmed">Review now &rarr;</a>' : ''}
    </div>
    <div class="grid grid-stats" style="margin-top:1rem">
      <div class="card stat"><div class="num">${stats.today}</div><div class="lbl">Patients today</div></div>
      <div class="card stat"><div class="num">${stats.week}</div><div class="lbl">Patients this week</div></div>
      <a href="#/history?status=unconfirmed" class="card stat ${stats.unconfirmed ? 'alert' : ''}" style="text-decoration:none;color:inherit">
        <div class="num">${stats.unconfirmed}</div><div class="lbl">Unconfirmed notes</div></a>
      <a href="#/history?triage=RED" class="card stat ${stats.urgent_week ? 'alert' : ''}" style="text-decoration:none;color:inherit">
        <div class="num">${stats.urgent_today}</div><div class="lbl">Urgent referrals today (${stats.urgent_week} this week)</div></a>
      <div class="card stat"><div class="num" style="font-size:1.25rem">${topDx[0] ? esc(topDx[0].name) : '-'}</div>
        <div class="lbl">Most common diagnosis (30 days)${topDx[0] ? ` · ${topDx[0].count}` : ''}</div></div>
      <div class="card stat"><div class="num">${stats.avg_visit_minutes ?? '-'}<span style="font-size:1rem"> min</span></div>
        <div class="lbl">Average time per visit</div></div>
    </div>

    <div class="card" style="margin-top:1rem">
      <div class="card-title"><h2 style="margin:0">Triage today</h2><span class="small muted">This week: ${tw.RED} red · ${tw.YELLOW} yellow · ${tw.GREEN} green</span></div>
      <div class="grid grid-3">${TRIAGE.map((t) => `
        <a href="#/history?triage=${t.key}" class="triage-tile triage-tile-${t.key}">
          <span class="tt-num">${tt[t.key]}</span><span>${t.icon} ${t.key}<br/><span class="small">${t.label}</span></span></a>`).join('')}</div>
    </div>

    <div class="grid grid-2 chart-area" style="margin-top:1rem;position:relative">
      <div class="card">
        <h3>Patients seen per day (last 7 days)</h3>
        ${barChart(perDay)}
      </div>
      <div class="card">
        <h3>Triage mix this week</h3>
        <div class="donut-wrap">${donut(tw)}
          <ul class="legend-list">${TRIAGE.map((t) => `<li><span class="sw" style="background:${t.color}"></span>${t.icon} ${t.key} - ${t.label}<b>${tw[t.key]}</b></li>`).join('')}</ul>
        </div>
      </div>
      <div id="chart-tip" class="chart-tip" hidden></div>
    </div>
    <details class="card small"><summary>Show chart data as a table</summary>
      <table class="table" style="margin-top:.5rem"><thead><tr><th>Day</th><th>Patients</th></tr></thead>
        <tbody>${perDay.map((d) => `<tr><td>${esc(d.label)} ${esc(d.date)}</td><td>${d.count}</td></tr>`).join('')}</tbody></table>
      <table class="table" style="margin-top:.5rem"><thead><tr><th>Top diagnoses (30 days)</th><th>Visits</th></tr></thead>
        <tbody>${topDx.map((d) => `<tr><td>${esc(d.name)} <span class="mono muted">${esc(d.code)}</span></td><td>${d.count}</td></tr>`).join('') || '<tr><td colspan="2">-</td></tr>'}</tbody></table>
    </details>

    <div class="card">
      <div class="card-title"><h2 style="margin:0">Recent visits</h2><a href="#/history">See all</a></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>Patient</th><th>ID</th><th>Date</th><th>Urgency</th><th>Diagnosis code</th><th>Status</th></tr></thead>
        <tbody>${recent.map((e) => `
          <tr class="clickable" data-id="${e.id}">
            <td>${esc(e.patient_name)}</td><td class="mono">${esc(e.patient_code)}</td>
            <td>${fmtDate(e.created_at)}</td><td>${triageBadge(e.triage_level, true)}</td><td class="mono">${esc(e.icd_codes || '')}</td><td>${statusBadge(e.status)}</td>
          </tr>`).join('') || '<tr><td colspan="6" class="muted">No visits yet. Click "Start Visit".</td></tr>'}
        </tbody></table></div>
    </div>`;
  view.querySelectorAll('tr[data-id]').forEach((tr) => tr.addEventListener('click', () => { location.hash = `#/review/${tr.dataset.id}`; }));
  view.querySelector('#scan-qr').onclick = openScanner;
  wireTooltips(view.querySelector('.chart-area'));
}
