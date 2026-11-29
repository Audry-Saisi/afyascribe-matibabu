"""
Offline rules engine - used when there is no ANTHROPIC_API_KEY or OFFLINE_MODE=true.

It follows the SAME 5 steps and returns the SAME shapes as the AI pipeline, using
keyword rules instead of an AI model. Quality is lower than Claude, but it runs
100% on this computer with no internet, and it never invents facts: it only copies
what it finds in the transcript.
"""
import re
from datetime import date

from . import dialect, grounding
from .medical_vocab import apply_medical_corrections

FILLERS_RE = re.compile(r"\b(um+|uh+|erm+|eeh+|aah+|hmm+|ah+|you know|i mean)\b[,.]?\s*", re.IGNORECASE)

LABEL_MAP = {
    "doctor": "Clinician", "dr": "Clinician", "daktari": "Clinician", "clinician": "Clinician",
    "physician": "Clinician", "nurse": "Clinician", "co": "Clinician",
    "patient": "Patient", "pt": "Patient", "mgonjwa": "Patient", "client": "Patient",
    "mother": "Companion", "mama": "Companion", "father": "Companion", "relative": "Companion",
    "companion": "Companion",
}
LABEL_RE = re.compile(r"^\s*\[?(" + "|".join(LABEL_MAP) + r")\]?\s*[:\-]\s*", re.IGNORECASE)

PATIENT_HINTS = re.compile(r"\b(i have|i've|i feel|i am|i'm|my |me |nina|naskia|nasikia|nime|niko|sina|natapika|"
                           r"naharisha|inauma|kinauma|linauma|unauma)\b", re.IGNORECASE)
CLINICIAN_HINTS = re.compile(r"(\?|\b(temperature|temp|bp|blood pressure|pulse|on examination|o/e|exam|let me|"
                             r"i will|i'll|we will|we'll|take this|prescrib|follow up|come back|lab|test|refer|"
                             r"patient has|pt has|mgonjwa ana|chest is|abdomen is|tender|diagnos|impression|"
                             r"give|prescribe|start on|continue|tumia|meza)\b)",
                             re.IGNORECASE)

SYMPTOMS = {
    "fever": ["fever", "homa", "hot body", "feverish"],
    "headache": ["headache", "head ache", "kichwa inauma", "kichwa kinauma", "head is paining", "mutwe", "wiya", "omurwe"],
    "abdominal pain": ["abdominal pain", "stomach pain", "stomach ache", "tumbo inauma", "tumbo linauma", "belly pain"],
    "cough": ["cough", "kikohozi", "coughing"],
    "body aches": ["body ache", "body aches", "body pain", "mwili inauma", "mwili unauma", "joint pain"],
    "vomiting": ["vomit", "kutapika", "natapika", "nimetapika"],
    "diarrhoea": ["diarrhoea", "diarrhea", "kuhara", "naharisha", "loose stool"],
    "dizziness": ["dizzy", "dizziness", "kizunguzungu"],
    "chest pain": ["chest pain", "kifua kinauma", "kifua inauma"],
    "difficulty breathing": ["difficulty breathing", "short of breath", "shortness of breath", "siwezi kupumua"],
    "fatigue": ["tired", "fatigue", "weak", "nimechoka"],
    "chills": ["chills", "baridi", "shivering", "rigors"],
    "sore throat": ["sore throat", "koo inauma", "koo linauma"],
    "back pain": ["back pain", "mgongo inauma", "mgongo unauma"],
    "rash": ["rash", "upele"],
    "itching": ["itch", "kuwashwa"],
    "loss of appetite": ["no appetite", "loss of appetite", "sina hamu ya kula"],
    "runny nose / flu": ["runny nose", "mafua", "flu"],
    "painful urination": ["pain when urinating", "burning urine", "mkojo unauma", "dysuria"],
}

ICD_MAP = [
    ("malaria", "B54", "Unspecified malaria"),
    ("typhoid", "A01.0", "Typhoid fever"),
    ("pneumonia", "J18.9", "Pneumonia, unspecified organism"),
    ("urinary tract infection", "N39.0", "Urinary tract infection, site not specified"),
    ("uti", "N39.0", "Urinary tract infection, site not specified"),
    ("hypertension", "I10", "Essential (primary) hypertension"),
    ("diabetes", "E11.9", "Type 2 diabetes mellitus without complications"),
    ("upper respiratory", "J06.9", "Acute upper respiratory infection, unspecified"),
    ("gastroenteritis", "A09", "Infectious gastroenteritis and colitis, unspecified"),
    ("fever", "R50.9", "Fever, unspecified"),
    ("headache", "R51", "Headache"),
    ("cough", "R05", "Cough"),
    ("abdominal pain", "R10.4", "Other and unspecified abdominal pain"),
    ("vomiting", "R11", "Nausea and vomiting"),
    ("diarrhoea", "R19.7", "Diarrhoea, unspecified"),
    ("body aches", "M79.1", "Myalgia"),
    ("dizziness", "R42", "Dizziness and giddiness"),
    ("chest pain", "R07.4", "Chest pain, unspecified"),
    ("sore throat", "J02.9", "Acute pharyngitis, unspecified"),
    ("rash", "R21", "Rash and other nonspecific skin eruption"),
    ("fatigue", "R53", "Malaise and fatigue"),
]

DURATION_RE = re.compile(r"(\d+|one|two|three|four|five|six|seven|ten|a|moja|mbili|tatu|nne|tano|sita|saba)\s*"
                         r"(days?|weeks?|months?|hours?|siku|wiki|miezi|masaa)|"
                         r"(siku|wiki|miezi)\s+(moja|mbili|tatu|nne|tano|sita|saba|\d+)|since yesterday|tangu jana",
                         re.IGNORECASE)
DOSE_RE = re.compile(r"(\d+(?:\.\d+)?\s*(?:mg|g|mcg|ml|iu|tabs?|tablets?))", re.IGNORECASE)
FREQ_RE = re.compile(r"\b(od|bd|bid|tds|tid|qid|qds|prn|stat|once daily|twice daily|three times a day|"
                     r"every \d+ hours|nocte|mane)\b", re.IGNORECASE)


# ---------------------------------------------------------------- STEP 1
def clean_transcript(raw: str) -> str:
    text = apply_medical_corrections(raw or "")
    # split into turns: existing lines, or sentences if it is one long paragraph
    parts = [p for p in re.split(r"\n+", text) if p.strip()]
    if len(parts) <= 1:
        parts = [p for p in re.split(r"(?<=[.?!])\s+", text) if p.strip()]
    out, last = [], "Patient"
    for p in parts:
        label = None
        m = LABEL_RE.match(p)
        if m:
            label = LABEL_MAP[m.group(1).lower()]
            p = p[m.end():]
        p = FILLERS_RE.sub("", p).strip(" ,")
        if not p:
            continue
        if label is None:
            if re.search(r"\b(patient has|pt has|mgonjwa ana|complains of|c/o)\b", p, re.IGNORECASE):
                label = "Clinician"          # clinician dictation
            elif CLINICIAN_HINTS.search(p) and not PATIENT_HINTS.search(p):
                label = "Clinician"
            elif PATIENT_HINTS.search(p):
                label = "Patient"
            else:
                label = "Clinician" if last == "Patient" else "Patient"
        last = label
        out.append(f"[{label}] {dialect.gloss_known_phrases(p[0].upper() + p[1:])}")
    return "\n".join(out)


# ---------------------------------------------------------------- STEP 2
def _turns(clean: str):
    for line in clean.splitlines():
        m = re.match(r"\[(\w+)\]\s*(.*)", line)
        if m:
            yield m.group(1), m.group(2)


def _first(pattern, text, group=1, flags=re.IGNORECASE):
    m = re.search(pattern, text, flags)
    return m.group(group) if m else ""


def extract_facts(clean: str) -> dict:
    turns = list(_turns(clean))
    all_text = " ".join(t for _s, t in turns)
    clin = " ".join(t for s, t in turns if s == "Clinician")
    low = all_text.lower()

    symptoms = []
    for name, keys in SYMPTOMS.items():
        for k in keys:
            idx = low.find(k)
            if idx >= 0:
                window = all_text[max(0, idx - 60): idx + len(k) + 60]
                dur = DURATION_RE.search(window)
                symptoms.append({"symptom": name, "original_words": all_text[idx: idx + len(k)],
                                 "onset": "", "duration": dur.group(0) if dur else "", "severity": "", "notes": ""})
                break

    vitals = {
        "temperature": _first(r"(?:temp(?:erature)?|joto)\D{0,15}(\d{2}(?:\.\d)?)", all_text),
        "blood_pressure": _first(r"(\d{2,3}\s*/\s*\d{2,3})", all_text),
        "pulse": _first(r"(?:pulse|heart rate|hr|pr)\D{0,10}(\d{2,3})", all_text),
        "respiratory_rate": _first(r"(?:resp(?:iratory)? rate|rr)\D{0,10}(\d{1,2})", all_text),
        "spo2": _first(r"(?:spo2|sats?|oxygen(?: saturation)?)\D{0,10}(\d{2,3})", all_text),
        "weight": _first(r"(\d{1,3}(?:\.\d)?)\s*kg", all_text),
        "height": _first(r"(\d{2,3})\s*cm", all_text),
        "other": "",
    }
    if vitals["temperature"]:
        vitals["temperature"] += " °C"
    exam = [s.strip() for s in re.split(r"(?<=[.;])\s+", clin)
            if re.search(r"\b(on examination|o/e|exam|chest|abdomen|tender|clear|pallor|jaundice|"
                         r"dehydrat|lymph|throat|ears?|rash seen)\b", s, re.IGNORECASE)
            and not re.search(r"\?", s)]

    meds, seen_meds = [], set()
    for s, t in turns:
        for sent in re.split(r"(?<=[.;])\s+", t):
            drugs = grounding._drugs_in(sent)
            if drugs and (s == "Clinician" or re.search(r"\b(give|prescrib|take|start)\b", sent, re.IGNORECASE)):
                low_sent = sent.lower()
                # each medicine gets the dose/frequency written AFTER its own name (up to the next medicine)
                positions = sorted((low_sent.find(d), d) for d in drugs if low_sent.find(d) >= 0)
                positions = [(p, d) for p, d in positions
                             if not any(o != d and d in o and po <= p < po + len(o) for po, o in positions)]
                for i, (pos, d) in enumerate(positions):
                    if d in seen_meds:
                        continue
                    seen_meds.add(d)
                    end = positions[i + 1][0] if i + 1 < len(positions) else len(sent)
                    seg = sent[pos:end]
                    meds.append({"name": d, "dose": _first(DOSE_RE.pattern, seg),
                                 "route": _first(r"\b(oral|po|iv|im|topical)\b", seg),
                                 "frequency": _first(FREQ_RE.pattern, seg),
                                 "duration": _first(DURATION_RE.pattern, seg, group=0) or _first(DURATION_RE.pattern, sent, group=0)})
    current_meds = [m.strip() for m in re.findall(
        r"(?:already (?:taking|on)|currently (?:taking|on)|nimekuwa nikitumia)\s+([A-Za-z\- ]{3,30})", all_text, re.IGNORECASE)]

    allergies = re.findall(r"allerg\w*\s+(?:to\s+)?([A-Za-z\- ]{3,30})", all_text, re.IGNORECASE)
    if re.search(r"\b(no known (drug )?allergies|nkda|no allergies)\b", low):
        allergies = ["No known drug allergies"]

    concerns = [m.strip(" .") for m in re.findall(
        r"(?:thinks?|worried|afraid|fears?|anadhani|nadhani)\s+(?:it'?s|its|it is|that|ni)?\s*([^.,;]{3,40})",
        all_text, re.IGNORECASE)]
    assessment = [m.strip(" .") for m in re.findall(
        r"(?:diagnosis(?: is)?|impression(?: is)?|this (?:looks like|is likely)|likely|suspect)\s*:?\s*([^.;]{3,60})",
        clin, re.IGNORECASE)]

    def plan_sents(pattern):
        return [s.strip() for s in re.split(r"(?<=[.;])\s+", clin) if re.search(pattern, s, re.IGNORECASE)]

    unclear = dialect.UNCLEAR_RE.findall(all_text)
    hpi = "; ".join(f"{s['symptom']}" + (f" x {s['duration']}" if s["duration"] else "") for s in symptoms)
    return {
        "chief_complaint": symptoms[0]["symptom"] if symptoms else "",
        "patient_reported": {
            "symptoms": symptoms,
            "history_of_present_illness": hpi,
            "past_medical_history": [],
            "current_medications": current_meds,
            "allergies": [a.strip() for a in allergies],
            "social_history": "",
            "family_history": "",
        },
        "clinician_observations": {"vitals": vitals, "physical_exam": exam, "test_results": []},
        "assessment_stated_by_clinician": assessment,
        "patient_concerns": concerns,
        "plan": {
            "medications_prescribed": meds,
            "investigations": plan_sents(r"\b(lab|test|bs for mps|rdt|fbc|cbc|x-?ray|ultrasound|urinalysis|widal|stool)\b"),
            "referrals": plan_sents(r"\b(refer|referral)\b"),
            "follow_up": " ".join(plan_sents(r"\b(follow.?up|come back|review in|return in|rudi)\b")),
            "advice": plan_sents(r"\b(drink|rest|fluids|avoid|eat|sleep under|net)\b"),
            "other": [],
        },
        "unclear_items": unclear,
    }


# ---------------------------------------------------------------- STEP 3
def _section_kind(title: str) -> str:
    t = title.lower()
    for kind, keys in {
        "subjective": ["subjective", "history", "complaint", "hpi", "presenting", "symptom"],
        "objective": ["objective", "exam", "vital", "finding", "observation"],
        "assessment": ["assessment", "diagnos", "impression"],
        "plan": ["plan", "management", "treatment", "follow", "recommend"],
    }.items():
        if any(k in t for k in keys):
            return kind
    return "other"


def build_note(facts: dict, sections: list) -> list:
    pr, co, plan = facts["patient_reported"], facts["clinician_observations"], facts["plan"]
    v = co["vitals"]
    content = {
        "subjective": [f"CC: {facts['chief_complaint']}" if facts["chief_complaint"] else ""]
        + [f"{s['symptom'].capitalize()}" + (f" x {s['duration']}" if s["duration"] else "")
           + f" (pt: \"{s['original_words']}\")" for s in pr["symptoms"]]
        + ([f"Allergies: {', '.join(pr['allergies'])}"] if pr["allergies"] else [])
        + [f"Pt concern: {c}" for c in facts["patient_concerns"]]
        + [f"Unclear speech: {u}" for u in facts.get("unclear_items", [])],
        "objective": [f"{k.replace('_', ' ').title()}: {val}" for k, val in v.items() if val]
        + co["physical_exam"],
        "assessment": facts["assessment_stated_by_clinician"]
        or (["No diagnosis stated by clinician."] + [f"Pt suspects: {c}" for c in facts["patient_concerns"]]),
        "plan": [" ".join(x for x in [m["name"].capitalize(), m["dose"], m["route"], m["frequency"],
                                       ("x " + m["duration"]) if m["duration"] else ""] if x)
                 + ("" if m["dose"] else " [dose not stated]") for m in plan["medications_prescribed"]]
        + plan["investigations"] + plan["referrals"] + ([plan["follow_up"]] if plan["follow_up"] else [])
        + plan["advice"],
    }
    out = []
    for sec in sections:
        kind = _section_kind(sec["title"])
        lines = [l for l in content.get(kind, []) if l]
        out.append({"title": sec["title"], "content": "\n".join(lines) if lines else "Not documented."})
    return out


# ---------------------------------------------------------------- STEP 4
def billing(sections: list) -> dict:
    text = " ".join(s["content"] for s in sections if _section_kind(s["title"]) in ("assessment", "subjective")).lower()
    seen, icd = set(), []
    for key, code, desc in ICD_MAP:
        if key in text and code not in seen:
            seen.add(code)
            icd.append({"code": code, "description": desc,
                        "justification": f"'{key}' documented in the note (offline keyword match - verify).",
                        "transcript_evidence": key})
    return {"icd10": icd[:6],
            "cpt": [{"code": "99213", "description": "Office/outpatient visit, established patient, low complexity",
                     "justification": "Default E&M level - adjust to documented complexity."}]}


def patient_summary(sections: list, language: str) -> str:
    get = {(_section_kind(s["title"])): s["content"] for s in sections}
    sw = language.lower().startswith(("kiswahili", "swahili"))
    if sw:
        return ("Tulichopata:\n" + get.get("assessment", "") + "\n\nDawa zako na mpango:\n" + get.get("plan", "")
                + "\n\nRudi hospitali MARA MOJA ukiona: homa kali isiyopungua, kutapika kila kitu, kuchanganyikiwa, "
                  "kupumua kwa shida, degedege, au kutokwa na damu.\n\n(Muhtasari huu umetengenezwa bila AI - daktari athibitishe.)")
    return ("What we found:\n" + get.get("assessment", "") + "\n\nYour medicines and plan:\n" + get.get("plan", "")
            + "\n\nCome back to hospital IMMEDIATELY if you have: very high fever that does not go down, vomiting "
              "everything, confusion, difficulty breathing, fits/convulsions, or bleeding.\n\n"
              "(This summary was made by the offline engine - your doctor will check it.)")


def referral_letter(sections: list, doctor_name: str, app_name: str) -> str:
    body = "\n\n".join(f"{s['title']}:\n{s['content']}" for s in sections)
    return (f"Date: {date.today().isoformat()}\n\nDear Colleague,\n\nRe: Referral\n\n"
            "[No referral was discussed in this consultation - edit before sending]\n\n"
            f"Summary of consultation:\n\n{body}\n\nThank you for seeing this patient.\n\n"
            f"Yours sincerely,\n{doctor_name}\n{app_name}")


# ---------------------------------------------------------------- Tasks / templates
def tasks_from_plan(plan_text: str) -> list:
    tasks = []
    for line in re.split(r"[\n;]+|(?<=\.)\s+", plan_text or ""):
        l = line.strip(" -•.")
        if not l or l.lower().startswith("not documented"):
            continue
        cat = "general"
        if re.search(r"follow.?up|review|come back|return|rudi", l, re.IGNORECASE):
            cat = "follow_up"
        elif re.search(r"refer", l, re.IGNORECASE):
            cat = "referral"
        elif re.search(r"lab|test|fbc|cbc|bs for mps|rdt|urinalysis|widal|culture|stool", l, re.IGNORECASE):
            cat = "lab"
        elif re.search(r"x-?ray|ultrasound|scan|ct|mri", l, re.IGNORECASE):
            cat = "imaging"
        elif grounding._drugs_in(l):
            cat = "medication"
        else:
            continue
        due = None
        m = re.search(r"(\d+|one|two|three|seven|a)\s*(day|week|month)", l, re.IGNORECASE)
        if m:
            n = {"one": 1, "two": 2, "three": 3, "seven": 7, "a": 1}.get(m.group(1).lower(), None)
            n = n if n is not None else int(m.group(1))
            due = n * {"day": 1, "week": 7, "month": 30}[m.group(2).lower()]
        title = l if cat != "lab" or l.lower().startswith(("order", "do", "check")) else "Order: " + l
        tasks.append({"title": title[:140], "category": cat, "due_in_days": due})
    return tasks


def template_from_example(example: str) -> dict:
    heads = []
    for line in (example or "").splitlines():
        s = line.strip()
        m = re.match(r"^([A-Z][A-Za-z /&()-]{1,40}):\s*(.*)$", s) or re.match(r"^#+\s*(.+)$", s)
        if m and len(m.group(1).split()) <= 5:
            heads.append(m.group(1).strip())
        elif s.isupper() and 1 <= len(s.split()) <= 5:
            heads.append(s.title())
    seen, uniq = set(), []
    for h in heads:
        if h.lower() not in seen:
            seen.add(h.lower())
            uniq.append(h)
    if not uniq:
        uniq = ["Subjective", "Objective", "Assessment", "Plan"]
    return {"name": "Template from example", "description": "Created offline from headings in your example note.",
            "sections": [{"title": h, "guidance": ""} for h in uniq],
            "instructions": "Match the layout of the example note."}
