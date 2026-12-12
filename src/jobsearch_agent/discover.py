"""Discovery adapters for public applicant-tracking-system (ATS) job boards.

All endpoints here are public, unauthenticated JSON APIs that employers publish
for their own career pages. No scraping of login-walled sites, and no LinkedIn.
Workday is read from its listing search only, so those jobs have no description. SmartRecruiters details are read
only for postings worth reading (see enrich_smartrecruiters).
Each adapter returns raw dicts normalized to schemas/job.schema.json.
"""
from __future__ import annotations

import datetime as dt
import re
from concurrent.futures import ThreadPoolExecutor

from . import jobs, net

WORKERS = 4
_BOARD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%-]*")
_WORKDAY_ID = re.compile(r"([a-z0-9-]+)\.(wd\d+)/([A-Za-z0-9_-]+)")
WORKDAY_PAGE = 20
WORKDAY_MAX_PAGES = 2  # per search
SR_PAGE = 100
SR_MAX_PAGES = 10        # at most 1,000 postings per company per run
SR_DETAIL_BUDGET = 20    # posting detail reads per run
WORKDAY_DETAIL_BUDGET = 15   # Workday description reads per run, inside the shared Workday request budget
_WD_JOB_URL = re.compile(r"https://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/([A-Za-z0-9_-]+)/job/"
                         r"([A-Za-z0-9_.%()~,+-]+(?:/[A-Za-z0-9_.%()~,+-]+)*)")
_SR_ID = re.compile(r"smartrecruiters:([A-Za-z0-9][A-Za-z0-9._%-]*):([A-Za-z0-9-]{1,64})")


def _get_json(url: str):
    return net.default().get_json(url)


def _post_json(url: str, body: dict):
    return net.default().post_json(url, body)


def valid_board_id(ats: str, board_id) -> bool:
    return bool((_WORKDAY_ID if ats == "workday" else _BOARD_ID).fullmatch(str(board_id or "")))


def _ids(source: str, posting, requisition=None) -> dict:
    """ATS identifiers used to tell postings apart."""
    out = {}
    if posting not in (None, ""):
        out["posting_id"] = f"{source}:{posting}"
    if requisition not in (None, ""):
        out["requisition_id"] = str(requisition)
    return out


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
            **_ids(f"greenhouse:{token}", j.get("id"), j.get("requisition_id")),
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
            "verified": True, **_ids(f"lever:{company_slug}", j.get("id")),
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
            "verified": True, **_ids(f"ashby:{org}", j.get("id")),
        }
        out.append(jobs.normalize(raw, source=f"ashby:{org}"))
    return out


class Truncated(Exception):
    """The page limit was reached before the listing ended."""


def smartrecruiters(company_id: str, company: str | None = None) -> list[dict]:
    """Every posting up to the page cap. A failure after the first page keeps what was read (Partial)."""
    found: dict[str, dict] = {}
    total = 0
    for page in range(SR_MAX_PAGES):
        offset = page * SR_PAGE
        try:
            data = _get_json(f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings"
                             f"?limit={SR_PAGE}&offset={offset}")
        except Exception as e:
            if found:
                raise Partial(list(found.values()), e) from e
            raise
        total = data.get("totalFound") or total
        content = data.get("content", [])
        for j in content:
            if j.get("id") and str(j["id"]) not in found:
                found[str(j["id"])] = _sr_job(j, company_id, company)
        if len(content) < SR_PAGE or (total and offset + SR_PAGE >= total):
            return list(found.values())
    if total and len(found) < total:
        raise Partial(list(found.values()), Truncated(f"read {len(found)} of {total} postings (page limit)"))
    return list(found.values())


def _sr_job(j: dict, company_id: str, company: str | None) -> dict:
    loc = j.get("location") or {}
    desc = ""
    return jobs.normalize({
        "title": j.get("name", ""), "company": company or (j.get("company") or {}).get("name") or company_id,
        "location": ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x),
        "work_arrangement": "remote" if loc.get("remote") else None,
        "url": f"https://jobs.smartrecruiters.com/{company_id}/{j.get('id')}",
        "posted_date": _iso(j.get("releasedDate")), "description": desc, "verified": True,
        **_ids(f"smartrecruiters:{company_id}", j.get("id"), j.get("refNumber")),
    }, source=f"smartrecruiters:{company_id}")


def _sr_detail_url(job: dict) -> str | None:
    """The one place a SmartRecruiters detail is read from, built from validated ids; never from a response."""
    m = _SR_ID.fullmatch(str(job.get("posting_id") or ""))
    return f"https://api.smartrecruiters.com/v1/companies/{m.group(1)}/postings/{m.group(2)}" if m else None


def _wd_detail_url(job: dict) -> str | None:
    """The Workday detail endpoint for a posting on a board's own public address; anything odd gives None."""
    m = _WD_JOB_URL.fullmatch(str(job.get("url") or ""))
    if not m or any(seg in (".", "..") for seg in m.group(4).split("/")):
        return None
    tenant, shard, site, rest = m.groups()
    url = f"https://{tenant}.{shard}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/job/{rest}"
    try:
        net.check_detail(url)
    except net.BlockedURL:
        return None
    return url


def _read_details(todo: list[tuple[dict, str]], budget: int, text_of) -> dict:
    result = {"read": 0, "failed": 0, "left_for_next_run": 0, "stopped": False}
    for n, (job, url) in enumerate(todo):
        if result["read"] + result["failed"] >= budget:
            result["left_for_next_run"] = len(todo) - n
            break
        try:
            data = net.default().get_detail(url)
        except net.Held:
            result["stopped"], result["left_for_next_run"] = True, len(todo) - n
            break
        except net.StatusError as e:
            if e.code == 429:
                result["stopped"], result["left_for_next_run"] = True, len(todo) - n
                break
            result["failed"] += 1
            continue
        except Exception:
            result["failed"] += 1
            continue
        text = text_of(data)
        if text.strip():
            job["description"] = text
            result["read"] += 1
        else:
            result["failed"] += 1
    return result


def enrich_workday(items: list[dict], budget: int = WORKDAY_DETAIL_BUDGET) -> dict:
    """Fill in Workday descriptions from each posting's public detail endpoint. Same limits as the listing calls."""
    todo, seen = [], set()
    for job in items:
        url = _wd_detail_url(job)
        if url and not (job.get("description") or "").strip() and url not in seen:
            seen.add(url)
            todo.append((job, url))
    return _read_details(todo, budget, lambda d: jobs.strip_html(((d or {}).get("jobPostingInfo") or {})
                                                                 .get("jobDescription", "")))


def enrich_smartrecruiters(items: list[dict], budget: int = SR_DETAIL_BUDGET) -> dict:
    """Fill in descriptions by reading posting details, at most `budget` a run. Mutates the postings.

    Read-only GETs on the approved SmartRecruiters host: paced, cached, deduplicated. A rate limit or suspension
    stops the reads quietly; the rest wait for the next run.
    """
    todo, seen = [], set()
    for job in items:
        url = _sr_detail_url(job)
        if url and not (job.get("description") or "").strip() and url not in seen:
            seen.add(url)
            todo.append((job, url))
    result = {"read": 0, "failed": 0, "left_for_next_run": 0, "stopped": False}
    for n, (job, url) in enumerate(todo):
        if result["read"] + result["failed"] >= budget:
            result["left_for_next_run"] = len(todo) - n
            break
        try:
            data = net.default().get_detail(url)
        except net.Held:
            result["stopped"], result["left_for_next_run"] = True, len(todo) - n
            break
        except net.StatusError as e:
            if e.code == 429:
                result["stopped"], result["left_for_next_run"] = True, len(todo) - n
                break
            result["failed"] += 1
            continue
        except Exception:
            result["failed"] += 1
            continue
        secs = (data.get("jobAd") or {}).get("sections") or {}
        text = "\n".join(jobs.strip_html((secs.get(k) or {}).get("text", "")) for k in
                         ("jobDescription", "qualifications", "additionalInformation") if secs.get(k))
        if text.strip():
            job["description"] = text
            result["read"] += 1
        else:
            result["failed"] += 1
    return result


def workday_date(text: str | None) -> str | None:
    """'Posted 5 Days Ago' -> an ISO date. '30+ days' counts as 31."""
    t = (text or "").lower()
    if "today" in t:
        days = 0
    elif "yesterday" in t:
        days = 1
    else:
        m = re.search(r"(\d+)(\+?)\s*days? ago", t)
        if not m:
            return None
        days = int(m.group(1)) + (1 if m.group(2) else 0)
    return (dt.date.today() - dt.timedelta(days=days)).isoformat()


def _workday_location(text: str, path: str) -> str:
    """Listing location, filled out from the posting path (/job/Miami-FL/...) when it names no state."""
    text = (text or "").strip()
    parts = path.strip("/").split("/")
    if len(parts) < 3 or re.search(r",\s*[A-Z]{2}\b|remote", text, re.I):
        return text
    place = re.sub(r"-+", " ", parts[1]).strip()
    place = re.sub(r" ([A-Z]{2})$", r", \1", place)
    if not text or re.fullmatch(r"\d+ locations?", text, re.I):
        return place
    return text if place.lower() in text.lower() else f"{text}; {place}"


def workday(board: str, company: str | None = None, queries: list[str] | None = None) -> list[dict]:
    tenant, shard, site = _WORKDAY_ID.fullmatch(board).groups()
    host = f"https://{tenant}.{shard}.myworkdayjobs.com"
    url = f"{host}/wday/cxs/{tenant}/{site}/jobs"
    found: dict[str, dict] = {}
    for query in queries or [""]:
        total = 0
        for page in range(WORKDAY_MAX_PAGES):
            offset = page * WORKDAY_PAGE
            try:
                data = _post_json(url, {"appliedFacets": {}, "limit": WORKDAY_PAGE, "offset": offset,
                                        "searchText": query[:100]})
            except Exception as e:
                if found:
                    raise Partial(list(found.values()), e) from e
                raise
            total = total or data.get("total", 0)  # later pages report 0
            items = data.get("jobPostings", [])
            for j in items:
                path = j.get("externalPath") or ""
                if not path.startswith("/job/") or not j.get("title") or path in found:
                    continue
                req = next((b for b in j.get("bulletFields") or []
                            if re.fullmatch(r"[A-Za-z]{0,6}[-_]?\d{3,}[-_A-Za-z0-9]*", str(b))), None)
                found[path] = jobs.normalize({
                    "title": j["title"], "company": company or tenant, "url": f"{host}/{site}{path}",
                    "location": _workday_location(j.get("locationsText"), path),
                    "posted_date": workday_date(j.get("postedOn")), "description": "", "verified": False,
                    **_ids(f"workday:{board}", path.rsplit("/", 1)[-1], req),
                }, source=f"workday:{board}")
            if not items or offset + WORKDAY_PAGE >= total:
                break
    return list(found.values())


class Partial(Exception):
    """A source failed part-way; `found` holds what was read before that."""

    def __init__(self, found: list[dict], cause: Exception):
        super().__init__(str(cause))
        self.found, self.cause = found, cause


ADAPTERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters,
            "workday": workday}


def fetch_source(src: dict) -> tuple[list[dict], str | None]:
    """Run one configured source. Returns (jobs, error_message)."""
    fn = ADAPTERS.get(src["type"])
    if not fn:
        return [], f"{src['type']} sources are handled by Claude (web search / browser), not the CLI"
    label = f"{src['type']}:{src.get('id')}"
    if not valid_board_id(src["type"], src.get("id")):
        return [], f"{label} has a missing or invalid board id"
    extra = {"queries": src.get("queries")} if src["type"] == "workday" else {}
    try:
        return fn(src["id"], src.get("name"), **extra), None
    except Partial as p:
        return p.found, f"{label} {_explain(p.cause)}; results are incomplete"
    except Exception as e:  # one source must never stop the run, whatever it returns
        return [], f"{label} {_explain(e)}"


def _explain(error: Exception) -> str:
    if isinstance(error, Truncated):
        return f"{error}; results are incomplete"
    if isinstance(error, net.Held):
        return f"skipped: {error}"
    if isinstance(error, net.StatusError):
        if error.code == 429:
            return "was rate limited (HTTP 429); try again later"
        hint = " (wrong board id?)" if error.code == 404 else ""
        return f"returned HTTP {error.code}{hint}"
    return f"failed: {type(error).__name__}: {str(error)[:200]}"


def fetch_all(sources: list[dict], workers: int = WORKERS) -> list[tuple[dict, list[dict], str | None]]:
    """Fetch sources a few at a time, Workday boards strictly one after another. Results keep the given order."""
    if not sources:
        return []
    results: list = [None] * len(sources)
    queued = [i for i, s in enumerate(sources) if s["type"] == "workday"]

    def run(indexes):
        for i in indexes:
            results[i] = fetch_source(sources[i])
    batches = [[i] for i in range(len(sources)) if i not in queued] + ([queued] if queued else [])
    batches.sort(key=lambda b: b != queued)  # start the slow Workday queue first
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(run, batches))
    return [(src, *result) for src, result in zip(sources, results)]


def recent(job: dict, days: int | None) -> bool:
    if not days or not job.get("posted_date"):
        return True
    try:
        posted = dt.date.fromisoformat(job["posted_date"][:10])
    except ValueError:
        return True
    return (dt.date.today() - posted).days <= days
