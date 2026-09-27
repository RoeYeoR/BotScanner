import re
import time
from html import unescape

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,he;q=0.8",
}


def make_session():
  session = requests.Session()
  session.headers.update(BROWSER_HEADERS)
  retry = Retry(
      total=2,
      backoff_factor=1.5,
      status_forcelist=(500, 502, 503, 504),
      allowed_methods=("GET", "POST"),
  )
  session.mount("https://", HTTPAdapter(max_retries=retry))
  return session


def polite_sleep(seconds=1.2):
  time.sleep(seconds)


def html_to_text(html, limit=None):
  text = BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)
  text = re.sub(r"\s+", " ", unescape(text))
  return text[:limit] if limit else text


def jobposting_text(html):
  """Reads schema.org JobPosting JSON-LD (used by Drushim, AllJobs and many career sites)."""
  import json

  soup = BeautifulSoup(html or "", "html.parser")
  for tag in soup.find_all("script", type="application/ld+json"):
    try:
      data = json.loads(tag.string or "")
    except ValueError:
      continue
    for item in data if isinstance(data, list) else [data]:
      if isinstance(item, dict) and item.get("@type") == "JobPosting":
        org = item.get("hiringOrganization") or {}
        parts = [
            item.get("title", ""),
            org.get("name", "") if isinstance(org, dict) else "",
            str(item.get("experienceRequirements", "") or ""),
            html_to_text(html_to_text(item.get("description", ""))),
        ]
        return "\n".join(p for p in parts if p), (item.get("datePosted") or "")[:10]
  return "", ""


def meta_description(html):
  """Returns og:description / description from a page — LinkedIn puts the full post text there."""
  soup = BeautifulSoup(html or "", "html.parser")
  for attrs in ({"property": "og:description"}, {"name": "description"}):
    tag = soup.find("meta", attrs=attrs)
    if tag and tag.get("content"):
      return unescape(tag["content"]).strip()
  return ""
