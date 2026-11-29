"""
TRIAGE + RED FLAG ALERTS (runs locally, no AI needed).

Every transcript is scanned for emergency keywords in English, Swahili and Sheng.
  RED    = emergency  -> big banner "URGENT - Refer to Emergency NOW" + alert sound
  YELLOW = see soon   (concerning, but not an emergency)
  GREEN  = routine

The keyword lists are deliberately cautious: a false RED is better than a missed
emergency. The clinician always makes the final decision. Add local phrases below.
"""
import re

# (label shown to the doctor, list of regex patterns)
RED_FLAGS = [
    ("Chest pain", [r"chest pain", r"pain in (my|the) chest", r"kifua (ki|i)?nauma", r"maumivu ya kifua"]),
    ("Difficulty breathing", [r"can'?t breathe", r"cannot breathe", r"difficulty (in )?breathing", r"short(ness)? of breath",
                              r"struggling to breathe", r"siwezi kupumua", r"kupumua kwa shida", r"anapumua kwa shida"]),
    ("Heavy bleeding", [r"heavy bleeding", r"bleeding (heavily|a lot|profusely)", r"a lot of blood", r"damu nyingi",
                        r"kutoka(na)? damu nyingi", r"vomiting blood", r"kutapika damu"]),
    ("Unconscious / collapsed", [r"unconscious", r"unresponsive", r"passed out", r"collapsed", r"fainted",
                                 r"amezimia", r"alizimia", r"hajitambui", r"amepoteza fahamu"]),
    ("Baby not moving (pregnancy)", [r"baby (is )?not moving", r"baby (has )?stopped moving", r"no fetal movement",
                                     r"reduced fetal movements?", r"mtoto hachezi", r"mtoto hacheza tumboni", r"mtoto haachezi"]),
    ("Convulsions / fits", [r"convuls", r"seizure", r"\bfits?\b", r"\bfitting\b", r"degedege", r"kifafa", r"anatetemeka mwili mzima"]),
    ("Poisoning", [r"poison", r"overdose", r"swallowed (bleach|paraffin|kerosene|pesticide|rat poison)", r"\bsumu\b",
                   r"amekunywa sumu", r"dawa ya panya", r"took too many (tablets|pills)"]),
    ("Snake bite", [r"snake ?bite", r"bitten by a snake", r"kuumwa na nyoka", r"ameumwa na nyoka"]),
    ("Severe burns", [r"severe burns?", r"badly burn(ed|t)", r"ameungua vibaya"]),
    ("Suicidal thoughts", [r"suicid", r"kill (my|him|her)self", r"want to die", r"kujiua", r"nataka kufa"]),
]

# Compound rule: severe headache together with a stiff neck (possible meningitis)
HEADACHE = [r"severe headache", r"worst headache", r"terrible headache", r"kichwa (ki|i)?nauma sana", r"maumivu makali ya kichwa"]
STIFF_NECK = [r"stiff neck", r"neck (is )?stiff", r"can'?t bend (my|the) neck", r"shingo ngumu", r"shingo (i|ina)?nauma (na )?haipindi"]

YELLOW_FLAGS = [
    ("High fever", [r"high fever", r"homa kali", r"\b(39|40|41)(\.\d)?\s*(°|degrees|c\b)"]),
    ("Vomiting everything / dehydration", [r"vomit(s|ing)? everything", r"can'?t keep (anything|food|water) down",
                                           r"anatapika kila kitu", r"dehydrat", r"sunken eyes"]),
    ("Pregnant with symptoms", [r"pregnan", r"nina mimba", r"ana mimba"]),
    ("Blood in urine/stool", [r"blood in (the )?(urine|stool)", r"damu kwenye (mkojo|choo)"]),
    ("Severe pain", [r"severe pain", r"maumivu makali", r"pain (is )?(10|9|8) out of 10"]),
    ("Young child unwell", [r"\b(infant|newborn|baby|toddler)\b", r"mtoto mchanga"]),
    ("Rapid breathing", [r"breathing (fast|rapidly)", r"anapumua haraka", r"fast breathing"]),
    ("Confusion", [r"confus", r"amechanganyikiwa", r"disoriented"]),
    ("Severe headache", HEADACHE),
]

LEVEL_RANK = {"GREEN": 0, "YELLOW": 1, "RED": 2}


NEGATION = re.compile(r"\b(no|not|denies|denied|without|never|negative for|hakuna|sina|hana|hajawahi|bila)\b", re.IGNORECASE)
# Safety-net ADVICE is not a symptom: "Come back if you have difficulty breathing", "Rudi ukiona degedege"
ADVICE = re.compile(r"\b(come back|return|go to (the )?(hospital|emergency)|rudi|if (you|the (child|baby|patient)|he|she|they|your)|"
                    r"in case|incase|ukiona|akipata|ukipata|watch (out )?for|warning signs?|danger signs?|red flags?|signs of)\b",
                    re.IGNORECASE)


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?\n])\s+|\n+", text or "") if s.strip()]


def _find(patterns, text):
    """First mention that is NOT a question ("Any chest pain?") and NOT negated ("no chest pain")."""
    for sentence in _sentences(text):
        if "?" in sentence:
            continue
        for p in patterns:
            for m in re.finditer(p, sentence, re.IGNORECASE):
                before = sentence[max(0, m.start() - 30): m.start()]
                if NEGATION.search(before) or ADVICE.search(sentence[: m.start()]):
                    continue
                return m.group(0)
    return None


def assess(transcript: str) -> dict:
    """Return {"level": RED|YELLOW|GREEN, "reasons": [{"flag", "matched", "level"}]}."""
    text = transcript or ""
    reasons = []
    for label, pats in RED_FLAGS:
        hit = _find(pats, text)
        if hit:
            reasons.append({"flag": label, "matched": hit, "level": "RED"})
    h, n = _find(HEADACHE, text), _find(STIFF_NECK, text)
    if h and n:
        reasons.append({"flag": "Severe headache + stiff neck (possible meningitis)", "matched": f"{h} / {n}", "level": "RED"})
    for label, pats in YELLOW_FLAGS:
        if label == "Severe headache" and h and n:
            continue
        hit = _find(pats, text)
        if hit:
            reasons.append({"flag": label, "matched": hit, "level": "YELLOW"})
    level = "GREEN"
    for r in reasons:
        if LEVEL_RANK[r["level"]] > LEVEL_RANK[level]:
            level = r["level"]
    return {"level": level, "reasons": reasons}
