"""Official public job-board APIs of specific companies (Greenhouse / Lever / Ashby). Free, no key."""

from ..http import html_to_text
from ..models import Lead


def _greenhouse(slug, session):
  resp = session.get(
      f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
      params={"content": "true"},
      timeout=30,
  )
  resp.raise_for_status()
  for job in resp.json().get("jobs", []):
    yield Lead(
        key=f"gh:{slug}:{job['id']}",
        source="Company watchlist",
        kind="job",
        url=job.get("absolute_url", ""),
        title=job.get("title", ""),
        company=job.get("company_name") or slug,
        location=(job.get("location") or {}).get("name", ""),
        posted=(job.get("first_published") or job.get("updated_at") or "")[:10]
        or None,
        text=html_to_text(html_to_text(job.get("content", ""))),  # content is double-escaped HTML
        enriched=True,
    )


def _lever(slug, session):
  resp = session.get(
      f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"}, timeout=30
  )
  resp.raise_for_status()
  for job in resp.json():
    cats = job.get("categories") or {}
    yield Lead(
        key=f"lever:{slug}:{job['id']}",
        source="Company watchlist",
        kind="job",
        url=job.get("hostedUrl", ""),
        title=job.get("text", ""),
        company=slug,
        location=cats.get("location", "") or "",
        text=job.get("descriptionPlain", "") or "",
        enriched=True,
    )


def _ashby(slug, session):
  resp = session.get(
      f"https://api.ashbyhq.com/posting-api/job-board/{slug}", timeout=30
  )
  resp.raise_for_status()
  for job in resp.json().get("jobs", []):
    location = job.get("location", "") or ""
    if job.get("isRemote"):
      location += " (remote)"
    yield Lead(
        key=f"ashby:{slug}:{job['id']}",
        source="Company watchlist",
        kind="job",
        url=job.get("jobUrl", ""),
        title=job.get("title", ""),
        company=slug,
        location=location,
        posted=(job.get("publishedAt") or "")[:10] or None,
        text=job.get("descriptionPlain", "") or "",
        enriched=True,
    )


PROVIDERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby}


def fetch(cfg, session):
  leads = []
  for provider, func in PROVIDERS.items():
    for slug in cfg.get(provider) or []:
      try:
        leads.extend(func(slug, session))
      except Exception as e:
        print(f"  {provider}/{slug}: {e}")
  return leads
