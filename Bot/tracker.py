"""
tracker.py — Post-publish performance tracking
Checks status of posted comments via DropReply API.
Run via: python main.py --track
"""

import os
import requests
from dotenv import load_dotenv
from db import get_candidates_by_status

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

DROPREPLY_API_URL = "https://api.dropreply.com/v1/replies"


def track_performance(db_path=None):
    """Check DropReply for status of recently posted comments."""
    api_key = os.getenv("DROPREPLY_API_KEY")
    if not api_key:
        print("[tracker] DROPREPLY_API_KEY not set — skipping tracking.")
        return

    try:
        response = requests.get(
            DROPREPLY_API_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            params={"platform": "reddit", "limit": 50},
            timeout=15,
        )
        if response.status_code != 200:
            print(f"[tracker] DropReply API error: {response.status_code} {response.text}")
            return

        data = response.json()
        replies = data.get("data", [])
        if not replies:
            print("[tracker] No replies found in DropReply.")
            return

        print(f"[tracker] {len(replies)} replies found in DropReply:")
        for r in replies:
            status = r.get("status", "unknown")
            url = r.get("target_url", "")
            pub_url = r.get("published_url", "—")
            print(f"  [{status}] {url[:60]} → {pub_url}")

    except Exception as e:
        print(f"[tracker] Error: {e}")


if __name__ == "__main__":
    track_performance()
