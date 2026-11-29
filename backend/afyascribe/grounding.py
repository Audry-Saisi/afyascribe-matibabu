"""
Deterministic grounding checks (no AI needed).

Every note line is split out and checked against the transcript:
  * numbers / doses / vitals in the line must appear in the transcript
  * medicine names in the line must appear in the transcript
  * lines with [Unclear - Please Check] are marked "unclear" (YELLOW)
These checks run on top of the AI self-audit (Step 5). A line is RED if
EITHER the AI audit or these checks say it is unsupported.
"""
import re

from . import dialect

# Medicine names we look for (lowercase). Extend as needed.
KNOWN_DRUGS = {
    "paracetamol", "panadol", "ibuprofen", "diclofenac", "aspirin", "amoxicillin", "augmentin",
    "amoxicillin-clavulanate", "azithromycin", "erythromycin", "ciprofloxacin", "doxycycline",
    "metronidazole", "flagyl", "cotrimoxazole", "septrin", "ceftriaxone", "cefuroxime", "gentamicin",
    "artemether-lumefantrine", "artemether", "coartem", "artesunate", "quinine", "dihydroartemisinin",
    "metformin", "glibenclamide", "insulin", "amlodipine", "nifedipine", "enalapril", "lisinopril",
    "losartan", "hydrochlorothiazide", "furosemide", "atenolol", "salbutamol", "prednisolone",
    "prednisone", "hydrocortisone", "omeprazole", "ranitidine", "ors", "zinc", "ferrous sulphate",
    "folic acid", "albendazole", "mebendazole", "fluconazole", "clotrimazole", "acyclovir",
    "isoniazid", "rifampicin", "ethambutol", "pyrazinamide", "tenofovir", "lamivudine",
    "dolutegravir", "tld", "nitrofurantoin", "chlorpheniramine", "cetirizine", "loratadine", "tramadol", "morphine",
}

def _load_drug_checker_names():
    """Also recognise every medicine (and brand name) known to the drug interaction checker."""
    try:
        from .drugs import ALL_DRUGS
    except ImportError:
        return set()
    names = set()
    for name, (_cls, pats) in ALL_DRUGS.items():
        names.add(name.split(" (")[0])
        for p in pats:
            plain = p.replace(r"\b", "")
            if re.fullmatch(r"[a-z][a-z \-]+", plain):
                names.add(plain)
    return names


KNOWN_DRUGS |= _load_drug_checker_names()

_NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?:\s*(mg|g|mcg|ml|mls|iu|%|mmhg|bpm|kg|cm|°c|c|days?|weeks?|months?|hrs?|hours?|years?|yrs?|/min))?",
                     re.IGNORECASE)
_SKIP_LINE_RE = re.compile(r"^\s*(not documented\.?|\(waiting\.\.\.\)|-+)\s*$", re.IGNORECASE)

# Number words in English and Swahili so "three days" / "siku tatu" match "3 days"
_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14, "twenty": 20, "thirty": 30,
    "moja": 1, "mbili": 2, "tatu": 3, "nne": 4, "tano": 5, "sita": 6, "saba": 7, "nane": 8,
    "tisa": 9, "kumi": 10, "a week": 7, "wiki": 7, "fortnight": 14,
}


def _numbers_in(text: str) -> set:
    nums = set()
    for m in _NUM_RE.finditer(text or ""):
        try:
            nums.add(float(m.group(1)))
        except ValueError:
            pass
    low = (text or "").lower()
    for word, val in _NUMBER_WORDS.items():
        if re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", low):
            nums.add(float(val))
    # "BP 120/80" -> 120 and 80
    for a, b in re.findall(r"(\d{2,3})\s*/\s*(\d{2,3})", text or ""):
        nums.update({float(a), float(b)})
    return nums


def _drugs_in(text: str) -> set:
    low = (text or "").lower()
    return {d for d in KNOWN_DRUGS if re.search(r"(?<![\w-])" + re.escape(d) + r"(?![\w-])", low)}


def split_note_lines(sections: list) -> list:
    """[{'title','content'}] -> [{'id','section','text'}] - one entry per non-empty line."""
    out = []
    for si, sec in enumerate(sections or []):
        prefix = (re.sub(r"[^A-Za-z]", "", sec.get("title", "")) or f"S{si}")[:3].upper() + str(si)
        n = 0
        for line in (sec.get("content") or "").splitlines():
            if not line.strip():
                continue
            n += 1
            out.append({"id": f"{prefix}-{n}", "section": sec.get("title", ""), "text": line.strip()})
    return out


def check_line(line: str, transcript: str) -> dict:
    """Return {'status','reason'} for one note line using deterministic checks."""
    if dialect.UNCLEAR_RE.search(line):
        return {"status": "unclear", "reason": "Contains words the system could not hear clearly."}
    if _SKIP_LINE_RE.match(line):
        return {"status": "supported", "reason": ""}
    t_nums = _numbers_in(transcript)
    # Ignore ICD codes, dates and list numbering like "1." when comparing numbers
    cleaned = re.sub(r"\b[A-Z]\d{2}(\.\d+)?\b", " ", line)
    cleaned = re.sub(r"^\s*\d+[.)]\s+", " ", cleaned)
    # clinical duration shorthand: 3/7 = 3 days, 2/52 = 2 weeks, 6/12 = 6 months, 4/24 = 4 hours
    cleaned = re.sub(r"\b(\d{1,2})\s*/\s*(7|52|12|24)\b", r"\1", cleaned)
    cleaned = re.sub(r"\d{4}-\d{2}-\d{2}", " ", cleaned)
    missing_nums = sorted(n for n in _numbers_in(cleaned) if n not in t_nums)
    missing_drugs = sorted(_drugs_in(line) - _drugs_in(transcript))
    # brand/generic pairs count as the same drug
    pairs = [("coartem", "artemether-lumefantrine"), ("panadol", "paracetamol"), ("flagyl", "metronidazole"),
             ("septrin", "cotrimoxazole"), ("artemether", "artemether-lumefantrine")]
    t_drugs = _drugs_in(transcript)
    for a, b in pairs:
        if a in missing_drugs and b in t_drugs:
            missing_drugs.remove(a)
        if b in missing_drugs and a in t_drugs:
            missing_drugs.remove(b)
    problems = []
    if missing_nums:
        problems.append("number(s) not found in transcript: " + ", ".join(f"{n:g}" for n in missing_nums))
    if missing_drugs:
        problems.append("medicine(s) not mentioned in transcript: " + ", ".join(missing_drugs))
    if problems:
        return {"status": "unsupported", "reason": "; ".join(problems).capitalize() + "."}
    return {"status": "supported", "reason": ""}


def merge_audit(note_lines: list, ai_results: dict, transcript: str) -> dict:
    """Combine AI audit (by line id) with deterministic checks. Worst status wins."""
    rank = {"supported": 0, "unclear": 1, "unsupported": 2}
    lines = []
    for nl in note_lines:
        det = check_line(nl["text"], transcript)
        ai = ai_results.get(nl["id"], {})
        ai_status = ai.get("status", "supported") if ai else "supported"
        status = det["status"] if rank[det["status"]] >= rank.get(ai_status, 0) else ai_status
        reasons = [r for r in (ai.get("reason") if ai_status != "supported" else "", det["reason"]) if r]
        lines.append({
            **nl,
            "status": status,
            "ai_status": ai_status if ai else "",
            "category": ai.get("category", ""),
            "reason": " | ".join(reasons),
            "evidence": ai.get("evidence", ""),
        })
    counts = {s: sum(1 for l in lines if l["status"] == s) for s in rank}
    return {"lines": lines, "counts": counts}


def recheck(sections: list, transcript: str, previous: dict | None = None) -> dict:
    """Re-run deterministic checks after the doctor edits (keeps AI results for unchanged lines)."""
    prev = {l["text"]: l for l in (previous or {}).get("lines", [])}
    note_lines = split_note_lines(sections)
    ai = {}
    for nl in note_lines:
        old = prev.get(nl["text"])
        if old and old.get("ai_status"):
            ai[nl["id"]] = {"status": old["ai_status"], "category": old.get("category", ""),
                            "reason": old.get("reason", "") if old["ai_status"] != "supported" else "",
                            "evidence": old.get("evidence", "")}
    return merge_audit(note_lines, ai, transcript)
