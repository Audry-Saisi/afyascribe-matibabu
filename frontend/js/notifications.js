// Notification bell (top bar): cover requests for staff, YES/NO replies and sick calls for managers.
import { api } from './api.js';
import { esc, fmtDate, toast } from './ui.js';

let lastSeenId = null;

async function load(showToasts) {
  try {
    const { notifications, unread } = await api.get('/api/notifications');
    const badge = document.getElementById('bell-count');
    badge.hidden = !unread;
    badge.textContent = unread > 9 ? '9+' : unread;
    const newest = notifications[0] ? notifications[0].id : 0;
    if (showToasts && lastSeenId !== null && newest > lastSeenId) {
      notifications.filter((n) => n.id > lastSeenId && !n.is_read).slice(0, 2)
        .forEach((n) => toast(`\u{1F514} ${n.title}`, 'ok'));
    }
    lastSeenId = newest;
    return notifications;
  } catch { return []; }
}

export function initNotifications() {
  const btn = document.getElementById('bell-btn');
  const panel = document.getElementById('bell-panel');
  btn.onclick = async () => {
    if (!panel.hidden) { panel.hidden = true; return; }
    const items = await load(false);
    panel.innerHTML = `<div class="row between"><b>&#128276; Notifications</b><button class="btn btn-ghost btn-sm" id="bp-close">&#10005;</button></div>
      <ul class="list-plain notif-list">${items.map((n) => `
        <li class="${n.is_read ? '' : 'unread'}" data-link="${esc(n.link || '')}"><b>${esc(n.title)}</b>
          <div class="small">${esc(n.body || '')}</div><div class="small muted">${fmtDate(n.created_at)}</div></li>`).join('')
        || '<li class="muted small">No notifications yet.</li>'}</ul>`;
    panel.hidden = false;
    panel.querySelector('#bp-close').onclick = () => { panel.hidden = true; };
    panel.querySelectorAll('li[data-link]').forEach((li) => li.addEventListener('click', () => {
      if (li.dataset.link) { location.hash = li.dataset.link; panel.hidden = true; }
    }));
    await api.post('/api/notifications/read').catch(() => {});
    document.getElementById('bell-count').hidden = true;
  };
  load(false);
  setInterval(() => load(true), 15000);
}

export const refreshNotifications = () => load(true);
