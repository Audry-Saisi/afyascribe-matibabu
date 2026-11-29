"""
AfyaScribe REST API (all routes under /api).

Access rules:
  * Encounters (visits), templates, tasks, knowledge docs, MCP servers are PER USER:
    a doctor only ever sees their own. Admins can see everything.
  * The patient registry (names / IDs) is shared so any clinician can find a patient
    to start a visit, but each clinician only sees the encounters THEY created.
  * Prescriptions reach the Pharmacy Queue ONLY after the doctor approves the note.
"""
import io
import logging
import re
from datetime import date, timedelta

from flask import Blueprint, jsonify, request

from collections import Counter
from datetime import datetime, timezone

from flask import Response

from . import (assistant, config, connectivity, dialect, documents, drugs, extras, grounding, knowledge, llm,
               mcp_client, offline_engine, pipeline, prompts, reminders, transcription, triage)
from .auth import CLINICAL_ROLES, login_required
from .db import dumps, get_db, loads, now_iso, row_to_dict, rows_to_list

log = logging.getLogger(__name__)
bp = Blueprint("api", __name__, url_prefix="/api")

MAX_UPLOAD_MB = 50


def err(msg, code=400):
    return jsonify(error=msg), code


def body():
    return request.get_json(silent=True) or {}


def is_admin():
    return request.user["role"] == "admin"


def own_encounter(enc_id):
    """Fetch an encounter the current user is allowed to see, or None."""
    enc = get_db().execute("SELECT * FROM encounters WHERE id = ?", (enc_id,)).fetchone()
    if enc is None or (enc["doctor_id"] != request.user["id"] and not is_admin()):
        return None
    return enc


def encounter_json(enc) -> dict:
    db = get_db()
    e = row_to_dict(enc)
    for k in ("facts_json", "draft_note_json", "final_note_json", "billing_json", "audit_json", "triage_json"):
        e[k.replace("_json", "")] = loads(e.pop(k), None)
    e["patient"] = row_to_dict(db.execute("SELECT * FROM patients WHERE id = ?", (enc["patient_id"],)).fetchone())
    e["drug_check"] = drug_check_for(e)
    doc = db.execute("SELECT full_name FROM users WHERE id = ?", (enc["doctor_id"],)).fetchone()
    e["doctor_name"] = doc["full_name"] if doc else ""
    tpl = db.execute("SELECT id, name, sections_json FROM templates WHERE id = ?", (enc["template_id"],)).fetchone() \
        if enc["template_id"] else None
    e["template"] = {"id": tpl["id"], "name": tpl["name"], "sections": loads(tpl["sections_json"], [])} if tpl else None
    rx = db.execute("SELECT * FROM prescriptions WHERE encounter_id = ? ORDER BY id DESC LIMIT 1", (enc["id"],)).fetchone()
    e["prescription"] = row_to_dict(rx)
    return e


def _plan_and_rx(e: dict) -> str:
    sections = e.get("final_note") or e.get("draft_note") or []
    plan = [s.get("content", "") for s in sections if offline_engine._section_kind(s.get("title", "")) == "plan"]
    return (e.get("prescription_text") or "") + "\n" + "\n".join(plan)


def drug_check_for(e: dict) -> dict:
    allergies = (e.get("patient") or {}).get("allergies") or ""
    return drugs.check(_plan_and_rx(e), allergies)


# =====================================================================  META / DASHBOARD
@bp.get("/meta")
def meta():
    return jsonify(
        version=config.APP_VERSION,
        app_name=config.APP_NAME,
        tagline=config.APP_TAGLINE,
        clinic_name=config.CLINIC_NAME,
        engine="offline" if config.OFFLINE_MODE else "claude",
        model=None if config.OFFLINE_MODE else config.ANTHROPIC_MODEL,
        whisper=transcription.status(),
        reminder_minutes=config.REMINDER_MINUTES,
        languages=["Mixed (English/Swahili/Sheng)", "English", "Kiswahili", "Sheng", "Kikuyu", "Luo (Dholuo)", "Luhya"],
        note_languages=["English", "Kiswahili"],
    )


@bp.get("/connectivity")
def connectivity_status():
    """Online/Offline indicator. Works without login so the phone can tell 'server reachable'."""
    return jsonify(connectivity.status())


def _local_date(iso: str):
    try:
        return datetime.fromisoformat(iso).astimezone().date()
    except (TypeError, ValueError):
        return None


@bp.get("/dashboard")
@login_required()
def dashboard():
    """Analytics for the current clinician (admin: everyone)."""
    db, uid = get_db(), request.user["id"]
    scope = "" if is_admin() else " AND e.doctor_id = ?"
    args = () if is_admin() else (uid,)
    today = date.today()
    week_start = today - timedelta(days=6)

    rows = db.execute(
        "SELECT e.id, e.status, e.created_at, e.started_at, e.approved_at, e.triage_level, e.icd_codes "
        f"FROM encounters e WHERE e.created_at >= ?{scope}",
        ((datetime.now(timezone.utc) - timedelta(days=31)).isoformat(),) + args).fetchall()
    week = [r for r in rows if (_local_date(r["created_at"]) or today) >= week_start]
    todays = [r for r in week if _local_date(r["created_at"]) == today]

    def triage_counts(items):
        c = Counter((r["triage_level"] or "GREEN") for r in items)
        return {"RED": c.get("RED", 0), "YELLOW": c.get("YELLOW", 0), "GREEN": c.get("GREEN", 0)}

    per_day = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        per_day.append({"date": d.isoformat(), "label": d.strftime("%a"), "count": sum(1 for r in week if _local_date(r["created_at"]) == d)})

    dx = Counter()
    for r in rows:
        if r["status"] == "approved" and r["icd_codes"]:
            for code in {c.strip() for c in r["icd_codes"].split(",") if c.strip()}:
                dx[code] += 1
    top_dx = [{"code": c, "name": extras.ICD_NAMES.get(c, c), "count": n} for c, n in dx.most_common(5)]

    durations = []
    for r in rows:
        if r["status"] == "approved" and r["approved_at"]:
            try:
                start = datetime.fromisoformat(r["started_at"] or r["created_at"])
                mins = (datetime.fromisoformat(r["approved_at"]) - start).total_seconds() / 60
                if 0 < mins < 240:
                    durations.append(mins)
            except (TypeError, ValueError):
                pass

    s_scope = "" if is_admin() else " AND doctor_id = ?"
    stats = {
        "today": len(todays),
        "week": len(week),
        "unconfirmed": db.execute(f"SELECT COUNT(*) FROM encounters WHERE status IN ('draft','needs_fix'){s_scope}", args).fetchone()[0],
        "urgent_today": triage_counts(todays)["RED"],
        "urgent_week": triage_counts(week)["RED"],
        "triage_today": triage_counts(todays),
        "triage_week": triage_counts(week),
        "avg_visit_minutes": round(sum(durations) / len(durations), 1) if durations else None,
        "approved_total": db.execute(f"SELECT COUNT(*) FROM encounters WHERE status = 'approved'{s_scope}", args).fetchone()[0],
        "open_tasks": db.execute("SELECT COUNT(*) FROM tasks WHERE user_id = ? AND done = 0", (uid,)).fetchone()[0],
        "pharmacy_pending": db.execute("SELECT COUNT(*) FROM prescriptions WHERE status = 'pending'").fetchone()[0],
        "patients": db.execute("SELECT COUNT(*) FROM patients").fetchone()[0],
    }
    recent = db.execute(
        "SELECT e.id, e.status, e.created_at, e.icd_codes, e.triage_level, p.full_name AS patient_name, p.patient_code, p.id AS patient_id "
        f"FROM encounters e JOIN patients p ON p.id = e.patient_id WHERE 1=1{scope} "
        "ORDER BY e.created_at DESC LIMIT 8", args).fetchall()
    return jsonify(stats=stats, per_day=per_day, top_diagnoses=top_dx, recent=rows_to_list(recent))


@bp.get("/unconfirmed-count")
@login_required()
def unconfirmed_count():
    n = get_db().execute("SELECT COUNT(*) FROM encounters WHERE status IN ('draft','needs_fix') AND doctor_id = ?",
                         (request.user["id"],)).fetchone()[0]
    return jsonify(count=n)


# =====================================================================  PATIENTS
@bp.get("/patients")
@login_required(*CLINICAL_ROLES)
def search_patients():
    q = (request.args.get("q") or "").strip()
    db = get_db()
    if q:
        like = f"%{q}%"
        rows = db.execute("SELECT * FROM patients WHERE patient_code LIKE ? OR full_name LIKE ? OR phone LIKE ? "
                          "OR national_id LIKE ? ORDER BY full_name LIMIT 25", (like, like, like, like)).fetchall()
    else:
        rows = db.execute("SELECT * FROM patients ORDER BY id DESC LIMIT 25").fetchall()
    return jsonify(patients=rows_to_list(rows))


@bp.post("/patients")
@login_required(*CLINICAL_ROLES)
def create_patient():
    d = body()
    if not (d.get("full_name") or "").strip():
        return err("Patient name is required.")
    db = get_db()
    cur = db.execute(
        "INSERT INTO patients (patient_code, full_name, national_id, dob, sex, phone, county, allergies, created_by, created_at, qr_token) "
        "VALUES ('TEMP', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (d["full_name"].strip(), d.get("national_id"), d.get("dob"), d.get("sex"), d.get("phone"), d.get("county"),
         d.get("allergies"), request.user["id"], now_iso(), extras.new_qr_token()))
    pid = cur.lastrowid
    db.execute("UPDATE patients SET patient_code = ? WHERE id = ?", (f"AFY-{pid:06d}", pid))
    db.commit()
    return jsonify(patient=row_to_dict(db.execute("SELECT * FROM patients WHERE id = ?", (pid,)).fetchone()))


@bp.get("/patients/<int:pid>")
@login_required(*CLINICAL_ROLES)
def get_patient(pid):
    db = get_db()
    p = db.execute("SELECT * FROM patients WHERE id = ?", (pid,)).fetchone()
    if p is None:
        return err("Patient not found.", 404)
    scope, args = ("", (pid,)) if is_admin() else (" AND doctor_id = ?", (pid, request.user["id"]))
    encs = db.execute(f"SELECT id, status, created_at, approved_at, icd_codes, triage_level, prescription_text "
                      f"FROM encounters WHERE patient_id = ?{scope} ORDER BY created_at DESC", args).fetchall()
    patient = row_to_dict(p)
    patient["qr_payload"] = extras.qr_payload(p) if p["qr_token"] else None
    return jsonify(patient=patient, encounters=rows_to_list(encs))


@bp.get("/patients/<int:pid>/qr.svg")
@login_required(*CLINICAL_ROLES)
def patient_qr(pid):
    p = get_db().execute("SELECT * FROM patients WHERE id = ?", (pid,)).fetchone()
    if p is None or not p["qr_token"]:
        return err("Patient not found.", 404)
    return Response(extras.qr_svg(extras.qr_payload(p)), mimetype="image/svg+xml",
                    headers={"Cache-Control": "private, max-age=86400"})


@bp.get("/patients/lookup")
@login_required(*CLINICAL_ROLES)
def patient_lookup():
    """Resolve a scanned QR code (or a typed Patient ID) to a patient."""
    code, token = extras.parse_qr(request.args.get("code", ""))
    db = get_db()
    if token:
        p = db.execute("SELECT * FROM patients WHERE qr_token = ? AND patient_code = ?", (token, code)).fetchone()
        if p is None:
            return err("This QR code does not match any patient in this hospital's records.", 404)
    else:
        p = db.execute("SELECT * FROM patients WHERE patient_code = ? OR national_id = ?", (code, code)).fetchone()
        if p is None:
            return err("No patient with that Patient ID / national ID.", 404)
    return jsonify(patient=row_to_dict(p))


# =====================================================================  TRANSCRIPTION / LIVE AGENT
@bp.post("/transcribe")
@login_required(*CLINICAL_ROLES)
def transcribe():
    f = request.files.get("audio")
    if f is None:
        return err("No audio file received.")
    data = f.read()
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        return err(f"Audio file is larger than {MAX_UPLOAD_MB} MB.")
    if len(data) < 1000:
        return jsonify(text="", language=None, unclear_count=0, segments=[])
    suffix = "." + (f.filename.rsplit(".", 1)[-1] if f.filename and "." in f.filename else "webm")
    lang = request.form.get("language") or None
    # Kiswahili / Sheng visits -> Swahili; English -> English; Mixed / Kikuyu / Luo / Luhya -> choose sw or en per clip
    lang = {"Kiswahili": "sw", "Sheng": "sw", "English": "en", "sw": "sw", "en": "en"}.get(lang, None)
    try:
        result = transcription.transcribe_bytes(data, suffix=suffix, live=request.form.get("live") == "1", language=lang)
    except transcription.TranscriptionUnavailable as e:
        return err(str(e), 503)
    except Exception as e:  # noqa: BLE001
        log.exception("Transcription failed")
        return err(f"Could not transcribe this audio: {e}", 500)
    return jsonify(result)


@bp.post("/live-draft")
@login_required(*CLINICAL_ROLES)
def live_draft():
    d = body()
    db = get_db()
    tpl = db.execute("SELECT * FROM templates WHERE id = ?", (d.get("template_id"),)).fetchone() if d.get("template_id") else None
    sections = loads(tpl["sections_json"], []) if tpl else [{"title": t} for t in ("Subjective", "Objective", "Assessment", "Plan")]
    try:
        return jsonify(pipeline.live_draft(d.get("transcript", ""), sections, d.get("note_language", "English")))
    except llm.LLMError as e:
        return err(str(e), 502)


# =====================================================================  ENCOUNTERS (VISITS)
@bp.post("/encounters")
@login_required(*CLINICAL_ROLES)
def create_encounter():
    d = body()
    db = get_db()
    if not d.get("patient_id") or not db.execute("SELECT 1 FROM patients WHERE id = ?", (d["patient_id"],)).fetchone():
        return err("Choose a patient first.")
    tpl_id = d.get("template_id") or request.user["default_template_id"]
    if not tpl_id:
        row = db.execute("SELECT id FROM templates WHERE user_id IS NULL ORDER BY id LIMIT 1").fetchone()
        tpl_id = row["id"] if row else None
    started = d.get("started_at")
    try:
        started = datetime.fromisoformat(started.replace("Z", "+00:00")).astimezone(timezone.utc).replace(microsecond=0).isoformat() if started else None
    except (AttributeError, ValueError):
        started = None
    cur = db.execute(
        "INSERT INTO encounters (patient_id, doctor_id, template_id, status, language, note_language, raw_transcript, created_at, started_at) "
        "VALUES (?, ?, ?, 'recording', ?, ?, ?, ?, ?)",
        (d["patient_id"], request.user["id"], tpl_id, d.get("language") or "Mixed (English/Swahili/Sheng)",
         d.get("note_language") or request.user["note_language"] or "English", d.get("raw_transcript", ""), now_iso(),
         started or now_iso()))
    db.commit()
    return jsonify(encounter=encounter_json(db.execute("SELECT * FROM encounters WHERE id = ?", (cur.lastrowid,)).fetchone()))


@bp.get("/encounters")
@login_required(*CLINICAL_ROLES)
def list_encounters():
    """History page: search MY past files by Patient ID / name, date range, status."""
    db = get_db()
    where, args = [], []
    if not is_admin():
        where.append("e.doctor_id = ?")
        args.append(request.user["id"])
    q = (request.args.get("q") or "").strip()
    if q:
        where.append("(p.patient_code LIKE ? OR p.full_name LIKE ? OR p.national_id LIKE ?)")
        args += [f"%{q}%"] * 3
    if request.args.get("date_from"):
        where.append("substr(e.created_at, 1, 10) >= ?")
        args.append(request.args["date_from"])
    if request.args.get("date_to"):
        where.append("substr(e.created_at, 1, 10) <= ?")
        args.append(request.args["date_to"])
    if request.args.get("status"):
        if request.args["status"] == "unconfirmed":
            where.append("e.status IN ('draft','needs_fix')")
        else:
            where.append("e.status = ?")
            args.append(request.args["status"])
    if request.args.get("triage") in ("RED", "YELLOW", "GREEN"):
        where.append("COALESCE(e.triage_level, 'GREEN') = ?")
        args.append(request.args["triage"])
    sql = ("SELECT e.id, e.status, e.created_at, e.approved_at, e.icd_codes, e.prescription_text, e.triage_level, "
           "p.id AS patient_id, p.full_name AS patient_name, p.patient_code, u.full_name AS doctor_name "
           "FROM encounters e JOIN patients p ON p.id = e.patient_id JOIN users u ON u.id = e.doctor_id")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY e.created_at DESC LIMIT 200"
    return jsonify(encounters=rows_to_list(db.execute(sql, args).fetchall()))


@bp.get("/encounters/<int:enc_id>")
@login_required(*CLINICAL_ROLES)
def get_encounter(enc_id):
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found (you can only open your own visits).", 404)
    return jsonify(encounter=encounter_json(enc))


@bp.post("/encounters/<int:enc_id>/generate")
@login_required(*CLINICAL_ROLES)
def generate(enc_id):
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found.", 404)
    if enc["status"] == "approved":
        return err("This note is already approved.")
    if enc["status"] == "processing":
        return err("The draft is already being generated.")
    d = body()
    transcript = d.get("raw_transcript", enc["raw_transcript"] or "")
    if len(transcript.strip()) < 15:
        return err("The transcript is empty or too short. Record, upload audio, or paste the conversation first.")
    db = get_db()
    tri = triage.assess(transcript)
    db.execute("UPDATE encounters SET raw_transcript = ?, status = 'processing', error = NULL, template_id = COALESCE(?, template_id), "
               "note_language = COALESCE(?, note_language), triage_level = ?, triage_json = ? WHERE id = ?",
               (transcript, d.get("template_id"), d.get("note_language"), tri["level"], dumps(tri), enc_id))
    db.commit()
    return jsonify(job_id=pipeline.start_pipeline(enc_id), steps=[s[1] for s in pipeline.STEPS])


@bp.get("/jobs/<path:job_id>")
@login_required()
def job_status(job_id):
    job = pipeline.JOBS.get(job_id)
    if job is None:
        return err("Unknown job.", 404)
    return jsonify(job=job, steps=[s[1] for s in pipeline.STEPS])


def _clean_sections(sections):
    out = []
    for s in sections or []:
        title = str(s.get("title", "")).strip()
        if title:
            out.append({"title": title, "content": str(s.get("content", "")).strip()})
    return out


@bp.put("/encounters/<int:enc_id>/note")
@login_required(*CLINICAL_ROLES)
def save_note(enc_id):
    """Save the doctor's edits (still a draft) and re-check grounding for every line."""
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found.", 404)
    if enc["status"] == "approved":
        return err("Approved notes cannot be edited.")
    d = body()
    sections = _clean_sections(d.get("sections"))
    if not sections:
        return err("The note is empty.")
    transcript = (enc["raw_transcript"] or "") + "\n" + (enc["clean_transcript"] or "")
    audit = grounding.recheck(sections, transcript, loads(enc["audit_json"], {}))
    audit["summary"] = (f"Re-checked after edits: {audit['counts']['unsupported']} unsupported, "
                        f"{audit['counts']['unclear']} unclear.")
    audit["engine"] = (loads(enc["audit_json"], {}) or {}).get("engine", "")
    db = get_db()
    db.execute("UPDATE encounters SET final_note_json = ?, audit_json = ?, prescription_text = COALESCE(?, prescription_text), "
               "patient_summary = COALESCE(?, patient_summary), icd_codes = COALESCE(?, icd_codes) WHERE id = ?",
               (dumps(sections), dumps(audit), d.get("prescription_text"), d.get("patient_summary"), d.get("icd_codes"), enc_id))
    db.commit()
    return jsonify(audit=audit)


@bp.post("/encounters/<int:enc_id>/reject")
@login_required(*CLINICAL_ROLES)
def reject(enc_id):
    """Doctor pressed FALSE: the draft is not correct -> must be edited and fixed before approval."""
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found.", 404)
    if enc["status"] not in ("draft", "needs_fix"):
        return err("Only drafts can be marked for fixing.")
    db = get_db()
    db.execute("UPDATE encounters SET status = 'needs_fix' WHERE id = ?", (enc_id,))
    db.commit()
    return jsonify(ok=True, status="needs_fix")


def _plan_text(sections):
    plan = [s["content"] for s in sections if offline_engine._section_kind(s["title"]) == "plan"
            or "disposition" in s["title"].lower()]
    return "\n".join(plan) if plan else (sections[-1]["content"] if sections else "")


TASKS_SCHEMA = {
    "type": "object",
    "properties": {"tasks": {"type": "array", "items": {
        "type": "object",
        "properties": {"title": {"type": "string"},
                       "category": {"type": "string", "enum": ["follow_up", "lab", "referral", "medication", "imaging", "general"]},
                       "due_in_days": {"anyOf": [{"type": "integer"}, {"type": "null"}]}},
        "required": ["title", "category", "due_in_days"], "additionalProperties": False}}},
    "required": ["tasks"], "additionalProperties": False,
}


def _tasks_from_plan(plan_text):
    if llm.available():
        try:
            return llm.complete_json(prompts.TASKS_FROM_PLAN, f"PLAN:\n{plan_text}", TASKS_SCHEMA, effort="low")["tasks"]
        except llm.LLMError as e:
            log.warning("AI task parsing failed, using offline rules: %s", e)
    return offline_engine.tasks_from_plan(plan_text)


@bp.post("/encounters/<int:enc_id>/approve")
@login_required(*CLINICAL_ROLES)
def approve(enc_id):
    """
    Doctor pressed TRUE (Approve). Only now:
      a) the prescription goes to the Pharmacy Queue,
      b) the note is saved to the patient record,
      c) tasks are created from the Plan,
      d) the patient letter can be generated.
    """
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found.", 404)
    if enc["doctor_id"] != request.user["id"]:
        return err("Only the clinician who saw the patient can approve this note.", 403)
    if enc["status"] == "approved":
        return err("Already approved.")
    if enc["status"] not in ("draft", "needs_fix"):
        return err("Generate the draft note first.")
    d = body()
    sections = _clean_sections(d.get("sections")) or loads(enc["final_note_json"], [])
    transcript = (enc["raw_transcript"] or "") + "\n" + (enc["clean_transcript"] or "")
    audit = grounding.recheck(sections, transcript, loads(enc["audit_json"], {}))
    flagged = audit["counts"]["unsupported"] + audit["counts"]["unclear"]
    if flagged and not d.get("acknowledged_flags"):
        return err(f"{flagged} line(s) are still flagged RED/YELLOW. Fix them, or tick "
                   "'I have reviewed every flagged line' to approve anyway.", 409)
    db = get_db()
    # ---- Drug interaction / allergy safety check on the FINAL prescription + plan
    patient = db.execute("SELECT allergies FROM patients WHERE id = ?", (enc["patient_id"],)).fetchone()
    rx_for_check = d.get("prescription_text") if d.get("prescription_text") is not None else enc["prescription_text"] or ""
    plan_txt = "\n".join(s["content"] for s in sections if offline_engine._section_kind(s["title"]) == "plan")
    dcheck = drugs.check(rx_for_check + "\n" + plan_txt, patient["allergies"] if patient else "")
    if dcheck["status"] == "red" and not d.get("acknowledged_drug_warnings"):
        msgs = [x["message"] for x in dcheck["interactions"] + dcheck["allergy_alerts"] if x["severity"] == "dangerous"]
        return err("Dangerous medicine warning: " + " | ".join(msgs) + ". Change the prescription, or tick "
                   "'I have reviewed the medicine warnings' to approve anyway.", 409)
    # ---- Adaptive refinement: remember what the doctor changed in the AI draft
    draft = {s["title"]: s["content"] for s in loads(enc["draft_note_json"], [])}
    for s in sections:
        before = draft.get(s["title"], "")
        if before.strip() != s["content"].strip():
            db.execute("INSERT INTO note_edits (encounter_id, doctor_id, section, before_text, after_text, created_at) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (enc_id, request.user["id"], s["title"], before, s["content"], now_iso()))
    rx_text = (d.get("prescription_text") if d.get("prescription_text") is not None else enc["prescription_text"] or "").strip()
    icd = d.get("icd_codes") if d.get("icd_codes") is not None else enc["icd_codes"]
    summary = d.get("patient_summary") if d.get("patient_summary") is not None else enc["patient_summary"]
    audit["summary"] = "Approved by clinician" + (f" with {flagged} flagged line(s) acknowledged." if flagged else ".")
    db.execute("UPDATE encounters SET status = 'approved', final_note_json = ?, audit_json = ?, prescription_text = ?, "
               "icd_codes = ?, patient_summary = ?, approved_at = ? WHERE id = ?",
               (dumps(sections), dumps(audit), rx_text, icd, summary, now_iso(), enc_id))
    # ---- a) Pharmacy
    rx_id = None
    if rx_text:
        rx_id = db.execute("INSERT INTO prescriptions (encounter_id, patient_id, doctor_id, items_text, status, created_at) "
                           "VALUES (?, ?, ?, ?, 'pending', ?)",
                           (enc_id, enc["patient_id"], request.user["id"], rx_text, now_iso())).lastrowid
    db.commit()
    # ---- c) Tasks from plan
    created = []
    for t in _tasks_from_plan(_plan_text(sections)):
        due = (date.today() + timedelta(days=t["due_in_days"])).isoformat() if t.get("due_in_days") is not None else None
        db.execute("INSERT INTO tasks (user_id, encounter_id, patient_id, title, category, due_date, created_at) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (request.user["id"], enc_id, enc["patient_id"], t["title"], t.get("category", "general"), due, now_iso()))
        created.append(t["title"])
    db.commit()
    return jsonify(ok=True, prescription_id=rx_id, tasks_created=created,
                   encounter=encounter_json(db.execute("SELECT * FROM encounters WHERE id = ?", (enc_id,)).fetchone()))


@bp.post("/encounters/<int:enc_id>/letter")
@login_required(*CLINICAL_ROLES)
def patient_letter(enc_id):
    """One-click patient letter from the APPROVED note."""
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found.", 404)
    if enc["status"] != "approved":
        return err("Approve the note first - letters are only made from confirmed notes.")
    db = get_db()
    patient = db.execute("SELECT * FROM patients WHERE id = ?", (enc["patient_id"],)).fetchone()
    doctor = db.execute("SELECT * FROM users WHERE id = ?", (enc["doctor_id"],)).fetchone()
    language = body().get("language") or enc["note_language"] or "English"
    note_text = pipeline.note_to_text(loads(enc["final_note_json"], []))
    if llm.available():
        try:
            letter = llm.complete(prompts.PATIENT_LETTER.format(language=language, doctor_name=doctor["full_name"],
                                                                app_name=config.APP_NAME),
                                  f"Patient name: {patient['full_name']}\nVisit date: {enc['created_at'][:10]}\n"
                                  f"Prescription: {enc['prescription_text']}\n\nAPPROVED NOTE:\n{note_text}")
        except llm.LLMError as e:
            return err(str(e), 502)
    else:
        greeting = "Mpendwa" if language.lower().startswith(("kiswahili", "swahili")) else "Dear"
        letter = (f"{greeting} {patient['full_name']},\n\n{enc['patient_summary'] or ''}\n\n"
                  f"Medicines:\n{enc['prescription_text'] or 'None'}\n\n{doctor['full_name']}\n{config.APP_NAME}")
    db.execute("UPDATE encounters SET patient_letter = ? WHERE id = ?", (letter, enc_id))
    db.commit()
    return jsonify(letter=letter)


@bp.get("/encounters/<int:enc_id>/patient-view")
@login_required(*CLINICAL_ROLES)
def patient_view(enc_id):
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found.", 404)
    if enc["status"] != "approved":
        return err("The patient copy is available after the doctor approves the note.")
    e = encounter_json(enc)
    return jsonify(patient_name=e["patient"]["full_name"], patient_code=e["patient"]["patient_code"],
                   date=enc["approved_at"], doctor_name=e["doctor_name"], summary=enc["patient_summary"],
                   medicines=enc["prescription_text"], letter=enc["patient_letter"], app_name=config.APP_NAME)


# =====================================================================  TEMPLATES
def _tpl_json(r):
    t = row_to_dict(r)
    t["sections"] = loads(t.pop("sections_json"), [])
    t["builtin"] = t["user_id"] is None
    return t


@bp.get("/templates")
@login_required(*CLINICAL_ROLES)
def list_templates():
    rows = get_db().execute("SELECT * FROM templates WHERE user_id IS NULL OR user_id = ? ORDER BY user_id IS NOT NULL, id",
                            (request.user["id"],)).fetchall()
    return jsonify(templates=[_tpl_json(r) for r in rows], default_template_id=request.user["default_template_id"])


def _validate_template(d):
    sections = [{"title": str(s.get("title", "")).strip(), "guidance": str(s.get("guidance", "")).strip()}
                for s in d.get("sections") or [] if str(s.get("title", "")).strip()]
    if not (d.get("name") or "").strip():
        return None, "Template name is required."
    if not sections:
        return None, "Add at least one section."
    return sections, None


@bp.post("/templates")
@login_required(*CLINICAL_ROLES)
def create_template():
    d = body()
    sections, problem = _validate_template(d)
    if problem:
        return err(problem)
    db = get_db()
    cur = db.execute("INSERT INTO templates (user_id, name, description, sections_json, instructions, source_example, created_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (request.user["id"], d["name"].strip(), d.get("description", ""), dumps(sections),
                      d.get("instructions", ""), d.get("source_example"), now_iso()))
    db.commit()
    return jsonify(template=_tpl_json(db.execute("SELECT * FROM templates WHERE id = ?", (cur.lastrowid,)).fetchone()))


@bp.put("/templates/<int:tid>")
@login_required(*CLINICAL_ROLES)
def update_template(tid):
    db = get_db()
    t = db.execute("SELECT * FROM templates WHERE id = ? AND user_id = ?", (tid, request.user["id"])).fetchone()
    if t is None:
        return err("You can only edit your own templates (copy a built-in one first).", 404)
    d = body()
    sections, problem = _validate_template(d)
    if problem:
        return err(problem)
    db.execute("UPDATE templates SET name = ?, description = ?, sections_json = ?, instructions = ? WHERE id = ?",
               (d["name"].strip(), d.get("description", ""), dumps(sections), d.get("instructions", ""), tid))
    db.commit()
    return jsonify(template=_tpl_json(db.execute("SELECT * FROM templates WHERE id = ?", (tid,)).fetchone()))


@bp.delete("/templates/<int:tid>")
@login_required(*CLINICAL_ROLES)
def delete_template(tid):
    db = get_db()
    cur = db.execute("DELETE FROM templates WHERE id = ? AND user_id = ?", (tid, request.user["id"]))
    db.commit()
    if not cur.rowcount:
        return err("Template not found.", 404)
    return jsonify(ok=True)


TEMPLATE_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"}, "description": {"type": "string"},
        "sections": {"type": "array", "items": {"type": "object",
                                                "properties": {"title": {"type": "string"}, "guidance": {"type": "string"}},
                                                "required": ["title", "guidance"], "additionalProperties": False}},
        "instructions": {"type": "string"},
    },
    "required": ["name", "description", "sections", "instructions"], "additionalProperties": False,
}


def _read_upload_text(f) -> str:
    data = f.read()
    name = (f.filename or "").lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages[:30])
    return data.decode("utf-8", errors="ignore")


@bp.post("/templates/from-example")
@login_required(*CLINICAL_ROLES)
def template_from_example():
    """Automated template generation from an example note (text or uploaded .txt/.md/.pdf)."""
    example = request.form.get("example_text") or (body().get("example_text") if request.is_json else "")
    if "file" in request.files:
        example = _read_upload_text(request.files["file"])
    if not (example or "").strip():
        return err("Paste an example note or upload a file.")
    if llm.available():
        try:
            proposal = llm.complete_json(prompts.TEMPLATE_FROM_EXAMPLE, f"EXAMPLE NOTE:\n{example[:20000]}", TEMPLATE_SCHEMA)
        except llm.LLMError as e:
            return err(str(e), 502)
    else:
        proposal = offline_engine.template_from_example(example)
    proposal["source_example"] = example[:20000]
    return jsonify(template=proposal)


# =====================================================================  TASKS
@bp.get("/tasks")
@login_required()
def list_tasks():
    show = request.args.get("show", "open")
    where = {"open": " AND t.done = 0", "done": " AND t.done = 1"}.get(show, "")
    rows = get_db().execute(
        "SELECT t.*, p.full_name AS patient_name, p.patient_code FROM tasks t LEFT JOIN patients p ON p.id = t.patient_id "
        f"WHERE t.user_id = ?{where} ORDER BY t.done, t.due_date IS NULL, t.due_date, t.id DESC", (request.user["id"],)).fetchall()
    return jsonify(tasks=rows_to_list(rows))


@bp.post("/tasks")
@login_required()
def add_task():
    d = body()
    if not (d.get("title") or "").strip():
        return err("Task title is required.")
    db = get_db()
    db.execute("INSERT INTO tasks (user_id, title, category, due_date, created_at) VALUES (?, ?, ?, ?, ?)",
               (request.user["id"], d["title"].strip(), d.get("category", "general"), d.get("due_date") or None, now_iso()))
    db.commit()
    return jsonify(ok=True)


@bp.patch("/tasks/<int:task_id>")
@login_required()
def update_task(task_id):
    d = body()
    db = get_db()
    done = 1 if d.get("done") else 0
    cur = db.execute("UPDATE tasks SET done = ?, completed_at = ? WHERE id = ? AND user_id = ?",
                     (done, now_iso() if done else None, task_id, request.user["id"]))
    db.commit()
    if not cur.rowcount:
        return err("Task not found.", 404)
    return jsonify(ok=True)


@bp.delete("/tasks/<int:task_id>")
@login_required()
def delete_task(task_id):
    db = get_db()
    db.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?", (task_id, request.user["id"]))
    db.commit()
    return jsonify(ok=True)


# =====================================================================  PHARMACY QUEUE
@bp.get("/pharmacy")
@login_required()
def pharmacy_queue():
    """Pharmacists/admins see every approved prescription; clinicians see the ones they sent."""
    status = request.args.get("status", "pending")
    where, args = [], []
    if status in ("pending", "dispensed"):
        where.append("r.status = ?")
        args.append(status)
    if request.user["role"] not in ("pharmacist", "admin"):
        where.append("r.doctor_id = ?")
        args.append(request.user["id"])
    sql = ("SELECT r.*, p.full_name AS patient_name, p.patient_code, p.allergies, p.phone, u.full_name AS doctor_name, "
           "e.icd_codes FROM prescriptions r JOIN patients p ON p.id = r.patient_id JOIN users u ON u.id = r.doctor_id "
           "JOIN encounters e ON e.id = r.encounter_id")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY r.created_at DESC LIMIT 200"
    return jsonify(prescriptions=rows_to_list(get_db().execute(sql, args).fetchall()))


@bp.post("/pharmacy/<int:rx_id>/dispense")
@login_required("pharmacist", "admin")
def dispense(rx_id):
    db = get_db()
    cur = db.execute("UPDATE prescriptions SET status = 'dispensed', dispensed_at = ?, dispensed_by = ?, pharmacist_note = ? "
                     "WHERE id = ? AND status = 'pending'", (now_iso(), request.user["id"], body().get("note", ""), rx_id))
    db.commit()
    if not cur.rowcount:
        return err("Prescription not found or already dispensed.", 404)
    return jsonify(ok=True)


# =====================================================================  AI ASSISTANT + KNOWLEDGE BASE
@bp.post("/assistant")
@login_required(*CLINICAL_ROLES)
def ask_assistant():
    history = [m for m in body().get("messages", []) if m.get("role") in ("user", "assistant")][-20:]
    if not history or history[-1]["role"] != "user":
        return err("Ask a question.")
    try:
        return jsonify(assistant.ask(get_db(), request.user, history))
    except llm.LLMError as e:
        return err(str(e), 502)


@bp.get("/kb")
@login_required(*CLINICAL_ROLES)
def list_kb():
    db = get_db()
    shared = [p.name for p in sorted(config.KNOWLEDGE_DIR.glob("*")) if p.suffix.lower() in (".md", ".txt")] \
        if config.KNOWLEDGE_DIR.exists() else []
    mine = rows_to_list(db.execute("SELECT id, title, length(content) AS size, created_at FROM kb_docs WHERE user_id = ? "
                                   "ORDER BY id DESC", (request.user["id"],)).fetchall())
    return jsonify(shared=shared, mine=mine)


@bp.post("/kb")
@login_required(*CLINICAL_ROLES)
def add_kb():
    title, content = request.form.get("title", ""), request.form.get("content", "")
    if "file" in request.files:
        f = request.files["file"]
        content = _read_upload_text(f)
        title = title or f.filename
    if not content.strip():
        return err("The document is empty (scanned PDFs without text cannot be read).")
    db = get_db()
    db.execute("INSERT INTO kb_docs (user_id, title, content, created_at) VALUES (?, ?, ?, ?)",
               (request.user["id"], title.strip() or "Untitled", content, now_iso()))
    db.commit()
    return jsonify(ok=True)


@bp.delete("/kb/<int:doc_id>")
@login_required(*CLINICAL_ROLES)
def delete_kb(doc_id):
    db = get_db()
    db.execute("DELETE FROM kb_docs WHERE id = ? AND user_id = ?", (doc_id, request.user["id"]))
    db.commit()
    return jsonify(ok=True)


@bp.get("/kb/search")
@login_required(*CLINICAL_ROLES)
def kb_search():
    return jsonify(results=knowledge.search(get_db(), request.user["id"], request.args.get("q", ""), k=8))


# =====================================================================  DOCUMENTS (vision)
@bp.post("/documents/extract")
@login_required(*CLINICAL_ROLES)
def extract_document():
    f = request.files.get("file")
    if f is None:
        return err("Upload a photo or PDF.")
    data = f.read()
    if len(data) > 20 * 1024 * 1024:
        return err("File is larger than 20 MB.")
    mime = f.mimetype or ""
    if mime in ("", "application/octet-stream") and f.filename:
        ext = f.filename.lower().rsplit(".", 1)[-1]
        mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp",
                "pdf": "application/pdf"}.get(ext, mime)
    try:
        return jsonify(fields=documents.extract(data, mime))
    except ValueError as e:
        return err(str(e))
    except llm.LLMError as e:
        return err(str(e), 502)


# =====================================================================  SETTINGS: MCP, OUTBOX, DICTIONARY
@bp.get("/tool-servers")
@login_required(*CLINICAL_ROLES)
def list_mcp():
    rows = get_db().execute("SELECT id, name, url, enabled, created_at, auth_header IS NOT NULL AND auth_header != '' AS has_auth "
                            "FROM mcp_servers WHERE user_id = ? ORDER BY id", (request.user["id"],)).fetchall()
    return jsonify(servers=rows_to_list(rows))


@bp.post("/tool-servers")
@login_required(*CLINICAL_ROLES)
def add_mcp():
    d = body()
    url = (d.get("url") or "").strip()
    if not re.match(r"^https?://", url):
        return err("Enter a full URL starting with http:// or https://")
    db = get_db()
    db.execute("INSERT INTO mcp_servers (user_id, name, url, auth_header, enabled, created_at) VALUES (?, ?, ?, ?, 1, ?)",
               (request.user["id"], (d.get("name") or url).strip(), url, (d.get("auth_header") or "").strip() or None, now_iso()))
    db.commit()
    return jsonify(ok=True)


@bp.post("/tool-servers/<int:sid>/test")
@login_required(*CLINICAL_ROLES)
def test_mcp(sid):
    srv = get_db().execute("SELECT * FROM mcp_servers WHERE id = ? AND user_id = ?", (sid, request.user["id"])).fetchone()
    if srv is None:
        return err("Server not found.", 404)
    try:
        return jsonify(mcp_client.test_server(srv["url"], srv["auth_header"]))
    except mcp_client.MCPError as e:
        return err(str(e), 502)


@bp.post("/tool-servers/<int:sid>/toggle")
@login_required(*CLINICAL_ROLES)
def toggle_mcp(sid):
    db = get_db()
    db.execute("UPDATE mcp_servers SET enabled = 1 - enabled WHERE id = ? AND user_id = ?", (sid, request.user["id"]))
    db.commit()
    return jsonify(ok=True)


@bp.delete("/tool-servers/<int:sid>")
@login_required(*CLINICAL_ROLES)
def delete_mcp(sid):
    db = get_db()
    db.execute("DELETE FROM mcp_servers WHERE id = ? AND user_id = ?", (sid, request.user["id"]))
    db.commit()
    return jsonify(ok=True)


@bp.get("/outbox")
@login_required()
def outbox():
    db = get_db()
    if is_admin():
        rows = db.execute("SELECT * FROM emails ORDER BY id DESC LIMIT 100").fetchall()
    else:
        rows = db.execute("SELECT * FROM emails WHERE to_user_id = ? ORDER BY id DESC LIMIT 100", (request.user["id"],)).fetchall()
    return jsonify(emails=rows_to_list(rows))


@bp.post("/reminders/check-now")
@login_required()
def reminders_now():
    reminders.check_once()
    return jsonify(ok=True)


@bp.get("/dictionary")
@login_required()
def dictionary():
    return jsonify(phrases=[{"phrase": p, "meaning": m, "language": l, "verify": v} for p, m, l, v in dialect.all_phrases()])


@bp.post("/dictionary")
@login_required("admin", "doctor", "nurse")
def add_phrase():
    d = body()
    phrase, meaning = (d.get("phrase") or "").strip().lower(), (d.get("meaning") or "").strip()
    if not phrase or not meaning or "=" in phrase:
        return err("Enter a phrase and its meaning.")
    path = config.DATA_DIR / "custom_dictionary.txt"
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"{phrase} = {meaning}\n")
    return jsonify(ok=True)


# =====================================================================  WHISPER VOCABULARY + SPELLING FIXES
@bp.get("/vocabulary")
@login_required()
def get_vocabulary():
    return jsonify(words=transcription.custom_vocabulary(),
                   fixes=[{"wrong": w, "right": r} for w, r in transcription.spelling_fixes()])


@bp.post("/vocabulary")
@login_required("admin", "doctor", "nurse")
def save_vocabulary():
    """Save the full lists (words to recognise; heard -> correct spelling fixes)."""
    d = body()
    words = [re.sub(r"\s+", " ", str(w)).strip()[:60] for w in d.get("words", []) if str(w).strip()]
    fixes = [(str(f.get("wrong", "")).strip()[:60], str(f.get("right", "")).strip()[:60]) for f in d.get("fixes", [])]
    fixes = [(w, r) for w, r in fixes if w and r and "=" not in w]
    (config.DATA_DIR / transcription.VOCAB_FILE).write_text(
        "# Words Whisper should recognise (one per line)\n" + "\n".join(dict.fromkeys(words)) + "\n", encoding="utf-8")
    (config.DATA_DIR / transcription.FIXES_FILE).write_text(
        "# heard = correct\n" + "\n".join(f"{w} = {r}" for w, r in fixes) + "\n", encoding="utf-8")
    return jsonify(ok=True, words=len(words), fixes=len(fixes))


# =====================================================================  DRUG INTERACTION CHECKER
@bp.post("/drug-check")
@login_required()
def drug_check():
    """Check a prescription (and optional plan text) against the local interaction list + patient allergies."""
    d = body()
    allergies = d.get("allergies")
    if allergies is None and d.get("patient_id"):
        p = get_db().execute("SELECT allergies FROM patients WHERE id = ?", (d["patient_id"],)).fetchone()
        allergies = p["allergies"] if p else ""
    return jsonify(drugs.check(d.get("text", ""), allergies or ""))


@bp.get("/drug-list")
@login_required()
def drug_list():
    return jsonify(drugs=[{"name": drugs.display(n), "class": c} for n, (c, _p) in drugs.DRUGS.items()],
                   interaction_count=len(drugs.INTERACTIONS))


# =====================================================================  SMS TO PATIENT (simulated)
@bp.post("/encounters/<int:enc_id>/sms")
@login_required(*CLINICAL_ROLES)
def send_sms(enc_id):
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found.", 404)
    if enc["status"] != "approved":
        return err("SMS can only be sent after the doctor approves the note.")
    db = get_db()
    p = db.execute("SELECT * FROM patients WHERE id = ?", (enc["patient_id"],)).fetchone()
    doctor = db.execute("SELECT full_name FROM users WHERE id = ?", (enc["doctor_id"],)).fetchone()
    note_text = pipeline.note_to_text(loads(enc["final_note_json"], []))
    text = body().get("text") or extras.build_sms(p["full_name"], doctor["full_name"], enc["prescription_text"], note_text)
    db.execute("INSERT INTO sms_messages (encounter_id, patient_id, sent_by, to_phone, body, created_at) VALUES (?, ?, ?, ?, ?, ?)",
               (enc_id, p["id"], request.user["id"], p["phone"] or "", text, now_iso()))
    db.commit()
    print(f"\n[SIMULATED SMS] To: {p['phone']} ({p['full_name']})\n{text}\n", flush=True)
    return jsonify(to=p["phone"] or "(no phone number)", patient_name=p["full_name"], text=text,
                   characters=len(text), sms_parts=(len(text) - 1) // 153 + 1 if len(text) > 160 else 1)


@bp.get("/encounters/<int:enc_id>/sms-preview")
@login_required(*CLINICAL_ROLES)
def sms_preview(enc_id):
    enc = own_encounter(enc_id)
    if enc is None:
        return err("Visit not found.", 404)
    db = get_db()
    p = db.execute("SELECT * FROM patients WHERE id = ?", (enc["patient_id"],)).fetchone()
    doctor = db.execute("SELECT full_name FROM users WHERE id = ?", (enc["doctor_id"],)).fetchone()
    text = extras.build_sms(p["full_name"], doctor["full_name"], enc["prescription_text"],
                            pipeline.note_to_text(loads(enc["final_note_json"], [])))
    return jsonify(to=p["phone"] or "", patient_name=p["full_name"], text=text)


@bp.get("/sms")
@login_required()
def sms_outbox():
    db = get_db()
    sql = ("SELECT s.*, p.full_name AS patient_name FROM sms_messages s LEFT JOIN patients p ON p.id = s.patient_id")
    if is_admin():
        rows = db.execute(sql + " ORDER BY s.id DESC LIMIT 100").fetchall()
    else:
        rows = db.execute(sql + " WHERE s.sent_by = ? ORDER BY s.id DESC LIMIT 100", (request.user["id"],)).fetchall()
    return jsonify(messages=rows_to_list(rows))


# =====================================================================  VOICE COMMANDS (local Whisper)
@bp.post("/voice-command")
@login_required(*CLINICAL_ROLES)
def voice_command():
    """Transcribe a short clip with LOCAL Whisper and detect 'Matibabu, start visit / generate note / approve'."""
    f = request.files.get("audio")
    if f is None:
        return err("No audio received.")
    data = f.read()
    if len(data) < 1000:
        return jsonify(heard="", command=None)
    suffix = "." + (f.filename.rsplit(".", 1)[-1] if f.filename and "." in f.filename else "webm")
    try:
        result = transcription.transcribe_bytes(data, suffix=suffix, live=True, language="en")
    except transcription.TranscriptionUnavailable as e:
        return err(str(e), 503)
    except Exception as e:  # noqa: BLE001
        return err(f"Could not understand the audio: {e}", 500)
    heard = dialect.UNCLEAR_RE.sub(lambda m: m.group(0).split('"')[1] if '"' in m.group(0) else "", result["text"])
    return jsonify(heard=heard, command=extras.parse_command(heard))
