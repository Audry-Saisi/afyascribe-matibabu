// Login page - each doctor / nurse / pharmacist has their own account.
import { api } from '../api.js';
import { esc, setBusy } from '../ui.js';

export function renderLogin(el, meta, onLoggedIn) {
  el.innerHTML = `
    <div class="login-hero" role="img" aria-label="A doctor listening to a patient in a Kenyan clinic">
      <div class="hero-text">
        <div class="flag-line"></div>
        <h2>Better Health.<br/>A Healthier Kenya.</h2>
        <p>Clinical notes written while you listen to your patient - private, on this computer.</p>
      </div>
    </div>
    <div class="login-panel">
    <form class="login-card" id="login-form" autocomplete="on">
      <img src="images/logo.png" class="login-logo" alt="${esc(meta.app_name)} - Matibabu logo" />
      <h1>${esc(meta.app_name)}</h1>
      <p class="muted login-sub">${esc(meta.tagline)} - 100% local &amp; private</p>
      <div class="field"><label for="u">Username</label><input type="text" id="u" autocomplete="username" required autofocus /></div>
      <div class="field"><label for="p">Password</label><input type="password" id="p" autocomplete="current-password" required /></div>
      <div id="login-error" class="alert-box alert-error" hidden></div>
      <button class="btn btn-lg" style="width:100%;margin-top:.5rem" id="login-btn">Log in</button>
      <div class="demo-users">
        <b>Demo accounts</b> (password <code>demo1234</code>) - click to fill:<br/>
        Visit notes: <code data-u="dr.wanjiku">dr.wanjiku</code> · <code data-u="dr.otieno">dr.otieno</code> ·
        <code data-u="nurse.akinyi">nurse.akinyi</code> · <code data-u="pharm.mutua">pharm.mutua</code> · <code data-u="admin">admin</code><br/>
        Cover shifts: <code data-u="manager">manager</code> · staff <code data-u="faith.chebet">faith.chebet</code> ·
        <code data-u="kevin.otieno">kevin.otieno</code> · <code data-u="wanjiru.kamau">wanjiru.kamau</code>
      </div>
    </form>
    </div>`;
  el.querySelectorAll('[data-u]').forEach((c) => c.addEventListener('click', () => {
    el.querySelector('#u').value = c.dataset.u;
    el.querySelector('#p').value = 'demo1234';
  }));
  el.querySelector('#login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = el.querySelector('#login-btn');
    const errBox = el.querySelector('#login-error');
    errBox.hidden = true;
    setBusy(btn, true, 'Logging in...');
    try {
      const { user } = await api.post('/api/auth/login', { username: el.querySelector('#u').value, password: el.querySelector('#p').value });
      onLoggedIn(user);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    } finally {
      setBusy(btn, false);
    }
  });
}
