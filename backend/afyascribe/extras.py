"""
Small helpers for: SMS to patient (simulated), voice commands, patient QR codes,
and diagnosis names for the analytics dashboard.
"""
import io
import re
import secrets

from . import config

# ---------------------------------------------------------------- SMS
RED_FLAG_HINTS = [
    (r"malaria|fever|homa|typhoid", "the fever lasts more than 3 days, or you vomit everything or feel confused"),
    (r"pneumonia|cough|breath|chest|asthma", "breathing becomes fast or difficult"),
    (r"diarrh|gastro|vomit|dehydrat", "you cannot drink, see blood in the stool, or feel very weak"),
    (r"hypertension|blood pressure|\bbp\b", "you get a severe headache, chest pain or weakness of one side"),
    (r"diabet|sugar", "you feel confused, very thirsty or faint"),
    (r"urinary|uti|dysuria", "you get fever, back pain or blood in the urine"),
    (r"pregnan|antenatal|anc", "you bleed, get a severe headache, or the baby stops moving"),
    (r"urticaria|allerg|rash", "your lips or face swell or you struggle to breathe"),
]


def _first_name(full: str) -> str:
    return (full or "").split(" ")[0] or "there"


def _doctor_short(full: str) -> str:
    name = re.sub(r"^(dr\.?|doctor|nurse|pharm\.?)\s+", "", full or "", flags=re.IGNORECASE)
    return f"Dr. {name}"


def build_sms(patient_name: str, doctor_name: str, prescription: str, note_text: str) -> str:
    meds = "; ".join(l.strip() for l in (prescription or "").splitlines() if l.strip()) or "no medicines prescribed"
    low = (note_text or "").lower()
    red_flag = next((hint for pat, hint in RED_FLAG_HINTS if re.search(pat, low)), "you feel worse or get new symptoms")
    return (f"Hi {_first_name(patient_name)}, from {config.CLINIC_NAME}: {meds}. "
            f"Come back if {red_flag}. - {_doctor_short(doctor_name)}")


# ---------------------------------------------------------------- Voice commands
WAKE = re.compile(r"\b(m[ae]t[iy]\s*-?\s*bab[uoa]+|matibabu)\b", re.IGNORECASE)
COMMANDS = [
    ("start", re.compile(r"\b(start (the |a )?visit|start recording|begin (the )?visit|anza (ziara|kurekodi))\b", re.IGNORECASE)),
    ("generate", re.compile(r"\b(generate( the| a)?( draft)?( note)?|create (the )?note|tengeneza)\b", re.IGNORECASE)),
    ("approve", re.compile(r"\b(approve|approved|confirm|kubali|thibitisha)\b", re.IGNORECASE)),
]


def parse_command(text: str, require_wake: bool = False) -> str | None:
    t = text or ""
    if require_wake and not WAKE.search(t):
        return None
    for name, pattern in COMMANDS:
        if pattern.search(t):
            return name
    return None


VOICE_HINT = "Matibabu, start visit. Matibabu, generate note. Matibabu, approve."


# ---------------------------------------------------------------- Patient QR codes
QR_PREFIX = "AFYASCRIBE"


def new_qr_token() -> str:
    return secrets.token_hex(5).upper()


def qr_payload(patient) -> str:
    return f"{QR_PREFIX}|{patient['patient_code']}|{patient['qr_token']}"


def parse_qr(payload: str):
    """Returns (patient_code, token) from a scanned QR, or (code, None) for a typed Patient ID."""
    p = (payload or "").strip()
    parts = p.split("|")
    if len(parts) == 3 and parts[0].upper() == QR_PREFIX:
        return parts[1].strip().upper(), parts[2].strip().upper()
    return p.upper(), None


def qr_svg(payload: str) -> bytes:
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(payload, image_factory=qrcode.image.svg.SvgPathFillImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- Diagnosis names (analytics)
ICD_NAMES = {
    "B54": "Malaria", "B50.9": "Falciparum malaria", "A01.0": "Typhoid fever", "J18.9": "Pneumonia",
    "N39.0": "Urinary tract infection", "I10": "Hypertension", "E11.9": "Type 2 diabetes",
    "J06.9": "Upper respiratory infection", "A09": "Gastroenteritis", "R50.9": "Fever", "R51": "Headache",
    "R05": "Cough", "R10.4": "Abdominal pain", "R11": "Nausea & vomiting", "R19.7": "Diarrhoea",
    "M79.1": "Myalgia", "R42": "Dizziness", "R07.4": "Chest pain", "J02.9": "Pharyngitis", "R21": "Rash",
    "R53": "Fatigue", "M54.5": "Low back pain", "L50.0": "Allergic urticaria", "R56.9": "Convulsions",
    "I20.9": "Angina", "O36.8": "Reduced fetal movements",
}
