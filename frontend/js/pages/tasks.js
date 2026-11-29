// TASK MANAGER: to-dos parsed from approved Plans ("Follow up in 3 days", "Order lab test", "Send referral").
import { api } from '../api.js';
import { esc, fmtDate, toast } from '../ui.js';

const CAT = { follow_up: '&#128197; Follow-up', lab: '&#129514; Lab', referral: '&#128228; Referral', medication: '&#128138; Medication', imaging: '&#129659; Imaging', general: '&#9989; General' };

export async function render(view) {
  let show = 'open';
  const today = new Date().toISOString().slice(0, 10);

  const draw = async () => {
    const { tasks } = await api.get(`/api/tasks?show=${show}`);
    const groups = { Overdue: [], Today: [], Upcoming: [], 'No due date': [], Done: [] };
    tasks.forEach((t) => {
      if (t.done) groups.Done.push(t);
      else if (!t.due_date) groups['No due date'].push(t);
      else if (t.due_date < today) groups.Overdue.push(t);
      else if (t.due_date === today) groups.Today.push(t);
      else groups.Upcoming.push(t);
    });
    view.innerHTML = `
      <div class="card">
        <div class="row between">
          <div class="tabs" style="margin:0;border:none">
            ${['open', 'done', 'all'].map((s) => `<button class="tab ${s === show ? 'active' : ''}" data-show="${s}">${s[0].toUpperCase() + s.slice(1)}</button>`).join('')}
          </div>
          <form class="row" id="add-form" style="flex:1;justify-content:flex-end">
            <input type="text" id="new-title" placeholder="Add a task..." style="max-width:320px" />
            <input type="date" id="new-due" style="width:auto" />
            <button class="btn btn-sm">Add</button>
          </form>
        </div>
      </div>
      ${Object.entries(groups).filter(([, list]) => list.length).map(([name, list]) => `
        <div class="card"><h3 class="${name === 'Overdue' ? 'allergy' : ''}">${name} (${list.length})</h3>
          ${list.map((t) => `
            <div class="task ${t.done ? 'done' : ''}">
              <input type="checkbox" data-id="${t.id}" ${t.done ? 'checked' : ''} aria-label="Mark done" />
              <div class="grow">
                <div class="task-title">${esc(t.title)}</div>
                <div class="small muted">${CAT[t.category] || ''}
                  ${t.due_date ? ` · due <span class="${!t.done && t.due_date < today ? 'overdue' : ''}">${fmtDate(t.due_date, false)}</span>` : ''}
                  ${t.patient_name ? ` · ${esc(t.patient_name)} <span class="mono">${esc(t.patient_code)}</span>` : ''}
                  ${t.encounter_id ? ` · <a href="#/review/${t.encounter_id}">visit</a>` : ''}</div>
              </div>
              <button class="btn btn-ghost btn-sm" data-del="${t.id}" title="Delete">&#10005;</button>
            </div>`).join('')}
        </div>`).join('') || '<div class="card muted">No tasks. Tasks are created automatically from the Plan when you approve a note.</div>'}`;

    view.querySelectorAll('[data-show]').forEach((b) => b.onclick = () => { show = b.dataset.show; draw(); });
    view.querySelectorAll('input[type=checkbox][data-id]').forEach((c) => c.onchange = async () => {
      try { await api.patch(`/api/tasks/${c.dataset.id}`, { done: c.checked }); draw(); } catch (e) { toast(e.message, 'error'); }
    });
    view.querySelectorAll('[data-del]').forEach((b) => b.onclick = async () => { await api.del(`/api/tasks/${b.dataset.del}`); draw(); });
    view.querySelector('#add-form').onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api.post('/api/tasks', { title: view.querySelector('#new-title').value, due_date: view.querySelector('#new-due').value });
        draw();
      } catch (err) { toast(err.message, 'error'); }
    };
  };
  await draw();
}
