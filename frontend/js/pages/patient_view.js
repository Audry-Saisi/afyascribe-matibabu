// PATIENT COPY: big, simple summary to show or print for the patient.
import { api } from '../api.js';
import { esc, fmtDate } from '../ui.js';

export async function render(view, { params }) {
  const id = Number(params[0]);
  const d = await api.get(`/api/encounters/${id}/patient-view`);
  document.body.classList.add('fullscreen');
  view.innerHTML = `
    <div class="patient-view stack">
      <div class="row no-print" style="justify-content:space-between">
        <a class="btn btn-ghost" href="#/review/${id}">&larr; Back to note</a>
        <button class="btn" id="print">&#128424; Print</button>
      </div>
      <div class="pv-header">
        <img src="images/logo.png" alt="AfyaScribe Matibabu" class="pv-logo" />
        <h2 style="margin:0">${esc(d.patient_name)}</h2>
        <div>${esc(d.patient_code)} · ${fmtDate(d.date, false)} · ${esc(d.doctor_name)}</div>
      </div>
      <div class="card"><h2>Your visit summary / Muhtasari wa ziara</h2><div class="pre">${esc(d.summary || '')}</div></div>
      <div class="card"><h2>&#128138; Your medicines / Dawa zako</h2><div class="pre">${esc(d.medicines || 'No medicines prescribed.')}</div></div>
      ${d.letter ? `<div class="card"><h2>Letter</h2><div class="pre">${esc(d.letter)}</div></div>` : ''}
      <p class="small muted" style="text-align:center">${esc(d.app_name)} · Confirmed by your clinician</p>
    </div>`;
  view.querySelector('#print').onclick = () => window.print();
  return () => document.body.classList.remove('fullscreen');
}
