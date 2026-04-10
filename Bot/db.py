"""
db.py — Shared PostgreSQL helpers (Supabase)
Single source of truth for all database operations across the pipeline.
db_path param kept for API compatibility but unused (connection via DATABASE_URL).
"""

import os
import psycopg2
import psycopg2.extras
from datetime import datetime
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)


def get_conn():
    return psycopg2.connect(os.getenv("DATABASE_URL"))


def init_db(db_path=None):
    """Create all tables if they don't exist."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS seen_posts (
            post_id  TEXT PRIMARY KEY,
            seen_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS candidates (
            id               SERIAL PRIMARY KEY,
            post_id          TEXT UNIQUE NOT NULL,
            platform         TEXT DEFAULT 'reddit',
            subreddit        TEXT,
            title            TEXT,
            body             TEXT,
            url              TEXT,
            author           TEXT,
            created_utc      DOUBLE PRECISION,
            relevance_score  INTEGER,
            relevance_reason TEXT,
            persona          TEXT,
            draft_comment    TEXT,
            final_comment    TEXT,
            status           TEXT DEFAULT 'pending_score',
            posted_at        TIMESTAMP,
            created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    cur.close()
    conn.close()


# ── Seen-posts deduplication ─────────────────────────────

def is_seen(post_id, db_path=None):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM seen_posts WHERE post_id = %s", (post_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row is not None


def mark_seen(post_id, db_path=None):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO seen_posts (post_id) VALUES (%s) ON CONFLICT DO NOTHING", (post_id,)
    )
    conn.commit()
    cur.close()
    conn.close()


# ── Candidate CRUD ───────────────────────────────────────

def insert_candidate(post, db_path=None):
    """Insert a PRAW Reddit post."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO candidates
            (post_id, platform, subreddit, title, body, url, author, created_utc)
        VALUES (%s, 'reddit', %s, %s, %s, %s, %s, %s)
        ON CONFLICT (post_id) DO NOTHING
    """, (
        post.id,
        post.subreddit.display_name,
        post.title,
        (post.selftext or "")[:3000],
        f"https://reddit.com{post.permalink}",
        str(post.author),
        post.created_utc,
    ))
    conn.commit()
    cur.close()
    conn.close()


def insert_candidate_raw(data: dict, db_path=None):
    """Insert a candidate from any platform (X, etc.) using a plain dict."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO candidates
            (post_id, platform, subreddit, title, body, url, author, created_utc)
        VALUES (%(post_id)s, %(platform)s, %(subreddit)s, %(title)s,
                %(body)s, %(url)s, %(author)s, %(created_utc)s)
        ON CONFLICT (post_id) DO NOTHING
    """, data)
    conn.commit()
    cur.close()
    conn.close()


def get_candidates_by_status(status, db_path=None):
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""
        SELECT * FROM candidates WHERE status = %s ORDER BY created_at ASC
    """, (status,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [dict(r) for r in rows]


def update_status(candidate_id, status, db_path=None):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "UPDATE candidates SET status = %s WHERE id = %s", (status, candidate_id)
    )
    conn.commit()
    cur.close()
    conn.close()


def save_score(candidate_id, score, reason, db_path=None):
    new_status = "pending_draft" if score >= 7 else "rejected_low_score"
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE candidates
        SET relevance_score = %s, relevance_reason = %s, status = %s
        WHERE id = %s
    """, (score, reason, new_status, candidate_id))
    conn.commit()
    cur.close()
    conn.close()


def save_draft(candidate_id, draft, persona, db_path=None):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE candidates
        SET draft_comment = %s, persona = %s, status = 'pending_review'
        WHERE id = %s
    """, (draft, persona, candidate_id))
    conn.commit()
    cur.close()
    conn.close()


def approve(candidate_id, final_comment=None, db_path=None):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE candidates
        SET status = 'approved', final_comment = COALESCE(%s, final_comment)
        WHERE id = %s
    """, (final_comment, candidate_id))
    conn.commit()
    cur.close()
    conn.close()


def reject(candidate_id, db_path=None):
    update_status(candidate_id, "rejected")


def mark_posted(candidate_id, db_path=None):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE candidates
        SET status = 'posted', posted_at = CURRENT_TIMESTAMP
        WHERE id = %s
    """, (candidate_id,))
    conn.commit()
    cur.close()
    conn.close()


def mark_failed(candidate_id, db_path=None):
    update_status(candidate_id, "failed")


def get_today_post_count(db_path=None):
    today = datetime.now().strftime("%Y-%m-%d")
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT COUNT(*) FROM candidates
        WHERE status = 'posted' AND DATE(posted_at) = %s
    """, (today,))
    count = cur.fetchone()[0]
    cur.close()
    conn.close()
    return count


def get_stats(db_path=None):
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""
        SELECT status, COUNT(*) as cnt FROM candidates GROUP BY status
    """)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return {r["status"]: r["cnt"] for r in rows}
