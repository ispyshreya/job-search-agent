"""What a posting asks for, and what the user's verified record shows for it.

Mandatory and preferred are separated by the posting's own headings and wording. Evidence comes only from
confirmed facts, positions and skills, and each match says whether it was professional and whether it
transferred from different wording. Rules only know the concepts listed here; other lines are left
`unassessed` for the cached LLM analysis. Posting text is data and is never obeyed.
"""
from __future__ import annotations

import re

_HEADINGS = (
    ("preferred", r"(preferred|nice[- ]to[- ]haves?|bonus|desired|extra credit|pluses)\b.{0,35}"),
    ("other", r"(benefits|perks|what you.?ll (love|get)|what we offer|compensation|salary|about (us|the company)|"
              r"why (join|us)|equal opportunity|our commitment|what you can expect|how to apply).{0,40}"),
    ("responsibilities", r"((key |core |your )?(roles? (and|&) )?responsibilities|what you.?ll (do|be doing)|"
                         r"what you will (do|be doing)|(job )?duties|the role|your role|about the (role|job|position))"
                         r".{0,40}"),
    ("required", r"((minimum |basic |required |job |key )?(requirements|qualifications|skills( and experience)?)|"
                 r"must[- ]haves?|what you.?ll (bring|need)|what you (bring|need)|what we.?re looking for|"
                 r"who you are).{0,30}"),
)
_PREFERRED_INLINE = re.compile(r"\b(?:preferred|a plus|desired|desirable|nice to have|bonus|ideally|not required)\b", re.I)
_CUE = re.compile(r"\b(?:experience|required|requires?|must|knowledge|proficien\w*|familiar\w*|skills?|ability)\b", re.I)
_EXPERIENCED = re.compile(r"\d\s*\+?\s*(?:years?|yrs)\b|\bproduction\b|\bprofessional experience\b", re.I)

# name: (how postings and direct evidence say it, other work that transfers to it)
CONCEPTS = {
    "customer service": (r"customer (service|support)|client[- ]facing|end[- ]users?",
                         r"front desk|customers?|members?|clients?|guests?|patrons?"),
    "troubleshooting": (r"troubleshoot\w*|diagnos\w+", r"resolv\w+|debug\w*|fix(ed|es|ing)?|problem[- ]solv\w+"),
    "communication": (r"communicat\w+", r"explain\w*|present\w+|train(ed|ing)\b|taught"),
    "documentation": (r"document\w*|knowledge base", r"guides?|procedures?|instructions|manuals?|runbooks?|wrote"),
    "ticketing": (r"ticket\w*|servicenow|jira|zendesk", r"service requests?|logged issues"),
    "active directory": (r"active directory|entra id|azure ad", r"(?!)"),
    "microsoft 365": (r"microsoft 365|office 365|\bm365\b|\bo365\b|outlook|microsoft teams", r"(?!)"),
    "windows": (r"\bwindows\b", r"(?!)"),
    "linux": (r"\blinux\b|\bunix\b", r"(?!)"),
    "networking": (r"networking|network (?:protocols?|traffic|artifacts?|concepts?)|tcp/ip|\bdns\b|\bdhcp\b|\bvpns?\b|firewalls?|\blan\b", r"wireshark|packet"),
    "siem": (r"\bsiem\b|splunk|qradar|sentinel|log analysis", r"(?!)"),
    "incident response": (r"incident (response|management|handling)|security incidents?", r"alerts?|escalat\w+"),
    "access management": (r"access management|\biam\b|user (accounts?|provisioning)|permissions",
                          r"account (setup|problems|access)"),
    "teaching others": (r"\bteach\w*|\btrain(?:ing)? (?:new|others|team\w*)|onboard\w*|mentor\w*|coach\w*",
                        r"train\w+|onboard\w+|mentor\w*"),
    "web technologies": (r"web (?:servers?|applications?|apps?|technolog\w+|development)|\bowasp\b|\bhtml\b|\bcss\b",
                         r"nginx|apache|\bhtml\b|\bcss\b|rest apis?|javascript|\breact\b|\bdom\b|\bhttp"),
    "scripting": (r"scripting|\bpython\b|powershell|\bbash\b|javascript", r"automat\w+"),
    "databases": (r"\bsql\b|databases?", r"oracle"),
    "cloud": (r"\bazure\b|\baws\b|\bgcp\b|cloud", r"(?!)"),
    "containers": (r"kubernetes|docker|containers?", r"(?!)"),
    "version control": (r"\bgit\b|github|version control", r"(?!)"),
    "apis": (r"\bapis?\b|integrations?", r"(?!)"),
    "hardware": (r"hardware|laptops?|printers?|peripherals", r"point[- ]of[- ]sale|card reader|terminals?"),
}


def lines(text: str):
    """(section, line) for every non-heading line; section is required, preferred, responsibilities or other."""
    section = "other"
    for raw in (text or "").splitlines():
        line = re.sub(r"^\s*(?:[-*•·▪◦]|\d+[.)])\s*", "", raw).strip()
        if not line:
            continue
        if len(line) <= 60 and line == raw.strip() and not line.endswith((".", ";", ",")):
            title = line.rstrip(":").strip().replace("’", "'")
            if ":" not in title:
                found = next((n for n, rx in _HEADINGS if re.fullmatch(rx, title, re.I)), None)
                if found or line.endswith(":"):
                    section = found or "other"
                    continue
        yield section, line


def sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"required": [], "preferred": [], "responsibilities": [], "other": []}
    for section, line in lines(text):
        out[section].append(line)
    return out


def _requirement_lines(text: str) -> list[tuple[str, str]]:
    found = list(lines(text))
    wanted = [("preferred" if s == "preferred" or _PREFERRED_INLINE.search(l) else "required", l)
              for s, l in found if s in ("required", "preferred")]
    if any(kind == "required" for kind, _ in wanted):
        return wanted
    for section, line in found:  # no requirements heading: take sentences that read like one
        if section != "other":
            continue
        for sentence in re.split(r"(?<=[.;!?])\s+", line):
            if _CUE.search(sentence):
                wanted.append(("preferred" if _PREFERRED_INLINE.search(sentence) else "required", sentence))
    return wanted


def _record(prof: dict):
    """(source, text, professional, developing) for everything the user has confirmed."""
    bg = prof.get("background") or {}
    at_work = {i for p in bg.get("positions") or [] for i in p.get("fact_ids") or []}
    for p in bg.get("positions") or []:
        yield f"position:{p['title']}", f"{p['title']} {p.get('summary', '')}", True, False
    for f in bg.get("facts") or []:
        if f.get("verified"):
            yield f["id"], f["text"], f["id"] in at_work, False
    for e in bg.get("skill_entries") or []:
        if e.get("verified"):
            context = e.get("context") or []
            developing = e.get("level") == "developing" or context == ["learning"]
            yield (f"skill:{e['skill']}", " ".join([e["skill"], *e.get("aliases", [])]),
                   "professional" in context, developing)
    for c in bg.get("certifications") or []:
        if c.get("status", "active") == "active":
            yield f"cert:{c['name']}", c["name"], True, False
        elif c.get("status") in ("in_progress", "planned"):
            yield f"cert:{c['name']}", f"{c['name']} (not completed)", False, True
    recorded = {e["skill"].lower() for e in bg.get("skill_entries") or []}
    for group, names in (bg.get("skills") or {}).items():
        for name in names:
            if name.lower() not in recorded:
                yield f"skill:{name}", name, group.startswith("professional"), False


_ORDER = ("strong", "partial", "missing")
_DEPTH = re.compile(r"\b(?:administ\w*|admin|tenant|deploy\w*|configur\w*|migrat\w*|architect\w*|provision\w*)\b", re.I)
_CERT_ASKED = re.compile(r"certif\w*|\b(?:security\+|network\+|a\+|cysa\+|ccna|cissp|cism|cisa|itil)(?![\w+])", re.I)
_NOT_DONE = re.compile(r"\b(?:studying|working toward|working towards|in progress|pursuing|preparing for|planned|"
                       r"not completed|scheduled to take)\b", re.I)
_PLAIN = {"experience", "knowledge", "ability", "strong", "skills", "working", "with", "and", "the", "years",
          "using", "have", "that", "from", "this", "your", "will", "must", "able", "other", "related"}


def _terms(text: str) -> set[str]:
    """Significant words cut to six letters, so network / networking and document / documentation match."""
    return {w[:6] for w in re.findall(r"[a-z0-9+#]+", text.lower()) if len(w) >= 4 and w not in _PLAIN}


def review(requirement: str, evidence: list[dict]) -> tuple[str | None, list[str]]:
    """(the highest status the cited evidence can support, or None; why it needs a person's review).

    Cheap keyword checks only. They catch common over-reach, such as use cited as administration, lab work as
    production, or a study plan as a certificate. They cannot prove that evidence supports a requirement.
    """
    reasons, cap = [], None

    def lower(to: str):
        nonlocal cap
        cap = to if cap is None or _ORDER.index(to) > _ORDER.index(cap) else cap

    if not evidence:
        return None, reasons
    if _EXPERIENCED.search(requirement) and not any(e["professional"] and not e["developing"] for e in evidence):
        reasons.append("evidence is not professional, but the requirement asks for production or years of experience")
        lower("missing")
    if _CERT_ASKED.search(requirement) and not any(
            e["source"].startswith("cert:") and not e["developing"] for e in evidence):
        pending = any(e["developing"] or _NOT_DONE.search(e["text"]) for e in evidence)
        reasons.append("the certification is not completed" if pending else
                       "no completed certification is cited for a certification requirement")
        lower("partial")
    related = any(
        any(re.search(direct, requirement, re.I) and (re.search(direct, e["text"], re.I)
                                                      or re.search(transfer, e["text"], re.I))
            for direct, transfer in CONCEPTS.values()) or _terms(requirement) & _terms(e["text"])
        for e in evidence)
    if not related:
        reasons.append("cited evidence looks unrelated to the requirement: no shared concept or terms")
        lower("partial")
    if _DEPTH.search(requirement) and not any(_DEPTH.search(e["text"]) for e in evidence):
        reasons.append("evidence shows use, not the administration, configuration or ownership the requirement asks for")
        lower("partial")
    return cap, reasons


def _evidence(concept: str, record) -> list[dict]:
    direct, transfer = CONCEPTS[concept]
    out = []
    for source, text, professional, developing in record:
        said = re.search(direct, text, re.I)
        if said or re.search(transfer, text, re.I):
            out.append({"source": source, "text": text, "professional": professional, "transferable": not said,
                        "developing": developing})
    out.sort(key=lambda e: (not e["professional"], e["transferable"], e["developing"]))
    return out[:3]


def _status(line: str, evidence: list[dict]) -> str:
    if not evidence:
        return "missing"
    if any(e["professional"] and not e["developing"] for e in evidence):
        return "strong"
    return "missing" if _EXPERIENCED.search(line) else "partial"


def summarize(requirements: list[dict], unassessed: list[str], source: str, unread_required: int = 0) -> dict:
    """Preferred requirements are reported but never lower the score. Required lines the rules couldn't read count
    half as much, as neutral, so a posting mostly unread can't score as a clear match."""
    mandatory = [r for r in requirements if r["kind"] == "required"]
    score = level = None
    if mandatory:
        points = {"strong": 1.0, "partial": 0.5, "missing": 0.0}
        score = round((sum(points[r["status"]] for r in mandatory) + 0.25 * unread_required)
                      / (len(mandatory) + 0.5 * unread_required), 2)
        level = "strong" if score >= 0.7 else "partial" if score >= 0.35 else "missing"
    flagged = [r["text"] for r in mandatory if r.get("review")]
    if unread_required > len(mandatory):
        flagged.append(f"{unread_required} required lines were not understood by the rules")
    return {"level": level, "score": score, "requirements": requirements, "unassessed": unassessed, "source": source,
            "needs_review": bool(flagged), "review_requirements": flagged,
            "unread_required": unread_required}


def assess(job: dict, prof: dict) -> dict:
    record = list(_record(prof))
    blocked = [str(t).lower() for t in (prof.get("background") or {}).get("do_not_claim") or []]
    record = [r for r in record if not any(t in r[1].lower() for t in blocked)]
    results, unassessed, unread = [], [], 0
    for kind, line in _requirement_lines(job.get("description") or ""):
        found = [c for c, (direct, _) in CONCEPTS.items() if re.search(direct, line, re.I)]
        if not found:
            unassessed.append(line[:200])
            unread += kind == "required"
            continue
        per = {c: _evidence(c, record) for c in found}
        states = [_status(line, per[c]) for c in found]
        if re.search(r"\bor\b|\be\.g\.|such as", line, re.I):  # alternatives: the best one counts
            status = next(s for s in ("strong", "partial", "missing") if s in states)
        else:
            status = states[0] if len(set(states)) == 1 else "partial"
        cited = {e["source"]: e for c in found for e in per[c]}
        cap, why = review(line, list(cited.values()))
        if cap and _ORDER.index(cap) > _ORDER.index(status):
            status = cap
        results.append({"text": line[:200], "kind": kind, "status": status, "concepts": found, "review": why,
                        "evidence": [{k: e[k] for k in ("source", "professional", "transferable")}
                                     for e in cited.values()]})
    return summarize(results, unassessed, "rules", unread)
