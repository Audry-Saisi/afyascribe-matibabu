// ONLINE / OFFLINE indicator + offline queue with AUTO-SYNC.
//
//  Green  "Online"                - server reachable and internet available (AI notes)
//  Amber  "Offline - local mode"  - server reachable but no internet: notes use the offline engine and
//                                   are upgraded with AI automatically when the internet returns
//  Red    "Offline - no connection" - this device cannot reach the AfyaScribe server (e.g. phone left Wi-Fi).
//                                   Visits are saved ON THIS DEVICE and sent automatically when it reconnects.
import { api, apiUrl } from './api.js';
import { esc, toast } from './ui.js';

const QUEUE_KEY = 'afya-offline-queue';
export const net = { server: true, internet: null, ai: false, sync: null };
let flushing = false;
let onSynced = () => {};

export function queued() {
  try { return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]'); } catch { return []; }
}
function saveQueue(q) {
  try { localStorage.setItem(QUEUE_KEY, JSON.stringify(q)); } catch { /* storage full / blocked */ }
}

/** Save a visit on this device to be generated when the connection returns. */
export function enqueueVisit(item) {
  const q = queued();
  q.push({ ...item, queued_at: new Date().toISOString(), qid: Date.now() });
  saveQueue(q);
  render();
}

function render() {
  const pill = document.getElementById('net-pill');
  if (!pill) return;
  const waiting = queued().length;
  const extra = waiting ? ` · ${waiting} waiting to sync` : '';
  if (!net.server) {
    pill.className = 'net-pill net-off';
    pill.innerHTML = `&#9679; Offline${extra}`;
    pill.title = 'Cannot reach the AfyaScribe server. Your work is saved on this device and will sync automatically.';
  } else if (net.internet === false) {
    pill.className = 'net-pill net-local';
    pill.innerHTML = `&#9679; Offline - local mode${extra}`;
    pill.title = 'No internet. Everything still works and is saved locally; notes use the offline engine'
      + (net.sync && net.sync.ai_configured ? ' and will be upgraded with AI automatically when the internet returns.' : '.');
  } else {
    pill.className = 'net-pill net-on';
    const pend = net.sync && net.sync.pending_ai_sync ? ` · AI sync ${net.sync.pending_ai_sync}` : '';
    pill.innerHTML = `&#9679; Online${extra}${pend}`;
    pill.title = 'Connected. Data is saved in the local database on the hospital computer.';
  }
}

async function flushQueue() {
  const q = queued();
  if (!q.length || flushing) return;
  flushing = true;
  let done = 0;
  for (const item of q) {
    try {
      const { encounter } = await api.post('/api/encounters', {
        patient_id: item.patient_id, template_id: item.template_id, language: item.language,
        note_language: item.note_language, started_at: item.started_at,
      });
      await api.post(`/api/encounters/${encounter.id}/generate`, { raw_transcript: item.transcript });
      saveQueue(queued().filter((x) => x.qid !== item.qid));
      done++;
    } catch (e) {
      if (e.status === 0 || e.status === 401) break;   // still offline / logged out: try again later
      saveQueue(queued().filter((x) => x.qid !== item.qid));
      toast(`Could not sync a saved visit: ${e.message}`, 'error');
    }
  }
  flushing = false;
  if (done) {
    toast(`Back online - synced ${done} saved visit${done === 1 ? '' : 's'}. Drafts are being generated.`, 'ok');
    onSynced();
  }
  render();
}

async function ping() {
  const before = net.server;
  try {
    const res = await fetch(apiUrl('/api/connectivity'), { cache: 'no-store', credentials: 'include' });
    const s = await res.json();
    Object.assign(net, { server: true, internet: s.internet, ai: s.ai_available, sync: s });
  } catch {
    net.server = false;
  }
  if (before && !net.server) toast('Connection lost - you can keep working; visits are saved on this device.', 'error');
  render();
  if (net.server) flushQueue();
}

export function startNetworkMonitor(afterSync) {
  if (afterSync) onSynced = afterSync;
  ping();
  setInterval(ping, 10000);
  window.addEventListener('online', ping);
  window.addEventListener('offline', () => { net.server = false; render(); });
}

export function netSummaryHtml() {
  const q = queued();
  return q.length ? `<div class="alert-box alert-info small">${q.length} visit(s) saved on this device, waiting to sync: `
    + q.map((x) => esc(x.patient_name || 'patient')).join(', ') + '</div>' : '';
}
