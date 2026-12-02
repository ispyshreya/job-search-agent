"""Guardrail for generated application materials.

Flags anything in a draft that the user's *verified* fact ledger doesn't support:
- numbers (money, percentages, counts, years) not found in verified facts or the job posting
- credentials/degrees not in the profile
- private topics or people the user said never to mention
It can't prove a draft is true; it catches the common ways drafts drift.
"""
from __future__ import annotations

import datetime as dt
import re

NUM = re.compile(r"[$£€]?\d[\d,]*(?:\.\d+)?\s?(?:%|percent|k\b|m\b|b\b|million|billion|x\b|\+)?", re.I)
# web addresses and email addresses
_ADDRESS = re.compile(r"\S+@\S+|\bhttps?://\S+|\bwww\.\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|dev|example)\b(?:/\S*)?", re.I)
CREDENTIALS = ["MBA", "PhD", "Ph.D", "MD", "JD", "CPA", "PMP", "CFA", "RN", "BSN", "MSN", "PE", "P.E.", "EIT", "CISSP",
               "CCNA", "AWS Certified", "Six Sigma", "Black Belt", "Green Belt", "SHRM-CP", "SHRM-CP", "CSM", "LEED",
               "OSHA 30", "Series 7", "CDL", "LPN", "NP", "PA-C", "Esq", "MSc", "M.S.", "B.S.", "BSc", "MPH", "MHA",
               "FACHE", "CAPM", "CCM", "DBIA", "Security+", "CompTIA"]


def _norm_num(tok: str) -> str:
    t = "".join(tok.lower().split())  # a trailing newline or tab isn't part of the number
    t = t.replace(",", "").replace("$", "").replace("£", "").replace("€", "")
    t = t.replace("percent", "%").replace("million", "m").replace("billion", "b").rstrip("+")
    if t.endswith(".0"):
        t = t[:-2]
    return t


def _numbers(text: str) -> set[str]:
    return {_norm_num(m.group(0)) for m in NUM.finditer(text or "") if any(c.isdigit() for c in m.group(0))}


def _profile_text(prof: dict, verified_only: bool = True) -> str:
    bg = prof["background"]
    parts = [str(bg.get("years_experience") or "")]
    parts += [f["text"] for f in bg.get("facts", []) if f["verified"] or not verified_only]
    for p in bg.get("positions", []):
        parts += [p.get("title", ""), p.get("employer", ""), str(p.get("start") or ""), str(p.get("end") or ""), p.get("summary", "")]
    for e in bg.get("education", []):
        parts += [e.get("degree", ""), e.get("field", ""), e.get("institution", ""), str(e.get("year") or "")]
    for c in bg.get("certifications", []) + bg.get("licenses", []):
        parts += [c.get("name", ""), str(c.get("year") or "")]
    for group in (bg.get("skills") or {}).values():
        parts += group
    for s in bg.get("skill_entries", []):  # digits in a confirmed name ("Microsoft 365") aren't claims
        if s["verified"] or not verified_only:
            parts += [s["skill"], *s.get("aliases", [])]
    return "\n".join(parts)


def check(draft: str, prof: dict, job_text: str = "") -> dict:
    verified_text = _profile_text(prof, True)
    all_text = _profile_text(prof, False)
    allowed = _numbers(verified_text) | _numbers(job_text)
    unverified_only = _numbers(all_text) - allowed
    this_year = dt.date.today().year
    issues = []

    for tok in sorted(_numbers(draft)):
        bare = tok.rstrip("%kmbx")
        if tok in allowed or bare in allowed:
            continue
        if re.fullmatch(r"\d{4}", tok) and abs(int(tok) - this_year) <= 1:
            continue  # today's dates in a letterhead
        if re.fullmatch(r"[0-9]", tok):
            continue  # small counting words like "2 roles" are judged by the reviewer
        kind = "uses an UNVERIFIED fact" if tok in unverified_only else "isn't in your verified facts or the posting"
        issues.append({"type": "number", "value": tok, "problem": kind})

    low_profile = all_text.lower()
    for cred in CREDENTIALS:
        rx = r"(?<![A-Za-z])" + re.escape(cred) + r"(?![A-Za-z])"
        if re.search(rx, draft) and not re.search(rx, all_text, re.I) and cred.lower() not in low_profile:
            if job_text and re.search(rx, job_text):
                # mentioned because the posting asks for it; only a problem if claimed
                issues.append({"type": "credential", "value": cred, "problem": "posting asks for it; make sure the draft doesn't claim you hold it"})
            else:
                issues.append({"type": "credential", "value": cred, "problem": "not in your profile"})

    # Years of experience claimed beyond what the profile records.
    have = prof["background"].get("years_experience")
    if have is not None:
        for m in re.finditer(r"(\d{1,2})\+?\s*(?:years|yrs)", draft, re.I):
            window = draft[m.start(): m.end() + 40].lower()
            if "experience" in window and float(m.group(1)) > float(have) + 0.5:
                issues.append({"type": "years", "value": m.group(0),
                               "problem": f"claims more experience than your profile records ({have:g} years)"})

    # Credentials claimed as held when the profile says in progress / planned / expired.
    hedges = r"(in progress|pursuing|candidate|expected|working toward|studying for|enrolled|completing|lapsed|expired|former)"
    for c in prof["background"].get("certifications", []) + prof["background"].get("licenses", []) + \
            [{"name": e.get("degree", ""), "status": "in_progress" if e.get("status") == "in_progress" else "active"}
             for e in prof["background"].get("education", []) if e.get("degree")]:
        if c.get("status") in ("in_progress", "planned", "expired") and c["name"]:
            for m in re.finditer(r"(?<![A-Za-z])" + re.escape(c["name"]) + r"(?![A-Za-z])", draft, re.I):
                near = draft[max(0, m.start() - 50): m.end() + 50].lower()
                if not re.search(hedges, near):
                    issues.append({"type": "credential_status", "value": c["name"],
                                   "problem": f"profile says {c['status'].replace('_', ' ')}; say so (e.g. 'PMP candidate') instead of implying you hold it"})
                    break

    flat = " ".join(draft.split())
    for phrase in prof["background"].get("do_not_claim", []):
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(" ".join(phrase.split())) + r"(?![A-Za-z0-9])", flat, re.I):
            issues.append({"type": "do_not_claim", "value": phrase, "problem": "you said never to claim this"})

    prose = _ADDRESS.sub(" ", flat)  # "github.com/someone" in a header isn't a skill claim
    for entry in prof["background"].get("skill_entries", []):
        if entry["verified"]:
            continue
        names = [entry["skill"], *entry.get("aliases", [])]
        if any(re.search(r"(?<![A-Za-z0-9])" + re.escape(n) + r"(?![A-Za-z0-9+#])", prose, re.I) for n in names):
            issues.append({"type": "unconfirmed_skill", "value": entry["skill"],
                           "problem": "you haven't confirmed using this; confirm it or remove it"})

    low = draft.lower()
    for topic in prof.get("application", {}).get("private_topics", []):
        words = [w for w in re.findall(r"[a-z]{4,}", topic.lower())]
        if words and sum(w in low for w in words) >= max(2, len(words) // 2 + 1):
            issues.append({"type": "private_topic", "value": topic, "problem": "you asked never to mention this to employers"})
    for person in prof.get("application", {}).get("people_to_avoid", []):
        if person and person.lower() in low:
            issues.append({"type": "person", "value": person, "problem": "on your do-not-contact list"})

    return {"ok": not issues, "issues": issues}
