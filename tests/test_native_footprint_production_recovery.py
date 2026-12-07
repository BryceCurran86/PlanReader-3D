import hashlib
from types import SimpleNamespace
import fitz
import pb_external_footprint_first_trace as trace
import pb_new_exterior_wall_preflight as native


def test_native_recovery_uses_corner_paint_and_preserves_candidate_only(monkeypatch):
    calls = []
    def attempt(*args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(status="CANDIDATE", source_wall_path_ids=(0,1,2,3),
            polygon_pdf_pts=((10,10),(100,10),(100,80),(10,80)))
    monkeypatch.setattr(native, "attempt_source_native_outer_wall_first", attempt)
    with fitz.open() as doc:
        page = doc.new_page(width=300,height=200)
        page.draw_rect(fitz.Rect(10,10,100,80), color=(0,0,0), width=4)
        result = trace._recover_native_footprint(page, "a"*64, 0)
    assert calls[0]["admit_wall_joint_paint"] is True
    assert calls[0]["source_ink_already_scoped"] is True
    assert result.status == "CANDIDATE"
    assert not result.measurement_authorized and not result.commercial_publishable
    assert result.bbox_pdf_pts == (10,10,100,80)


def test_native_recovery_rejects_unclosed_outline(monkeypatch):
    monkeypatch.setattr(native, "attempt_source_native_outer_wall_first", lambda *a, **kw:
        SimpleNamespace(status="ABSTAINED"))
    with fitz.open() as doc:
        page = doc.new_page(width=300,height=200)
        page.draw_rect(fitz.Rect(10,10,100,80), color=(0,0,0), width=4)
        assert trace._recover_native_footprint(page, "a"*64, 0) is None
