// SCAN PATIENT QR - camera scan (phones with Chrome support BarcodeDetector), scan from a photo,
// type the Patient ID, or SIMULATE a scan for the demo. Opens the patient's profile + history.
import { api } from './api.js';
import { esc, modal, toast } from './ui.js';

async function openPatient(code, close) {
  try {
    const { patient } = await api.get(`/api/patients/lookup?code=${encodeURIComponent(code)}`);
    close();
    toast(`QR scanned: ${patient.full_name} (${patient.patient_code})`, 'ok');
    location.hash = `#/profile/${patient.id}`;
  } catch (e) { toast(e.message, 'error'); }
}

export function openScanner() {
  const canDetect = 'BarcodeDetector' in window;
  let stream = null;
  let timer = null;
  const stop = () => { clearInterval(timer); if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; };
  modal(`
    <div class="row between"><h2 style="margin:0">&#128247; Scan patient QR</h2><button class="btn btn-ghost btn-sm" data-close>&#10005;</button></div>
    <p class="small muted">Scan the QR code on the patient's card to open their history instantly.</p>
    <div class="qr-scan-box"><video id="qr-video" playsinline muted hidden></video>
      <div id="qr-sim" class="qr-sim" hidden><div class="qr-laser"></div></div>
      <div id="qr-msg" class="small muted">${canDetect ? 'Choose an option below.' : 'This browser cannot read QR codes from the camera (works in Chrome on Android). Use "Simulate scan" or type the Patient ID.'}</div></div>
    <div class="grid grid-2" style="margin-top:.7rem">
      <button class="btn" id="qr-cam" ${canDetect ? '' : 'disabled'}>&#128247; Use camera</button>
      <label class="btn btn-secondary" style="margin:0;${canDetect ? '' : 'opacity:.5;pointer-events:none'}">&#128444; Scan from photo
        <input type="file" id="qr-photo" accept="image/*" capture="environment" hidden /></label>
    </div>
    <button class="btn btn-success" id="qr-simulate" style="width:100%;margin-top:.6rem">&#9889; Simulate scan (demo patient)</button>
    <div class="row" style="margin-top:.7rem"><input type="text" id="qr-code" placeholder="...or type Patient ID e.g. AFY-000012" class="grow" />
      <button class="btn btn-secondary" id="qr-go">Open</button></div>`,
  (m, rawClose) => {
    const close = () => { stop(); rawClose(); };
    m.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', stop));
    const watchdog = setInterval(() => { if (!document.body.contains(m)) { stop(); clearInterval(watchdog); } }, 500);
    const msg = m.querySelector('#qr-msg');

    m.querySelector('#qr-cam').onclick = async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
      } catch (e) { msg.textContent = `Camera error: ${e.message}`; return; }
      const video = m.querySelector('#qr-video');
      video.srcObject = stream; video.hidden = false; await video.play();
      msg.textContent = 'Point the camera at the QR code...';
      const detector = new window.BarcodeDetector({ formats: ['qr_code'] });
      timer = setInterval(async () => {
        try {
          const codes = await detector.detect(video);
          if (codes.length) { clearInterval(timer); openPatient(codes[0].rawValue, close); }
        } catch { /* keep trying */ }
      }, 300);
    };
    m.querySelector('#qr-photo').onchange = async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      try {
        const bitmap = await createImageBitmap(f);
        const codes = await new window.BarcodeDetector({ formats: ['qr_code'] }).detect(bitmap);
        if (codes.length) openPatient(codes[0].rawValue, close); else msg.textContent = 'No QR code found in that photo - try again closer.';
      } catch (err) { msg.textContent = `Could not read the photo: ${err.message}`; }
    };
    m.querySelector('#qr-simulate').onclick = async () => {
      const sim = m.querySelector('#qr-sim');
      sim.hidden = false;
      msg.textContent = 'Scanning...';
      try {
        const { patients } = await api.get('/api/patients?q=');
        const pick = patients[Math.floor(Math.random() * patients.length)];
        const { patient } = await api.get(`/api/patients/${pick.id}`);
        await new Promise((r) => setTimeout(r, 900));
        msg.innerHTML = `Read: <span class="mono">${esc(patient.qr_payload)}</span>`;
        openPatient(patient.qr_payload, close);
      } catch (e) { msg.textContent = e.message; sim.hidden = true; }
    };
    const go = () => { const v = m.querySelector('#qr-code').value.trim(); if (v) openPatient(v, close); };
    m.querySelector('#qr-go').onclick = go;
    m.querySelector('#qr-code').addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
  });
}
