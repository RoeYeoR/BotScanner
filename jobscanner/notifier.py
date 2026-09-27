"""Telegram output. Uses HTML parse mode: the old Markdown mode broke on any '_' or '*' in a title."""

import os
import time
from html import escape

ROLE_LABELS = {
    "ai_engineer": "AI Engineer",
    "full_stack": "Full Stack",
    "software_engineer": "Software Engineer",
    "other": "Other",
}


def format_match(lead, verdict):
  title = verdict.job_title or lead.title or "Job opening"
  company = verdict.company or lead.company
  location = verdict.location or lead.location
  dot = "🟢" if verdict.score >= 85 else "🟡"

  header = [f"{dot} <b>{verdict.score}/100</b>"]
  if verdict.priority:
    header.insert(0, "🔥 <b>TOP PRIORITY</b>")
  if verdict.role_category in ROLE_LABELS:
    header.append(ROLE_LABELS[verdict.role_category])
  header.append(escape(verdict.seniority.replace("_", " ")))
  lines = [
      " · ".join(header),
      f"<b>{escape(title)}</b>" + (f" — {escape(company)}" if company else ""),
  ]
  details = []
  if location:
    details.append(f"📍 {escape(location)}")
  if lead.posted:
    details.append(f"🗓 {escape(lead.posted[:10])}")
  details.append(f"via {escape(lead.source)}")
  lines.append(" · ".join(details))
  if verdict.reason:
    lines.append(f"💡 {escape(verdict.reason)}")
  lines.append(f'🔗 <a href="{escape(lead.url, quote=True)}">Open</a>')
  return "\n".join(lines)


class TelegramNotifier:

  def __init__(self, session, dry_run=False):
    self.session = session
    self.dry_run = dry_run
    self.token = os.getenv("TELEGRAM_BOT_TOKEN")
    self.chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not dry_run and not (self.token and self.chat_id):
      raise SystemExit("Missing TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID.")

  def send(self, html_text):
    """Returns True if the message was delivered."""
    if self.dry_run:
      print("\n----- [dry run] Telegram message -----\n" + html_text)
      return True
    resp = self.session.post(
        f"https://api.telegram.org/bot{self.token}/sendMessage",
        json={
            "chat_id": self.chat_id,
            "text": html_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=20,
    )
    time.sleep(1.1)  # Telegram allows ~1 message/second per chat
    if not resp.ok:
      print(f"  Telegram error {resp.status_code}: {resp.text[:300]}")
    return resp.ok
