# Changelog

All notable changes to this project are documented here. It uses [Semantic Versioning](https://semver.org).
A change to the profile format bumps `schema_version` and the major version, with a migration note here.

## Unreleased
- Optional profile keys: title synonyms, contract-to-hire, location region/residency/search_as, tier cutoffs and a
  `pipeline` section. Existing profiles remain valid and need no migration.
- Remote residency check and employment-type filter (both opt-in).
- `jsa config show`, `jsa init --template`, and stage counts and open questions in `jsa discover`.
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
