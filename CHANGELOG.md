# Changelog

All notable changes to this project are documented here. It uses [Semantic Versioning](https://semver.org).
A change to the profile format bumps `schema_version` and the major version, with a migration note here.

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
- Tests: onboarding lifecycle, profile validation, cross-industry scoring, engine, no-personal-data scan, opt-in live ATS checks.
