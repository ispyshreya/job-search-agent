# Project status

Last updated: 2026-11-30. Specification: [SPEC.md](SPEC.md).

## Done
**Phase 1, configuration and titles.** Accepted 2026-11-30. Pull request #1 (`phase-1-config` into `main`).

**Local setup (data folder only, nothing in this repository).** Profile `me` updated with confirmed corrections
(draft, awaiting approval). Master resume rebuilt as DOCX and PDF; original untouched. Company registry seeded.
One questionnaire for unconfirmed experience: `users/me/questionnaire.md`.

**Phase 2, discovery** (branch `phase-2-discovery`, pull request stacked on Phase 1).
- httpx fetching with retries, per-host pacing, four sources at a time; a failing source never stops the run.
- Workday listing search (read-only POST; paging and search text only): one request at a time, per-run budget,
  cached listings, `Retry-After` honoured, persistent suspension.
- Duplicates by ATS posting or requisition id, then URL; lookalikes flagged, never merged.
- Company registry and `companies seed` with 26 boards verified on 2026-11-30.
- Alert import from `.eml` files, review queue, `review resolve` (checked, address-pinned link following).
- Optional read-only Gmail import (`EXAMINE`, `BODY.PEEK`), off by default; password from the OS credential
  store or `JSA_IMAP_PASSWORD`.
- `docs/safety.md` data-handling section updated as approved. Submission safeguards unchanged.
- Fixed: `draft-check` date false positives.
- Tests: 553 passed, 3 skipped, blocked from the network. Upstream baseline (82 passed, 3 skipped) holds.

## Phase 2 acceptance
| Criterion | State |
|---|---|
| A forced failure in one source leaves the others working | **Met** (tests, and live: 9 failed sources, 17 completed) |
| Imports the user's real alerts | **Not met**: needs the user's local email setup; only synthetic mail tested |

Live run, 2026-11-30, 30-day window: 771 postings from 17 boards, 430 outside the window, 203 excluded,
1 duplicate, 137 candidates, 2 possible duplicates, 0 LLM calls. All 9 Workday boards were rate limited.

## Remaining in Phase 2
1. User sets up email, then check the importer against real alerts; parse title, company and location per sender.
2. Match unresolved job-board alerts to postings on employers' public boards.
3. Make Workday dependable (for example, a few boards per run, least recently checked first).
4. Flag staffing-agency reposts.

## Next step
Run the email setup in [docs/integrations.md](docs/integrations.md), then `email fetch`. In parallel, Phase 3
(scoring) is the fix for the noisy results below.

## Open questions
- Answers to the questionnaire (blocks Phase 4 drafting, not Phases 2 and 3).
- Work authorization; pay floor.

## Decisions
- Manual submission is not the end goal. Dry-run and assisted come first; batch approval and then opt-in
  automatic submission follow real-world validation, each with a reviewed `safety.md` change. In Phase 5 keep
  the approval step separate from the submit step so a new approval policy can be added without rewriting
  adapters. Today validation rejects `mode: automatic`.
- One configuration file: the profile YAML.
- New behavior activates only when its key is present, so older profiles score as before. Exception: duplicate
  matching changed for everyone (required by the spec).
- `title` is the official job title; `resume_title` and `title_history` are kept separately.
- Experience that hasn't been explicitly confirmed stays `verified: false`.
- Boards listed in the profile are controlled by the profile; the registry adds boards from seeds and alerts.
- Workday: listings only. Reading a posting's description needs a further `safety.md` change.
- Link following is a command the user runs; nothing follows links during import.
- Commits use the GitHub noreply address (repository-local git setting).
- Dependencies added: httpx (retries, timeouts, mockable transport); keyring, optional (keeps the mail password
  out of files and shell history). python-docx and pymupdf are installed locally for the resume build and are
  not yet project dependencies.

## Known bugs and limits
- **Noisy scores:** unrelated titles ("Collections Specialist", sales roles) can score "recommend" on partial
  word overlap plus location. Don't rely on `discover --add` until Phase 3.
- Postings outside the US can appear as low-scoring candidates (hard location eligibility is Phase 3).
- Language requirements in titles are not read.
- **Workday is unreliable:** rate limits can fail every Workday board in a run. No descriptions, so employment
  type and years are unknown.
- SmartRecruiters returns only the first 100 postings per company, without descriptions.
- Mail skipping is by sender domain and subject wording: other board notices can be downloaded.
- Addresses are removed from stored links when plain or commonly encoded; opaque tracking tokens remain.
- Excluded companies match as substrings ("Acme" also excludes "Acmeville").
- Title matching is substring-based upstream: a target ending in "I" also matches "II".
- More years than the limit scores seniority 0 (becomes a graded penalty in Phase 3).
- Remote eligibility is phrase-based, English and US-only. Check the quoted reason.
- The same job repeated in several alert messages is queued once per message.
- Jobs with no URL or id that match on company, title and location are still treated as one entry.
- The starter city list is incomplete. Upstream's privacy test rejects a few place names, so add any missing
  city to your private profile, never to a tracked file.
- The onboarding interview doesn't ask about the new keys.
- Claude scheduled-task availability and limits are not yet verified; don't rely on unattended runs.

## Setup
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[pdf,dev,email]"
.venv\Scripts\python.exe -m pytest
```
