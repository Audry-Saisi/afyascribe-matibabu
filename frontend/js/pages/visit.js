// START VISIT: choose patient -> consent -> record / upload / paste -> live draft -> Generate Draft Note.
import { api } from '../api.js';
import { countUnclear, debounce, esc, highlightUnclear, modal, playAlert, setBusy, toast, triageBanner } from '../ui.js';
import { VisitRecorder, extensionFor, formatTime, micProblem } from '../recorder.js';
import { pollJob, renderPipeline } from '../pipeline_status.js';
import { refreshUnconfirmed } from '../app.js';
import { findCommandInText } from '../voice.js';
import { enqueueVisit, net, netSummaryHtml } from '../network.js';
import { openScanner } from '../qr_scan.js';

const AUTOSAVE_KEY = 'afya-visit-autosave';

export async function render(view, { state, query }) {
  const [{ templates, default_template_id }] = await Promise.all([api.get('/api/templates')]);
  const meta = state.meta;
  const s = {
    patient: null, recorder: null, liveText: '', segQueue: Promise.resolve(), edited: false,
    liveBusy: false, livePending: false, generating: false,
    pending: 0,        // audio pieces waiting for local Whisper
    finishing: false,  // Stop pressed, waiting for the last pieces / accurate pass
    startedAt: null,   // when this visit started (for average visit time)
    triageLevel: 'GREEN',
  };

  view.innerHTML = `
  <div id="triage-banner"></div>
  <div id="restore-box"></div>
  ${netSummaryHtml()}
  <ol class="stepper" id="stepper" aria-label="Visit steps">
    <li data-step="1" data-target="card-patient"><span class="st-num">1</span><span><b>Choose patient</b><br/><span class="small">Search or scan</span></span></li>
    <li data-step="2" data-target="card-settings"><span class="st-num">2</span><span><b>Patient agrees</b><br/><span class="small">Tick the consent box</span></span></li>
    <li data-step="3" data-target="card-capture"><span class="st-num">3</span><span><b>Conversation</b><br/><span class="small">Record, upload or type</span></span></li>
    <li data-step="4" data-target="card-generate"><span class="st-num">4</span><span><b>Generate note</b><br/><span class="small">Then check &amp; approve</span></span></li>
  </ol>
  <div class="split">
    <div>
      <!-- 1. Patient -->
      <div class="card" id="card-patient">
        <div class="card-title"><h2 style="margin:0">1. Patient</h2>
          <div class="row"><button class="btn btn-secondary btn-sm" id="scan-qr">&#128247; Scan QR</button>
          <button class="btn btn-secondary btn-sm" id="new-patient">+ New patient / Scan ID</button></div></div>
        <div id="patient-selected" hidden></div>
        <div id="patient-search-box">
          <input type="search" id="patient-q" placeholder="Search by name, Patient ID (AFY-...), phone or national ID" />
          <div id="patient-results" style="margin-top:.5rem"></div>
        </div>
      </div>

      <!-- 2. Visit settings & consent -->
      <div class="card" id="card-settings">
        <h2>2. Visit settings and patient permission</h2>
        <div class="grid grid-3">
          <div class="field"><label>Note layout (template)</label><select id="tpl">${templates.map((t) =>
            `<option value="${t.id}" ${t.id === default_template_id ? 'selected' : ''}>${esc(t.name)}${t.builtin ? '' : ' (mine)'}</option>`).join('')}</select></div>
          <div class="field"><label>Language the patient speaks</label><select id="lang">${meta.languages.map((l) => `<option>${esc(l)}</option>`).join('')}</select></div>
          <div class="field"><label>Language for the note</label><select id="note-lang">${meta.note_languages.map((l) =>
            `<option ${l === state.user.note_language ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></div>
        </div>
        <label class="checkbox"><input type="checkbox" id="consent" />
          <span>The patient has given permission to record this consultation. <span class="muted small">(Mgonjwa amekubali mazungumzo yarekodiwe.)</span></span></label>
      </div>

      <!-- 3. Capture -->
      <div class="card" id="card-capture">
        <h2>3. Capture the conversation</h2>
        <div class="tabs" id="cap-tabs">
          <button class="tab active" data-tab="record">&#127908; Record</button>
          <button class="tab" data-tab="upload">&#128228; Upload audio</button>
          <button class="tab" data-tab="paste">&#9997; Type / paste</button>
        </div>
        <div data-pane="record">
          <div id="mic-warning" class="alert-box alert-info small" hidden></div>
          <div class="recorder" style="margin:.4rem 0 .8rem">
            <span class="rec-dot" id="rec-dot"></span><span class="rec-time" id="rec-time">00:00</span>
            <div class="level"><div id="rec-level"></div></div>
          </div>
          <div class="row">
            <button class="btn" id="rec-start">&#9679; Start recording</button>
            <button class="btn btn-secondary" id="rec-pause" hidden>&#10074;&#10074; Pause</button>
            <button class="btn btn-danger" id="rec-stop" hidden>&#9632; Stop</button>
            <label class="checkbox small" style="margin:0"><input type="checkbox" id="accurate" />
              <span>When I stop, listen again with the slower, more accurate model</span></label>
          </div>
          <div class="small muted" id="rec-status" style="margin-top:.5rem">Audio is transcribed by local Whisper on this computer. Nothing is uploaded to the internet.</div>
        </div>
        <div data-pane="upload" hidden>
          <p class="small muted">Upload a recording (e.g. from your phone's voice recorder): mp3, m4a, wav, ogg, webm.</p>
          <input type="file" id="audio-file" accept="audio/*,.m4a,.mp3,.wav,.ogg,.webm" />
          <button class="btn btn-secondary" id="audio-upload" style="margin-top:.6rem">Transcribe file</button>
        </div>
        <div data-pane="paste" hidden>
          <p class="small muted">Type or paste the conversation below. Example:
            <a href="#" id="example-fill">"Patient has headache 3 days, fever, temp 38.5, thinks its malaria"</a></p>
        </div>

        <div class="field" style="margin-top:1rem">
          <div class="row between"><label for="transcript" style="margin:0">Transcript (editable)</label>
            <span class="small" id="unclear-count"></span></div>
          <textarea id="transcript" rows="10" placeholder="The transcript appears here while you record. You can also type."></textarea>
        </div>
        <div id="transcript-preview" class="pre small" hidden></div>
      </div>

      <!-- 4. Generate (stays visible at the bottom of the screen) -->
      <div class="card generate-bar" id="card-generate">
        <div class="small alert-ai" style="padding:.35rem .6rem;border-radius:8px;margin-bottom:.5rem">AI DRAFT - Doctor must review and approve. AI is not a doctor.</div>
        <button class="btn btn-lg" id="generate" style="width:100%">&#10024; Generate Draft Note (Steps 1-5)</button>
        <div class="small muted" id="gen-hint" style="margin-top:.35rem;text-align:center"></div>
        <div id="pipeline" style="margin-top:1rem" hidden></div>
      </div>
    </div>

    <!-- Live agent -->
    <div class="card live-draft">
      <div class="card-title"><h2 style="margin:0">Live Draft</h2>
        <span class="small muted" id="live-status"><span class="live-dot"></span>waiting</span></div>
      <p class="small muted" style="margin-top:-.4rem">Updates in real time while you consult. The final note is re-built and audited when you press Generate.</p>
      <div id="live-body" class="muted small">Start recording or typing to see the draft.</div>
    </div>
  </div>`;

  const $ = (sel) => view.querySelector(sel);
  const transcriptEl = $('#transcript');

  // ---------------- patient search / select
  const renderSelected = () => {
    const box = $('#patient-selected');
    if (!s.patient) { box.hidden = true; $('#patient-search-box').hidden = false; return; }
    const p = s.patient;
    box.hidden = false;
    $('#patient-search-box').hidden = true;
    box.innerHTML = `<div class="selected-patient row between">
      <div><b>${esc(p.full_name)}</b> <span class="mono badge">${esc(p.patient_code)}</span><br/>
      <span class="small muted">${esc(p.sex || '')} · DOB ${esc(p.dob || '?')} · ${esc(p.phone || '')} · ${esc(p.county || '')}</span><br/>
      <span class="small">Allergies: <span class="${p.allergies && p.allergies !== 'NKDA' ? 'allergy' : ''}">${esc(p.allergies || 'not recorded')}</span></span>
      · <a href="#/profile/${p.id}" class="small">profile &amp; history</a></div>
      <button class="btn btn-ghost btn-sm" id="change-patient">Change</button></div>`;
    box.querySelector('#change-patient').onclick = () => { s.patient = null; renderSelected(); };
    if (!s.startedAt) s.startedAt = new Date().toISOString();
    autosave();
  };
  const search = debounce(async () => {
    const q = $('#patient-q').value.trim();
    try {
      const { patients } = await api.get(`/api/patients?q=${encodeURIComponent(q)}`);
      $('#patient-results').innerHTML = patients.map((p, i) => `
        <div class="patient-pick" data-i="${i}"><span><b>${esc(p.full_name)}</b> <span class="small muted">${esc(p.sex || '')}, ${esc(p.dob || '')}</span></span>
        <span class="mono small">${esc(p.patient_code)}</span></div>`).join('') || '<div class="muted small">No patient found. Register a new patient.</div>';
      $('#patient-results').querySelectorAll('.patient-pick').forEach((el) => el.addEventListener('click', () => {
        s.patient = patients[Number(el.dataset.i)]; renderSelected();
      }));
    } catch (e) { toast(e.message, 'error'); }
  }, 250);
  $('#patient-q').addEventListener('input', search);
  search();
  if (query.get('patient')) {
    api.get(`/api/patients/${query.get('patient')}`).then(({ patient }) => { s.patient = patient; renderSelected(); }).catch(() => {});
  }
  $('#new-patient').onclick = () => newPatientModal((p) => { s.patient = p; renderSelected(); });
  $('#scan-qr').onclick = openScanner;

  // ---------------- autosave on this device (survives a reload, Wi-Fi loss or flat battery on the server side)
  function autosave() {
    try {
      const text = transcriptEl ? transcriptEl.value : '';
      if (!text.trim() && !s.patient) return;
      localStorage.setItem(AUTOSAVE_KEY, JSON.stringify({ patient: s.patient, transcript: text, at: new Date().toISOString() }));
    } catch { /* storage blocked */ }
  }
  function clearAutosave() { try { localStorage.removeItem(AUTOSAVE_KEY); } catch { /* ignore */ } }

  // ---------------- tabs
  $('#cap-tabs').addEventListener('click', (e) => {
    const t = e.target.closest('.tab'); if (!t) return;
    view.querySelectorAll('#cap-tabs .tab').forEach((b) => b.classList.toggle('active', b === t));
    view.querySelectorAll('[data-pane]').forEach((p) => { p.hidden = p.dataset.pane !== t.dataset.tab; });
  });
  $('#example-fill').onclick = (e) => {
    e.preventDefault();
    transcriptEl.value = 'Doctor: Habari, unaumwa na nini?\nPatient: Nina homa siku tatu, kichwa inauma na mwili inauma.\n'
      + 'Doctor: Patient has headache 3 days, fever, temp 38.5, thinks its malaria. We will do a malaria RDT.\n'
      + 'Doctor: Take paracetamol 1 g three times a day for 3 days and come back in 3 days if no better.';
    onTranscriptChange(true);
  };

  // ---------------- transcript + live draft
  const updatePreview = () => {
    const text = transcriptEl.value;
    const n = countUnclear(text);
    $('#unclear-count').innerHTML = n ? `<mark class="unclear">${n} unclear - please check</mark>` : '';
    const prev = $('#transcript-preview');
    prev.hidden = !n;
    if (n) prev.innerHTML = highlightUnclear(text);
  };
  const liveDraft = async () => {
    const text = transcriptEl.value.trim();
    if (!text) return;
    if (s.liveBusy) { s.livePending = true; return; }
    s.liveBusy = true;
    $('#live-status').innerHTML = '<span class="live-dot busy"></span>updating...';
    try {
      const d = await api.post('/api/live-draft', { transcript: text, template_id: Number($('#tpl').value), note_language: $('#note-lang').value });
      $('#live-body').innerHTML = d.sections.map((sec) => `<div class="ld-section"><h4>${esc(sec.title)}</h4><div>${highlightUnclear(sec.content)}</div></div>`).join('');
      showTriage(d.triage);
      $('#live-status').innerHTML = `<span class="live-dot"></span>updated ${new Date().toLocaleTimeString()}${d.engine === 'offline' ? ' (offline)' : ''}`;
    } catch (e) {
      $('#live-status').innerHTML = `<span class="allergy">${esc(e.message)}</span>`;
    } finally {
      s.liveBusy = false;
      if (s.livePending) { s.livePending = false; liveDraft(); }
    }
  };
  const liveDraftSoon = debounce(liveDraft, 2500);

  // Tells the doctor what is happening and whether Generate can be pressed yet.
  const updateGenHint = () => {
    const hint = $('#gen-hint');
    if (!hint) return;
    const len = transcriptEl.value.trim().length;
    if (s.recorder) hint.textContent = 'Recording... press Stop when the consultation ends.';
    else if (s.pending || s.finishing) hint.innerHTML = '&#9203; Transcribing audio on this computer... please wait.';
    else if (!s.patient) hint.textContent = 'Choose the patient in step 1 first.';
    else if (len < 15) hint.textContent = 'No transcript yet - record, upload audio, or type the conversation in step 3.';
    else hint.innerHTML = '&#10003; Ready - press Generate to create the draft note.';
    // step guide at the top: tick finished steps, highlight the next one
    const done = { 1: !!s.patient, 2: $('#consent').checked, 3: len >= 15 && !s.recorder && !s.pending && !s.finishing, 4: s.generating };
    const next = [1, 2, 3, 4].find((n) => !done[n]) || 4;
    view.querySelectorAll('#stepper li').forEach((li) => {
      const n = Number(li.dataset.step);
      li.classList.toggle('done', done[n] && n !== 4);
      li.classList.toggle('current', n === next);
      li.querySelector('.st-num').innerHTML = done[n] && n !== 4 ? '&#10003;' : n;
    });
  };
  $('#consent').addEventListener('change', () => updateGenHint());
  view.querySelectorAll('#stepper li').forEach((li) => li.addEventListener('click', () => {
    const card = view.querySelector(`#${li.dataset.target}`);
    if (card) { card.scrollIntoView({ behavior: 'smooth', block: 'center' }); card.classList.add('flash'); setTimeout(() => card.classList.remove('flash'), 1200); }
  }));
  const showTranscribing = () => {
    if (s.pending > 0) {
      $('#rec-status').innerHTML = `&#9203; Transcribing locally... ${s.pending} audio piece${s.pending === 1 ? '' : 's'} waiting `
        + '(the first one can take up to a minute while Whisper starts).';
    }
    updateGenHint();
  };
  // RED flags -> big banner + alert sound (once per new emergency); YELLOW -> notice
  function showTriage(tri) {
    if (!tri) return;
    const box = $('#triage-banner');
    if (!box) return;
    box.innerHTML = triageBanner(tri);
    if (tri.level === 'RED' && s.triageLevel !== 'RED') {
      playAlert();
      box.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
    s.triageLevel = tri.level;
  }
  const onTranscriptChange = (byUser) => { if (byUser) s.edited = true; updatePreview(); liveDraftSoon(); updateGenHint(); autosave(); };
  const hintTimer = setInterval(updateGenHint, 1500);
  transcriptEl.addEventListener('input', () => onTranscriptChange(true));

  // ---------------- recording
  const problem = micProblem();
  if (problem) { $('#mic-warning').hidden = false; $('#mic-warning').textContent = problem; $('#rec-start').disabled = true; }

  const sendSegment = (blob) => {
    s.pending += 1;
    showTranscribing();
    s.segQueue = s.segQueue.then(async () => {
      const fd = new FormData();
      fd.append('audio', blob, `segment.${extensionFor(blob.type)}`);
      fd.append('live', '1');
      fd.append('language', $('#lang').value);
      try {
        const r = await api.upload('/api/transcribe', fd);
        // hands-free voice command spoken during the visit: "Matibabu, generate note"
        const voiceCmd = findCommandInText(r.text);
        if (voiceCmd) {
          r.text = voiceCmd.cleaned;
          setTimeout(() => window.dispatchEvent(new CustomEvent('afya:voice', { detail: { command: voiceCmd.command } })), 0);
          toast(`\u{1F3A4} Heard: "Matibabu, ${voiceCmd.command}"`, 'ok');
        }
        if (r.text) {
          s.liveText += (s.liveText ? '\n' : '') + r.text;
          if (!s.edited) transcriptEl.value = s.liveText;
          else transcriptEl.value += '\n' + r.text;
          onTranscriptChange(false);
        }
      } catch (e) {
        toast(`Transcription problem: ${e.message}`, 'error');
      } finally {
        s.pending -= 1;
        if (s.pending > 0) showTranscribing();
        else if (s.recorder) $('#rec-status').textContent = 'Recording... the transcript updates about every 12 seconds (local Whisper).';
        updateGenHint();
      }
    });
  };

  const setRecUI = (st) => {
    $('#rec-start').hidden = st !== 'idle';
    $('#rec-pause').hidden = st === 'idle';
    $('#rec-stop').hidden = st === 'idle';
    $('#rec-pause').innerHTML = st === 'paused' ? '&#9654; Resume' : '&#10074;&#10074; Pause';
    $('#rec-dot').classList.toggle('on', st === 'recording');
  };

  $('#rec-start').onclick = async () => {
    if (!$('#consent').checked) { toast('Tick the patient consent box before recording.', 'error'); $('#consent').focus(); return; }
    s.recorder = new VisitRecorder({
      onSegment: sendSegment,
      onLevel: (l) => { const el = $('#rec-level'); if (el) el.style.width = `${Math.round(l * 100)}%`; },
      onTick: (sec) => { const el = $('#rec-time'); if (el) el.textContent = formatTime(sec); },
    });
    try {
      await s.recorder.start();
      if (!s.startedAt) s.startedAt = new Date().toISOString();
      s.liveText = transcriptEl.value.trim();
      s.edited = false;
      setRecUI('recording');
      $('#rec-status').textContent = 'Recording... the transcript updates about every 12 seconds (local Whisper).';
    } catch (e) { toast(e.message, 'error'); s.recorder = null; }
  };
  $('#rec-pause').onclick = () => {
    if (!s.recorder) return;
    if (s.recorder.state === 'recording') { s.recorder.pause(); setRecUI('paused'); }
    else { s.recorder.resume(); setRecUI('recording'); }
  };
  $('#rec-stop').onclick = async () => {
    if (!s.recorder) return;
    s.finishing = true;
    $('#rec-status').innerHTML = '&#9203; Stopped. Finishing the transcription on this computer... please wait.';
    const full = await s.recorder.stop();
    setRecUI('idle');
    s.recorder = null;
    updateGenHint();
    await s.segQueue;
    s.finishing = false;
    updateGenHint();
    if (!transcriptEl.value.trim()) {
      $('#rec-status').textContent = 'No speech was detected. Check the microphone (Windows Settings > Sound > Input), speak closer, or upload / type the conversation.';
    }
    if (full && $('#accurate').checked) {
      s.finishing = true;
      updateGenHint();
      $('#rec-status').textContent = 'Improving the transcript with the accurate local model... (this can take a minute)';
      const fd = new FormData();
      fd.append('audio', full, `visit.${extensionFor(full.type)}`);
      fd.append('language', $('#lang').value);
      try {
        const r = await api.upload('/api/transcribe', fd);
        if (r.text && !s.edited) { transcriptEl.value = r.text; onTranscriptChange(false); $('#rec-status').textContent = 'Accurate transcript ready. Check yellow words, then Generate.'; }
        else if (r.text) {
          $('#rec-status').innerHTML = 'Accurate transcript ready, but you edited the text. <button class="btn btn-sm btn-secondary" id="use-accurate">Replace with accurate transcript</button>';
          $('#use-accurate').onclick = () => { transcriptEl.value = r.text; s.edited = false; onTranscriptChange(false); $('#rec-status').textContent = 'Replaced.'; };
        }
      } catch (e) { $('#rec-status').textContent = `${e.message} (live transcript kept).`; }
      s.finishing = false;
      updateGenHint();
    } else if (transcriptEl.value.trim()) {
      $('#rec-status').textContent = 'Recording stopped. Check the transcript (yellow = unclear words), then press Generate.';
    }
  };

  // ---------------- upload
  $('#audio-upload').onclick = async () => {
    const f = $('#audio-file').files[0];
    if (!f) { toast('Choose an audio file first.', 'error'); return; }
    const btn = $('#audio-upload');
    setBusy(btn, true, 'Transcribing locally... (may take a few minutes)');
    const fd = new FormData();
    fd.append('audio', f, f.name);
    fd.append('language', $('#lang').value);
    try {
      const r = await api.upload('/api/transcribe', fd);
      transcriptEl.value = (transcriptEl.value ? transcriptEl.value + '\n' : '') + r.text;
      onTranscriptChange(false);
      toast(`Transcribed (${r.language || 'auto'}). ${r.unclear_count ? r.unclear_count + ' unclear word(s) marked yellow.' : ''}`, 'ok');
    } catch (e) { toast(e.message, 'error'); } finally { setBusy(btn, false); }
  };

  // ---------------- generate (Steps 1-5)
  $('#generate').onclick = async () => {
    if (s.generating) return;
    if (!s.patient) { toast('Choose or register the patient first (step 1).', 'error'); return; }
    if (s.recorder) { toast('Stop the recording first.', 'error'); return; }
    if (s.pending || s.finishing) { toast('Still transcribing the audio - please wait a moment.', 'error'); return; }
    const text = transcriptEl.value.trim();
    if (text.length < 15) { toast('The transcript is empty. Record, upload or type the conversation.', 'error'); return; }
    const visitData = {
      patient_id: s.patient.id, patient_name: s.patient.full_name, template_id: Number($('#tpl').value),
      language: $('#lang').value, note_language: $('#note-lang').value, started_at: s.startedAt, transcript: text,
    };
    const saveOffline = () => {
      enqueueVisit(visitData);
      clearAutosave();
      toast('No connection - the visit is SAVED ON THIS DEVICE and will be generated automatically when the connection returns.', 'ok');
      transcriptEl.value = '';
      updateGenHint();
    };
    if (!net.server) { saveOffline(); return; }
    s.generating = true;
    const btn = $('#generate');
    setBusy(btn, true, 'Generating draft...');
    const box = $('#pipeline');
    box.hidden = false;
    let encounterId = null;
    try {
      const { encounter } = await api.post('/api/encounters', {
        patient_id: visitData.patient_id, template_id: visitData.template_id, language: visitData.language,
        note_language: visitData.note_language, started_at: visitData.started_at,
      });
      clearAutosave();
      encounterId = encounter.id;
      const { job_id, steps } = await api.post(`/api/encounters/${encounter.id}/generate`, { raw_transcript: text });
      renderPipeline(box, steps, { step: 0, status: 'running' });
      await pollJob(job_id, steps, box);
      refreshUnconfirmed();
      toast('Draft ready - please review and approve.', 'ok');
      location.hash = `#/review/${encounter.id}`;
    } catch (e) {
      if (!encounterId && e.status === 0) {
        s.generating = false;
        setBusy(btn, false);
        box.hidden = true;
        saveOffline();
        return;
      }
      if (encounterId && e.status === 0) {
        // Lost connection after the visit was saved: the laptop keeps generating. Open the review page,
        // which waits for the draft and shows it when ready.
        toast('Connection was interrupted - opening the visit; the draft continues on the laptop.');
        location.hash = `#/review/${encounterId}`;
        return;
      }
      toast(e.message, 'error');
      s.generating = false;
      setBusy(btn, false);
    }
  };

  // ---------------- voice commands: "Matibabu, start visit / generate note"
  const onVoice = async (e) => {
    const cmd = e.detail.command;
    if (cmd === 'start') {
      if (s.recorder) { toast('Already recording.'); return; }
      if (!s.patient) { toast('Voice: choose the patient first (step 1), then say "Matibabu, start visit" again.', 'error'); return; }
      if (!$('#consent').checked) { toast('Voice: tick the patient consent box first.', 'error'); $('#consent').focus(); return; }
      view.querySelector('[data-tab="record"]').click();
      $('#rec-start').click();
    } else if (cmd === 'generate') {
      if (s.recorder) {
        await $('#rec-stop').onclick();          // stop, wait for the transcript, then generate
      }
      const waitReady = () => new Promise((res) => {
        const t = setInterval(() => { if (!s.pending && !s.finishing) { clearInterval(t); res(); } }, 300);
      });
      await waitReady();
      $('#generate').click();
    }
  };
  window.addEventListener('afya:voice', onVoice);
  if (window.__pendingVoiceCommand) {
    const cmd = window.__pendingVoiceCommand;
    window.__pendingVoiceCommand = null;
    setTimeout(() => onVoice({ detail: { command: cmd } }), 300);
  }

  // ---------------- offer to restore an unfinished visit saved on this device
  try {
    const saved = JSON.parse(localStorage.getItem(AUTOSAVE_KEY) || 'null');
    if (saved && saved.transcript && saved.transcript.trim()) {
      const rb = $('#restore-box');
      rb.innerHTML = `<div class="alert-box alert-info row between" style="margin-bottom:1rem">
        <span>Unfinished visit saved on this device${saved.patient ? ` for <b>${esc(saved.patient.full_name)}</b>` : ''} (${new Date(saved.at).toLocaleString()}).</span>
        <span class="row"><button class="btn btn-sm" id="rs-yes">Restore</button><button class="btn btn-ghost btn-sm" id="rs-no">Discard</button></span></div>`;
      rb.querySelector('#rs-yes').onclick = () => {
        if (saved.patient) { s.patient = saved.patient; renderSelected(); }
        transcriptEl.value = saved.transcript; onTranscriptChange(true); rb.innerHTML = '';
      };
      rb.querySelector('#rs-no').onclick = () => { clearAutosave(); rb.innerHTML = ''; };
    }
  } catch { /* ignore */ }

  // stop the microphone if the doctor navigates away mid-recording
  return () => { clearInterval(hintTimer); window.removeEventListener('afya:voice', onVoice); if (s.recorder) s.recorder.stop(); };
}

function newPatientModal(onCreated) {
  modal(`
    <h2>Register patient</h2>
    <div class="alert-box alert-info small">Scan an ID card, NHIF/SHA card or form to fill the details automatically (Vision AI). Check every field.</div>
    <div class="row" style="margin:.7rem 0">
      <input type="file" id="doc-file" accept="image/*,application/pdf" capture="environment" class="grow" />
      <button class="btn btn-secondary btn-sm" id="doc-scan">Scan &amp; extract</button>
    </div>
    <div id="doc-extra" class="small muted"></div>
    <div class="grid grid-2">
      <div class="field"><label>Full name *</label><input type="text" id="np-name" /></div>
      <div class="field"><label>National ID</label><input type="text" id="np-id" /></div>
      <div class="field"><label>Date of birth</label><input type="date" id="np-dob" /></div>
      <div class="field"><label>Sex</label><select id="np-sex"><option></option><option>Female</option><option>Male</option></select></div>
      <div class="field"><label>Phone</label><input type="text" id="np-phone" placeholder="07..." /></div>
      <div class="field"><label>County</label><input type="text" id="np-county" /></div>
    </div>
    <div class="field"><label>Allergies</label><input type="text" id="np-allergies" placeholder="NKDA, or list allergies" /></div>
    <div class="row" style="justify-content:flex-end"><button class="btn btn-ghost" data-close>Cancel</button><button class="btn" id="np-save">Save patient</button></div>`,
  (m, close) => {
    const q = (s) => m.querySelector(s);
    q('#doc-scan').onclick = async () => {
      const f = q('#doc-file').files[0];
      if (!f) { toast('Choose a photo or PDF first.', 'error'); return; }
      const btn = q('#doc-scan');
      setBusy(btn, true, 'Reading...');
      const fd = new FormData();
      fd.append('file', f, f.name);
      try {
        const { fields } = await api.upload('/api/documents/extract', fd);
        if (fields.full_name) q('#np-name').value = fields.full_name;
        if (fields.national_id) q('#np-id').value = fields.national_id;
        if (/^\d{4}-\d{2}-\d{2}$/.test(fields.date_of_birth || '')) q('#np-dob').value = fields.date_of_birth;
        const sex = (fields.sex || '').toLowerCase();
        if (sex.startsWith('f')) q('#np-sex').value = 'Female'; else if (sex.startsWith('m')) q('#np-sex').value = 'Male';
        if (fields.phone) q('#np-phone').value = fields.phone;
        if (fields.county) q('#np-county').value = fields.county;
        const extra = (fields.other_fields || []).map((o) => `${esc(o.label)}: ${esc(o.value)}`).join(' · ');
        q('#doc-extra').innerHTML = `Extracted from <b>${esc(fields.document_type || 'document')}</b>${fields.age ? ` · Age: <b>${esc(fields.age)}</b>` : ''}`
          + `${extra ? '<br/>' + extra : ''}${fields.confidence_note ? '<br/>' + esc(fields.confidence_note) : ''}`;
        toast('Details extracted - please check them.', 'ok');
      } catch (e) { toast(e.message, 'error'); } finally { setBusy(btn, false); }
    };
    q('#np-save').onclick = async () => {
      try {
        const { patient } = await api.post('/api/patients', {
          full_name: q('#np-name').value, national_id: q('#np-id').value, dob: q('#np-dob').value, sex: q('#np-sex').value,
          phone: q('#np-phone').value, county: q('#np-county').value, allergies: q('#np-allergies').value,
        });
        toast(`Registered ${patient.full_name} (${patient.patient_code})`, 'ok');
        close();
        onCreated(patient);
      } catch (e) { toast(e.message, 'error'); }
    };
  });
}
