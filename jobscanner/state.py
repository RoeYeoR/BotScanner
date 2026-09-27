"""Remembers every lead that was already handled, so nothing is sent (or paid for) twice."""

import json
import os
from datetime import datetime, timedelta, timezone

STATE_FILE = os.path.join("state", "seen.json")
KEEP_DAYS = 90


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
