// PHARMACY QUEUE: prescriptions arrive here instantly when a doctor APPROVES a note.
import { api } from '../api.js';
import { esc, fmtDate, toast } from '../ui.js';

export async function render(view, { state }) {
  const canDispense = ['pharmacist', 'admin'].includes(state.user.role);
  let status = 'pending';
  let lastCount = null;

  const draw = async () => {
    const { prescriptions } = await api.get(`/api/pharmacy?status=${status}`);
    if (status === 'pending' && lastCount !== null && prescriptions.length > lastCount) toast('New prescription received.', 'ok');
    if (status === 'pending') lastCount = prescriptions.length;
    view.innerHTML = `
      <div class="card">
        <div class="row between">
          <div class="tabs" style="margin:0;border:none">
            <button class="tab ${status === 'pending' ? 'active' : ''}" data-s="pending">Pending</button>
            <button class="tab ${status === 'dispensed' ? 'active' : ''}" data-s="dispensed">Dispensed</button>
          </div>
          <span class="small muted">${canDispense ? 'All approved prescriptions' : 'Prescriptions you sent'} · refreshes every 15 s</span>
        </div>
      </div>
      ${prescriptions.map((r) => `
        <div class="card rx-card ${r.status}">
          <div class="row between">
            <div><b>${esc(r.patient_name)}</b> <span class="badge mono">${esc(r.patient_code)}</span>
              <div class="small muted">From ${esc(r.doctor_name)} · ${fmtDate(r.created_at)} · ICD-10: ${esc(r.icd_codes || '-')} · ${esc(r.phone || '')}</div></div>
            <span class="badge ${r.status === 'pending' ? '' : 'badge-green'}">${esc(r.status)}</span>
          </div>
          <div class="small" style="margin:.4rem 0">Allergies: <span class="${r.allergies && r.allergies !== 'NKDA' ? 'allergy' : ''}">${esc(r.allergies || 'not recorded')}</span></div>
          <div class="pre">${esc(r.items_text)}</div>
          ${r.status === 'pending' && canDispense ? `
            <div class="row" style="margin-top:.6rem"><input type="text" placeholder="Pharmacist note (optional)" data-note="${r.id}" class="grow" />
              <button class="btn btn-success" data-dispense="${r.id}">&#10003; Mark dispensed</button></div>` : ''}
          ${r.status === 'dispensed' ? `<div class="small muted" style="margin-top:.4rem">Dispensed ${fmtDate(r.dispensed_at)} ${r.pharmacist_note ? '· ' + esc(r.pharmacist_note) : ''}</div>` : ''}
        </div>`).join('') || `<div class="card muted">No ${status} prescriptions.</div>`}`;

    view.querySelectorAll('[data-s]').forEach((b) => b.onclick = () => { status = b.dataset.s; draw(); });
    view.querySelectorAll('[data-dispense]').forEach((b) => b.onclick = async () => {
      const note = view.querySelector(`[data-note="${b.dataset.dispense}"]`).value;
      try { await api.post(`/api/pharmacy/${b.dataset.dispense}/dispense`, { note }); toast('Marked as dispensed.', 'ok'); lastCount = null; draw(); }
      catch (e) { toast(e.message, 'error'); }
    });
  };
  await draw();
  const timer = setInterval(() => { if (!document.hidden) draw().catch(() => {}); }, 15000);
  return () => clearInterval(timer);
}
