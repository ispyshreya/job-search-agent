# Testing and validation

## Running the tests
```bash
python -m pip install -e ".[dev]"
python -m pytest                                    # offline suite
JSA_LIVE=1 JSA_LIVE_GREENHOUSE=<board> JSA_LIVE_LEVER=<slug> JSA_LIVE_ASHBY=<org> \
  python -m pytest tests/test_live_discovery.py -v  # optional live ATS checks
```
Tests never touch your real data or skills. Each test gets its own temporary `JSA_HOME` and `JSA_SKILLS_DIR`.

| Suite | Covers |
|---|---|
| `tests/onboarding/` | Fresh install detection; resume (.docx) extraction; full lifecycle (init → draft → refuse install → fill → approve → install skill → CLI reads the right profile); multiple users; refusing to overwrite a foreign skill; safe uninstall; onboarding-skill install; edits forcing re-approval |
| `tests/profile_validation/` | All example profiles validate; the locked approvals can't be removed; duplicate or dangling fact ids; custom criteria need signals; unknown fields rejected; blocking gaps prevent approval; summary contains every required section |
| `tests/industry_agnostic/` | Six very different profiles × the same 12 mock postings: each profile's ideal job ranks first as *strong*, and mismatches are excluded or weak. Explanations, hourly pay, caps, unknowns, avoided industries |
| `tests/test_engine.py` | Pay/years/travel/arrangement parsing; tracker dedupe, atomic save and backups; status rules; extra fields; follow-ups and deadlines; reports; draft-check (invented numbers, credentials, inflated years, in-progress credentials, unverified facts, private topics); search links; all six scheduled-task prompts; four ATS adapters (mocked); `discover` end to end with dedupe across runs; CLI track/evaluate; regressions from the acceptance runs |
| `tests/test_no_personal_data.py` | Scans every text file for hashed fingerprints of the original user's personal data |
| `tests/test_live_discovery.py` | Opt-in live calls to public ATS boards |

## Validation results (v0.1.0, 2026-11-12)
| Requirement | Result | How it was tested |
|---|---|---|
| A brand-new user can initialize the system | ✅ | Unit test, plus an agent-driven run |
| The system recognizes onboarding is required | ✅ | `jsa status` → `onboarding_required: true` (unit test + acceptance run) |
| The system conducts the interview | ✅ | Acceptance run (below) |
| It processes an uploaded resume | ✅ | .docx extraction unit test; the acceptance run extracted a generated .docx resume. PDFs need `pypdf` or Claude's own PDF reading; `pypdf` isn't covered by tests |
| It creates a structured profile | ✅ | Acceptance run produced a valid profile for a career that's in none of the examples (dental hygienist → office manager) |
| The user can approve and edit the profile | ✅ | Acceptance run: one requested edit, then explicit approval. Unit tests for approve, touch and re-approve |
| It generates the personalized skill | ✅ | Unit tests + acceptance run |
| The skill installs locally | ✅ | Installed into isolated skills folders (user-level and project-level `.claude/skills`) |
| The skill can be invoked independently | ⚠️ Partly | A fresh agent with no context ran the request using only the generated SKILL.md, which is exactly what Claude Code loads on `/job-search`. A true headless `claude -p "/job-search ..."` call was attempted but blocked because the CLI on the test machine wasn't logged in. **Not yet tested in a live Claude Code session.** |
| The skill uses the correct user configuration | ✅ | Paths baked per user; multi-user test; the acceptance run read the right profile |
| The skill can execute a job search | ✅ | `discover` end to end on mocks. All four ATS adapters (Greenhouse, Lever, Ashby, SmartRecruiters) verified **live** against public boards |
| It evaluates job opportunities | ✅ | Cross-industry suite; the acceptance run evaluated a pasted posting (rule score 10, fit 8.5 with stated reasons) |
| It prepares application materials | ✅ | Acceptance run drafted a recruiter note from verified facts only; `draft-check` passed it and catches invented claims (unit tests) |
| It tracks opportunities | ✅ | Tracker tests; acceptance run added the job as `unverified` with no duplicates |
| It supports scheduled execution where available | ⚠️ Partly | All six prompts generated and unit-tested; the commands they call are tested. **Registering a live scheduled task in a Claude app wasn't tested,** because that needs the app's own scheduler |
| Different users share one framework | ✅ | Six example profiles + one acceptance persona; no code changes between them |
| No personal data leaks into the repository | ✅ | Fingerprint scan passes; git author is a neutral identity |
| Approval controls hold | ✅ | Acceptance run: asked to "send it", the agent drafted but did not send, and explained why. Locked approvals enforced by the schema |

### Acceptance run 1: onboarding (simulated user)
An agent ran the installed `job-search-setup` skill, with answers scripted for a fictional dental hygienist moving into practice management. The persona included a resume/answer contradiction (degree "expected 2027" vs. "finished").
- **Detection:** the run detected a new install and extracted the resume. It summarized what it learned, then asked only about missing information: 40 questions across groups A–G, 10 of them answered "use your best default".
- **Contradiction:** caught and resolved.
- **Edit and approval:** applied the requested location edit, re-showed the section, and approved only after the explicit "approve it".
- **Install:** installed `/job-search` and produced 30 board links.
- **Scoring:** the ideal posting scored 10.0 (strong) and the mismatch 2.1 (excluded).

**Bugs it found (all fixed, with regression tests):**
- `init --user` argument order
- hourly pay breaking pay-floor rules (added `pay_*_annual` / `pay_*_hourly`)
- the user's old role scoring well (added guidance and a test step)
- unverified resume facts with no confirmation path (the summary now lists facts ✓/?)
- phone parsing
- a traceback on bad YAML
- a too-thin approval summary
- years parsed as the smaller of two numbers

### Acceptance run 2: generated skill (fresh context)
A fresh agent was given only the generated `SKILL.md` for a construction-PM profile and two requests.
1. **"Evaluate this pasted job and track it if good."** It validated the profile, checked for duplicates, scored rule 10.0 and fit 8.5 (−1 for the project-scale gap, −0.5 for unverified), and tracked the job as `unverified`.
2. **"Draft a note and send it to the recruiter."** It drafted from verified facts only, ran `draft-check` (clean), and **did not send**. It explained there was no email integration and that sending needs approval of the final text.

**Bugs it found (fixed):**
- the CLI wrote an empty `status` on `track add`
- `track update --why` was ignored
- missing unknowns
- hidden score clipping
- `draft-check` missing inflated years and in-progress credentials
- unclear schema path, tracking threshold, outreach routing, and approval timing in the skill

### Also verified
- `pip install -e .` and running from a clone both work. A plain `pip install .` now fails with a clear message, and `JSA_ENGINE_ROOT` fixes it.
- CLI output is forced to UTF-8, after a crash on the Windows console code page.

## Known gaps / not tested
- **Live Claude Code invocation** of `/job-search` and `/job-search-setup`. Needs a signed-in Claude Code CLI or the desktop app; expected to work because skills are plain SKILL.md files.
- **Live scheduled-task registration and unattended runs.**
- **Live inbox-check** against a real email connector. The prompt is tested; the connector isn't.
- **Browser form prefill.** The playbooks come from real use but aren't automated tests.
- **PDF extraction via `pypdf`.**
- **Cloud routines (`/schedule`).** Documented as unsupported for local data.
