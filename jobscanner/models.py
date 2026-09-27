from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Lead:
  """A possible job opening found by one of the sources."""

  key: str  # stable dedupe key, e.g. "li-job:4471850898"
  source: str  # human readable, e.g. "LinkedIn Jobs"
  kind: str  # "job" (structured listing) or "post" (free text: LinkedIn/Telegram post)
  url: str
  title: str = ""
  company: str = ""
  location: str = ""
  posted: Optional[str] = None  # ISO date if known
  text: str = ""  # description / post body, filled by the source or by enrichment
  enriched: bool = False
  meta: dict = field(default_factory=dict)


@dataclass
class Verdict:
  """The classifier's decision about one lead."""

  is_match: bool
  priority: bool = False  # role is in profile.top_priority_roles (e.g. AI Engineer)
  score: int = 0
  role_category: str = "other"
  seniority: str = "unspecified"
  job_title: str = ""
  company: str = ""
  location: str = ""
  reason: str = ""
