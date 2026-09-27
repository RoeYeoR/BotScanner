"""Google search via Serper: LinkedIn posts + company career pages (Comeet/Greenhouse/Lever/Ashby)."""

import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from ..http import html_to_text, jobposting_text, meta_description, polite_sleep
from ..models import Lead
from .linkedin_jobs import job_id_from_url, job_key

SERPER_URL = "https://google.serper.dev/search"


def search(session, query, time_range):
  api_key = os.getenv("SERPER_API_KEY")
  if not api_key:
    print("  SERPER_API_KEY is missing — skipping Google-based sources.")
    return []
  payload = {"q": query, "gl": "il", "num": 10}
  if time_range:
    payload["tbs"] = time_range
  resp = session.post(
      SERPER_URL,
      headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
      json=payload,
      timeout=20,
  )
  if not resp.ok:
    print(f"  Serper error {resp.status_code}: {resp.text[:200]}")
    return []
  return resp.json().get("organic", [])


def normalize_url(url):
  parts = urlsplit(url)
  host = parts.netloc.lower()
  if host.endswith("linkedin.com"):
    host = "www.linkedin.com"  # il.linkedin.com / www.linkedin.com are the same post
  return urlunsplit(("https", host, parts.path.rstrip("/"), "", ""))


def post_activity_id(url):
  m = re.search(r"activity[-:](\d{16,20})", url)
  return m.group(1) if m else None


def activity_date(activity_id):
  """LinkedIn activity IDs embed their creation time: the top 41 bits are epoch milliseconds."""
  ms = int(activity_id) >> 22
  return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def lead_from_result(item, source):
  url = normalize_url(item.get("link", ""))
  title = item.get("title", "")
  snippet = item.get("snippet", "")

  li_job = job_id_from_url(url)
  if li_job:  # a LinkedIn job listing found via Google — same key as the guest-API source
    return Lead(
        key=job_key(li_job),
        source=source,
        kind="job",
        url=f"https://www.linkedin.com/jobs/view/{li_job}",
        title=title,
        text=snippet,
    )

  activity = post_activity_id(url)
  if activity:
    return Lead(
        key=f"li-post:{activity}",
        source=source,
        kind="post",
        url=url,
        title=title,
        text=snippet,
        posted=activity_date(activity).strftime("%Y-%m-%d"),
    )

  return Lead(
      key=f"url:{url}",
      source=source,
      kind="job" if source == "Career site" else "post",
      url=url,
      title=title,
      text=snippet,
  )


def fetch_posts(cfg, session):
  return _run_queries(cfg, session, "LinkedIn Post")


def fetch_ats(cfg, session):
  return _run_queries(cfg, session, "Career site")


def _run_queries(cfg, session, source):
  leads = {}
  for query in cfg.get("queries", []):
    for item in search(session, query, cfg.get("time_range")):
      lead = lead_from_result(item, source)
      leads.setdefault(lead.key, lead)
  return list(leads.values())


def enrich_page(lead, session):
  """Replaces Google's ~150 char snippet with the page's real text."""
  resp = session.get(lead.url, timeout=20)
  polite_sleep(0.8)
  if not resp.ok:
    return
  if lead.kind == "post":
    text = meta_description(resp.text)  # LinkedIn serves the whole post here
  else:
    text, posted = jobposting_text(resp.text)  # clean structured data when the site has it
    if posted and not lead.posted:
      lead.posted = posted
    if not text:
      text = meta_description(resp.text) + "\n" + html_to_text(resp.text, 6000)
  if lead.kind == "job" and text:
    lead.text = f"{lead.text}\n{text}".strip()  # keep the listing-card facts + full description
    lead.enriched = True
  elif len(text) > len(lead.text):
    lead.text = text
    lead.enriched = True
