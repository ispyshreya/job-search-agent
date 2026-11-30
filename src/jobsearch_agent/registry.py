"""Employers seen so far: their applicant-tracking system, public board and what came of it."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import yaml

from . import paths
from .discover import ADAPTERS, valid_board_id
from .tracker import Tracker, norm_company

BOARD_URLS = {"greenhouse": "https://boards.greenhouse.io/{}", "lever": "https://jobs.lever.co/{}",
              "ashby": "https://jobs.ashbyhq.com/{}", "smartrecruiters": "https://jobs.smartrecruiters.com/{}"}
APPLIED = {"applied", "interviewing", "offer", "accepted"}
SEED_FILE = "seed-boards.yaml"
INTERVIEWED = {"interviewing", "offer", "accepted"}


def load_seed(path: Path | None = None) -> list[dict]:
    """Employer boards to start from. Raises ValueError on an entry the engine couldn't safely read."""
    path = Path(path) if path else paths.ENGINE_ROOT / "configuration" / SEED_FILE
    entries = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("boards") or []
    for e in entries:
        if not (isinstance(e, dict) and e.get("name") and e.get("ats") in ADAPTERS
                and valid_board_id(e["ats"], e.get("id"))):
            raise ValueError(f"{path.name}: unusable entry {e!r}")
    return entries


class Registry:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.companies: list[dict] = []
        if self.path.exists():
            self.companies = json.loads(self.path.read_text(encoding="utf-8"))["companies"]

    def find(self, ats: str | None, board_id: str | None, name: str = "") -> dict | None:
        for c in self.companies:
            if ats and board_id:
                if c["ats"] == ats and (c["board_id"] or "").lower() == board_id.lower():
                    return c
            elif not c["ats"] and norm_company(c["name"]) == norm_company(name):
                return c
        return None

    def record(self, name: str, ats: str | None, board_id: str | None, careers_url: str | None = None,
               origin: str = "alert") -> dict:
        """Remember an employer. origin "profile" means the board is only known because the profile lists it."""
        entry = self.find(ats, board_id, name)
        if entry:
            if origin != "profile":
                entry["origin"] = origin
            return entry
        if not careers_url and ats in BOARD_URLS and board_id:
            careers_url = BOARD_URLS[ats].format(board_id)
        elif not careers_url and ats == "workday" and board_id and "/" in board_id:
            host, site = board_id.split("/", 1)
            careers_url = f"https://{host}.myworkdayjobs.com/{site}"
        entry = {"name": name, "ats": ats, "board_id": board_id, "careers_url": careers_url, "enabled": True,
                 "origin": origin, "last_checked": None, "jobs_found": 0}
        self.companies.append(entry)
        return entry

    def checked(self, ats: str, board_id: str, jobs_found: int) -> None:
        entry = self.find(ats, board_id)
        if entry:
            entry["last_checked"] = dt.datetime.now().isoformat(timespec="seconds")
            entry["jobs_found"] = jobs_found

    def boards(self) -> list[dict]:
        """Extra boards the CLI can read, shaped like profile search sources."""
        return [{"type": c["ats"], "id": c["board_id"], "name": c["name"]} for c in self.companies
                if c.get("enabled", True) and c.get("origin") != "profile" and c["ats"] in ADAPTERS and c["board_id"]]

    def summary(self, tracker: Tracker) -> list[dict]:
        out = []
        for c in self.companies:
            rows = [r for r in tracker.rows if norm_company(r.get("company")) == norm_company(c["name"])]
            out.append({**c, "applications": sum(r.get("status") in APPLIED for r in rows),
                        "interviews": sum(r.get("status") in INTERVIEWED for r in rows)})
        return out

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"companies": self.companies}, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
