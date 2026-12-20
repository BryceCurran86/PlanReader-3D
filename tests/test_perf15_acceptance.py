import json
from tools.run_frozen120_owner_benchmark import _performance_acceptance
from tools.gpt3_owner_all_source_role_handoff import PROJECTS


def _inputs(path, *, publication="PUBLISHED", fresh=4):
    path.mkdir()
    (path / "frozen120_score.json").write_text(json.dumps({
        "publication_status": publication, "frozen_denominator": 120,
        "independently_verified_execution_count": 4}), encoding="utf-8")
    (path / "attempt_status.json").write_text(json.dumps({
        "project_concurrency": {"fresh_project_count": fresh},
        "projects": [{"project_id": p, "reported_role_count": n, "first_failed_role": None}
                     for p,n in zip(PROJECTS, (2,1,1,6))]}), encoding="utf-8")


def test_acceptance_is_complete_fresh_and_under_900_seconds(tmp_path):
    for name,elapsed,pub,fresh,rc,expected in [
        ("good",900,"PUBLISHED",4,0,0),
        ("slow",900.001,"PUBLISHED",4,0,2),
        ("partial",20,"UNPUBLISHED",4,2,2),
        ("cached",10,"PUBLISHED",0,0,2)]:
        d=tmp_path/name
        _inputs(d, publication=pub, fresh=fresh)
        assert _performance_acceptance(d, elapsed, rc)==expected
        assert json.loads((d/"performance_acceptance.json").read_text())["passed"] == (expected==0)


def test_memory_admission_is_conservative_and_bounded():
    from pb_source_memory_budget import automatic_source_workers, admissible_project_workers
    gib = 1024**3
    assert automatic_source_workers(3, None, 6) == 0
    assert automatic_source_workers(3, 2*gib, 6) == 0
    assert automatic_source_workers(3, 4*gib, 6) == 1
    assert automatic_source_workers(3, 7*gib, 6) == 2
    assert automatic_source_workers(3, 12*gib, 2) == 1
    assert admissible_project_workers(2, None, 6) == 1
    assert admissible_project_workers(2, 3*gib, 6) == 1
    assert admissible_project_workers(2, 12*gib, 6) == 2
