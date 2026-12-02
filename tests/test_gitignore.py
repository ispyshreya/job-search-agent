"""Private files must never be committed: resumes, profiles, credentials, databases, applications, email, labels."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(),
                                reason="needs a git checkout")


def _git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


@pytest.mark.parametrize("path", [
    "resume.pdf", "documents/My_Resume.docx", "profile.yaml", "me.profile.yaml", "users/me/profile.yaml",
    ".env", ".env.production", "token.json", "credentials.json", "client_secret_123.json", "key.pem",
    "jobs.db", "data/pipeline.sqlite3", "pipeline.db-wal", "tracker.csv", "history.jsonl", "companies.json", "cache/postings.json",
    "materials/acme/cover-letter.md", "reports/2026-01-01-daily.md", "backups/tracker-1.csv",
    "alerts/job.eml", "mail.mbox", "emails/1.txt", "review-queue/alert.json",
    "tests/eval/data/postings.json", "tests/eval/labels.yaml",
])
def test_private_files_are_ignored(path):
    assert _git("check-ignore", "--no-index", "-q", path).returncode == 0, f"{path} would be committed"


@pytest.mark.parametrize("path", [
    ".env.example", "configuration/example-profile.yaml", "tests/fixtures/jobs.json",
    "tests/eval/harness.py", "src/jobsearch_agent/report.py", "workflows/applications.md",
])
def test_project_files_are_not_ignored(path):
    assert _git("check-ignore", "--no-index", "-q", path).returncode == 1, f"{path} is wrongly ignored"


def test_no_tracked_file_matches_an_ignore_rule():
    assert _git("ls-files", "-ci", "--exclude-standard").stdout.strip() == ""
