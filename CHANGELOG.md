# Changelog

All notable changes to this project are documented here. It uses [Semantic Versioning](https://semver.org).
A change to the profile format bumps `schema_version` and the major version, with a migration note here.

## Unreleased
- Workday: reads the public description of postings worth reading (`search.read_posting_details`, at most 15 a run,
  inside the shared Workday budget and pacing). `docs/safety.md` amended (approved): limits on every request.
- Every request: bounded timeouts, response size caps (20 MB listing, 1 MB detail, after decompression), and the
  destination checked on the connection itself (resolved addresses must all be public; the socket goes to the
  checked address); proxy settings ignored.
- Two verified boards added to the seed list (DYOPATH, Intermex).
- SmartRecruiters: pages beyond the first 100 postings (cap 1,000 a company, reported as incomplete when hit) and,
  with `search.read_posting_details: true`, reads the public detail page of postings that already look worth
  reading (cap 20 a run, paced, cached 12 h, one fixed destination built from validated ids).
- `evaluation.stale_days`: postings older than that, or undated, are listed as `stale_or_unverified` and never
  count as current recommendations.
- Geography classes (local, US remote, Florida relocation, out-of-state relocation, international, ambiguous) on
  every evaluation; `discover` lists relocation and to-investigate postings apart from the local shortlist and
  counts out-of-scope ones. International is off unless `objectives.relocation` has `willing` and `international`.
- `background.languages`: foreign-language requirements are compared with what you record; an unrecorded
  language is a question. Checked only when the key is present.
- `evaluation.require_description` holds postings without a description (listed as `needs_description`); title
  floor misses are kept as `secondary_review` instead of being dropped.
- Tracker: `decision_reason` records why a posting was turned down (evidence only). `jsa eval report` splits
  rule-screened postings from realistic ones (`by_scope`).
- Title scoring respects job level and ignores generic titles; optional `evaluation.min_title_match`.
- Requirement checks flag over-reaching evidence for review; unread requirement lines lower confidence; the
  analysis cache keeps raw model answers and re-checks them on read.
- `jsa eval`: recall, precision, apply/skip disagreements, false exclusions and per-category counts; a holdout
  set (`--set holdout`).
- Scoring: mandatory vs preferred requirements, transferable experience (`requirements` criterion), friction,
  S-D tiers, freshness ordering, credibility flags. Optional `evaluation.fresh_days` and `analysis_model`.
- `jsa analyze` caches the skill's requirement analysis; `jsa eval label` and `jsa eval failures`.
- Eligibility (pass / fail / unknown) with questions; opt-in `pipeline.enforce_eligibility` and optional
  `background.clearances` / `not_held` keys.
- `jsa eval` compares scoring with hand-labeled postings.
- Years over your limit lower the score gradually instead of scoring zero.
- Fixed: entity-escaped HTML was left in job descriptions.
- Optional profile keys: title synonyms, contract-to-hire, location region/residency/search_as, tier cutoffs and a
  `pipeline` section. Existing profiles remain valid and need no migration.
- Remote residency check and employment-type filter (both opt-in).
- `jsa config show`, `jsa init --template`, and stage counts and open questions in `jsa discover`.
- Job-board requests use httpx with retries, per-host spacing and an allowlist of public API hosts; a failing
  source never stops a run.
- Duplicates are decided by ATS posting or requisition id, then URL. Lookalikes are flagged, no longer merged.
- `jsa alerts import` (saved .eml files), `jsa review list`, `jsa companies`, `jsa email status`.
- Offline link safety checks and a company registry. New dependency: httpx (retries, timeouts, mockable transport).
- Workday sources (read-only listing search) with shared request pacing; `jsa companies seed` with a verified list.
- `jsa email setup|fetch|forget`: optional read-only Gmail import; password from the OS credential store or an
  environment variable. New optional dependency: keyring (keeps the password out of files and shell history).
- `jsa review resolve`: follows non-board alert links under the rules in docs/safety.md.
- docs/safety.md: data-handling section now covers Workday listings, link following, read-only email and the
  credential store. Submission safeguards unchanged.
- Rate limits: one Workday request at a time with 5-second spacing and a per-run budget, `Retry-After` honoured,
  persistent suspension after repeated limits, cached listings.
- Run logs no longer include alert-link host names or email file names. Tests are blocked from the network.
- `jsa discover --cached` and `--days 0`; `jsa review summary`; excluded role titles with keep phrases;
  `background.do_not_claim`; salary preference keys; clearer error for a missing mail folder.
- `background.skill_entries`: internal context and proficiency record; `draft-check` rejects unconfirmed skills.
  Playbooks now carry the resume, matching and preparation-checklist rules.
- Fixed: `draft-check` flagged dates that matched the profile when a newline or tab followed them.
- Fixed: IT phrases such as "remote desktop" or "hybrid cloud" no longer set a job's work arrangement.

## [0.1.0] - 2026-11-12
### Added
- Onboarding skill (`job-search-setup`): an adaptive interview, resume/LinkedIn extraction, contradiction checks, strategy approval, and profile generation.
- User profile schema v1 (`schema_version: 1`):
  - fact ledger with verified/unverified facts
  - hard filters, weighted criteria, caps and adjustments
  - locked approval-gated actions
- Core engine CLI (`jsa`):
  - `discover`: Greenhouse, Lever, Ashby and SmartRecruiters adapters
  - `evaluate`: explainable rule scoring
  - `track`: deduplicated, atomic, backed-up CSV tracker
  - `followups`, `report`, `history`, `search-links`, `extract`
  - `draft-check`: flags invented claims
  - `skill install`: personal-skill generation
  - `schedule render`: six scheduled-task prompts
- Generic personal-skill template that holds paths only and reads the profile at runtime.
- Workflow playbooks: discovery, evaluation, resume tailoring, applications, interview prep, follow-ups, scheduled runs, profile updates; ATS form-filling playbooks.
- Six hypothetical example profiles across different careers.
- Acceptance testing (see docs/testing.md) found and fixed:
  - CLI flag order: `--user`/`--home` now work before or after the subcommand
  - empty status on `track add`; `track update --why` ignored
  - pay-floor rules on hourly postings: added `pay_*_annual` / `pay_*_hourly` fields
  - years parsed as the smaller number; phone parsing
  - YAML tracebacks; Windows console encoding
  - `draft-check` now catches inflated years and in-progress credentials
  - the approval summary lists every fact for confirmation
  - unknowns are reported even without a matching criterion
  - `weighted_score` shows clipped adjustments
- Tests: onboarding lifecycle, profile validation, cross-industry scoring, engine, no-personal-data scan, opt-in live ATS checks.
