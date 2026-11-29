// STAFF ROSTER (Module 2)
// Manager: weekly grid (Mon-Sun x Day/Night x Ward 1, 2, 3, Pharmacy, Lab) - create / edit / delete shifts,
//          see who is ON, OFF, ON LEAVE, SICK; plus the Staff Database.
// Staff:   only their own shifts.
import { api } from '../api.js';
import { confirmBox, esc, fmtDate, modal, toast } from '../ui.js';

const ROLE_ICON = { nurse: '&#129658;', doctor: '&#129658;&#8205;', clinical_officer: '&#129658;', pharmacist: '&#128138;', lab_tech: '&#129514;' };
// local date (not UTC) - Kenya is UTC+3, so toISOString() alone would be "yesterday" before 3am
const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const shortName = (n) => (n || '').replace(/^(Dr\.|Nurse|Pharm\.)\s+/, '').split(' ').slice(0, 2).join(' ');

function chip(sh) {
  if (sh.status === 'uncovered') {
    return `<button class="rchip r-uncovered" data-shift="${sh.id}" title="Uncovered - click to find cover">
      <span class="badge badge-red">UNCOVERED</span> ${sh.original_staff_name ? `<s>${esc(shortName(sh.original_staff_name))}</s> sick` : esc(sh.role_label)}</button>`;
  }
  const cls = sh.status === 'cover_pending' ? 'r-pending' : sh.is_cover ? 'r-cover' : 'r-on';
  const tag = sh.status === 'cover_pending' ? ' &#8987;' : sh.is_cover ? ' <b>COVER</b>' : '';
  return `<button class="rchip ${cls}" data-shift="${sh.id}" title="${esc(sh.staff_name || '')} - ${esc(sh.role_label)}${sh.original_staff_name ? ` (covering ${esc(sh.original_staff_name)})` : ''}">
    ${esc(shortName(sh.staff_name))}<span class="rrole">${esc(sh.role_label)}</span>${tag}</button>`;
}

async function managerRoster(view, query) {
  let week = query.get('week') || iso(new Date());
  let tab = 'roster';
  const meta = await api.get('/api/staffing/meta');

  async function draw() {
    if (tab === 'staff') return drawStaff();
    const r = await api.get(`/api/staffing/roster?week=${week}`);
    const byCell = {};
    r.shifts.forEach((s) => { (byCell[`${s.ward}|${s.shift_type}|${s.date}`] ||= []).push(s); });
    const leave = r.absences.filter((a) => a.kind === 'leave');
    const sick = r.absences.filter((a) => a.kind === 'sick');
    view.innerHTML = `
      ${tabs()}
      <div class="card">
        <div class="row between">
          <div class="row"><button class="btn btn-ghost btn-sm" id="prev">&larr; Prev</button>
            <button class="btn btn-ghost btn-sm" id="this">This week</button>
            <button class="btn btn-ghost btn-sm" id="next">Next &rarr;</button>
            <b>Week of ${fmtDate(r.week_start, false)}</b></div>
          <div class="legend roster-legend"><span class="lg r-on">ON shift</span><span class="lg r-cover">Cover</span>
            <span class="lg r-pending">Waiting YES</span><span class="lg r-uncovered">Uncovered / sick</span></div>
        </div>
        <div class="table-wrap" style="margin-top:.8rem"><table class="roster-table">
          <thead><tr><th>Ward / shift</th>${r.days.map((d) => `<th class="${d.is_today ? 'today' : ''}">${d.label}<br/><span class="small">${d.day}</span></th>`).join('')}</tr></thead>
          <tbody>${r.wards.map((w) => r.shift_types.map((t) => `<tr>
            <th class="rlabel"><b>${esc(w)}</b><br/><span class="small muted">${esc(r.ward_info[w])} · ${t === 'day' ? '&#9728; Day 7am-7pm' : '&#127769; Night 7pm-7am'}</span></th>
            ${r.days.map((d) => `<td class="${d.is_today ? 'today' : ''}">
              ${(byCell[`${w}|${t}|${d.date}`] || []).map(chip).join('')}
              <button class="radd" data-add="${w}|${t}|${d.date}" title="Add shift">+</button></td>`).join('')}
          </tr>`).join('')).join('')}</tbody></table></div>
      </div>
      <div class="grid grid-2">
        <div class="card"><h3>&#127958; On leave this week</h3><ul class="list-plain small">${leave.map((a) => `<li><b>${esc(a.full_name)}</b> - ${esc(a.reason || 'Leave')} (${fmtDate(a.date_from, false)} - ${fmtDate(a.date_to, false)})</li>`).join('') || '<li class="muted">Nobody</li>'}</ul></div>
        <div class="card"><h3>&#129298; Sick this week</h3><ul class="list-plain small">${sick.map((a) => `<li><b>${esc(a.full_name)}</b> - ${fmtDate(a.date_from, false)} · ${esc(a.reason || '')}</li>`).join('') || '<li class="muted">Nobody</li>'}</ul></div>
      </div>`;
    wireTabs();
    const shiftWeek = (days) => { const d = new Date(r.week_start); d.setDate(d.getDate() + days); week = iso(d); draw(); };
    view.querySelector('#prev').onclick = () => shiftWeek(-7);
    view.querySelector('#next').onclick = () => shiftWeek(7);
    view.querySelector('#this').onclick = () => { week = iso(new Date()); draw(); };
    view.querySelectorAll('[data-add]').forEach((b) => b.onclick = () => { const [w, t, d] = b.dataset.add.split('|'); shiftModal({ ward: w, shift_type: t, date: d }); });
    view.querySelectorAll('[data-shift]').forEach((b) => b.onclick = () => shiftModal(r.shifts.find((s) => s.id === Number(b.dataset.shift))));
  }

  async function shiftModal(sh) {
    const isNew = !sh.id;
    const { staff } = await api.get('/api/staffing/staff');
    const defaultRole = sh.role || (meta.slots.find((x) => x.ward === sh.ward && x.shift_type === sh.shift_type) || {}).role || 'nurse';
    modal(`
      <div class="row between"><h2 style="margin:0">${isNew ? 'Add shift' : 'Edit shift'}</h2><button class="btn btn-ghost btn-sm" data-close>&#10005;</button></div>
      ${!isNew && sh.status === 'uncovered' ? `<div class="alert-box alert-error small">UNCOVERED${sh.original_staff_name ? ` - ${esc(sh.original_staff_name)} is sick` : ''}.
        <a href="#/cover?shift=${sh.id}" data-close>Find the best cover &rarr;</a></div>` : ''}
      <div class="grid grid-2">
        <div class="field"><label>Date</label><input type="date" id="f-date" value="${esc(sh.date)}" /></div>
        <div class="field"><label>Shift</label><select id="f-type"><option value="day">Day (7am-7pm)</option><option value="night">Night (7pm-7am)</option></select></div>
        <div class="field"><label>Ward</label><select id="f-ward">${meta.wards.map((w) => `<option>${esc(w)}</option>`).join('')}</select></div>
        <div class="field"><label>Role needed</label><select id="f-role">${Object.entries(meta.roles).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')}</select></div>
      </div>
      <div class="small muted" id="f-needs"></div>
      <div class="field" style="margin-top:.5rem"><label>Staff</label><select id="f-staff"></select></div>
      <div class="field"><label>Notes</label><input type="text" id="f-notes" value="${esc(sh.notes || '')}" /></div>
      <div class="row between">
        ${isNew ? '<span></span>' : '<button class="btn btn-ghost" id="f-del" style="color:var(--red)">Delete shift</button>'}
        <span class="row"><button class="btn btn-ghost" data-close>Cancel</button><button class="btn" id="f-save">Save</button></span></div>`,
    (m, close) => {
      const $ = (s) => m.querySelector(s);
      $('#f-type').value = sh.shift_type; $('#f-ward').value = sh.ward; $('#f-role').value = defaultRole;
      const fillStaff = () => {
        const role = $('#f-role').value, ward = $('#f-ward').value;
        const need = meta.requirements[`${ward}|${role}`] || [];
        $('#f-needs').innerHTML = `Required: ${need.map((q) => `<span class="qual req">${esc(q)}</span>`).join(' ')}`;
        const opts = staff.filter((p) => p.role === role).map((p) => {
          const ok = need.every((q) => p.qualifications.includes(q));
          return `<option value="${p.id}" ${p.id === sh.staff_id ? 'selected' : ''}>${ok ? '' : '⚠ NOT QUALIFIED - '}${esc(p.full_name)} (${p.hours_week}h this week, today: ${esc(p.status_today)})</option>`;
        });
        $('#f-staff').innerHTML = '<option value="">- Nobody (uncovered) -</option>' + opts.join('');
      };
      ['#f-role', '#f-ward'].forEach((s) => $(s).addEventListener('change', fillStaff));
      fillStaff();
      $('#f-save').onclick = async () => {
        const body = { date: $('#f-date').value, shift_type: $('#f-type').value, ward: $('#f-ward').value, role: $('#f-role').value,
          staff_id: Number($('#f-staff').value) || null, notes: $('#f-notes').value };
        try {
          if (isNew) await api.post('/api/staffing/shifts', body); else await api.put(`/api/staffing/shifts/${sh.id}`, body);
          close(); toast('Roster updated.', 'ok'); draw();
        } catch (e) { toast(e.message, 'error'); }
      };
      if (!isNew) $('#f-del').onclick = async () => {
        if (!(await confirmBox('Delete this shift?', 'Delete'))) return;
        await api.del(`/api/staffing/shifts/${sh.id}`); toast('Shift deleted.', 'ok'); draw();
      };
    });
  }

  async function drawStaff() {
    const { staff } = await api.get('/api/staffing/staff');
    view.innerHTML = `${tabs()}
      <div class="card">
        <div class="card-title"><h2 style="margin:0">Staff database (${staff.length})</h2><button class="btn btn-sm" id="add-staff">+ Add staff</button></div>
        <div class="table-wrap"><table class="table">
          <thead><tr><th>Name</th><th>Role / ward</th><th>Qualifications</th><th>Experience</th><th>Distance</th><th>Hours / max</th><th>Today</th><th>Can cover?</th><th>Sick days (this month)</th><th>Overtime pay</th></tr></thead>
          <tbody>${staff.map((p) => `<tr>
            <td><b>${esc(p.full_name)}</b><div class="small muted">${esc(p.phone || '')}</div></td>
            <td>${esc(p.role_label)}<div class="small muted">${esc(p.home_ward || '')}</div></td>
            <td>${p.qualifications.map((q) => `<span class="qual">${esc(q)}</span>`).join(' ')}</td>
            <td>${p.years_experience} yrs</td><td>${p.distance_km} km<div class="small muted">${esc(p.location || '')}</div></td>
            <td>${p.hours_week} / ${p.max_hours_week}</td>
            <td><span class="badge ${p.status_today === 'OFF' ? 'badge-grey' : p.status_today === 'SICK' ? 'badge-red' : p.status_today === 'ON LEAVE' ? 'badge-amber' : 'badge-green'}">${esc(p.status_today)}</span></td>
            <td><label class="toggle small"><input type="checkbox" data-avail="${p.id}" ${p.available_for_cover ? 'checked' : ''} /><span class="toggle-ui"></span></label>
              ${p.covers_this_week >= 3 ? `<div class="small allergy">${p.covers_this_week} covers - burnout risk</div>` : p.covers_this_week ? `<div class="small muted">${p.covers_this_week} cover(s)</div>` : ''}</td>
            <td class="${p.sick_this_month >= 3 ? 'allergy' : ''}">${p.sick_this_month}</td>
            <td class="small">KES ${p.overtime_rate}/h</td></tr>`).join('')}</tbody></table></div>
      </div>`;
    wireTabs();
    view.querySelectorAll('[data-avail]').forEach((c) => c.onchange = async () => {
      await api.put(`/api/staffing/staff/${c.dataset.avail}`, { available_for_cover: c.checked }); toast('Availability updated.', 'ok');
    });
    view.querySelector('#add-staff').onclick = () => modal(`
      <h2>Add staff member</h2>
      <div class="grid grid-2">
        <div class="field"><label>Full name</label><input type="text" id="n-name" /></div>
        <div class="field"><label>Phone</label><input type="text" id="n-phone" placeholder="07..." /></div>
        <div class="field"><label>Role</label><select id="n-role">${Object.entries(meta.roles).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')}</select></div>
        <div class="field"><label>Home ward</label><select id="n-ward">${meta.wards.map((w) => `<option>${esc(w)}</option>`).join('')}</select></div>
        <div class="field"><label>Years experience</label><input type="text" id="n-years" value="1" /></div>
        <div class="field"><label>Distance from hospital (km)</label><input type="text" id="n-km" value="5" /></div>
        <div class="field"><label>Max hours per week</label><input type="text" id="n-max" value="48" /></div>
        <div class="field"><label>Hourly rate (KES)</label><input type="text" id="n-rate" value="500" /></div>
      </div>
      <label>Qualifications / licences</label>
      <div class="qual-pick">${meta.qualifications.map((q) => `<label class="checkbox small"><input type="checkbox" value="${esc(q)}" />${esc(q)}</label>`).join('')}</div>
      <div class="row" style="justify-content:flex-end;margin-top:.8rem"><button class="btn btn-ghost" data-close>Cancel</button><button class="btn" id="n-save">Save</button></div>`,
    (m, close) => {
      m.querySelector('#n-save').onclick = async () => {
        try {
          await api.post('/api/staffing/staff', {
            full_name: m.querySelector('#n-name').value, phone: m.querySelector('#n-phone').value, role: m.querySelector('#n-role').value,
            home_ward: m.querySelector('#n-ward').value, years_experience: m.querySelector('#n-years').value, distance_km: m.querySelector('#n-km').value,
            max_hours_week: m.querySelector('#n-max').value, hourly_rate: m.querySelector('#n-rate').value,
            qualifications: [...m.querySelectorAll('.qual-pick input:checked')].map((c) => c.value),
          });
          close(); toast('Staff member added.', 'ok'); drawStaff();
        } catch (e) { toast(e.message, 'error'); }
      };
    });
  }

  function tabs() {
    return `<div class="tabs"><button class="tab ${tab === 'roster' ? 'active' : ''}" data-t="roster">&#128197; Weekly roster</button>
      <button class="tab ${tab === 'staff' ? 'active' : ''}" data-t="staff">&#128101; Staff database</button></div>`;
  }
  function wireTabs() {
    view.querySelectorAll('[data-t]').forEach((b) => b.onclick = () => { tab = b.dataset.t; draw(); });
  }
  await draw();
}

async function staffRoster(view) {
  let week = iso(new Date());
  async function draw() {
    const r = await api.get(`/api/staffing/roster?week=${week}`);
    view.innerHTML = `
      <div class="card">
        <div class="row between"><div class="row"><button class="btn btn-ghost btn-sm" id="prev">&larr; Prev</button>
          <button class="btn btn-ghost btn-sm" id="this">This week</button><button class="btn btn-ghost btn-sm" id="next">Next &rarr;</button>
          <b>My shifts - week of ${fmtDate(r.week_start, false)}</b></div><a href="#/cover">Cover requests &rarr;</a></div>
        <div class="my-week">${r.days.map((d) => {
          const mine = r.shifts.filter((s) => s.date === d.date);
          const ab = r.absences.find((a) => a.date_from <= d.date && a.date_to >= d.date);
          return `<div class="my-day ${d.is_today ? 'today' : ''}"><div class="md-head">${d.label} <span class="small">${d.day}</span></div>
            ${mine.map((s) => s.status === 'uncovered' ? `<div class="md-shift r-uncovered">${esc(s.label)} · ${esc(s.ward)}<br/><span class="small">You reported sick</span></div>`
              : `<div class="md-shift ${s.is_cover ? 'r-cover' : 'r-on'}">${s.shift_type === 'day' ? '&#9728;' : '&#127769;'} ${esc(s.label)}<br/><span class="small">${esc(s.time)} · ${esc(s.ward)}${s.is_cover ? ' · COVER' : ''}</span></div>`).join('')}
            ${ab ? `<div class="md-shift r-uncovered">${ab.kind === 'leave' ? 'ON LEAVE' : 'SICK'}</div>` : ''}
            ${!mine.length && !ab ? '<div class="small muted">OFF</div>' : ''}</div>`;
        }).join('')}</div>
      </div>`;
    const shiftWeek = (days) => { const d = new Date(r.week_start); d.setDate(d.getDate() + days); week = iso(d); draw(); };
    view.querySelector('#prev').onclick = () => shiftWeek(-7);
    view.querySelector('#next').onclick = () => shiftWeek(7);
    view.querySelector('#this').onclick = () => { week = iso(new Date()); draw(); };
  }
  await draw();
}

export async function render(view, { query, state }) {
  if (['manager', 'admin'].includes(state.user.role)) await managerRoster(view, query);
  else await staffRoster(view);
}

export { ROLE_ICON };
