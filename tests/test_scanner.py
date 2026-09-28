import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from jobscanner.models import Lead, Verdict
from jobscanner.notifier import format_match
from jobscanner.prefilter import PreFilter
from jobscanner.sources import linkedin_jobs, serper, telegram_channels

MATCHING = {
    "exclude_title_words": ["senior", "lead", "manager", "ראש צוות"],
    "exclude_companies": ["BadCorp"],
    "max_post_age_days": 14,
}


def job(title, company="Acme", location="Tel Aviv, Israel"):
  return Lead(key=title, source="t", kind="job", url="u", title=title,
              company=company, location=location)


def post(text):
  return Lead(key=text[:20], source="t", kind="post", url="u", title="", text=text)


@pytest.mark.parametrize("title", [
    "Junior Full Stack Developer",
    "AI Engineer",
    "מפתח/ת Full Stack ג'וניור",
    "Software Engineer - Backend",
])
def test_prefilter_keeps_relevant_titles(title):
  assert PreFilter(MATCHING).reason_to_drop(job(title)) is None


@pytest.mark.parametrize("title", [
    "Senior Full Stack Engineer",
    "Engineering Team Lead",
    "Office Manager",
    "Account Executive",
    "Said the email about training",  # the old scanner matched "ai" inside these words
    "ראש צוות פיתוח",
])
def test_prefilter_drops_irrelevant_titles(title):
  assert PreFilter(MATCHING).reason_to_drop(job(title)) is not None


def test_prefilter_location_and_company():
  pf = PreFilter(MATCHING)
  assert pf.reason_to_drop(job("Junior Developer", location="Austin, TX")) == "outside Israel"
  assert pf.reason_to_drop(job("Junior Developer", location="Remote")) is None
  assert pf.reason_to_drop(job("Junior Developer", company="badcorp ltd")) == "excluded company"


def test_prefilter_posts():
  pf = PreFilter(MATCHING)
  assert pf.reason_to_drop(post("We're hiring a junior full stack developer in Tel Aviv")) is None
  assert pf.reason_to_drop(post("מגייסים מפתח/ת ג'וניור לצוות שלנו")) is None
  assert pf.reason_to_drop(post("#OpenToWork junior developer looking for my first role")) == "job seeker post"
  assert pf.reason_to_drop(post("Great conference about marketing today")) is not None


def test_activity_id_date():
  # Activity IDs embed their timestamp; this post was seen by the old scanner in Aug 2026.
  assert serper.activity_date("7494718162584662017").strftime("%Y-%m") == "2026-08"


def test_serper_result_keys_dedupe_across_hosts():
  a = serper.lead_from_result({"link": "https://il.linkedin.com/posts/x_hiring-activity-7494718162584662017-ab?utm=1"}, "LinkedIn Post")
  b = serper.lead_from_result({"link": "https://www.linkedin.com/posts/x_hiring-activity-7494718162584662017-ab"}, "LinkedIn Post")
  assert a.key == b.key == "li-post:7494718162584662017"
  j = serper.lead_from_result({"link": "https://il.linkedin.com/jobs/view/junior-dev-at-acme-4471850898"}, "Career site")
  assert j.key == "li-job:4471850898"


def test_parse_linkedin_cards():
  html = """<li><div class="base-card" data-entity-urn="urn:li:jobPosting:4471850898">
    <h3 class="base-search-card__title"> Junior Developer </h3>
    <h4 class="base-search-card__subtitle"><a>Acme</a></h4>
    <span class="job-search-card__location">Haifa, Israel</span>
    <time datetime="2026-09-27"></time></div></li>"""
  [lead] = linkedin_jobs.parse_cards(html)
  assert (lead.key, lead.title, lead.company, lead.location, lead.posted) == (
      "li-job:4471850898", "Junior Developer", "Acme", "Haifa, Israel", "2026-09-27")


def test_parse_telegram_channel():
  html = """<div class="tgme_widget_message" data-post="jobs/42">
    <div class="tgme_widget_message_text">Hiring junior dev<br>Tel Aviv</div>
    <time datetime="2099-01-01T10:00:00+00:00"></time></div>"""
  [lead] = telegram_channels.parse_channel(html, "jobs", 3)
  assert lead.key == "tg:jobs/42" and lead.url == "https://t.me/jobs/42"


def test_telegram_message_escapes_html():
  lead = Lead(key="k", source="LinkedIn Jobs", kind="job", url="https://x.com/?a=1&b=2",
              title="C++ <Dev> & AI_engineer*")
  msg = format_match(lead, Verdict(is_match=True, score=90, role_category="ai_engineer",
                                   seniority="junior", reason="fits"))
  assert "C++ &lt;Dev&gt; &amp; AI_engineer*" in msg
  assert 'href="https://x.com/?a=1&amp;b=2"' in msg


# --- Claude classifier against a local fake API ------------------------------

class _FakeAnthropic(BaseHTTPRequestHandler):
  requests = []

  def do_POST(self):
    body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
    _FakeAnthropic.requests.append((dict(self.headers), body))
    results = [
        {"id": "li-job:1", "is_job_opening": True, "role_category": "full_stack",
         "seniority": "junior", "location_ok": True, "job_title": "Junior FS",
         "company": "Acme", "location": "Tel Aviv", "score": 91, "reason": "exact fit"},
        {"id": "li-post:2", "is_job_opening": False, "role_category": "other",
         "seniority": "unspecified", "location_ok": True, "job_title": "",
         "company": "", "location": "", "score": 5, "reason": "opinion post"},
    ]
    reply = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
        "content": [{"type": "text", "text": json.dumps({"results": results})}],
        "stop_reason": "end_turn", "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 10},
    }
    data = json.dumps(reply).encode()
    self.send_response(200)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(data)))
    self.end_headers()
    self.wfile.write(data)

  def log_message(self, *args):
    pass


def test_claude_classifier_request_and_parsing(monkeypatch):
  server = HTTPServer(("127.0.0.1", 0), _FakeAnthropic)
  threading.Thread(target=server.serve_forever, daemon=True).start()
  monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
  monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
  monkeypatch.setenv("CLAUDE_MODEL", "claude-opus-5")
  from jobscanner.classifier import ClaudeClassifier

  leads = [Lead(key="li-job:1", source="s", kind="job", url="u", title="Junior FS"),
           Lead(key="li-post:2", source="s", kind="post", url="u", text="thoughts")]
  verdicts = ClaudeClassifier(
      {"target_roles": ["Junior Full Stack"], "top_priority_roles": ["ai_engineer"]},
      {"min_score": 60, "min_score_top_priority": 50},
  ).classify(leads)
  server.shutdown()

  assert verdicts["li-job:1"].is_match and verdicts["li-job:1"].score == 91
  assert not verdicts["li-post:2"].is_match
  headers, body = _FakeAnthropic.requests[-1]
  assert body["model"] == "claude-opus-5"
  assert body["fallbacks"] == "default"
  assert "server-side-fallback-2026-07-01" in headers.get("anthropic-beta", "")
  assert body["output_config"]["effort"] == "low"
  assert body["output_config"]["format"]["type"] == "json_schema"
  assert '<lead id="li-job:1">' in body["messages"][0]["content"]
  assert "Top priority for the candidate: AI Engineer roles" in body["system"]


def test_default_model_is_cheap_haiku_without_opus_only_params(monkeypatch):
  server = HTTPServer(("127.0.0.1", 0), _FakeAnthropic)
  threading.Thread(target=server.serve_forever, daemon=True).start()
  monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
  monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
  monkeypatch.delenv("CLAUDE_MODEL", raising=False)
  from jobscanner.classifier import ClaudeClassifier

  ClaudeClassifier({}, {}).classify([Lead(key="li-job:1", source="s", kind="job", url="u")])
  server.shutdown()
  _, body = _FakeAnthropic.requests[-1]
  assert body["model"] == "claude-haiku-4-5"
  assert "fallbacks" not in body and "effort" not in body["output_config"]


@pytest.mark.parametrize("text,years", [
    ("Requirements: 3+ years of experience with Python", 3),
    ("2-4 years of professional software experience", 2),
    ("לפחות 5 שנות ניסיון בפיתוח", 5),
    ("ניסיון של 4 שנים לפחות", 4),
    ("No experience required, great for graduates", None),
    ("Founded 10 years ago, we are hiring juniors", None),
])
def test_min_years_required(text, years):
  from jobscanner.prefilter import min_years_required
  assert min_years_required(text) == years


def test_after_enrich_filter():
  pf = PreFilter({**MATCHING, "drop_if_years_at_least": 4})
  lead = job("Software Engineer")
  lead.text = "Seniority level Mid-Senior level | Employment type Full-time"
  assert pf.reason_to_drop_after_enrich(lead)
  lead.text = "We need 5+ years of backend experience"
  assert pf.reason_to_drop_after_enrich(lead) == "asks for 5+ years"
  lead.text = "0-2 years of experience, fresh graduates welcome"
  assert pf.reason_to_drop_after_enrich(lead) is None


def test_parse_israeli_boards():
  from jobscanner.sources import israeli_boards as ib

  drushim = """<article><a href="/job/38461589/1801f04f/">x</a>
    <h3>Junior Android Developer</h3><span>פלא-קארד</span><span>ללא נסיון</span></article>"""
  [d] = ib.parse_drushim(drushim)
  assert d.key == "drushim:38461589" and d.title == "Junior Android Developer"
  assert d.url == "https://www.drushim.co.il/job/38461589/1801f04f/"

  alljobs = """<div class="open-board" id="job-box-container8819840">
    <a class="N" href="/Search/UploadSingle.aspx?JobID=8819840">מפתח/ת Junior</a>
    <div class="T14">תיגבור 6</div><div class="job-content-top-location">מיקום המשרה: ירושלים</div></div>"""
  [a] = ib.parse_alljobs(alljobs)
  assert (a.key, a.company, a.location) == ("alljobs:8819840", "תיגבור 6", "ירושלים")

  gotfriends = """<div class="item"><a href="/jobslobby/software/ai-engineer/155036/">Junior AI Developer</a>
    <span>מיקום:</span><span>ת"א והמרכז</span><p>תיאור המשרה</p></div>"""
  [g] = ib.parse_gotfriends(gotfriends, "ai-engineer")
  assert g.key == "gotfriends:155036" and g.location == 'ת"א והמרכז' and g.enriched


def test_freehire_job_to_lead():
  from jobscanner.sources import freehire

  lead = freehire.to_lead({
      "public_slug": "junior-ai-mayven-3ouv4qyf", "title": "Junior AI & Data Systems Developer",
      "company": "Mayven", "location": "Tel Aviv-Yafo", "posted_at": "2026-09-27T00:00:00Z",
      "url": "https://www.comeet.com/jobs/mayven/0B.002/x", "description": "Build LLM pipelines",
      "enrichment": {"seniority": "junior", "category": "ml_ai"},
  })
  assert lead.key == "freehire:junior-ai-mayven-3ouv4qyf" and lead.enriched
  assert lead.posted == "2026-09-27" and lead.url.startswith("https://www.comeet.com")
  assert "seniority: junior" in lead.text and "Build LLM pipelines" in lead.text


def test_same_job_from_two_sources_is_sent_once(tmp_path):
  from jobscanner.state import SeenState

  li = Lead(key="li-job:1", source="LinkedIn Jobs", kind="job", url="u",
            title="Junior Full Stack Developer", company="Glassix Ltd")
  fh = Lead(key="freehire:x", source="freehire", kind="job", url="u2",
            title="Junior Full-Stack Developer", company="Glassix")
  other = Lead(key="freehire:y", source="freehire", kind="job", url="u3",
               title="Junior Full Stack Developer", company="Wix")
  state = SeenState(str(tmp_path / "seen.json"))
  assert [l.key for l in state.dedupe([li, fh, other])] == ["li-job:1", "freehire:y"]

  state.mark_lead(li, "sent")  # next run: the freehire copy is recognised as already sent
  assert [l.key for l in state.dedupe([fh])] == []


def test_jobposting_jsonld():
  from jobscanner.http import jobposting_text

  html = """<script type="application/ld+json">{"@type": "JobPosting", "title": "Junior Dev",
    "datePosted": "2026-09-17T09:05:19", "hiringOrganization": {"name": "Acme"},
    "description": "&lt;p&gt;Build APIs&lt;/p&gt;"}</script>"""
  text, posted = jobposting_text(html)
  assert "Junior Dev" in text and "Acme" in text and "Build APIs" in text and "<p>" not in text
  assert posted == "2026-09-17"


def test_ai_engineer_is_top_priority():
  from jobscanner.classifier import Rules, _to_verdict

  rules = Rules({"top_priority_roles": ["ai_engineer"]},
                {"min_score": 60, "min_score_top_priority": 50})
  base = {"is_job_opening": True, "seniority": "junior", "location_ok": True, "score": 55,
          "job_title": "", "company": "", "location": "", "reason": ""}
  ai = _to_verdict({**base, "id": "a", "role_category": "ai_engineer"}, rules)
  fs = _to_verdict({**base, "id": "b", "role_category": "full_stack"}, rules)
  assert ai.is_match and ai.priority  # 55 passes the lower AI bar (50)
  assert not fs.is_match and not fs.priority  # 55 fails the normal bar (60)

  lead = Lead(key="k", source="s", kind="job", url="u", title="AI Engineer")
  assert format_match(lead, ai).startswith("🔥 <b>TOP PRIORITY</b>")
