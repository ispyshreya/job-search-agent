"""The application tracker: one CSV per user, written atomically, backed up before changes."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

BASE_COLUMNS = ["id", "date_found", "company", "role", "location", "work_arrangement", "url", "source",
                "posted_date", "deadline", "pay", "years_required", "rule_score", "fit_score", "why_fit",
                "verified", "status", "status_date", "next_action", "next_action_date", "contact", "notes",
                "posting_id", "requisition_id", "possible_duplicate_of", "decision_reason"]
STATUSES = ["new", "drafted", "ready-to-submit", "applied", "interviewing", "offer", "accepted",
            "closed", "withdrawn", "on-hold", "skipped", "needs-user"]
# Why a posting was turned down. Recorded as evidence only: nothing here changes the profile by itself.
REASONS = ["location", "commute", "relocation", "too_senior", "too_junior", "unrelated", "pay", "hours_or_shift",
           "language", "contract_type", "company", "requirements_gap", "no_description", "not_interested", "other"]
CLOSING = {"skipped", "withdrawn", "closed"}
OPEN_STATUSES = {"new", "drafted", "ready-to-submit", "applied", "interviewing", "offer", "on-hold", "needs-user"}
TRACKING_PARAMS = re.compile(r"^(utm_.*|ref|source|src|jpt|trk|refid|gclid|fbclid|lever-source.*|gh_src)$", re.I)
CORP_SUFFIX = re.compile(r"\b(inc|llc|ltd|corp|corporation|co|company|gmbh|plc|sa|ag|group|holdings)\b\.?", re.I)


def norm_url(url: str | None) -> str:
    if not url:
        return ""
    p = urlsplit(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query) if not TRACKING_PARAMS.match(k)]
    path = p.path.rstrip("/")
    return urlunsplit((p.scheme.lower() or "https", p.netloc.lower().removeprefix("www."), path, urlencode(sorted(q)), ""))


def norm_company(name: str | None) -> str:
    n = CORP_SUFFIX.sub("", (name or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", n).strip()


def norm_title(title: str | None) -> str:
    t = (title or "").lower()
    t = re.sub(r"\(.*?\)", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def job_key(company: str, title: str, location: str | None = None) -> str:
    base = f"{norm_company(company)}|{norm_title(title)}|{norm_title(location or '')}"
    return hashlib.sha1(base.encode()).hexdigest()[:12]


def as_row(job: dict) -> dict:
    """The fields matching looks at, from either a job or a tracker row."""
    return {"id": job.get("id") or "", "company": job.get("company", ""),
            "role": job.get("title") or job.get("role", ""), "location": job.get("location") or "",
            "url": job.get("url") or "", "posting_id": job.get("posting_id") or "",
            "requisition_id": str(job.get("requisition_id") or "")}


def match(rows: list[dict], job: dict) -> tuple[dict | None, dict | None]:
    """(the same posting, or None; a row that merely looks similar, or None).

    ATS posting or requisition id decides first, then canonical URL. Company, title and location alone never
    merge two entries that carry identifiers; they only flag a possible duplicate.
    """
    new = as_row(job)
    url = norm_url(new["url"])
    company, title, place = norm_company(new["company"]), norm_title(new["role"]), norm_title(new["location"])
    similar = None
    for r in rows:
        r_company, r_title = norm_company(r.get("company")), norm_title(r.get("role"))
        r_place = norm_title(r.get("location"))
        looks_alike = (r_company, r_title) == (company, title) and (not place or not r_place or place == r_place)
        pid, r_pid = new["posting_id"], r.get("posting_id") or ""
        req, r_req = new["requisition_id"], r.get("requisition_id") or ""
        if pid and pid == r_pid:
            return r, None
        if req and req == r_req and company == r_company and title == r_title and place == r_place:
            return r, None
        two_postings = pid and r_pid and pid.rsplit(":", 1)[0] == r_pid.rsplit(":", 1)[0]
        two_requisitions = req and r_req and req != r_req and company == r_company
        if not (two_postings or two_requisitions):
            if url and norm_url(r.get("url")) == url:
                return r, None
            if new["id"] and r.get("id") == new["id"]:
                return r, None
            anonymous = not any((url, pid, req, r.get("url"), r_pid, r_req))
            if anonymous and (r_company, r_title, r_place) == (company, title, place):
                return r, None
        if looks_alike:
            similar = similar or r
    return None, similar


class Tracker:
    def __init__(self, path: Path, extra_fields: list[str] | None = None):
        self.path = Path(path)
        self.extra = [f for f in (extra_fields or []) if f not in BASE_COLUMNS]
        self.columns = BASE_COLUMNS + self.extra
        self.rows: list[dict] = []
        if self.path.exists():
            with open(self.path, encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                for col in reader.fieldnames or []:
                    if col not in self.columns:
                        self.columns.append(col)
                self.rows = [dict(r) for r in reader]

    # -- persistence --
    def save(self, backup: bool = True) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if backup and self.path.exists():
            bdir = self.path.parent / "backups"
            bdir.mkdir(exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            shutil.copy2(self.path, bdir / f"tracker-{stamp}.csv")
            olds = sorted(bdir.glob("tracker-*.csv"))
            for old in olds[:-20]:  # keep the 20 newest backups
                old.unlink()
        tmp = self.path.with_suffix(".csv.tmp")
        with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=self.columns, extrasaction="ignore")
            w.writeheader()
            for r in self.rows:
                w.writerow({c: r.get(c, "") for c in self.columns})
        os.replace(tmp, self.path)

    # -- lookups --
    def find_duplicate(self, job: dict) -> dict | None:
        return match(self.rows, job)[0]

    def get(self, row_id: str) -> dict:
        for r in self.rows:
            if r["id"] == row_id:
                return r
        raise KeyError(f"No tracker row with id {row_id}")

    # -- mutations --
    def add(self, job: dict, evaluation: dict | None = None, status: str = "new") -> tuple[dict, bool]:
        """Add a job. Returns (row, created). Never adds duplicates; similar entries are flagged."""
        dup, similar = match(self.rows, job)
        if dup:
            return dup, False
        today = dt.date.today().isoformat()
        pay = job.get("pay_text") or ""
        if not pay and (job.get("pay_min") or job.get("pay_max")):
            pay = f"{job.get('pay_min') or ''}-{job.get('pay_max') or ''} {job.get('pay_period') or ''}".strip()
        row = {c: "" for c in self.columns}
        base = job.get("id") or job_key(job.get("company", ""), job.get("title", ""), job.get("location"))
        taken, row_id, n = {r.get("id") for r in self.rows}, base, 1
        while row_id in taken:
            n += 1
            row_id = f"{base}-{n}"
        row.update({
            "id": row_id,
            "date_found": today, "company": job.get("company", ""), "role": job.get("title", ""),
            "location": job.get("location", ""), "work_arrangement": job.get("work_arrangement", ""),
            "url": job.get("url", ""), "source": job.get("source", ""), "posted_date": job.get("posted_date") or "",
            "deadline": job.get("deadline") or "", "pay": pay,
            "years_required": "" if job.get("years_required") is None else f"{job['years_required']:g}",
            "verified": "yes" if job.get("verified") else "unverified",
            "status": status, "status_date": today,
            "posting_id": job.get("posting_id") or "", "requisition_id": str(job.get("requisition_id") or ""),
            "possible_duplicate_of": similar.get("id", "") if similar else "",
        })
        if evaluation:
            row["rule_score"] = str(evaluation["rule_score"])
            if not row.get("why_fit"):
                good = [b["why"] for b in evaluation["breakdown"] if (b["score"] or 0) >= 0.75][:3]
                row["why_fit"] = "; ".join(good)
        for f in self.extra:
            v = (job.get("extra") or {}).get(f)
            if v is not None:
                row[f] = str(v)
        self.rows.append(row)
        return row, True

    def update(self, row_id: str, **fields) -> dict:
        row = self.get(row_id)
        if "status" in fields:
            if fields["status"] not in STATUSES:
                raise ValueError(f"status must be one of {STATUSES}")
            fields.setdefault("status_date", dt.date.today().isoformat())
        note = fields.pop("note", None)
        reason = fields.get("decision_reason")
        if reason:
            if reason not in REASONS:
                raise ValueError(f"decision_reason must be one of {REASONS}")
            if (fields.get("status") or row.get("status")) not in CLOSING:
                raise ValueError("a decision_reason goes with a skipped, withdrawn or closed posting")
        for k, v in fields.items():
            if k not in self.columns:
                raise KeyError(f"Unknown column {k}")
            row[k] = "" if v is None else str(v)
        if note:
            stamp = dt.date.today().isoformat()
            row["notes"] = (row.get("notes", "") + f" | {stamp}: {note}").lstrip(" |")
        return row


def log_history(path: Path, event: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    event = {"at": dt.datetime.now().isoformat(timespec="seconds"), **event}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def read_history(path: Path, limit: int = 20) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        lines = [json.loads(l) for l in f if l.strip()]
    return lines[-limit:]
