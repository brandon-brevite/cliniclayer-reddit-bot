# ClinicLayer Reddit Bot

A self-hosted Reddit monitoring and comment bot for [ClinicLayer](https://cliniclayer.co) — the free GLP-1, TRT, and finasteride price comparison tool.

Monitors target subreddits once per day, drafts patient-voiced comments via Claude, surfaces them for human review, and posts approved ones via DropReply.

---

## Quick Start

```bash
cd Bot/
cp .env.example .env
# Fill in .env with your API keys

pip install -r requirements.txt

python main.py              # Run pipeline once + open review UI
python main.py --schedule   # Production: daily 8am scan + web server
```

Web UI opens at **http://localhost:5000**

---

## Commands

| Command | What it does |
|---|---|
| `python main.py` | Run pipeline once → start web UI |
| `python main.py --schedule` | Daily 8am scan + publisher loop + web UI |
| `python main.py --pipeline` | Pipeline only (no web server) |
| `python main.py --publish` | Post any approved comments now |
| `python main.py --track` | Check upvotes/removals on posted comments |
| `python main.py --web` | Web UI only |

---

## Pipeline

```
Reddit API (PRAW)
     ↓
monitor.py    — searches subreddits × keywords (last 24h)
     ↓
scorer.py     — Claude scores each post 1–10
     ↓ (score ≥ 7 only)
drafter.py    — Claude drafts comment via persona system
     ↓
localhost:5000 — Brandon reviews, edits, approves/rejects
     ↓ (on approval)
publisher.py  — posts via DropReply API
```

---

## Personas

| Persona | Subreddits |
|---|---|
| `glp1_patient` | Semaglutide, Ozempic, WegovyWeightLoss, Mounjaro, tirzepatide, loseit, obesity, povertyfinance, personalfinance |
| `trt_patient` | Testosterone, trt, malehealth |
| `hair_loss_patient` | Finasteride, tressless, malepatternbaldness |

---

## Safety Rules (config.yaml)

- Max **5 comments/day**
- Min **45 min** between posts
- No posting **12am – 6:30am**
- Human approval required for every comment
- No links, no CTAs, no medical advice in any draft

---

## Files

```
Bot/
├── main.py          Orchestrator + CLI
├── monitor.py       Reddit keyword monitoring
├── scorer.py        Claude relevance scoring
├── drafter.py       Claude comment drafting + personas
├── publisher.py     DropReply posting + rate limits
├── tracker.py       Post-publish upvote/removal tracking
├── db.py            Shared SQLite helpers
├── config.yaml      All settings
├── .env             API keys (never commit)
├── bot.db           SQLite database (auto-created)
└── web/
    ├── app.py       Flask review dashboard
    └── templates/
        ├── queue.html    Review pending drafts
        └── history.html  View posted comments
```

---

## Notes

- [[Docs/Setup Guide]] — Reddit API setup + DropReply setup
- [[Docs/Prompt Tuning]] — Notes on improving comment quality
