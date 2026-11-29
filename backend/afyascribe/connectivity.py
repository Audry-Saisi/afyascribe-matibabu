"""
ONLINE / OFFLINE detection + AUTO-SYNC.

AfyaScribe always saves to the local SQLite database first, so it works with no
Wi-Fi or internet at all. This module:
  * checks every ~30 s whether the internet (the Claude API) is reachable;
  * while offline, new drafts are made by the offline rules engine and marked
    "ai_refresh_pending";
  * when the internet comes back, those drafts are AUTOMATICALLY re-generated with
    Claude ("synced") - but only if the doctor has not edited or approved them yet,
    so no clinician work is ever overwritten.
Patient data is never uploaded to any cloud database - "sync" means upgrading
offline drafts with the AI.
"""
import logging
import socket
import threading
import time

from . import config
from .db import connect, now_iso

log = logging.getLogger(__name__)

_state = {"internet": None, "checked": 0.0, "last_sync_at": None, "last_sync_count": 0, "pending": 0}
_lock = threading.Lock()
_started = False


def _probe() -> bool:
    try:
        with socket.create_connection(("api.anthropic.com", 443), timeout=2.5):
            return True
    except OSError:
        return False


def internet_ok(max_age: float = 30.0) -> bool:
    with _lock:
        fresh = time.time() - _state["checked"] < max_age and _state["internet"] is not None
        if fresh:
            return _state["internet"]
    ok = _probe()
    with _lock:
        _state.update(internet=ok, checked=time.time())
    return ok


def ai_configured() -> bool:
    return not config.OFFLINE_MODE


def status() -> dict:
    online = internet_ok()
    with _lock:
        return {
            "internet": online,
            "ai_configured": ai_configured(),
            "ai_available": ai_configured() and online,
            "pending_ai_sync": _state["pending"],
            "last_sync_at": _state["last_sync_at"],
            "last_sync_count": _state["last_sync_count"],
        }


def sync_once(limit: int = 3) -> int:
    """Re-generate offline drafts with Claude now that we are online. Returns how many were synced."""
    if not ai_configured():
        return 0
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id FROM encounters WHERE ai_refresh_pending = 1 AND status = 'draft' "
            "AND (final_note_json = draft_note_json) ORDER BY id LIMIT ?", (limit,)).fetchall()
        pending = conn.execute("SELECT COUNT(*) FROM encounters WHERE ai_refresh_pending = 1 AND status = 'draft'").fetchone()[0]
        with _lock:
            _state["pending"] = pending
        if not rows or not internet_ok(max_age=0):
            return 0
        from . import pipeline  # local import avoids a cycle
        done = 0
        for r in rows:
            conn.execute("UPDATE encounters SET status = 'processing', ai_refresh_pending = 0 WHERE id = ?", (r["id"],))
            conn.commit()
            pipeline.run_pipeline(r["id"], f"sync-{r['id']}-{now_iso()}")
            done += 1
        with _lock:
            _state.update(last_sync_at=now_iso(), last_sync_count=done, pending=max(0, pending - done))
        log.info("Auto-sync: re-generated %s offline draft(s) with Claude.", done)
        return done
    finally:
        conn.close()


def _loop():
    while True:
        try:
            internet_ok(max_age=0)
            sync_once()
        except Exception as e:  # noqa: BLE001
            log.error("Sync check failed: %s", e)
        time.sleep(30)


def start():
    global _started
    if not _started:
        _started = True
        threading.Thread(target=_loop, daemon=True, name="connectivity").start()
