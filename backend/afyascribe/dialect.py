"""
AfyaScribe — Kenyan language support (Swahili, Sheng, Kikuyu, Luo, Luhya).

What this file does
-------------------
1. CUSTOM DICTIONARY of common patient phrases -> English clinical meaning.
   These phrases are given to Whisper as a "hint" (initial prompt) so it spells
   them correctly, and to the AI pipeline so it understands them.
2. UNCLEAR MARKING: if Whisper is not confident about a word, we do NOT guess.
   The word is replaced with  [Unclear - Please Check: "what-it-heard"]
   and the UI highlights it YELLOW.

IMPORTANT - please have local staff review this list.
Whisper understands Swahili and English well. It does NOT officially support
Sheng, Kikuyu, Luo (Dholuo) or Luhya, so words in those languages often come out
as phonetic spellings. Add the phrases your patients actually use to
CUSTOM_PHRASES below (or in backend/data/custom_dictionary.txt, one per line as
"phrase = meaning"), and AfyaScribe will recognise them.
Entries marked verify=True were added in good faith and should be checked by a
native speaker before clinical use.
"""
import re

from . import config

# (phrase, English meaning, language, verify)
CUSTOM_PHRASES = [
    # ---- Swahili (required phrases) ----
    ("nina homa", "I have a fever", "Swahili", False),
    ("kichwa inauma", "I have a headache", "Swahili", False),
    ("kichwa kinauma", "I have a headache", "Swahili", False),
    ("tumbo inauma", "I have abdominal pain", "Swahili", False),
    ("tumbo linauma", "I have abdominal pain", "Swahili", False),
    ("nina kikohozi", "I have a cough", "Swahili", False),
    ("mwili inauma", "I have body aches", "Swahili", False),
    ("mwili unauma", "I have body aches", "Swahili", False),
    # ---- More Swahili ----
    ("nimetapika", "I have vomited", "Swahili", False),
    ("natapika", "I am vomiting", "Swahili", False),
    ("kutapika", "vomiting", "Swahili", False),
    ("kuhara", "diarrhoea", "Swahili", False),
    ("naharisha", "I have diarrhoea", "Swahili", False),
    ("kizunguzungu", "dizziness", "Swahili", False),
    ("kifua kinauma", "chest pain", "Swahili", False),
    ("kifua inauma", "chest pain", "Swahili", False),
    ("siwezi kupumua vizuri", "I cannot breathe well (difficulty breathing)", "Swahili", False),
    ("nimechoka", "I am tired / fatigue", "Swahili", False),
    ("nasikia baridi", "I feel cold / chills", "Swahili", False),
    ("baridi", "chills / cold", "Swahili", False),
    ("mafua", "common cold / flu / runny nose", "Swahili", False),
    ("koo inauma", "sore throat", "Swahili", False),
    ("koo linauma", "sore throat", "Swahili", False),
    ("mgongo inauma", "back pain", "Swahili", False),
    ("mgongo unauma", "back pain", "Swahili", False),
    ("upele", "rash", "Swahili", False),
    ("kuwashwa", "itching", "Swahili", False),
    ("sina hamu ya kula", "I have no appetite", "Swahili", False),
    ("damu kwenye mkojo", "blood in urine", "Swahili", False),
    ("mkojo unauma", "pain when urinating", "Swahili", False),
    ("nina mimba", "I am pregnant", "Swahili", False),
    ("siku tatu", "three days", "Swahili", False),
    ("siku mbili", "two days", "Swahili", False),
    ("wiki moja", "one week", "Swahili", False),
    ("tangu jana", "since yesterday", "Swahili", False),
    ("dawa", "medicine", "Swahili", False),
    ("sindano", "injection", "Swahili", False),
    ("vidonge", "tablets", "Swahili", False),
    ("pole", "sorry (empathy)", "Swahili", False),
    # ---- Sheng (Nairobi slang mixed with Swahili/English) ----
    ("naskia kichwa inauma", "I feel a headache", "Sheng", False),
    ("naskia", "I feel", "Sheng", False),
    ("niko poa", "I am fine", "Sheng", False),
    ("niko na homa", "I have a fever", "Sheng", False),
    ("manze", "man / mate (filler)", "Sheng", False),
    ("si poa", "not well", "Sheng", True),
    # ---- Kikuyu (verify with native speakers) ----
    ("mũtwe", "head", "Kikuyu", True),
    ("mutwe", "head", "Kikuyu", True),
    ("nĩ ndĩ mũrũaru", "I am sick", "Kikuyu", True),
    ("ndi muruaru", "I am sick", "Kikuyu", True),
    ("nda", "stomach / belly", "Kikuyu", True),
    # ---- Luo / Dholuo (verify with native speakers) ----
    ("wich", "head", "Luo", True),
    ("wiya", "my head", "Luo", True),
    ("ich", "stomach / belly", "Luo", True),
    ("tuo", "sickness / illness", "Luo", True),
    ("lit", "pain / painful", "Luo", True),
    # ---- Luhya (many dialects - verify with native speakers) ----
    ("omurwe", "head", "Luhya", True),
    ("omutwe", "head", "Luhya", True),
    ("obulwale", "illness", "Luhya", True),
]

UNCLEAR_MARK = "[Unclear - Please Check]"
UNCLEAR_RE = re.compile(r"\[Unclear - Please Check[^\]]*\]")


def _load_user_dictionary():
    """Extra phrases the hospital adds in backend/data/custom_dictionary.txt."""
    path = config.DATA_DIR / "custom_dictionary.txt"
    extra = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                phrase, meaning = line.split("=", 1)
                extra.append((phrase.strip().lower(), meaning.strip(), "Custom", False))
    return extra


def all_phrases():
    return CUSTOM_PHRASES + _load_user_dictionary()


def whisper_hint() -> str:
    """Text given to Whisper as initial_prompt to bias spelling of local phrases."""
    swahili = [p for p, _m, lang, _v in all_phrases() if lang in ("Swahili", "Sheng", "Custom")]
    return ("Mazungumzo ya daktari na mgonjwa. Doctor-patient consultation in English, "
            "Swahili and Sheng. " + ", ".join(swahili[:40]) + ".")


def dictionary_for_prompt() -> str:
    """The dictionary as text, for the AI pipeline's cleanup step."""
    lines = []
    for phrase, meaning, lang, verify in all_phrases():
        flag = " (unverified)" if verify else ""
        lines.append(f'- "{phrase}" ({lang}{flag}) = {meaning}')
    return "\n".join(lines)


def find_known_phrases(text: str):
    """Return dictionary phrases found in text (longest first, no overlaps)."""
    found = []
    lower = (text or "").lower()
    taken = []
    for phrase, meaning, lang, verify in sorted(all_phrases(), key=lambda x: -len(x[0])):
        for m in re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", lower):
            span = (m.start(), m.end())
            if any(s < span[1] and span[0] < e for s, e in taken):
                continue
            taken.append(span)
            found.append({"phrase": phrase, "meaning": meaning, "language": lang,
                          "verify": verify, "start": span[0], "end": span[1]})
    return sorted(found, key=lambda f: f["start"])


def gloss_known_phrases(text: str) -> str:
    """Add English meaning after known local phrases: 'nina homa [I have a fever]'."""
    if not text:
        return text
    out, last = [], 0
    for f in find_known_phrases(text):
        if f["language"] == "Sheng" and f["phrase"] in ("manze",):
            continue
        out.append(text[last:f["end"]])
        out.append(f" [{f['meaning']}]")
        last = f["end"]
    out.append(text[last:])
    return "".join(out)


def mark_unclear_words(words, threshold=None) -> str:
    """
    Build text from Whisper words, replacing low-confidence words with an unclear marker.
    `words` is a list of (word_text, probability).
    Consecutive unclear words are merged into one marker.
    """
    threshold = config.UNCLEAR_WORD_THRESHOLD if threshold is None else threshold
    known = {p for p, *_ in all_phrases()}
    pieces, pending = [], []

    def flush():
        if pending:
            heard = " ".join(w.strip() for w in pending).strip()
            pieces.append(f' [Unclear - Please Check: "{heard}"]')
            pending.clear()

    for text, prob in words:
        clean = re.sub(r"[^\w']", "", text.lower())
        if prob is not None and prob < threshold and clean and clean not in known:
            pending.append(text)
        else:
            flush()
            pieces.append(text)
    flush()
    return "".join(pieces).strip()


def count_unclear(text: str) -> int:
    return len(UNCLEAR_RE.findall(text or ""))
