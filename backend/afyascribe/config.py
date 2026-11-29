"""
AfyaScribe configuration.

All settings come from backend/.env (copy .env.example -> .env).
Nothing here needs editing - change values in .env instead.
"""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
load_dotenv(BACKEND_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _secret_key() -> str:
    """Use SECRET_KEY from .env, otherwise create one once and keep it in data/."""
    key = os.getenv("SECRET_KEY", "").strip()
    if key:
        return key
    key_file = DATA_DIR / ".secret_key"
    if key_file.exists():
        return key_file.read_text().strip()
    key = secrets.token_hex(32)
    key_file.write_text(key)
    return key


# Must match APP_VERSION in frontend/js/app.js - the app warns if the server is older than the pages.
APP_VERSION = "1.4.0"

# ---- Branding -------------------------------------------------------------
APP_NAME = os.getenv("APP_NAME", "AfyaScribe")
APP_TAGLINE = os.getenv("APP_TAGLINE", "Matibabu · AI Visit Notes")
CLINIC_NAME = os.getenv("CLINIC_NAME", "Matibabu Clinic")   # used in patient SMS

# ---- Storage (everything stays on this machine) ---------------------------
DATA_DIR = Path(os.getenv("DATA_DIR", BACKEND_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "afyascribe.db"
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
KNOWLEDGE_DIR = BACKEND_DIR / "knowledge_base"
FRONTEND_DIR = PROJECT_DIR / "frontend"

SECRET_KEY = _secret_key()

# ---- Claude (used for the 5-step pipeline, assistant, documents) ----------
# Put your key in backend/.env as ANTHROPIC_API_KEY=sk-ant-...
def _clean_key(value: str) -> str:
    """Forgive common paste mistakes: spaces, quotes, or the name typed twice."""
    v = (value or "").strip().strip("\"'").strip()
    while v.upper().startswith("ANTHROPIC_API_KEY"):
        v = v.split("=", 1)[1].strip().strip("\"'").strip() if "=" in v else ""
    return v


def _key_problem(key: str) -> str:
    if not key:
        return ""
    if not key.startswith("sk-ant-"):
        return "The ANTHROPIC_API_KEY in backend/.env does not start with 'sk-ant-'. Paste the full key from console.anthropic.com."
    if len(key) < 60 or "your" in key.lower() or "xxxx" in key.lower():
        return ("The ANTHROPIC_API_KEY in backend/.env looks like the example placeholder, not a real key. "
                "Create a key at console.anthropic.com -> API Keys and paste the whole thing (about 100 characters).")
    return ""


ANTHROPIC_API_KEY = _clean_key(os.getenv("ANTHROPIC_API_KEY", ""))
ANTHROPIC_KEY_PROBLEM = _key_problem(ANTHROPIC_API_KEY)
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5").strip()
# low | medium | high  - how hard the model thinks on each pipeline step
PIPELINE_EFFORT = os.getenv("PIPELINE_EFFORT", "medium").strip()
LIVE_DRAFT_EFFORT = os.getenv("LIVE_DRAFT_EFFORT", "low").strip()
# When true, never call Claude - use the built-in offline rules engine instead.
# (also offline if the key is obviously not a real key - the server window shows why)
OFFLINE_MODE = _bool("OFFLINE_MODE", False) or not ANTHROPIC_API_KEY or bool(ANTHROPIC_KEY_PROBLEM)

# ---- Local Whisper (offline speech-to-text) -------------------------------
# tiny | base | small | medium | large-v3   (bigger = more accurate, slower)
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small").strip()
WHISPER_LIVE_MODEL = os.getenv("WHISPER_LIVE_MODEL", "base").strip()
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu").strip()        # cpu | cuda
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip()
# 1 = fastest, 5 = slightly more accurate but ~2x slower on a laptop CPU
WHISPER_BEAM_SIZE = max(1, int(os.getenv("WHISPER_BEAM_SIZE", "2")))
# 0 = use every CPU thread
WHISPER_CPU_THREADS = int(os.getenv("WHISPER_CPU_THREADS", "0")) or (os.cpu_count() or 4)
# Words Whisper is less sure about than this are marked [Unclear - Please Check]
UNCLEAR_WORD_THRESHOLD = float(os.getenv("UNCLEAR_WORD_THRESHOLD", "0.45"))

# ---- Reminders --------------------------------------------------------------
REMINDER_MINUTES = int(os.getenv("REMINDER_MINUTES", "30"))
REMINDER_CHECK_SECONDS = int(os.getenv("REMINDER_CHECK_SECONDS", "60"))

# ---- Server -----------------------------------------------------------------
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "5000"))
# HTTPS port so phones can use the microphone (browsers require HTTPS for mics)
HTTPS_PORT = int(os.getenv("HTTPS_PORT", "5443"))
ENABLE_HTTPS = _bool("ENABLE_HTTPS", True)
