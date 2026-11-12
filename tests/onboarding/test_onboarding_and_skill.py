"""New-user lifecycle: detect -> init -> extract resume -> fill -> approve -> install skill -> invoke via CLI."""
import json
import zipfile

import pytest

from conftest import EXAMPLES, install_example, run_cli
from jobsearch_agent import paths, profile as P, skillgen

RESUME_PARAS = [
    "Casey Morgan", "casey.morgan@example.com | (555) 010-2299 | linkedin.com/in/casey-morgan-example",
    "Summary", "Operations analyst with 4 years in e-commerce fulfillment.",
    "Experience", "Operations Analyst, ParcelPeak, 2022-present",
    "Reduced pick errors 18% by redesigning slotting", "Education", "BS Supply Chain, Example State University, 2021",
    "Skills", "SQL, Excel, Tableau",
]


def make_docx(path):
    body = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in RESUME_PARAS)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return path


def test_fresh_install_requires_onboarding(home, capsys):
    run_cli("status")
    out = json.loads(capsys.readouterr().out)
    assert out["onboarding_required"] is True and out["users"] == []


def test_resume_extraction_feeds_onboarding(home, tmp_path, capsys):
    resume = make_docx(tmp_path / "resume.docx")
    run_cli("extract", str(resume), "--sections")
    out = json.loads(capsys.readouterr().out)
    assert out["contact"]["email"] == "casey.morgan@example.com"
    assert "linkedin.com/in/casey-morgan-example" in out["contact"]["linkedin"]
    assert "ParcelPeak" in out["sections"]["experience"]
    assert "Example State University" in out["sections"]["education"]


def test_full_lifecycle(home, capsys):
    # 1. init creates a draft with a blocking gap
    run_cli("--user", "casey", "init", "--name", "Casey Morgan")
    capsys.readouterr()
    run_cli("status")
    st = json.loads(capsys.readouterr().out)
    assert st["onboarding_required"] is False
    assert st["users"][0]["profile_status"] == "draft" and st["users"][0]["blocking_gaps"]

    # 2. skill install refuses a draft
    with pytest.raises(SystemExit, match="isn't approved"):
        skillgen.install("casey")

    # 3. onboarding fills the profile (simulated with an example's content), user approves
    filled = P.load(EXAMPLES / "software-engineer-remote.yaml")
    filled["user"].update(id="casey", name="Casey Morgan")
    filled["profile_status"], filled["approved_at"], filled["gaps"] = "draft", None, []
    P.save(filled, paths.profile_path("casey"))
    run_cli("--user", "casey", "profile", "approve")
    assert P.load(paths.profile_path("casey"))["profile_status"] == "approved"

    # 4. the personalized skill is generated and installed
    dest = skillgen.install("casey")
    skill_md = (dest / "SKILL.md").read_text(encoding="utf-8")
    assert dest.name == "job-search"
    assert skill_md.startswith("---\nname: job-search\n")
    assert "{{" not in skill_md
    assert str(paths.profile_path("casey")).replace("\\", "/") in skill_md
    # paths only: no profile content baked into the skill
    for fact in filled["background"]["facts"]:
        assert fact["text"] not in skill_md
    assert "170000" not in skill_md
    for ref in ["discovery.md", "evaluation.md", "safety.md", "ats-playbooks.md", "resume-tailoring.md"]:
        assert (dest / "references" / ref).exists()
    manifest = json.loads((dest / skillgen.MANIFEST).read_text())
    assert manifest["user_id"] == "casey"

    # 5. the skill's command line (as written in SKILL.md) works and reads THIS user's profile
    run_cli("--user", "casey", "profile", "summary")
    assert "Casey Morgan" in capsys.readouterr().out


def test_second_user_gets_separate_skill_and_data(home):
    a = install_example("software-engineer-remote")
    b = install_example("healthcare-admin")
    da, db = skillgen.install(a), skillgen.install(b)
    assert da.name != db.name and {da.name, db.name} == {"job-search-alex", "job-search-priya"}
    text_b = (db / "SKILL.md").read_text()
    assert "--user priya" in text_b and "--user alex" not in text_b
    assert paths.user_dir(a) != paths.user_dir(b)


def test_install_refuses_to_clobber_foreign_skill(home):
    uid = install_example("construction-pm")
    foreign = paths.claude_skills_dir() / "job-search"
    foreign.mkdir(parents=True)
    (foreign / "SKILL.md").write_text("someone else's skill")
    with pytest.raises(SystemExit, match="already exists"):
        skillgen.install(uid)
    assert (foreign / "SKILL.md").read_text() == "someone else's skill"


def test_uninstall_only_removes_own_skills(home):
    uid = install_example("construction-pm")
    dest = skillgen.install(uid)
    skillgen.uninstall(dest.name)
    assert not dest.exists()
    other = paths.claude_skills_dir() / "unrelated"
    other.mkdir(parents=True)
    with pytest.raises(SystemExit):
        skillgen.uninstall("unrelated")
    assert other.exists()


def test_onboarding_skill_installs_with_engine_paths(home):
    dest = skillgen.install_onboarding()
    text = (dest / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: job-search-setup\n")
    assert "{{ENGINE_ROOT}}" not in text and str(paths.ENGINE_ROOT).replace("\\", "/") in text
    assert (dest / "interview-framework.md").exists() and (dest / "profile-generation.md").exists()


def test_profile_edit_needs_reapproval_before_scheduled_runs(home):
    from jobsearch_agent import schedule
    uid = install_example("new-grad-marketing")
    assert "daily-search" in schedule.render("daily-search", uid)
    P.mark_changed(paths.profile_path(uid), "new city")
    with pytest.raises(SystemExit, match="approved"):
        schedule.render("daily-search", uid)
