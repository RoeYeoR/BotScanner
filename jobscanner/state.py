"""Remembers every lead that was already handled, so nothing is sent (or paid for) twice."""

import json
import os
import re
from datetime import datetime, timedelta, timezone

STATE_FILE = os.path.join("state", "seen.json")
KEEP_DAYS = 90

_COMPANY_NOISE = re.compile(r"\b(?:ltd|inc|llc|corp|corporation|gmbh|israel|technologies|בע\"?מ)\b")


def content_key(lead):
  """Same job listed by several sources (LinkedIn, Drushim, freehire, ...) -> same key."""
  company = _COMPANY_NOISE.sub("", (lead.company or "").lower())
  company = re.sub(r"[\W_]+", "", company)
  title = re.sub(r"[\W_]+", " ", (lead.title or "").lower()).strip()
  if lead.kind != "job" or not company or not title or company.startswith("via"):
    return None
  return f"tc:{title}|{company}"


class SeenState:

  def __init__(self, path=STATE_FILE):
    self.path = path
    self.items = {}
    if os.path.exists(path):
      try:
        with open(path, "r", encoding="utf-8") as f:
          self.items = json.load(f).get("items", {})
      except Exception as e:
        print(f"Warning: could not read {path}: {e}")

  def __contains__(self, key):
    return key in self.items

  def mark(self, key, status):
    """status: sent | rejected | filtered"""
    self.items[key] = {
        "t": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "s": status,
    }

  def mark_lead(self, lead, status):
    """Marks the lead and its title+company key, so other sources' copies are skipped too."""
    self.mark(lead.key, status)
    ck = content_key(lead)
    if ck:
      self.mark(ck, status)

  def dedupe(self, leads):
    """Drops leads already handled in earlier runs, and cross-source copies within this run."""
    fresh, seen_now = [], set()
    for lead in leads:
      ck = content_key(lead)
      if lead.key in self or (ck and (ck in self or ck in seen_now)):
        continue
      if ck:
        seen_now.add(ck)
      fresh.append(lead)
    return fresh

  def save(self):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).strftime(
        "%Y-%m-%d"
    )
    self.items = {k: v for k, v in self.items.items() if v["t"] >= cutoff}
    os.makedirs(os.path.dirname(self.path), exist_ok=True)
    with open(self.path, "w", encoding="utf-8") as f:
      json.dump(
          {"version": 1, "items": self.items},
          f,
          ensure_ascii=False,
          indent=0,
          sort_keys=True,
      )
