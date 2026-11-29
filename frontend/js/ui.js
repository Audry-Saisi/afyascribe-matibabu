// Shared UI helpers.

export function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// Escape text, then highlight [Unclear - Please Check ...] markers in YELLOW.
export function highlightUnclear(text) {
  return esc(text).replace(/\[Unclear - Please Check[^\]]*\]/g, (m) => `<mark class="unclear" title="Not heard clearly - please check">${m}</mark>`);
}

export function countUnclear(text) {
  return (String(text || '').match(/\[Unclear - Please Check[^\]]*\]/g) || []).length;
}

export function toast(message, type = '') {
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.setAttribute('role', type === 'error' ? 'alert' : 'status');
  el.title = 'Click to close';
  const icon = type === 'error' ? '&#9888;' : type === 'ok' ? '&#10004;' : '&#8505;';
  el.innerHTML = `<span class="toast-icon">${icon}</span><span class="toast-text"></span><span class="toast-x" aria-hidden="true">&#10005;</span>`;
  el.querySelector('.toast-text').textContent = message;
  el.addEventListener('click', () => el.remove());
  document.getElementById('toast-root').appendChild(el);
  setTimeout(() => el.remove(), type === 'error' ? 8000 : 4500);
}

export function fmtDate(iso, withTime = true) {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return withTime
    ? d.toLocaleString(undefined, { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' });
}

export function statusBadge(status) {
  const labels = { draft: 'Unconfirmed', needs_fix: 'Needs fix', approved: 'Approved', processing: 'Generating...', recording: 'In progress', failed: 'Failed' };
  return `<span class="badge status-${esc(status)}">${esc(labels[status] || status)}</span>`;
}

export function modal(html, onMount) {
  const root = document.getElementById('modal-root');
  root.innerHTML = `<div class="modal-backdrop"><div class="modal">${html}</div></div>`;
  const close = () => { root.innerHTML = ''; };
  root.querySelector('.modal-backdrop').addEventListener('click', (e) => { if (e.target.classList.contains('modal-backdrop')) close(); });
  root.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', close));
  if (onMount) onMount(root.querySelector('.modal'), close);
  return close;
}

export function confirmBox(message, okLabel = 'Yes') {
  return new Promise((resolve) => {
    modal(`<p>${esc(message)}</p><div class="row" style="justify-content:flex-end">
      <button class="btn btn-ghost" data-close>Cancel</button><button class="btn" id="cb-ok">${esc(okLabel)}</button></div>`,
      (m, close) => {
        m.querySelector('#cb-ok').onclick = () => { close(); resolve(true); };
        m.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', () => resolve(false)));
      });
  });
}

export function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

export function setBusy(button, busy, label) {
  if (!button) return;
  if (busy) { button.dataset.label = button.innerHTML; button.disabled = true; button.innerHTML = label || 'Working...'; }
  else { button.disabled = false; if (button.dataset.label) button.innerHTML = button.dataset.label; }
}

// ---------------------------------------------------------------- Triage (RED / YELLOW / GREEN)
const TRIAGE_LABEL = { RED: 'RED - Emergency', YELLOW: 'YELLOW - See soon', GREEN: 'GREEN - Routine' };
const TRIAGE_ICON = { RED: '&#9888;', YELLOW: '&#9650;', GREEN: '&#10003;' };

export function triageBadge(level, short = false) {
  const l = level || 'GREEN';
  return `<span class="triage-badge triage-${l}" title="${TRIAGE_LABEL[l]}">${TRIAGE_ICON[l]} ${short ? l : TRIAGE_LABEL[l]}</span>`;
}

/** Big red "URGENT - Refer to Emergency NOW" banner (or a yellow notice). Empty string for GREEN. */
export function triageBanner(tri) {
  if (!tri || tri.level === 'GREEN') return '';
  const flags = (tri.reasons || []).filter((r) => r.level === tri.level)
    .map((r) => `<li><b>${esc(r.flag)}</b> <span class="small">("${esc(r.matched)}")</span></li>`).join('');
  if (tri.level === 'RED') {
    return `<div class="urgent-banner" role="alert">
      <div class="urgent-title">&#128680; URGENT - Refer to Emergency NOW</div>
      <ul>${flags}</ul>
      <div class="small">Detected automatically in the conversation. The clinician decides - check the patient now.</div></div>`;
  }
  return `<div class="soon-banner" role="status"><b>&#9650; YELLOW - see soon:</b> <ul>${flags}</ul></div>`;
}

let audioCtx = null;
/** Alert sound for RED flags (generated, no sound file needed). */
export function playAlert() {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    const t0 = audioCtx.currentTime;
    for (let i = 0; i < 3; i++) {
      [880, 660].forEach((freq, j) => {
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = 'square';
        osc.frequency.value = freq;
        const start = t0 + i * 0.6 + j * 0.25;
        gain.gain.setValueAtTime(0.0001, start);
        gain.gain.exponentialRampToValueAtTime(0.25, start + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.22);
        osc.connect(gain).connect(audioCtx.destination);
        osc.start(start);
        osc.stop(start + 0.24);
      });
    }
  } catch { /* sound not available */ }
  if (navigator.vibrate) navigator.vibrate([300, 150, 300, 150, 300]);
}

// ---------------------------------------------------------------- Drug check panel
export function drugCheckHtml(check) {
  if (!check || !check.drugs || !check.drugs.length) {
    return '<div class="drug-panel drug-none">&#128138; No medicines detected yet in the prescription / plan.</div>';
  }
  const items = [...(check.allergy_alerts || []), ...(check.interactions || [])];
  const list = items.map((x) => `<li class="${x.severity === 'dangerous' ? 'dz' : 'ct'}">${x.severity === 'dangerous' ? '&#9940;' : '&#9888;'} ${esc(x.message)}</li>`).join('');
  const names = check.drugs.map((d) => `<span class="badge badge-grey">${esc(d.name)}</span>`).join(' ');
  if (check.status === 'green') {
    return `<div class="drug-panel drug-green">&#9989; <b>No interaction found</b> <span class="small">(checked against ${check.known_drug_count}-drug local list + patient allergies)</span><div class="small" style="margin-top:.3rem">${names}</div></div>`;
  }
  return `<div class="drug-panel drug-${check.status}"><b>${check.status === 'red' ? '&#9940; Medicine safety warning' : '&#9888; Medicine caution'}</b>
    <ul>${list}</ul><div class="small">Medicines found: ${names}</div></div>`;
}

export function printText(title, text) {
  const w = window.open('', '_blank');
  if (!w) { toast('Allow pop-ups to print.', 'error'); return; }
  w.document.write(`<html><head><title>${esc(title)}</title><style>body{font-family:Segoe UI,Arial,sans-serif;max-width:720px;margin:2rem auto;white-space:pre-wrap;line-height:1.55}</style></head><body>${esc(text)}</body></html>`);
  w.document.close();
  w.focus();
  w.print();
}
