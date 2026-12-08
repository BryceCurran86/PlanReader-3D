from pathlib import Path
import fitz
import pb_source_fixture_wall_scope as scope

def test_fixture_discovery_shared_by_two_masks(monkeypatch):
    rows = ({"layer": "", "fill": None, "items": ("fixture",)},)
    calls = []
    def discover(*args, **kwargs):
        calls.append(1)
        return ({"source_path_ids": (0,)},)
    monkeypatch.setattr(scope, "classify_architectural_symbol_holes", discover)
    ids = scope.legend_fixture_path_ids(rows, (), ())
    a = scope.apply_legend_fixture_path_ids(rows, rows, ids)
    b = scope.apply_legend_fixture_path_ids(rows, rows, ids)
    assert a == b and a[1] == (0,) and not a[0][0]["items"]
    assert len(calls) == 1
    assert scope.apply_legend_fixture_path_ids(rows, (), ids) == ((), ())

def test_snapshot_does_not_reread_file(tmp_path, monkeypatch):
    from pb_new_source_trace_preview import source_native_trace_preview
    path = tmp_path / "original.pdf"
    with fitz.open() as doc:
        doc.new_page(width=300, height=200)
        data = doc.tobytes()
    expected = source_native_trace_preview(path, 0, source_bytes=data)
    def forbidden(*args, **kwargs):
        raise AssertionError("duplicate PDF read")
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    actual = source_native_trace_preview(path, 0, source_bytes=data)
    assert actual == expected
