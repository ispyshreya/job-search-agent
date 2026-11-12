# Turning the interview into a profile

The profile is YAML at `{{JSA_HOME}}/users/<id>/profile.yaml`. The schema is `{{ENGINE_ROOT}}/schemas/user-profile.schema.json`. Start from the skeleton `jsa init` created, fill it in, and run `jsa profile validate` until it passes. Five complete examples are in `{{ENGINE_ROOT}}/examples/hypothetical-profiles/`. Copy the style of the closest one.

## Mapping answers to fields
| Interview answer | Profile field |
|---|---|
| Name, location, authorization, timeline | `user.*` |
| Contact details (only for form prefill) | `user.contact.*` |
| Resume roles | `background.positions[]`, with `fact_ids` linking to the accomplishments |
| Each accomplishment | `background.facts[]`: `{id: f1, text: "...", source: resume\|user\|linkedin\|document, verified: true\|false}` |
| Degrees, licenses, certifications | `background.education[]`, `licenses[]`, `certifications[]` (`status` + `verified`) |
| Titles they want | `objectives.target_titles` |
| Words for work they want / don't want | `objectives.content_keywords.prefer` / `.avoid` |
| Seniority + years tolerance | `objectives.seniority.levels`, `max_years_required`, `stretch_years` |
| Locations by priority | `objectives.locations[]` (`primary`/`secondary`/`acceptable`); `aliases` for suburbs and abbreviations; a `Remote` entry if remote is OK |
| Pay floor and target | `objectives.compensation.base_min` / `base_target`; `location_overrides` for higher-cost places |
| Companies to target / avoid | `objectives.companies_target` / `companies_avoid` (avoid = auto-skip) |
| Title words to skip ("Intern", "Sales") | `objectives.title_keywords_exclude` (auto-skip) |
| Industries they refuse to work in | `objectives.industries_avoid` (auto-skip when named in the posting) |
| Dealbreakers | `evaluation.hard_filters[]`. Each rule describes the **disqualifying** condition. |
| Ranking of what matters | `evaluation.criteria[]` weights |
| "Never top-tier" | `evaluation.caps[]` (`max_score`) |
| Small bumps up or down | `evaluation.adjustments[]` (`points`) |
| Industry-specific things worth tracking (clearance, license, shift, union) | `extra_tracker_fields`, plus a custom criterion or rule that uses them |
| Never mention to employers | `application.private_topics`; long-term goals in `objectives.private_goals` |
| People or networks not to contact | `application.people_to_avoid` |
| Standard application answers | `application.standard_answers[]` (`approved: true` once confirmed) |
| Prefill / email / browser permissions | `permissions.*`. Keep all six locked approvals. |
| Scheduled runs, notifications, integrations | `automation.*` |
| Anything unknown | `gaps[]` (`blocking: true` only if the search can't run without it) |

## Rules (hard filters, caps, adjustments)
A rule matches a job when the condition is true:
```yaml
- {field: description, op: contains_any, value: ["no visa sponsorship", "must be a US citizen"], reason: "needs sponsorship"}
- {field: pay_max, op: lt, value: 55000, reason: "pay below floor"}
- {field: travel_percent, op: gt, value: 50, reason: "travel over 50%"}
- {field: work_arrangement, op: equals, value: onsite, reason: "onsite only"}
```
- **Fields:**
  - title, company, location, description
  - pay_min, pay_max (in the posting's own period), years_required, travel_percent
  - company_size, work_arrangement, employment_type
  - any `extra_tracker_fields` name
- **Ops:** contains_any, not_contains_any, equals, in, not_in, lt, lte, gt, gte, missing.
- **Missing data never matches** (except `op: missing`). So a pay-floor filter doesn't drop postings that don't list pay; the compensation criterion marks pay as unknown instead.

## Criteria
- **Built-in ids:** `title`, `content`, `location`, `compensation`, `seniority`, `company`, `travel`, `arrangement`, `industry`. Use only the ones that matter, weighted by the user's ranking.
- **Custom criteria:** any other id with `positive_signals` / `negative_signals` (phrases looked for in the posting). Examples:
  - **Healthcare:** `{id: magnet_hospital, weight: 1, positive_signals: ["magnet designation", "magnet hospital"]}`
  - **Construction:** `{id: project_scale, weight: 2, positive_signals: ["$50m", "ground-up", "design-build"], negative_signals: ["residential remodel"]}`
  - **Software:** `{id: stack, weight: 2, positive_signals: ["python", "kubernetes"], negative_signals: ["cobol"]}`

## Search sources
- **Find each target company's careers page.** If it links to one of these, add a source:
  - `boards.greenhouse.io/<token>` or `job-boards.greenhouse.io/<token>` → `{type: greenhouse, id: <token>, name: <Company>}`
  - `jobs.lever.co/<slug>` → `{type: lever, id: <slug>}`
  - `jobs.ashbyhq.com/<org>` → `{type: ashby, id: <org>}`
  - `jobs.smartrecruiters.com/<companyId>` → `{type: smartrecruiters, id: <companyId>}`
- **Check each board id:** `jsa --user <id> discover --source greenhouse:<token> --all --limit 3` should list postings. HTTP 404 means a wrong id.
- **Other career pages** (Workday, iCIMS, custom sites) → `{type: career_page, name, url}`. Claude checks these with web fetch or the browser.
- **Niche boards** → `{type: job_board, name, url}`, and add the board to `search.job_boards` if it's one of the supported click-through boards.
- **`search.queries`:** 3–8 short searches combining titles and key skills. Defaults to `target_titles` when left empty.

## Facts: verified vs. assumed
- From a resume the user confirmed → `source: resume, verified: true`.
- Said by the user → `source: user, verified: true`.
- Inferred by you (e.g. "probably managed a team") → `source: inferred, verified: false`. Ask before relying on it. Drafts never use unverified facts, and `jsa draft-check` flags them.

## Before asking for approval
1. `jsa --user <id> profile validate` passes.
2. `jsa --user <id> profile summary` reads correctly. Show it to the user.
3. Spot-check the scoring:
   - write one plausible "ideal" posting and one clear mismatch as JSON
   - run `jsa --user <id> evaluate --job-file <file>`
   - the ideal should score ≥ the strong threshold and the mismatch should score low or be excluded
   - if not, adjust the weights or keywords and say what you changed
4. Add a changelog entry: `{date, change: "Initial profile from onboarding"}`.
