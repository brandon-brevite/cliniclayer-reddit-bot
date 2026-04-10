"""
tracker.py — Post-publish performance tracking
Checks upvotes and removal status on all comments posted in the last 30 days.
Run via: python tracker.py  or  python main.py --track
"""

import os
import sqlite3
import praw
from dotenv import load_dotenv

load_dotenv()

DB_PATH = "bot.db"


def get_reddit_client():
    return praw.Reddit(
        client_id=os.getenv("REDDIT_CLIENT_ID"),
        client_secret=os.getenv("REDDIT_CLIENT_SECRET"),
        username=os.getenv("REDDIT_USERNAME"),
        password=os.getenv("REDDIT_PASSWORD"),
        user_agent=os.getenv("REDDIT_USER_AGENT", "ClinicLayerBot/1.0"),
    )


def get_recent_posted(db_path=DB_PATH, days=30):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("""
        SELECT id, post_id, subreddit, url, posted_at
        FROM candidates
        WHERE status = 'posted'
        AND posted_at >= datetime('now', ?)
        ORDER BY posted_at DESC
    """, (f"-{days} days",)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_stats(candidate_id, upvotes, removed, db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    # Add columns if they don't exist (idempotent migration)
    try:
        conn.execute("ALTER TABLE candidates ADD COLUMN upvotes INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        conn.execute("ALTER TABLE candidates ADD COLUMN removed INTEGER DEFAULT 0")
    except Exception:
        pass
    conn.execute("""
        UPDATE candidates SET upvotes = ?, removed = ? WHERE id = ?
    """, (upvotes, 1 if removed else 0, candidate_id))
    conn.commit()
    conn.close()


def track_performance(db_path=DB_PATH):
    reddit = get_reddit_client()
    posted = get_recent_posted(db_path)

    if not posted:
        print("[tracker] No posted comments in the last 30 days.")
        return

    print(f"[tracker] Checking {len(posted)} posted comments...")
    flagged = []

    for c in posted:
        try:
            # Find our comment on the submission
            submission = reddit.submission(id=c["post_id"])
            our_username = os.getenv("REDDIT_USERNAME", "").lower()

            our_comment = None
            submission.comments.replace_more(limit=0)
            for comment in submission.comments.list():
                if str(comment.author).lower() == our_username:
                    our_comment = comment
                    break

            if our_comment is None:
                print(f"[tracker] r/{c['subreddit']} — comment not found (may have been removed)")
                update_stats(c["id"], 0, True, db_path)
                flagged.append(c)
                continue

            upvotes = our_comment.score
            removed = our_comment.removed if hasattr(our_comment, "removed") else False

            update_stats(c["id"], upvotes, removed, db_path)
            flag = " ⚠️ REMOVED" if removed else (" ⚠️ NEGATIVE" if upvotes < 0 else "")
            print(f"[tracker] r/{c['subreddit']} → {upvotes:+d} upvotes{flag}")

            if removed or upvotes < 0:
                flagged.append(c)

        except Exception as e:
            print(f"[tracker] Error checking {c['post_id']}: {e}")

    if flagged:
        print(f"\n[tracker] ⚠️  {len(flagged)} comments need attention (removed or negative karma)")
    else:
        print(f"[tracker] All good. No flagged comments.")


if __name__ == "__main__":
    track_performance()
