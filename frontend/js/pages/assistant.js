// AI ASSISTANT: local agent with access to your knowledge base (+ MCP tools from Settings).
import { api } from '../api.js';
import { confirmBox, esc, setBusy, toast } from '../ui.js';

const history = []; // kept while the app is open

export async function render(view) {
  view.innerHTML = `
    <div class="split">
      <div class="card">
        <div class="card-title"><h2 style="margin:0">Ask the assistant</h2>
          <button class="btn btn-ghost btn-sm" id="clear">New conversation</button></div>
        <div class="chat" id="chat"></div>
        <form id="ask-form" class="row" style="margin-top:.8rem;align-items:flex-end">
          <textarea id="question" rows="2" class="grow" placeholder="e.g. What is the AL dose for a 20 kg child?  /  Dalili za hatari kwa mtoto ni zipi?"></textarea>
          <button class="btn" id="ask">Ask</button>
        </form>
        <p class="small muted" style="margin-top:.5rem">Answers cite your local documents. Always confirm doses against current national guidelines.</p>
      </div>
      <div>
        <div class="card">
          <h2>Knowledge base</h2>
          <p class="small muted">Shared: files in <span class="mono">backend/knowledge_base/</span>. Mine: documents you upload here (private to you).</p>
          <div id="kb-list" class="small"></div>
          <h3 style="margin-top:1rem">Add a document</h3>
          <input type="text" id="kb-title" placeholder="Title (optional)" style="margin-bottom:.4rem" />
          <input type="file" id="kb-file" accept=".txt,.md,.pdf" />
          <textarea id="kb-text" rows="3" placeholder="...or paste text" style="margin-top:.4rem"></textarea>
          <button class="btn btn-secondary btn-sm" id="kb-add" style="margin-top:.4rem">Add to my knowledge base</button>
        </div>
        <div class="card"><h3>Connected tools</h3><p class="small muted">Add MCP servers in <a href="#/settings">Settings</a> to give the assistant new abilities (e.g. drug database, lab system).</p></div>
      </div>
    </div>`;
  const $ = (s) => view.querySelector(s);

  const drawChat = () => {
    $('#chat').innerHTML = history.map((m) => `
      <div class="msg ${m.role}">${esc(m.content)}${m.meta ? `<div class="meta">${esc(m.meta)}</div>` : ''}</div>`).join('')
      || '<div class="muted small">Ask about guidelines, doses, danger signs... The assistant searches your local knowledge base first.</div>';
    $('#chat').scrollTop = $('#chat').scrollHeight;
  };

  const drawKb = async () => {
    const { shared, mine } = await api.get('/api/kb');
    $('#kb-list').innerHTML = `<b>Shared</b><ul class="list-plain">${shared.map((f) => `<li>&#128196; ${esc(f)}</li>`).join('') || '<li class="muted">none</li>'}</ul>
      <b>Mine</b><ul class="list-plain">${mine.map((d) => `<li class="row between"><span>&#128196; ${esc(d.title)}</span>
        <button class="btn btn-ghost btn-sm" data-del="${d.id}">&#10005;</button></li>`).join('') || '<li class="muted">none</li>'}</ul>`;
    view.querySelectorAll('[data-del]').forEach((b) => b.onclick = async () => {
      if (await confirmBox('Remove this document?', 'Remove')) { await api.del(`/api/kb/${b.dataset.del}`); drawKb(); }
    });
  };

  $('#ask-form').onsubmit = async (e) => {
    e.preventDefault();
    const q = $('#question').value.trim();
    if (!q) return;
    history.push({ role: 'user', content: q });
    $('#question').value = '';
    drawChat();
    const btn = $('#ask');
    setBusy(btn, true, 'Thinking...');
    try {
      const res = await api.post('/api/assistant', { messages: history.map(({ role, content }) => ({ role, content })) });
      const meta = [res.sources && res.sources.length ? `Sources: ${res.sources.join(', ')}` : '',
        res.tools_used && res.tools_used.length ? `Tools: ${[...new Set(res.tools_used)].join(', ')}` : '',
        ...(res.notes || [])].filter(Boolean).join(' · ');
      history.push({ role: 'assistant', content: res.answer || '(no answer)', meta });
    } catch (err) {
      history.pop();
      toast(err.message, 'error');
    } finally { setBusy(btn, false); drawChat(); }
  };
  $('#question').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('#ask-form').requestSubmit(); } });
  $('#clear').onclick = () => { history.length = 0; drawChat(); };
  $('#kb-add').onclick = async (e) => {
    const fd = new FormData();
    fd.append('title', $('#kb-title').value);
    const f = $('#kb-file').files[0];
    if (f) fd.append('file', f, f.name); else fd.append('content', $('#kb-text').value);
    setBusy(e.target, true, 'Adding...');
    try { await api.upload('/api/kb', fd); toast('Document added.', 'ok'); $('#kb-text').value = ''; $('#kb-title').value = ''; $('#kb-file').value = ''; drawKb(); }
    catch (err) { toast(err.message, 'error'); } finally { setBusy(e.target, false); }
  };

  drawChat();
  await drawKb();
}
