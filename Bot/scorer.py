"""
scorer.py — Claude relevance scoring
Scores each pending_score candidate 1-10. Only >= 7 advance to drafting.
"""

import json
import os
import anthropic
from dotenv import load_dotenv
from db import get_candidates_by_status, save_score

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

SCORING_PROMPT = """You are filtering Reddit posts for ClinicLayer — a free price comparison tool for GLP-1, TRT, and finasteride.

Only score HIGH if the person is EXPLICITLY asking one of two things:
1. How much does [medication] cost / where is the cheapest option
2. Which specific clinic to use / comparison between named clinics

Score 9-10: Directly asking for a price or clinic recommendation. They want a number or a name.
Score 1-3: Everything else — side effects, dosing, general experience, venting, already has a provider, not asking about cost or clinic choice.

Binary filter. If they're not asking about cost or clinic choice specifically, score 1-3.

Return ONLY valid JSON:
{{"score": <1-10>, "reason": "<one sentence>"}}

PLATFORM: {platform}
SOURCE: {source}
CONTENT: {content}
"""


def score_candidates(config, db_path="bot.db"):
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    min_score = config["scoring"]["min_score_to_draft"]
    candidates = get_candidates_by_status("pending_score", db_path)

    print(f"[scorer] Scoring {len(candidates)} candidates...")
    passed = 0

    for c in candidates:
        try:
            platform = c.get("platform") or "reddit"
            if platform == "x":
                source = f"@{c['author']} on X/Twitter"
                content = c["title"]  # tweet text stored in title
            else:
                source = f"r/{c['subreddit']}"
                content = f"Title: {c['title']}\n\nBody: {(c['body'] or '')[:1500]}"

            prompt = SCORING_PROMPT.format(
                platform=platform.upper(),
                source=source,
                content=content,
            )

            response = client.messages.create(
                model="claude-haiku-4-5-20251001",  # fast + cheap for scoring
                max_tokens=300,
                messages=[{"role": "user", "content": prompt}],
            )

            text = response.content[0].text.strip()
            # Strip markdown code fences if Claude wrapped the JSON
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            result = json.loads(text.strip())
            score = int(result.get("score", 0))
            reason = result.get("reason", "")

            label = "✓" if score >= min_score else "✗"
            print(f"[scorer] {label} {c['post_id']} (r/{c['subreddit']}) → {score}/10 — {reason}")

            save_score(c["id"], score, reason, db_path)
            if score >= min_score:
                passed += 1

        except json.JSONDecodeError:
            print(f"[scorer] Failed to parse JSON for {c['post_id']}, skipping")
            save_score(c["id"], 0, "JSON parse error", db_path)
        except Exception as e:
            print(f"[scorer] Error scoring {c['post_id']}: {e}")

    print(f"[scorer] Done. {passed}/{len(candidates)} passed threshold (>= {min_score})")
