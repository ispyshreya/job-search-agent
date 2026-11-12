"""Discovery adapters for public applicant-tracking-system (ATS) job boards.

All endpoints here are public, unauthenticated JSON APIs that employers publish
for their own career pages. No scraping of login-walled sites, and no LinkedIn.
Each adapter returns raw dicts normalized to schemas/job.schema.json.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.error
import urllib.request

from . import jobs

UA = "job-search-agent/0.1 (+https://github.com/job-search-agent)"
TIMEOUT = 25


def _get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _iso(ts) -> str | None:
    if ts in (None, ""):
        return None
    if isinstance(ts, (int, float)):
        return dt.datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts, dt.timezone.utc).date().isoformat()
    return str(ts)[:10]


def greenhouse(token: str, company: str | None = None) -> list[dict]:
    data = _get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
    out = []
    for j in data.get("jobs", []):
        out.append(jobs.normalize({
            "title": j.get("title", ""), "company": company or j.get("company_name") or token,
            "location": (j.get("location") or {}).get("name", ""), "url": j.get("absolute_url", ""),
            "posted_date": _iso(j.get("first_published") or j.get("updated_at")),
            "description": j.get("content", ""), "verified": True,
        }, source=f"greenhouse:{token}"))
    return out


def lever(company_slug: str, company: str | None = None) -> list[dict]:
    data = _get_json(f"https://api.lever.co/v0/postings/{company_slug}?mode=json")
    out = []
    for j in data:
        cats = j.get("categories") or {}
        sal = j.get("salaryRange") or {}
        raw = {
            "title": j.get("text", ""), "company": company or company_slug,
            "location": cats.get("location", ""), "employment_type": cats.get("commitment"),
            "url": j.get("hostedUrl", ""), "posted_date": _iso(j.get("createdAt")),
            "description": (j.get("descriptionPlain") or "") + "\n" + "\n".join(
                (l.get("text", "") + "\n" + jobs.strip_html(l.get("content", ""))) for l in j.get("lists", [])),
            "work_arrangement": {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite"}.get(
                (j.get("workplaceType") or "").lower(), None),
            "verified": True,
        }
        if sal.get("min") or sal.get("max"):
            raw.update(pay_min=sal.get("min"), pay_max=sal.get("max"), pay_currency=sal.get("currency"),
                       pay_period={"per-year-salary": "year", "per-hour-wage": "hour"}.get(sal.get("interval"), "year"))
        out.append(jobs.normalize(raw, source=f"lever:{company_slug}"))
    return out


def ashby(org: str, company: str | None = None) -> list[dict]:
    data = _get_json(f"https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true")
    out = []
    for j in data.get("jobs", []):
        comp = j.get("compensation") or {}
        raw = {
            "title": j.get("title", ""), "company": company or org, "location": j.get("location", ""),
            "employment_type": j.get("employmentType"), "url": j.get("jobUrl", ""),
            "posted_date": _iso(j.get("publishedAt")), "description": j.get("descriptionPlain") or j.get("descriptionHtml", ""),
            "work_arrangement": "remote" if j.get("isRemote") else {"Remote": "remote", "Hybrid": "hybrid", "OnSite": "onsite"}.get(j.get("workplaceType")),
            "pay_text": comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary"),
            "verified": True,
        }
        out.append(jobs.normalize(raw, source=f"ashby:{org}"))
    return out


def smartrecruiters(company_id: str, company: str | None = None, with_details: bool = False) -> list[dict]:
    data = _get_json(f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings?limit=100")
    out = []
    for j in data.get("content", []):
        loc = j.get("location") or {}
        desc = ""
        if with_details and j.get("ref"):
            try:
                d = _get_json(j["ref"])
                secs = (d.get("jobAd") or {}).get("sections") or {}
                desc = "\n".join(jobs.strip_html((secs.get(k) or {}).get("text", "")) for k in
                                 ("jobDescription", "qualifications", "additionalInformation"))
            except (urllib.error.URLError, TimeoutError, ValueError):
                desc = ""
        out.append(jobs.normalize({
            "title": j.get("name", ""), "company": company or (j.get("company") or {}).get("name") or company_id,
            "location": ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x),
            "work_arrangement": "remote" if loc.get("remote") else None,
            "url": f"https://jobs.smartrecruiters.com/{company_id}/{j.get('id')}",
            "posted_date": _iso(j.get("releasedDate")), "description": desc, "verified": True,
        }, source=f"smartrecruiters:{company_id}"))
    return out


ADAPTERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters}


def fetch_source(src: dict) -> tuple[list[dict], str | None]:
    """Run one configured source. Returns (jobs, error_message)."""
    fn = ADAPTERS.get(src["type"])
    if not fn:
        return [], f"{src['type']} sources are handled by Claude (web search / browser), not the CLI"
    try:
        return fn(src["id"], src.get("name")), None
    except urllib.error.HTTPError as e:
        return [], f"{src['type']}:{src.get('id')} returned HTTP {e.code} (wrong board id?)"
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        return [], f"{src['type']}:{src.get('id')} failed: {e}"


def recent(job: dict, days: int | None) -> bool:
    if not days or not job.get("posted_date"):
        return True
    try:
        posted = dt.date.fromisoformat(job["posted_date"][:10])
    except ValueError:
        return True
    return (dt.date.today() - posted).days <= days
