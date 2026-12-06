from concurrent.futures import ThreadPoolExecutor
from threading import Event

from tools import gpt3_owner_all_source_role_handoff as handoff
from tools import run_frozen120_owner_benchmark as runner


def test_fast_project_is_checkpointed_before_slow_partner(tmp_path, monkeypatch):
    source, maps, out = (tmp_path / name for name in ("sources", "maps", "out"))
    source.mkdir()
    maps.mkdir()
    sizes = dict(zip(handoff.PROJECTS, (2, 1, 1, 6), strict=True))
    monkeypatch.setattr(handoff, "original_roster", lambda project, root: [None] * sizes[project])
    for name in handoff.PROJECTS:
        (maps / f"{name}.identity_map.json").write_text("{}")
    first, second = handoff.PROJECTS[:2]
    published = Event()
    original = runner._write_checkpoint

    def checkpoint(root, project, context, outcome):
        original(root, project, context, outcome)
        if project == second:
            published.set()

    def produce(project, source_dir, role_dir, timeout_min, **kwargs):
        if project == first:
            assert published.wait(8), "fast worker's completed receipt was not saved"
        role_dir.mkdir(parents=True)
        (role_dir / "ALL_SOURCE_ROLES.sealed.json").write_text("{}")
        (role_dir / "ALL_SOURCE_ROLES.customer_rows.json").write_text("[]")
        return {"project_id": project, "status": "ALL_ROLES_SEALED_CUSTOMER_VERIFIED_V2_PENDING"}, {
            "native_source_input_coverage_verified": True,
            "source_role_coverage_verified": True,
            "customer_bijection_verified": True,
        }

    monkeypatch.setattr(runner, "_write_checkpoint", checkpoint)
    monkeypatch.setattr(runner, "_produce_project", produce)
    monkeypatch.setattr(runner, "ProcessPoolExecutor",
                        lambda **kwargs: ThreadPoolExecutor(max_workers=2))
    monkeypatch.setattr(runner, "_score_run", lambda *args: 0)
    assert runner.run_benchmark(source_dir=source, identity_map_dir=maps, output_dir=out,
                                timeout_min=20, project_workers=2, app_identity="pinned") == 0
    assert len(list((out / "checkpoints").glob("*.json"))) == 4
