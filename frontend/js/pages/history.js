// PATIENT HISTORY: search your past files by Patient ID / name, date, status and triage.
import { api } from '../api.js';
import { debounce, esc, fmtDate, statusBadge, triageBadge } from '../ui.js';
import { openScanner } from '../qr_scan.js';

export async function render(view, { query, state }) {
  view.innerHTML = `
    <div class="card">
      <div class="grid grid-3">
        <div class="field"><label>Patient ID, name or national ID</label><input type="search" id="q" placeholder="e.g. AFY-000012" value="${esc(query.get('q') || '')}" /></div>
        <div class="field"><label>From date</label><input type="date" id="from" /></div>
        <div class="field"><label>To date</label><input type="date" id="to" /></div>
      </div>
      <div class="row">
        <select id="status" style="width:auto">
          <option value="">All statuses</option>
          <option value="unconfirmed">Unconfirmed (draft / needs fix)</option>
          <option value="approved">Approved</option>
          <option value="failed">Failed</option>
        </select>
        <select id="triage" style="width:auto">
          <option value="">All triage</option>
          <option value="RED">RED - emergency</option>
          <option value="YELLOW">YELLOW - see soon</option>
          <option value="GREEN">GREEN - routine</option>
        </select>
        <button class="btn btn-secondary btn-sm" id="scan">&#128247; Scan patient QR</button>
        <span class="small muted">${state.user.role === 'admin' ? 'Admin: showing all clinicians' : 'Showing only YOUR encounters'}</span>
      </div>
    </div>
    <div class="card"><div class="table-wrap"><table class="table">
      <thead><tr><th>Date</th><th>Patient ID</th><th>Patient</th><th>Urgency</th><th>Doctor</th><th>Diagnosis code</th><th>Prescription</th><th>Status</th></tr></thead>
      <tbody id="rows"><tr><td colspan="8" class="muted">Loading...</td></tr></tbody></table></div></div>`;
  const $ = (s) => view.querySelector(s);
  if (query.get('status')) $('#status').value = query.get('status');
  if (query.get('triage')) $('#triage').value = query.get('triage');
  $('#scan').onclick = openScanner;

  const load = async () => {
    const p = new URLSearchParams({ q: $('#q').value, date_from: $('#from').value, date_to: $('#to').value,
      status: $('#status').value, triage: $('#triage').value });
    const { encounters } = await api.get(`/api/encounters?${p}`);
    $('#rows').innerHTML = encounters.map((e) => `
      <tr class="clickable" data-id="${e.id}">
        <td>${fmtDate(e.created_at)}</td><td class="mono">${esc(e.patient_code)}</td>
        <td><a href="#/profile/${e.patient_id}" class="plink">${esc(e.patient_name)}</a></td>
        <td>${triageBadge(e.triage_level, true)}</td>
        <td>${esc(e.doctor_name)}</td><td class="mono">${esc(e.icd_codes || '')}</td>
        <td class="small">${esc((e.prescription_text || '').split('\n')[0])}${(e.prescription_text || '').includes('\n') ? ' ...' : ''}</td>
        <td>${statusBadge(e.status)}</td></tr>`).join('') || '<tr><td colspan="8" class="muted">No matching files.</td></tr>';
    view.querySelectorAll('tr[data-id]').forEach((tr) => tr.onclick = (ev) => {
      if (ev.target.closest('.plink')) return;
      location.hash = `#/review/${tr.dataset.id}`;
    });
  };
  const loadSoon = debounce(load, 300);
  ['#q', '#from', '#to', '#status', '#triage'].forEach((s) => $(s).addEventListener(s === '#q' ? 'input' : 'change', loadSoon));
  await load();
}
