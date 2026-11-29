"""
DRUG INTERACTION + ALLERGY CHECKER (local list, works offline).

50 medicines commonly used in Kenya, with brand names / abbreviations, a small
table of well-known clinically important interactions, and allergy classes.

  RED    "Warning: Drug A + Drug B = Dangerous"   (avoid / needs specialist plan)
  AMBER  "Caution: ..."                            (monitor, adjust dose or timing)
  GREEN  "No interaction found"

IMPORTANT: this is a safety net, not a complete interaction database. It only
knows the pairs listed below. Always confirm with the Kenya National Formulary /
a pharmacist. Pharmacists can extend INTERACTIONS and DRUGS below.
"""
import re

# canonical name -> (class, [synonyms / brands / abbreviations as regex])
DRUGS = {
    "paracetamol": ("analgesic", [r"paracetamol", r"panadol", r"acetaminophen", r"calpol"]),
    "ibuprofen": ("nsaid", [r"ibuprofen", r"brufen"]),
    "diclofenac": ("nsaid", [r"diclofenac", r"voltaren", r"cataflam"]),
    "aspirin": ("nsaid", [r"aspirin", r"acetylsalicylic"]),
    "amoxicillin": ("penicillin", [r"amoxicillin", r"amoxil", r"amoxyl"]),
    "amoxicillin-clavulanate": ("penicillin", [r"amoxicillin[- ]clavulan\w*", r"co-?amoxiclav", r"augmentin"]),
    "flucloxacillin": ("penicillin", [r"flucloxacillin", r"floxapen"]),
    "benzylpenicillin": ("penicillin", [r"benzyl ?penicillin", r"crystal(line)? penicillin", r"\bx-?pen\b"]),
    "ceftriaxone": ("cephalosporin", [r"ceftriaxone", r"rocephin"]),
    "azithromycin": ("macrolide", [r"azithromycin", r"zithromax"]),
    "erythromycin": ("macrolide", [r"erythromycin"]),
    "clarithromycin": ("macrolide", [r"clarithromycin", r"klacid"]),
    "ciprofloxacin": ("quinolone", [r"ciprofloxacin", r"\bcipro\b"]),
    "doxycycline": ("tetracycline", [r"doxycycline"]),
    "metronidazole": ("nitroimidazole", [r"metronidazole", r"flagyl"]),
    "cotrimoxazole": ("sulfonamide", [r"co-?trimoxazole", r"septrin", r"bactrim", r"sulfamethoxazole"]),
    "nitrofurantoin": ("antibiotic", [r"nitrofurantoin"]),
    "gentamicin": ("aminoglycoside", [r"gentamicin"]),
    "artemether-lumefantrine": ("antimalarial", [r"artemether[- ]lumefantrine", r"coartem", r"\bAL\b", r"artemether"]),
    "artesunate": ("antimalarial", [r"artesunate"]),
    "quinine": ("antimalarial", [r"quinine"]),
    "metformin": ("antidiabetic", [r"metformin", r"glucophage"]),
    "glibenclamide": ("sulfonylurea", [r"glibenclamide", r"daonil"]),
    "insulin": ("antidiabetic", [r"insulin", r"mixtard", r"actrapid"]),
    "amlodipine": ("ccb", [r"amlodipine"]),
    "nifedipine": ("ccb", [r"nifedipine"]),
    "enalapril": ("ace-inhibitor", [r"enalapril"]),
    "losartan": ("arb", [r"losartan"]),
    "hydrochlorothiazide": ("diuretic", [r"hydrochlorothiazide", r"\bhctz\b"]),
    "furosemide": ("diuretic", [r"furosemide", r"frusemide", r"lasix"]),
    "spironolactone": ("k-sparing-diuretic", [r"spironolactone", r"aldactone"]),
    "atenolol": ("beta-blocker", [r"atenolol"]),
    "simvastatin": ("statin", [r"simvastatin"]),
    "warfarin": ("anticoagulant", [r"warfarin"]),
    "salbutamol": ("bronchodilator", [r"salbutamol", r"ventolin"]),
    "prednisolone": ("steroid", [r"prednisolone", r"prednisone"]),
    "omeprazole": ("ppi", [r"omeprazole"]),
    "ors": ("rehydration", [r"\bors\b", r"oral rehydration"]),
    "zinc": ("supplement", [r"\bzinc\b"]),
    "ferrous sulphate": ("iron", [r"ferrous (sulphate|sulfate|fumarate)", r"\biron tablets?\b", r"\bifas\b"]),
    "folic acid": ("supplement", [r"folic acid"]),
    "albendazole": ("anthelmintic", [r"albendazole", r"zentel"]),
    "fluconazole": ("azole", [r"fluconazole", r"diflucan"]),
    "acyclovir": ("antiviral", [r"a[cs]yclovir", r"zovirax"]),
    "rifampicin": ("tb", [r"rifampicin", r"rifampin", r"\brhze?\b"]),
    "isoniazid": ("tb", [r"isoniazid", r"\binh\b"]),
    "tld (tenofovir/lamivudine/dolutegravir)": ("arv", [r"\btld\b", r"dolutegravir", r"\bdtg\b"]),
    "carbamazepine": ("anticonvulsant", [r"carbamazepine", r"tegretol"]),
    "diazepam": ("benzodiazepine", [r"diazepam", r"valium"]),
    "tramadol": ("opioid", [r"tramadol"]),
}
# 50 medicines exactly
assert len(DRUGS) == 50, len(DRUGS)

# Extra medicines that are recognised for interaction checks (not part of the 50 list)
EXTRA = {
    "morphine": ("opioid", [r"morphine"]),
    "amitriptyline": ("tca", [r"amitriptyline"]),
    "fluoxetine": ("ssri", [r"fluoxetine", r"prozac"]),
    "phenytoin": ("anticonvulsant", [r"phenytoin", r"epanutin"]),
}
ALL_DRUGS = {**DRUGS, **EXTRA}

D, C = "dangerous", "caution"
TLD = "tld (tenofovir/lamivudine/dolutegravir)"

# (drug A or class:xxx, drug B or class:xxx, severity, explanation)
INTERACTIONS = [
    ("warfarin", "class:nsaid", D, "high risk of serious bleeding"),
    ("warfarin", "metronidazole", D, "metronidazole raises warfarin levels - bleeding risk"),
    ("warfarin", "cotrimoxazole", D, "cotrimoxazole raises warfarin levels - bleeding risk"),
    ("warfarin", "fluconazole", D, "fluconazole raises warfarin levels - bleeding risk"),
    ("warfarin", "ciprofloxacin", D, "ciprofloxacin can raise INR - bleeding risk"),
    ("warfarin", "rifampicin", D, "rifampicin strongly reduces warfarin effect - clot risk"),
    ("class:nsaid", "class:nsaid", D, "two NSAIDs together - stomach ulcer and bleeding risk, no extra benefit"),
    ("simvastatin", "clarithromycin", D, "risk of severe muscle breakdown (rhabdomyolysis)"),
    ("simvastatin", "erythromycin", D, "risk of severe muscle breakdown (rhabdomyolysis)"),
    ("tramadol", "fluoxetine", D, "serotonin syndrome and seizure risk"),
    ("tramadol", "amitriptyline", D, "serotonin syndrome and seizure risk"),
    ("tramadol", "morphine", D, "two opioids - breathing can slow dangerously"),
    ("tramadol", "diazepam", D, "opioid + benzodiazepine - dangerous sedation / slowed breathing"),
    ("morphine", "diazepam", D, "opioid + benzodiazepine - dangerous sedation / slowed breathing"),
    ("enalapril", "spironolactone", D, "dangerously high potassium (hyperkalaemia)"),
    ("losartan", "spironolactone", D, "dangerously high potassium (hyperkalaemia)"),
    ("enalapril", "losartan", D, "dual blockade (ACE inhibitor + ARB) - kidney injury and high potassium"),
    ("rifampicin", TLD, D, "rifampicin lowers dolutegravir levels - dolutegravir dose must be adjusted per national ART guidelines"),
    ("carbamazepine", TLD, D, "carbamazepine lowers dolutegravir levels - risk of HIV treatment failure"),
    ("phenytoin", TLD, D, "phenytoin lowers dolutegravir levels - risk of HIV treatment failure"),
    ("simvastatin", "fluconazole", C, "higher statin levels - watch for muscle pain"),
    ("artemether-lumefantrine", "quinine", C, "both can prolong the QT interval - ECG/clinical monitoring"),
    ("artemether-lumefantrine", "class:macrolide", C, "QT prolongation risk"),
    ("artemether-lumefantrine", "fluconazole", C, "QT prolongation risk"),
    ("glibenclamide", "cotrimoxazole", C, "low blood sugar (hypoglycaemia) risk"),
    ("glibenclamide", "fluconazole", C, "low blood sugar (hypoglycaemia) risk"),
    ("glibenclamide", "rifampicin", C, "rifampicin reduces glibenclamide effect - check sugars"),
    ("class:nsaid", "prednisolone", C, "stomach ulcer / bleeding risk - consider a PPI"),
    ("class:nsaid", "enalapril", C, "reduced BP control and kidney risk"),
    ("class:nsaid", "losartan", C, "reduced BP control and kidney risk"),
    ("class:nsaid", "furosemide", C, "reduced diuretic effect and kidney risk"),
    ("ciprofloxacin", "ferrous sulphate", C, "iron blocks ciprofloxacin absorption - give 2 hours apart"),
    ("ciprofloxacin", "zinc", C, "zinc blocks ciprofloxacin absorption - give 2 hours apart"),
    ("doxycycline", "ferrous sulphate", C, "iron blocks doxycycline absorption - give 2-3 hours apart"),
    ("doxycycline", "zinc", C, "zinc blocks doxycycline absorption - give 2-3 hours apart"),
    ("isoniazid", "carbamazepine", C, "carbamazepine levels rise - toxicity risk"),
    ("isoniazid", "phenytoin", C, "phenytoin levels rise - toxicity risk"),
    ("rifampicin", "nifedipine", C, "rifampicin reduces nifedipine effect"),
    ("rifampicin", "amlodipine", C, "rifampicin reduces amlodipine effect"),
    ("clarithromycin", "carbamazepine", C, "carbamazepine toxicity risk"),
    ("fluconazole", "phenytoin", C, "phenytoin toxicity risk"),
    ("atenolol", "salbutamol", C, "beta-blocker can blunt salbutamol and worsen asthma"),
    ("amitriptyline", "fluoxetine", C, "raised amitriptyline levels / serotonin effects"),
    ("gentamicin", "furosemide", C, "increased risk of hearing and kidney damage"),
]

# allergy word (regex) -> classes / drugs it covers, severity
ALLERGY_RULES = [
    (r"penicillin|amoxicillin|augmentin|flucloxacillin|beta[- ]?lactam", {"class:penicillin"}, D),
    (r"penicillin|beta[- ]?lactam", {"class:cephalosporin"}, C),     # possible cross-reactivity
    (r"sulfa|sulpha|sulphonamide|sulfonamide|septrin|cotrimoxazole|bactrim", {"class:sulfonamide"}, D),
    (r"nsaid|aspirin|ibuprofen|brufen|diclofenac", {"class:nsaid"}, D),
    (r"quinolone|cipro", {"class:quinolone"}, D),
    (r"macrolide|erythromycin|azithromycin", {"class:macrolide"}, D),
]


def find_drugs(text: str) -> list:
    """Return medicines mentioned in text: [{"name", "class", "matched"}] (each once)."""
    found = []
    for name, (cls, pats) in ALL_DRUGS.items():
        for p in pats:
            flags = 0 if p == r"\bAL\b" else re.IGNORECASE      # "AL" only in capitals
            m = re.search(p if p.startswith(r"\b") else r"(?<![\w-])" + p + r"(?![\w-])", text or "", flags)
            if m:
                found.append({"name": name, "class": cls, "matched": m.group(0)})
                break
    # "artemether-lumefantrine" also matches the plain "artemether" synonym - keep one entry
    return found


def display(name: str) -> str:
    return "TLD (tenofovir/lamivudine/dolutegravir)" if name.startswith("tld") else name[:1].upper() + name[1:]


def _matches(spec: str, drug: dict) -> bool:
    return drug["class"] == spec[6:] if spec.startswith("class:") else drug["name"] == spec


def check(prescription_text: str, allergies: str = "") -> dict:
    drugs = find_drugs(prescription_text)
    interactions, seen = [], set()
    for i, a in enumerate(drugs):
        for b in drugs[i + 1:]:
            for x, y, sev, why in INTERACTIONS:
                if (_matches(x, a) and _matches(y, b)) or (_matches(x, b) and _matches(y, a)):
                    key = tuple(sorted((a["name"], b["name"])))
                    if key in seen:
                        continue
                    seen.add(key)
                    label = "Dangerous" if sev == D else "Caution"
                    interactions.append({
                        "a": a["name"], "b": b["name"], "severity": sev, "reason": why,
                        "message": f"{'Warning' if sev == D else 'Caution'}: {display(a['name'])} + {display(b['name'])} = {label} ({why})",
                    })
    allergy_alerts = []
    allergy_text = (allergies or "").strip()
    if allergy_text and not re.fullmatch(r"\s*(nkda|none|no known (drug )?allergies|nil)\s*", allergy_text, re.IGNORECASE):
        for d in drugs:
            hit = None
            if re.search(re.escape(d["name"].split(" ")[0]), allergy_text, re.IGNORECASE):
                hit = (D, f"patient is allergic to {d['name']}")
            else:
                for pattern, covers, sev in ALLERGY_RULES:
                    if re.search(pattern, allergy_text, re.IGNORECASE) and any(_matches(c, d) for c in covers):
                        hit = (sev, f"patient allergy '{allergy_text}' - {d['name']} is in the {d['class']} group")
                        break
            if hit:
                allergy_alerts.append({"drug": d["name"], "severity": hit[0],
                                       "message": f"{'ALLERGY WARNING' if hit[0] == D else 'Allergy caution'}: {hit[1]}"})
    if any(x["severity"] == D for x in interactions + allergy_alerts):
        status = "red"
    elif interactions or allergy_alerts:
        status = "amber"
    else:
        status = "green"
    summary = ("No interaction found" if status == "green" and len(drugs) >= 1 else
               "No medicines detected" if not drugs else
               f"{len([x for x in interactions + allergy_alerts if x['severity'] == D])} dangerous, "
               f"{len([x for x in interactions + allergy_alerts if x['severity'] == C])} caution")
    return {"drugs": drugs, "interactions": interactions, "allergy_alerts": allergy_alerts,
            "status": status, "summary": summary, "known_drug_count": len(DRUGS)}
