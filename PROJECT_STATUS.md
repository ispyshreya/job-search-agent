# Project status

Last updated: 2026-12-10. Specification: [SPEC.md](SPEC.md).

## Where things stand
| Phase | State |
|---|---|
| 1. Configuration and titles | Accepted. Merged (PR #1). |
| 2. Discovery | **Partially complete.** Merged (PR #2). Real job-alert import has not passed. |
| 3. Scoring | **In progress.** Eligibility, years penalty and eval harness built; not accepted until it runs on real labels. |
| 4-6 | Not started. |

## Done
**Merged into `main`:** configurable preferences; resilient fetching; Workday listings; deduplication; company
registry and 26 seeded boards; alert import and review queue; checked link following; optional read-only Gmail
import (off by default); approved `docs/safety.md` data-handling change.

**Review fixes included in the merge:** one Workday request at a time with spacing and a per-run budget,
`Retry-After` honoured, suspension remembered across runs, cached listings; tests blocked from the network; run
logs free of link host names and email file names.

**Follow-up (branch `phase-2-followup`, committed; PR #3 open):**
- `discover --cached` / `--days 0`, `review summary`, excluded roles with keep phrases, `do_not_claim` enforced
  by `draft-check`, salary preference keys, clearer missing-label error.
- `skill_entries` (internal context and proficiency; unconfirmed skills can't be claimed) and updated resume,
  evaluation and interview-prep playbooks.
- Local data only: confirmed facts, claim limits, work authorization, salary settings, excluded roles and the
  `Job Alerts` label recorded in the profile; a resume built from confirmed facts; questionnaire narrowed.

Tests: 629 passed, 3 skipped. Upstream baseline (82 passed, 3 skipped) holds.

**Phase 3 so far (branch `phase-3-scoring`, on top of the follow-up, not committed):**
- `eligibility.py`: pass / fail / unknown for clearance, citizenship, sponsorship, driver's license,
  certifications and location. `pipeline.enforce_eligibility` excludes confirmed misses only.
- Years over the limit now lower the score gradually and never reach 0 (applies to every profile).
- `jsa eval`: compares scoring with hand labels and lists disagreements with reasons.
- Fixed: entity-escaped HTML (Greenhouse) was left in descriptions. Cached postings keep it until refetched.

Tests: 674 passed, 3 skipped.

Phase 3 was started while Phase 2 still waits for the real alert import, which it doesn't depend on.

## Phase 2 acceptance
| Criterion | State |
|---|---|
| A forced failure in one source leaves the others working | **Met** (tests, and live on 2026-11-30) |
| Imports the user's real alerts | **Not met**: waiting for the user's local email setup |

## Waiting on the user
- The skills checklist (`users/me/skills-checklist.md` in the data folder): which technologies were used, and where.

## Next step
User sets up the `Job Alerts` label and app password ([docs/integrations.md](docs/integrations.md)), runs
`email fetch`, `review resolve` and `review summary`. Check the importer against the real messages. When it
passes, mark Phase 2 accepted and start Phase 3.

## Workday investigation (2026-11-30)
- Automated tests made no live requests (checked with every non-local connection trapped). All live Workday
  traffic came from separate probe scripts and discovery runs.
- The client then allowed overlapping requests, cut long `Retry-After` waits to 30 seconds and forgot limits
  between runs. Fixed and covered by tests.
- Workday's actual limit is unknown and the new behaviour has not been tried against live Workday.

## Re-scoring (cached, 17 non-Workday boards, 2026-11-30)
| | All ages (767) | Last 30 days (341) |
|---|---|---|
| Excluded before role list | 419 | 204 |
| Excluded after | 492 | 251 |
| Survive | 275 | 90 |
| Strong or recommend | 30 | 17 |

## Remaining in Phase 2
1. Real alert import; then parse title, company and location per sender.
2. Match unresolved job-board alerts to postings on employers' public boards.
3. Confirm Workday behaves under the new limits.
4. Flag staffing-agency reposts.

## For Phase 3
- Still to build: competitiveness (professional vs non-professional matches, freshness), friction, tiers,
  credibility flags, LLM analysis cache.
- Eligibility reads English wording only. A requirement listed under a "Requirements" heading without
  "required", "must", "valid" or "active" in its own line is missed.
- Requirement levels, trainable gaps, stretch criteria and preparation checklists (SPEC.md amendments). The
  playbooks describe them now; the engine doesn't score them yet.
- Partial title overlap ranks unrelated roles (sales engineering, procurement, campaigns) as recommended.
- Language requirements in titles are not read.
- Salary preferences, part-time and contract rates, and "flag exceptional roles below preference".

## Decisions
- Manual submission is not the end goal. Dry-run and assisted come first; batch approval and then opt-in
  automatic submission follow real-world validation, each with a reviewed `safety.md` change. In Phase 5 keep
  the approval step separate from the submit step. Today validation rejects `mode: automatic`.
- One configuration file: the profile YAML. New behaviour activates only when its key is present. Exception:
  duplicate matching changed for everyone.
- `title` is the official job title; `resume_title` and `title_history` are kept separately.
- Only confirmed experience goes into employer-facing text; everything else stays `verified: false`.
- Salary preferences rank and never exclude; salary answers need the user's approval.
- Excluded roles yield to keep phrases so IT support titles aren't dropped.
- Workday: listings only. Reading descriptions needs a further `safety.md` change.
- Commits use the GitHub noreply address (repository-local git setting).
- Dependencies: httpx; keyring (optional). python-docx and pymupdf are installed locally for the resume build
  and are not project dependencies.

## Known bugs and limits
- Workday has no descriptions, and a run reads only some boards (request budget).
- Two `jsa` processes running at once don't share a request queue (run lock arrives in Phase 5).
- SmartRecruiters returns only the first 100 postings per company, without descriptions.
- Mail skipping is by sender domain and subject wording: other board notices can be downloaded.
- Addresses are removed from stored links when plain or commonly encoded; opaque tracking tokens remain.
- Excluded companies match as substrings. Title matching is substring-based upstream.
- `do_not_claim` matches listed wording only, not paraphrases (fuller claim checking is Phase 4).
- Remote eligibility is phrase-based, English and US-only. Check the quoted reason.
- The same job in several alerts is queued once per message (`review summary` counts the repeats).
- The starter city list is incomplete; add missing cities to your private profile.
- The onboarding interview doesn't ask about the new keys.
- Claude scheduled-task availability and limits are not yet verified.

## Setup
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[pdf,dev,email]"
.venv\Scripts\python.exe -m pytest
```
