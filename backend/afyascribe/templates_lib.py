"""
Built-in note templates (shared by all users). Doctors can add their own in
"My Templates", or generate one from an example note.

Section guidance is adapted from ClinNote AI's specialty prompts
(https://github.com/Guembri01/clinnote-ai, MIT License), shortened, and
extended with templates common in Kenyan outpatient practice.
"""
import json

from .db import now_iso

BUILTIN_TEMPLATES = [
    {
        "name": "SOAP - General OPD",
        "description": "Standard Subjective / Objective / Assessment / Plan note for outpatient visits.",
        "sections": [
            {"title": "Subjective", "guidance": "Chief complaint, HPI (onset, location, duration, character, "
             "aggravating/relieving factors, severity), relevant ROS, PMH, current medicines, allergies, social history."},
            {"title": "Objective", "guidance": "Vital signs (BP, pulse, RR, Temp, SpO2, weight). Physical exam findings by "
             "system ONLY if stated by the clinician. Point-of-care test results (e.g. malaria RDT)."},
            {"title": "Assessment", "guidance": "Diagnoses stated by the clinician, primary first. Differentials if stated."},
            {"title": "Plan", "guidance": "Prescriptions (drug, dose, route, frequency, duration), investigations, referrals, "
             "patient education, follow-up timeline."},
        ],
        "instructions": "Concise. Standard abbreviations (c/o, x/7, OD, BD, TDS, PO).",
    },
    {
        "name": "Paediatrics SOAP",
        "description": "Child visit - includes weight, immunisation, feeding and caregiver history.",
        "sections": [
            {"title": "Subjective", "guidance": "Age, informant (mother/caregiver), chief complaint, HPI, feeding, "
             "immunisation status, developmental concerns, sick contacts."},
            {"title": "Objective", "guidance": "Weight (kg), MUAC, temperature, RR, pulse, SpO2, danger signs, exam findings stated."},
            {"title": "Assessment", "guidance": "Diagnoses as stated; growth or nutrition concerns."},
            {"title": "Plan", "guidance": "Weight-based doses (document weight used), immunisations due, caregiver education, "
             "return precautions / danger signs, follow-up."},
        ],
        "instructions": "Always record the weight used for any dose. List danger signs explained to the caregiver.",
    },
    {
        "name": "Antenatal (ANC) Visit",
        "description": "Pregnancy check-up note.",
        "sections": [
            {"title": "History", "guidance": "Gravida/para, LMP, gestation (weeks), complaints, fetal movements, previous pregnancies."},
            {"title": "Examination", "guidance": "BP, weight, pallor, oedema, fundal height, fetal heart rate, presentation - as stated."},
            {"title": "Investigations", "guidance": "Hb, blood group, HIV, syphilis, urinalysis, ultrasound - results stated."},
            {"title": "Assessment", "guidance": "Pregnancy status and any risk factors stated."},
            {"title": "Plan", "guidance": "Supplements (IFAS), IPTp, tetanus vaccine, LLIN, birth plan, next visit date."},
        ],
        "instructions": "",
    },
    {
        "name": "Emergency / Casualty",
        "description": "Acute presentation with triage, interventions and disposition.",
        "sections": [
            {"title": "Presenting Complaint & History", "guidance": "Time of onset, mechanism, pertinent negatives, last meal."},
            {"title": "Triage & Examination", "guidance": "Triage vitals, primary/secondary survey findings stated."},
            {"title": "Interventions Given", "guidance": "Medicines given in casualty with dose/route/time, procedures."},
            {"title": "Assessment", "guidance": "Working diagnosis and differentials as stated."},
            {"title": "Disposition", "guidance": "Admit / discharge / refer, condition at departure, return precautions."},
        ],
        "instructions": "Always document disposition.",
    },
    {
        "name": "HIV / ART Follow-up",
        "description": "Comprehensive care clinic follow-up visit.",
        "sections": [
            {"title": "Subjective", "guidance": "Adherence, missed doses, side effects, new symptoms, TB screening answers."},
            {"title": "Objective", "guidance": "Weight, vitals, exam findings stated, latest viral load / CD4 if mentioned."},
            {"title": "Assessment", "guidance": "Clinical stage / status as stated."},
            {"title": "Plan", "guidance": "Regimen (e.g. TLD) and refill duration, prophylaxis, labs due, next appointment."},
        ],
        "instructions": "",
    },
]


def seed_builtin_templates(db):
    if db.execute("SELECT COUNT(*) FROM templates WHERE user_id IS NULL").fetchone()[0]:
        return
    for t in BUILTIN_TEMPLATES:
        db.execute(
            "INSERT INTO templates (user_id, name, description, sections_json, instructions, created_at) "
            "VALUES (NULL, ?, ?, ?, ?, ?)",
            (t["name"], t["description"], json.dumps(t["sections"]), t["instructions"], now_iso()),
        )
    db.commit()


def default_template(db):
    return db.execute("SELECT * FROM templates WHERE user_id IS NULL ORDER BY id LIMIT 1").fetchone()
