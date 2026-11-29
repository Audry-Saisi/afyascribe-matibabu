"""
Demo data for Module 2 (Cover For A Missed Shift) - all FAKE (Python Faker, en_KE).

Creates 30 staff (doctors, clinical officers, nurses, pharmacists, lab techs), a
roster for THIS week (Mon-Sun), 2 staff on leave, past cover history (one nurse
covering a lot -> burnout warning), and 3 sick cases TODAY:
  1. Nurse Wanjiru Kamau - Ward 3 (ICU) Night        -> needs an ICU-trained nurse
  2. Pharmacist Esther Wambui - Pharmacy Day         -> needs a Pharmacy License
  3. Lab tech Moses Kiplagat - Lab Night             -> needs a Lab License
For each case at least 2 fully-qualified staff are free, plus one unqualified person
who is free and must NOT be suggested, and (for ICU) one qualified nurse who is free
but already at max hours (shows Step 3).

Every staff member gets a login: firstname.lastname / demo1234 (manager: manager / demo1234).
"""
import random
from datetime import date, timedelta

from faker import Faker
from werkzeug.security import generate_password_hash

from .db import dumps, now_iso
from .staffing import ROLE_LICENCE, SHIFT_HOURS, SLOTS, overtime_cost, required_quals

PASSWORD = "demo1234"
AREAS = [("Kilimani", 3), ("Upper Hill", 2), ("Kibera", 5), ("South B", 6), ("Westlands", 7), ("Embakasi", 12),
         ("Kasarani", 14), ("Rongai", 18), ("Kikuyu", 21), ("Ruaka", 11), ("Kitengela", 26), ("Githurai", 16),
         ("Lavington", 6), ("Donholm", 10), ("Ngong", 23)]
RATE = {"nurse": 450, "clinical_officer": 550, "doctor": 1200, "pharmacist": 800, "lab_tech": 500}


def _phone():
    return "07" + "".join(random.choices("0123456789", k=8))


def _username(name):
    parts = [p for p in name.lower().replace(".", "").replace("'", "").split() if p not in ("dr", "nurse", "pharm")]
    return f"{parts[0]}.{parts[-1]}"


def _get_or_create_user(conn, username, full_name, role):
    row = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if row:
        return row["id"]
    return conn.execute(
        "INSERT INTO users (username, password_hash, full_name, role, email, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (username, generate_password_hash(PASSWORD), full_name, role, f"{username}@matibabu.local", now_iso())).lastrowid


def reset_staffing(conn):
    for t in ("cover_requests", "absences", "shifts", "staff"):
        conn.execute(f"DELETE FROM {t}")
    conn.execute("DELETE FROM notifications WHERE link LIKE '#/cover%'")
    conn.execute("DELETE FROM sms_messages WHERE staff_id IS NOT NULL")
    conn.commit()


def seed_staffing(conn, reset=False, today=None):
    if reset:
        reset_staffing(conn)
    if conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0]:
        return False
    random.seed(7)
    Faker.seed(7)
    fake = Faker("en_KE")
    today = today or date.today()
    mon = today - timedelta(days=today.weekday())
    days = [mon + timedelta(days=i) for i in range(7)]
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)

    def faker_name(sex=None):
        sex = sex or random.choice("FM")
        first = fake.first_name_female() if sex == "F" else fake.first_name_male()
        return f"{first} {fake.last_name()}"

    # (key, name, role, home_ward, extra quals, years, area index, max hours, reliability, existing username)
    people = [
        ("doc1", "Dr. Grace Wanjiku", "doctor", "Ward 3", ["BLS/ACLS"], 9, 1, 48, 90, "dr.wanjiku"),
        ("doc2", "Dr. Brian Otieno", "doctor", "Ward 3", ["ICU Trained", "BLS/ACLS"], 12, 6, 48, 86, "dr.otieno"),
        ("doc3", "Dr. " + faker_name(), "doctor", "Ward 3", [], 5, 4, 48, 80, None),
        ("doc4", "Dr. " + faker_name(), "doctor", "Ward 3", ["BLS/ACLS"], 15, 12, 48, 78, None),      # on leave
        ("co1", faker_name(), "clinical_officer", "Ward 1", ["HIV Care Certified"], 6, 2, 48, 84, None),
        ("co2", faker_name(), "clinical_officer", "Ward 1", [], 3, 9, 48, 76, None),
        ("co3", faker_name(), "clinical_officer", "Ward 1", ["BLS/ACLS"], 8, 5, 48, 88, None),
        ("co4", faker_name(), "clinical_officer", "Ward 2", [], 2, 13, 48, 72, None),                 # on leave
        ("wanjiru", "Wanjiru Kamau", "nurse", "Ward 3", ["BSN", "ICU Trained"], 7, 7, 48, 74, None),  # SICK today
        ("icu1", "Faith Chebet", "nurse", "Ward 3", ["BSN", "ICU Trained", "BLS/ACLS"], 8, 1, 48, 92, None),
        ("icu2", "Peter Kiprotich", "nurse", "Ward 3", ["ICU Trained"], 5, 13, 48, 85, None),
        ("icu3", "Lucy Nyambura", "nurse", "Ward 3", ["ICU Trained"], 10, 0, 36, 88, None),          # at max hours
        ("icu4", "Samuel Mwangi", "nurse", "Ward 3", ["BSN", "ICU Trained"], 6, 5, 48, 81, None),
        ("mercy", "Nurse Mercy Akinyi", "nurse", "Ward 3", ["ICU Trained", "Midwifery (KRCHN)"], 4, 3, 48, 83, "nurse.akinyi"),
        ("paed1", faker_name("F"), "nurse", "Ward 2", ["Paediatric Nurse"], 6, 4, 48, 82, None),
        ("paed2", faker_name("F"), "nurse", "Ward 2", ["Paediatric Nurse", "BSN"], 9, 10, 48, 87, None),
        ("paed3", faker_name("M"), "nurse", "Ward 2", ["Paediatric Nurse"], 3, 11, 48, 79, None),
        ("paed4", faker_name("F"), "nurse", "Ward 2", ["Paediatric Nurse", "Midwifery (KRCHN)"], 11, 8, 48, 90, None),
        ("kevin", "Kevin Otieno", "nurse", "Ward 1", ["BSN"], 4, 6, 60, 95, None),                  # covers a lot
        ("john", "John Kariuki", "nurse", "Ward 1", ["BSN"], 3, 0, 48, 80, None),                   # NOT ICU trained
        ("gen1", faker_name("F"), "nurse", "Ward 1", [], 2, 9, 60, 75, None),
        ("gen2", faker_name("M"), "nurse", "Ward 1", ["Theatre Trained"], 5, 14, 60, 77, None),
        ("ph_sick", "Esther Wambui", "pharmacist", "Pharmacy", [], 6, 7, 60, 80, None),             # SICK today
        ("ph1", "Pharm. Daniel Mutua", "pharmacist", "Pharmacy", [], 8, 4, 60, 89, "pharm.mutua"),
        ("ph2", "Ali Hassan", "pharmacist", "Pharmacy", [], 4, 11, 60, 84, None),
        ("ph4", "Joyce Moraa", "pharmacist", "Pharmacy", [], 10, 2, 60, 86, None),
        ("lab_sick", "Moses Kiplagat", "lab_tech", "Lab", [], 5, 12, 60, 78, None),                 # SICK today
        ("lab1", "Agnes Atieno", "lab_tech", "Lab", [], 7, 1, 60, 91, None),
        ("lab2", "Collins Wekesa", "lab_tech", "Lab", [], 3, 9, 60, 82, None),
        ("lab4", "Ruth Njoki", "lab_tech", "Lab", [], 9, 5, 60, 85, None),
    ]
    assert len(people) == 30
    ids, staff = {}, {}
    for key, name, role, ward, extra, years, area, maxh, rel, uname in people:
        username = uname or _username(name)
        uid = _get_or_create_user(conn, username, name, role)
        quals = [ROLE_LICENCE[role]] + extra
        loc, km = AREAS[area]
        rate = RATE[role] + 25 * min(years, 10)
        sid = conn.execute(
            "INSERT INTO staff (user_id, full_name, phone, role, home_ward, qualifications, years_experience, location, distance_km, "
            "max_hours_week, hourly_rate, reliability, available_for_cover, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (uid, name, _phone(), role, ward, dumps(quals), years, loc, km, maxh, rate, rel, now_iso())).lastrowid
        ids[key] = sid
        staff[sid] = {"key": key, "role": role, "quals": quals, "max": maxh, "ward": ward, "rate": rate, "name": name}
    _get_or_create_user(conn, "manager", "Jane Njeri (Nursing Manager)", "manager")

    # leave for the whole week
    for key, reason in (("doc4", "Annual leave"), ("co4", "Maternity leave")):
        conn.execute("INSERT INTO absences (staff_id, kind, date_from, date_to, reason, created_at) VALUES (?, 'leave', ?, ?, ?, ?)",
                     (ids[key], days[0].isoformat(), days[-1].isoformat(), reason, now_iso()))
    on_leave = {ids["doc4"], ids["co4"]}

    # ------------------------------------------------------------------ build the week
    assigned = {}            # (date, shift_type, ward, role) -> staff_id
    works = {}               # (staff_id, date) -> shift_type
    count = {sid: 0 for sid in staff}
    cap = {sid: s["max"] // SHIFT_HOURS for sid, s in staff.items()}
    cap.update({ids["icu1"]: 2, ids["icu2"]: 2, ids["john"]: 2, ids["ph1"]: 3, ids["ph2"]: 2,
                ids["lab1"]: 3, ids["lab2"]: 2, ids["kevin"]: 1})
    blocked = {}             # staff_id -> set of (date, shift_type|None) they must stay free
    cover_keys = {"icu1": "night", "icu2": "night", "john": "night", "ph1": "day", "ph2": "day", "lab1": "night", "lab2": "night"}
    for key, kind in cover_keys.items():
        b = blocked.setdefault(ids[key], set())
        b.add((today, None))
        b.add((yesterday, "night") if kind == "day" else (tomorrow, "day"))
    kevin_days = [d for d in (today - timedelta(days=i) for i in range(1, 7))][:4]
    for d in kevin_days:
        blocked.setdefault(ids["kevin"], set()).add((d, None))
    blocked.setdefault(ids["icu3"], set()).update({(today, None), (tomorrow, None)})

    def place(d, stype, ward, role, sid):
        assigned[(d, stype, ward, role)] = sid
        works[(sid, d)] = stype
        count[sid] += 1

    # forced shifts
    place(today, "night", "Ward 3", "nurse", ids["wanjiru"])
    place(today, "day", "Pharmacy", "pharmacist", ids["ph_sick"])
    place(today, "night", "Pharmacy", "pharmacist", ids["ph4"])
    place(today, "night", "Lab", "lab_tech", ids["lab_sick"])
    place(today, "day", "Lab", "lab_tech", ids["lab4"])
    icu3_days = [d for d in days if d not in (today, tomorrow) and (d - timedelta(days=1), "night") not in ()][:3]
    for d in icu3_days:
        place(d, "day", "Ward 3", "nurse", ids["icu3"])
    cap[ids["icu3"]] = 3

    def eligible(sid, d, stype, ward, role):
        s = staff[sid]
        if s["role"] != role or any(q not in s["quals"] for q in required_quals(ward, role)):
            return False
        if sid in on_leave or (sid, d) in works or count[sid] >= cap[sid]:
            return False
        if stype == "day" and works.get((sid, d - timedelta(days=1))) == "night":
            return False
        if stype == "night" and works.get((sid, d + timedelta(days=1))) == "day":
            return False
        for bd, bt in blocked.get(sid, ()):
            if bd == d and (bt is None or bt == stype):
                return False
        return True

    for d in days:
        for stype in ("day", "night"):
            for ward, st, role in SLOTS:
                if st != stype or (d, stype, ward, role) in assigned:
                    continue
                pool = [sid for sid in staff if eligible(sid, d, stype, ward, role)]
                if not pool:
                    continue
                pool.sort(key=lambda sid: (count[sid], staff[sid]["ward"] != ward, random.random()))
                place(d, stype, ward, role, pool[0])

    shift_ids = {}
    for (d, stype, ward, role), sid in assigned.items():
        shift_ids[(d, stype, ward, role)] = conn.execute(
            "INSERT INTO shifts (date, shift_type, ward, role, staff_id, status, created_at) VALUES (?, ?, ?, ?, ?, 'scheduled', ?)",
            (d.isoformat(), stype, ward, role, sid, now_iso())).lastrowid
    for d in days:                       # any slot nobody could fill stays visible as UNCOVERED
        for ward, stype, role in SLOTS:
            if (d, stype, ward, role) not in assigned:
                conn.execute("INSERT INTO shifts (date, shift_type, ward, role, staff_id, status, created_at) VALUES (?, ?, ?, ?, NULL, 'uncovered', ?)",
                             (d.isoformat(), stype, ward, role, now_iso()))

    # ------------------------------------------------------------------ past cover history (Kevin -> burnout warning)
    manager_id = conn.execute("SELECT id FROM users WHERE username = 'manager'").fetchone()[0]
    reasons = ["Fever", "Malaria", "Back pain", "Stomach upset"]
    for i, d in enumerate(kevin_days):
        key = (d, "night", "Ward 1", "nurse")
        if key in shift_ids and d >= mon:
            shid, orig = shift_ids[key], assigned[key]
            conn.execute("UPDATE shifts SET staff_id = ?, original_staff_id = ?, is_cover = 1, status = 'covered' WHERE id = ?",
                         (ids["kevin"], orig, shid))
        else:
            orig = ids["gen1"] if i % 2 else ids["gen2"]
            shid = conn.execute("INSERT INTO shifts (date, shift_type, ward, role, staff_id, status, original_staff_id, is_cover, created_at) "
                                "VALUES (?, 'night', 'Ward 1', 'nurse', ?, 'covered', ?, 1, ?)",
                                (d.isoformat(), ids["kevin"], orig, now_iso())).lastrowid
        conn.execute("INSERT INTO absences (staff_id, kind, date_from, date_to, shift_id, reason, reported_by, created_at) "
                     "VALUES (?, 'sick', ?, ?, ?, ?, ?, ?)", (orig, d.isoformat(), d.isoformat(), shid, reasons[i % 4], manager_id, now_iso()))
        conn.execute("INSERT INTO cover_requests (shift_id, staff_id, status, sms_text, match_score, overtime_cost, requested_by, created_at, responded_at) "
                     "VALUES (?, ?, 'accepted', ?, 95, ?, ?, ?, ?)",
                     (shid, ids["kevin"], "Demo cover request", overtime_cost({"hourly_rate": staff[ids["kevin"]]["rate"]}),
                      manager_id, now_iso(), now_iso()))
    # one more covered shift earlier this week (pharmacy)
    for d in days:
        key = (d, "night", "Pharmacy", "pharmacist")
        if d < today and key in shift_ids and assigned[key] != ids["ph4"] and (ids["ph4"], d) not in works \
                and works.get((ids["ph4"], d + timedelta(days=1))) != "day":
            shid, orig = shift_ids[key], assigned[key]
            conn.execute("UPDATE shifts SET staff_id = ?, original_staff_id = ?, is_cover = 1, status = 'covered' WHERE id = ?", (ids["ph4"], orig, shid))
            conn.execute("INSERT INTO absences (staff_id, kind, date_from, date_to, shift_id, reason, reported_by, created_at) "
                         "VALUES (?, 'sick', ?, ?, ?, 'Flu', ?, ?)", (orig, d.isoformat(), d.isoformat(), shid, manager_id, now_iso()))
            conn.execute("INSERT INTO cover_requests (shift_id, staff_id, status, sms_text, match_score, overtime_cost, requested_by, created_at, responded_at) "
                         "VALUES (?, ?, 'accepted', 'Demo cover request', 91, ?, ?, ?, ?)",
                         (shid, ids["ph4"], overtime_cost({"hourly_rate": staff[ids["ph4"]]["rate"]}), manager_id, now_iso(), now_iso()))
            break

    # ------------------------------------------------------------------ Wanjiru's earlier sick days this month
    month_start = today.replace(day=1)
    for back, reason in ((8, "Migraine"), (15, "Fever")):
        d = max(month_start, today - timedelta(days=back))
        if d < today:
            conn.execute("INSERT INTO absences (staff_id, kind, date_from, date_to, reason, reported_by, created_at) VALUES (?, 'sick', ?, ?, ?, ?, ?)",
                         (ids["wanjiru"], d.isoformat(), d.isoformat(), reason, manager_id, now_iso()))

    # ------------------------------------------------------------------ TODAY's 3 sick cases
    for key, stype, ward, role, reason in (
            ("wanjiru", "night", "Ward 3", "nurse", "Fever and vomiting - cannot come for night shift"),
            ("ph_sick", "day", "Pharmacy", "pharmacist", "Malaria - doctor's note to follow"),
            ("lab_sick", "night", "Lab", "lab_tech", "Severe back pain")):
        shid = shift_ids[(today, stype, ward, role)]
        conn.execute("UPDATE shifts SET staff_id = NULL, status = 'uncovered', original_staff_id = ? WHERE id = ?", (ids[key], shid))
        conn.execute("INSERT INTO absences (staff_id, kind, date_from, date_to, shift_id, reason, reported_by, created_at) VALUES (?, 'sick', ?, ?, ?, ?, ?, ?)",
                     (ids[key], today.isoformat(), today.isoformat(), shid, reason, manager_id, now_iso()))
    conn.commit()
    return True
