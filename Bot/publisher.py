"""
publisher.py — DropReply API integration
Posts approved comments. Enforces daily cap, quiet hours, and minimum delay.
"""

import os
import requests
import time
from datetime import datetime
from dotenv import load_dotenv
from db import get_candidates_by_status, get_today_post_count, mark_posted, mark_failed

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

DROPREPLY_API_URL = "https://api.dropreply.com/v1/reply"

# DropReply platform identifiers
PLATFORM_MAP = {
    "reddit": "reddit",
    "x": "twitter",       # DropReply's identifier for X/Twitter
    "twitter": "twitter",
}


def is_quiet_hours(quiet_start="00:00", quiet_end="06:30"):
    """Returns True if current time is within the quiet window."""
    now = datetime.now().strftime("%H:%M")
    if quiet_start <= quiet_end:
        return quiet_start <= now <= quiet_end
    # Handles overnight ranges (e.g. 23:00 – 06:30)
    return now >= quiet_start or now <= quiet_end


def post_via_dropreply(url, comment_text, platform="reddit"):
    """
    POST to DropReply API.
    Returns (success: bool, response_data: dict)
    """
    api_key = os.getenv("DROPREPLY_API_KEY")
    if not api_key:
        raise ValueError("DROPREPLY_API_KEY not set in .env")

    dropreply_platform = PLATFORM_MAP.get(platform, "reddit")

    try:
        response = requests.post(
            DROPREPLY_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={"platform": dropreply_platform, "target_url": url, "content": comment_text},
            timeout=30,
        )
        if response.status_code == 201:
            return True, response.json()
        return False, {"error": response.text, "status_code": response.status_code}
    except requests.exceptions.RequestException as e:
        return False, {"error": str(e)}


def publish_approved(config, db_path="bot.db"):
    safety = config["safety"]
    max_per_day = safety["max_comments_per_day"]
    min_delay_min = safety["min_minutes_between_posts"]
    quiet_start = safety.get("quiet_hours_start", "00:00")
    quiet_end = safety.get("quiet_hours_end", "06:30")

    if is_quiet_hours(quiet_start, quiet_end):
        print(f"[publisher] Quiet hours active ({quiet_start}–{quiet_end}). Skipping.")
        return

    today_count = get_today_post_count(db_path)
    if today_count >= max_per_day:
        print(f"[publisher] Daily cap reached ({today_count}/{max_per_day}). Done for today.")
        return

    approved = get_candidates_by_status("approved", db_path)
    if not approved:
        print("[publisher] No approved comments to post.")
        return

    print(f"[publisher] {len(approved)} approved | {today_count}/{max_per_day} posted today")

    for c in approved:
        comment_text = (c["final_comment"] or "").strip() or (c["draft_comment"] or "").strip()
        if not comment_text:
            mark_failed(c["id"], db_path)
            print(f"[publisher] Skipped {c['id']} — empty comment text")
            continue

        platform = c.get("platform") or "reddit"
        location = f"r/{c['subreddit']}" if platform == "reddit" else f"X ({c['author']})"
        print(f"[publisher] Posting to {location} → {c['url']}")
        print(f"[publisher] Preview: {comment_text[:120]}...")

        success, data = post_via_dropreply(c["url"], comment_text, platform)

        if success:
            mark_posted(c["id"], db_path)
            print(f"[publisher] ✓ Posted. Response: {data}")
            today_count = get_today_post_count(db_path)
            if today_count >= max_per_day:
                print(f"[publisher] Daily cap reached ({today_count}/{max_per_day}). Stopping.")
                break
            print(f"[publisher] Waiting {min_delay_min} min before next post...")
            time.sleep(min_delay_min * 60)
        else:
            mark_failed(c["id"], db_path)
            print(f"[publisher] ✗ Failed: {data}. Trying next candidate...")
