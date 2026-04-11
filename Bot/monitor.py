"""
monitor.py — Reddit monitoring via RSS feeds (no API credentials required)
One RSS search request per keyword batch per subreddit.
"""

import requests
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from db import is_seen, mark_seen, insert_candidate_raw

HEADERS = {
    "User-Agent": "ClinicLayerBot/1.0 (price comparison research tool)"
}

ATOM_NS = "http://www.w3.org/2005/Atom"


def _parse_rss(xml_text):
    """Parse Atom RSS feed from Reddit, return list of post dicts."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    posts = []
    for entry in root.findall(f"{{{ATOM_NS}}}entry"):
        title_el = entry.find(f"{{{ATOM_NS}}}title")
        link_el = entry.find(f"{{{ATOM_NS}}}link")
        content_el = entry.find(f"{{{ATOM_NS}}}content")
        author_el = entry.find(f"{{{ATOM_NS}}}author/{{{ATOM_NS}}}name")
        updated_el = entry.find(f"{{{ATOM_NS}}}updated")
        id_el = entry.find(f"{{{ATOM_NS}}}id")
        cat_el = entry.find(f"{{{ATOM_NS}}}category")

        post_id = (id_el.text or "").strip() if id_el is not None else ""
        # id looks like "t3_abc123" — extract just the reddit ID
        reddit_id = post_id.split("_")[-1] if "_" in post_id else post_id

        link = link_el.get("href", "") if link_el is not None else ""
        content_html = content_el.text or "" if content_el is not None else ""

        # Strip HTML tags from content for plain text body
        import re
        body = re.sub(r"<[^>]+>", " ", content_html).strip()
        # Remove common Reddit boilerplate
        body = re.sub(r"submitted by\s*/u/\S+", "", body).strip()
        body = re.sub(r"\[link\]\s*\[comments\]", "", body).strip()

        updated_str = updated_el.text if updated_el is not None else ""
        try:
            updated_dt = datetime.fromisoformat(updated_str.replace("Z", "+00:00"))
            created_utc = updated_dt.timestamp()
        except Exception:
            created_utc = 0

        subreddit = cat_el.get("label", "").lstrip("r/") if cat_el is not None else ""
        author = (author_el.text or "unknown").lstrip("/u/") if author_el is not None else "unknown"
        title = title_el.text or "" if title_el is not None else ""

        if reddit_id:
            posts.append({
                "reddit_id": reddit_id,
                "subreddit": subreddit,
                "title": title[:300],
                "body": body[:3000],
                "url": link,
                "author": author,
                "created_utc": created_utc,
            })

    return posts


def fetch_candidates(config, db_path="bot.db"):
    max_age_hours = config["reddit"].get("max_post_age_hours", 24)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    new_candidates = []
    seen_this_run = set()

    keywords = config["reddit"]["keywords"]
    subreddits = config["reddit"]["subreddits"]

    # Lowercase keywords for local filtering
    keywords_lower = [k.lower() for k in keywords]

    # Direct subs skip keyword filter (all text posts are topically relevant)
    direct_subs = set(s.lower() for s in config["reddit"].get("direct_subreddits", []))

    # One request per subreddit — fetch /new.rss and filter locally
    for subreddit in subreddits:
        url = f"https://www.reddit.com/r/{subreddit}/new.rss?limit=50"
        try:
            response = requests.get(url, headers=HEADERS, timeout=15)

            if response.status_code == 429:
                print(f"[monitor] Rate limited on r/{subreddit}, waiting 30s...")
                time.sleep(30)
                response = requests.get(url, headers=HEADERS, timeout=15)

            if response.status_code != 200:
                print(f"[monitor] {response.status_code} skipping r/{subreddit}")
                time.sleep(3)
                continue

            posts = _parse_rss(response.text)

            for post in posts:
                reddit_id = post["reddit_id"]
                key = f"reddit_{reddit_id}"

                if key in seen_this_run or is_seen(key, db_path):
                    continue

                post_time = datetime.fromtimestamp(post["created_utc"], tz=timezone.utc)
                if post["created_utc"] == 0 or post_time < cutoff:
                    mark_seen(key, db_path)
                    continue

                # Skip link-only posts (no body content)
                if len(post["body"]) < 20:
                    mark_seen(key, db_path)
                    continue

                # For adjacent subs, filter by keyword; direct subs take all text posts
                if subreddit.lower() not in direct_subs:
                    combined = (post["title"] + " " + post["body"]).lower()
                    if not any(kw in combined for kw in keywords_lower):
                        mark_seen(key, db_path)
                        continue

                insert_candidate_raw({
                    "post_id": key,
                    "platform": "reddit",
                    "subreddit": post["subreddit"] or subreddit,
                    "title": post["title"],
                    "body": post["body"],
                    "url": post["url"],
                    "author": post["author"],
                    "created_utc": post["created_utc"],
                }, db_path)

                mark_seen(key, db_path)
                seen_this_run.add(key)
                new_candidates.append(key)

            time.sleep(3)

        except Exception as e:
            print(f"[monitor] Error — r/{subreddit}: {e}")
            time.sleep(3)
            continue

    print(f"[monitor] Found {len(new_candidates)} new candidates")
    return new_candidates
