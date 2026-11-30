# Phase 1: Configuration and Titles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Every search preference is set in the profile YAML, takes effect without editing Python, and
`jsa config show` says which settings are enforced now.

**Architecture:** Optional additions to the existing profile schema. Small new modules (`employment`, `geo`,
`config`) called from the existing evaluator, links and CLI. New behavior activates only when its new key is
present, so existing profiles score exactly as before.

**Tech Stack:** Python 3.10+, PyYAML, jsonschema, pytest. No new dependencies.

**Spec:** [SPEC.md](../../../SPEC.md)

## Global Constraints
- Old profiles stay valid and score identically (except the arrangement-detection bug fix in task 2).
- Upstream baseline of 82 passed, 3 skipped must hold.
- `docs/safety.md` unchanged. `mode: automatic` is rejected by validation.
- Defaults: mode `dry-run`, `max_daily_applications` 25.
- Unknown employment type or geographic eligibility is flagged, never assumed or excluded.

## Review Focus
1. IT phrases ("remote desktop", "hybrid cloud") must not change a job's work arrangement.
2. Same-named cities in other states ("Weston, MA") must not count as local.
3. Pay-transparency or privacy text naming states must not exclude a remote job.
4. "Contract Administrator" is a job title, not a contract position.
5. A profile without the new keys must not start excluding jobs.

## Tasks
Each task: write the failing test, watch it fail, implement, run the whole suite.

### 1. Git exclusions — `.gitignore`, `tests/test_gitignore.py`
`test_private_files_are_ignored` (parametrized with `git check-ignore`) and `test_no_tracked_file_is_ignored`.

### 2. Schema and validation — `schemas/user-profile.schema.json`, `profile.py`, `tests/test_config.py`
Optional keys: `objectives.title_synonyms`, `employment_types: contract_to_hire`, location `region`,
`residency`, `search_as`, `evaluation.tier_cutoffs {S,A,B,C}`, top-level
`pipeline {mode, max_daily_applications, enforce_employment_types}`.
Semantic errors: automatic mode, cutoffs not strictly descending, unrecognized state.
Also fix `jobs.detect_arrangement` for IT phrases.

### 3. Employment types — `employment.py`, `evaluate.py`
`classify(job: dict) -> set[str]` (empty = unknown). Enforced only with
`pipeline.enforce_employment_types: true`.

### 4. Geography — `geo.py`, `evaluate.py`
`state_code(value) -> str | None`, `mentions_place(text, name, region) -> bool`,
`remote_eligibility(job, state) -> tuple[str, str]` with status `eligible | ineligible | unknown`.
Ineligible excludes only when no local location matches; unknown is listed in `unknowns`.

### 5. Title synonyms and links — `evaluate.py`, `links.py`
Phrase match on normalized titles. Links add one query per synonym group when `search.queries` is empty and use
`search_as` for place names.

### 6. `config show`, starter profile, run report — `config.py`, `cli.py`, `configuration/`
`config.settings(prof) -> list[dict]` (`key`, `value`, `status: enforced|scoring|reserved|inactive`, `note`),
`config.render(prof) -> str`; `jsa config show [--json]`; `jsa init --template <name>`;
`discover` output gains stage counts, exclusion reasons, validation failures, open questions, `llm_calls`.

### 7. Acceptance and docs — `tests/test_phase1_acceptance.py`, docs, `PROJECT_STATUS.md`
Editing each search preference in a copy of the starter YAML changes CLI output; `config show` lists every
search, objective, evaluation and pipeline key in the schema.
