# Core engine map

The core engine has two halves:
- **Python code** (`src/jobsearch_agent/`, run via `jsa`) does the deterministic work.
- **Markdown playbooks** (`workflows/`) guide Claude through the judgement work.

This page maps each capability to both.

| Capability | Code | Playbook |
|---|---|---|
| Job discovery (ATS boards) | `discover.py` | `workflows/discovery.md` |
| Job-board search links | `links.py` | `workflows/discovery.md` §3 |
| Opportunity aggregation + duplicate detection | `tracker.py` (`find_duplicate`, `job_key`, `norm_url`) | — |
| Job description extraction / normalization | `jobs.py`, `extract.py` | `workflows/evaluation.md` |
| Qualification analysis / scoring | `evaluate.py` | `workflows/evaluation.md` |
| Resume evaluation & tailoring | `extract.py`, `draftcheck.py` | `workflows/resume-tailoring.md` |
| Cover letters | `draftcheck.py` | `workflows/resume-tailoring.md` |
| Application preparation | — | `workflows/applications.md`, `core/application-preparation/ats-playbooks.md` |
| Company research & interview prep | — | `workflows/interview-prep.md` |
| Follow-up recommendations | `report.py` (`followups`) | `workflows/follow-ups.md` |
| Application tracking | `tracker.py` | `workflows/follow-ups.md` (status vocabulary) |
| Search history | `tracker.py` (`log_history`) | — |
| Reporting | `report.py` (`pipeline_report`) | `workflows/follow-ups.md` |
| Scheduling | `schedule.py` | `workflows/scheduled-search.md` |
| Profile lifecycle | `profile.py` | `onboarding/`, `workflows/profile-updates.md` |
| Personalized skill generation | `skillgen.py` | `skills/job-search/SKILL.md.tmpl` |

No file in this table names an industry, employer, place, title or salary. All of that comes from the user's profile.
