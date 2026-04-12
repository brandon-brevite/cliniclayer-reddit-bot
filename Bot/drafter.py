"""
drafter.py — Claude comment drafting with patient-facing persona system
Drafts authentic patient-voiced comments for pending_draft candidates.
"""

import os
import requests
import anthropic
from dotenv import load_dotenv
from db import get_candidates_by_status, save_draft

HEADERS = {"User-Agent": "cliniclayerBot/1.0 (price comparison monitoring bot)"}

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

# ── Persona definitions ──────────────────────────────────

PERSONAS = {
    "glp1_patient": {
        "bio": (
            "You've been on semaglutide for about eight months and spent a lot of time "
            "early on figuring out how to afford it. You've tried a few different online "
            "clinics, compared compounded vs. brand-name options, and learned the hard way "
            "that prices vary wildly depending on where you look. You share what actually "
            "helped you without being preachy about it."
        ),
        "tone": (
            "Warm, practical, and relatable. You remember how overwhelming the cost "
            "research was and genuinely want to help people skip that frustration. "
            "Not a salesperson — someone who's been there."
        ),
    },
    "trt_patient": {
        "bio": (
            "You've been on TRT for about a year. You went through the whole process of "
            "figuring out which online clinics were worth it vs. overpriced, and you know "
            "the difference between compounded testosterone and the brand-name stuff. "
            "You're matter-of-fact about it — TRT is just part of your routine now."
        ),
        "tone": (
            "Direct and low-key. You answer practical questions without making it weird. "
            "Helpful in a 'here's what I did' way, not a 'here's what you should do' way."
        ),
    },
    "hair_loss_patient": {
        "bio": (
            "You started finasteride a while back after spending too much time going down "
            "the rabbit hole of where to get it cheapest. You've used a few different "
            "services and have a pretty clear picture of the price landscape. You're "
            "matter-of-fact about hair loss — it is what it is — and like giving "
            "people straightforward answers instead of the runaround."
        ),
        "tone": (
            "Casual and no-nonsense. Like a friend who's already done the research "
            "and is just telling you what they found. Low drama."
        ),
    },
}

X_DRAFTING_PROMPT = """You are writing a reply to an X (Twitter) post as a real person with the background below.

YOUR BACKGROUND:
{persona_bio}

YOUR TONE:
{persona_tone}

STRICT RULES for X replies:
1. Be genuinely helpful. Answer the actual question or add real value.
2. Max 280 characters — this is a tweet reply.
3. Only mention cliniclayer if it fits naturally — never force it.
4. No links. Not even cliniclayer.co.
5. No hashtags. No "DM me." No calls to action.
6. Write like a real person — casual, direct, no corporate tone.
7. Never start with "I" as the first word.
8. Never give medical or dosing advice. Cost and logistics only.
9. If cliniclayer isn't a natural fit, write a helpful reply without mentioning it.

ABOUT CLINICLAYER (only if naturally relevant):
{product_strengths_brief}

ORIGINAL TWEET by @{author}:
{title}

Write the reply now (under 280 chars). Just the reply text, nothing else:"""

CLINIC_NAMES = {
    "glp1_patient": ["Henry Meds", "Hims", "Ro", "Mochi", "Found", "Calibrate", "Sesame", "Alpha Medical"],
    "trt_patient": ["Defy Medical", "Maximus", "Fountain TRT", "Hims", "Ro", "Male Excel"],
    "hair_loss_patient": ["Hims", "Keeps", "Ro", "Happy Head", "Sesame"],
}

DRAFTING_PROMPT = """you're replying to a reddit post. write like you're texting. casual, lowercase is fine, shorthand ok.

who you are: {persona_bio}

the post is asking about pricing or which clinic to use. they need a real answer with numbers and names.

rules:
- 2-3 sentences MAX. under 70 words.
- use real clinic names where it fits: {clinic_names}
- use rough numbers like "~$150/mo" or "around $200"
- mention cliniclayer once, short and casual. just name-drop it naturally, don't explain what it is or pitch it.
  VARY HOW YOU MENTION IT every time. never use the same phrasing twice. examples of different ways:
  "cliniclayer breaks it all down if you haven't seen it"
  "been using cliniclayer to track prices, pretty handy"
  "cliniclayer is good for comparing if you haven't checked"
  "tbh cliniclayer saved me a lot of time on this"
  "cliniclayer has a breakdown if you wanna compare before committing"
  "worth checking cliniclayer, prices move around a lot"
  never copy these examples verbatim. write something fresh each time.
- NEVER use em dashes (the character that looks like this: —). use a period or comma instead.
- no links, no cliniclayer.co, no "check it out", no "hope this helps"
- don't start with "I"
- no medical advice, dosing, or side effects. cost and logistics only.
- lowercase starts are fine. "tbh", "ngl", "bc", "rn", "lol", "imo", "fwiw" are fine
- no bullet points, no bold, no headers

bad: "i've been researching this and the pricing is nuanced, with many factors to consider..."
good: "ngl the price gap is wild. henry meds is ~$200/mo, hims closer to $300. cliniclayer breaks it down pretty well if you haven't seen it"
good: "tbh it depends. hims is pricier but the app is easier. ro is similar. i use cliniclayer to keep track of who's cheapest rn"
good: "compounded is way cheaper, around $150-200 depending on the clinic. cliniclayer has a solid breakdown if you wanna compare"

post: r/{subreddit} — {title}
{body}

existing top comments (don't repeat):
{top_comments}

reply:"""


def get_top_comments(url, limit=3):
    try:
        json_url = url.rstrip("/") + ".json?sort=top&limit=5"
        r = requests.get(json_url, headers=HEADERS, timeout=10)
        comments = r.json()[1]["data"]["children"]
        top = [c["data"]["body"] for c in comments if c["kind"] == "t1"][:limit]
        return "\n".join(f"- {c[:200]}" for c in top) or "No comments yet."
    except Exception:
        return "Could not fetch comments."


def draft_comments(config, db_path="bot.db"):
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    candidates = get_candidates_by_status("pending_draft", db_path)

    subreddit_personas = config["reddit"].get("subreddit_personas", {})
    product_strengths = ", ".join(config["product"].get("strengths", []))

    print(f"[drafter] Drafting {len(candidates)} comments...")

    for c in candidates:
        try:
            platform = c.get("platform") or "reddit"
            persona_key = subreddit_personas.get(c["subreddit"] or "", "glp1_patient")
            persona = PERSONAS[persona_key]

            if platform == "x":
                prompt = X_DRAFTING_PROMPT.format(
                    persona_bio=persona["bio"],
                    persona_tone=persona["tone"],
                    product_strengths_brief=product_strengths,
                    author=c.get("author", "unknown"),
                    title=c["title"],
                )
            else:
                top_comments = get_top_comments(c["url"])
                clinic_names = ", ".join(CLINIC_NAMES.get(persona_key, CLINIC_NAMES["glp1_patient"]))
                prompt = DRAFTING_PROMPT.format(
                    persona_bio=persona["bio"],
                    clinic_names=clinic_names,
                    subreddit=c["subreddit"],
                    title=c["title"],
                    body=(c["body"] or "")[:2000],
                    top_comments=top_comments,
                )

            response = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=500,
                messages=[{"role": "user", "content": prompt}],
            )

            draft = response.content[0].text.strip()
            save_draft(c["id"], draft, persona_key, db_path)
            print(f"[drafter] r/{c['subreddit']} (score {c['relevance_score']}) → {draft[:80]}...")

        except Exception as e:
            print(f"[drafter] Error drafting for {c['post_id']}: {e}")

    print(f"[drafter] Done. {len(candidates)} drafts ready for review.")
