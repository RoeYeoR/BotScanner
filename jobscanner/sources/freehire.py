"""freehire.me — a free tech-jobs aggregator with a public JSON API (no key).

Collects postings from many company career sites (Comeet, Greenhouse, company pages, ...)
and tags them with seniority / category. API reference:
https://github.com/MadsLorentzen/ai-job-search/blob/master/.agents/skills/freehire-search/url-reference.md
"""

from ..http import polite_sleep
from ..models import Lead

SEARCH_URL = "https://freehire.me/api/v1/agent/jobs/search"


def to_lead(job):
  enrichment = job.get("enrichment") or {}
  seniority = enrichment.get("seniority") or ""
  category = enrichment.get("category") or ""
  facts = " | ".join(
      f for f in (f"seniority: {seniority}" if seniority else "",
                  f"category: {category}" if category else "") if f
  )
  return Lead(
      key=f"freehire:{job['public_slug']}",
      source="freehire",
      kind="job",
      url=job.get("url") or f"https://freehire.me/jobs/{job['public_slug']}",
      title=job.get("title", ""),
      company=job.get("company", ""),
      location=job.get("location", ""),
      posted=(job.get("posted_at") or "")[:10] or None,
      text=f"{facts}\n{job.get('description') or ''}".strip(),
      enriched=True,  # the API already returns the full description
  )


def fetch(cfg, session):
  leads = {}
  base = {
      "countries": cfg.get("country", "il"),
      "posted_within_days": cfg.get("posted_within_days", 3),
      "description_format": "text",
      "limit": 50,
  }
  for query in cfg.get("queries") or []:
    params = {**base, **query}  # list values become repeated params (ORed by the API)
    resp = session.get(
        SEARCH_URL, params=params, headers={"Accept": "application/json"}, timeout=30
    )
    polite_sleep(1.0)
    if not resp.ok:
      print(f"  freehire {query} -> HTTP {resp.status_code}")
      continue
    for job in resp.json().get("data") or []:
      if job.get("public_slug"):
        lead = to_lead(job)
        leads.setdefault(lead.key, lead)
  return list(leads.values())
