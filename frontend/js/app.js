// AfyaScribe single-page app: login, sidebar navigation, routing, unconfirmed counter.
import { api } from './api.js';
import { esc, modal, toast } from './ui.js';
import * as dashboard from './pages/dashboard.js';
import * as visit from './pages/visit.js';
import * as review from './pages/review.js';
import * as templates from './pages/templates.js';
import * as tasks from './pages/tasks.js';
import * as pharmacy from './pages/pharmacy.js';
import * as history from './pages/history.js';
import * as assistant from './pages/assistant.js';
import * as settings from './pages/settings.js';
import * as patientView from './pages/patient_view.js';
import * as profile from './pages/profile.js';
import * as cover from './pages/cover.js';
import * as roster from './pages/roster.js';
import { renderLogin } from './pages/login.js';
import { startNetworkMonitor } from './network.js';
import { initVoice } from './voice.js';
import { initNotifications } from './notifications.js';

export const state = { user: null, meta: null };
// Must match APP_VERSION in backend/afyascribe/config.py
const APP_VERSION = '1.4.0';

const CLINICAL = ['doctor', 'nurse', 'clinical_officer', 'admin'];       // Module 1: visit notes
// Every page has: a group in the sidebar, a one-line explanation under the title, and simple
// step-by-step tips in the "?" help button.
const NAV = [
  { path: 'dashboard', group: 'Patient care', label: 'Dashboard', icon: '&#127968;', roles: CLINICAL, page: dashboard,
    help: 'Your day at a glance: patients seen, notes waiting for approval, and urgent cases.',
    tips: ['Red numbers need your attention first.', 'Click a number or a row to open the details.', 'Press "Start Visit" to see a new patient.'] },
  { path: 'visit', group: 'Patient care', label: 'Start Visit', icon: '&#127908;', roles: CLINICAL, page: visit,
    help: 'Record the conversation with the patient and let the system write a draft note.',
    tips: ['Step 1: choose the patient (or scan their QR / ID card).', 'Step 2: tick the box to confirm the patient agrees to recording.',
      'Step 3: press "Start recording" - or type the conversation.', 'Step 4: press "Generate Draft Note", then check and approve it.'] },
  { path: 'history', group: 'Patient care', label: 'Patient History', icon: '&#128193;', roles: CLINICAL, page: history,
    help: 'Find any of your past visits by patient name, Patient ID or date.',
    tips: ['Type a name or Patient ID (for example AFY-000012) in the search box.', 'Use the filters to see only unapproved or urgent visits.', 'Click a row to open the note.'] },
  { path: 'pharmacy', group: 'Patient care', label: 'Pharmacy Queue', icon: '&#128138;', roles: ['doctor', 'nurse', 'clinical_officer', 'pharmacist', 'admin'], page: pharmacy,
    help: 'Prescriptions arrive here as soon as a doctor approves a note.',
    tips: ['Check the allergy line (red means an allergy).', 'Press "Mark dispensed" after giving the medicine.'] },
  { path: 'templates', group: 'Patient care', label: 'My Templates', icon: '&#128203;', roles: CLINICAL, page: templates,
    help: 'Choose how your notes are laid out, or create your own layout.',
    tips: ['Press "Set as default" on the layout you use most.', 'Paste a note you like and press "Generate template" to copy its layout.'] },
  { path: 'assistant', group: 'Patient care', label: 'AI Assistant', icon: '&#129302;', roles: CLINICAL, page: assistant,
    help: 'Ask medical questions. Answers come from the hospital guidelines stored on this computer.',
    tips: ['Type your question and press Enter.', 'Add your own guideline documents on the right.', 'Always confirm doses with current national guidelines.'] },
  { path: 'cover', group: 'Staffing', label: 'Cover Shift', icon: '&#129298;', roles: null, page: cover,            // Module 2
    help: 'When someone calls in sick, see who is free and qualified, and ask them to cover in one click.',
    tips: ['Press "Staff Called Sick" and fill in who and which shift.', 'The best people appear in order - green cards are fully qualified.',
      'Press the green "Assign Cover" button. The person gets an SMS and replies YES or NO.', 'Staff: press YES or NO on your cover requests here.'] },
  { path: 'roster', group: 'Staffing', label: 'Staff Roster', icon: '&#128197;', roles: null, page: roster,         // Module 2
    help: 'The weekly timetable: who works which shift in which ward.',
    tips: ['Use "Prev" and "Next" to change the week.', 'Click a name to change or delete that shift.', 'Click "+" in a box to add a shift.', 'Red boxes are shifts with nobody to cover them.'] },
  { path: 'tasks', group: 'General', label: 'Task Manager', icon: '&#9989;', roles: null, page: tasks,
    help: 'Your to-do list. Follow-ups and tests from approved notes appear here automatically.',
    tips: ['Tick the box when a task is done.', 'Red means the task is overdue.', 'Type in the box at the top to add your own task.'] },
  { path: 'settings', group: 'General', label: 'Settings', icon: '&#9881;', roles: null, page: settings,
    help: 'Your profile, password, language words, messages and system information.',
    tips: ['Profile: change your email and note language.', 'Language dictionary: teach the system local words and spellings.'] },
];
const HIDDEN_ROUTES = {
  review: { label: 'Review Draft Note', page: review, roles: CLINICAL,
    help: 'Check the draft. Red lines were NOT said in the conversation. Yellow words were not heard clearly.',
    tips: ['Read every section and correct anything wrong.', 'Press "Save changes & check again" after editing.', 'Press TRUE (Approve) when correct, or FALSE (Edit & Fix) if it needs work.', 'Nothing is sent to the pharmacy until you approve.'] },
  patient: { label: 'Patient Copy', page: patientView, roles: CLINICAL, help: 'A simple summary to show or print for the patient.', tips: ['Press "Print" to give the patient a paper copy.'] },
  profile: { label: 'Patient Profile', page: profile, roles: CLINICAL, help: "The patient's details, QR code and visit history.", tips: ['Press "Print QR card" to give the patient their card.', 'Press "Start visit" to see this patient now.'] },
};
let currentItem = null;

let cleanup = null;

function allowed(item) {
  return !item.roles || item.roles.includes(state.user.role);
}

function homePath() {
  const r = state.user.role;
  if (r === 'manager' || r === 'lab_tech') return 'cover';
  if (r === 'pharmacist') return 'pharmacy';
  return 'dashboard';
}

function renderNav(active) {
  let lastGroup = null;
  document.getElementById('nav').innerHTML = NAV.filter(allowed).map((n) => {
    const head = n.group !== lastGroup ? `<div class="nav-group">${n.group}</div>` : '';
    lastGroup = n.group;
    return `${head}<a href="#/${n.path}" class="${n.path === active ? 'active' : ''}" title="${esc(n.help)}">
      <span class="nav-icon">${n.icon}</span><span>${n.label}</span>
      ${n.path === 'dashboard' ? '<span class="badge badge-red" id="nav-unconfirmed" hidden></span>' : ''}
    </a>`;
  }).join('');
}

const SKELETON = `<div class="skeleton-wrap" aria-label="Loading">
  <div class="skeleton sk-title"></div><div class="grid grid-stats">${'<div class="skeleton sk-tile"></div>'.repeat(4)}</div>
  <div class="skeleton sk-block"></div><div class="small muted" style="text-align:center">Loading, please wait...</div></div>`;

function showHelp() {
  const it = currentItem;
  if (!it) return;
  modal(`<div class="row between"><h2 style="margin:0">&#10067; How to use: ${esc(it.label)}</h2><button class="btn btn-ghost btn-sm" data-close aria-label="Close">&#10005;</button></div>
    <p>${esc(it.help || '')}</p>
    <ol class="help-steps">${(it.tips || []).map((t) => `<li>${esc(t)}</li>`).join('')}</ol>
    <div class="small muted">Tip: press <kbd>Esc</kbd> to close any pop-up. Hover over a button to see what it does.</div>
    <div class="row" style="justify-content:flex-end;margin-top:.8rem"><button class="btn" data-close>Got it</button></div>`);
}

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, '') || homePath();
  const [pathPart, query = ''] = raw.split('?');
  const [route, ...rest] = pathPart.split('/');
  return { route, params: rest, query: new URLSearchParams(query) };
}

async function route() {
  if (!state.user) return;
  if (cleanup) { try { cleanup(); } catch { /* ignore */ } cleanup = null; }
  document.body.classList.remove('fullscreen');
  document.getElementById('app').classList.remove('nav-open');
  const { route: r, params, query } = parseHash();
  const item = NAV.find((n) => n.path === r) || HIDDEN_ROUTES[r];
  if (!item || !allowed(item)) { location.hash = `#/${homePath()}`; return; }
  renderNav(NAV.includes(item) ? r : (['review', 'patient', 'profile'].includes(r) ? 'history' : ''));
  currentItem = item;
  document.getElementById('page-title').textContent = item.label;
  document.getElementById('page-sub').textContent = item.help || '';
  document.title = `${item.label} · ${state.meta.app_name}`;
  const view = document.getElementById('view');
  view.innerHTML = SKELETON;
  window.scrollTo(0, 0);
  try {
    cleanup = (await item.page.render(view, { params, query, state })) || null;
  } catch (e) {
    view.innerHTML = `<div class="alert-box alert-error">${esc(e.message)}</div>`;
  }
  refreshUnconfirmed();
}

export async function refreshUnconfirmed() {
  if (!state.user || !CLINICAL.includes(state.user.role)) return;
  try {
    const { count } = await api.get('/api/unconfirmed-count');
    const pill = document.getElementById('unconfirmed-pill');
    const badge = document.getElementById('nav-unconfirmed');
    pill.hidden = count === 0;
    pill.textContent = `${count} unconfirmed`;
    pill.title = 'Draft notes waiting for your approval';
    if (badge) { badge.hidden = count === 0; badge.textContent = count; }
  } catch { /* ignore */ }
}

function showApp() {
  document.getElementById('login-screen').hidden = true;
  document.getElementById('app').hidden = false;
  const u = state.user;
  document.getElementById('user-chip').innerHTML = `<b>${esc(u.full_name)}</b>${esc(u.role)}`;
  const engine = state.meta.engine === 'claude' ? `AI notes: on (${state.meta.model})` : 'AI notes: basic mode (no AI key)';
  document.getElementById('engine-pill').textContent = `${engine} · Speech-to-text: on this computer`;
  if (CLINICAL.includes(u.role) && !voiceReady) { initVoice(); voiceReady = true; }
  if (!bellReady) { initNotifications(); bellReady = true; }
  route();
}
let voiceReady = false;
let bellReady = false;

function showLogin() {
  state.user = null;
  document.getElementById('app').hidden = true;
  const el = document.getElementById('login-screen');
  el.hidden = false;
  renderLogin(el, state.meta, (user) => { state.user = user; if (!location.hash) location.hash = `#/${homePath()}`; showApp(); });
}

async function boot() {
  try {
    state.meta = await api.get('/api/meta');
  } catch (e) {
    document.body.innerHTML = `<div style="padding:2rem;font-family:sans-serif"><h2>AfyaScribe server not reachable</h2><p>${esc(e.message)}</p></div>`;
    return;
  }
  if (state.meta.version !== APP_VERSION) {
    // The pages were updated but the server on the laptop is still running the old code.
    document.body.insertAdjacentHTML('afterbegin', `<div class="outdated-banner">
      &#9888; The AfyaScribe server on the laptop is running an older version (${esc(state.meta.version || 'old')}) than these pages (${APP_VERSION}).
      <b>Restart it:</b> close the server window, run <b>start-afyascribe.bat</b> again, then reload this page.</div>`);
  }
  document.getElementById('brand-name').textContent = state.meta.app_name;
  document.getElementById('brand-tagline').textContent = state.meta.tagline;
  const { user } = await api.get('/api/auth/me');
  if (user) { state.user = user; showApp(); } else showLogin();
}

document.getElementById('logout-btn').addEventListener('click', async () => {
  await api.post('/api/auth/logout').catch(() => {});
  location.hash = '';
  showLogin();
});
document.getElementById('menu-btn').addEventListener('click', () => document.getElementById('app').classList.toggle('nav-open'));
document.getElementById('sidebar-backdrop').addEventListener('click', () => document.getElementById('app').classList.remove('nav-open'));
document.getElementById('help-btn').addEventListener('click', showHelp);
// Esc closes any pop-up, panel or the phone menu; "?" opens help for the current page
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    document.getElementById('modal-root').innerHTML = '';
    ['voice-panel', 'bell-panel'].forEach((id) => { const p = document.getElementById(id); if (p) p.hidden = true; });
    document.getElementById('app').classList.remove('nav-open');
  }
  const typing = /INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || '');
  if (e.key === '?' && !typing && state.user) showHelp();
});
window.addEventListener('hashchange', route);
window.addEventListener('afya:logged-out', () => { if (state.user) { toast('Your session ended - please log in again.', 'error'); showLogin(); } });
setInterval(refreshUnconfirmed, 30000);
startNetworkMonitor(() => { refreshUnconfirmed(); if (location.hash.startsWith('#/dashboard') || location.hash.startsWith('#/history')) route(); });

boot();
