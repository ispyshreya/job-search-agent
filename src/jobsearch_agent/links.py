"""Build click-through job-board search URLs from the profile.

The agent never scrapes or automates LinkedIn or other login-walled boards. These
links are for the user to open; they paste back anything interesting.
"""
from __future__ import annotations

from urllib.parse import quote_plus


def _remote(loc: dict) -> bool:
    return loc["name"].strip().lower() == "remote"


def board_url(board: str, query: str, loc: dict | None, days: int) -> str:
    q = quote_plus(query)
    where = (loc.get("search_as") or loc["name"]) if loc else ""
    place = "" if (loc is None or _remote(loc)) else quote_plus(where)
    remote_place = quote_plus(loc.get("remote_scope") or "United States") if loc and _remote(loc) else place
    if board == "linkedin":
        url = f"https://www.linkedin.com/jobs/search/?keywords={q}&location={remote_place}&f_TPR=r{days * 86400}"
        return url + ("&f_WT=2" if loc and _remote(loc) else "")
    if board == "indeed":
        return f"https://www.indeed.com/jobs?q={q}&l={'remote' if loc and _remote(loc) else place}&fromage={days}"
    if board == "glassdoor":
        return f"https://www.glassdoor.com/Job/jobs.htm?sc.keyword={q}&locKeyword={place or 'remote'}&fromAge={days}"
    if board == "ziprecruiter":
        return f"https://www.ziprecruiter.com/jobs-search?search={q}&location={place or 'remote'}&days={days}"
    if board == "usajobs":
        return f"https://www.usajobs.gov/Search/Results?k={q}&l={place}"
    if board == "dice":
        return f"https://www.dice.com/jobs?q={q}&location={place}"
    if board == "idealist":
        return f"https://www.idealist.org/en/jobs?q={q}"
    domain = {"wellfound": "wellfound.com/jobs", "builtin": "builtin.com/job", "handshake": "joinhandshake.com"}.get(board, board)
    return "https://www.google.com/search?q=" + quote_plus(f"site:{domain} {query} {where}".strip())


def default_queries(prof: dict) -> list[str]:
    """Explicit search.queries, else target titles plus the first phrase of each title-synonym family."""
    s, ob = prof["search"], prof["objectives"]
    if s.get("queries"):
        return s["queries"]
    wanted = ob["target_titles"] + [phrases[0] for phrases in (ob.get("title_synonyms") or {}).values()]
    unique: dict[str, str] = {}
    for q in wanted:
        unique.setdefault(q.lower(), q)
    return list(unique.values())


def search_links(prof: dict) -> list[dict]:
    s, ob = prof["search"], prof["objectives"]
    queries = default_queries(prof)
    locs = ob.get("locations") or [None]
    days = min(int(s.get("recency_days") or 7), 30)
    out = []
    for board in s.get("job_boards", []):
        for loc in locs:
            for q in queries:
                out.append({"board": board, "query": q, "location": loc["name"] if loc else "any",
                            "url": board_url(board, q, loc, days)})
    return out


def links_markdown(prof: dict) -> str:
    rows = search_links(prof)
    lines = ["# Job-board searches (open these yourself)", "",
             "Skim each link and paste back any postings that look good. The agent will verify, score and track them.", ""]
    current = None
    for r in rows:
        head = f"## {r['board'].title()}: {r['location']}"
        if head != current:
            lines += ["", head]
            current = head
        lines.append(f"- [{r['query']}]({r['url']})")
    return "\n".join(lines) + "\n"
