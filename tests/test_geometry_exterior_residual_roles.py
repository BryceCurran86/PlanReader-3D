from copy import deepcopy
from types import SimpleNamespace
import fitz
import pb_shared_native_vector_inventory as inventory
from pb_geometry_exterior_residual_roles import review_exterior_band_roles


def fixture(monkeypatch):
    rows=[dict(items=[("l",fitz.Point(100,y),fitz.Point(300,y))],
               color=(0,0,0),fill=None,width=.24,layer="") for y in range(100,150,10)]
    words=[(x,101,x+8,108,t,0,0,i) for i,(x,t) in enumerate(
        zip((105,130,160,190,260),("REV","DATE","DRN","DESCRIPTION","APPR")))]
    words += [(128,y+1,140,y+8,"1.2.2026",i+1,0,0) for i,y in enumerate((110,120))]
    page=SimpleNamespace(rotation_matrix=fitz.Matrix(1,1),get_text=lambda _:words)
    monkeypatch.setattr(inventory,"shared_native_drawings",lambda _:rows)
    report=dict(review_only_polygon_pdf_pts=[(0,0),(80,0),(80,80),(0,80)],
                outside_band_reviews=[dict(band_index=i,native_path_ids=[i,i+1],
                    bounds_pdf_pts=[100,y,300,y+10],disposition="unresolved_veto")
                    for i,y in enumerate(range(100,140,10))])
    return page,rows,words,report


def test_revision_grid_retained_but_role_reclassified(monkeypatch):
    page,rows,words,report=fixture(monkeypatch)
    before=deepcopy(report)
    result=review_exterior_band_roles(page,report)
    assert result["source_proven_annotation_count"]==4
    assert result["remaining_structural_review_count"]==0
    assert not result["native_geometry_changed"] and not result["acceptance_gate_changed"]
    assert report==before
    assert all(r["native_path_ids"]==report["outside_band_reviews"][i]["native_path_ids"]
               for i,r in enumerate(result["records"]))


def test_missing_header_or_dates_or_real_wall_preserves_entire_grid(monkeypatch):
    page,rows,words,report=fixture(monkeypatch)
    for mutation in ("header","dates","wall","layer","contact"):
        p,r,w,receipt=fixture(monkeypatch)
        if mutation=="header": w.pop(0)
        elif mutation=="dates": del w[5:]
        elif mutation=="wall": r[2]["fill"]=(0,0,0)
        elif mutation=="layer": r[2]["layer"]="Enclosure_WallExternal"
        else: receipt["review_only_polygon_pdf_pts"]=[(0,0),(200,0),(200,115),(0,115)]
        result=review_exterior_band_roles(p,receipt)
        assert result["source_proven_annotation_count"]==0,mutation
        assert result["remaining_structural_review_count"]==4


def test_screen_panel_rail_owners_keep_kerb_and_column_paths():
    from shapely.geometry import box
    from pb_geometry_exterior_residual_roles import review_screen_panel_rails
    def line(a,b,**kw):
        return dict({"items":[("l",fitz.Point(*a),fitz.Point(*b))],
                     "color":(0,0,0),"fill":None,"layer":""},**kw)
    rows=[line((x,20),(x,80)) for x in (100,100,101,102,103,103)]
    rows.extend([line((106,0),(106,120)),line((100,18),(103,18))])
    words=[(92,45,98,55,"SES",1,0,0)]
    bands=[dict(band_index=0,native_path_ids=list(range(8)))]
    def run(outer=box(0,0,80,100),tags=words,codes={"SES"}):
        return review_screen_panel_rails(rows,tags,bands,outer,codes,set())
    result=run()
    assert len(result)==1 and result[0]["native_path_ids"]==list(range(6))
    assert not result[0]["geometry_removed"]
    assert not run(tags=[]) and not run(codes=set())
    assert not run(outer=box(0,0,102,100))
    rows[0]["layer"]="Enclosure_WallExternal"
    assert not run()


def _dimension_crossing_page(*, unsplit, missing=None, split_axis=False, scale=1, shift=(0, 0)):
    doc = fitz.open()
    page = doc.new_page(width=700, height=700)
    point = lambda x, y: (x * scale + shift[0], y * scale + shift[1])
    if split_axis:
        page.draw_line(point(60, 100), point(160, 100), width=0.3 * scale)
        page.draw_line(point(160, 100), point(260, 100), width=0.3 * scale)
    else:
        page.draw_line(point(60, 100), point(260, 100), width=0.3 * scale)
    for x in (60, 260):
        if missing != "witness":
            if unsplit:
                page.draw_line(point(x, 80), point(x, 104), width=0.3 * scale)
            else:
                page.draw_line(point(x, 80), point(x, 100), width=0.3 * scale)
        if missing != "tick":
            if unsplit:
                page.draw_line(point(x-3, 103), point(x+3, 97), width=0.7 * scale)
            else:
                page.draw_line(point(x-3, 103), point(x, 100), width=0.7 * scale)
                page.draw_line(point(x, 100), point(x+3, 97), width=0.7 * scale)
    if missing != "text":
        page.insert_text(point(140, 99), "5,000", fontsize=8 * scale)
    report = {"source_sha256": "a" * 64, "page_index": 0,
              "review_only_polygon_pdf_pts": [point(60, 100), point(260, 100), point(260, 250), point(60, 250), point(60, 100)]}
    return doc, page, report


def test_dimension_line_crossing_diagnostic_ring_is_only_review_evidence():
    from pb_geometry_exterior_residual_roles import review_ring_dimension_conflicts

    for unsplit in (False, True):
        doc, page, report = _dimension_crossing_page(unsplit=unsplit)
        before = deepcopy(report)
        result = review_ring_dimension_conflicts(page, report)
        assert result["status"] == "REVIEW_CANDIDATE"
        assert any(0 in c["native_axis_path_indices"] for c in result["candidates"])
        assert any([0, 0] in c["native_axis_segments"] for c in result["candidates"])
        assert result["source_sha256"] == report["source_sha256"] and result["page_index"] == 0
        assert all(not c["physical_wall_authenticated"] for c in result["candidates"])
        assert not result["native_geometry_changed"] and not result["acceptance_gate_changed"]
        assert report == before
        doc.close()


def test_dimension_conflict_requires_printed_word_ticks_and_witnesses():
    from pb_geometry_exterior_residual_roles import review_ring_dimension_conflicts

    for missing in ("text", "tick", "witness"):
        doc, page, report = _dimension_crossing_page(unsplit=True, missing=missing)
        result = review_ring_dimension_conflicts(page, report)
        assert result["status"] == "UNRESOLVED"
        assert result["candidates"] == [], missing
        doc.close()


def test_dimension_review_rejects_missing_or_mismatched_page_identity():
    from pb_geometry_exterior_residual_roles import review_ring_dimension_conflicts

    doc, page, report = _dimension_crossing_page(unsplit=True)
    for update in ({"page_index": True}, {"page_index": 1}, {"source_sha256": "bad"}):
        receipt = review_ring_dimension_conflicts(page, {**report, **update})
        assert receipt["status"] == "ABSTAINED" and not receipt["candidates"]
    doc.close()


def test_dimension_review_handles_split_axis_and_rotation_without_mutation():
    from pb_geometry_exterior_residual_roles import review_ring_dimension_conflicts

    doc, page, report = _dimension_crossing_page(unsplit=True, split_axis=True)
    page.set_rotation(90)
    first = review_ring_dimension_conflicts(page, report)
    second = review_ring_dimension_conflicts(page, report)
    assert first == second and first["status"] == "REVIEW_CANDIDATE"
    assert any({0, 1} <= set(c["native_axis_path_indices"]) for c in first["candidates"])
    doc.close()


def test_dimension_review_survives_translation_and_scale():
    from pb_geometry_exterior_residual_roles import review_ring_dimension_conflicts

    for scale, shift in ((0.5, (20, 40)), (1, (100, 25)), (2, (5, 15))):
        doc, page, report = _dimension_crossing_page(unsplit=True, scale=scale, shift=shift)
        result = review_ring_dimension_conflicts(page, report)
        assert result["status"] == "REVIEW_CANDIDATE"
        assert any(0 in c["native_axis_path_indices"] for c in result["candidates"])
        doc.close()


def test_dimension_review_abstains_when_native_primitive_cap_is_exceeded(monkeypatch):
    from pb_geometry_exterior_residual_roles import review_ring_dimension_conflicts

    doc, page, report = _dimension_crossing_page(unsplit=True)
    monkeypatch.setattr(inventory, "shared_native_drawings",
                        lambda _: [{"items": [("c",)] * 20_001}])
    result = review_ring_dimension_conflicts(page, report)
    assert result["status"] == "ABSTAINED"
    assert result["reason"] == "native_primitive_scope_too_large" and not result["candidates"]
    doc.close()


def test_dimension_review_abstains_when_line_text_search_is_too_large(monkeypatch):
    from pb_geometry_exterior_residual_roles import review_ring_dimension_conflicts

    doc, page, report = _dimension_crossing_page(unsplit=True)
    original_words = page.get_text("words")
    original_dict = page.get_text("dict", flags=fitz.TEXTFLAGS_WORDS)
    proxy = SimpleNamespace(
        number=page.number,
        get_text=lambda mode, **kwargs: original_words * 1000 if mode == "words" else original_dict,
    )
    drawings = page.get_drawings()
    monkeypatch.setattr(inventory, "shared_native_drawings", lambda _: drawings * 1001)
    result = review_ring_dimension_conflicts(proxy, report)
    assert result["status"] == "ABSTAINED"
    assert result["reason"] == "dimension_search_scope_too_large" and not result["candidates"]
    doc.close()


def test_exterior_checkpoint_exposes_dimension_conflict_without_promoting_ring():
    from pb_geometry_exterior_checkpoint import exterior_checkpoint
    from pb_new_exterior_wall_preflight import SourceNativeOuterWallAttempt

    doc, page, report = _dimension_crossing_page(unsplit=True)
    attempt = SourceNativeOuterWallAttempt(
        "ABSTAINED", "source_exterior_other_wall_ink_outside_candidate",
        diagnostic_unsealed_ring_pdf_pts=tuple(report["review_only_polygon_pdf_pts"]),
    )
    receipt = exterior_checkpoint(page, attempt, page_index=0, source_sha256="a" * 64)
    assert receipt["ring_dimension_review"]["status"] == "REVIEW_CANDIDATE"
    assert receipt["status"] == "ABSTAINED"
    assert not receipt["physical_exterior_authenticated"] and not receipt["quantity_authorized"]
    doc.close()
