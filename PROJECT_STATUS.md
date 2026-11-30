# Project status

Last updated: 2026-11-30. Specification: [SPEC.md](SPEC.md).

## Done
**Phase 1, configuration and titles** (branch `phase-1-config`, in review as a pull request). Accepted 2026-11-30.
- Private repository `origin`, tracking `upstream` (Rlizeify/job-search-agent, push disabled). MIT license kept.
- `.gitignore` blocks resumes, profiles, credentials, databases, generated applications, email and labeled data.
- Profile keys: title synonyms, contract-to-hire, location `region` / `residency` / `search_as`, tier cutoffs,
  `pipeline.mode`, `max_daily_applications`, `enforce_employment_types`.
- Remote eligibility for the residency state: closed postings excluded, unclear ones flagged.
- `jsa config show`, `jsa init --template it-security-south-florida`, run report in `jsa discover`.
- Fixed: "remote desktop" and "hybrid cloud" no longer set a job's work arrangement.
- Tests: 287 passed, 3 skipped. Upstream baseline (82 passed, 3 skipped) holds.

## Next step
Phase 2, discovery. Before writing code:
- Propose the `docs/safety.md` data-handling change (today it says the only network calls are GETs to public
  job-board APIs; IMAP, link resolution and Workday's POST listings would change that).
- Confirm which mailbox receives the job alerts.

## Open questions
- Confirm the master resume.
- Pay floor (`objectives.compensation.base_min`) is not set.

## Decisions
- Manual submission is not the end goal. Dry-run and assisted come first; batch approval and then opt-in
  automatic submission follow real-world validation, each with a reviewed `safety.md` change. In Phase 5 keep
  the approval step separate from the submit step so a new approval policy can be added without rewriting
  adapters. Today validation rejects `mode: automatic`.
- One configuration file: the profile YAML.
- New behavior activates only when its key is present, so older profiles score as before.
- Unresolved job alerts go to a review queue (Phase 2).
- New dependencies in Phase 1: none.

## Known bugs and limits
- The tracker treats two requisitions with the same company, title and location as duplicates (fix in Phase 2).
- Excluded companies match as substrings ("Acme" also excludes "Acmeville").
- Title matching is substring-based upstream: a target ending in "I" also matches "II".
- Jobs outside your areas only score lower; hard location eligibility is Phase 3.
- More years than the limit scores seniority 0 (becomes a graded penalty in Phase 3).
- Remote eligibility is phrase-based, English and US-only. Expect "unknown" often; check the quoted reason
  on exclusions.
- Employment type is read only from explicit statements; Greenhouse postings often state none.
- The starter city list is incomplete. Upstream's privacy test also rejects a few place names, so add any
  missing city to your private profile, never to a tracked file.
- The onboarding interview doesn't ask about the new keys.
- Claude scheduled-task availability and limits are not yet verified; don't rely on unattended runs.

## Setup
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[pdf,dev]"
.venv\Scripts\python.exe -m pytest
```
