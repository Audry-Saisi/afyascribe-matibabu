"""
MODULE 2 - COVER FOR A MISSED SHIFT

When someone calls in sick, Matibabu instantly tells the manager who is FREE,
QUALIFIED and CLOSEST, and lets them assign cover in one click.

SMART COVER FINDER (runs locally, no AI or internet needed):
  Step 1  keep only staff who are OFF that day (not working, not on leave/sick,
          marked "Available to cover", and rested - not coming off / going onto
          an adjacent shift)
  Step 2  keep only staff QUALIFIED for that ward + role (e.g. Ward 3 ICU needs
          "ICU Trained"; Pharmacy needs "Pharmacy License"). Unqualified staff are
          NEVER suggested - they are listed separately with the reason.
  Step 3  remove staff who would go over their Max Hours for the week
  Step 4  rank by: 1) qualification match  2) fewest hours this week
                   3) closest distance     4) reliability / has covered before
"""
import logging
import os
import uuid
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request, send_file

from . import config
from .auth import MANAGER_ROLES, login_required
from .db import dumps, get_db, loads, now_iso, row_to_dict, rows_to_list

log = logging.getLogger(__name__)
bp = Blueprint("staffing", __name__, url_prefix="/api/staffing")
nbp = Blueprint("notifications", __name__, url_prefix="/api/notifications")

SHIFT_HOURS = 12
OVERTIME_MULTIPLIER = 1.5
SHIFT_LABEL = {"day": "Day Shift", "night": "Night Shift"}
SHIFT_TIME = {"day": "7am-7pm", "night": "7pm-7am"}
ACTIVE = ("scheduled", "cover_pending", "covered")

WARDS = ["Ward 1", "Ward 2", "Ward 3", "Pharmacy", "Lab"]
WARD_INFO = {"Ward 1": "General Medical", "Ward 2": "Paediatrics", "Ward 3": "ICU / HDU",
             "Pharmacy": "Pharmacy", "Lab": "Laboratory"}
ROLE_LABEL = {"nurse": "Nurse", "doctor": "Doctor", "clinical_officer": "Clinical Officer",
              "pharmacist": "Pharmacist", "lab_tech": "Lab Technologist"}
STAFF_ROLES = tuple(ROLE_LABEL)

# Licence every member of a role must hold
ROLE_LICENCE = {
    "nurse": "RN",
    "doctor": "Medical License (KMPDC)",
    "clinical_officer": "Clinical Officer License (COC)",
    "pharmacist": "Pharmacy License (PPB)",
    "lab_tech": "Lab License (KMLTTB)",
}
# Extra training a ward needs for a role
WARD_EXTRA = {
    ("Ward 2", "nurse"): ["Paediatric Nurse"],
    ("Ward 3", "nurse"): ["ICU Trained"],
}
# The standard roster: which roles each ward needs per shift
SLOTS = [
    ("Ward 1", "day", "nurse"), ("Ward 1", "night", "nurse"), ("Ward 1", "day", "clinical_officer"),
    ("Ward 2", "day", "nurse"), ("Ward 2", "night", "nurse"),
    ("Ward 3", "day", "nurse"), ("Ward 3", "night", "nurse"), ("Ward 3", "day", "doctor"),
    ("Pharmacy", "day", "pharmacist"), ("Pharmacy", "night", "pharmacist"),
    ("Lab", "day", "lab_tech"), ("Lab", "night", "lab_tech"),
]
ALL_QUALIFICATIONS = sorted({*ROLE_LICENCE.values(), "BSN", "ICU Trained", "Paediatric Nurse", "Midwifery (KRCHN)",
                             "BLS/ACLS", "Theatre Trained", "HIV Care Certified"})


def required_quals(ward: str, role: str) -> list:
    return [ROLE_LICENCE[role]] + WARD_EXTRA.get((ward, role), [])


# ------------------------------------------------------------------ helpers
def _d(s) -> date:
    return s if isinstance(s, date) else datetime.strptime(str(s)[:10], "%Y-%m-%d").date()


def monday(d) -> date:
    d = _d(d)
    return d - timedelta(days=d.weekday())


def staff_dict(row) -> dict:
    s = row_to_dict(row)
    s["qualifications"] = loads(s.get("qualifications"), [])
    s["role_label"] = ROLE_LABEL.get(s["role"], s["role"])
    s["first_name"] = s["full_name"].split(" ")[0]
    return s


def overtime_cost(staff) -> int:
    return int(round(SHIFT_HOURS * staff["hourly_rate"] * OVERTIME_MULTIPLIER))


def hours_in_week(conn, staff_id, d) -> int:
    mon = monday(d)
    n = conn.execute(
        f"SELECT COUNT(*) FROM shifts WHERE staff_id = ? AND date BETWEEN ? AND ? AND status IN {ACTIVE}",
        (staff_id, mon.isoformat(), (mon + timedelta(days=6)).isoformat())).fetchone()[0]
    return n * SHIFT_HOURS


def _shift_on(conn, staff_id, d, shift_type=None):
    sql = f"SELECT * FROM shifts WHERE staff_id = ? AND date = ? AND status IN {ACTIVE}"
    args = [staff_id, _d(d).isoformat()]
    if shift_type:
        sql += " AND shift_type = ?"
        args.append(shift_type)
    return conn.execute(sql, args).fetchone()


def absence_on(conn, staff_id, d):
    return conn.execute("SELECT * FROM absences WHERE staff_id = ? AND ? BETWEEN date_from AND date_to ORDER BY id DESC LIMIT 1",
                        (staff_id, _d(d).isoformat())).fetchone()


def covers_recent(conn, staff_id, d, days=7) -> int:
    end = _d(d)
    return conn.execute(
        "SELECT COUNT(*) FROM shifts WHERE staff_id = ? AND is_cover = 1 AND status IN ('covered','cover_pending') "
        "AND date BETWEEN ? AND ?", (staff_id, (end - timedelta(days=days - 1)).isoformat(), end.isoformat())).fetchone()[0]


def covers_total(conn, staff_id) -> int:
    return conn.execute("SELECT COUNT(*) FROM cover_requests WHERE staff_id = ? AND status = 'accepted'", (staff_id,)).fetchone()[0]


def sick_count_month(conn, staff_id, d=None) -> int:
    d = _d(d or date.today())
    first = d.replace(day=1).isoformat()
    return conn.execute("SELECT COUNT(*) FROM absences WHERE staff_id = ? AND kind = 'sick' AND date_from >= ? AND date_from <= ?",
                        (staff_id, first, d.isoformat())).fetchone()[0]


def manager_user_ids(conn) -> list:
    return [r[0] for r in conn.execute("SELECT id FROM users WHERE role IN ('manager','admin')").fetchall()]


def notify(conn, user_id, title, body="", link=""):
    if user_id:
        conn.execute("INSERT INTO notifications (user_id, title, body, link, created_at) VALUES (?, ?, ?, ?, ?)",
                     (user_id, title, body, link, now_iso()))


def _when(d) -> str:
    d = _d(d)
    today = date.today()
    if d == today:
        return "today"
    if d == today + timedelta(days=1):
        return "tomorrow"
    return "on " + d.strftime("%a %d %b")


# ------------------------------------------------------------------ SMART COVER FINDER
def find_cover(conn, shift_id: int) -> dict:
    shift = conn.execute("SELECT * FROM shifts WHERE id = ?", (shift_id,)).fetchone()
    if shift is None:
        raise ValueError("Shift not found.")
    d = _d(shift["date"])
    need = required_quals(shift["ward"], shift["role"])
    declined = {r[0] for r in conn.execute("SELECT staff_id FROM cover_requests WHERE shift_id = ? AND status = 'declined'", (shift_id,))}
    candidates, excluded = [], []

    for row in conn.execute("SELECT * FROM staff ORDER BY full_name").fetchall():
        s = staff_dict(row)
        if s["id"] in (shift["original_staff_id"], shift["staff_id"]):
            continue
        hours = hours_in_week(conn, s["id"], d)
        base = {"staff_id": s["id"], "name": s["full_name"], "role": s["role"], "role_label": s["role_label"],
                "qualifications": s["qualifications"], "distance_km": s["distance_km"], "hours_week": hours,
                "max_hours": s["max_hours_week"], "phone": s["phone"]}

        def exclude(step, reason, **extra):
            excluded.append({**base, "step": step, "reason": reason, **extra})

        # ---- Step 1: OFF that day (and rested, not on leave, willing)
        if s["id"] in declined:
            exclude(1, "Said NO to this shift")
            continue
        ab = absence_on(conn, s["id"], d)
        if ab:
            exclude(1, "Off sick" if ab["kind"] == "sick" else "On leave")
            continue
        busy = _shift_on(conn, s["id"], d)
        if busy:
            exclude(1, f"Already working {SHIFT_LABEL[busy['shift_type']]} ({busy['ward']}) that day")
            continue
        if shift["shift_type"] == "day" and _shift_on(conn, s["id"], d - timedelta(days=1), "night"):
            exclude(1, "Finishing a night shift that morning - needs rest")
            continue
        if shift["shift_type"] == "night" and _shift_on(conn, s["id"], d + timedelta(days=1), "day"):
            exclude(1, "Works the next morning - would be 24 hours straight")
            continue
        if not s["available_for_cover"]:
            exclude(1, "Marked 'Not available to cover'")
            continue

        # ---- Step 2: QUALIFIED for this ward + role
        missing = [q for q in need if q not in s["qualifications"]]
        if s["role"] != shift["role"] or missing:
            why = (f"Wrong role ({s['role_label']}, needs {ROLE_LABEL[shift['role']]})" if s["role"] != shift["role"]
                   else "Not qualified: missing " + ", ".join(missing))
            exclude(2, why, missing=missing if s["role"] == shift["role"] else need, wrong_role=s["role"] != shift["role"])
            continue

        # ---- Step 3: would not go over max hours
        if hours + SHIFT_HOURS > s["max_hours_week"]:
            exclude(3, f"Would exceed max hours ({hours}+{SHIFT_HOURS} > {s['max_hours_week']} hrs/week)")
            continue

        # ---- Step 4: score + explain
        qual_match = 1.0                                    # all remaining candidates are 100% qualified
        hours_factor = max(0.0, 1 - hours / max(1, s["max_hours_week"]))
        dist_factor = max(0.0, 1 - (s["distance_km"] or 0) / 30)
        rel = s["reliability"] / 100
        score = round(60 * qual_match + 20 * hours_factor + 10 * dist_factor + 10 * rel)
        recent = covers_recent(conn, s["id"], d)
        done = covers_total(conn, s["id"])
        why = [", ".join(need), f"OFF {_when(d)}",
               (f"Only {hours}hrs worked" if hours <= 24 else f"{hours}hrs worked") + " this week",
               f"{s['distance_km']:g}km away"]
        if done:
            why.append(f"covered {done}x before")
        warnings = []
        if recent >= 2:
            warnings.append(f"Has covered {recent} extra shifts this week - risk of burnout")
        if hours + SHIFT_HOURS >= 0.9 * s["max_hours_week"]:
            warnings.append(f"Would reach {hours + SHIFT_HOURS} of {s['max_hours_week']} max hours")
        extras = [q for q in s["qualifications"] if q not in need]
        candidates.append({**base, "match_score": min(score, 99), "qual_match": round(qual_match * 100),
                           "why": why, "extras": extras, "warnings": warnings, "reliability": s["reliability"],
                           "covers_this_week": recent, "covers_total": done, "years_experience": s["years_experience"],
                           "overtime_cost": overtime_cost(s), "hourly_rate": s["hourly_rate"],
                           "_rank": (-qual_match, hours, s["distance_km"] or 0, -s["reliability"], -done)})

    candidates.sort(key=lambda c: c["_rank"])
    for i, c in enumerate(candidates, 1):
        c.pop("_rank")
        c["rank"] = i
    excluded.sort(key=lambda e: (e["step"], e["name"]))
    return {"shift": shift_json(conn, shift), "required": need, "candidates": candidates, "excluded": excluded}


# ------------------------------------------------------------------ shift / staff JSON
def shift_json(conn, shift) -> dict:
    s = row_to_dict(shift)
    s["label"] = SHIFT_LABEL[s["shift_type"]]
    s["time"] = SHIFT_TIME[s["shift_type"]]
    s["ward_info"] = WARD_INFO.get(s["ward"], "")
    s["role_label"] = ROLE_LABEL.get(s["role"], s["role"])
    s["required"] = required_quals(s["ward"], s["role"])
    for key in ("staff_id", "original_staff_id"):
        r = conn.execute("SELECT id, full_name, phone FROM staff WHERE id = ?", (s[key],)).fetchone() if s[key] else None
        s[key.replace("_id", "_name")] = r["full_name"] if r else None
    req = conn.execute("SELECT * FROM cover_requests WHERE shift_id = ? ORDER BY id DESC LIMIT 1", (s["id"],)).fetchone()
    s["cover_request"] = row_to_dict(req)
    return s


def current_staff(conn, user):
    row = conn.execute("SELECT * FROM staff WHERE user_id = ?", (user["id"],)).fetchone()
    return staff_dict(row) if row else None


def is_manager(user) -> bool:
    return user["role"] in MANAGER_ROLES


# ------------------------------------------------------------------ actions
def sms_text(conn, shift, staff) -> str:
    orig = conn.execute("SELECT full_name FROM staff WHERE id = ?", (shift["original_staff_id"],)).fetchone() \
        if shift["original_staff_id"] else None
    who = f"for {orig['full_name'].split(' ')[0]} (sick)" if orig else "for an empty shift"
    return (f"Hi {staff['first_name']}, You are needed to cover {SHIFT_LABEL[shift['shift_type']]} {_when(shift['date'])} "
            f"{shift['ward']}, {SHIFT_TIME[shift['shift_type']]} {who}. Reply YES to confirm. - Matibabu")


def assign_cover(conn, shift_id, staff_id, by_user, override=False) -> dict:
    shift = conn.execute("SELECT * FROM shifts WHERE id = ?", (shift_id,)).fetchone()
    if shift is None:
        raise ValueError("Shift not found.")
    if shift["status"] in ("scheduled", "covered"):
        raise ValueError("This shift is already covered.")
    found = find_cover(conn, shift_id)
    cand = next((c for c in found["candidates"] if c["staff_id"] == staff_id), None)
    if cand is None:
        ex = next((e for e in found["excluded"] if e["staff_id"] == staff_id), None)
        if not ex:
            raise ValueError("Staff member not found.")
        if ex["step"] != 2 or ex.get("wrong_role") or not override:
            raise ValueError(f"Cannot assign {ex['name']}: {ex['reason']}.")
    staff = staff_dict(conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone())
    # cancel any earlier pending request for this shift
    conn.execute("UPDATE cover_requests SET status = 'cancelled', responded_at = ? WHERE shift_id = ? AND status = 'pending'",
                 (now_iso(), shift_id))
    text = sms_text(conn, shift, staff)
    conn.execute("UPDATE shifts SET staff_id = ?, status = 'cover_pending', is_cover = 1 WHERE id = ?", (staff_id, shift_id))
    req_id = conn.execute(
        "INSERT INTO cover_requests (shift_id, staff_id, status, sms_text, match_score, overtime_cost, override, requested_by, created_at) "
        "VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?)",
        (shift_id, staff_id, text, cand["match_score"] if cand else None, overtime_cost(staff), 1 if not cand else 0,
         by_user["id"], now_iso())).lastrowid
    conn.execute("INSERT INTO sms_messages (staff_id, sent_by, to_phone, body, created_at) VALUES (?, ?, ?, ?, ?)",
                 (staff_id, by_user["id"], staff["phone"], text, now_iso()))
    notify(conn, staff["user_id"], "Cover request: " + f"{SHIFT_LABEL[shift['shift_type']]} {_when(shift['date'])}, {shift['ward']}",
           text, "#/cover")
    conn.commit()
    print(f"\n[SIMULATED SMS] To: {staff['phone']} ({staff['full_name']})\n{text}\n", flush=True)
    return {"request_id": req_id, "sms": text, "to": staff["phone"], "staff_name": staff["full_name"],
            "overtime_cost": overtime_cost(staff), "override": not cand}


def respond(conn, request_id, answer, by_user) -> dict:
    req = conn.execute("SELECT * FROM cover_requests WHERE id = ?", (request_id,)).fetchone()
    if req is None:
        raise ValueError("Cover request not found.")
    if req["status"] != "pending":
        raise ValueError(f"This request was already {req['status']}.")
    staff = staff_dict(conn.execute("SELECT * FROM staff WHERE id = ?", (req["staff_id"],)).fetchone())
    if not is_manager(by_user) and staff["user_id"] != by_user["id"]:
        raise PermissionError("This cover request is not yours.")
    shift = conn.execute("SELECT * FROM shifts WHERE id = ?", (req["shift_id"],)).fetchone()
    what = f"{SHIFT_LABEL[shift['shift_type']]} {_when(shift['date'])}, {shift['ward']}"
    result = {"status": None, "next_best": []}
    if answer == "yes":
        conn.execute("UPDATE cover_requests SET status = 'accepted', responded_at = ? WHERE id = ?", (now_iso(), request_id))
        conn.execute("UPDATE shifts SET status = 'covered' WHERE id = ?", (shift["id"],))
        conn.execute("UPDATE staff SET reliability = MIN(100, reliability + 2) WHERE id = ?", (staff["id"],))
        for uid in manager_user_ids(conn):
            notify(conn, uid, f"✅ {staff['full_name']} said YES", f"{what} is now COVERED.", "#/cover")
        result["status"] = "accepted"
    else:
        conn.execute("UPDATE cover_requests SET status = 'declined', responded_at = ? WHERE id = ?", (now_iso(), request_id))
        conn.execute("UPDATE shifts SET staff_id = NULL, status = 'uncovered', is_cover = 0 WHERE id = ?", (shift["id"],))
        conn.execute("UPDATE staff SET reliability = MAX(0, reliability - 3) WHERE id = ?", (staff["id"],))
        conn.commit()
        nxt = find_cover(conn, shift["id"])["candidates"][:3]
        result["next_best"] = nxt
        hint = f" Next best: {nxt[0]['name']} ({nxt[0]['match_score']}% match)." if nxt else " No other qualified staff are free - consider agency cover."
        for uid in manager_user_ids(conn):
            notify(conn, uid, f"❌ {staff['full_name']} said NO", f"{what} is UNCOVERED again.{hint}", f"#/cover?shift={shift['id']}")
        result["status"] = "declined"
    conn.commit()
    return result


def report_sick(conn, staff_id, d, shift_type, ward, reason, note_file, by_user) -> int:
    staff = conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone()
    if staff is None:
        raise ValueError("Staff member not found.")
    shift = _shift_on(conn, staff_id, d, shift_type)
    if shift is None:
        if ward not in WARDS:
            raise ValueError(f"{staff['full_name']} has no {SHIFT_LABEL.get(shift_type, shift_type)} on {d}. Choose the ward to create the empty shift.")
        sid = conn.execute("INSERT INTO shifts (date, shift_type, ward, role, staff_id, status, original_staff_id, created_at) "
                           "VALUES (?, ?, ?, ?, NULL, 'uncovered', ?, ?)",
                           (_d(d).isoformat(), shift_type, ward, staff["role"], staff_id, now_iso())).lastrowid
    else:
        sid = shift["id"]
        conn.execute("UPDATE cover_requests SET status = 'cancelled', responded_at = ? WHERE shift_id = ? AND status = 'pending'",
                     (now_iso(), sid))
        conn.execute("UPDATE shifts SET staff_id = NULL, status = 'uncovered', original_staff_id = ?, is_cover = 0 WHERE id = ?",
                     (staff_id, sid))
    conn.execute("INSERT INTO absences (staff_id, kind, date_from, date_to, shift_id, reason, note_file, reported_by, created_at) "
                 "VALUES (?, 'sick', ?, ?, ?, ?, ?, ?, ?)",
                 (staff_id, _d(d).isoformat(), _d(d).isoformat(), sid, reason, note_file, by_user["id"], now_iso()))
    n = sick_count_month(conn, staff_id, d)
    for uid in manager_user_ids(conn):
        if uid != by_user["id"]:
            notify(conn, uid, f"\U0001F912 {staff['full_name']} called in sick",
                   f"{SHIFT_LABEL.get(shift_type, shift_type)} {_when(d)} is UNCOVERED. Sick {n}x this month.", f"#/cover?shift={sid}")
    conn.commit()
    return sid


def dashboard(conn, today=None) -> dict:
    today = _d(today or date.today())
    t = today.isoformat()
    mon = monday(today)
    sun = mon + timedelta(days=6)
    sick_rows = conn.execute(
        "SELECT a.*, s.full_name, s.role FROM absences a JOIN staff s ON s.id = a.staff_id "
        "WHERE a.kind = 'sick' AND ? BETWEEN a.date_from AND a.date_to ORDER BY a.id", (t,)).fetchall()
    sick_today = []
    for a in sick_rows:
        sh = conn.execute("SELECT * FROM shifts WHERE id = ?", (a["shift_id"],)).fetchone() if a["shift_id"] else None
        sick_today.append({"absence_id": a["id"], "staff_id": a["staff_id"], "name": a["full_name"],
                           "role_label": ROLE_LABEL.get(a["role"], a["role"]), "reason": a["reason"], "has_note": bool(a["note_file"]),
                           "sick_this_month": sick_count_month(conn, a["staff_id"], today),
                           "shift": shift_json(conn, sh) if sh else None})
    uncovered = conn.execute("SELECT * FROM shifts WHERE status = 'uncovered' AND date >= ? ORDER BY date, shift_type", (t,)).fetchall()
    pending = conn.execute("SELECT * FROM shifts WHERE status = 'cover_pending' AND date >= ? ORDER BY date", (t,)).fetchall()
    covered_week = conn.execute("SELECT COUNT(*) FROM shifts WHERE is_cover = 1 AND status = 'covered' AND date BETWEEN ? AND ?",
                                (mon.isoformat(), sun.isoformat())).fetchone()[0]
    cost = conn.execute(
        "SELECT COALESCE(SUM(r.overtime_cost), 0) FROM cover_requests r JOIN shifts s ON s.id = r.shift_id "
        "WHERE r.status = 'accepted' AND s.date BETWEEN ? AND ?", (mon.isoformat(), sun.isoformat())).fetchone()[0]
    pending_cost = conn.execute(
        "SELECT COALESCE(SUM(r.overtime_cost), 0) FROM cover_requests r JOIN shifts s ON s.id = r.shift_id "
        "WHERE r.status = 'pending' AND s.date BETWEEN ? AND ?", (mon.isoformat(), sun.isoformat())).fetchone()[0]
    fairness = []
    for s in conn.execute("SELECT * FROM staff").fetchall():
        n = covers_recent(conn, s["id"], today)
        if n >= 3:
            fairness.append({"staff_id": s["id"], "name": s["full_name"], "covers": n,
                             "message": f"{s['full_name']} has covered {n} extra shifts this week - Risk of burnout",
                             "overtime_hours": n * SHIFT_HOURS,
                             "overtime_pay": n * overtime_cost(s)})
    frequent_sick = []
    for s in conn.execute("SELECT id, full_name FROM staff").fetchall():
        n = sick_count_month(conn, s["id"], today)
        if n >= 2:
            frequent_sick.append({"staff_id": s["id"], "name": s["full_name"], "count": n,
                                  "message": f"{s['full_name'].split(' ')[0]} has called sick {n} times this month"})
    on_shift_today = conn.execute(f"SELECT COUNT(*) FROM shifts WHERE date = ? AND status IN {ACTIVE}", (t,)).fetchone()[0]
    return {
        "date": t,
        "stats": {"sick_today": len(sick_today), "uncovered": len([u for u in uncovered if u["date"] == t]),
                  "uncovered_upcoming": len(uncovered), "covered_week": covered_week, "pending": len(pending),
                  "overtime_cost_week": cost, "overtime_pending": pending_cost, "on_shift_today": on_shift_today},
        "sick_today": sick_today,
        "uncovered": [shift_json(conn, u) for u in uncovered],
        "pending": [shift_json(conn, p) for p in pending],
        "fairness": sorted(fairness, key=lambda f: -f["covers"]),
        "frequent_sick": sorted(frequent_sick, key=lambda f: -f["count"]),
    }


def roster(conn, week_of, staff_id=None) -> dict:
    mon = monday(week_of)
    days = [(mon + timedelta(days=i)) for i in range(7)]
    sql = "SELECT * FROM shifts WHERE date BETWEEN ? AND ?"
    args = [days[0].isoformat(), days[-1].isoformat()]
    if staff_id:
        sql += " AND (staff_id = ? OR original_staff_id = ?)"
        args += [staff_id, staff_id]
    shifts = [shift_json(conn, s) for s in conn.execute(sql + " ORDER BY date, shift_type, ward", args).fetchall()]
    abs_sql = ("SELECT a.*, s.full_name, s.role FROM absences a JOIN staff s ON s.id = a.staff_id "
               "WHERE a.date_to >= ? AND a.date_from <= ?")
    abs_args = [days[0].isoformat(), days[-1].isoformat()]
    if staff_id:
        abs_sql += " AND a.staff_id = ?"
        abs_args.append(staff_id)
    absences = rows_to_list(conn.execute(abs_sql + " ORDER BY a.date_from", abs_args).fetchall())
    return {"week_start": mon.isoformat(), "days": [{"date": d.isoformat(), "label": d.strftime("%a"), "day": d.strftime("%d %b"),
                                                      "is_today": d == date.today()} for d in days],
            "wards": WARDS, "ward_info": WARD_INFO, "shift_types": ["day", "night"], "shift_time": SHIFT_TIME,
            "shifts": shifts, "absences": absences}


def staff_overview(conn, d=None) -> list:
    d = _d(d or date.today())
    out = []
    for row in conn.execute("SELECT * FROM staff ORDER BY role, full_name").fetchall():
        s = staff_dict(row)
        ab = absence_on(conn, s["id"], d)
        on = _shift_on(conn, s["id"], d)
        s["status_today"] = ("SICK" if ab and ab["kind"] == "sick" else "ON LEAVE" if ab else
                             f"ON {on['shift_type'].upper()} ({on['ward']})" if on else "OFF")
        s["hours_week"] = hours_in_week(conn, s["id"], d)
        s["covers_this_week"] = covers_recent(conn, s["id"], d)
        s["sick_this_month"] = sick_count_month(conn, s["id"], d)
        s["overtime_rate"] = int(s["hourly_rate"] * OVERTIME_MULTIPLIER)
        out.append(s)
    return out


# =================================================================== API
def _err(msg, code=400):
    return jsonify(error=msg), code


def _body():
    return request.get_json(silent=True) or {}


@bp.get("/meta")
@login_required()
def meta():
    return jsonify(wards=WARDS, ward_info=WARD_INFO, roles=ROLE_LABEL, shift_label=SHIFT_LABEL, shift_time=SHIFT_TIME,
                   qualifications=ALL_QUALIFICATIONS, requirements={f"{w}|{r}": required_quals(w, r) for w in WARDS for r in STAFF_ROLES},
                   slots=[{"ward": w, "shift_type": t, "role": r} for w, t, r in SLOTS], is_manager=is_manager(request.user),
                   overtime_multiplier=OVERTIME_MULTIPLIER, shift_hours=SHIFT_HOURS)


@bp.get("/dashboard")
@login_required(*MANAGER_ROLES)
def api_dashboard():
    return jsonify(dashboard(get_db()))


@bp.get("/staff")
@login_required()
def api_staff():
    db = get_db()
    if is_manager(request.user):
        return jsonify(staff=staff_overview(db))
    me = current_staff(db, request.user)
    return jsonify(staff=[s for s in staff_overview(db) if me and s["id"] == me["id"]])


@bp.post("/staff")
@login_required(*MANAGER_ROLES)
def api_add_staff():
    d = _body()
    if not (d.get("full_name") or "").strip() or d.get("role") not in STAFF_ROLES:
        return _err("Name and a valid role are required.")
    quals = [q for q in d.get("qualifications", []) if isinstance(q, str)]
    if ROLE_LICENCE[d["role"]] not in quals:
        quals.insert(0, ROLE_LICENCE[d["role"]])
    db = get_db()
    sid = db.execute(
        "INSERT INTO staff (full_name, phone, role, home_ward, qualifications, years_experience, location, distance_km, "
        "max_hours_week, hourly_rate, reliability, available_for_cover, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 80, 1, ?)",
        (d["full_name"].strip(), d.get("phone"), d["role"], d.get("home_ward"), dumps(quals), int(d.get("years_experience") or 0),
         d.get("location"), float(d.get("distance_km") or 5), int(d.get("max_hours_week") or 48), int(d.get("hourly_rate") or 500),
         now_iso())).lastrowid
    db.commit()
    return jsonify(id=sid)


@bp.put("/staff/<int:sid>")
@login_required()
def api_edit_staff(sid):
    db = get_db()
    row = db.execute("SELECT * FROM staff WHERE id = ?", (sid,)).fetchone()
    if row is None:
        return _err("Staff member not found.", 404)
    d = _body()
    if not is_manager(request.user):
        if row["user_id"] != request.user["id"]:
            return _err("You can only change your own availability.", 403)
        d = {k: v for k, v in d.items() if k == "available_for_cover"}
    fields = {"phone": str, "home_ward": str, "location": str, "years_experience": int, "distance_km": float,
              "max_hours_week": int, "hourly_rate": int, "available_for_cover": lambda v: 1 if v else 0}
    for key, conv in fields.items():
        if key in d:
            db.execute(f"UPDATE staff SET {key} = ? WHERE id = ?", (conv(d[key]), sid))
    if "qualifications" in d and is_manager(request.user):
        db.execute("UPDATE staff SET qualifications = ? WHERE id = ?", (dumps([q for q in d["qualifications"] if isinstance(q, str)]), sid))
    db.commit()
    return jsonify(staff=staff_dict(db.execute("SELECT * FROM staff WHERE id = ?", (sid,)).fetchone()))


@bp.get("/me")
@login_required()
def api_me():
    """Staff view: my shifts this week + next, my cover requests, my availability."""
    db = get_db()
    me = current_staff(db, request.user)
    if not me:
        return jsonify(staff=None, shifts=[], requests=[])
    today = date.today().isoformat()
    shifts = [shift_json(db, s) for s in db.execute(
        "SELECT * FROM shifts WHERE (staff_id = ? OR original_staff_id = ?) AND date >= ? ORDER BY date, shift_type LIMIT 30",
        (me["id"], me["id"], (date.today() - timedelta(days=1)).isoformat())).fetchall()]
    reqs = []
    for r in db.execute("SELECT * FROM cover_requests WHERE staff_id = ? ORDER BY id DESC LIMIT 20", (me["id"],)).fetchall():
        sh = db.execute("SELECT * FROM shifts WHERE id = ?", (r["shift_id"],)).fetchone()
        reqs.append({**row_to_dict(r), "shift": shift_json(db, sh) if sh else None})
    me["hours_week"] = hours_in_week(db, me["id"], today)
    me["sick_this_month"] = sick_count_month(db, me["id"])
    return jsonify(staff=me, shifts=shifts, requests=reqs)


@bp.get("/roster")
@login_required()
def api_roster():
    db = get_db()
    week = request.args.get("week") or date.today().isoformat()
    try:
        _d(week)
    except ValueError:
        return _err("Invalid week date.")
    if is_manager(request.user):
        return jsonify(roster(db, week))
    me = current_staff(db, request.user)
    if not me:
        return jsonify({**roster(db, week, staff_id=-1), "shifts": []})
    return jsonify(roster(db, week, staff_id=me["id"]))


def _validate_shift(d):
    try:
        day = _d(d.get("date"))
    except (TypeError, ValueError):
        return None, "Choose a valid date."
    if d.get("shift_type") not in SHIFT_LABEL or d.get("ward") not in WARDS or d.get("role") not in STAFF_ROLES:
        return None, "Choose the shift, ward and role."
    return day, None


@bp.post("/shifts")
@login_required(*MANAGER_ROLES)
def api_create_shift():
    d = _body()
    day, problem = _validate_shift(d)
    if problem:
        return _err(problem)
    db = get_db()
    staff_id = d.get("staff_id") or None
    if staff_id:
        if _shift_on(db, staff_id, day):
            return _err("That staff member already has a shift on this day.")
        if absence_on(db, staff_id, day):
            return _err("That staff member is sick / on leave that day.")
    sid = db.execute("INSERT INTO shifts (date, shift_type, ward, role, staff_id, status, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (day.isoformat(), d["shift_type"], d["ward"], d["role"], staff_id, "scheduled" if staff_id else "uncovered",
                      d.get("notes"), now_iso())).lastrowid
    db.commit()
    return jsonify(shift=shift_json(db, db.execute("SELECT * FROM shifts WHERE id = ?", (sid,)).fetchone()))


@bp.put("/shifts/<int:shift_id>")
@login_required(*MANAGER_ROLES)
def api_edit_shift(shift_id):
    db = get_db()
    sh = db.execute("SELECT * FROM shifts WHERE id = ?", (shift_id,)).fetchone()
    if sh is None:
        return _err("Shift not found.", 404)
    d = {**row_to_dict(sh), **_body()}
    day, problem = _validate_shift(d)
    if problem:
        return _err(problem)
    staff_id = d.get("staff_id") or None
    if staff_id and staff_id != sh["staff_id"]:
        other = _shift_on(db, staff_id, day)
        if other and other["id"] != shift_id:
            return _err("That staff member already has a shift on this day.")
    status = "scheduled" if staff_id else "uncovered"
    if staff_id and staff_id == sh["staff_id"]:
        status = sh["status"] if sh["status"] != "uncovered" else "scheduled"
    db.execute("UPDATE shifts SET date = ?, shift_type = ?, ward = ?, role = ?, staff_id = ?, status = ?, notes = ? WHERE id = ?",
               (day.isoformat(), d["shift_type"], d["ward"], d["role"], staff_id, status, d.get("notes"), shift_id))
    db.commit()
    return jsonify(shift=shift_json(db, db.execute("SELECT * FROM shifts WHERE id = ?", (shift_id,)).fetchone()))


@bp.delete("/shifts/<int:shift_id>")
@login_required(*MANAGER_ROLES)
def api_delete_shift(shift_id):
    db = get_db()
    db.execute("DELETE FROM cover_requests WHERE shift_id = ?", (shift_id,))
    db.execute("DELETE FROM shifts WHERE id = ?", (shift_id,))
    db.commit()
    return jsonify(ok=True)


@bp.post("/sick")
@login_required()
def api_sick():
    """'Staff Called Sick'. Managers can report anyone; staff can report themselves."""
    db = get_db()
    form = request.form if request.form else _body()
    try:
        staff_id = int(form.get("staff_id") or 0)
    except ValueError:
        staff_id = 0
    if not is_manager(request.user):
        me = current_staff(db, request.user)
        if not me:
            return _err("Your login is not linked to a staff record.", 403)
        staff_id = me["id"]
    if not staff_id:
        return _err("Choose the staff member.")
    try:
        day = _d(form.get("date") or date.today().isoformat())
    except ValueError:
        return _err("Choose a valid date.")
    shift_type = form.get("shift_type")
    if shift_type not in SHIFT_LABEL:
        return _err("Choose Day or Night shift.")
    note_file = None
    f = request.files.get("note")
    if f and f.filename:
        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in (".jpg", ".jpeg", ".png", ".pdf", ".webp"):
            return _err("Doctor's note must be a photo or PDF.")
        folder = config.UPLOAD_DIR / "sick_notes"
        folder.mkdir(parents=True, exist_ok=True)
        note_file = f"{uuid.uuid4().hex}{ext}"
        f.save(folder / note_file)
    try:
        sid = report_sick(db, staff_id, day, shift_type, form.get("ward"), (form.get("reason") or "").strip(), note_file, request.user)
    except ValueError as e:
        return _err(str(e))
    return jsonify(shift_id=sid, sick_this_month=sick_count_month(db, staff_id, day))


@bp.get("/absences/<int:aid>/note")
@login_required()
def api_sick_note(aid):
    db = get_db()
    a = db.execute("SELECT a.*, s.user_id FROM absences a JOIN staff s ON s.id = a.staff_id WHERE a.id = ?", (aid,)).fetchone()
    if a is None or not a["note_file"]:
        return _err("No note.", 404)
    if not is_manager(request.user) and a["user_id"] != request.user["id"]:
        return _err("Not allowed.", 403)
    return send_file(config.UPLOAD_DIR / "sick_notes" / a["note_file"])


@bp.get("/sick-history")
@login_required()
def api_sick_history():
    db = get_db()
    sql = ("SELECT a.*, s.full_name FROM absences a JOIN staff s ON s.id = a.staff_id WHERE a.kind = 'sick'")
    args = []
    if not is_manager(request.user):
        me = current_staff(db, request.user)
        sql += " AND a.staff_id = ?"
        args.append(me["id"] if me else -1)
    elif request.args.get("staff_id"):
        sql += " AND a.staff_id = ?"
        args.append(request.args["staff_id"])
    rows = rows_to_list(db.execute(sql + " ORDER BY a.date_from DESC LIMIT 200", args).fetchall())
    for r in rows:
        r["has_note"] = bool(r.pop("note_file", None))
    return jsonify(history=rows)


@bp.get("/cover/<int:shift_id>")
@login_required(*MANAGER_ROLES)
def api_find_cover(shift_id):
    try:
        return jsonify(find_cover(get_db(), shift_id))
    except ValueError as e:
        return _err(str(e), 404)


@bp.post("/cover/<int:shift_id>/assign")
@login_required(*MANAGER_ROLES)
def api_assign(shift_id):
    d = _body()
    try:
        return jsonify(assign_cover(get_db(), shift_id, int(d.get("staff_id") or 0), request.user, bool(d.get("override"))))
    except ValueError as e:
        return _err(str(e))


@bp.post("/requests/<int:request_id>/respond")
@login_required()
def api_respond(request_id):
    answer = (_body().get("answer") or "").lower()
    if answer not in ("yes", "no"):
        return _err("Answer YES or NO.")
    try:
        return jsonify(respond(get_db(), request_id, answer, request.user))
    except PermissionError as e:
        return _err(str(e), 403)
    except ValueError as e:
        return _err(str(e))


# ------------------------------------------------------------------ notifications (whole app)
@nbp.get("")
@login_required()
def list_notifications():
    db = get_db()
    rows = rows_to_list(db.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 30",
                                   (request.user["id"],)).fetchall())
    unread = db.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (request.user["id"],)).fetchone()[0]
    return jsonify(notifications=rows, unread=unread)


@nbp.post("/read")
@login_required()
def read_notifications():
    db = get_db()
    db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (request.user["id"],))
    db.commit()
    return jsonify(ok=True)
