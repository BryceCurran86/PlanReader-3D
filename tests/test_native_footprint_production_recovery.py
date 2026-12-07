import hashlib
from types import SimpleNamespace
import fitz
import pb_external_footprint_first_trace as trace
import pb_new_exterior_wall_preflight as native


def test_native_recovery_uses_corner_paint_and_preserves_candidate_only(monkeypatch):
    import pb_wall_topology_diagnostics as viewport
    monkeypatch.setattr(viewport, "list_page_viewports", lambda *a, **k: [{"safe_floor_plan":True,"bounding_box":(0,0,300,200)}])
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


def test_production_prefers_clean_native_trace_before_raster(monkeypatch):
    from dataclasses import replace
    with fitz.open() as doc:
        doc.new_page(width=300, height=200)
        raw = doc.tobytes()
    sha = hashlib.sha256(raw).hexdigest()
    candidate = trace.ExternalFootprintTrace(sha, 0, "CANDIDATE", "native", ((10,10),(100,10),(100,80),(10,80)), (10,10,100,80))
    monkeypatch.setattr(trace, "_recover_native_footprint", lambda *a: candidate)
    def forbidden(*a, **kw):
        raise AssertionError("raw raster must not precede cleaned structural trace")
    monkeypatch.setattr(trace, "_bounded_raster_scale", forbidden)
    assert trace.trace_external_footprint_first(raw, source_sha256=sha, page_indices=(0,)) == (candidate,)
