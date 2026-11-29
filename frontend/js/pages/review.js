// REVIEW DRAFT NOTE: editable draft + line-by-line grounding audit + Step 4 tabs + TRUE / FALSE.
// Nothing is sent (pharmacy, patient record, tasks, letters) until the doctor presses TRUE (Approve).
import { api } from '../api.js';
import { debounce, drugCheckHtml, esc, fmtDate, highlightUnclear, modal, playAlert, printText, setBusy, statusBadge,
  toast, triageBadge, triageBanner } from '../ui.js';
import { renderPipeline } from '../pipeline_status.js';
import { refreshUnconfirmed } from '../app.js';

export async function render(view, { params }) {
  const id = Number(params[0]);
  let enc = (await api.get(`/api/encounters/${id}`)).encounter;
  let timer = null;
  let alerted = false;
  let drugCheck = enc.drug_check;

  const draw = () => {
    if (enc.status === 'processing' || enc.status === 'recording') return drawProcessing();
    if (enc.status === 'failed') return drawFailed();
    drawReview();
  };

  // -------------------------------------------------------------- still generating (e.g. page reloaded)
  function drawProcessing() {
    view.innerHTML = `<div class="card"><h2>Generating draft for ${esc(enc.patient.full_name)}...</h2><div id="pl"></div></div>`;
    renderPipeline(view.querySelector('#pl'), ['Cleaning transcript...', 'Extracting clinical facts...', 'Formatting note...',
      'Generating codes, summary & letter...', 'Auditing against transcript...'], { step: enc.clean_transcript ? (enc.facts ? 2 : 1) : 0, status: 'running' });
    timer = setTimeout(async () => {
      try { enc = (await api.get(`/api/encounters/${id}`)).encounter; } catch { /* Wi-Fi blip - try again */ }
      draw();
    }, 2000);
  }

  function drawFailed() {
    view.innerHTML = `<div class="card stack"><h2>Draft generation failed</h2>
      <div class="alert-box alert-error">${esc(enc.error || 'Unknown error')}</div>
      <p class="muted">The transcript is saved. Steps 1, 2 and 5 are never skipped, so no draft is shown without its audit.</p>
      <div class="field"><label>Transcript</label><textarea id="raw" rows="8">${esc(enc.raw_transcript || '')}</textarea></div>
      <button class="btn" id="retry">Try again</button></div>`;
    view.querySelector('#retry').onclick = async (e) => {
      setBusy(e.target, true, 'Starting...');
      try {
        await api.post(`/api/encounters/${id}/generate`, { raw_transcript: view.querySelector('#raw').value });
        enc = (await api.get(`/api/encounters/${id}`)).encounter;
        draw();
      } catch (err) { toast(err.message, 'error'); setBusy(e.target, false); }
    };
  }

  // -------------------------------------------------------------- the review screen
  function drawReview() {
    const approved = enc.status === 'approved';
    const sections = enc.final_note || enc.draft_note || [];
    const audit = enc.audit || { lines: [], counts: {} };
    const p = enc.patient;
    const billing = enc.billing || { icd10: [], cpt: [] };

    view.innerHTML = `
      <div class="card no-print" style="margin-bottom:1rem">
        <div class="row between">
          <div><b style="font-size:1.1rem"><a href="#/profile/${p.id}" style="color:inherit">${esc(p.full_name)}</a></b> <span class="badge mono">${esc(p.patient_code)}</span> ${statusBadge(enc.status)} ${triageBadge(enc.triage_level)}
            <div class="small muted">${esc(p.sex || '')} · DOB ${esc(p.dob || '?')} · Allergies:
              <span class="${p.allergies && p.allergies !== 'NKDA' ? 'allergy' : ''}">${esc(p.allergies || 'not recorded')}</span>
              · Visit ${fmtDate(enc.created_at)} · ${esc(enc.doctor_name)} · Template: ${esc(enc.template ? enc.template.name : 'SOAP')}
              · Written by: ${enc.pipeline_engine === 'claude' ? 'AI' : 'basic offline helper'}</div></div>
          ${approved ? `<div class="row"><a class="btn btn-secondary btn-sm" href="#/patient/${id}">Patient copy</a>
             <button class="btn btn-ghost btn-sm" id="print-note">Print note</button></div>` : ''}
        </div>
      </div>
      ${triageBanner(enc.triage)}
      ${approved
        ? `<div class="alert-box alert-ok" style="margin-bottom:1rem">&#10003; Approved by ${esc(enc.doctor_name)} on ${fmtDate(enc.approved_at)}.
            Saved to the patient record${enc.prescription ? `; prescription ${enc.prescription.status === 'dispensed' ? 'dispensed by pharmacy' : 'sent to the Pharmacy Queue'}` : ''}.</div>`
        : `<div class="alert-box alert-ai" style="margin-bottom:1rem">&#9888; AI DRAFT - Doctor must review and approve. AI is not a doctor.</div>`}
      ${enc.status === 'needs_fix' ? `<div class="alert-box alert-error" style="margin-bottom:1rem">Marked FALSE - edit and fix the note, especially the RED and YELLOW lines, then press TRUE to approve.</div>` : ''}

      <div class="split">
        <div>
          <div class="card">
            <div class="card-title"><h2 style="margin:0">Clinical note</h2>
              ${approved ? '' : '<button class="btn btn-secondary btn-sm" id="save">Save changes &amp; check again</button>'}</div>
            <div id="sections">${sections.map((sec, i) => `
              <div class="section-editor"><label for="sec-${i}">${esc(sec.title)}</label>
                <textarea id="sec-${i}" data-title="${esc(sec.title)}" rows="${Math.max(3, sec.content.split('\n').length + 1)}" ${approved ? 'readonly' : ''}>${esc(sec.content)}</textarea>
              </div>`).join('')}</div>
            <div class="grid grid-2">
              <div class="field"><label for="rx">Prescription (one item per line)</label>
                <textarea id="rx" rows="4" ${approved ? 'readonly' : ''} placeholder="No medicines">${esc(enc.prescription_text || '')}</textarea></div>
              <div class="field"><label for="icd">Diagnosis codes (ICD-10)</label>
                <input type="text" id="icd" value="${esc(enc.icd_codes || '')}" ${approved ? 'readonly' : ''} />
                <div class="small muted" style="margin-top:.3rem">Suggested codes are in the &quot;Billing codes&quot; tab below.</div></div>
            </div>
            <div id="drug-panel">${drugCheckHtml(drugCheck)}</div>
          </div>

          <div class="card">
            <div class="tabs" id="out-tabs">
              <button class="tab active" data-tab="billing">Billing codes</button>
              <button class="tab" data-tab="summary">Patient Summary</button>
              <button class="tab" data-tab="referral">Referral Letter</button>
              <button class="tab" data-tab="letter">Patient Letter</button>
              <button class="tab" data-tab="transcript">Transcript</button>
              <button class="tab" data-tab="facts">Facts found</button>
            </div>
            <div data-pane="billing">
              <h3>Diagnosis codes (ICD-10)</h3>
              <div class="table-wrap"><table class="table"><thead><tr><th>Code</th><th>Description</th><th>Justification</th><th></th></tr></thead><tbody>
              ${(billing.icd10 || []).map((c) => `<tr><td class="mono"><b>${esc(c.code)}</b></td><td>${esc(c.description)}</td>
                <td class="small">${esc(c.justification)}${c.transcript_evidence ? `<div class="muted"><i>"${esc(c.transcript_evidence)}"</i></div>` : ''}</td>
                <td>${approved ? '' : `<button class="btn btn-ghost btn-sm" data-add-icd="${esc(c.code)}">Add</button>`}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">No codes suggested.</td></tr>'}
              </tbody></table></div>
              <h3 style="margin-top:1rem">CPT</h3>
              <ul class="list-plain">${(billing.cpt || []).map((c) => `<li><b class="mono">${esc(c.code)}</b> ${esc(c.description)}<div class="small muted">${esc(c.justification)}</div></li>`).join('') || '<li class="muted">None</li>'}</ul>
            </div>
            <div data-pane="summary" hidden>
              <p class="small muted">Warm, simple summary for the patient (6th-grade level). You can edit it before approving.</p>
              <textarea id="psummary" rows="12" ${approved ? 'readonly' : ''}>${esc(enc.patient_summary || '')}</textarea>
            </div>
            <div data-pane="referral" hidden>
              <div class="row" style="justify-content:flex-end;margin-bottom:.5rem"><button class="btn btn-ghost btn-sm" id="print-ref">Print</button></div>
              <div class="pre">${esc(enc.referral_letter || '')}</div>
            </div>
            <div data-pane="letter" hidden>
              ${approved
                ? `<div class="row" style="margin-bottom:.6rem">
                     <select id="letter-lang" style="width:auto"><option>English</option><option>Kiswahili</option></select>
                     <button class="btn" id="make-letter">&#9993; Generate patient letter</button>
                     <button class="btn btn-ghost btn-sm" id="print-letter" ${enc.patient_letter ? '' : 'hidden'}>Print</button></div>
                   <div class="pre" id="letter-body">${esc(enc.patient_letter || 'No letter yet - one click above.')}</div>`
                : '<div class="locked">&#128274; Patient letters can be generated after you approve the note.</div>'}
            </div>
            <div data-pane="transcript" hidden>
              <h3>Cleaned transcript (Step 1)</h3><div class="pre">${highlightUnclear(enc.clean_transcript || '')}</div>
              <h3 style="margin-top:1rem">Original transcript</h3><div class="pre">${highlightUnclear(enc.raw_transcript || '')}</div>
            </div>
            <div data-pane="facts" hidden><h3>Clinical facts (Step 2)</h3><div class="pre mono small">${esc(JSON.stringify(enc.facts, null, 2) || 'n/a')}</div></div>
          </div>
        </div>

        <div>
          <div class="card">
            <div class="card-title"><h2 style="margin:0">Fact check</h2>
              <span class="small">${audit.counts.unsupported ? `<span class="badge badge-red">${audit.counts.unsupported} red</span>` : ''}
              ${audit.counts.unclear ? `<span class="badge badge-amber">${audit.counts.unclear} yellow</span>` : ''}</span></div>
            <div class="legend" style="margin-bottom:.6rem"><span class="l-ok">said in the conversation</span>
              <span class="l-red">NOT said - please check</span><span class="l-yel">words not heard clearly</span></div>
            <p class="small muted">${esc(audit.summary || '')}</p>
            <div id="audit-lines">${renderAudit(audit)}</div>
          </div>

          <div class="card no-print">
            ${approved ? renderAfterApproval() : `
              <h2>Confirm this note</h2>
              <p class="small muted">Is the draft a TRUE record of this consultation? It cannot be sent to the pharmacy or saved to the patient record until you confirm.</p>
              ${(audit.counts.unsupported || audit.counts.unclear) ? `<label class="checkbox small" style="margin-bottom:.7rem">
                <input type="checkbox" id="ack" /><span>I have reviewed every RED and YELLOW line.</span></label>` : ''}
              <label class="checkbox small" id="drug-ack-wrap" style="margin-bottom:.7rem" ${drugCheck && drugCheck.status === 'red' ? '' : 'hidden'}>
                <input type="checkbox" id="drug-ack" /><span class="allergy">I have reviewed the medicine warnings (interaction / allergy).</span></label>
              <div class="grid grid-2">
                <button class="btn btn-success btn-lg" id="approve">&#10003; TRUE<br/><span class="small">Approve</span></button>
                <button class="btn btn-danger btn-lg" id="reject">&#10007; FALSE<br/><span class="small">Edit &amp; Fix</span></button>
              </div>
              <div class="locked" style="margin-top:.8rem">&#128274; Send to pharmacy - locked until approved</div>`}
          </div>
        </div>
      </div>`;

    wire(approved);
  }

  function renderAudit(audit) {
    if (!audit.lines || !audit.lines.length) return '<div class="muted small">No lines to check.</div>';
    return audit.lines.map((l) => `
      <div class="audit-line ${esc(l.status)}">
        <div><span class="small muted">${esc(l.section)}:</span> ${highlightUnclear(l.text)}</div>
        ${l.status !== 'supported' && l.reason ? `<div class="why">&#9888; ${esc(l.reason)}</div>` : ''}
        ${l.evidence ? `<div class="evidence">"${esc(l.evidence)}"</div>` : ''}
      </div>`).join('');
  }

  function renderAfterApproval() {
    return `<h2>Sent</h2><ul class="list-plain small">
      <li>&#10003; Saved to the patient database (Patient ID ${esc(enc.patient.patient_code)}, ${fmtDate(enc.approved_at)}, ${esc(enc.doctor_name)})</li>
      <li>${enc.prescription ? `&#10003; Prescription in the Pharmacy Queue - <b>${esc(enc.prescription.status)}</b>` : 'No prescription'}</li>
      <li>&#10003; Tasks created from the Plan - <a href="#/tasks">open Task Manager</a></li>
      <li>&#9993; <a href="#" id="goto-letter">Generate patient letter (one click)</a></li>
      <li>&#128100; <a href="#/patient/${id}">Show patient copy</a></li></ul>
      <button class="btn btn-success" id="send-sms" style="width:100%;margin-top:.6rem">&#128241; Send SMS to Patient</button>`;
  }

  function smsModal() {
    api.get(`/api/encounters/${id}/sms-preview`).then((pv) => {
      modal(`
        <div class="row between"><h2 style="margin:0">&#128241; SMS to patient</h2><button class="btn btn-ghost btn-sm" data-close>&#10005;</button></div>
        <p class="small muted">To <b>${esc(pv.patient_name)}</b> · ${esc(pv.to || 'no phone number on file')} · Demo: the SMS is simulated (saved to the SMS outbox).</p>
        <div class="phone-mock"><div class="phone-notch"></div>
          <div class="phone-head">${esc(pv.to || 'Patient')}</div>
          <div class="sms-bubble" id="sms-bubble">${esc(pv.text)}</div>
          <div class="phone-foot small" id="sms-status">Not sent yet</div></div>
        <label for="sms-text" style="margin-top:.8rem">Message (you can edit before sending)</label>
        <textarea id="sms-text" rows="4">${esc(pv.text)}</textarea>
        <div class="row between small"><span id="sms-count"></span>
          <span class="row"><button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-success" id="sms-send">Send SMS</button></span></div>`,
      (m) => {
        const ta = m.querySelector('#sms-text');
        const upd = () => {
          m.querySelector('#sms-bubble').textContent = ta.value;
          const n = ta.value.length;
          m.querySelector('#sms-count').textContent = `${n} characters · ${n <= 160 ? 1 : Math.ceil(n / 153)} SMS`;
        };
        ta.addEventListener('input', upd); upd();
        const sendBtn = m.querySelector('#sms-send');
        sendBtn.onclick = async () => {
          setBusy(sendBtn, true, 'Sending...');
          try {
            await api.post(`/api/encounters/${id}/sms`, { text: ta.value });
            m.querySelector('#sms-status').innerHTML = `&#10003;&#10003; Delivered (simulated) · ${new Date().toLocaleTimeString()}`;
            m.querySelector('#sms-bubble').classList.add('sent');
            sendBtn.dataset.label = '&#10003; Sent';
            setBusy(sendBtn, false);
            sendBtn.disabled = true;
            toast('SMS sent to patient (simulated).', 'ok');
          } catch (err) { toast(err.message, 'error'); setBusy(sendBtn, false); }
        };
      });
    }).catch((e) => toast(e.message, 'error'));
  }

  function collect() {
    return {
      sections: [...view.querySelectorAll('#sections textarea')].map((t) => ({ title: t.dataset.title, content: t.value })),
      prescription_text: view.querySelector('#rx').value,
      icd_codes: view.querySelector('#icd').value,
      patient_summary: view.querySelector('#psummary') ? view.querySelector('#psummary').value : undefined,
    };
  }

  function markEditors(audit) {
    view.querySelectorAll('#sections textarea').forEach((t) => {
      const lines = (audit.lines || []).filter((l) => l.section === t.dataset.title);
      t.classList.toggle('has-red', lines.some((l) => l.status === 'unsupported'));
      t.classList.toggle('has-yellow', lines.some((l) => l.status === 'unclear'));
    });
  }

  function wire(approved) {
    const $ = (s) => view.querySelector(s);
    markEditors(enc.audit || {});
    if (enc.triage_level === 'RED' && !approved && !alerted) { alerted = true; playAlert(); }

    // live drug interaction / allergy check whenever the prescription or plan changes
    const recheckDrugs = debounce(async () => {
      const plan = [...view.querySelectorAll('#sections textarea')].filter((t) => /plan|management|treatment|disposition/i.test(t.dataset.title))
        .map((t) => t.value).join('\n');
      try {
        drugCheck = await api.post('/api/drug-check', { text: `${$('#rx').value}\n${plan}`, patient_id: enc.patient.id });
        $('#drug-panel').innerHTML = drugCheckHtml(drugCheck);
        const wrap = $('#drug-ack-wrap');
        if (wrap) wrap.hidden = drugCheck.status !== 'red';
      } catch { /* offline - keep last result */ }
    }, 700);
    if (!approved) {
      $('#rx').addEventListener('input', recheckDrugs);
      view.querySelectorAll('#sections textarea').forEach((t) => t.addEventListener('input', recheckDrugs));
    }
    $('#out-tabs').addEventListener('click', (e) => {
      const t = e.target.closest('.tab'); if (!t) return;
      view.querySelectorAll('#out-tabs .tab').forEach((b) => b.classList.toggle('active', b === t));
      view.querySelectorAll('[data-pane]').forEach((p) => { p.hidden = p.dataset.pane !== t.dataset.tab; });
    });
    $('#print-ref').onclick = () => printText('Referral letter', enc.referral_letter || '');
    if ($('#print-note')) {
      $('#print-note').onclick = () => printText(`Clinical note - ${enc.patient.full_name}`,
        `${enc.patient.full_name} (${enc.patient.patient_code})\n${fmtDate(enc.approved_at)} - ${enc.doctor_name}\n\n`
        + (enc.final_note || []).map((s) => `${s.title.toUpperCase()}\n${s.content}`).join('\n\n')
        + `\n\nPRESCRIPTION\n${enc.prescription_text || 'None'}\n\nICD-10: ${enc.icd_codes || ''}`);
    }
    view.querySelectorAll('[data-add-icd]').forEach((b) => b.addEventListener('click', () => {
      const codes = $('#icd').value.split(',').map((c) => c.trim()).filter(Boolean);
      if (!codes.includes(b.dataset.addIcd)) codes.push(b.dataset.addIcd);
      $('#icd').value = codes.join(', ');
    }));

    if (approved) {
      const makeLetter = async () => {
        const btn = $('#make-letter');
        setBusy(btn, true, 'Writing letter...');
        try {
          const { letter } = await api.post(`/api/encounters/${id}/letter`, { language: $('#letter-lang').value });
          enc.patient_letter = letter;
          $('#letter-body').textContent = letter;
          $('#print-letter').hidden = false;
          toast('Patient letter ready.', 'ok');
        } catch (e) { toast(e.message, 'error'); } finally { setBusy(btn, false); }
      };
      $('#make-letter').onclick = makeLetter;
      $('#print-letter').onclick = () => printText('Patient letter', enc.patient_letter || '');
      $('#goto-letter').onclick = (e) => { e.preventDefault(); view.querySelector('[data-tab="letter"]').click(); makeLetter(); };
      $('#send-sms').onclick = smsModal;
      return;
    }

    $('#save').onclick = async (e) => {
      setBusy(e.target, true, 'Checking...');
      try {
        const { audit } = await api.put(`/api/encounters/${id}/note`, collect());
        enc.audit = audit;
        view.querySelector('#audit-lines').innerHTML = renderAudit(audit);
        markEditors(audit);
        toast(`Saved. ${audit.counts.unsupported} red, ${audit.counts.unclear} yellow line(s).`, audit.counts.unsupported ? 'error' : 'ok');
      } catch (err) { toast(err.message, 'error'); } finally { setBusy(e.target, false); }
    };

    $('#reject').onclick = async () => {
      try {
        await api.post(`/api/encounters/${id}/reject`);
        enc.status = 'needs_fix';
        drawReview();
        const firstRed = view.querySelector('#sections textarea.has-red, #sections textarea.has-yellow') || view.querySelector('#sections textarea');
        if (firstRed) { firstRed.focus(); firstRed.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
        toast('Marked FALSE. Edit the note, press "Save & re-check", then TRUE to approve.');
      } catch (e) { toast(e.message, 'error'); }
    };

    $('#approve').onclick = async (e) => {
      const btn = e.currentTarget;
      setBusy(btn, true, 'Approving...');
      try {
        const data = {
          ...collect(),
          acknowledged_flags: !!(view.querySelector('#ack') && view.querySelector('#ack').checked),
          acknowledged_drug_warnings: !!(view.querySelector('#drug-ack') && view.querySelector('#drug-ack').checked),
        };
        const res = await api.post(`/api/encounters/${id}/approve`, data);
        enc = res.encounter;
        toast(`Approved. ${res.prescription_id ? 'Prescription sent to pharmacy. ' : ''}${res.tasks_created.length} task(s) created.`, 'ok');
        refreshUnconfirmed();
        drawReview();
      } catch (err) {
        toast(err.message, 'error');
        if (err.status === 409 && /medicine warning/i.test(err.message)) {
          const wrap = view.querySelector('#drug-ack-wrap');
          if (wrap) { wrap.hidden = false; wrap.querySelector('input').focus(); wrap.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
          setBusy(btn, false);
          return;
        }
        if (err.status === 409) {
          // save the edits, refresh the audit, and show the "I have reviewed" checkbox
          try {
            await api.put(`/api/encounters/${id}/note`, collect());
            enc = (await api.get(`/api/encounters/${id}`)).encounter;
            drawReview();
            const ack = view.querySelector('#ack');
            if (ack) { ack.focus(); ack.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
            return;
          } catch { /* fall through */ }
        }
        setBusy(btn, false);
      }
    };
  }

  // voice: "Matibabu, approve" presses TRUE (all safety checks still apply)
  const onVoice = (e) => {
    if (e.detail.command !== 'approve') return;
    const b = view.querySelector('#approve');
    if (b) b.click(); else toast('This note is not waiting for approval.', 'error');
  };
  window.addEventListener('afya:voice', onVoice);

  draw();
  return () => { clearTimeout(timer); window.removeEventListener('afya:voice', onVoice); };
}
