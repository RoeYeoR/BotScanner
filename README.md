# BotScanner — junior tech job radar → Telegram

Scans several job sources every 2 hours and sends you **only** openings that fit a
**Junior AI Engineer / Junior Full Stack Developer / Junior Software Engineer** in Israel.

```
 Sources                         Pre-filter (free)          AI judge (Claude)            Telegram
 ─────────────────────────       ─────────────────          ─────────────────            ────────
 LinkedIn Jobs (public search) ┐  drop seen leads          reads the FULL post/job      🟢 91/100 · Full Stack · junior
 Drushim / AllJobs / GotFriends│
 freehire.me (tech aggregator) │  drop senior/manager/ 
 LinkedIn posts (Google)       ├─ 4+ years (free)       ─▶ is it a real opening?    ─▶  Junior Full Stack Dev — Acme
 Career sites (Google)         │  sales titles, non-IL     right role? junior? Israel?  📍 Tel Aviv · via LinkedIn Jobs
 Company watchlist (APIs)      │  locations, job seekers   score 0-100 + reason         💡 React/Node, 0-2 yrs
 Telegram job channels         ┘  (#opentowork), old posts                              🔗 Open
```

## Why the old version sent unrelated posts

1. **Substring matching.** `"ai" in text` is true for *s**ai**d, em**ai**l, tr**ai**ning, av**ai**lable*,
   and `"cv"` matches plenty of words too. The "tech" check therefore passed for almost every post.
2. **Google snippets only.** A 150-character snippet can't tell *"we're hiring a junior dev"* apart
   from *"why we stopped hiring juniors"* (that was literally one of the links you got).
3. **No location check**, so UK/US/India posts came through.
4. **Markdown messages broke** on any `_` or `*` in a title, so some messages silently failed.
5. Rejected posts were never remembered, so they were re-checked on every run.

The new version fixes all five. The biggest change: it downloads the **full text** of each lead
and has Claude judge it against your profile (real opening? which role? how senior? in Israel?).

## Project layout

```
config.yaml              ← everything you tune: your profile, queries, sources, thresholds
scanner.py               ← entry point (python scanner.py --help)
jobscanner/
  sources/linkedin_jobs.py      LinkedIn public job search + job details
  sources/serper.py             Google (Serper): LinkedIn posts + Comeet/Greenhouse/Lever/Ashby pages
  sources/company_watchlist.py  Greenhouse / Lever / Ashby public APIs for chosen companies
  sources/israeli_boards.py     Drushim, AllJobs (search pages) + GotFriends (hi-tech categories)
  sources/freehire.py           freehire.me public API (tech jobs from many career sites)
  sources/telegram_channels.py  public Telegram channels via t.me/s/<name>
  prefilter.py                  free rule-based filtering (whole-word, Hebrew aware)
  classifier.py                 Claude judge (+ keyword fallback when no API key)
  notifier.py                   Telegram (HTML formatting)
  state.py                      state/seen.json — everything already handled (kept 90 days)
tests/                   ← python -m pytest -q tests
.github/workflows/scanner.yml
```

---

## Step-by-step setup

### Step 1 — Get the code and install

```bash
git pull
python -m venv .venv
.venv\Scripts\activate          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python -m pytest -q tests       # should print "18 passed"
```

### Step 2 — Get a Claude API key (the part that makes it precise)

1. Go to <https://console.anthropic.com> → sign up → **Billing**: add a card and buy a small credit
   (e.g. $5–10).
2. **Settings → Limits**: set a monthly spend limit (e.g. $15) so you can never be surprised.
3. **API Keys → Create Key**, then copy it (starts with `sk-ant-`).

Without a key the scanner still runs, using keyword rules. That's better than before, but it can't
tell a real job ad from a course ad, so the key is strongly recommended.

### Step 3 — Create your local `.env`

Copy `.env.example` to `.env` and fill in the values (your existing Serper/Telegram values stay):

```
SERPER_API_KEY=...
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
ANTHROPIC_API_KEY=sk-ant-...
CLAUDE_MODEL=              # empty = claude-haiku-4-5, the cheapest (see "Costs" below)
```

### Step 4 — Describe yourself in `config.yaml`

Open `config.yaml` and replace the `TODO` in `profile.about_me` with 2–4 honest lines: degree,
graduation year, main stack, notable projects, years of experience, and whether you're a student.
Claude uses this to score every lead, so it's the most effective change you can make for precision.

Optionally also:
- `matching.min_score`: raise to 70–75 if you get too many "maybe" jobs.
- `matching.exclude_companies`: companies you don't want (e.g. outsourcing firms).
- `accept_student_positions: true` if you're still studying.
- `top_priority_roles` (default `[ai_engineer]`): these roles are reviewed first, sent first with a
  🔥 TOP PRIORITY tag, and only need `min_score_top_priority` (default 50) instead of `min_score`.

### Step 5 — Test locally without sending anything

```bash
python scanner.py --dry-run --show-rejected
```

`--dry-run` prints the Telegram messages instead of sending them and doesn't save state, so you can
run it as often as you like. `--show-rejected` prints every dropped lead with the reason, which is the
best way to tune the config. More options:

```bash
python scanner.py --dry-run --sources linkedin_jobs       # one source only
python scanner.py --dry-run --no-llm                      # keyword rules only (free)
```

Read through the matches and rejections. If something good was rejected, check the reason: it's
usually your `about_me` text or an `exclude_title_words` entry.

### Step 6 — First real run from your machine (optional)

```bash
python scanner.py
```

This sends to Telegram and writes `state/seen.json`. The first run finds many existing openings, so
results arrive over the first 1–2 runs, capped by `max_llm_items_per_run` and
`max_messages_per_run`. Commit and push `state/seen.json` afterwards so GitHub Actions doesn't
resend them:

```bash
git add state/seen.json
```

```bash
git commit -m "Initial seen state"
```

```bash
git push
```

### Step 7 — Add the new secret to GitHub

Repo → **Settings → Secrets and variables → Actions**:
- **Secrets → New repository secret**: `ANTHROPIC_API_KEY` = your key.
  (`SERPER_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` are already there.)
- *(optional)* **Variables → New repository variable**: `CLAUDE_MODEL` = `claude-opus-5` if you
  later want maximum accuracy (about 5× the Claude cost).

### Step 8 — Re-enable the workflow

Repo → **Actions** → **Job Scanner** → **Enable workflow** (if it's disabled), then
**Run workflow** to trigger one run by hand. Open the run and check the log: you'll see how many
leads each source found, how many passed the pre-filter, and how many matched.

After that it runs automatically every 2 hours, 07:00–19:00 Israel time (edit the `cron` line in
`.github/workflows/scanner.yml` to change this).

### Step 9 — Tune for a week

- Too many alerts → raise `min_score`, add words to `exclude_title_words`.
- Too few → lower `min_score` to 50, set `posted_within_hours: 72`, add LinkedIn queries.
- To re-check everything after a big config change, delete the contents of `state/seen.json`
  (keep `{"items": {}, "version": 1}`) and push.

### Step 10 — Add Israeli job Telegram channels (free, often the fastest source)

In Telegram, search for channels like "משרות הייטק", "ג'וניורים", "junior jobs israel". For each
**public** channel you like, take its username (the part after `t.me/`) and add it:

```yaml
telegram_channels:
  enabled: true
  channels: [channel_username_1, channel_username_2]
```

Also add companies you'd love to work at to `company_watchlist` (the file explains how to find
each company's slug). These are official public APIs, so they're the most reliable source.

---

## Costs (default settings)

| Item | Usage | Cost |
|---|---|---|
| GitHub Actions | 7 runs/day, ~3–4 min each | free (public repo, or within a private repo's 2,000 free min/month) |
| LinkedIn Jobs, Israeli boards, freehire, company APIs, Telegram channels | direct requests | free |
| Serper (Google): LinkedIn posts + career sites | 4 queries at 07:00 and 15:00 + 1 query at 07:00 ≈ 9/day ≈ 270/month | free while signup credits last (2,500 ≈ 9 months); check serper.dev pricing after that |
| Claude `claude-haiku-4-5` (default) | ~$0.001 per lead reviewed; ~40 new leads/day | **≈ $0.005–0.01 per run, ≈ $1–2/month** |
| Claude `claude-opus-5` (optional, `CLAUDE_MODEL`) | ~$0.006 per lead | ≈ $0.03–0.05 per run, ≈ $6–10/month |

The first 1–2 runs cost more (up to 60 leads each, ≈ $0.07 on Haiku) because every open job is new.
Limits that keep it cheap: `max_llm_items_per_run`, the free title / years / seniority filters,
`run_at_utc_hours` on the Serper sources, and the seen-state (a lead is judged once, ever).

## Notes and limits

- LinkedIn's public job search and post pages aren't an official API. The scanner makes about 20
  polite requests per run, but LinkedIn may occasionally rate-limit GitHub's servers. If that happens
  the run logs it and continues with the other sources.
- Lead text is untrusted web content. The classifier prompt tells Claude to judge it and never follow
  instructions inside it, and Claude's answer can only be a fixed JSON verdict.
- If Claude is unavailable during a run, the unjudged leads aren't marked as seen, so they're retried next run.

## Ideas for the next steps

1. **👍/👎 buttons on each Telegram message** → store your feedback and add your last ~20 decisions
   to the prompt as examples, so the bot learns your taste. (Needs a small webhook, e.g. a free
   Cloudflare Worker, which already fits the `repository_dispatch: telegram_trigger` hook.)
2. **CV-aware scoring + ready-to-send intro.** Put your CV text in the profile, and for each 85+
   match have Claude write a 3-line message to the recruiter/poster that highlights your matching projects.
3. **"Just raised money" radar.** Scan Israeli funding news (Geektime, Calcalist Tech, CTech) for
   seed/Series A rounds. Freshly funded startups hire juniors fast and haven't posted yet.
   Automatically add their Greenhouse/Lever/Ashby/Comeet boards to the watchlist.
4. **Comeet direct.** Many Israeli startups use Comeet rather than Greenhouse/Lever. A Comeet source
   (via Comeet's careers API, if the company exposes it) would cover them in the watchlist too.
5. **Application tracker.** Also append every match to a Google Sheet / Notion DB with a status
   column (new → applied → interview → offer).
6. **Morning digest mode.** One ranked summary at 08:00 instead of messages through the day.
7. ~~Hacker News "Who is hiring?"~~: checked, and the September 2026 thread had 0 Israel jobs in 256
   postings, so it isn't worth adding. JobMaster blocks automated requests, so it's also skipped.
