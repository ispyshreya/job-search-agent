# Job Search Agent

> Private extension of [Rlizeify/job-search-agent](https://github.com/Rlizeify/job-search-agent) (MIT, see
> [LICENSE](LICENSE)). Plan and progress: [SPEC.md](SPEC.md), [PROJECT_STATUS.md](PROJECT_STATUS.md).

A self-configuring job-search agent for Claude. It interviews you like a career strategist, saves what it learns as a structured profile, and installs a personal `/job-search` skill. From then on, it can do all of the following without you repeating your background:
- find and score openings
- evaluate any posting
- tailor resumes and cover letters from your real experience
- prep interviews
- track applications and follow-ups

It works for any career: software engineers, new graduates, nurses moving into administration, construction managers, electricians, executives, and so on. Nothing in the engine assumes an industry, title, place or salary. All of that lives in your profile.

**It prepares; you act.** The agent never submits an application, sends a message, contacts anyone, shares your data, or accepts anything without your explicit approval. It never invents experience. See [docs/safety.md](docs/safety.md).

## How it works
```
/job-search-setup  ──interview──▶  profile.yaml  ──jsa skill install──▶  /job-search
 (onboarding skill)               (your config)                         (your personal skill)
                                                                              │
                                     jsa engine (discover · evaluate · track · report · schedule)
```
- **Layer 1, core engine:** a small Python CLI (`jsa`) plus workflow playbooks. It handles discovery from public ATS boards (Greenhouse, Lever, Ashby, SmartRecruiters), explainable scoring, deduplicated tracking, follow-ups, reports, a check for invented claims in drafts, and scheduled-task prompts.
- **Layer 2, user configuration:** one schema-validated YAML profile per user. It's created by the onboarding interview, editable by hand, and versioned with a changelog and a re-approval step.
- **Layer 3, execution:** a personal skill generated from a generic template. It contains *paths only* and reads your live profile on every run, so on-demand use and scheduled runs share the same engine and data.

Full design: [docs/architecture.md](docs/architecture.md).

## Quick start
```bash
git clone https://github.com/<you>/job-search-agent.git
cd job-search-agent
python -m pip install -e .          # or: pip install -r requirements.txt
python jsa.py skill install-onboarding
```
Then, in Claude Code (CLI, desktop app or IDE), type **`/job-search-setup`**. The interview takes 15–25 minutes; attach your resume to make it faster. At the end you approve your profile and it installs **`/job-search`**.

Afterwards:
```
/job-search find new jobs posted in the last 3 days
/job-search evaluate this posting: https://...
/job-search tailor my resume for the Acme role
/job-search prep me for my interview with Acme on Thursday
/job-search review my pipeline
/job-search I got an interview with Acme, update the tracker
/job-search update my profile: I'm open to Denver now
```
You can also just talk about your job search; the skill triggers on its own.

Details: [docs/installation.md](docs/installation.md) · [docs/configuration.md](docs/configuration.md) · [docs/scheduled-tasks.md](docs/scheduled-tasks.md) · [docs/integrations.md](docs/integrations.md) · [docs/testing.md](docs/testing.md)

## Repository layout
```
jsa.py                    run the engine without installing (skills call this)
src/jobsearch_agent/      core engine: profile, jobs, evaluate, discover, tracker, report,
                          draftcheck, links, extract, skillgen, schedule, cli
schemas/                  user-profile, job and tracker-row JSON Schemas
onboarding/               the onboarding skill: SKILL.md, interview framework, profile mapping
skills/job-search/        generic personal-skill template (SKILL.md.tmpl)
workflows/                playbooks: discovery, evaluation, resume tailoring, applications,
                          interview prep, follow-ups, scheduled runs, profile updates
core/                     capability map and ATS form-filling playbooks
configuration/            annotated example profile and integrations config
examples/                 six hypothetical users across very different careers
tests/                    onboarding, profile validation, industry-agnostic, engine, privacy
docs/                     architecture, installation, configuration, scheduling, integrations,
                          safety, testing
```

## Requirements
- **Python 3.10+**, with PyYAML and jsonschema.
- **Claude Code**, or the Claude desktop app with skills.
- **Optional:**
  - `pypdf`, to extract PDF resumes (Claude can also read PDFs directly)
  - web search and browser tools, for open-web discovery and form prefill
  - an email connector, for inbox status checks
  - a scheduled-tasks-capable Claude app, for unattended runs

## Versioning
[Semantic versioning](https://semver.org).
- **Profile format:** `schema_version` in each profile marks it. A schema change that breaks old profiles bumps the major version and ships a migration note in [CHANGELOG.md](CHANGELOG.md).
- **Generated skills:** each records the engine version that built it. Regenerate with `jsa skill install --force` after upgrading.

## License
MIT. See [LICENSE](LICENSE).
