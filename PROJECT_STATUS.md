# Project status

Last updated: 2026-12-12. Specification: [SPEC.md](SPEC.md).

## Where things stand
| Phase | State |
|---|---|
| 1. Configuration and titles | Accepted. Merged (PR #1). |
| 2. Discovery | **Partially complete.** Merged (PR #2). Real job-alert import has not passed. |
| 3. Scoring | **Built, not accepted.** Needs the user's 25 labels and a check of the eligibility results. |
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

**Phase 3 (branch `phase-3-scoring`, draft PR #4 stacked on PR #3):**
- Eligibility pass / fail / unknown; confirmed misses excluded only with `pipeline.enforce_eligibility` (off).
- Mandatory vs preferred read from headings and wording; alternatives ("or", "or equivalent experience").
- Requirement matching against confirmed facts, positions, skills and certifications, labelled professional or
  not and transferred or direct. Lines the rules can't read count as unknown and lower confidence.
- Friction, S-D tiers, freshness ordering, credibility flags; years over the limit never score 0.
- `jsa analyze pending | save`: the cache keeps the model's raw answer and checks it again on every read.
- `jsa eval label | failures | report`, with `--set holdout` for a separate set; metrics beyond accuracy.

**Independent review, 2026-12-11 (all addressed, tests kept):**
1. *Evidence checks.* Cited ids must exist, and keyword rules cap and flag claims that over-reach (printer
   setup cited for Active Directory administration, academic Linux for production, routine Microsoft 365 use for
   tenant administration, in-progress certificates). **These checks do not verify that evidence supports a
   requirement**; flagged items are marked `needs_review`, and the cache entry says relevance is checked by
   keyword overlap only. Posting text can't change the profile, permissions, mode or tier (tested).
2. *Title scoring.* Whole-word phrase matching with level words: Analyst III, Director, Manager and generic
   titles no longer score 1.0.
3. *Requirements criterion* (weight 2) added to the local profile; other criteria untouched.
4. *Evaluation quality and holdout* built (below).
5. *Live analysis* run on three postings (below).

Found along the way and fixed: remote roles based in another country now fail for Florida; the analysis queue
lists each cache key once; entity-escaped HTML; a location list including Florida; framework knowledge read as a
certification requirement; control characters in source (guard test added).

Tests: 908 passed, 3 skipped. Upstream baseline (82 passed, 3 skipped) holds.

Phase 3 was built while Phase 2 still waits for the real alert import, which it doesn't depend on.

## Phase 3 acceptance
| Criterion | State |
|---|---|
| Eval harness runs; disagreements listed with reasons | Works on synthetic data; **no real labels yet** |
| Eligibility rejections checked before enforcing | 345 of 772 cached postings fail, all on location or remote residency; Claude audited every distinct reason, **awaiting the user** |
| Real LLM analysis round trip | **Run on 3 postings** (Claude as the model); the cache was used on the second pass with no new model answer; **awaiting the user's review** |
| Holdout check after scoring changes | Holdout drawn and frozen (25, shares none with the main 25; 10 are fallback fills); **not labeled** |

Shortlist finding (cached postings, 2026-12-11): with `min_title_match: 0.5` and `require_description: true`, 7
postings reach the shortlist and 4 have a description; 1 to 3 are usable and none is in Florida. The 3 Florida ones
(Stefanini) have no description and are dated 2015 to 2017, so they are very probably not open. Lower-title
postings are kept for `secondary_review`, not dropped. The limit is discovery coverage: every board read is a
software or security vendor, and the nine Workday boards (education, healthcare, corporate IT) were never read.
Full audit and proposals: local `reports/discovery-audit-2026-12-11.md` (counts only here).

**Workday descriptions and request limits (approved 2026-12-12):** `docs/safety.md` amended (every request: timeouts,
size caps, connection-level public-address check; Workday detail reads). Implemented with tests; not yet run live.
DYOPATH and Intermex verified (one read each) and added to the seed list; a third candidate (ModMed's Greenhouse
board) returned 404 and was not added. robots.txt for NEOGOV, Paylocity and iCIMS could not be retrieved (404 from
the fetch tool), so source restrictions are **unchecked** and nothing for them is built.

**Discovery (2026-12-11, approved by the user):** SmartRecruiters paging and detail reads (capped, paced, cached,
fixed destination), `stale_days` listing split. Workday detail reads and NEOGOV: amendments drafted in a local report
for the user's review; nothing enabled and `docs/safety.md` unchanged. Role-first discovery assessed: most South
Florida IT employers are on systems the engine can't read, so alerts and web search come first.

**Scope and geography (2026-12-11, smallest changes only):** `geography` class on each evaluation (local, US remote,
Florida relocation, out-of-state relocation, international, ambiguous); `discover` lists relocation and
to-investigate postings apart from the local shortlist; international is off unless `relocation.international`;
language requirements checked against `background.languages` (unrecorded means a question); `decision_reason`
on tracker rows; `eval report` splits rule-screened postings from realistic ones. Labels and both sample sets
are untouched and the engine has not been tuned against them.

## Candidate questions
Already answered and recorded in the local profile (don't ask again): work authorization, salary settings,
excluded roles, claim limits, the skills checklist and which accomplishments are confirmed.

Open: driver's license; security clearance (held or not); one skill still unconfirmed; minor profile gaps
listed under `gaps` in the profile.

## Waiting on the user
- Answer the short interview (commute, relocation conditions, shifts, languages, technical sales, flexibility,
  contract terms, pay versus development, what your "apply" label meant).
- Approve the local profile so live `discover` and board verification can run (it is a draft).
- Approve or decline: SmartRecruiters detail reads and paging; a Workday detail-read `safety.md` amendment;
  NEOGOV as a new source type.
- Labels: continue `jsa eval label`; the holdout stays frozen. Decide what "apply" means before any tuning.
- Gmail setup for Phase 2. Open profile gaps: driver's license, clearance held, details of one current contract role.

## Next step
User labels the sample and checks the rejections; run `jsa eval` and tune from the disagreements. Separately,
Phase 2 stays partial until `email fetch` has run against the real mailbox and the importer is checked.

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

## Limits of Phase 3
- Rules read English wording and know a fixed list of concepts; other requirement lines stay `unassessed` until
  the cached analysis covers them.
- A lab or coursework skill is "partial"; a stated years or production requirement it can't meet is "missing".
- Requirement levels (basic familiarity vs independent) and preparation checklists live in the playbooks, not
  the engine.
- Partial title overlap still ranks some unrelated roles as promising.
- Language requirements in titles aren't read. Salary ranking by preferred and strong-offer values isn't built.
- Reposts are detected only by wording or by identical listings within one run.
- Keyword checks on cited evidence are crude (shared words and a short concept list). A claim that passes them
  is not thereby verified.
- Generic requirements (communication, documentation) match transferable experience for any job; the title
  minimum, not the requirements score, keeps unrelated roles off the shortlist.
- SmartRecruiters and Workday postings carry no descriptions, so they can't be read or analysed.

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
