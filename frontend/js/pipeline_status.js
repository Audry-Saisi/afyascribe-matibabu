// Shows the 5-step pipeline progress: Cleaning... Extracting... Formatting... Secondary... Auditing...
import { api } from './api.js';
import { esc } from './ui.js';

const SHORT = ['Cleaning', 'Extracting', 'Formatting', 'Secondary', 'Auditing'];

export function renderPipeline(container, steps, job) {
  const cur = job ? job.step : 0;
  container.innerHTML = `
    <ul class="pipeline">${steps.map((label, i) => {
      let cls = '';
      if (job && job.status === 'failed' && i === cur) cls = 'failed';
      else if (i < cur || (job && job.status === 'done')) cls = 'done';
      else if (i === cur) cls = 'running';
      const mark = cls === 'done' ? '&#10003;' : cls === 'failed' ? '&#10007;' : (i + 1);
      return `<li class="${cls}"><span class="dot">${cls === 'running' ? '' : mark}</span>
        <span><b>Step ${i + 1} - ${SHORT[i]}</b><br/><span class="small muted">${esc(label)}</span></span></li>`;
    }).join('')}</ul>
    ${job && job.status === 'failed' ? `<div class="alert-box alert-error" style="margin-top:.8rem">${esc(job.message)}</div>` : ''}`;
}

/** Poll a job until it finishes. Resolves with the final job, rejects on failure. */
export function pollJob(jobId, steps, container, intervalMs = 800) {
  let networkFailures = 0;
  return new Promise((resolve, reject) => {
    const tick = async () => {
      let job;
      try {
        ({ job } = await api.get(`/api/jobs/${encodeURIComponent(jobId)}`));
        networkFailures = 0;
      } catch (e) {
        // The server keeps generating even if the phone briefly loses Wi-Fi - keep trying for ~1 minute.
        if (e.status === 0 && ++networkFailures < 15) {
          container.insertAdjacentHTML('beforeend', networkFailures === 1
            ? '<div class="small muted" id="reconnecting">Connection lost - reconnecting... (the draft is still being made on the laptop)</div>' : '');
          return setTimeout(tick, 3000);
        }
        return reject(e);
      }
      renderPipeline(container, steps, job);
      if (job.status === 'done') return resolve(job);
      if (job.status === 'failed') return reject(new Error(job.message));
      setTimeout(tick, intervalMs);
    };
    tick();
  });
}
