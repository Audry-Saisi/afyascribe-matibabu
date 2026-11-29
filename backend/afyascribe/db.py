"""
Local SQLite database (replaces ClinNote AI's Postgres / cloud storage).

The whole database is ONE file: backend/data/afyascribe.db
Back it up by copying that file. Nothing is sent to any cloud database.
"""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from flask import g

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'doctor',          -- doctor | nurse | pharmacist | admin
    email TEXT,
    default_template_id INTEGER,
    note_language TEXT DEFAULT 'English',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_code TEXT UNIQUE NOT NULL,            -- e.g. AFY-000123
    full_name TEXT NOT NULL,
    national_id TEXT,
    dob TEXT,
    sex TEXT,
    phone TEXT,
    county TEXT,
    allergies TEXT,
    created_by INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,                              -- NULL = built-in, shared
    name TEXT NOT NULL,
    description TEXT,
    sections_json TEXT NOT NULL,                  -- [{"title": "...", "guidance": "..."}]
    instructions TEXT,
    source_example TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS encounters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL,
    doctor_id INTEGER NOT NULL,
    template_id INTEGER,
    status TEXT NOT NULL DEFAULT 'recording',     -- recording | processing | draft | needs_fix | approved | failed
    language TEXT DEFAULT 'Mixed (English/Swahili/Sheng)',
    note_language TEXT DEFAULT 'English',
    raw_transcript TEXT,
    clean_transcript TEXT,
    facts_json TEXT,
    draft_note_json TEXT,
    final_note_json TEXT,
    billing_json TEXT,
    patient_summary TEXT,
    referral_letter TEXT,
    audit_json TEXT,
    prescription_text TEXT,
    icd_codes TEXT,
    patient_letter TEXT,
    pipeline_engine TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    generated_at TEXT,
    approved_at TEXT,
    reminder_sent_at TEXT,
    FOREIGN KEY (patient_id) REFERENCES patients(id),
    FOREIGN KEY (doctor_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS note_edits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    encounter_id INTEGER NOT NULL,
    doctor_id INTEGER NOT NULL,
    section TEXT NOT NULL,
    before_text TEXT,
    after_text TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    encounter_id INTEGER,
    patient_id INTEGER,
    title TEXT NOT NULL,
    category TEXT DEFAULT 'general',              -- follow_up | lab | referral | medication | imaging | general
    due_date TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS prescriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    encounter_id INTEGER NOT NULL,
    patient_id INTEGER NOT NULL,
    doctor_id INTEGER NOT NULL,
    items_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',       -- pending | dispensed
    pharmacist_note TEXT,
    created_at TEXT NOT NULL,
    dispensed_at TEXT,
    dispensed_by INTEGER
);

CREATE TABLE IF NOT EXISTS emails (                -- simulated outbox (no real email is sent)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    to_user_id INTEGER,
    to_email TEXT,
    subject TEXT,
    body TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mcp_servers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    auth_header TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_docs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sms_messages (           -- simulated SMS outbox (no real SMS is sent)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    encounter_id INTEGER,
    patient_id INTEGER,
    sent_by INTEGER,
    to_phone TEXT,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- ===================== MODULE 2: COVER FOR A MISSED SHIFT =====================
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,                              -- login account (users.id)
    full_name TEXT NOT NULL,
    phone TEXT,
    role TEXT NOT NULL,                           -- nurse | doctor | clinical_officer | pharmacist | lab_tech
    home_ward TEXT,
    qualifications TEXT NOT NULL DEFAULT '[]',    -- JSON list e.g. ["RN","BSN","ICU Trained"]
    years_experience INTEGER DEFAULT 0,
    location TEXT,                                -- home area
    distance_km REAL DEFAULT 5,                   -- distance from hospital
    max_hours_week INTEGER DEFAULT 48,
    hourly_rate INTEGER DEFAULT 500,              -- KES per hour (overtime = rate x 1.5)
    reliability INTEGER DEFAULT 80,               -- 0-100, goes up when they accept cover
    available_for_cover INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shifts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,                           -- YYYY-MM-DD
    shift_type TEXT NOT NULL,                     -- day (7am-7pm) | night (7pm-7am)
    ward TEXT NOT NULL,                           -- Ward 1 | Ward 2 | Ward 3 | Pharmacy | Lab
    role TEXT NOT NULL,                           -- role needed for this slot
    staff_id INTEGER,                             -- NULL = nobody (uncovered)
    status TEXT NOT NULL DEFAULT 'scheduled',     -- scheduled | uncovered | cover_pending | covered
    original_staff_id INTEGER,                    -- who called sick
    is_cover INTEGER NOT NULL DEFAULT 0,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS absences (               -- sick days and leave
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id INTEGER NOT NULL,
    kind TEXT NOT NULL,                           -- sick | leave
    date_from TEXT NOT NULL,
    date_to TEXT NOT NULL,
    shift_id INTEGER,
    reason TEXT,
    note_file TEXT,                               -- doctor's note (optional upload)
    reported_by INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cover_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shift_id INTEGER NOT NULL,
    staff_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',       -- pending | accepted | declined | cancelled
    sms_text TEXT,
    match_score INTEGER,
    overtime_cost INTEGER,
    override INTEGER NOT NULL DEFAULT 0,          -- manager assigned someone not fully qualified
    requested_by INTEGER,
    created_at TEXT NOT NULL,
    responded_at TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    body TEXT,
    link TEXT,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shift_date ON shifts(date, shift_type);
CREATE INDEX IF NOT EXISTS idx_shift_staff ON shifts(staff_id, date);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);

CREATE INDEX IF NOT EXISTS idx_enc_doctor ON encounters(doctor_id, created_at);
CREATE INDEX IF NOT EXISTS idx_enc_patient ON encounters(patient_id);
CREATE INDEX IF NOT EXISTS idx_tasks_user ON tasks(user_id, done);
CREATE INDEX IF NOT EXISTS idx_rx_status ON prescriptions(status);
"""

_init_lock = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect() -> sqlite3.Connection:
    """New connection - use in background threads (outside a Flask request)."""
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def get_db() -> sqlite3.Connection:
    """Connection for the current Flask request."""
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# Columns added after the first release. Added automatically to existing databases
# (nothing is deleted), so upgrading keeps all your patients and visits.
MIGRATIONS = [
    ("encounters", "triage_level", "TEXT"),        # RED | YELLOW | GREEN
    ("encounters", "triage_json", "TEXT"),
    ("encounters", "started_at", "TEXT"),          # when the visit started (for average visit time)
    ("encounters", "ai_refresh_pending", "INTEGER DEFAULT 0"),  # made offline - redo with AI when online
    ("patients", "qr_token", "TEXT"),              # unique code inside the patient's QR
    ("sms_messages", "staff_id", "INTEGER"),       # Module 2: cover-request SMS to staff
]


def _migrate(conn):
    for table, column, ctype in MIGRATIONS:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ctype}")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_patient_qr ON patients(qr_token)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_enc_triage ON encounters(triage_level)")


def init_db():
    with _init_lock:
        conn = connect()
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()
        conn.close()


def row_to_dict(row):
    return dict(row) if row is not None else None


def rows_to_list(rows):
    return [dict(r) for r in rows]


def loads(text, default=None):
    if not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)
