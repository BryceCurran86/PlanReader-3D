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
