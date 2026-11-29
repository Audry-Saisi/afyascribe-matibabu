"""
Module 2 demo data: 30 fake Kenyan staff, this week's roster, 3 sick cases for TODAY.

    python seed_staff.py          # create it (only if there are no staff yet)
    python seed_staff.py --reset  # rebuild ONLY the staffing data for the current week
                                  # (Module 1 patients and visit notes are NOT touched)

Run --reset on another day to get a fresh demo for "today".
Logins: manager / demo1234, and every staff member as firstname.lastname / demo1234
(e.g. wanjiru.kamau, faith.chebet, kevin.otieno).
"""
import sys

from afyascribe import db
from afyascribe.staffing_seed import seed_staffing


def main():
    db.init_db()
    conn = db.connect()
    created = seed_staffing(conn, reset="--reset" in sys.argv)
    n = conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0]
    shifts = conn.execute("SELECT COUNT(*) FROM shifts").fetchone()[0]
    sick = conn.execute("SELECT COUNT(*) FROM shifts WHERE status = 'uncovered'").fetchone()[0]
    conn.close()
    if created:
        print(f"Created {n} staff, {shifts} shifts this week, {sick} uncovered (sick) shift(s) today.")
        print("Log in as  manager / demo1234  to manage cover, or as a staff member e.g.  faith.chebet / demo1234")
    else:
        print(f"Staff already exist ({n}). Use  python seed_staff.py --reset  to rebuild this week's demo.")


if __name__ == "__main__":
    main()
