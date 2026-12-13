from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import fitz
import hashlib
import pb_planreader_3d_app as app
import pb_mapper_hard_guard_v1228 as guard
import pb_page_registration_v1225 as registration
import pb_viewport_segmentation as viewport

def test_lazy_image_renders_only_requested_page_and_preserves_registration(tmp_path, monkeypatch):
    pdf = tmp_path / "source.pdf"
    with fitz.open() as doc:
        for _ in range(3):
            doc.new_page()
        doc.save(pdf)
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    row = dict(id=7, document_id=2, workspace_id=1, page_no=3, image_path="", page_label="approved", selected=1)
    monkeypatch.setattr(app, "lquery", lambda *a: [dict(path=str(pdf),sha256=digest,workspace_id=1)])
    monkeypatch.setattr(app, "workspace_path", lambda *a: tmp_path)
    db_write=Mock()
    monkeypatch.setattr(app, "lexecute", db_write)
    def render(path, page, zoom, target):
        assert path==str(pdf) and page==3
        Path(target).write_bytes(b"rendered")
        return True, 120, 160, ""
    mocked=Mock(side_effect=render)
    monkeypatch.setattr(app, "_render_pdf_page_safely", mocked)
    result=app.ensure_mapper_page_image(row)
    assert result["page_label"]=="approved" and result["selected"]==1
    assert result["width_px"]==120 and result["height_px"]==160
    assert "page_label" not in db_write.call_args.args[0]
    assert "selected" not in db_write.call_args.args[0]
    assert app.ensure_mapper_page_image(result)==result
    assert mocked.call_count==1
    pdf.write_bytes(b"changed")
    assert app.ensure_mapper_page_image(row)==row
    assert mocked.call_count==1

def test_native_mapper_guard_does_not_eagerly_process_workspace():
    fake=SimpleNamespace(plan_mapper_page=Mock(return_value="native"), ensure_mapper_page_image=Mock(), lquery=Mock(side_effect=AssertionError("eager preflight")))
    guard.apply(fake)
    assert fake.plan_mapper_page({"id":1})=="native"
    fake.lquery.assert_not_called()

def test_viewport_scoped_large_inventory_reuse_and_release(monkeypatch):
    with fitz.open() as doc:
        page=doc.new_page()
        reader=Mock(return_value=tuple({"items":()} for _ in range(20001)))
        monkeypatch.setattr(viewport,"shared_native_drawings",reader)
        def read(p,**kwargs):
            assert viewport._page_drawings(p) is viewport._page_drawings(p)
            return []
        monkeypatch.setattr(viewport,"_segment_page_viewports_uncached",read)
        assert viewport.segment_page_viewports(page,page_number=1)==[]
        assert reader.call_count==1
        viewport._page_drawings(page)
        assert reader.call_count==2
        assert viewport._ACTIVE_DRAWING_READ.get() is None
