"""
monitor.py — Reddit monitoring via public JSON API
No Reddit account or API credentials required.
One combined search per subreddit (batched keywords) to stay under rate limits.
"""

import requests
import time
from datetime import datetime, timedelta, timezone
from db import is_seen, mark_seen, insert_candidate_raw

HEADERS = {
    "User-Agent": "ClinicLayerBot/1.0 (price comparison research tool)"
}


def _build_query(keywords, batch_size=8):
    """Split keywords into batches and join with OR for Reddit search."""
    batches = []
    for i in range(0, len(keywords), batch_size):
        batch = keywords[i:i + batch_size]
        batches.append(" OR ".join(f'"{k}"' for k in batch))
    return batches


def fetch_candidates(config, db_path="bot.db"):
    max_age_hours = config["reddit"].get("max_post_age_hours", 24)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    new_candidates = []
    seen_this_run = set()

    keywords = config["reddit"]["keywords"]
    query_batches = _build_query(keywords, batch_size=8)

    for subreddit in config["reddit"]["subreddits"]:
        for query in query_batches:
            url = (
                f"https://www.reddit.com/r/{subreddit}/search.json"
                f"?q={requests.utils.quote(query)}&sort=new&t=week&restrict_sr=1&limit=25"
            )
            try:
                response = requests.get(url, headers=HEADERS, timeout=15)

                if response.status_code == 429:
                    print(f"[monitor] Rate limited on r/{subreddit}, waiting 10s...")
                    time.sleep(10)
                    response = requests.get(url, headers=HEADERS, timeout=15)

                if response.status_code != 200:
                    print(f"[monitor] {response.status_code} skipping r/{subreddit}")
                    time.sleep(2)
                    continue

                posts = response.json().get("data", {}).get("children", [])

                for child in posts:
                    post = child.get("data", {})
                    post_id = post.get("id")
                    if not post_id:
                        continue

                    key = f"reddit_{post_id}"
                    if key in seen_this_run or is_seen(key, db_path):
                        continue

                    created = post.get("created_utc", 0)
                    post_time = datetime.fromtimestamp(created, tz=timezone.utc)
                    if post_time < cutoff:
                        mark_seen(key, db_path)
                        continue

                    if not post.get("is_self") and not post.get("selftext"):
                        mark_seen(key, db_path)
                        continue

                    insert_candidate_raw({
                        "post_id": key,
                        "platform": "reddit",
                        "subreddit": post.get("subreddit"),
                        "title": post.get("title", "")[:300],
                        "body": (post.get("selftext") or "")[:3000],
                        "url": f"https://reddit.com{post.get('permalink', '')}",
                        "author": post.get("author", "unknown"),
                        "created_utc": created,
                    }, db_path)

                    mark_seen(key, db_path)
                    seen_this_run.add(key)
                    new_candidates.append(key)

                time.sleep(2)

            except Exception as e:
                print(f"[monitor] Error — r/{subreddit}: {e}")
                time.sleep(2)
                continue

    print(f"[monitor] Found {len(new_candidates)} new candidates")
    return new_candidates
