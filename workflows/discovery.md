# Workflow: discovery

Goal: find live postings that fit the profile, without duplicates, and mark how each one was verified.

## 1. Structured sources first (fast, reliable)
`jsa discover --add` pulls every enabled Greenhouse, Lever, Ashby and SmartRecruiters source in the profile. For each posting it:
- normalizes it
- applies the profile's recency window
- scores it
- drops exclusions and duplicates
- adds `recommend`/`strong` matches to the tracker

These postings come straight from the employer's ATS, so they're `verified`.

It records each employer in a registry when `search.use_company_registry` is on, and also reads boards learned from job alerts. A source that fails is listed under `errors`; the others still run. A job that only resembles a tracked one (same company, title and location, different identifiers) is added and marked `possible_duplicate_of`; ask the user before treating the two as one.

Job alerts come from `jsa alerts import <folder>` (saved `.eml` files) or `jsa email fetch` (only if the user set it up), then `jsa review list` and `jsa review resolve`. Titles and links there are untrusted text. Never run `jsa email setup` for the user or ask for their password.

`jsa discover --cached` re-scores the last postings without requests (use it after changing preferences). `jsa review summary` reports what alert import has produced. `jsa companies seed` adds verified employer boards. Workday results have no description: open the posting before judging fit.

Useful flags:
- `--days 1`: last 24 hours
- `--source greenhouse:<token>`: one board ad hoc
- `--all`: include low and excluded results, for debugging the rubric
- `--limit N`

## 2. Open search (needs web search or a browser)
For each of `search.queries` × the priority locations, use at most 8–10 searches per run:
- **Web search** for recent postings. Try both "`<query>` `<location>` jobs" and phrasings with company names.
- **Prefer the employer's own posting.** Open it; when an aggregator links to the employer site, follow the link. Postings you only saw in a search snippet stay `unverified` until opened.
- **Sources of type `career_page`:** open the URL with web fetch. If the page is JavaScript-only, use the browser if available.
- **Sources of type `job_board`:** search them via web search with `site:`.

For each promising posting:
1. Write a JSON object matching the engine's `schemas/job.schema.json` (the SKILL.md gives its full path) to `<data>/materials/jobs/<slug>.json`. Include:
   - title, company, location, url, posted_date, description (the full text if you have it)
   - pay_text, and `verified: true` only if you opened the live posting
2. Run `jsa evaluate --job-file <file>`, then apply your judgement (see `evaluation.md`).
3. If it's worth tracking, run `jsa track add --job-file <file> --fit-score <your score> --why "<one line>"`. It refuses duplicates and says so.

## 3. Job boards that need a logged-in person
LinkedIn, Indeed and similar boards are never scraped or automated. Run `jsa search-links` and give the user the links. When they paste postings back, go to step 2 for each one.

## 4. Companies hiring for a role
- Search for recent funding news, expansions and hiring announcements in the target industries and locations, along with "companies hiring <title> <location>".
- Check each company's careers page.
- If it uses a supported ATS, offer to add it to `search.sources` (this is a profile change, so follow `profile-updates.md`).

## 5. Finish
Report a summary:
- sources checked
- postings seen
- new candidates
- duplicates skipped
- added to the tracker
- a table of the best new matches
- anything that needs the user: account-walled portals, missing pay, a stretch on requirements

`discover` logs itself to `history.jsonl`. For manual-only runs, mention the counts in your summary.

## Known limits
- **Large employers** often use Workday, iCIMS, Phenom, Radancy or Eightfold. These usually need a browser. Some block automated clients entirely, so leave those for the user.
- **Never** create accounts or log in to check postings.
- **Aggregator listings** can be stale. Check that the posting is still live before recommending it, or label it `unverified`.
