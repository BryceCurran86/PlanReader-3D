import ast
from pathlib import Path


def test_live_preview_callers_enable_source_owned_doorway_closures():
    root = Path(__file__).resolve().parents[1]
    for name, expected in (("pb_planreader_3d_app.py", 2), ("pb_guided_review_recalculation.py", 1)):
        tree = ast.parse((root / name).read_text(encoding="utf-8"))
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and (getattr(n.func, "id", None) == "source_native_trace_preview"
                      or getattr(n.func, "attr", None) == "source_native_trace_preview")]
        assert len(calls) == expected
        for call in calls:
            assert any(k.arg == "source_owned_doorway_chord_closures"
                       and isinstance(k.value, ast.Constant) and k.value.value is True
                       for k in call.keywords)
