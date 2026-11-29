"""
The AfyaScribe 5-step AI pipeline.

    STEP 1  Transcript cleanup & speaker attribution      (never skipped)
    STEP 2  Clinical fact extraction (grounding)           (never skipped)
    STEP 3  Note structuring with the doctor's template
    STEP 4  Secondary outputs IN PARALLEL: billing codes, patient summary, referral letter
    STEP 5  Self-audit & anti-hallucination guardrail      (never skipped)

Each step uses the output of the step before it. If step 1, 2 or 5 fails, the
whole run fails - a draft is never shown without its audit.

Engine: Claude when ANTHROPIC_API_KEY is set, otherwise the offline rules engine.
"""
import logging
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import config, dialect, grounding, llm, offline_engine, prompts, triage
from .db import connect, dumps, loads, now_iso

log = logging.getLogger(__name__)

STEPS = [
    ("cleaning", "Cleaning transcript..."),
    ("extracting", "Extracting clinical facts..."),
    ("formatting", "Formatting note..."),
    ("secondary", "Generating codes, summary & letter..."),
    ("auditing", "Auditing against transcript..."),
]

# job_id -> {"step": index, "status": "running|done|failed", "message": str}
JOBS: dict = {}
_jobs_lock = threading.Lock()


# ------------------------------------------------------------------ JSON schemas (structured outputs)
def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_S = {"type": "string"}
_SL = {"type": "array", "items": _S}

FACTS_SCHEMA = _obj({
    "chief_complaint": _S,
    "patient_reported": _obj({
        "symptoms": {"type": "array", "items": _obj({
            "symptom": _S, "original_words": _S, "onset": _S, "duration": _S, "severity": _S, "notes": _S})},
        "history_of_present_illness": _S,
        "past_medical_history": _SL,
        "current_medications": _SL,
        "allergies": _SL,
        "social_history": _S,
        "family_history": _S,
    }),
    "clinician_observations": _obj({
        "vitals": _obj({k: _S for k in ("temperature", "blood_pressure", "pulse", "respiratory_rate",
                                         "spo2", "weight", "height", "other")}),
        "physical_exam": _SL,
        "test_results": _SL,
    }),
    "assessment_stated_by_clinician": _SL,
    "patient_concerns": _SL,
    "plan": _obj({
        "medications_prescribed": {"type": "array", "items": _obj({
            "name": _S, "dose": _S, "route": _S, "frequency": _S, "duration": _S})},
        "investigations": _SL,
        "referrals": _SL,
        "follow_up": _S,
        "advice": _SL,
        "other": _SL,
    }),
    "unclear_items": _SL,
})

NOTE_SCHEMA = _obj({"sections": {"type": "array", "items": _obj({"title": _S, "content": _S})}})

BILLING_SCHEMA = _obj({
    "icd10": {"type": "array", "items": _obj({"code": _S, "description": _S, "justification": _S,
                                               "transcript_evidence": _S})},
    "cpt": {"type": "array", "items": _obj({"code": _S, "description": _S, "justification": _S})},
})

AUDIT_SCHEMA = _obj({
    "lines": {"type": "array", "items": _obj({
        "id": _S,
        "status": {"type": "string", "enum": ["supported", "unsupported", "unclear"]},
        "category": _S, "reason": _S, "evidence": _S})},
    "summary": _S,
})


# ------------------------------------------------------------------ helpers
def _template_sections(tpl) -> list:
    return loads(tpl["sections_json"], []) if tpl else \
        [{"title": t, "guidance": ""} for t in ("Subjective", "Objective", "Assessment", "Plan")]


def _sections_text(sections: list) -> str:
    return "\n".join(f"{i + 1}. {s['title']}" + (f" - {s['guidance']}" if s.get("guidance") else "")
                     for i, s in enumerate(sections))


def note_to_text(sections: list) -> str:
    return "\n\n".join(f"{s['title'].upper()}\n{s['content']}" for s in sections or [])


def style_examples(conn, doctor_id: int, template_id, limit_notes: int = 3, limit_edits: int = 12) -> str:
    """ADAPTIVE REFINEMENT: the doctor's recent approved notes + their corrections of AI drafts."""
    notes = conn.execute(
        "SELECT final_note_json FROM encounters WHERE doctor_id = ? AND status = 'approved' "
        "AND final_note_json IS NOT NULL AND (template_id = ? OR ? IS NULL) ORDER BY approved_at DESC LIMIT ?",
        (doctor_id, template_id, template_id, limit_notes)).fetchall()
    edits = conn.execute(
        "SELECT section, before_text, after_text FROM note_edits WHERE doctor_id = ? ORDER BY id DESC LIMIT ?",
        (doctor_id, limit_edits)).fetchall()
    parts = []
    for i, n in enumerate(notes, 1):
        parts.append(f"--- Approved note example {i} (style only) ---\n" + note_to_text(loads(n[0], []))[:2500])
    if edits:
        parts.append("--- Corrections this clinician made to earlier AI drafts (learn the pattern) ---")
        for e in edits:
            parts.append(f"[{e['section']}] AI wrote: {(e['before_text'] or '')[:300]!r}\n"
                         f"    Clinician changed to: {(e['after_text'] or '')[:300]!r}")
    return "\n".join(parts)


def _set_job(job_id, **kw):
    with _jobs_lock:
        JOBS.setdefault(job_id, {}).update(kw)


# ------------------------------------------------------------------ the pipeline
def run_pipeline(encounter_id: int, job_id: str):
    """Runs in a background thread. Writes results to the encounter row."""
    conn = connect()
    try:
        enc = conn.execute("SELECT * FROM encounters WHERE id = ?", (encounter_id,)).fetchone()
        doctor = conn.execute("SELECT * FROM users WHERE id = ?", (enc["doctor_id"],)).fetchone()
        tpl = conn.execute("SELECT * FROM templates WHERE id = ?", (enc["template_id"],)).fetchone() \
            if enc["template_id"] else None
        sections = _template_sections(tpl)
        raw = enc["raw_transcript"] or ""
        note_lang = enc["note_language"] or "English"
        use_ai = llm.available()
        # made offline although a key is configured -> re-do with AI automatically when back online
        refresh_later = 1 if (not use_ai and not config.OFFLINE_MODE) else 0
        lang_ctx = prompts.LANGUAGE_CONTEXT.format(dictionary=dialect.dictionary_for_prompt())

        # ---------------- TRIAGE + RED FLAGS (local keyword scan of the raw transcript)
        tri = triage.assess(raw)
        conn.execute("UPDATE encounters SET triage_level = ?, triage_json = ? WHERE id = ?",
                     (tri["level"], dumps(tri), encounter_id))
        conn.commit()

        # ---------------- STEP 1: cleanup & speaker attribution
        _set_job(job_id, step=0, status="running", message=STEPS[0][1])
        if use_ai:
            clean = llm.complete(prompts.STEP1_CLEANUP.format(language_context=lang_ctx),
                                 f"RAW TRANSCRIPT:\n{raw}")
        else:
            clean = offline_engine.clean_transcript(raw)
        if not clean.strip():
            raise RuntimeError("Step 1 produced an empty transcript.")
        conn.execute("UPDATE encounters SET clean_transcript = ? WHERE id = ?", (clean, encounter_id))
        conn.commit()

        # ---------------- STEP 2: clinical fact extraction
        _set_job(job_id, step=1, message=STEPS[1][1])
        if use_ai:
            facts = llm.complete_json(prompts.STEP2_EXTRACT, f"TRANSCRIPT:\n{clean}", FACTS_SCHEMA)
        else:
            facts = offline_engine.extract_facts(clean)
        conn.execute("UPDATE encounters SET facts_json = ? WHERE id = ?", (dumps(facts), encounter_id))
        conn.commit()

        # ---------------- STEP 3: note structuring with template (+ adaptive refinement)
        _set_job(job_id, step=2, message=STEPS[2][1])
        if use_ai:
            examples = style_examples(conn, enc["doctor_id"], enc["template_id"])
            system = prompts.STEP3_NOTE.format(
                sections=_sections_text(sections),
                template_instructions=("Template instructions: " + tpl["instructions"]) if tpl and tpl["instructions"] else "",
                note_language=note_lang,
                style_block=prompts.STYLE_BLOCK.format(examples=examples) if examples else "",
            )
            note = llm.complete_json(system, "EXTRACTED CLINICAL FACTS (JSON):\n" + dumps(facts), NOTE_SCHEMA)["sections"]
        else:
            note = offline_engine.build_note(facts, sections)

        # ---------------- STEP 4: secondary outputs, in parallel, on the same verified facts
        _set_job(job_id, step=3, message=STEPS[3][1])
        note_text = note_to_text(note)
        patient_lang = "Kiswahili" if note_lang.lower().startswith(("kiswahili", "swahili")) else "English"
        if use_ai:
            ctx = f"CLINICAL NOTE:\n{note_text}\n\nVERIFIED FACTS (JSON):\n{dumps(facts)}\n\nTRANSCRIPT:\n{clean}"
            with ThreadPoolExecutor(max_workers=3) as pool:
                f_bill = pool.submit(llm.complete_json, prompts.STEP4_BILLING, ctx, BILLING_SCHEMA)
                f_sum = pool.submit(llm.complete, prompts.STEP4_PATIENT_SUMMARY.format(language=patient_lang), ctx)
                f_ref = pool.submit(llm.complete, prompts.STEP4_REFERRAL.format(
                    doctor_name=doctor["full_name"], app_name=config.APP_NAME, language=note_lang), ctx)
                billing, summary, referral = f_bill.result(), f_sum.result(), f_ref.result()
        else:
            billing = offline_engine.billing(note)
            summary = offline_engine.patient_summary(note, patient_lang)
            referral = offline_engine.referral_letter(note, doctor["full_name"], config.APP_NAME)

        # ---------------- STEP 5: self-audit & anti-hallucination
        _set_job(job_id, step=4, message=STEPS[4][1])
        note_lines = grounding.split_note_lines(note)
        ai_results = {}
        summary_text = ""
        if use_ai:
            numbered = "\n".join(f"{l['id']} [{l['section']}] {l['text']}" for l in note_lines)
            audit = llm.complete_json(prompts.STEP5_AUDIT,
                                      f"ORIGINAL TRANSCRIPT:\n{raw}\n\nCLEANED TRANSCRIPT:\n{clean}\n\n"
                                      f"NOTE LINES TO CHECK:\n{numbered}", AUDIT_SCHEMA)
            ai_results = {l["id"]: l for l in audit["lines"]}
            summary_text = audit.get("summary", "")
        audit_result = grounding.merge_audit(note_lines, ai_results, raw + "\n" + clean)
        audit_result["summary"] = summary_text or (
            f"{audit_result['counts']['unsupported']} line(s) not supported by the transcript, "
            f"{audit_result['counts']['unclear']} unclear.")
        audit_result["engine"] = "claude" if use_ai else "offline"

        rx = "\n".join(
            " ".join(x for x in [m["name"], m["dose"], m["route"], m["frequency"],
                                  ("x " + m["duration"]) if m["duration"] else ""] if x)
            for m in facts.get("plan", {}).get("medications_prescribed", []))
        icd = ", ".join(c["code"] for c in billing.get("icd10", []))

        conn.execute(
            "UPDATE encounters SET draft_note_json = ?, final_note_json = ?, billing_json = ?, patient_summary = ?, "
            "referral_letter = ?, audit_json = ?, prescription_text = ?, icd_codes = ?, status = 'draft', "
            "pipeline_engine = ?, generated_at = ?, error = NULL, ai_refresh_pending = ? WHERE id = ?",
            (dumps(note), dumps(note), dumps(billing), summary, referral, dumps(audit_result), rx, icd,
             "claude" if use_ai else "offline", now_iso(), refresh_later, encounter_id))
        conn.commit()
        _set_job(job_id, step=5, status="done", message="Draft ready - please review.")
    except Exception as e:  # noqa: BLE001 - report any failure to the UI
        log.error("Pipeline failed for encounter %s: %s\n%s", encounter_id, e, traceback.format_exc())
        msg = str(e) if isinstance(e, (llm.LLMError, RuntimeError)) else f"Unexpected error: {e}"
        conn.execute("UPDATE encounters SET status = 'failed', error = ? WHERE id = ?", (msg, encounter_id))
        conn.commit()
        _set_job(job_id, status="failed", message=msg)
    finally:
        conn.close()


def start_pipeline(encounter_id: int) -> str:
    job_id = f"enc{encounter_id}-{now_iso()}"
    _set_job(job_id, step=0, status="running", message="Starting...", encounter_id=encounter_id)
    threading.Thread(target=run_pipeline, args=(encounter_id, job_id), daemon=True).start()
    return job_id


# ------------------------------------------------------------------ live agent (realtime draft)
def live_draft(transcript: str, sections: list, note_language: str = "English") -> dict:
    """Quick draft while the consultation is still going. Not audited - the full pipeline runs at the end.
    Always includes a live TRIAGE result so red flags show immediately."""
    tri = triage.assess(transcript)
    if not transcript.strip():
        return {"sections": [{"title": s["title"], "content": "(waiting...)"} for s in sections], "engine": "none", "triage": tri}
    if llm.available():
        system = prompts.LIVE_DRAFT.format(sections=_sections_text(sections), note_language=note_language)
        data = llm.complete_json(system, f"PARTIAL TRANSCRIPT SO FAR:\n{transcript}", NOTE_SCHEMA,
                                 effort=config.LIVE_DRAFT_EFFORT, max_tokens=4000)
        return {"sections": data["sections"], "engine": "claude", "triage": tri}
    clean = offline_engine.clean_transcript(transcript)
    facts = offline_engine.extract_facts(clean)
    return {"sections": offline_engine.build_note(facts, sections), "engine": "offline", "triage": tri}
