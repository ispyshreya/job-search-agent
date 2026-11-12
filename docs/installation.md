# Installation

## 1. Get the code
```bash
git clone https://github.com/<you>/job-search-agent.git
cd job-search-agent
```
Keep the folder somewhere permanent. Generated skills point at it.

## 2. Install the Python dependencies
Python 3.10 or newer is required.
```bash
python -m pip install -e .            # installs the `jsa` command too
# or, without installing the package:
python -m pip install -r requirements.txt
# optional, for PDF resume extraction:
python -m pip install pypdf
```
To check it worked: `python jsa.py --version` and `python jsa.py status`.

> Use an **editable** install (`-e`) or run `python jsa.py` from the clone. The engine reads `schemas/`, `skills/`, `workflows/` and `onboarding/` from the repository folder, and a plain `pip install .` copies only the Python package. If you do a plain install anyway, set `JSA_ENGINE_ROOT` to the clone. Otherwise the CLI stops with a clear message.

## 3. Install the onboarding skill
```bash
python jsa.py skill install-onboarding
```
This copies `onboarding/` to `~/.claude/skills/job-search-setup/`, with this repository's path filled in.

- **Different skills folder:** set `JSA_SKILLS_DIR`.
- **Project-scoped install:** set `JSA_SKILLS_DIR=<project>/.claude/skills`.

## 4. Run the interview
- **In Claude Code** (terminal, desktop app Code tab, or IDE extension), type `/job-search-setup`, or say "set up my job search".
- **Have these handy:** your resume (.docx/.pdf/.txt), optionally a LinkedIn profile PDF, and a sense of your target roles, places and pay.
- **What happens:** the interview builds `~/.job-search-agent/users/<id>/profile.yaml`, shows you a summary, and asks for your approval. On approval it installs your personal skill, `/job-search`.

## 5. Use it
`/job-search <anything about your search>`. See the README for examples.

## Where data lives
| What | Where | Override |
|---|---|---|
| Profiles, trackers, reports, drafts | `~/.job-search-agent/users/<id>/` | `JSA_HOME` |
| Installed skills | `~/.claude/skills/<name>/` | `JSA_SKILLS_DIR` |
| Engine | wherever you cloned this repo | — |

## Several people on one computer
Run `/job-search-setup` again and choose "set up someone else". Each person gets:
- their own data folder
- their own skill: `job-search-<id>` once more than one user exists

## Upgrading
```bash
git pull
python -m pip install -e .
python jsa.py --user <id> skill install --force   # regenerate the personal skill
```
Profiles are kept. If a release changes `schema_version`, follow the migration note in CHANGELOG.md.

## Uninstalling
```bash
python jsa.py skill uninstall --name job-search
python jsa.py skill uninstall --name job-search-setup
```
Then delete `~/.job-search-agent/` if you also want to remove your data.
