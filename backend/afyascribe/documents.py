"""
Document processing with a Vision Language Model (Claude vision).

Upload a photo (JPG/PNG/WEBP) or PDF of a Kenyan ID card, NHIF/SHA card, referral
form or lab report, and AfyaScribe extracts Name, ID number, Date of birth, Age,
Sex, Phone, etc. - ready to fill the patient registration form.

Needs ANTHROPIC_API_KEY (the image is sent to Claude). In offline mode, PDFs
with selectable text get a basic keyword extraction; photos need the AI.
"""
import base64
import io
import re
from datetime import date

from . import llm, prompts

FIELDS = ["full_name", "national_id", "date_of_birth", "age", "sex", "phone", "county",
          "document_type", "nhif_or_sha_number"]

SCHEMA = {
    "type": "object",
    "properties": {
        **{f: {"type": "string"} for f in FIELDS},
        "other_fields": {"type": "array", "items": {
            "type": "object",
            "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
            "required": ["label", "value"], "additionalProperties": False}},
        "confidence_note": {"type": "string"},
    },
    "required": FIELDS + ["other_fields", "confidence_note"],
    "additionalProperties": False,
}

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}


def _age_from_dob(dob: str) -> str:
    try:
        y, m, d = (int(x) for x in dob[:10].split("-"))
        t = date.today()
        return str(t.year - y - ((t.month, t.day) < (m, d)))
    except (ValueError, AttributeError):
        return ""


def extract(data: bytes, mime: str) -> dict:
    mime = (mime or "").lower()
    if not llm.available():
        return _offline_extract(data, mime)
    b64 = base64.standard_b64encode(data).decode("ascii")
    if mime in IMAGE_TYPES:
        block = {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}}
    elif mime == "application/pdf":
        block = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    else:
        raise ValueError("Please upload a JPG, PNG, WEBP image or a PDF.")
    result = llm.complete_json(
        prompts.DOCUMENT_EXTRACT.format(today=date.today().isoformat()),
        [block, {"type": "text", "text": "Extract the patient details from this document."}],
        SCHEMA,
    )
    if not result.get("age") and result.get("date_of_birth"):
        result["age"] = _age_from_dob(result["date_of_birth"])
    result["engine"] = "claude-vision"
    return result


def _offline_extract(data: bytes, mime: str) -> dict:
    text = ""
    if mime == "application/pdf":
        try:
            from pypdf import PdfReader
            text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages[:5])
        except Exception:  # noqa: BLE001
            text = ""
    if not text.strip():
        raise ValueError("Reading photos needs the AI (set ANTHROPIC_API_KEY in backend/.env). "
                         "In offline mode only PDFs with selectable text can be read.")

    def find(p):
        m = re.search(p, text, re.IGNORECASE)
        return m.group(1).strip() if m else ""

    dob = find(r"(?:date of birth|dob)\s*[:\-]?\s*([0-9]{1,2}[./-][0-9]{1,2}[./-][0-9]{2,4}|[0-9]{4}-[0-9]{2}-[0-9]{2})")
    result = {f: "" for f in FIELDS}
    result.update({
        "full_name": find(r"(?:full names?|name)\s*[:\-]\s*([A-Za-z' ]{3,60})"),
        "national_id": find(r"(?:id (?:no|number)|national id)\s*[.:\-]?\s*(\d{6,9})"),
        "date_of_birth": dob,
        "sex": find(r"\b(?:sex|gender)\s*[:\-]?\s*(male|female|m|f)\b"),
        "phone": find(r"((?:\+254|0)7\d{8})"),
        "document_type": "PDF (offline text extraction)",
        "other_fields": [],
        "confidence_note": "Offline keyword extraction - please check every field.",
        "engine": "offline",
    })
    result["age"] = _age_from_dob(dob) if re.match(r"\d{4}-", dob or "") else ""
    return result
