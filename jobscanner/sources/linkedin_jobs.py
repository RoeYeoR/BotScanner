"""LinkedIn public ("guest") job search — the same data linkedin.com/jobs shows logged-out users."""

import re

from bs4 import BeautifulSoup

from ..http import html_to_text, polite_sleep
from ..models import Lead

SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
DETAIL_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
MAX_PAGES = 2


def job_key(job_id):
  return f"li-job:{job_id}"


def job_id_from_url(url):
  m = re.search(r"linkedin\.com/jobs/view/(?:[^/?]*-)?(\d{8,})", url)
  return m.group(1) if m else None


def _text(node, selector):
  el = node.select_one(selector)
  return el.get_text(" ", strip=True) if el else ""


def parse_cards(html):
  leads = []
  for card in BeautifulSoup(html, "html.parser").select("[data-entity-urn]"):
    job_id = card["data-entity-urn"].rsplit(":", 1)[-1]
    if not job_id.isdigit():
      continue
    time_el = card.select_one("time")
    leads.append(
        Lead(
            key=job_key(job_id),
            source="LinkedIn Jobs",
            kind="job",
            url=f"https://www.linkedin.com/jobs/view/{job_id}",
            title=_text(card, ".base-search-card__title"),
            company=_text(card, ".base-search-card__subtitle"),
            location=_text(card, ".job-search-card__location"),
            posted=time_el.get("datetime") if time_el else None,
        )
    )
  return leads


def fetch(cfg, session):
  leads = {}
  seconds = int(cfg.get("posted_within_hours", 48)) * 3600
  for q in cfg.get("queries", []):
    start = 0
    for _ in range(MAX_PAGES):
      params = {
          "keywords": q["keywords"],
          "location": cfg.get("location", "Israel"),
          "f_TPR": f"r{seconds}",
          "start": start,
      }
      if q.get("experience"):
        params["f_E"] = q["experience"]
      resp = session.get(SEARCH_URL, params=params, timeout=20)
      polite_sleep()
      if resp.status_code == 429:
        print("  LinkedIn rate-limited the job search; using what we have so far.")
        return list(leads.values())
      if not resp.ok:
        print(f"  LinkedIn search '{q['keywords']}' -> HTTP {resp.status_code}")
        break
      page = parse_cards(resp.text)
      for lead in page:
        leads.setdefault(lead.key, lead)
      if len(page) < 10:
        break
      start += len(page)
  return list(leads.values())


def enrich(lead, session):
  """Adds the full job description + LinkedIn's own seniority label."""
  job_id = lead.key.split(":", 1)[1]
  resp = session.get(DETAIL_URL.format(job_id=job_id), timeout=20)
  polite_sleep(0.8)
  if not resp.ok:
    return
  soup = BeautifulSoup(resp.text, "html.parser")
  criteria = [
      el.get_text(" ", strip=True)
      for el in soup.select(".description__job-criteria-item")
  ]
  desc = soup.select_one(".show-more-less-html__markup")
  lead.text = " | ".join(criteria) + "\n" + (
      html_to_text(str(desc)) if desc else ""
  )
  lead.enriched = True
