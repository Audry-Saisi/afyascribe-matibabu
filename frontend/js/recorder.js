// Audio capture for AfyaScribe.
// Ported from ClinNote AI (frontend/src/utils/audioUtils.ts + hooks/useRecording.ts, MIT License)
// and changed for LOCAL Whisper:
//   * a "segment" recorder cuts the audio every ~12 s and sends each piece to the local
//     Whisper server for the LIVE transcript + live draft;
//   * a second "full" recorder keeps the whole visit so it can be re-transcribed with the
//     more accurate model when you press Stop.
// On Windows the browser / Tauri WebView2 captures the microphone through the Windows
// audio stack (WASAPI), so no extra driver is needed.

export const AUDIO_CONSTRAINTS = {
  audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  video: false,
};

export function getSupportedMimeType() {
  const types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];
  for (const t of types) if (window.MediaRecorder && MediaRecorder.isTypeSupported(t)) return t;
  return '';
}

export function extensionFor(mime) {
  if (mime.includes('ogg')) return 'ogg';
  if (mime.includes('mp4')) return 'm4a';
  return 'webm';
}

export function micProblem() {
  if (!window.isSecureContext) {
    return 'The microphone only works on a secure page. On a phone, open the HTTPS address shown in the server window '
      + `(https://${location.hostname}:5443) and accept the warning. You can still upload audio or paste text.`;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return 'This browser cannot record audio. Try Chrome or Edge.';
  if (!window.MediaRecorder) return 'This browser does not support audio recording. Try Chrome or Edge.';
  return null;
}

async function requestMicrophoneAccess() {
  try {
    return await navigator.mediaDevices.getUserMedia(AUDIO_CONSTRAINTS);
  } catch (error) {
    const map = {
      NotAllowedError: 'Microphone access denied. Allow microphone access in the browser settings.',
      NotFoundError: 'No microphone found. Connect a microphone and try again.',
      NotReadableError: 'The microphone is in use by another application. Close other apps and try again.',
    };
    throw new Error(map[error.name] || `Microphone error: ${error.message}`);
  }
}

function calculateAudioLevel(buffer) {
  let sum = 0;
  for (let i = 0; i < buffer.length; i++) sum += buffer[i] * buffer[i];
  return Math.min(1, Math.sqrt(sum / buffer.length) * 5);
}

export class VisitRecorder {
  constructor({ segmentMs = 12000, onSegment, onLevel, onTick } = {}) {
    this.segmentMs = segmentMs;
    this.onSegment = onSegment || (() => {});
    this.onLevel = onLevel || (() => {});
    this.onTick = onTick || (() => {});
    this.state = 'idle'; // idle | recording | paused | stopped
    this.seconds = 0;
    this.mime = getSupportedMimeType();
  }

  async start() {
    this.stream = await requestMicrophoneAccess();
    this.fullChunks = [];
    this.full = new MediaRecorder(this.stream, this.mime ? { mimeType: this.mime } : undefined);
    this.full.ondataavailable = (e) => { if (e.data && e.data.size) this.fullChunks.push(e.data); };
    this.full.start(1000);
    this.state = 'recording';
    this._startSegment();
    this._startLevel();
    this.timer = setInterval(() => { if (this.state === 'recording') { this.seconds++; this.onTick(this.seconds); } }, 1000);
  }

  _startSegment() {
    const chunks = [];
    const rec = new MediaRecorder(this.stream, this.mime ? { mimeType: this.mime } : undefined);
    rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
    rec.onstop = () => {
      const blob = new Blob(chunks, { type: this.mime || 'audio/webm' });
      if (blob.size > 2000) this.onSegment(blob);
      if (this.state === 'recording') this._startSegment();
    };
    rec.start();
    this.segment = rec;
    this.segTimer = setTimeout(() => { if (rec.state !== 'inactive') rec.stop(); }, this.segmentMs);
  }

  _startLevel() {
    try {
      this.ctx = new AudioContext();
      const analyser = this.ctx.createAnalyser();
      analyser.fftSize = 256;
      this.ctx.createMediaStreamSource(this.stream).connect(analyser);
      const buf = new Float32Array(analyser.fftSize);
      this.levelTimer = setInterval(() => {
        analyser.getFloatTimeDomainData(buf);
        this.onLevel(this.state === 'recording' ? calculateAudioLevel(buf) : 0);
      }, 100);
    } catch { /* level meter is optional */ }
  }

  pause() {
    if (this.state !== 'recording') return;
    this.state = 'paused';
    clearTimeout(this.segTimer);
    if (this.segment && this.segment.state !== 'inactive') this.segment.stop();
    if (this.full.state === 'recording') this.full.pause();
  }

  resume() {
    if (this.state !== 'paused') return;
    this.state = 'recording';
    if (this.full.state === 'paused') this.full.resume();
    this._startSegment();
  }

  /** Stop everything. Resolves with the full-visit audio Blob. */
  stop() {
    return new Promise((resolve) => {
      if (this.state === 'idle' || this.state === 'stopped') return resolve(null);
      this.state = 'stopped';
      clearTimeout(this.segTimer);
      clearInterval(this.timer);
      clearInterval(this.levelTimer);
      if (this.segment && this.segment.state !== 'inactive') this.segment.stop();
      this.full.onstop = () => {
        this.stream.getTracks().forEach((t) => t.stop());
        if (this.ctx) this.ctx.close().catch(() => {});
        this.onLevel(0);
        resolve(new Blob(this.fullChunks, { type: this.mime || 'audio/webm' }));
      };
      if (this.full.state !== 'inactive') this.full.stop(); else this.full.onstop();
    });
  }
}

export function formatTime(sec) {
  const m = Math.floor(sec / 60), s = sec % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}
