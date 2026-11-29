// MY TEMPLATES: built-in + custom templates, editor, and automatic template generation from an example note.
import { api } from '../api.js';
import { confirmBox, esc, setBusy, toast } from '../ui.js';

export async function render(view, { state }) {
  let data = await api.get('/api/templates');
  let editing = null; // template object being edited (id null = new)

  const draw = () => {
    const mine = data.templates.filter((t) => !t.builtin);
    const builtin = data.templates.filter((t) => t.builtin);
    const card = (t) => `
      <div class="card">
        <div class="card-title"><div><b>${esc(t.name)}</b> ${t.id === data.default_template_id ? '<span class="badge badge-green">Default</span>' : ''}
          ${t.builtin ? '<span class="badge badge-grey">Built-in</span>' : ''}<div class="small muted">${esc(t.description || '')}</div></div></div>
        <div class="small">${t.sections.map((s) => `<span class="badge" style="margin:0 .2rem .2rem 0">${esc(s.title)}</span>`).join('')}</div>
        <div class="row" style="margin-top:.7rem">
          ${t.id !== data.default_template_id ? `<button class="btn btn-ghost btn-sm" data-default="${t.id}">Set as default</button>` : ''}
          ${t.builtin ? `<button class="btn btn-ghost btn-sm" data-copy="${t.id}">Copy &amp; edit</button>`
            : `<button class="btn btn-secondary btn-sm" data-edit="${t.id}">Edit</button><button class="btn btn-ghost btn-sm" data-del="${t.id}">Delete</button>`}
        </div>
      </div>`;
    view.innerHTML = `
      <div class="split">
        <div>
          <h2>My templates</h2>
          ${mine.map(card).join('') || '<div class="card muted">You have no custom templates yet. Create one, or generate one from an example note.</div>'}
          <h2 style="margin-top:1.4rem">Built-in templates</h2>
          ${builtin.map(card).join('')}
        </div>
        <div>
          <div class="card">
            <h2>&#10024; Generate a template from an example note</h2>
            <p class="small muted">Paste a note you like (or upload .txt / .md / .pdf). AfyaScribe works out the sections and style. Patient details are not copied.</p>
            <textarea id="example" rows="7" placeholder="Paste an example clinical note here..."></textarea>
            <div class="row" style="margin-top:.5rem"><input type="file" id="example-file" accept=".txt,.md,.pdf" class="grow" />
              <button class="btn" id="gen-tpl">Generate template</button></div>
          </div>
          <div class="card" id="editor-card">
            ${editing ? editorHtml(editing) : `<h2>Create a custom template</h2><p class="small muted">Choose your own sections and instructions.</p>
              <button class="btn btn-secondary" id="new-tpl">+ New template</button>`}
          </div>
        </div>
      </div>`;
    wire();
  };

  const editorHtml = (t) => `
    <h2>${t.id ? 'Edit template' : 'New template'}</h2>
    <div class="field"><label>Name</label><input type="text" id="t-name" value="${esc(t.name || '')}" /></div>
    <div class="field"><label>Description</label><input type="text" id="t-desc" value="${esc(t.description || '')}" /></div>
    <label>Sections (in order)</label>
    <div id="t-sections">${(t.sections || []).map((s, i) => sectionRow(s, i)).join('')}</div>
    <button class="btn btn-ghost btn-sm" id="t-add" style="margin-bottom:.8rem">+ Add section</button>
    <div class="field"><label>Style instructions for the AI</label><textarea id="t-instr" rows="3">${esc(t.instructions || '')}</textarea></div>
    <div class="row" style="justify-content:flex-end"><button class="btn btn-ghost" id="t-cancel">Cancel</button><button class="btn" id="t-save">Save template</button></div>`;

  const sectionRow = (s, i) => `
    <div class="row" style="margin-bottom:.4rem;align-items:flex-start" data-row="${i}">
      <input type="text" placeholder="Section title" value="${esc(s.title || '')}" class="s-title" style="flex:1 1 140px" />
      <input type="text" placeholder="What goes in this section (guidance)" value="${esc(s.guidance || '')}" class="s-guid" style="flex:3 1 220px" />
      <button class="btn btn-ghost btn-sm s-del" title="Remove">&#10005;</button>
    </div>`;

  const readEditor = () => ({
    id: editing.id,
    name: view.querySelector('#t-name').value,
    description: view.querySelector('#t-desc').value,
    instructions: view.querySelector('#t-instr').value,
    source_example: editing.source_example,
    sections: [...view.querySelectorAll('#t-sections [data-row]')].map((r) => ({
      title: r.querySelector('.s-title').value, guidance: r.querySelector('.s-guid').value,
    })),
  });

  const reload = async () => { data = await api.get('/api/templates'); };

  function wire() {
    const $ = (s) => view.querySelector(s);
    view.querySelectorAll('[data-default]').forEach((b) => b.onclick = async () => {
      await api.post('/api/auth/preferences', { default_template_id: Number(b.dataset.default) });
      state.user.default_template_id = Number(b.dataset.default);
      await reload(); draw(); toast('Default template updated.', 'ok');
    });
    view.querySelectorAll('[data-copy]').forEach((b) => b.onclick = () => {
      const t = data.templates.find((x) => x.id === Number(b.dataset.copy));
      editing = { ...t, id: null, name: `${t.name} (my copy)` }; draw();
    });
    view.querySelectorAll('[data-edit]').forEach((b) => b.onclick = () => {
      editing = { ...data.templates.find((x) => x.id === Number(b.dataset.edit)) }; draw();
    });
    view.querySelectorAll('[data-del]').forEach((b) => b.onclick = async () => {
      if (!(await confirmBox('Delete this template?', 'Delete'))) return;
      try { await api.del(`/api/templates/${b.dataset.del}`); await reload(); draw(); } catch (e) { toast(e.message, 'error'); }
    });
    if ($('#new-tpl')) $('#new-tpl').onclick = () => {
      editing = { id: null, name: '', description: '', instructions: '', sections: [{ title: 'Subjective' }, { title: 'Objective' }, { title: 'Assessment' }, { title: 'Plan' }] };
      draw();
    };
    $('#gen-tpl').onclick = async (e) => {
      const fd = new FormData();
      const f = $('#example-file').files[0];
      if (f) fd.append('file', f, f.name); else fd.append('example_text', $('#example').value);
      if (!f && !$('#example').value.trim()) { toast('Paste an example note or choose a file.', 'error'); return; }
      setBusy(e.target, true, 'Analysing example...');
      try {
        const { template } = await api.upload('/api/templates/from-example', fd);
        editing = { id: null, ...template };
        draw();
        toast('Template created from your example - review it and Save.', 'ok');
        view.querySelector('#editor-card').scrollIntoView({ behavior: 'smooth' });
      } catch (err) { toast(err.message, 'error'); setBusy(e.target, false); }
    };
    if (editing) {
      $('#t-add').onclick = () => { editing = readEditor(); editing.sections.push({ title: '', guidance: '' }); draw(); };
      view.querySelectorAll('.s-del').forEach((b) => b.onclick = () => {
        editing = readEditor(); editing.sections.splice(Number(b.closest('[data-row]').dataset.row), 1); draw();
      });
      $('#t-cancel').onclick = () => { editing = null; draw(); };
      $('#t-save').onclick = async () => {
        const t = readEditor();
        try {
          if (t.id) await api.put(`/api/templates/${t.id}`, t); else await api.post('/api/templates', t);
          editing = null; await reload(); draw(); toast('Template saved.', 'ok');
        } catch (e) { toast(e.message, 'error'); }
      };
    }
  }

  draw();
}
