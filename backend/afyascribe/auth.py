"""
Multi-user login and access control.

Roles:
  doctor            - records visits, sees ONLY their own encounters/templates/tasks
  nurse             - same as doctor (can start visits / intake)
  clinical_officer  - same as doctor
  pharmacist        - sees the Pharmacy Queue and marks prescriptions dispensed
  lab_tech          - laboratory staff (Module 2: own shifts + cover requests)
  manager           - Module 2: sees ALL staff, roster, sick cases, assigns cover
  admin             - can create users and see everything
All staff roles see their own shifts and cover requests (Module 2).
"""
from functools import wraps

from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db, now_iso, row_to_dict

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

ROLES = ("doctor", "nurse", "clinical_officer", "pharmacist", "lab_tech", "manager", "admin")
CLINICAL_ROLES = ("doctor", "nurse", "clinical_officer", "admin")   # can record visits (Module 1)
MANAGER_ROLES = ("manager", "admin")                                # can manage the roster (Module 2)


def public_user(row) -> dict:
    u = row_to_dict(row)
    if u:
        u.pop("password_hash", None)
    return u


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def login_required(*roles):
    """@login_required() for any user, @login_required('pharmacist','admin') to restrict."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if user is None:
                return jsonify(error="Please log in."), 401
            if roles and user["role"] not in roles:
                return jsonify(error="You do not have access to this page."), 403
            request.user = user
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def create_user(db, username, password, full_name, role="doctor", email=None):
    if role not in ROLES:
        raise ValueError(f"Role must be one of {ROLES}")
    cur = db.execute(
        "INSERT INTO users (username, password_hash, full_name, role, email, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (username.strip().lower(), generate_password_hash(password), full_name.strip(), role, email, now_iso()),
    )
    db.commit()
    return cur.lastrowid


@bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        return jsonify(error="Wrong username or password."), 401
    session.clear()
    session["user_id"] = user["id"]
    session.permanent = True
    return jsonify(user=public_user(user))


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/me")
def me():
    user = current_user()
    if user is None:
        return jsonify(user=None)
    return jsonify(user=public_user(user))


@bp.get("/users")
@login_required("admin")
def list_users():
    rows = get_db().execute("SELECT * FROM users ORDER BY role, full_name").fetchall()
    return jsonify(users=[public_user(r) for r in rows])


@bp.post("/users")
@login_required("admin")
def add_user():
    data = request.get_json(silent=True) or {}
    for field in ("username", "password", "full_name", "role"):
        if not data.get(field):
            return jsonify(error=f"'{field}' is required."), 400
    if len(data["password"]) < 6:
        return jsonify(error="Password must be at least 6 characters."), 400
    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE username = ?", (data["username"].strip().lower(),)).fetchone():
        return jsonify(error="That username is taken."), 400
    try:
        uid = create_user(db, data["username"], data["password"], data["full_name"], data["role"], data.get("email"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    return jsonify(id=uid)


@bp.post("/password")
@login_required()
def change_password():
    data = request.get_json(silent=True) or {}
    user = request.user
    if not check_password_hash(user["password_hash"], data.get("current", "")):
        return jsonify(error="Current password is wrong."), 400
    new = data.get("new", "")
    if len(new) < 6:
        return jsonify(error="New password must be at least 6 characters."), 400
    db = get_db()
    db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new), user["id"]))
    db.commit()
    return jsonify(ok=True)


@bp.post("/preferences")
@login_required()
def preferences():
    data = request.get_json(silent=True) or {}
    db = get_db()
    if "note_language" in data:
        db.execute("UPDATE users SET note_language = ? WHERE id = ?", (data["note_language"], request.user["id"]))
    if "default_template_id" in data:
        db.execute("UPDATE users SET default_template_id = ? WHERE id = ?",
                   (data["default_template_id"] or None, request.user["id"]))
    if "email" in data:
        db.execute("UPDATE users SET email = ? WHERE id = ?", (data["email"], request.user["id"]))
    db.commit()
    return jsonify(user=public_user(db.execute("SELECT * FROM users WHERE id = ?", (request.user["id"],)).fetchone()))
