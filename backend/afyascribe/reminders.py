"""
Auto-reminder: if a draft note is not confirmed within REMINDER_MINUTES (default 30),
"email" the doctor:  "Dr. [Name], you have 1 unconfirmed patient file."

Email is SIMULATED: the message is saved to the Outbox (Settings page) and printed
in the server terminal. To send real email later, fill in send_email() below.
"""
import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from . import config
from .db import connect, now_iso

log = logging.getLogger(__name__)
_started = False


def send_email(conn, user, subject: str, body: str):
    """SIMULATED email. Replace the print with smtplib to send real email."""
    conn.execute("INSERT INTO emails (to_user_id, to_email, subject, body, created_at) VALUES (?, ?, ?, ?, ?)",
                 (user["id"], user["email"] or f"{user['username']}@hospital.local", subject, body, now_iso()))
    print(f"\n[SIMULATED EMAIL] To: {user['email'] or user['username']} | {subject}\n{body}\n", flush=True)


def check_once():
    conn = connect()
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=config.REMINDER_MINUTES)).replace(microsecond=0).isoformat()
        overdue = conn.execute(
            "SELECT e.id, e.doctor_id FROM encounters e WHERE e.status IN ('draft', 'needs_fix') "
            "AND e.generated_at IS NOT NULL AND e.generated_at <= ? AND e.reminder_sent_at IS NULL", (cutoff,)).fetchall()
        by_doctor = {}
        for row in overdue:
            by_doctor.setdefault(row["doctor_id"], []).append(row["id"])
        for doctor_id, ids in by_doctor.items():
            user = conn.execute("SELECT * FROM users WHERE id = ?", (doctor_id,)).fetchone()
            total = conn.execute("SELECT COUNT(*) FROM encounters WHERE doctor_id = ? AND status IN ('draft','needs_fix')",
                                 (doctor_id,)).fetchone()[0]
            name = user["full_name"]
            title = name if name.lower().startswith(("dr", "nurse")) else f"Dr. {name}"
            noun = "file" if total == 1 else "files"
            subject = f"{config.APP_NAME}: {total} unconfirmed patient {noun}"
            body = (f"{title}, you have {total} unconfirmed patient {noun}.\n"
                    f"Please review and approve the AI draft(s) in {config.APP_NAME} so the patient record "
                    f"and prescriptions can be sent on.\nEncounter IDs overdue: {', '.join(map(str, ids))}")
            send_email(conn, user, subject, body)
            conn.executemany("UPDATE encounters SET reminder_sent_at = ? WHERE id = ?", [(now_iso(), i) for i in ids])
        conn.commit()
    finally:
        conn.close()


def _loop():
    while True:
        try:
            check_once()
        except Exception as e:  # noqa: BLE001
            log.error("Reminder check failed: %s", e)
        time.sleep(config.REMINDER_CHECK_SECONDS)


def start():
    global _started
    if not _started:
        _started = True
        threading.Thread(target=_loop, daemon=True, name="reminders").start()
