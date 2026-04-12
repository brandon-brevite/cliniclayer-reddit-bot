"""
main.py — ClinicLayer Reddit Bot Orchestrator

Usage:
  python main.py              # Run pipeline once, then start web server
  python main.py --schedule   # Daily 8am pipeline + web server (production)
  python main.py --pipeline   # Pipeline only (no web server)
  python main.py --publish    # Publisher only
  python main.py --track      # Tracker only (check upvotes/removals)
  python main.py --web        # Web server only
"""

import argparse
import threading
import time
import yaml
import schedule as sched

from db import init_db, get_candidates_by_status, approve
from monitor import fetch_candidates
from x_monitor import fetch_x_candidates
from scorer import score_candidates
from drafter import draft_comments
from publisher import publish_approved
from tracker import track_performance


def load_config(path="config.yaml"):
    with open(path) as f:
        return yaml.safe_load(f)


def run_pipeline(config, db_path="bot.db"):
    print(f"\n{'='*52}")
    print(f"  Pipeline run — {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*52}")

    print("\n[main] Step 1/4 — Monitoring Reddit...")
    fetch_candidates(config, db_path)

    if config.get("x", {}).get("enabled", False):
        print("\n[main] Step 2/4 — Monitoring X/Twitter...")
        try:
            fetch_x_candidates(config, db_path)
        except Exception as e:
            print(f"[main] X monitoring skipped: {e}")
    else:
        print("\n[main] Step 2/4 — X monitoring disabled (skipping)")

    print("\n[main] Step 3/4 — Scoring candidates...")
    score_candidates(config, db_path)

    print("\n[main] Step 4/4 — Drafting comments...")
    draft_comments(config, db_path)

    if config.get("safety", {}).get("auto_approve", False):
        drafted = get_candidates_by_status("pending_review", db_path)
        if drafted:
            # Approve all drafts sorted by score — publisher will try each in order,
            # moving to the next if one fails, stopping once daily cap is hit.
            sorted_drafts = sorted(drafted, key=lambda c: c.get("relevance_score") or 0, reverse=True)
            for candidate in sorted_drafts:
                approve(candidate["id"], db_path=db_path)
                print(f"[main] Auto-approved id={candidate['id']} (score={candidate.get('relevance_score')})")
            print(f"\n[main] {len(sorted_drafts)} candidates approved → posting now (will retry on failure)")
            publish_approved(config, db_path)
        else:
            print("\n[main] Auto-approve: no new drafts to post today.")
        print("\n[main] Pipeline complete (auto-approve mode).")
    else:
        print("\n[main] Pipeline complete. Open http://localhost:5001 to review drafts.")


def start_web_server(config):
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "web"))
    from web.app import app
    # Railway sets PORT env var; fall back to config or 5000 for local
    port = int(os.environ.get("PORT", config.get("web", {}).get("port", 5000)))
    # Use 0.0.0.0 on Railway (PORT set), 127.0.0.1 locally
    host = "0.0.0.0" if os.environ.get("PORT") else config.get("web", {}).get("host", "127.0.0.1")
    print(f"\n[main] Web UI starting at http://{host}:{port}")
    app.run(host=host, port=port, debug=False, use_reloader=False)


def publisher_loop(config, interval_minutes, db_path="bot.db"):
    """Run publisher on a recurring interval in a background thread."""
    while True:
        publish_approved(config, db_path)
        time.sleep(interval_minutes * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ClinicLayer Reddit Bot")
    parser.add_argument("--schedule", action="store_true",
                        help="Daily 8am pipeline + publisher loop + web server")
    parser.add_argument("--pipeline", action="store_true",
                        help="Run pipeline once, no web server")
    parser.add_argument("--publish",  action="store_true",
                        help="Run publisher once")
    parser.add_argument("--track",    action="store_true",
                        help="Check upvotes/removals on posted comments")
    parser.add_argument("--web",      action="store_true",
                        help="Start web server only")
    args = parser.parse_args()

    config = load_config()
    db_path = "bot.db"
    init_db(db_path)

    if args.pipeline:
        run_pipeline(config, db_path)

    elif args.publish:
        publish_approved(config, db_path)

    elif args.track:
        track_performance(db_path)

    elif args.web:
        start_web_server(config)

    elif args.schedule:
        # Scheduled mode: daily pipeline at 8am + publisher loop + web server
        pub_interval = config["schedule"]["publisher_interval_minutes"]

        # Schedule daily pipeline
        for scan_time in config["schedule"].get("scan_times", ["08:00"]):
            sched.every().day.at(scan_time).do(run_pipeline, config, db_path)
            print(f"[main] Pipeline scheduled at {scan_time} daily")

        # Run pipeline immediately on start
        run_pipeline(config, db_path)

        # Publisher loop in background thread
        pub_thread = threading.Thread(
            target=publisher_loop,
            args=(config, pub_interval, db_path),
            daemon=True
        )
        pub_thread.start()
        print(f"[main] Publisher loop running every {pub_interval} min")

        # Schedule loop in background thread
        def _sched_loop():
            while True:
                sched.run_pending()
                time.sleep(60)

        sched_thread = threading.Thread(target=_sched_loop, daemon=True)
        sched_thread.start()

        # Web server on main thread
        start_web_server(config)

    else:
        # Default: run pipeline once then start web server
        pipeline_thread = threading.Thread(
            target=run_pipeline, args=(config, db_path), daemon=True
        )
        pipeline_thread.start()
        start_web_server(config)
