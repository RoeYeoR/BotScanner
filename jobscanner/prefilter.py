"""Cheap, deterministic filtering that runs BEFORE the AI step (saves money, removes obvious noise).

All matching is whole-word. The old scanner used plain substring checks, so "ai" matched
"said"/"email"/"training" and "cv" matched almost anything, which let unrelated posts through.
"""

import re
from datetime import datetime, timedelta, timezone

# \b does not work next to Hebrew geresh/quote characters, so use explicit look-arounds.
_W = r"(?<![\w'])"
_E = r"(?![\w'])"


def words_re(words):
  alts = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
  return re.compile(rf"{_W}(?:{alts}){_E}", re.IGNORECASE)


ROLE_RE = re.compile(
    rf"{_W}(?:software|developer|develop|programmer|engineer|engineering|full[\s-]?stack|"
    r"back[\s-]?end|front[\s-]?end|web|ai|ml|llm|genai|gen ai|machine learning|deep learning|"
    r"python|node(?:\.?js)?|react|typescript|java|c#|\.net|data scientist|"
    rf"מפתח|מפתחת|מפתח/ת|פיתוח|תוכנה|מתכנת|מתכנתת|פולסטאק|פול סטאק|פול-סטאק){_E}",
    re.IGNORECASE,
)

# Titles that look like AI engineering roles (reviewed first, and used in keyword mode).
AI_TITLE_RE = re.compile(
    rf"{_W}(?:ai|ml|llm|llms|genai|gen ai|generative ai|machine learning|deep learning|nlp|"
    rf"artificial intelligence|agents?|agentic|rag|prompt|בינה מלאכותית){_E}",
    re.IGNORECASE,
)

JUNIOR_RE = re.compile(
    rf"{_W}(?:junior|jr|entry[\s-]level|graduate|new grad|grads?|0-1 years|0-2 years|"
    rf"no experience|first job|ג'וניור|גוניור|ג׳וניור|ללא ניסיון|בוגר|בוגרת|בוגרי|בוגרות){_E}",
    re.IGNORECASE,
)

HIRING_RE = re.compile(
    rf"{_W}(?:hiring|we're hiring|we are hiring|join our team|join us|open position|"
    r"open role|apply|looking for an?|searching for an?|recruiting|"
    rf"מגייסים|מגייסת|מגייס|דרוש|דרושה|דרוש/ה|דרושים|מחפשים|משרה|הגשת מועמדות|קו\"ח|קורות חיים){_E}",
    re.IGNORECASE,
)

ISRAEL_OR_REMOTE_RE = re.compile(
    r"israel|tel[\s-]?aviv|jerusalem|haifa|herzliya|herzliyya|petah|petach|ramat[\s-]?gan|"
    r"ra'?anana|netanya|rehovot|rishon|holon|bnei[\s-]?brak|be'?er[\s-]?sheva|beersheba|"
    r"yokneam|kfar[\s-]?saba|hod[\s-]?hasharon|modi'?in|caesarea|airport city|or yehuda|"
    r"givatayim|ashdod|ashkelon|ness[\s-]?ziona|remote|anywhere|"
    r"ישראל|תל אביב|ירושלים|חיפה|הרצליה|פתח תקווה|רמת גן|רעננה|נתניה|רחובות|מרחוק",
    re.IGNORECASE,
)

# Phrases that almost always mean "a job seeker writing about themselves".
SEEKER_RE = re.compile(
    r"#opentowork|open to work|open to new opportunities|looking for my (?:first|next)|"
    r"i(?:'m| am) (?:looking|seeking|searching)|seeking (?:a|my|new) (?:junior|position|role|job)|"
    r"מחפש עבודה|מחפשת עבודה|מחפש/ת עבודה|מחפש את המשרה|מחפשת את המשרה|אשמח לעזרתכם|אשמח לשיתוף",
    re.IGNORECASE,
)


# "3+ years of experience", "2-4 years of professional experience", "5 שנות ניסיון", "ניסיון של 3 שנים"
YEARS_RE = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:-|–|to)?\s*\d{0,2}\s*\+?\s*(?:years?|yrs)\b[\w\s,/'-]{0,40}?experience"
    r"|(\d{1,2})\s*\+?\s*(?:-|–)?\s*\d{0,2}\s*\+?\s*שנות\s*(?:ניסיון|נסיון)"
    r"|(?:ניסיון|נסיון)\s*של\s*(?:לפחות\s*)?(\d{1,2})\s*שנים",
    re.IGNORECASE,
)
LINKEDIN_SENIOR_RE = re.compile(r"Seniority level (?:Mid-Senior level|Director|Executive)")


def min_years_required(text):
  years = [int(next(g for g in m.groups() if g)) for m in YEARS_RE.finditer(text or "")]
  return min(years) if years else None


class PreFilter:

  def __init__(self, matching_cfg):
    self.exclude_title = words_re(matching_cfg.get("exclude_title_words") or ["senior"])
    self.exclude_companies = [
        c.lower() for c in matching_cfg.get("exclude_companies") or []
    ]
    self.max_post_age = timedelta(days=int(matching_cfg.get("max_post_age_days", 14)))
    self.drop_years = int(matching_cfg.get("drop_if_years_at_least", 4))

  def reason_to_drop_after_enrich(self, lead):
    """Second free check, once the full description is downloaded (saves Claude calls)."""
    if LINKEDIN_SENIOR_RE.search(lead.text or ""):
      return "LinkedIn marks it Mid-Senior or higher"
    years = min_years_required(lead.text)
    if years is not None and years >= self.drop_years:
      return f"asks for {years}+ years"
    return None

  def reason_to_drop(self, lead):
    """Returns a short reason string if the lead should be dropped, else None."""
    company = lead.company.lower()
    if company and any(c in company for c in self.exclude_companies):
      return "excluded company"

    if lead.posted and lead.kind == "post":
      try:
        posted = datetime.fromisoformat(lead.posted[:10]).replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - posted > self.max_post_age:
          return "too old"
      except ValueError:
        pass

    if lead.kind == "job":
      # Structured listing: the title is reliable, so judge the title.
      if self.exclude_title.search(lead.title):
        return "seniority/field in title"
      if not ROLE_RE.search(lead.title):
        return "not a software/AI role"
      if lead.location and not ISRAEL_OR_REMOTE_RE.search(lead.location):
        return "outside Israel"
      return None

    # Free-text post.
    text = f"{lead.title}\n{lead.text}"
    if SEEKER_RE.search(text):
      return "job seeker post"
    if not ROLE_RE.search(text):
      return "no software/AI role mentioned"
    if not (HIRING_RE.search(text) or JUNIOR_RE.search(text)):
      return "no hiring signal"
    return None
