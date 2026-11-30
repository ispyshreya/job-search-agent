"""Duplicates: ATS posting or requisition id first, canonical URL next; fuzzy matches are only flagged."""
from jobsearch_agent.tracker import Tracker


def job(**kw):
    return {"title": "Help Desk Technician", "company": "Acme", "location": "Davie, FL", **kw}


def gh(n, **kw):
    return job(posting_id=f"greenhouse:acme:{n}", url=f"https://boards.greenhouse.io/acme/jobs/{n}", **kw)


def tracker(tmp_path):
    return Tracker(tmp_path / "tracker.csv")


def test_distinct_requisitions_are_not_merged(tmp_path):
    t = tracker(tmp_path)
    first, a = t.add(gh(1, requisition_id="R1"))
    second, b = t.add(gh(2, requisition_id="R2"))
    assert a and b and first["id"] != second["id"]
    assert second["possible_duplicate_of"] == first["id"]


def test_same_posting_id_is_a_duplicate_even_if_url_and_title_changed(tmp_path):
    t = tracker(tmp_path)
    t.add(gh(1))
    again = dict(gh(1), url="https://careers.acme.example/help-desk", title="Help Desk Tech II")
    assert t.add(again)[1] is False


def test_same_requisition_from_another_source_is_a_duplicate(tmp_path):
    t = tracker(tmp_path)
    t.add(job(requisition_id="R1", url="https://a.example/1"))
    assert t.add(job(requisition_id="R1", url="https://b.example/2"))[1] is False


def test_shared_requisition_in_another_location_is_only_flagged(tmp_path):
    t = tracker(tmp_path)
    t.add(gh(1, requisition_id="R1"))
    row, created = t.add(gh(2, requisition_id="R1", location="Miami, FL"))
    assert created and row["location"] == "Miami, FL"


def test_a_requisition_number_reused_for_a_different_title_is_not_merged(tmp_path):
    t = tracker(tmp_path)
    t.add(job(requisition_id="NA", url="https://a.example/1"))
    assert t.add(job(requisition_id="NA", title="NOC Technician", url="https://a.example/2"))[1] is True


def test_canonical_url_is_a_duplicate(tmp_path):
    t = tracker(tmp_path)
    t.add(job(url="https://www.acme.example/jobs/7?utm_source=x"))
    assert t.add(job(url="https://acme.example/jobs/7", title="Different"))[1] is False


def test_matching_company_title_location_with_different_urls_is_flagged(tmp_path):
    t = tracker(tmp_path)
    first, _ = t.add(job(url="https://a.example/1"))
    row, created = t.add(job(url="https://b.example/2", company="Acme, Inc."))
    assert created and row["possible_duplicate_of"] == first["id"] and row["id"] != first["id"]


def test_identical_entry_with_no_identifiers_is_refused(tmp_path):
    t = tracker(tmp_path)
    t.add(job())
    assert t.add(job())[1] is False


def test_unrelated_jobs_are_not_flagged(tmp_path):
    t = tracker(tmp_path)
    t.add(gh(1))
    row, created = t.add(gh(2, title="NOC Technician"))
    assert created and row["possible_duplicate_of"] == ""


def test_ids_survive_a_save_and_old_files_still_load(tmp_path):
    path = tmp_path / "tracker.csv"
    path.write_text("id,company,role,location,url,status\nabc,Acme,Help Desk Technician,\"Davie, FL\","
                    "https://boards.greenhouse.io/acme/jobs/1,new\n", encoding="utf-8")
    t = Tracker(path)
    assert t.add(gh(1))[1] is False
    t.add(gh(2, requisition_id="R2"))
    t.save()
    again = Tracker(path)
    assert [r["posting_id"] for r in again.rows] == ["", "greenhouse:acme:2"]
    assert again.add(gh(2, requisition_id="R2"))[1] is False
