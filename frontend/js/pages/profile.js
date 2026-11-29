// PATIENT PROFILE: demographics, unique QR code (printable card), and this clinician's visit history.
import { api, apiUrl } from '../api.js';
import { esc, fmtDate, statusBadge, triageBadge } from '../ui.js';
import { openScanner } from '../qr_scan.js';

function age(dob) {
  if (!dob) return '';
  const d = new Date(dob), t = new Date();
  let a = t.getFullYear() - d.getFullYear();
  if (t < new Date(t.getFullYear(), d.getMonth(), d.getDate())) a--;
  return isNaN(a) ? '' : `${a} yrs`;
}

export async function render(view, { params }) {
  const id = Number(params[0]);
  const { patient: p, encounters } = await api.get(`/api/patients/${id}`);
  const red = encounters.filter((e) => e.triage_level === 'RED').length;
  view.innerHTML = `
    <div class="split">
      <div>
        <div class="card">
          <div class="row between">
            <div><h2 style="margin:0">${esc(p.full_name)}</h2>
              <div class="muted">${esc(p.patient_code)} · ${esc(p.sex || '')} · ${age(p.dob)} (DOB ${esc(p.dob || '?')})</div></div>
            <div class="row no-print">
              <button class="btn btn-ghost btn-sm" id="scan">&#128247; Scan another QR</button>
              <a class="btn" href="#/visit?patient=${p.id}">&#127908; Start visit</a>
            </div>
          </div>
          <div class="grid grid-2" style="margin-top:1rem">
            <div><label>Phone</label>${esc(p.phone || '-')}</div>
            <div><label>National ID</label>${esc(p.national_id || '-')}</div>
            <div><label>County</label>${esc(p.county || '-')}</div>
            <div><label>Allergies</label><span class="${p.allergies && p.allergies !== 'NKDA' ? 'allergy' : ''}">${esc(p.allergies || 'not recorded')}</span></div>
          </div>
        </div>
        <div class="card">
          <div class="card-title"><h2 style="margin:0">Visit history</h2>
            <span class="small muted">${encounters.length} visit(s) with you${red ? ` · <span class="allergy">${red} urgent</span>` : ''}</span></div>
          <div class="table-wrap"><table class="table">
            <thead><tr><th>Date</th><th>Urgency</th><th>Diagnosis code</th><th>Prescription</th><th>Status</th></tr></thead>
            <tbody>${encounters.map((e) => `<tr class="clickable" data-id="${e.id}">
              <td>${fmtDate(e.created_at)}</td><td>${triageBadge(e.triage_level, true)}</td><td class="mono">${esc(e.icd_codes || '')}</td>
              <td class="small">${esc((e.prescription_text || '').split('\n')[0])}</td><td>${statusBadge(e.status)}</td></tr>`).join('')
              || '<tr><td colspan="5" class="muted">No visits with you yet.</td></tr>'}</tbody></table></div>
        </div>
      </div>
      <div class="card qr-card">
        <img src="images/logo.png" alt="AfyaScribe Matibabu" class="qr-logo" />
        <h2>Patient QR code</h2>
        <img src="${apiUrl(`/api/patients/${p.id}/qr.svg`)}" alt="QR code for ${esc(p.patient_code)}" class="qr-img" />
        <div class="qr-name">${esc(p.full_name)}</div>
        <div class="mono">${esc(p.patient_code)}</div>
        <p class="small muted no-print">Print this card for the patient. Scanning it opens this profile and history instantly.</p>
        <button class="btn btn-secondary no-print" id="print-qr" style="width:100%">&#128424; Print QR card</button>
      </div>
    </div>`;
  view.querySelectorAll('tr[data-id]').forEach((tr) => tr.addEventListener('click', () => { location.hash = `#/review/${tr.dataset.id}`; }));
  view.querySelector('#scan').onclick = openScanner;
  view.querySelector('#print-qr').onclick = () => window.print();
}
