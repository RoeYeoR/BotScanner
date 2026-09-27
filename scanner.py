"""BotScanner entry point.

  python scanner.py                 # normal run (sends to Telegram, saves state)
  python scanner.py --dry-run       # print messages instead of sending; nothing is saved
  python scanner.py --dry-run --sources linkedin_jobs --no-llm
"""

import argparse
from datetime import datetime, timezone

import yaml
from dotenv import load_dotenv

from jobscanner.classifier import make_classifier
from jobscanner.http import make_session
from jobscanner.notifier import TelegramNotifier, format_match
from jobscanner.prefilter import AI_TITLE_RE, PreFilter
from jobscanner.sources import SOURCES, enrich
from jobscanner.state import SeenState


def parse_args():
  p = argparse.ArgumentParser(description="Scan job sources and send matches to Telegram.")
  p.add_argument("--config", default="config.yaml")
  p.add_argument("--dry-run", action="store_true", help="print instead of sending; don't save state")
  p.add_argument("--no-llm", action="store_true", help="use keyword rules instead of Claude")
  p.add_argument("--sources", help="comma separated subset, e.g. linkedin_jobs,linkedin_posts")
  p.add_argument("--show-rejected", action="store_true", help="also print why leads were rejected")
  p.add_argument("--ignore-schedule", action="store_true",
                 help="run every enabled source now, even ones limited by run_at_utc_hours")
  return p.parse_args()


def collect(cfg, session, only, ignore_schedule=False):
  leads = {}
  hour = datetime.now(timezone.utc).hour
  for name, fetch in SOURCES.items():
    src_cfg = cfg["sources"].get(name) or {}
    if not src_cfg.get("enabled") or (only and name not in only):
      continue
    hours = src_cfg.get("run_at_utc_hours")
    if hours and hour not in hours and not (ignore_schedule or only):
      print(f"[{name}] skipped (scheduled for UTC hours {hours})")
      continue
    try:
      found = fetch(src_cfg, session)
    except Exception as e:
      print(f"[{name}] failed: {e}")
      continue
    new = sum(1 for l in found if l.key not in leads)
    for lead in found:
      leads.setdefault(lead.key, lead)
    print(f"[{name}] {len(found)} leads ({new} new in this run)")
  return list(leads.values())


def main():
  load_dotenv()
  args = parse_args()
  with open(args.config, encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
  only = set(args.sources.split(",")) if args.sources else None
  matching = cfg.get("matching", {})
  tg_cfg = cfg.get("telegram", {})

  session = make_session()
  state = SeenState()
  notifier = TelegramNotifier(session, dry_run=args.dry_run)

  # 1. Collect from all sources, skip what we've already handled in earlier runs.
  leads = [
      l for l in collect(cfg, session, only, args.ignore_schedule) if l.key not in state
  ]
  print(f"\n{len(leads)} unseen leads")

  # 2. Cheap rule-based pre-filter.
  prefilter = PreFilter(matching)
  candidates = []
  for lead in leads:
    reason = prefilter.reason_to_drop(lead)
    if reason:
      state.mark(lead.key, "filtered")
      if args.show_rejected:
        print(f"  - drop ({reason}): {lead.title[:80]}")
    else:
      candidates.append(lead)
  # AI-looking leads go first, so the per-run cap never delays them.
  if "ai_engineer" in (cfg.get("profile", {}).get("top_priority_roles") or []):
    candidates.sort(key=lambda l: not AI_TITLE_RE.search(f"{l.title} {l.text[:300]}"))
  cap = int(matching.get("max_llm_items_per_run", 60))
  if len(candidates) > cap:
    print(f"{len(candidates)} candidates; reviewing {cap} now, the rest next run")
    candidates = candidates[:cap]
  print(f"{len(candidates)} candidates after pre-filter")

  # 3. Fetch full text, run the free "years / seniority" check, then let the classifier judge.
  reviewed = []
  for lead in candidates:
    enrich(lead, session)
    reason = prefilter.reason_to_drop_after_enrich(lead)
    if reason:
      state.mark(lead.key, "filtered")
      if args.show_rejected:
        print(f"  - drop ({reason}): {lead.title[:80]}")
    else:
      reviewed.append(lead)
  print(f"{len(reviewed)} sent to the classifier")
  candidates = reviewed
  classifier = make_classifier(cfg.get("profile", {}), matching, use_llm=not args.no_llm)
  verdicts = classifier.classify(candidates)

  matches = []
  for lead in candidates:
    verdict = verdicts.get(lead.key)
    if verdict is None:
      continue  # not classified (API hiccup) -> stays unseen, retried next run
    if verdict.is_match:
      matches.append((lead, verdict))
    else:
      state.mark(lead.key, "rejected")
      if args.show_rejected:
        print(f"  - reject ({verdict.score}) {lead.title[:70]} | {verdict.reason}")
  # Top-priority roles (AI Engineer) first, then by score.
  matches.sort(key=lambda m: (m[1].priority, m[1].score), reverse=True)
  top_count = sum(1 for _, v in matches if v.priority)
  print(f"{len(matches)} matches ({top_count} top priority)")

  # 4. Send to Telegram.
  limit = int(tg_cfg.get("max_messages_per_run", 25))
  if matches and tg_cfg.get("send_run_summary", True):
    extra = f" (showing top {limit})" if len(matches) > limit else ""
    notifier.send(
        f"🔎 <b>{len(matches)} new job match(es)</b>{extra}"
        + (f" · 🔥 {top_count} top priority" if top_count else "")
        + " · "
        f"{datetime.now():%d/%m %H:%M} · reviewed {len(candidates)} of {len(leads)} new leads"
    )
  for lead, verdict in matches[:limit]:
    if notifier.send(format_match(lead, verdict)):
      state.mark(lead.key, "sent")
  # matches beyond the limit stay unseen and are sent next run

  if args.dry_run:
    print("\n[dry run] state not saved.")
  else:
    state.save()
  print("Done.")


if __name__ == "__main__":
  main()
