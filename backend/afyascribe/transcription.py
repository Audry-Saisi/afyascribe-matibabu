"""
LOCAL, OFFLINE speech-to-text with Whisper (faster-whisper).

ClinNote AI sent audio to a cloud Whisper API (DeepInfra). AfyaScribe instead
runs Whisper ON THIS COMPUTER - audio never leaves the machine.

The first time you transcribe, faster-whisper downloads the model once
(about 75 MB for "base", 480 MB for "small") into your user cache folder.
After that it works with no internet at all.

Speed + accuracy tricks used here:
  * LANGUAGE: for mixed speech, Whisper only chooses between English and Swahili
    (it can otherwise mis-detect short clips as an unrelated language).
  * VOCABULARY: medicine names, local phrases and your own words (Settings ->
    Language dictionary -> Vocabulary) are given to Whisper as "hotwords" and an
    initial prompt, so they are spelled correctly.
  * SPELLING FIXES: your own "heard -> correct" pairs are applied afterwards.
  * SPEED: all CPU threads, a small beam size, silence skipped (VAD).
Words Whisper is unsure of become [Unclear - Please Check: "..."] instead of guesses.
"""
import logging
import os
import re
import tempfile
import threading

from . import config, dialect
from .medical_vocab import apply_medical_corrections

log = logging.getLogger(__name__)

_models = {}
_lock = threading.Lock()

# Languages Whisper may choose between when the visit language is "Mixed".
# (Sheng is Swahili-based; Kikuyu/Luo/Luhya are not supported by Whisper - their words are
#  transcribed phonetically and marked unclear when Whisper is unsure.)
MIXED_LANGUAGES = ("sw", "en")

VOCAB_FILE = "custom_vocabulary.txt"     # one word/phrase per line
FIXES_FILE = "spelling_fixes.txt"        # "heard = correct" per line


class TranscriptionUnavailable(RuntimeError):
    pass


def _get_model(size: str):
    with _lock:
        if size not in _models:
            try:
                from faster_whisper import WhisperModel
            except ImportError as e:
                raise TranscriptionUnavailable(
                    "Local Whisper is not installed. Run:  pip install faster-whisper  "
                    "(see README, step 2). You can still paste a transcript."
                ) from e
            log.info("Loading local Whisper model '%s' (first time may download it)...", size)
            _models[size] = WhisperModel(size, device=config.WHISPER_DEVICE,
                                         compute_type=config.WHISPER_COMPUTE_TYPE,
                                         cpu_threads=config.WHISPER_CPU_THREADS)
        return _models[size]


# ---------------------------------------------------------------- vocabulary
def custom_vocabulary() -> list:
    path = config.DATA_DIR / VOCAB_FILE
    if not path.exists():
        return []
    return [l.strip() for l in path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]


def spelling_fixes() -> list:
    path = config.DATA_DIR / FIXES_FILE
    pairs = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                wrong, right = line.split("=", 1)
                if wrong.strip() and right.strip():
                    pairs.append((wrong.strip(), right.strip()))
    return pairs


def apply_spelling_fixes(text: str) -> str:
    for wrong, right in spelling_fixes():
        text = re.sub(r"(?<!\w)" + re.escape(wrong) + r"(?!\w)", right, text, flags=re.IGNORECASE)
    return text


def _hotwords() -> str:
    """Words to bias Whisper towards: the doctor's own words first, then common medicines."""
    try:
        from .drugs import DRUGS
        meds = [n.split(" (")[0] for n in DRUGS] + ["Coartem", "Panadol", "Septrin", "Flagyl", "Augmentin", "malaria RDT"]
    except ImportError:
        meds = []
    # Whisper has room for only ~220 prompt tokens in total (hotwords + initial prompt), so keep
    # this to ~280 characters. The doctor's own words come first so they are never cut off.
    out, seen, length = [], set(), 0
    for w in custom_vocabulary() + meds:
        if w.lower() in seen:
            continue
        if length + len(w) + 2 > 280:
            break
        seen.add(w.lower())
        out.append(w)
        length += len(w) + 2
    return ", ".join(out)


def _initial_prompt() -> str:
    # Short sentence in the style of the consultation + the most common local phrases (~250 characters).
    hint = dialect.whisper_hint()
    if len(hint) <= 250:
        return hint
    return hint[:250].rsplit(",", 1)[0] + "."


# ---------------------------------------------------------------- language
def _choose_language(model, audio) -> tuple:
    """For mixed visits: let Whisper pick ONLY between Swahili and English."""
    try:
        _lang, _prob, all_probs = model.detect_language(audio=audio, vad_filter=True)
        probs = dict(all_probs)
        best = max(MIXED_LANGUAGES, key=lambda l: probs.get(l, 0.0))
        return best, round(probs.get(best, 0.0), 2)
    except Exception as e:  # noqa: BLE001 - fall back to Whisper's own detection
        log.debug("Language detection failed: %s", e)
        return None, 0.0


# ---------------------------------------------------------------- transcription
def transcribe_file(path: str, live: bool = False, language: str | None = None) -> dict:
    """
    Transcribe an audio file (webm, ogg, mp3, m4a, wav ...).
    language: None = mixed (choose Swahili or English automatically), or "sw" / "en".
    Returns {"text", "language", "unclear_count", "segments"}.
    """
    from faster_whisper import decode_audio

    model = _get_model(config.WHISPER_LIVE_MODEL if live else config.WHISPER_MODEL)
    audio = decode_audio(path, sampling_rate=16000)
    lang_prob = None
    if not language:
        language, lang_prob = _choose_language(model, audio)

    segments, info = model.transcribe(
        audio,
        language=language,
        task="transcribe",               # keep original language - do NOT translate
        initial_prompt=_initial_prompt(),
        hotwords=_hotwords(),
        word_timestamps=True,            # gives a confidence score for every word
        vad_filter=True,                 # skip silence
        vad_parameters={"min_silence_duration_ms": 500},
        beam_size=1 if live else config.WHISPER_BEAM_SIZE,
        condition_on_previous_text=False,
    )
    out_segments, lines = [], []
    for seg in segments:
        words = [(w.word, w.probability) for w in (seg.words or [])]
        text = dialect.mark_unclear_words(words) if words else seg.text.strip()
        text = apply_spelling_fixes(apply_medical_corrections(text))
        if text:
            lines.append(text)
            out_segments.append({"start": round(seg.start, 1), "end": round(seg.end, 1), "text": text})
    full = "\n".join(lines)
    return {
        "text": full,
        "language": info.language,
        "language_probability": lang_prob if lang_prob is not None else round(info.language_probability or 0, 2),
        "unclear_count": dialect.count_unclear(full),
        "segments": out_segments,
        "model": config.WHISPER_LIVE_MODEL if live else config.WHISPER_MODEL,
    }


def transcribe_bytes(data: bytes, suffix: str = ".webm", live: bool = False, language: str | None = None) -> dict:
    fd, path = tempfile.mkstemp(suffix=suffix, dir=config.UPLOAD_DIR)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return transcribe_file(path, live=live, language=language)
    finally:
        try:
            os.remove(path)          # audio is not kept - only the text is stored
        except OSError:
            pass


def status() -> dict:
    try:
        import faster_whisper  # noqa: F401
        installed = True
    except ImportError:
        installed = False
    return {"installed": installed, "model": config.WHISPER_MODEL, "live_model": config.WHISPER_LIVE_MODEL,
            "loaded": list(_models.keys()), "device": config.WHISPER_DEVICE,
            "beam_size": config.WHISPER_BEAM_SIZE, "cpu_threads": config.WHISPER_CPU_THREADS}
