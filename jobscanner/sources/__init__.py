from . import (company_watchlist, freehire, israeli_boards, linkedin_jobs, serper,
               telegram_channels)

# config key -> fetch(cfg, session) -> list[Lead]
SOURCES = {
    "linkedin_jobs": linkedin_jobs.fetch,
    "israeli_boards": israeli_boards.fetch,
    "freehire": freehire.fetch,
    "company_watchlist": company_watchlist.fetch,
    "telegram_channels": telegram_channels.fetch,
    "linkedin_posts": serper.fetch_posts,
    "ats_search": serper.fetch_ats,
}


def enrich(lead, session):
  """Fetches the full text of a lead whose source only gave a title/snippet."""
  if lead.enriched:
    return
  try:
    if lead.key.startswith("li-job:"):
      linkedin_jobs.enrich(lead, session)
    else:
      serper.enrich_page(lead, session)  # generic: JSON-LD JobPosting, else page text
  except Exception as e:
    print(f"  could not fetch {lead.url}: {e}")
