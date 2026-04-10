"""
x_monitor.py — Twitter/X keyword monitoring via tweepy
Searches recent tweets for target keywords and stores candidates in SQLite.
Uses Twitter API v2 (bearer token — read-only, no account login needed).
"""

import os
import time
from datetime import datetime, timedelta, timezone
import tweepy
from dotenv import load_dotenv
from db import is_seen, mark_seen, insert_candidate_raw

load_dotenv()


def get_x_client():
    bearer_token = os.getenv("TWITTER_BEARER_TOKEN")
    if not bearer_token:
        raise ValueError("TWITTER_BEARER_TOKEN not set in .env")
    return tweepy.Client(bearer_token=bearer_token, wait_on_rate_limit=True)


def fetch_x_candidates(config, db_path="bot.db"):
    """
    Search recent tweets (last 7 days max, we filter to max_post_age_hours)
    for each keyword. Deduplicates against seen_posts.
    Returns list of new tweet IDs.
    """
    client = get_x_client()
    max_age_hours = config["reddit"].get("max_post_age_hours", 24)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)

    keywords = config["reddit"]["keywords"]  # reuse same keyword list
    x_config = config.get("x", {})
    exclude_terms = x_config.get("exclude_terms", [])

    new_candidates = []
    seen_this_run = set()

    for keyword in keywords:
        # Build query: keyword + language filter + no retweets + optional exclusions
        exclusions = " ".join(f"-{t}" for t in exclude_terms)
        query = f'"{keyword}" lang:en -is:retweet {exclusions}'.strip()

        try:
            response = client.search_recent_tweets(
                query=query,
                max_results=10,
                tweet_fields=["created_at", "author_id", "text", "conversation_id"],
                expansions=["author_id"],
                user_fields=["username", "name"],
                start_time=cutoff,
            )

            if not response.data:
                continue

            # Build author lookup: author_id → username
            author_map = {}
            if response.includes and "users" in response.includes:
                for user in response.includes["users"]:
                    author_map[user.id] = user.username

            for tweet in response.data:
                tweet_id = str(tweet.id)
                tweet_key = f"x_{tweet_id}"  # namespace away from Reddit IDs

                if tweet_key in seen_this_run:
                    continue
                if is_seen(tweet_key, db_path):
                    continue

                # Skip tweets outside age window
                if tweet.created_at and tweet.created_at < cutoff:
                    mark_seen(tweet_key, db_path)
                    continue

                username = author_map.get(tweet.author_id, "unknown")
                url = f"https://x.com/{username}/status/{tweet_id}"

                insert_candidate_raw({
                    "post_id": tweet_key,
                    "platform": "x",
                    "subreddit": None,          # not applicable
                    "title": tweet.text[:280],  # full tweet text as title
                    "body": "",                 # no separate body for tweets
                    "url": url,
                    "author": username,
                    "created_utc": tweet.created_at.timestamp() if tweet.created_at else None,
                }, db_path)

                mark_seen(tweet_key, db_path)
                seen_this_run.add(tweet_key)
                new_candidates.append(tweet_key)

            time.sleep(1)  # stay well under rate limits

        except tweepy.TweepyException as e:
            print(f"[x_monitor] API error for '{keyword}': {e}")
            continue
        except Exception as e:
            print(f"[x_monitor] Error for '{keyword}': {e}")
            continue

    print(f"[x_monitor] Found {len(new_candidates)} new X candidates")
    return new_candidates
