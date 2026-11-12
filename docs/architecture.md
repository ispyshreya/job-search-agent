# Architecture

This document has two parts. Part 1 audits the single-user system this project was extracted from. Part 2 describes how that system was rebuilt as a multi-user, industry-agnostic framework.

---

## Part 1: Audit of the original system

The original was a working job-search assistant for one person, run as Claude sessions inside a project folder. It had no codebase. Its "code" was a set of conventions, files, memory notes, one scheduled task and ad-hoc Python snippets that Claude wrote in-session. The audit below lists every capability it had and classifies each one.

### 1.1 Workflows found

| # | Workflow | How it worked | Classification |
|---|---|---|---|
| 1 | **Sourcing (sweeps)** | Claude wrote a "brief" (candidate summary, target roles, locations, pay floor, exclusions, scoring rubric, output schema) and handed it to sub-agents. They queried public ATS JSON endpoints (Greenhouse, Lever, Ashby), employer career pages and web search, and returned a JSON array of postings. | Reusable mechanism. Brief contents were user-specific. |
| 2 | **Search-link generation** | A markdown file of pre-built LinkedIn/Indeed search URLs per region and keyword. The user clicked them manually; no LinkedIn scraping was allowed. | Reusable. Regions and keywords were user preferences. |
| 3 | **Evaluation / scoring** | A 1–10 composite fit score based on pay vs. floor, location (with hard caps for out-of-region roles), job content vs. preferred work, travel, years required vs. experience, and company size/stage. Penalties applied for "desk-heavy" roles, a cap applied to large employers, and a second "lifestyle" score was layered on top. Every row carried a one-line `why_fit`. | The mechanism (weighted criteria, penalties, caps, explanations) is reusable. Every weight, cap and keyword was a personal preference. |
| 4 | **Seniority guard** | Only recommend roles asking ≤ ~5 years (the user had ~3). Flag 6–7 as a stretch, skip 8+ and Director/VP titles except at tiny startups. | Reusable rule, parameterized by experience. |
| 5 | **Tracking** | `leads.csv` was the master pipeline: score, company, role, location, years, pay, travel, clearance, URL, contact, date found, `status` + `status_date`, notes and derived score columns. Python updated it atomically (temp file + `os.replace`) and backed it up before bulk edits. Companion trackers held companies and contacts. | Reusable. Columns like clearance and coastal score were industry/preference-specific, so they become configurable extra fields. |
| 6 | **Status taxonomy** | A clean state word (`new`, `drafted`, `ready-to-submit`, `applied`, `interviewing`, `closed`, `on-hold`, `skipped`, `cancelled`) plus a separate date column. Details went in notes. | Reusable as-is. |
| 7 | **Application preparation** | Claude filled ATS forms in the user's real browser (Claude in Chrome), leaving **Submit** to the user. It kept per-ATS playbooks (Greenhouse react-select, Lever location quirks, Ashby file inputs, Paylocity dropdowns, Workable dates, ADP shadow DOM, Rippling radios). Standing answers: education entries, LinkedIn URL, privacy acknowledgments ticked, EEO/veteran/disability declined, "may we contact current employer" = No, SMS opt-in = No. | Mechanism reusable. ATS playbooks are generic. Standing answers were personal, so they become `application.standard_answers`. |
| 8 | **Account walls** | Workday/iCIMS/Dayforce/UKG and similar portals that need an account were logged as "needs account" and left for the user. | Reusable rule. |
| 9 | **Cover letters & resumes** | Tailored cover letters were produced as .docx/.pdf. Resumes were maintained by the user; Claude tailored emphasis but never invented facts. | Reusable. Tone rules were personal. |
| 10 | **Outreach drafting** | Short notes to recruiters and hiring managers were drafted to markdown files. **The user sent everything himself**, and there was an exclusion list of people never to contact. | Reusable. The "never send" rule becomes a framework-wide safety control, and the exclusion list becomes config. |
| 11 | **Messaging style rules** | No self-selling, short, objectives + ask, and never mention certain private goals to employers. | Reusable as `writing_style` + `private_topics` config. |
| 12 | **Company research & interview prep** | A per-interview brief covering what the company does, the story that matters now, the role, "why you fit, lead with these", smart questions, watch-outs and logistics. Plus cost-of-living comparisons between locations. | Reusable template. |
| 13 | **Inbox status check (scheduled)** | A scheduled task (twice daily) read email **read-only** via a Gmail connector and classified each job email as ACTIVE (interview, assessment, scheduling), CLOSED (rejection, filled) or confirmation. It updated the tracker's status, status_date and notes only, logged to `inbox-check-log.md`, surfaced due reminders from `reminders.md`, and sent one push notification only if something changed. Hard rule: always read the full email body; never classify by subject. | Reusable. Needs an email integration. |
| 14 | **Reminders / follow-ups** | A markdown table of follow-ups with a due date and status. Due = within 2 days of the due date or overdue. | Reusable. |
| 15 | **Strategy pivots** | The user's targets changed several times (business development → engineering consulting → hands-on hardware). Each pivot re-weighted the rubric and re-scored existing rows. | Reusable as **profile versioning + re-score**. |
| 16 | **Persistent memory** | Preferences lived in Claude memory notes (one fact per file). | Replaced by a single structured profile. |

### 1.2 Integrations found

| Integration | Used for | Needs |
|---|---|---|
| Public ATS APIs (Greenhouse, Lever, Ashby) | Discovery | Nothing; public endpoints |
| Large-employer search APIs (Eightfold, Radancy) | Discovery | Some block non-browser clients and need the in-app browser |
| Web search | Discovery, company research | Claude's WebSearch tool |
| Claude in Chrome | Form filling and file upload | Browser extension + per-site permission |
| Built-in browser pane | Reading JS-rendered postings | Desktop app (cannot upload files) |
| Gmail connector (read-only) | Inbox status checks | Connector authorization |
| Calendar connector | Interview times | Connector authorization |
| Scheduled tasks | Twice-daily inbox check | Claude desktop app with scheduled tasks |
| Push notifications | Alerts | Desktop/mobile app |
| docx/pdf tooling | Cover letters | Office skills |

### 1.3 What was personal (and is excluded)

The name, contact details, address, resume content, employer history, target industry and regions, pay numbers, private long-term goals, named recruiters, and lists of people and companies to avoid. **None of this is in this repository.** The automated test `tests/test_no_personal_data.py` checks hashed fingerprints of those values against every file.

### 1.4 Weaknesses fixed in the rebuild

- **Knowledge was scattered** across memory notes, a README, a handoff doc and task prompts. It is now **one profile file**.
- **Rubric changes meant rewriting prose.** Weights and caps are now **data** that the scoring engine reads.
- **Python snippets were rewritten each session.** They are now a tested CLI (`jsa`).
- **No duplicate detection** beyond Claude's attention. There is now a deterministic dedup key.
- **Facts could drift** in drafts. There is now a fact ledger and a draft checker that flags unverifiable numbers.

---

## Part 2: The generalized architecture

```
            ┌──────────────────────────────┐
  user ───▶ │  Skill: job-search-setup     │  first run / profile updates
            │  (onboarding interview)      │
            └──────────────┬───────────────┘
                           │ writes + approves
                           ▼
            ┌──────────────────────────────┐
            │  Layer 2: User configuration │  <data>/users/<id>/profile.yaml
            │  (schema-validated YAML)     │  (one directory per user)
            └──────────────┬───────────────┘
                           │ jsa skill install
                           ▼
            ┌──────────────────────────────┐
  user ───▶ │  Skill: job-search[-<id>]    │  generated from a generic template;
            │  (Layer 3: execution)        │  holds PATHS only, reads profile at runtime
            └──────┬───────────────┬───────┘
     on demand     │               │  scheduled-task prompts (jsa schedule render)
                   ▼               ▼
            ┌──────────────────────────────┐
            │  Layer 1: Core engine        │  python package `jobsearch_agent` (CLI: jsa)
            │  discovery · evaluation ·    │  + workflow playbooks in workflows/
            │  tracking · materials check ·│
            │  reports · scheduling        │
            └──────────────────────────────┘
                           │
                           ▼
            <data>/users/<id>/  tracker.csv · history.jsonl · materials/ · reports/
```

### Layer 1: Core engine (`src/jobsearch_agent/`, `workflows/`)

Deterministic work lives in Python. Judgement work lives in markdown playbooks that Claude follows.

| Capability | Deterministic part (CLI) | Judgement part (playbook) |
|---|---|---|
| Discovery | `jsa discover`: Greenhouse, Lever, Ashby, SmartRecruiters adapters, normalized to `job.schema.json`, pre-filtered by profile, deduped against the tracker. `jsa search-links` builds job-board URLs. | `workflows/discovery.md`: web search, career pages, boards that need a browser |
| Extraction | `jsa extract`: resume/JD text from .docx/.txt/.md/.pdf | Claude reads anything the script can't parse |
| Evaluation | `jsa evaluate`: hard filters, weighted criteria, caps, per-criterion explanations, unknowns flagged | `workflows/evaluation.md`: Claude adjusts with reasoning and records both scores |
| Duplicate detection | `jsa track add` refuses duplicates (URL or normalized company+title) | — |
| Resume / cover letter | `jsa draft-check`: flags numbers, employers, schools and credentials not in the verified fact ledger | `workflows/resume-tailoring.md`, `workflows/applications.md` |
| Application prep | — | `workflows/applications.md` + `core/application-preparation/ats-playbooks.md` |
| Company research / interview prep | — | `workflows/interview-prep.md` (template) |
| Tracking | `jsa track add/update/list` (atomic writes, auto-backup) | — |
| Follow-ups | `jsa followups` (stale applications + dated next actions) | `workflows/follow-ups.md` |
| Reporting / history | `jsa report`, `history.jsonl` of every run | — |
| Scheduling | `jsa schedule render` (self-contained prompts per task type) | `workflows/scheduled-search.md` |

Nothing in Layer 1 names an industry, title, place, employer or salary. Domain logic, such as "large-employer cap", "desk-heavy penalty", "clearance" or "license required", is expressed as **profile-configured criteria, caps and hard filters**. See `docs/configuration.md`.

### Layer 2: User configuration (`schemas/user-profile.schema.json`)

One YAML file per user, created by the onboarding interview and validated against JSON Schema. It contains:
- **Background:** education, positions, skills, certifications/licenses, and a fact ledger (each accomplishment carries a `source` and a `verified` flag)
- **Objectives:** titles, industries, seniority, arrangements, locations, compensation, companies to target or avoid, travel
- **Evaluation:** hard filters, weighted criteria, caps, thresholds
- **Search:** sources, queries, recency, frequency
- **Application:** resume, cover letter, writing style, standard answers, private topics, follow-up cadence
- **Permissions:** what may be automated; approval-gated actions are locked on by the schema
- **Automation:** schedules, notifications, integrations
- **Gaps and changelog**

Profiles must be `profile_status: approved` before the engine runs searches or the skill generator will install anything.

### Layer 3: Execution (`skills/job-search/SKILL.md.tmpl`, `jsa skill install`)

The generic template is rendered with **paths only** (engine location, profile path, data directory, skill name). It never contains profile contents. At runtime the skill runs `jsa profile show` and reads the live profile, so profile edits take effect immediately without regenerating the skill.

Several users on one machine get separate data directories and separately named skills (`job-search-alex`, `job-search-sam`), all sharing one engine.

### Safety model

See `docs/safety.md`. In short:
- **Autonomous:** search, read, analyze, draft, organize, report.
- **Approval required (locked in the schema):** submitting applications, sending any message, contacting anyone, giving personal data to an external site, accepting offers, making commitments.
- **Never:** inventing experience; creating accounts or entering passwords; solving CAPTCHAs.
- **Verification labels:** listings are marked `verified` (opened by Claude) or `unverified` (from search snippets or third-party aggregators). Profile facts are `verified` or `unverified`, and drafts only use verified facts.
