// SETTINGS: profile, password, MCP servers, simulated email outbox, language dictionary, users (admin).
import { api } from '../api.js';
import { confirmBox, esc, fmtDate, setBusy, toast } from '../ui.js';

export async function render(view, { state }) {
  const u = state.user;
  const clinical = ['doctor', 'nurse', 'admin'].includes(u.role);
  view.innerHTML = `
    <div class="tabs" id="set-tabs">
      <button class="tab active" data-tab="profile">Profile</button>
      ${clinical ? '<button class="tab" data-tab="mcp">Connected tools (MCP)</button>' : ''}
      <button class="tab" data-tab="outbox">Outbox (reminders)</button>
      <button class="tab" data-tab="sms">SMS outbox</button>
      <button class="tab" data-tab="druglist">Drug list</button>
      <button class="tab" data-tab="dictionary">Language dictionary</button>
      ${u.role === 'admin' ? '<button class="tab" data-tab="users">Users</button>' : ''}
      <button class="tab" data-tab="system">System</button>
    </div>
    <div id="pane"></div>`;
  const pane = view.querySelector('#pane');
  const tabs = { profile, mcp, outbox, sms, druglist, dictionary, users, system };

  async function sms() {
    const { messages } = await api.get('/api/sms');
    pane.innerHTML = `<div class="card"><h2>SMS outbox (simulated)</h2>
      <p class="small muted">After approving a note, "Send SMS to Patient" sends the medicines and warning signs. For the demo, messages are not really sent - they are saved here. Connect an SMS gateway (e.g. Africa's Talking) in <span class="mono">api.py → send_sms</span> to send real SMS.</p>
      <ul class="list-plain">${messages.map((m) => `<li><b>${esc(m.patient_name || '')}</b> <span class="small muted">${esc(m.to_phone)} · ${fmtDate(m.created_at)}</span>
        <div class="sms-bubble sent" style="margin-top:.3rem">${esc(m.body)}</div></li>`).join('') || '<li class="muted">No SMS sent yet.</li>'}</ul></div>`;
  }

  async function druglist() {
    const { drugs, interaction_count: n } = await api.get('/api/drug-list');
    pane.innerHTML = `<div class="card"><h2>Local drug interaction list</h2>
      <p class="small muted">${drugs.length} common medicines and ${n} known interaction rules, checked automatically (offline) whenever a prescription is written,
        plus the patient's allergies (penicillin, sulfa, NSAID groups...). This is a safety net, not a full formulary - always confirm with the pharmacist.
        Pharmacists can extend it in <span class="mono">backend/afyascribe/drugs.py</span>.</p>
      <div class="drug-grid">${drugs.map((d) => `<span class="badge badge-grey" title="${esc(d.class)}">${esc(d.name)}</span>`).join(' ')}</div></div>`;
  }
  view.querySelector('#set-tabs').addEventListener('click', (e) => {
    const t = e.target.closest('.tab'); if (!t) return;
    view.querySelectorAll('#set-tabs .tab').forEach((b) => b.classList.toggle('active', b === t));
    tabs[t.dataset.tab]().catch((err) => { pane.innerHTML = `<div class="alert-box alert-error">${esc(err.message)}</div>`; });
  });

  async function profile() {
    pane.innerHTML = `
      <div class="grid grid-2">
        <div class="card">
          <h2>My profile</h2>
          <p><b>${esc(u.full_name)}</b><br/><span class="muted">${esc(u.username)} · ${esc(u.role)}</span></p>
          <div class="field"><label>Email (for reminders)</label><input type="email" id="email" value="${esc(u.email || '')}" /></div>
          <div class="field"><label>Default note language</label><select id="nl">${state.meta.note_languages.map((l) => `<option ${l === u.note_language ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></div>
          <button class="btn" id="save-prefs">Save</button>
        </div>
        <div class="card">
          <h2>Change password</h2>
          <div class="field"><label>Current password</label><input type="password" id="pw-cur" /></div>
          <div class="field"><label>New password</label><input type="password" id="pw-new" /></div>
          <button class="btn btn-secondary" id="save-pw">Change password</button>
        </div>
      </div>`;
    pane.querySelector('#save-prefs').onclick = async () => {
      try {
        const { user } = await api.post('/api/auth/preferences', { email: pane.querySelector('#email').value, note_language: pane.querySelector('#nl').value });
        Object.assign(state.user, user); toast('Saved.', 'ok');
      } catch (e) { toast(e.message, 'error'); }
    };
    pane.querySelector('#save-pw').onclick = async () => {
      try {
        await api.post('/api/auth/password', { current: pane.querySelector('#pw-cur').value, new: pane.querySelector('#pw-new').value });
        toast('Password changed.', 'ok'); pane.querySelector('#pw-cur').value = ''; pane.querySelector('#pw-new').value = '';
      } catch (e) { toast(e.message, 'error'); }
    };
  }

  async function mcp() {
    const { servers } = await api.get('/api/tool-servers');
    pane.innerHTML = `
      <div class="grid grid-2">
        <div class="card">
          <h2>Connected MCP servers</h2>
          <p class="small muted">MCP (Model Context Protocol) servers give the AI Assistant new tools - for example a drug-interaction database or your lab system. AfyaScribe connects to them directly from this computer.</p>
          ${servers.map((s) => `
            <div class="card" style="padding:.8rem">
              <div class="row between"><div><b>${esc(s.name)}</b> ${s.enabled ? '<span class="badge badge-green">on</span>' : '<span class="badge badge-grey">off</span>'}
                <div class="small mono muted">${esc(s.url)}</div></div></div>
              <div class="row" style="margin-top:.5rem">
                <button class="btn btn-secondary btn-sm" data-test="${s.id}">Test &amp; list tools</button>
                <button class="btn btn-ghost btn-sm" data-toggle="${s.id}">${s.enabled ? 'Disable' : 'Enable'}</button>
                <button class="btn btn-ghost btn-sm" data-del="${s.id}">Remove</button></div>
              <div class="small" id="tools-${s.id}"></div>
            </div>`).join('') || '<p class="muted">No servers yet.</p>'}
        </div>
        <div class="card">
          <h2>Add MCP server</h2>
          <div class="field"><label>Name</label><input type="text" id="m-name" placeholder="e.g. Drug database" /></div>
          <div class="field"><label>MCP Server URL</label><input type="url" id="m-url" placeholder="http://localhost:8000/mcp" /></div>
          <div class="field"><label>Authorization header (optional)</label><input type="text" id="m-auth" placeholder="Bearer xxxxx" /></div>
          <button class="btn" id="m-add">Add server</button>
          <p class="small muted" style="margin-top:.8rem">Uses the MCP "Streamable HTTP" transport. Only add servers you trust - the assistant can call their tools.</p>
        </div>
      </div>`;
    pane.querySelector('#m-add').onclick = async () => {
      try {
        await api.post('/api/tool-servers', { name: pane.querySelector('#m-name').value, url: pane.querySelector('#m-url').value, auth_header: pane.querySelector('#m-auth').value });
        toast('Server added - press "Test" to check it.', 'ok'); mcp();
      } catch (e) { toast(e.message, 'error'); }
    };
    pane.querySelectorAll('[data-test]').forEach((b) => b.onclick = async () => {
      const out = pane.querySelector(`#tools-${b.dataset.test}`);
      setBusy(b, true, 'Connecting...');
      try {
        const r = await api.post(`/api/tool-servers/${b.dataset.test}/test`);
        out.innerHTML = `<div class="alert-box alert-ok" style="margin-top:.5rem">Connected. ${r.tools.length} tool(s):<ul>${r.tools.map((t) => `<li><b>${esc(t.name)}</b> - ${esc(t.description)}</li>`).join('')}</ul></div>`;
      } catch (e) { out.innerHTML = `<div class="alert-box alert-error" style="margin-top:.5rem">${esc(e.message)}</div>`; }
      finally { setBusy(b, false); }
    });
    pane.querySelectorAll('[data-toggle]').forEach((b) => b.onclick = async () => { await api.post(`/api/tool-servers/${b.dataset.toggle}/toggle`); mcp(); });
    pane.querySelectorAll('[data-del]').forEach((b) => b.onclick = async () => {
      if (await confirmBox('Remove this MCP server?', 'Remove')) { await api.del(`/api/tool-servers/${b.dataset.del}`); mcp(); }
    });
  }

  async function outbox() {
    const { emails } = await api.get('/api/outbox');
    pane.innerHTML = `
      <div class="card">
        <div class="card-title"><h2 style="margin:0">Simulated email outbox</h2><button class="btn btn-secondary btn-sm" id="check-now">Run reminder check now</button></div>
        <p class="small muted">If a draft is not confirmed within ${state.meta.reminder_minutes} minutes, AfyaScribe "emails" the doctor. Emails are simulated: they appear here and in the server window.</p>
        <ul class="list-plain">${emails.map((m) => `<li><b>${esc(m.subject)}</b> <span class="small muted">to ${esc(m.to_email)} · ${fmtDate(m.created_at)}</span>
          <div class="pre small" style="margin-top:.3rem">${esc(m.body)}</div></li>`).join('') || '<li class="muted">No emails yet.</li>'}</ul>
      </div>`;
    pane.querySelector('#check-now').onclick = async () => { await api.post('/api/reminders/check-now'); toast('Reminder check done.', 'ok'); outbox(); };
  }

  async function dictionary() {
    const { phrases } = await api.get('/api/dictionary');
    pane.innerHTML = `
      <div class="split">
        <div class="card">
          <h2>Local language dictionary</h2>
          <p class="small muted">Helps Whisper and the AI understand Swahili, Sheng, Kikuyu, Luo and Luhya phrases. Rows marked "verify" should be checked by a native speaker.
            Words the system cannot understand are never guessed - they are shown as <mark class="unclear">[Unclear - Please Check]</mark>.</p>
          <div class="table-wrap"><table class="table"><thead><tr><th>Phrase</th><th>Meaning</th><th>Language</th></tr></thead><tbody>
          ${phrases.map((p) => `<tr><td><b>${esc(p.phrase)}</b></td><td>${esc(p.meaning)}</td><td>${esc(p.language)} ${p.verify ? '<span class="badge badge-amber">verify</span>' : ''}</td></tr>`).join('')}
          </tbody></table></div>
        </div>
        <div>
        <div class="card">
          <h2>Add a phrase</h2>
          <div class="field"><label>Phrase (as patients say it)</label><input type="text" id="d-phrase" placeholder="e.g. naskia mbaya" /></div>
          <div class="field"><label>Meaning in English</label><input type="text" id="d-meaning" placeholder="e.g. I feel unwell" /></div>
          <button class="btn" id="d-add">Add phrase</button>
        </div>
        <div class="card">
          <h2>Vocabulary for transcription</h2>
          <p class="small muted">Words Whisper should spell correctly: medicines your clinic uses, staff and place names, local terms. One per line.</p>
          <textarea id="v-words" rows="6" placeholder="Zinnat&#10;Ceftriaxone&#10;Kakamega County Referral&#10;Dr. Achieng"></textarea>
          <h3 style="margin-top:.8rem">Spelling fixes</h3>
          <p class="small muted">When Whisper keeps mishearing a word, fix it automatically. One per line as <span class="mono">heard = correct</span>.</p>
          <textarea id="v-fixes" rows="5" placeholder="koatem = Coartem&#10;para setamol = paracetamol"></textarea>
          <button class="btn" id="v-save" style="margin-top:.5rem">Save vocabulary</button>
          <div class="small muted" style="margin-top:.4rem">Used for every new recording - no restart needed.</div>
        </div>
        </div>
      </div>`;
    const vocab = await api.get('/api/vocabulary');
    pane.querySelector('#v-words').value = vocab.words.join('\n');
    pane.querySelector('#v-fixes').value = vocab.fixes.map((f) => `${f.wrong} = ${f.right}`).join('\n');
    pane.querySelector('#v-save').onclick = async () => {
      const words = pane.querySelector('#v-words').value.split('\n').map((w) => w.trim()).filter(Boolean);
      const fixes = pane.querySelector('#v-fixes').value.split('\n').filter((l) => l.includes('='))
        .map((l) => { const [wrong, ...rest] = l.split('='); return { wrong: wrong.trim(), right: rest.join('=').trim() }; });
      try { const r = await api.post('/api/vocabulary', { words, fixes }); toast(`Saved ${r.words} word(s) and ${r.fixes} spelling fix(es).`, 'ok'); }
      catch (e) { toast(e.message, 'error'); }
    };
    pane.querySelector('#d-add').onclick = async () => {
      try { await api.post('/api/dictionary', { phrase: pane.querySelector('#d-phrase').value, meaning: pane.querySelector('#d-meaning').value }); toast('Phrase added.', 'ok'); dictionary(); }
      catch (e) { toast(e.message, 'error'); }
    };
  }

  async function users() {
    const { users: list } = await api.get('/api/auth/users');
    pane.innerHTML = `
      <div class="split">
        <div class="card"><h2>Users</h2><div class="table-wrap"><table class="table"><thead><tr><th>Name</th><th>Username</th><th>Role</th><th>Email</th></tr></thead><tbody>
          ${list.map((x) => `<tr><td>${esc(x.full_name)}</td><td class="mono">${esc(x.username)}</td><td>${esc(x.role)}</td><td>${esc(x.email || '')}</td></tr>`).join('')}
        </tbody></table></div></div>
        <div class="card"><h2>Add user</h2>
          <div class="field"><label>Full name</label><input type="text" id="n-name" placeholder="Dr. Jane Achieng" /></div>
          <div class="field"><label>Username</label><input type="text" id="n-user" /></div>
          <div class="field"><label>Password (min 6)</label><input type="password" id="n-pw" /></div>
          <div class="field"><label>Role</label><select id="n-role"><option>doctor</option><option>nurse</option><option value="clinical_officer">clinical officer</option><option>pharmacist</option><option value="lab_tech">lab tech</option><option>manager</option><option>admin</option></select></div>
          <div class="field"><label>Email</label><input type="email" id="n-email" /></div>
          <button class="btn" id="n-add">Create user</button></div>
      </div>`;
    pane.querySelector('#n-add').onclick = async () => {
      try {
        await api.post('/api/auth/users', { full_name: pane.querySelector('#n-name').value, username: pane.querySelector('#n-user').value,
          password: pane.querySelector('#n-pw').value, role: pane.querySelector('#n-role').value, email: pane.querySelector('#n-email').value });
        toast('User created.', 'ok'); users();
      } catch (e) { toast(e.message, 'error'); }
    };
  }

  async function system() {
    const m = state.meta;
    pane.innerHTML = `<div class="card">
      <h2>System status</h2>
      <ul class="list-plain">
        <li>Note engine: <b>${m.engine === 'claude' ? 'Claude - ' + esc(m.model) : 'Offline rules engine'}</b>
          ${m.engine === 'claude' ? '' : '<div class="small muted">Add ANTHROPIC_API_KEY to backend/.env and restart for full AI notes.</div>'}</li>
        <li>Speech-to-text: <b>local Whisper</b> - model "${esc(m.whisper.model)}" (live: "${esc(m.whisper.live_model)}"), device ${esc(m.whisper.device)},
          ${m.whisper.installed ? 'installed' : '<span class="allergy">NOT installed (pip install faster-whisper)</span>'}</li>
        <li>Database: local SQLite file <span class="mono">backend/data/afyascribe.db</span> - back it up by copying the file.</li>
        <li>Unconfirmed reminder: ${m.reminder_minutes} minutes</li>
        <li>Privacy: audio never leaves this computer. ${m.engine === 'claude' ? 'Transcript text is sent to the Claude API to draft notes.' : 'Nothing leaves this computer.'}</li>
      </ul></div>`;
  }

  await profile();
}
