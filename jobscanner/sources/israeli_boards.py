"""Israeli job boards: Drushim, AllJobs (search pages) and GotFriends (hi-tech recruiter categories).

These sites render their listings as plain HTML. Each search is one light request with a pause
in between, and only public search/listing pages are read (allowed by their robots.txt).
"""

import re
from urllib.parse import quote

from bs4 import BeautifulSoup

from ..http import polite_sleep
from ..models import Lead


def _clean(text):
  return re.sub(r"\s+", " ", text or "").strip()


# --- Drushim ------------------------------------------------------------------

def parse_drushim(html):
  leads = []
  for card in BeautifulSoup(html, "html.parser").select("article"):
    link = card.find("a", href=re.compile(r"^/job/\d+/"))
    heading = card.find(["h2", "h3"])
    if not link or not heading:
      continue
    job_id = re.match(r"^/job/(\d+)/", link["href"]).group(1)
    leads.append(
        Lead(
            key=f"drushim:{job_id}",
            source="Drushim",
            kind="job",
            url=f"https://www.drushim.co.il{link['href']}",
            title=_clean(heading.get_text(" ")),
            # company, cities, experience ("ללא נסיון" / "1-2 שנים"), snippet
            text=_clean(card.get_text(" | ", strip=True)),
        )
    )
  return leads


def fetch_drushim(queries, session):
  leads = []
  for q in queries:
    resp = session.get(
        f"https://www.drushim.co.il/jobs/search/{quote(q)}/", timeout=20
    )
    polite_sleep(1.5)
    if resp.ok:
      leads.extend(parse_drushim(resp.text))
    else:
      print(f"  Drushim '{q}' -> HTTP {resp.status_code}")
  return leads


# --- AllJobs ------------------------------------------------------------------

def parse_alljobs(html):
  leads = []
  for box in BeautifulSoup(html, "html.parser").select("div[id^=job-box-container]"):
    title_a = box.find("a", href=re.compile(r"UploadSingle\.aspx\?JobID=\d+"))
    if not title_a:
      continue
    job_id = re.search(r"JobID=(\d+)", title_a["href"]).group(1)
    company = box.select_one("div.T14")
    location = box.select_one("div.job-content-top-location")
    agency = box.select_one("div.job-content-top-status-text")
    leads.append(
        Lead(
            key=f"alljobs:{job_id}",
            source="AllJobs",
            kind="job",
            url=f"https://www.alljobs.co.il/Search/UploadSingle.aspx?JobID={job_id}",
            title=_clean(title_a.get_text(" ")),
            company=_clean(company.get_text(" ")) if company else "",
            location=_clean(location.get_text(" ")).replace("מיקום המשרה:", "").strip()
            if location
            else "",
            meta={"agency": _clean(agency.get_text(" ")) if agency else ""},
        )
    )
  return leads


def fetch_alljobs(queries, session):
  leads = []
  for q in queries:
    resp = session.get(
        "https://www.alljobs.co.il/SearchResultsGuest.aspx",
        params={"page": 1, "position": "", "type": "", "freetxt": q, "city": "", "region": ""},
        timeout=25,
    )
    polite_sleep(1.5)
    if resp.ok:
      leads.extend(parse_alljobs(resp.text))
    else:
      print(f"  AllJobs '{q}' -> HTTP {resp.status_code}")
  return leads


# --- GotFriends -----------------------------------------------------------------

def parse_gotfriends(html, category):
  leads = []
  for item in BeautifulSoup(html, "html.parser").select("div.item"):
    link = item.find("a", href=re.compile(rf"/jobslobby/software/{re.escape(category)}/\d+/?$"))
    if not link:
      continue
    job_id = re.search(r"/(\d+)/?$", link["href"]).group(1)
    text = _clean(item.get_text(" | ", strip=True))
    loc = re.search(r"מיקום: \| ([^|]+)", text)
    leads.append(
        Lead(
            key=f"gotfriends:{job_id}",
            source="GotFriends",
            kind="job",
            url=f"https://www.gotfriends.co.il{link['href']}",
            title=_clean(link.get_text(" ")),
            company="(via GotFriends)",
            location=_clean(loc.group(1)) if loc else "",
            text=text,  # the full description is on the listing page
            enriched=True,
        )
    )
  return leads


def fetch_gotfriends(categories, session):
  leads = []
  for cat in categories:
    resp = session.get(
        f"https://www.gotfriends.co.il/jobslobby/software/{cat}/", timeout=20
    )
    polite_sleep(1.5)
    if resp.ok:
      leads.extend(parse_gotfriends(resp.text, cat))
    else:
      print(f"  GotFriends '{cat}' -> HTTP {resp.status_code}")
  return leads


def fetch(cfg, session):
  leads = []
  for name, func, key in (
      ("Drushim", fetch_drushim, "drushim_queries"),
      ("AllJobs", fetch_alljobs, "alljobs_queries"),
      ("GotFriends", fetch_gotfriends, "gotfriends_categories"),
  ):
    try:
      found = func(cfg.get(key) or [], session)
      print(f"  {name}: {len(found)}")
      leads.extend(found)
    except Exception as e:
      print(f"  {name} failed: {e}")
  return leads
