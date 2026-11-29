"""
AfyaScribe - AI Visit Notes Assistant for Kenyan hospitals.
Adapted from ClinNote AI (https://github.com/Guembri01/clinnote-ai, MIT License).
"""
import logging
import mimetypes
import re
from datetime import timedelta

from flask import Flask, jsonify, request, send_from_directory

# VS Code "Live Server" serves the pages on port 5500-5599; allow it to call this API.
LIVE_SERVER_ORIGIN = re.compile(r"^https?://[^/]+:55\d\d$")

from . import config, db, reminders


def create_app() -> Flask:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Windows sometimes maps .js to text/plain in the registry, which breaks JavaScript modules.
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    mimetypes.add_type("image/svg+xml", ".svg")
    mimetypes.add_type("application/manifest+json", ".json")
    app = Flask(__name__, static_folder=None)
    app.config.update(
        SECRET_KEY=config.SECRET_KEY,
        MAX_CONTENT_LENGTH=60 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        JSON_SORT_KEYS=False,
    )

    db.init_db()
    with app.app_context():
        from .templates_lib import seed_builtin_templates
        seed_builtin_templates(db.get_db())
        _backfill(db.get_db())
        # Module 2: create the demo staff + roster the first time (existing data is kept)
        from .staffing_seed import seed_staffing
        if seed_staffing(db.get_db()):
            logging.getLogger(__name__).info("Module 2: created demo staff, roster and today's sick cases.")
        db.close_db()

    from .api import bp as api_bp
    from .auth import bp as auth_bp
    from .staffing import bp as staffing_bp, nbp as notifications_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(staffing_bp)
    app.register_blueprint(notifications_bp)

    @app.before_request
    def cors_preflight():
        origin = request.headers.get("Origin", "")
        if request.method == "OPTIONS" and LIVE_SERVER_ORIGIN.match(origin):
            return app.response_class(status=204)

    @app.after_request
    def cors_headers(resp):
        origin = request.headers.get("Origin", "")
        if LIVE_SERVER_ORIGIN.match(origin):
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Access-Control-Allow-Credentials"] = "true"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            resp.headers["Vary"] = "Origin"
        return resp
    app.teardown_appcontext(db.close_db)

    # ---- serve the JavaScript frontend (same origin = simple cookies, works on phone too)
    @app.get("/")
    def index():
        return send_from_directory(config.FRONTEND_DIR, "index.html")

    @app.get("/<path:path>")
    def static_files(path):
        if path.startswith("api/"):
            return jsonify(error="Not found"), 404
        full = config.FRONTEND_DIR / path
        if full.is_file():
            return send_from_directory(config.FRONTEND_DIR, path)
        return send_from_directory(config.FRONTEND_DIR, "index.html")

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "microphone=(self), camera=(self)"
        if resp.mimetype in ("application/json", "text/html"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify(error="File too large (max 60 MB)."), 413

    reminders.start()
    from . import connectivity
    connectivity.start()
    return app


def _backfill(conn):
    """Give older records the newer fields: triage score for every visit, QR code for every patient."""
    from . import extras, triage
    rows = conn.execute("SELECT id, raw_transcript FROM encounters WHERE triage_level IS NULL").fetchall()
    for r in rows:
        t = triage.assess(r["raw_transcript"] or "")
        conn.execute("UPDATE encounters SET triage_level = ?, triage_json = ? WHERE id = ?",
                     (t["level"], db.dumps(t), r["id"]))
    for r in conn.execute("SELECT id FROM patients WHERE qr_token IS NULL").fetchall():
        conn.execute("UPDATE patients SET qr_token = ? WHERE id = ?", (extras.new_qr_token(), r["id"]))
    conn.commit()
    if rows:
        logging.getLogger(__name__).info("Backfilled triage for %s visit(s).", len(rows))
