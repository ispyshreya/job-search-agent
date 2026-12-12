# Configuration

Each user has one profile: `~/.job-search-agent/users/<id>/profile.yaml`.
- **Schema:** [`schemas/user-profile.schema.json`](../schemas/user-profile.schema.json).
- **Annotated template:** [`configuration/example-profile.yaml`](../configuration/example-profile.yaml).
- **Complete examples:** [`examples/hypothetical-profiles/`](../examples/hypothetical-profiles/).

The onboarding interview writes the profile. You can also edit it by hand. After editing:
```bash
python jsa.py --user <id> profile touch --change "what you changed"   # logs it, back to draft
python jsa.py --user <id> profile validate
python jsa.py --user <id> profile summary                             # read it back
python jsa.py --user <id> profile approve
```
Searches and scheduled runs only use **approved** profiles. That way you always see what drives your search.

## Sections
| Section | What it controls |
|---|---|
| `user` | Identity, location, work authorization, availability. Contact details are used only to prefill forms, with approval. |
| `background` | Summary, education, licenses and certifications, skills, positions, and the **fact ledger** (`facts`). |
| `objectives` | Target titles, industries, seniority, arrangements, locations, pay, companies to target or avoid, travel, private goals. |
| `evaluation` | How jobs are scored: hard filters, weighted criteria, caps, adjustments, thresholds. |
| `search` | Sources (ATS boards, career pages, niche boards), queries, recency, frequency, click-through job boards. |
| `application` | Resume, cover letters, writing voice, private topics, people to avoid, standard answers, follow-up cadence, interview prep. |
| `permissions` | Form prefill, browser and email access. The six approval-gated actions are locked on. |
| `automation` | Scheduled tasks, notifications, integrations. |
| `extra_tracker_fields` | Extra tracker columns for your field (`clearance`, `license_required`, `shift`, `union`, ...). |
| `gaps`, `changelog` | Open questions, and the history of edits. |

## How scoring works
1. **Hard filters.** These exclude a job outright:
   - `companies_avoid`
   - `title_keywords_exclude`
   - `industries_avoid`
   - every rule in `evaluation.hard_filters` (each describes a *disqualifying* condition)
2. **Criteria.** Each criterion scores 0–1, and the weighted average × 10 gives a 0–10 score.
   - **Built-ins:** `title`, `content` (uses `content_keywords`), `location`, `compensation` (floor/target, location overrides, hourly or annual), `seniority` (years asked vs. your tolerance, and title level), `company`, `travel`, `arrangement`, `industry`.
   - **Custom criteria:** any other id with `positive_signals` / `negative_signals`.
   - **Unknown data:** missing pay, years and so on scores a neutral 0.5 and is listed under `unknowns`. It's never guessed.
3. **Adjustments** add or subtract points when a rule matches.
4. **Caps** limit the maximum score when a rule matches, e.g. "anything outside my metro is at most 6".
5. **Verdict:** `strong` ≥ `strong_match_threshold`, `recommend` ≥ `recommend_threshold`, otherwise `weak`. `excluded` if any hard filter hit.

**Rule format:** `{field, op, value, reason}`.
- **Pay fields:** use `pay_max_annual` / `pay_max_hourly` (normalized across hourly and salaried postings) rather than raw `pay_max`.
- **Keywords match literally** (whole phrases, case-insensitive). List the variants people actually write, and avoid single broad words in exclusion lists.
- **Ops:** `contains_any`, `not_contains_any`, `equals`, `in`, `not_in`, `lt`, `lte`, `gt`, `gte`, `missing`.
- **Missing values** never match, except with `missing`.

Claude then sets a separate **fit score**, within ±2 of the rule score, with stated reasons. See [workflows/evaluation.md](../workflows/evaluation.md).

## Search preferences and pipeline settings
See what is in effect, and what is only saved for later:
```bash
python jsa.py --user <id> config show          # add --json for machine-readable output
```
Start from a ready-made profile with `jsa init --user <id> --name "..." --template it-security-south-florida`.

All of these are optional. A profile without them behaves as before.

| Key | Effect |
|---|---|
| `objectives.title_synonyms` | `{family: [phrases]}`. A phrase found in a job title is a full title match. |
| `objectives.locations[].region` | US state of a local area, so `Weston, MA` doesn't match a Florida `Weston`. |
| `objectives.locations[].residency` | On the `Remote` entry: your state. Remote jobs closed to it are excluded; unclear ones are listed under `unknowns`. |
| `objectives.locations[].search_as` | Place text used in search links. |
| `objectives.employment_types` | `full_time`, `part_time`, `contract`, `contract_to_hire`, `temporary`, `internship`, `freelance`. |
| `pipeline.enforce_eligibility` | `true` excludes postings the profile confirms you can't hold. Anything unrecorded becomes a question, never an exclusion. |
| `background.clearances`, `background.not_held` | Clearances you hold; requirements you confirm you don't have (`security clearance`, `driver's license`, a certification name). |
| `pipeline.enforce_employment_types` | `true` excludes postings that state another type. Unstated types are flagged, not excluded. |
| `evaluation.tier_cutoffs` | `{S, A, B, C}` minimum scores. Reserved until tiering exists. |
| `search.use_company_registry` | `true` records employers in `companies.json`, and `jsa discover` also reads boards learned from job alerts. Set `enabled: false` on an entry there to stop reading it. |
| `search.email_alerts` | `{enabled, address, host, folder}`. Optional, off by default, never holds a password. Reading also needs `permissions.may_read_email`; see [integrations.md](integrations.md). |
| `search.sources[].type: workday` | `id: <tenant>.wd<N>/<site>`. Read-only listing search using `search.queries`. |
| `background.positions[].resume_title`, `title_history` | Heading shown on resumes, and the formal titles held. `title` stays the official one for applications and background checks. Nothing reads these yet. |
| `objectives.role_titles_exclude`, `role_titles_keep` | Whole-phrase list of other kinds of job. A title containing a `keep` phrase is not dropped by it. |
| `objectives.compensation.preferred_min`, `strong_offer`, `aspirational`, `part_time_min_hourly`, `contract_preferred_hourly` | Saved for tiering; today only `base_min` and `base_target` affect scores. Pay never excludes unless you write a hard filter. |
| `background.skill_entries` | Internal record per skill: `verified`, `context`, `level`, `evidence`, `aliases`. `draft-check` rejects unverified ones; levels never go on a resume. |
| `background.do_not_claim` | Phrases `jsa draft-check` rejects in anything written about you. |
| `pipeline.mode` | `dry-run` (default) or `assisted`. `automatic` is rejected: [safety.md](safety.md) requires approval for every submission. Reserved until applying exists. |
| `pipeline.max_daily_applications` | Default 25. Reserved until applying exists. |

`jsa discover` also reports counts per stage, exclusion reasons, validation failures, questions only you can
answer, and the number of LLM calls (always 0 for the Python engine).

## Adapting to any field
| Need | How |
|---|---|
| A license or certification is required | A hard filter on `description contains_any ["license required"]` if you lack it; otherwise a custom positive criterion; add `license_required` to `extra_tracker_fields` |
| Security clearance | A custom criterion with signals like "clearance", "TS/SCI"; a hard filter if you can't obtain one |
| Hourly pay | `compensation.period: hour` (postings are compared per hour) |
| Union, shift, physical requirements | Custom criteria and hard filters on the description |
| Executive search via recruiters | A `manual` source; recruiter in `extra_tracker_fields` |
| Academic or federal jobs | `job_boards: [usajobs]`, `career_page` sources, custom criteria for tenure-track, GS grade, etc. |
| Several cost-of-living areas | `compensation.location_overrides` |

## Secrets
Profiles never hold secrets. See [integrations.md](integrations.md).

## Checking the scoring

Run `python jsa.py eval label`. It draws 25 postings from the cache once, shows each without any score or
verdict, and saves your answer (A apply, M maybe, S skip, U unsure, Q quit) after each one, so you can stop and
resume. Labels live in `eval/` next to your profile in the data folder, never in the repository.

Run `python jsa.py eval label --set holdout` for a second, separate set. Tune scoring against the main set only,
then check the holdout once: its report withholds item detail and counts each run.

Then `python jsa.py eval` reports apply recall, recommendation precision, apply-versus-skip disagreements, false
exclusions and per-category results with raw counts, and lists each disagreement with its reasons, and `python jsa.py eval failures` shows a
spread of eligibility rejections with the text behind each (postings you haven't labeled yet are left out).

## Reading posting details and stale listings
- `search.read_posting_details: true`: after a live `discover`, SmartRecruiters and Workday postings that have no description
  but are not excluded, are in scope, recent and score at least tier C are read one at a time (at most 20 a run,
  twice the usual gap between requests, answers cached 12 hours). Only the posting id is used to build the
  address; any address in a response is ignored. A rate limit stops the reads and the rest wait for the next run.
  Workday reads are limited to 15 a run and share the Workday request budget and 5-second spacing. See
  `docs/safety.md` ("Reading Workday job descriptions"). `discover` reports `details: {read, failed, left_for_next_run, stopped}`. Descriptions are saved to the cache.
- SmartRecruiters listings are read up to 10 pages of 100 postings. If a company has more, the run says the result
  is incomplete.
- `evaluation.stale_days` (for example 90): older or undated postings appear under `stale_or_unverified`, not in
  `top`, however well they score.

## Where a posting sits (geography)
Every evaluation carries `geography`: `local`, `us_remote`, `fl_relocation` (in Florida, outside your commuting
areas), `us_relocation` (out of state, or remote but closed to your state), `international` or `ambiguous`
(needs investigation), plus `in_scope`. Reuses `objectives.locations` and `objectives.relocation`:
- `relocation.willing: true` brings out-of-state postings into scope; `conditions` records your terms.
- `relocation.international: true` (with `willing`) is the only way other countries come into scope.
- `discover` shows `top` (local and remote), `relocation`, `to_investigate`, `secondary_review` and
  `needs_description` as separate lists and reports `geography.out_of_scope` counts. Nothing is deleted; hard
  eligibility enforcement is still the separate `pipeline.enforce_eligibility`.
- `background.languages: [{language, proficiency: native|professional|conversational|basic|none}]` turns on
  language checks ("Spanish-speaking", "fluent in Japanese"). A language you haven't recorded becomes a question.
- `track update --set status=skipped --set decision_reason=<reason>` records why (`location`, `commute`,
  `relocation`, `too_senior`, `unrelated`, `pay`, `hours_or_shift`, `language`, ...). It is evidence only and
  never edits your preferences.

## Requirement matching

Add `{id: requirements, weight: 2}` to `evaluation.criteria` to let stated requirements affect the score.
`evaluation.fresh_days` (default 2) orders newer postings first within a tier. `jsa analyze pending` and
`jsa analyze save` cache the skill's reading of requirements; see `workflows/evaluation.md`.

`evaluation.require_description: true` holds postings that have no description (SmartRecruiters and Workday
listings carry none) under the recommend threshold and lists them under `needs_description`, so a title and
location alone never earn a recommendation. Off unless set.

`evaluation.min_title_match` (for example 0.5) keeps postings whose title doesn't resemble your targets under the
recommend threshold, however well they score on location or arrangement. They are kept: `discover` lists the ones
that would otherwise have qualified under `secondary_review`.
