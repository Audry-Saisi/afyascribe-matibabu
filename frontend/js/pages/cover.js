// MODULE 2 - COVER FOR A MISSED SHIFT
// Manager: "Who's Sick Today?" -> "Best Cover Options" -> 1-click "Assign Cover" -> SMS -> YES / NO.
// Staff:   my cover requests (YES / NO), my availability, "I'm sick" for my own shifts.
import { api } from '../api.js';
import { esc, fmtDate, modal, setBusy, toast } from '../ui.js';
import { refreshNotifications } from '../notifications.js';

const KES = (n) => `KES ${Number(n || 0).toLocaleString()}`;
const localToday = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const STEP_TITLE = {
  1: 'Not free (working, on leave, sick, resting or not available)',
  2: 'NOT qualified - will not be suggested',
  3: 'Would exceed max hours this week',
};

function statusBadge(sh) {
  if (!sh) return '';
  if (sh.status === 'uncovered') return '<span class="badge badge-red">UNCOVERED</span>';
  if (sh.status === 'cover_pending') return `<span class="badge badge-amber">Waiting for ${esc((sh.staff_name || '').split(' ')[0])} to reply</span>`;
  if (sh.status === 'covered') return `<span class="badge badge-green">&#10003; COVERED by ${esc(sh.staff_name || '')}</span>`;
  return `<span class="badge">${esc(sh.status)}</span>`;
}

function smsPopup(res, title = 'Cover request sent') {
  modal(`
    <div class="row between"><h2 style="margin:0">&#128241; ${esc(title)}</h2><button class="btn btn-ghost btn-sm" data-close>&#10005;</button></div>
    <p class="small muted">SMS to <b>${esc(res.staff_name)}</b> · ${esc(res.to || 'no phone')} · Demo: simulated SMS (also sent as an in-app notification).</p>
    ${res.override ? '<div class="alert-box alert-error small">&#9888; Assigned by manager override - this person is NOT fully qualified for this shift.</div>' : ''}
    <div class="phone-mock"><div class="phone-notch"></div><div class="phone-head">Matibabu</div>
      <div class="sms-bubble">${esc(res.sms)}</div><div class="phone-foot small">&#10003;&#10003; Delivered (simulated)</div></div>
    <p class="small" style="margin-top:.8rem">Overtime cost of this cover: <b>${KES(res.overtime_cost)}</b> (12 extra hours x overtime rate).</p>
    <div class="row" style="justify-content:flex-end"><button class="btn" data-close>OK</button></div>`);
}

// =================================================================== MANAGER VIEW
async function managerView(view, query) {
  let selectedShift = query.get('shift') ? Number(query.get('shift')) : null;
  let highlightNext = false;

  async function draw() {
    const d = await api.get('/api/staffing/dashboard');
    const s = d.stats;
    const sickShiftIds = new Set(d.sick_today.map((c) => c.shift && c.shift.id).filter(Boolean));
    const otherUncovered = d.uncovered.filter((u) => !sickShiftIds.has(u.id));
    if (!selectedShift) {
      const firstOpen = d.sick_today.find((c) => c.shift && c.shift.status === 'uncovered') || otherUncovered[0] && { shift: otherUncovered[0] };
      selectedShift = firstOpen ? firstOpen.shift.id : null;
    }
    view.innerHTML = `
      <div class="row between" style="margin-bottom:1rem">
        <div><h2 style="margin:0">Cover For A Missed Shift</h2><div class="muted">${new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}</div></div>
        <button class="btn btn-danger btn-lg" id="called-sick">&#129298; Staff Called Sick</button>
      </div>
      <div class="grid grid-stats">
        <div class="card stat ${s.sick_today ? 'alert' : ''}"><div class="num">${s.sick_today}</div><div class="lbl">Sick today</div></div>
        <div class="card stat ${s.uncovered ? 'alert' : ''}"><div class="num">${s.uncovered}</div><div class="lbl">Shifts uncovered today</div></div>
        <div class="card stat"><div class="num">${s.pending}</div><div class="lbl">Waiting for YES</div></div>
        <div class="card stat"><div class="num">${s.covered_week}</div><div class="lbl">Shifts covered this week</div></div>
        <div class="card stat"><div class="num" style="font-size:1.35rem">${KES(s.overtime_cost_week)}</div><div class="lbl">Overtime cost this week${s.overtime_pending ? ` (+${KES(s.overtime_pending)} pending)` : ''}</div></div>
        <div class="card stat"><div class="num">${s.on_shift_today}</div><div class="lbl">Staff on shift today</div></div>
      </div>
      ${d.fairness.length ? `<div class="alert-box alert-warn" style="margin-top:1rem"><b>&#9888; Fairness / burnout:</b><ul style="margin:.3rem 0 0 1.1rem;padding:0">
        ${d.fairness.map((f) => `<li>${esc(f.message)} <span class="small">(${f.overtime_hours} overtime hrs = ${KES(f.overtime_pay)})</span></li>`).join('')}</ul></div>` : ''}

      <div class="card sick-card" style="margin-top:1rem">
        <div class="card-title"><h2 style="margin:0">&#129298; Who's Sick Today?</h2><span class="small muted">${d.frequent_sick.map((f) => esc(f.message)).join(' · ')}</span></div>
        ${d.sick_today.map((c) => `
          <div class="sick-row ${c.shift && c.shift.id === selectedShift ? 'selected' : ''}">
            <div class="grow"><b>${esc(c.name)}</b> <span class="muted small">${esc(c.role_label)}</span>
              ${c.sick_this_month >= 3 ? `<span class="badge badge-red" title="Sick leave tracker">Sick ${c.sick_this_month}x this month</span>`
                : c.sick_this_month > 1 ? `<span class="badge badge-amber">Sick ${c.sick_this_month}x this month</span>` : ''}
              <div class="small">${c.shift ? `${esc(c.shift.label)} (${esc(c.shift.time)}) · ${esc(c.shift.ward)} - ${esc(c.shift.ward_info)}` : 'No shift'}
                · <i>${esc(c.reason || 'No reason given')}</i>
                ${c.has_note ? ` · <a href="#" data-note="${c.absence_id}">doctor's note</a>` : ''}</div></div>
            <div class="row">${statusBadge(c.shift)}
              ${c.shift && c.shift.status !== 'covered' ? `<button class="btn btn-sm ${c.shift.id === selectedShift ? '' : 'btn-secondary'}" data-pick="${c.shift.id}">Find cover</button>` : ''}</div>
          </div>`).join('') || '<div class="muted">Nobody has called in sick today. &#127881;</div>'}
        ${otherUncovered.length ? `<h3 style="margin-top:1rem">Other uncovered shifts</h3>${otherUncovered.map((u) => `
          <div class="sick-row ${u.id === selectedShift ? 'selected' : ''}"><div class="grow"><b>${esc(u.label)}</b> ${esc(u.ward)} · ${esc(u.role_label)} · ${fmtDate(u.date, false)}
            ${u.original_staff_name ? `<span class="small muted">(${esc(u.original_staff_name)} sick)</span>` : ''}</div>
            <div class="row">${statusBadge(u)}<button class="btn btn-sm btn-secondary" data-pick="${u.id}">Find cover</button></div></div>`).join('')}` : ''}
        ${d.pending.length ? `<h3 style="margin-top:1rem">Waiting for a reply</h3>${d.pending.map((p) => `
          <div class="sick-row"><div class="grow"><b>${esc(p.staff_name)}</b> asked to cover ${esc(p.label)} ${esc(p.ward)} (${fmtDate(p.date, false)})
            <div class="small muted">${esc(p.cover_request ? p.cover_request.sms_text : '')}</div></div>
            <div class="row"><span class="small muted">Demo - simulate reply:</span>
              <button class="btn btn-sm btn-success" data-yes="${p.cover_request && p.cover_request.id}">YES</button>
              <button class="btn btn-sm btn-danger" data-no="${p.cover_request && p.cover_request.id}">NO</button></div></div>`).join('')}` : ''}
      </div>
      <div id="cover-options"></div>`;

    view.querySelector('#called-sick').onclick = () => sickModal(true, async (shiftId) => { selectedShift = shiftId; await draw(); });
    view.querySelectorAll('[data-pick]').forEach((b) => b.onclick = () => { selectedShift = Number(b.dataset.pick); highlightNext = false; draw(); });
    view.querySelectorAll('[data-note]').forEach((a) => a.onclick = (e) => { e.preventDefault(); openNote(a.dataset.note); });
    view.querySelectorAll('[data-yes],[data-no]').forEach((b) => b.onclick = () => reply(b.dataset.yes || b.dataset.no, b.dataset.yes ? 'yes' : 'no'));
    if (selectedShift) await drawOptions();
  }

  async function reply(requestId, answer) {
    try {
      const r = await api.post(`/api/staffing/requests/${requestId}/respond`, { answer });
      if (r.status === 'accepted') toast('Staff replied YES - the shift is COVERED.', 'ok');
      else {
        toast(r.next_best.length ? `Staff replied NO. Next best: ${r.next_best[0].name} (${r.next_best[0].match_score}% match).` : 'Staff replied NO - nobody else qualified is free.', 'error');
        highlightNext = true;
      }
      refreshNotifications();
      await draw();
    } catch (e) { toast(e.message, 'error'); }
  }

  async function drawOptions() {
    const box = view.querySelector('#cover-options');
    let f;
    try { f = await api.get(`/api/staffing/cover/${selectedShift}`); } catch (e) { box.innerHTML = ''; return; }
    const sh = f.shift;
    const groups = { 1: [], 2: [], 3: [] };
    f.excluded.forEach((e) => groups[e.step].push(e));
    const notQualifiedOff = groups[2];
    box.innerHTML = `
      <div class="card" style="margin-top:1rem">
        <div class="card-title"><div><h2 style="margin:0">&#11088; Best Cover Options</h2>
          <div class="muted">${esc(sh.label)} ${esc(sh.time)} · <b>${esc(sh.ward)}</b> (${esc(sh.ward_info)}) · ${fmtDate(sh.date, false)}
          ${sh.original_staff_name ? ` · for ${esc(sh.original_staff_name)} (sick)` : ''}</div>
          <div class="small" style="margin-top:.3rem">Needs: ${f.required.map((q) => `<span class="qual req">${esc(q)}</span>`).join(' ')}</div></div>
          ${statusBadge(sh)}</div>
        ${sh.status === 'covered' ? `<div class="alert-box alert-ok">&#10003; This shift is covered by ${esc(sh.staff_name)}.</div>` : ''}
        ${sh.status === 'cover_pending' ? `<div class="alert-box alert-warn">Waiting for <b>${esc(sh.staff_name)}</b> to reply YES. You can assign someone else below (the first request will be cancelled).</div>` : ''}
        <p class="small muted">Ranked by: 1) qualification match, 2) fewest hours this week, 3) closest, 4) reliability. Only staff who are OFF, fully qualified and under max hours are shown.</p>
        <div class="cover-grid">${f.candidates.map((c, i) => `
          <div class="cover-card ${i === 0 ? 'best' : ''} ${i === 0 && highlightNext ? 'next-best' : ''}">
            <div class="row between"><span class="rank">#${c.rank}${i === 0 ? (highlightNext ? ' Next best' : ' Best') : ''}</span>
              <span class="match">${c.match_score}% Match</span></div>
            <div class="cc-name">${esc(c.name)}</div>
            <div class="small muted">${esc(c.role_label)} · ${c.years_experience} yrs experience</div>
            <div class="cc-why">&#10003; ${c.why.map(esc).join(', ')}</div>
            <div class="cc-quals">${c.qualifications.map((q) => `<span class="qual ${f.required.includes(q) ? 'req' : ''}">${esc(q)}</span>`).join(' ')}</div>
            <div class="cc-facts">
              <div><span class="muted small">Distance</span><b>${c.distance_km} km</b></div>
              <div><span class="muted small">Hours this week</span><b>${c.hours_week} / ${c.max_hours}</b>
                <div class="hours-bar"><div style="width:${Math.min(100, Math.round((c.hours_week / c.max_hours) * 100))}%"></div></div></div>
              <div><span class="muted small">Reliability</span><b>${c.reliability}%</b></div>
            </div>
            <div class="small">Overtime: 12 hrs x ${KES(Math.round(c.hourly_rate * 1.5))} = <b>${KES(c.overtime_cost)}</b></div>
            ${c.warnings.map((w) => `<div class="cc-warn">&#9888; ${esc(w)}</div>`).join('')}
            <button class="btn btn-success btn-lg assign-btn" data-assign="${c.staff_id}" ${sh.status === 'covered' ? 'disabled' : ''}>&#10003; Assign Cover</button>
          </div>`).join('') || `<div class="alert-box alert-error">No fully-qualified staff are free for this shift. Consider agency / locum cover, or use a manager override below.</div>`}
        </div>
        <details class="excluded" ${f.candidates.length ? '' : 'open'}>
          <summary>Not suggested (${f.excluded.length}) - see why</summary>
          ${[2, 3, 1].map((step) => groups[step].length ? `
            <h4 class="${step === 2 ? 'allergy' : ''}">Step ${step}: ${STEP_TITLE[step]} (${groups[step].length})</h4>
            <ul class="list-plain small">${groups[step].map((e) => `<li class="row between">
              <span><b>${esc(e.name)}</b> <span class="muted">${esc(e.role_label)}</span> - ${step === 2 ? `<span class="badge badge-red">${esc(e.reason)}</span>` : esc(e.reason)}</span>
              ${step === 2 && !e.wrong_role && sh.status !== 'covered' ? `<button class="btn btn-ghost btn-sm" data-override="${e.staff_id}" data-name="${esc(e.name)}" data-reason="${esc(e.reason)}">Override assign</button>` : ''}
            </li>`).join('')}</ul>` : '').join('')}
        </details>
      </div>`;
    box.querySelectorAll('[data-assign]').forEach((b) => b.onclick = () => assign(Number(b.dataset.assign), false, b));
    box.querySelectorAll('[data-override]').forEach((b) => b.onclick = () => {
      modal(`<h2 class="allergy">&#9888; Not fully qualified</h2>
        <p><b>${esc(b.dataset.name)}</b>: ${esc(b.dataset.reason)}.</p>
        <p class="small">Only assign if nobody qualified is available and patient safety allows (e.g. with supervision). This is recorded as a manager override.</p>
        <label class="checkbox"><input type="checkbox" id="ov-ok" /><span>I accept responsibility for this assignment.</span></label>
        <div class="row" style="justify-content:flex-end;margin-top:.8rem"><button class="btn btn-ghost" data-close>Cancel</button>
          <button class="btn btn-danger" id="ov-go">Assign anyway</button></div>`, (m, close) => {
        m.querySelector('#ov-go').onclick = () => {
          if (!m.querySelector('#ov-ok').checked) { toast('Tick the box to confirm the override.', 'error'); return; }
          close();
          assign(Number(b.dataset.override), true, b);
        };
      });
    });
    if (highlightNext) box.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function assign(staffId, override, btn) {
    setBusy(btn, true, 'Assigning...');
    try {
      const res = await api.post(`/api/staffing/cover/${selectedShift}/assign`, { staff_id: staffId, override });
      smsPopup(res);
      highlightNext = false;
      refreshNotifications();
      await draw();
    } catch (e) { toast(e.message, 'error'); setBusy(btn, false); }
  }

  await draw();
}

function openNote(absenceId) {
  import('../api.js').then(({ apiUrl }) => window.open(apiUrl(`/api/staffing/absences/${absenceId}/note`), '_blank'));
}

// "Staff Called Sick" (manager: anyone) / "I'm sick" (staff: themselves)
async function sickModal(isManager, onDone, preset = {}) {
  const [{ staff }, meta] = await Promise.all([isManager ? api.get('/api/staffing/staff') : Promise.resolve({ staff: [] }), api.get('/api/staffing/meta')]);
  const today = localToday();
  modal(`
    <div class="row between"><h2 style="margin:0">&#129298; ${isManager ? 'Staff Called Sick' : "I can't come - I'm sick"}</h2><button class="btn btn-ghost btn-sm" data-close>&#10005;</button></div>
    ${isManager ? `<div class="field"><label>Staff</label><select id="sk-staff"><option value="">Choose staff...</option>
      ${staff.map((p) => `<option value="${p.id}" data-ward="${esc(p.home_ward || '')}">${esc(p.full_name)} - ${esc(p.role_label)} (${esc(p.status_today)})</option>`).join('')}</select></div>` : ''}
    <div class="grid grid-3">
      <div class="field"><label>Date</label><input type="date" id="sk-date" value="${esc(preset.date || today)}" /></div>
      <div class="field"><label>Shift</label><select id="sk-shift">
        <option value="night" ${preset.shift_type === 'night' ? 'selected' : ''}>Night Shift (7pm - 7am)</option>
        <option value="day" ${preset.shift_type === 'day' ? 'selected' : ''}>Day Shift (7am - 7pm)</option></select></div>
      <div class="field"><label>Ward</label><select id="sk-ward">${meta.wards.map((w) => `<option ${preset.ward === w ? 'selected' : ''}>${esc(w)}</option>`).join('')}</select></div>
    </div>
    <div class="field"><label>Reason</label><input type="text" id="sk-reason" placeholder="e.g. Fever, malaria, family emergency" /></div>
    <div class="field"><label>Doctor's note (optional - photo or PDF)</label><input type="file" id="sk-note" accept="image/*,application/pdf" /></div>
    <p class="small muted">If the staff member has a shift at this date and time, it is marked SICK and becomes UNCOVERED. Otherwise an empty shift is created for the ward.</p>
    <div class="row" style="justify-content:flex-end"><button class="btn btn-ghost" data-close>Cancel</button>
      <button class="btn btn-danger" id="sk-go">${isManager ? 'Mark sick &amp; find cover' : 'Report sick'}</button></div>`, (m, close) => {
    const staffSel = m.querySelector('#sk-staff');
    if (staffSel) staffSel.onchange = () => {
      const w = staffSel.selectedOptions[0] && staffSel.selectedOptions[0].dataset.ward;
      if (w) m.querySelector('#sk-ward').value = w;
    };
    m.querySelector('#sk-go').onclick = async (e) => {
      const fd = new FormData();
      if (isManager) fd.append('staff_id', staffSel.value);
      fd.append('date', m.querySelector('#sk-date').value);
      fd.append('shift_type', m.querySelector('#sk-shift').value);
      fd.append('ward', m.querySelector('#sk-ward').value);
      fd.append('reason', m.querySelector('#sk-reason').value);
      const file = m.querySelector('#sk-note').files[0];
      if (file) fd.append('note', file, file.name);
      setBusy(e.currentTarget, true, 'Saving...');
      try {
        const r = await api.upload('/api/staffing/sick', fd);
        close();
        toast(`Sick leave logged (${r.sick_this_month}x this month). ${isManager ? 'Showing the best cover options...' : 'Your manager has been notified.'}`, 'ok');
        refreshNotifications();
        await onDone(r.shift_id);
      } catch (err) { toast(err.message, 'error'); setBusy(e.currentTarget, false); }
    };
  });
}

// =================================================================== STAFF VIEW
async function staffView(view) {
  async function draw() {
    const { staff: me, shifts, requests } = await api.get('/api/staffing/me');
    if (!me) {
      view.innerHTML = '<div class="card muted">Your login is not linked to a staff record. Ask the manager to add you to the staff database.</div>';
      return;
    }
    const pending = requests.filter((r) => r.status === 'pending');
    const past = requests.filter((r) => r.status !== 'pending');
    const today = localToday();
    view.innerHTML = `
      <div class="split">
        <div>
          <div class="card">
            <div class="card-title"><h2 style="margin:0">&#128276; Cover requests for you</h2><span class="badge ${pending.length ? 'badge-red' : 'badge-grey'}">${pending.length} waiting</span></div>
            ${pending.map((r) => `
              <div class="request-card">
                <div><b>${esc(r.shift.label)} ${esc(r.shift.time)}</b> · ${esc(r.shift.ward)} · ${fmtDate(r.shift.date, false)}</div>
                <div class="sms-bubble" style="margin:.5rem 0">${esc(r.sms_text)}</div>
                <div class="small muted">Overtime pay for this shift: ${KES(r.overtime_cost)}</div>
                <div class="grid grid-2" style="margin-top:.6rem">
                  <button class="btn btn-success btn-lg" data-yes="${r.id}">&#10003; YES, I'll cover</button>
                  <button class="btn btn-danger btn-lg" data-no="${r.id}">&#10007; NO, I can't</button></div>
              </div>`).join('') || '<p class="muted">No cover requests right now.</p>'}
            ${past.length ? `<h3 style="margin-top:1rem">Earlier requests</h3><ul class="list-plain small">${past.map((r) => `<li>${esc(r.shift ? `${r.shift.label} ${r.shift.ward} ${fmtDate(r.shift.date, false)}` : '')}
              - <span class="badge ${r.status === 'accepted' ? 'badge-green' : 'badge-grey'}">${esc(r.status)}</span></li>`).join('')}</ul>` : ''}
          </div>
          <div class="card">
            <div class="card-title"><h2 style="margin:0">My shifts</h2><a href="#/roster">Full roster &rarr;</a></div>
            <ul class="list-plain">${shifts.map((sh) => {
              const mine = sh.staff_id === me.id;
              return `<li class="row between"><span><b>${fmtDate(sh.date, false)}</b> · ${esc(sh.label)} ${esc(sh.time)} · ${esc(sh.ward)}
                ${sh.is_cover && mine ? '<span class="badge badge-green">COVER</span>' : ''}
                ${!mine ? '<span class="badge badge-red">You reported sick</span>' : ''}</span>
                ${mine && sh.date >= today && sh.status !== 'cover_pending' ? `<button class="btn btn-ghost btn-sm" data-sick="${sh.id}" data-date="${sh.date}" data-type="${sh.shift_type}" data-ward="${esc(sh.ward)}">&#129298; I'm sick</button>` : ''}</li>`;
            }).join('') || '<li class="muted">No upcoming shifts.</li>'}</ul>
          </div>
        </div>
        <div>
          <div class="card">
            <h2>My availability</h2>
            <label class="toggle"><input type="checkbox" id="avail" ${me.available_for_cover ? 'checked' : ''} />
              <span class="toggle-ui"></span><b id="avail-label">${me.available_for_cover ? 'Available to cover' : 'Not available'}</b></label>
            <p class="small muted">When "Available", your manager can ask you to cover shifts that match your qualifications.</p>
            <ul class="list-plain small">
              <li>Role: <b>${esc(me.role_label)}</b></li>
              <li>Qualifications: ${me.qualifications.map((q) => `<span class="qual">${esc(q)}</span>`).join(' ')}</li>
              <li>Hours this week: <b>${me.hours_week} / ${me.max_hours_week}</b></li>
              <li>Sick days this month: <b>${me.sick_this_month}</b></li>
            </ul>
            <button class="btn btn-danger" id="sick-any" style="width:100%">&#129298; Report sick</button>
          </div>
        </div>
      </div>`;
    view.querySelectorAll('[data-yes],[data-no]').forEach((b) => b.onclick = async () => {
      try {
        const r = await api.post(`/api/staffing/requests/${b.dataset.yes || b.dataset.no}/respond`, { answer: b.dataset.yes ? 'yes' : 'no' });
        toast(r.status === 'accepted' ? 'Thank you! You are confirmed for this shift. Asante!' : 'OK - your manager will ask someone else.', 'ok');
        refreshNotifications();
        draw();
      } catch (e) { toast(e.message, 'error'); }
    });
    view.querySelector('#avail').onchange = async (e) => {
      try {
        await api.put(`/api/staffing/staff/${me.id}`, { available_for_cover: e.target.checked });
        view.querySelector('#avail-label').textContent = e.target.checked ? 'Available to cover' : 'Not available';
        toast('Availability updated.', 'ok');
      } catch (err) { toast(err.message, 'error'); }
    };
    view.querySelectorAll('[data-sick]').forEach((b) => b.onclick = () =>
      sickModal(false, draw, { date: b.dataset.date, shift_type: b.dataset.type, ward: b.dataset.ward }));
    view.querySelector('#sick-any').onclick = () => sickModal(false, draw, { ward: me.home_ward });
  }
  await draw();
}

export async function render(view, { query, state }) {
  const isManager = ['manager', 'admin'].includes(state.user.role);
  if (isManager) await managerView(view, query); else await staffView(view);
  const timer = setInterval(() => {
    // refresh when a reply arrives (bell polling also notifies)
    if (!document.querySelector('.modal-backdrop') && !document.hidden && isManager) {
      api.get('/api/staffing/dashboard').then((d) => {
        const el = view.querySelector('.stat .num');
        if (el && Number(el.textContent) !== d.stats.sick_today) managerView(view, query);
      }).catch(() => {});
    }
  }, 20000);
  return () => clearInterval(timer);
}
