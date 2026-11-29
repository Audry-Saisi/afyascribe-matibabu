// Small wrapper around fetch() for the Matibabu / AfyaScribe Flask API.
//
// Normally the pages are served by the Flask server itself, so API URLs are relative ("/api/...").
// If you open the pages with VS Code "Live Server" (port 5500-5599) or as a file, the API calls
// are sent to the Flask server on port 5000 of the same computer instead.

export const API_BASE = (() => {
  // Optional override (e.g. if you changed PORT in backend/.env): open the page once with
  //   ?api=http://localhost:5001   - it is remembered on this device.  ?api=reset clears it.
  try {
    const q = new URLSearchParams(location.search).get('api');
    if (q === 'reset') localStorage.removeItem('matibabu-api-base');
    else if (q && /^https?:\/\/[^/]+$/.test(q)) localStorage.setItem('matibabu-api-base', q);
    const saved = localStorage.getItem('matibabu-api-base');
    if (saved && location.port !== new URL(saved).port) return saved;
  } catch { /* storage blocked */ }
  if (location.protocol === 'file:') return 'http://localhost:5000';
  if (/^55\d\d$/.test(location.port)) return `${location.protocol}//${location.hostname}:5000`;
  return '';
})();

/** Full URL for an API path - use for <img src>, links and raw fetch(). */
export const apiUrl = (path) => API_BASE + path;

export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function request(method, url, data, isForm = false) {
  const opts = { method, credentials: 'include', headers: {} };
  if (data !== undefined) {
    if (isForm) opts.body = data;
    else { opts.body = JSON.stringify(data); opts.headers['Content-Type'] = 'application/json'; }
  }
  let res;
  // GET requests are retried on a network blip (phones on Wi-Fi drop connections now and then).
  const attempts = method === 'GET' ? 3 : 1;
  for (let i = 0; i < attempts; i++) {
    try {
      res = await fetch(apiUrl(url), opts);
      break;
    } catch (e) {
      if (i === attempts - 1) {
        throw new ApiError(API_BASE
          ? `Cannot reach the Matibabu server at ${API_BASE}. Start it first (start-afyascribe.bat) - Live Server only shows the pages.`
          : 'Cannot reach the AfyaScribe server. Check the laptop is on the same Wi-Fi and the server window is still open.', 0);
      }
      await new Promise((r) => setTimeout(r, 1000 * (i + 1)));
    }
  }
  let body = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  if (res.status === 401 && !url.startsWith('/api/auth/')) {
    window.dispatchEvent(new CustomEvent('afya:logged-out'));
  }
  if (!res.ok) throw new ApiError((body && body.error) || `Request failed (${res.status})`, res.status);
  return body;
}

export const api = {
  get: (url) => request('GET', url),
  post: (url, data = {}) => request('POST', url, data),
  put: (url, data = {}) => request('PUT', url, data),
  patch: (url, data = {}) => request('PATCH', url, data),
  del: (url) => request('DELETE', url),
  upload: (url, formData) => request('POST', url, formData, true),
};
