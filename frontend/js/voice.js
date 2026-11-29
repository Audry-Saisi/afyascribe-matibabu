// VOICE COMMANDS - "Matibabu, start visit" / "Matibabu, generate note" / "Matibabu, approve".
//
// Fully local: a short clip is recorded and understood by the LOCAL Whisper server (no cloud
// speech service). While a visit is being recorded, the same phrases are also detected inside the
// live transcript, so the doctor can stay hands-free. Demo buttons simulate each command.
import { api } from './api.js';
import { esc, toast } from './ui.js';
import { getSupportedMimeType, extensionFor, micProblem } from './recorder.js';

const LABELS = { start: 'Start visit', generate: 'Generate note', approve: 'Approve' };
const WAKE = /\b(m[ae]t[iy]\s*-?\s*bab[uoa]+|matibabu)\b/i;
const COMMANDS = [
  ['start', /\b(start (the |a )?visit|start recording|begin (the )?visit|anza (ziara|kurekodi))\b/i],
  ['generate', /\b(generate( the| a)?( draft)?( note)?|create (the )?note|tengeneza)\b/i],
  ['approve', /\b(approve|approved|confirm|kubali|thibitisha)\b/i],
];

/** Find "Matibabu, <command>" inside transcript text. Returns {command, cleaned} or null. */
export function findCommandInText(text) {
  const sentences = String(text || '').split(/(?<=[.!?\n])\s*/);
  for (const s of sentences) {
    if (!WAKE.test(s)) continue;
    const hit = COMMANDS.find(([, re]) => re.test(s));
    if (hit) return { command: hit[0], cleaned: String(text).replace(s, '').replace(/\n{2,}/g, '\n').trim() };
  }
  return null;
}

/** Run a command: pages listen for the 'afya:voice' event. */
export function runVoiceCommand(command, source = 'voice') {
  if (!LABELS[command]) return;
  toast(`\u{1F3A4} ${source === 'demo' ? 'Simulated' : 'Voice'} command: "Matibabu, ${LABELS[command].toLowerCase()}"`, 'ok');
  const onVisit = location.hash.startsWith('#/visit');
  const onReview = location.hash.startsWith('#/review/');
  if (command === 'start' && !onVisit) {
    window.__pendingVoiceCommand = 'start';     // the Start Visit page picks this up when it opens
    location.hash = '#/visit';
    return;
  }
  if (command === 'generate' && !onVisit) { toast('Open Start Visit to generate a note.', 'error'); return; }
  if (command === 'approve' && !onReview) { toast('Open a draft note (Review page) to approve it.', 'error'); return; }
  window.dispatchEvent(new CustomEvent('afya:voice', { detail: { command } }));
}

async function listenOnce(statusEl, button) {
  const problem = micProblem();
  if (problem) { statusEl.textContent = problem; return; }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (e) { statusEl.textContent = `Microphone error: ${e.message}`; return; }
  const mime = getSupportedMimeType();
  const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const chunks = [];
  rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  button.disabled = true;
  statusEl.innerHTML = '<span class="rec-dot on" style="display:inline-block;vertical-align:middle"></span> Listening... say "Matibabu, ..." (4 seconds)';
  rec.start();
  await new Promise((r) => setTimeout(r, 4000));
  await new Promise((r) => { rec.onstop = r; rec.stop(); });
  stream.getTracks().forEach((t) => t.stop());
  statusEl.textContent = 'Understanding (local Whisper)...';
  const fd = new FormData();
  fd.append('audio', new Blob(chunks, { type: mime || 'audio/webm' }), `voice.${extensionFor(mime)}`);
  try {
    const r = await api.upload('/api/voice-command', fd);
    if (r.command) {
      statusEl.innerHTML = `Heard: "<b>${esc(r.heard)}</b>" &rarr; ${LABELS[r.command]}`;
      runVoiceCommand(r.command);
    } else {
      statusEl.innerHTML = `Heard: "${esc(r.heard || '(nothing)')}" - no command recognised. Try "Matibabu, start visit".`;
    }
  } catch (e) { statusEl.textContent = e.message; } finally { button.disabled = false; }
}

export function initVoice() {
  const btn = document.getElementById('voice-btn');
  const panel = document.getElementById('voice-panel');
  btn.hidden = false;
  panel.innerHTML = `
    <div class="row between"><b>&#127908; Voice commands</b><button class="btn btn-ghost btn-sm" id="vp-close">&#10005;</button></div>
    <p class="small muted" style="margin:.4rem 0">Say <b>"Matibabu, start visit"</b>, <b>"Matibabu, generate note"</b> or <b>"Matibabu, approve"</b>.
      Understood on this computer by local Whisper. While recording a visit, just say the command - it is detected in the live transcript.</p>
    <button class="btn" id="vp-listen" style="width:100%">&#127908; Listen now (4 s)</button>
    <div class="small" id="vp-status" style="margin:.5rem 0;min-height:1.2em"></div>
    <div class="small muted">Demo - simulate a command:</div>
    <div class="row" style="margin-top:.3rem">
      <button class="btn btn-secondary btn-sm" data-sim="start">"Start visit"</button>
      <button class="btn btn-secondary btn-sm" data-sim="generate">"Generate note"</button>
      <button class="btn btn-secondary btn-sm" data-sim="approve">"Approve"</button>
    </div>`;
  btn.onclick = () => { panel.hidden = !panel.hidden; };
  panel.querySelector('#vp-close').onclick = () => { panel.hidden = true; };
  panel.querySelector('#vp-listen').onclick = (e) => listenOnce(panel.querySelector('#vp-status'), e.currentTarget);
  panel.querySelectorAll('[data-sim]').forEach((b) => b.addEventListener('click', () => { panel.hidden = true; runVoiceCommand(b.dataset.sim, 'demo'); }));
}
