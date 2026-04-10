"""
web/app.py — Flask review dashboard
Run standalone: python web/app.py
Or via main.py --web
"""

import sys
import os
import threading
import yaml

# Allow imports from parent Bot/ directory
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, render_template, request, jsonify
from db import (
    get_candidates_by_status, approve, reject,
    get_stats, get_today_post_count, init_db
)

app = Flask(__name__)
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot.db")

# ── Helpers ──────────────────────────────────────────────

def _time_ago(ts_str):
    """Convert ISO timestamp string to human-readable 'X hours ago'."""
    if not ts_str:
        return "unknown"
    from datetime import datetime
    try:
        ts = datetime.fromisoformat(str(ts_str).replace(" ", "T"))
        diff = datetime.now() - ts
        secs = int(diff.total_seconds())
        if secs < 3600:
            return f"{secs // 60}m ago"
        if secs < 86400:
            return f"{secs // 3600}h ago"
        return f"{secs // 86400}d ago"
    except Exception:
        return str(ts_str)[:16]


def _enrich(candidates):
    for c in candidates:
        c["time_ago"] = _time_ago(c.get("created_at"))
        c["body_excerpt"] = (c.get("body") or "")[:200]
    return candidates


# ── Routes ───────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("queue.html",
                           candidates=_enrich(get_candidates_by_status("pending_review", DB_PATH)),
                           stats=get_stats(DB_PATH),
                           today_count=get_today_post_count(DB_PATH))


@app.route("/queue")
def queue_view():
    return index()


@app.route("/history")
def history_view():
    # Combine posted + failed for history
    posted = get_candidates_by_status("posted", DB_PATH)
    failed = get_candidates_by_status("failed", DB_PATH)
    all_history = sorted(posted + failed,
                         key=lambda x: x.get("posted_at") or x.get("created_at") or "",
                         reverse=True)
    return render_template("history.html",
                           candidates=_enrich(all_history),
                           stats=get_stats(DB_PATH),
                           today_count=get_today_post_count(DB_PATH))


@app.route("/approve/<int:candidate_id>", methods=["POST"])
def approve_route(candidate_id):
    data = request.get_json(silent=True) or {}
    final_comment = (data.get("comment") or "").strip() or None
    approve(candidate_id, final_comment, DB_PATH)
    return jsonify({"ok": True})


@app.route("/reject/<int:candidate_id>", methods=["POST"])
def reject_route(candidate_id):
    reject(candidate_id, DB_PATH)
    return jsonify({"ok": True})


@app.route("/run-pipeline", methods=["POST"])
def run_pipeline_route():
    """Trigger a manual pipeline run in a background thread."""
    try:
        config_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.yaml"
        )
        with open(config_path) as f:
            config = yaml.safe_load(f)

        from monitor import fetch_candidates
        from x_monitor import fetch_x_candidates
        from scorer import score_candidates
        from drafter import draft_comments

        def _run():
            fetch_candidates(config, DB_PATH)
            try:
                fetch_x_candidates(config, DB_PATH)
            except Exception as e:
                print(f"[web] X monitoring skipped: {e}")
            score_candidates(config, DB_PATH)
            draft_comments(config, DB_PATH)

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        return jsonify({"ok": True, "message": "Pipeline started in background."})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


if __name__ == "__main__":
    init_db(DB_PATH)
    app.run(host="127.0.0.1", port=5000, debug=False)
