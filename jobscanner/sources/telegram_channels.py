"""Public Telegram channels, read through their web preview (https://t.me/s/<channel>). No bot needed."""

from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

from ..http import polite_sleep
from ..models import Lead


def parse_channel(html, channel, max_age_days):
  cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
  leads = []
  for msg in BeautifulSoup(html, "html.parser").select(".tgme_widget_message"):
    post_id = msg.get("data-post")  # "<channel>/<number>"
    body = msg.select_one(".tgme_widget_message_text")
    time_el = msg.select_one("time[datetime]")
    if not post_id or not body:
      continue
    posted = None
    if time_el:
      posted_dt = datetime.fromisoformat(time_el["datetime"])
      if posted_dt < cutoff:
        continue
      posted = posted_dt.strftime("%Y-%m-%d")
    text = body.get_text("\n", strip=True)
    leads.append(
        Lead(
            key=f"tg:{post_id}",
            source=f"Telegram @{channel}",
            kind="post",
            url=f"https://t.me/{post_id}",
            title=text.split("\n", 1)[0][:120],
            posted=posted,
            text=text,
            enriched=True,
        )
    )
  return leads


def fetch(cfg, session):
  leads = []
  for channel in cfg.get("channels") or []:
    channel = channel.lstrip("@")
    resp = session.get(f"https://t.me/s/{channel}", timeout=20)
    polite_sleep(0.8)
    if not resp.ok:
      print(f"  Telegram channel @{channel}: HTTP {resp.status_code}")
      continue
    leads.extend(parse_channel(resp.text, channel, cfg.get("max_age_days", 3)))
  return leads
