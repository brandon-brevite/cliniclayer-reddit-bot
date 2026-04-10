# Setup Guide

## 1. Reddit API (5 min)

1. Log into the Reddit account you'll use for the bot (build up some karma first — 50+ upvotes before posting)
2. Go to **reddit.com/prefs/apps**
3. Click **"create another app"**
4. Choose **script**
5. Name: `ClinicLayerBot` | Redirect URI: `http://localhost:8080`
6. Copy `client_id` (under the app name) and `client_secret`
7. Add both to `.env`

> **Important:** The bot account should have at least a few weeks of history and 50+ upvotes before you start posting. Spend the first week manually making 5–10 genuine helpful comments.

---

## 2. Anthropic API

1. Go to **platform.anthropic.com**
2. Create an API key
3. Add to `.env` as `ANTHROPIC_API_KEY`

**Estimated cost:** ~$5–7/month at 1 scan/day across 16 subreddits.

---

## 3. DropReply API

DropReply handles Reddit accounts, proxies, and ban risk for you.

1. Sign up at **dropreply.com**
2. Get your API key
3. Add to `.env` as `DROPREPLY_API_KEY`

---

## 4. Install & Run

```bash
cd ~/Documents/ClinicLayer-Reddit-Bot/Bot
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Fill in all keys

python main.py --pipeline    # Test pipeline without web server
python main.py               # Full: pipeline + web UI at localhost:5000
python main.py --schedule    # Production mode
```

---

## 5. First Run Checklist

- [ ] `.env` filled in with all 7 keys
- [ ] `python main.py --pipeline` runs without errors
- [ ] `bot.db` created in `Bot/`
- [ ] Web UI shows at `localhost:5000`
- [ ] At least one draft appears in the Review Queue
- [ ] Approve a draft and confirm it posts via DropReply

---

## Deployment (optional — for always-on)

**Railway.app** is the easiest:

```bash
# In Bot/ directory
railway init
railway up
```

Set all `.env` values as Railway environment variables.

Cost: ~$5/month.
