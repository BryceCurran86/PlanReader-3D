from __future__ import annotations

from dataclasses import dataclass

from tools.benchmark_source_plan_pipeline import canonical_payload, output_fingerprint


@dataclass(frozen=True)
class _Wall:
    id: str
    start: tuple[float, float]
    end: tuple[float, float]


def _plan(end_x: float, wall_id: str = "w1") -> dict:
    return {"walls": (_Wall(wall_id, (0.0, 0.0), (end_x, 0.0)),), "summary": {"wall_count": 1}}


def test_geometry_change_with_identical_counts_changes_fingerprint() -> None:
    base, base_parts = output_fingerprint({"extracted_geometry": _plan(4.2)})
    moved, moved_parts = output_fingerprint({"extracted_geometry": _plan(4.21)})
    assert base != moved
    assert base_parts["extracted_geometry"] != moved_parts["extracted_geometry"]


def test_identity_change_changes_fingerprint() -> None:
    assert output_fingerprint({"g": _plan(4.2)})[0] != output_fingerprint({"g": _plan(4.2, "w2")})[0]


def test_fingerprint_is_stable_and_order_insensitive_for_mappings() -> None:
    a = output_fingerprint({"g": {"b": 1.0, "a": [1, 2]}, "s": None})
    b = output_fingerprint({"s": None, "g": {"a": [1, 2], "b": 1.0}})
    assert a == b


def test_canonical_payload_normalises_floats() -> None:
    assert canonical_payload(-0.0) == 0.0
    assert canonical_payload(1.00000004) == 1.0
    assert canonical_payload(float("nan")) == "nan"
    assert canonical_payload({"x": (1.5,)}) == {"x": [1.5]}


def test_timed_runs_are_untraced_and_memory_is_one_extra_run(tmp_path, monkeypatch) -> None:
    import tracemalloc
    from types import SimpleNamespace

    import tools.benchmark_source_plan_pipeline as bench

    tracing: list[bool] = []
    inv = {"page_index": 0, "wall_count": 1}
    extracted = SimpleNamespace(
        vertical_evidence=SimpleNamespace(wall_height_m=None, wall_height_authority="unknown_height"),
        inventory_summary=lambda: dict(inv),
        walls=(_Wall("w1", (0.0, 0.0), (1.0, 0.0)),),
    )

    def _extract(*_a, **_k):
        tracing.append(tracemalloc.is_tracing())
        return extracted

    monkeypatch.setattr(bench, "classify_pdf_sheets", lambda *_a, **_k: [])
    monkeypatch.setattr(bench, "discover_all_floor_plan_pages", lambda *_a, **_k: [])
    monkeypatch.setattr(bench, "extract_documented_vertical_evidence", lambda *_a, **_k: None)
    monkeypatch.setattr(bench, "extract_source_plan_geometry", _extract)
    monkeypatch.setattr(bench, "export_source_plan_review_scene", lambda *_a, **_k: {"objects": []})
    pdf = tmp_path / "plan.pdf"
    pdf.write_bytes(b"%PDF-1.4 stub")

    result = bench.benchmark_pdf(pdf, repeats=2, nominal_height_m=None)
    assert tracing == [False, False, True]
    assert result["repeats"] == 2 and len(result["stage_runs"]) == 2
    assert result["peak_memory_kb_max"] is not None
    assert result["deterministic_output_parity"] is True

    tracing.clear()
    assert bench.benchmark_pdf(pdf, repeats=1, nominal_height_m=None, measure_memory=False)["peak_memory_kb_max"] is None
    assert tracing == [False]
