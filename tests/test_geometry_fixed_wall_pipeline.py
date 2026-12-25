from types import SimpleNamespace
from hashlib import sha256
import json
import fitz
import pytest
from shapely.geometry import box
import pb_geometry_fixed_wall_pipeline as fixed


def wall(bounds, i=0):
    return dict(fixed.shape(box(*bounds)),native_path_index=i)


def test_open_frame_requires_callout_two_wall_ends_and_unoccupied_gap():
    rows=[dict(layer="Enclosure_WallInternal",fill=(0,0,0),rect=(0,10,10,12)),
          dict(layer="Enclosure_WallInternal",fill=(0,0,0),rect=(100,10,110,12))]
    words=[(35,2,49,9,"2,100",0,0,0),(49,2,53,9,"x",0,0,1),(53,2,75,9,"900",0,0,2)]
    outer=box(-1,0,111,20)
    frame=fixed.open_frames(rows,words,{0,1},outer,10,[])
    assert len(frame)==1
    assert frame[0]["bounds_pdf_pts"]==(10,10,100,12)
    assert not fixed.open_frames(rows,[],{0,1},outer,10,[])
    assert not fixed.open_frames(rows,words,{0},outer,10,[])
    assert not fixed.open_frames(rows,words,{0,1},outer,10,[box(10,10,100,12)])
    assert not fixed.open_frames(rows,words,{0,1},outer,11,[])


def test_fixed_walls_keep_unlabelled_enclosures_and_inventory_unchanged():
    baseline=dict(approved_exterior=fixed.shape(box(0,0,100,100)),
        walls=[wall((0,0,100,2)),wall((0,98,100,100)),wall((0,2,2,98)),
               wall((98,2,100,98)),wall((49,2,51,98))],fills=[],
        room_labels=[dict(label="BED",bbox_pdf_pts=(15,15,20,20))],
        dimension_reference_stage=dict(scale=dict(mm_per_pt=10)))
    old=json.dumps(baseline,sort_keys=True)
    result=fixed.form_fixed_rooms(baseline,[],[],[])
    assert json.dumps(baseline,sort_keys=True)==old
    assert len(result["regions"])==2
    assert {r["role"] for r in result["regions"]}=={"named_region","unclassified_enclosed_region"}
    assert not result["unbound_labels"]
    assert not result["quantity_authorized"]


def test_interior_reuses_only_source_owned_classification_and_still_checks_receipt(tmp_path, monkeypatch):
    import pb_geometry_approved_interior as interior
    import pb_source_floor_plan_page_scope as scope

    path = tmp_path / "source.pdf"
    with fitz.open() as doc:
        doc.new_page()
        doc.save(path)
    calls = []

    def classify(doc, indices, **options):
        calls.append(tuple(indices))
        return SimpleNamespace(decisions=[
            SimpleNamespace(page_index=0, classification=scope.FLOOR_PLAN, is_mixed_sheet=False)
        ])

    monkeypatch.setattr(scope, "classify_source_floor_plan_pages", classify)
    with scope._owned_pdf_scope_cache():
        scope._classify_owned_pdf_scope(path.read_bytes())
        with pytest.raises(ValueError, match="reviewed_exterior_scope_or_evidence_mismatch"):
            interior.trace_approved_interior(path, {"page_index": 0, "source_sha256": "wrong"})
        assert calls == [(0,)]
        with fitz.open(path) as doc:
            doc.new_page()
            doc.save(tmp_path / "changed.pdf")
        with pytest.raises(ValueError, match="reviewed_exterior_scope_or_evidence_mismatch"):
            interior.trace_approved_interior(tmp_path / "changed.pdf", {"page_index": 0, "source_sha256": "wrong"})
        assert calls == [(0,), (0, 1)]


@pytest.mark.parametrize("wrong_identity", ["source_sha256", "page_index", "missing_sha", "bool_page", "bad_shape", None])
def test_outlined_candidate_requires_source_identity(tmp_path, monkeypatch, wrong_identity):
    import pb_new_source_modality_router as router
    import pb_parallel_ocr_reads as ocr
    import pb_residential_ingestion_suite as ingestion
    import pb_source_floor_plan_page_scope as scope

    path = tmp_path / "source.pdf"
    with fitz.open() as doc:
        doc.new_page()
        doc.save(path)
    digest = sha256(path.read_bytes()).hexdigest()
    decision = SimpleNamespace(page_index=0, classification=scope.FLOOR_PLAN, is_mixed_sheet=False)
    monkeypatch.setattr(scope, "classify_source_floor_plan_pages", lambda *a, **k: SimpleNamespace(decisions=[decision]))
    monkeypatch.setattr(router, "classify_source_page_modality", lambda *a, **k: SimpleNamespace(route="outlined_vector_cad"))
    monkeypatch.setattr(ocr, "shared_reader", lambda: None)
    candidate = dict(
        source_sha256=digest, page_index=0, status="CANDIDATE", mm_per_pt=1.0,
        quantity_authorized=False, commercial_publishable=False, wall_inventory_sha256="a" * 64,
    )
    if wrong_identity == "missing_sha":
        del candidate["source_sha256"]
    elif wrong_identity == "bool_page":
        candidate["page_index"] = False
    elif wrong_identity == "bad_shape":
        candidate = None
    elif wrong_identity is not None:
        candidate[wrong_identity] = "wrong" if wrong_identity == "source_sha256" else 1
    monkeypatch.setattr(ingestion, "trace_outlined_vector_floor_plan", lambda *a, **k: candidate)

    report = fixed._run_upright_geometry(path)
    page = report["pages"][0]
    if wrong_identity is None:
        assert page["status"] == "CANDIDATE"
        assert page["pipeline_receipt"]["accepted_candidate"]
        assert page["source_sha256"] == digest
    else:
        assert page["status"] == "ABSTAINED"
        assert page["reason"] == "ordered_geometry_source_identity_mismatch"
        assert not page["pipeline_receipt"]["accepted_candidate"]


def test_outlined_tracer_reads_the_bytes_it_hashed_when_file_changes(tmp_path, monkeypatch):
    import pb_residential_ingestion_suite as ingestion
    from pathlib import Path

    path = tmp_path / "source.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((72, 72), "ORIGINAL")
        doc.save(path)
    original = path.read_bytes()
    with fitz.open() as doc:
        doc.new_page().insert_text((72, 72), "REPLACEMENT")
        replacement = doc.tobytes()
    read_bytes = Path.read_bytes
    open_pdf = fitz.open
    seen = []

    def replace_after_read(source):
        data = read_bytes(source)
        if source == path:
            path.write_bytes(replacement)
        return data

    class ObservedDocument(Exception):
        pass

    def inspect_document(*args, **kwargs):
        with open_pdf(*args, **kwargs) as doc:
            seen.append(doc[0].get_text())
        raise ObservedDocument

    monkeypatch.setattr(Path, "read_bytes", replace_after_read)
    monkeypatch.setattr(fitz, "open", inspect_document)
    with pytest.raises(ObservedDocument):
        ingestion.trace_outlined_vector_floor_plan(path, 0, ocr_engine=object())
    assert read_bytes(path) != original
    assert "ORIGINAL" in seen[0] and "REPLACEMENT" not in seen[0]


def test_native_preflight_abstention_skips_interior_and_keeps_source_reason(tmp_path, monkeypatch):
    import pb_geometry_approved_interior as interior
    import pb_new_source_modality_router as router
    import pb_new_source_trace_preview as preview
    import pb_parallel_ocr_reads as ocr
    import pb_residential_ingestion_suite as ingestion
    import pb_source_floor_plan_page_scope as scope

    path = tmp_path / "source.pdf"
    with fitz.open() as doc:
        doc.new_page()
        doc.save(path)
    digest = sha256(path.read_bytes()).hexdigest()
    decision = SimpleNamespace(page_index=0, classification=scope.FLOOR_PLAN, is_mixed_sheet=False)
    monkeypatch.setattr(scope, "classify_source_floor_plan_pages", lambda *a, **k: SimpleNamespace(decisions=[decision]))
    monkeypatch.setattr(router, "classify_source_page_modality", lambda *a, **k: SimpleNamespace(route="native_vector"))
    monkeypatch.setattr(ocr, "shared_reader", lambda: None)
    review = {"status": "REVIEW_CANDIDATE", "candidates": [{"native_axis_path_indices": [5]}],
              "native_geometry_changed": False, "acceptance_gate_changed": False, "quantity_authorized": False}
    monkeypatch.setattr(preview, "source_native_trace_preview", lambda *a, **k: ({
        "source_sha256": digest, "page_index": 0, "native_preflight_status": "ABSTAINED",
        "reason": "source_exterior_other_wall_ink_outside_candidate",
        "ring_dimension_review": review,
    }, None))

    def unexpected_interior(*args, **kwargs):
        raise AssertionError("an abstained exterior must not launch interior tracing")

    monkeypatch.setattr(interior, "trace_approved_interior", unexpected_interior)
    monkeypatch.setattr(ingestion, "trace_outlined_vector_floor_plan", lambda *a, **k: dict(
        source_sha256=digest, page_index=0, status="CANDIDATE", mm_per_pt=1.0,
        quantity_authorized=False, commercial_publishable=False, wall_inventory_sha256="a" * 64,
    ))
    page = fixed._run_upright_geometry(path)["pages"][0]
    assert page["status"] == "CANDIDATE"
    assert page["native_route_abstained_reason"] == "exterior_preflight:source_exterior_other_wall_ink_outside_candidate"
    assert page["native_exterior_dimension_review"] == review
    assert not page["quantity_authorized"] and not page["commercial_publishable"]


@pytest.mark.parametrize(
    ("titles", "may_overlap", "broken_title"),
    [(("GROUND FLOOR PLAN", "FIRST FLOOR PLAN"), True, False),
     (("UNIT 1 FLOOR PLAN", "UNIT 2 FLOOR PLAN"), False, False),
     (("GROUND FLOOR PLAN", "FIRST FLOOR PLAN"), True, True)],
)
def test_unproven_storeys_read_fallback_titles_from_open_source(tmp_path, monkeypatch, titles, may_overlap, broken_title):
    import pb_new_source_modality_router as router
    import pb_parallel_ocr_reads as ocr
    import pb_residential_candidate_review as review
    import pb_residential_ingestion_suite as ingestion
    import pb_residential_opening_heights as heights
    import pb_source_floor_plan_page_scope as scope

    path = tmp_path / "source.pdf"
    with fitz.open() as doc:
        for title in titles:
            doc.new_page().insert_text((72, 72), title)
        doc.save(path)
    digest = sha256(path.read_bytes()).hexdigest()
    decisions = [SimpleNamespace(page_index=i, classification=scope.FLOOR_PLAN,
                                 is_mixed_sheet=False, title=None) for i in range(2)]
    monkeypatch.setattr(scope, "classify_source_floor_plan_pages",
                        lambda *a, **k: SimpleNamespace(decisions=decisions))
    def read_title(page):
        if broken_title:
            raise ValueError("title extraction failed")
        return page.get_text().strip()

    monkeypatch.setattr(scope, "drawn_floor_plan_title", read_title)
    monkeypatch.setattr(router, "classify_source_page_modality",
                        lambda *a, **k: SimpleNamespace(route="outlined_vector_cad"))
    monkeypatch.setattr(ocr, "shared_reader", lambda: None)
    monkeypatch.setattr(ingestion, "trace_outlined_vector_floor_plan", lambda _path, index, **kwargs: dict(
        source_sha256=digest, page_index=index, status="CANDIDATE", mm_per_pt=1.0,
        regions=[{}], quantity_authorized=False, commercial_publishable=False,
        wall_inventory_sha256="a" * 64,
    ))
    monkeypatch.setattr(review, "register_candidate_evidence", lambda *a, **k: {})
    monkeypatch.setattr(heights, "OpeningHeightReader", lambda *a, **k: object())
    observed = {}

    def collect(_source, _digest, result, *_args, storey=None, **_kwargs):
        observed[result["page_index"]] = storey
        return dict(source_sha256=digest, page_index=result["page_index"],
                    quantity_authorized=False, commercial_publishable=False)

    monkeypatch.setattr(review, "collect_candidate_evidence", collect)
    if broken_title:
        with pytest.raises(RuntimeError, match="ordered_geometry_storey_reconciliation_failed"):
            fixed._run_upright_geometry(path)
        assert not observed
        return
    fixed._run_upright_geometry(path)
    assert set(observed) == {0, 1}
    for storey in observed.values():
        assert storey["stacking_unproven"] is True
        assert storey.get("may_count_twice", False) is may_overlap


def test_ordered_document_launch_and_failed_exterior_stops_later_stages(tmp_path,monkeypatch):
    import pb_source_floor_plan_page_scope as scope
    import pb_new_source_trace_preview as preview
    import pb_geometry_approved_interior as interior
    p=tmp_path/"original.pdf"
    with fitz.open() as doc:
        doc.new_page();doc.new_page();doc.save(p)
    identity=dict(source_sha256=sha256(p.read_bytes()).hexdigest(),page_index=1)
    calls=[]
    classifications=[]
    def classify(*a,**k):
        classifications.append(1)
        return SimpleNamespace(decisions=[
            SimpleNamespace(page_index=0,classification=scope.NOT_FLOOR_PLAN,is_mixed_sheet=False),
            SimpleNamespace(page_index=1,classification=scope.FLOOR_PLAN,is_mixed_sheet=False)])
    monkeypatch.setattr(scope,"classify_source_floor_plan_pages",classify)
    def exterior(*a,**k):
        calls.append("exterior");assert a[1]==1 and k["exterior_only"];return dict(identity,native_preflight_status="CANDIDATE"),None
    def walls(*a,on_exterior_replayed,**k):
        scope._classify_owned_pdf_scope(p.read_bytes())
        assert len(classifications)==1
        on_exterior_replayed()
        calls.append("walls")
        return dict(identity,status="CANDIDATE",walls=[wall((0,0,100,2))],fills=[],
                    quantity_authorized=False,commercial_publishable=False)
    def rooms(*a,progress,**k):
        calls.append("openings");progress("typed_openings_and_open_frames")
        calls.append("rooms");progress("bounded_regions_and_shared_spaces")
        return dict(identity,status="CANDIDATE",wall_inventory_sha256=fixed._wall_inventory_digest(a[1]),
                    quantity_authorized=False,commercial_publishable=False)
    monkeypatch.setattr(preview,"source_native_trace_preview",exterior)
    monkeypatch.setattr(interior,"trace_approved_interior",walls)
    monkeypatch.setattr(fixed,"complete_fixed_wall_stage",rooms)
    report=fixed.run_ordered_geometry(p)
    assert calls==["exterior","walls","openings","rooms"]
    assert report["pages"][0]["stage_order"]==["exterior_candidate_checked","native_wall_inventory_and_hashes_locked","typed_openings_and_open_frames","bounded_regions_and_shared_spaces"]
    assert report["controller"]==fixed.CONTROLLER_VERSION
    assert report["page_selection"][0]["selected"] is False
    receipt=report["pages"][0]["pipeline_receipt"]
    assert receipt["completed_review_stages"]==list(fixed.REVIEW_STAGES)
    assert receipt["accepted_candidate"] and receipt["next_review_stage"] is None
    assert all(r["status"] in ("BLOCKED","DEFERRED") for r in receipt["downstream_stages"])
    def fail(*a,**k):raise ValueError("exterior unresolved")
    monkeypatch.setattr(interior,"trace_approved_interior",fail)
    calls.clear()
    classifications.clear()
    report=fixed.run_ordered_geometry(p)
    assert report["pages"][0]["status"]=="ABSTAINED" and calls==["exterior"]
    assert report["pages"][0]["pipeline_receipt"]["completed_review_stages"]==["isolated_plan_selected"]


def test_raster_legend_route_is_candidate_only_and_mixed_views_still_blocked(tmp_path,monkeypatch):
    import pb_source_floor_plan_page_scope as scope
    import pb_new_source_modality_router as router
    import pb_new_source_trace_preview as preview
    import pb_geometry_approved_interior as interior
    from hashlib import sha256
    p=tmp_path/"source.pdf"
    with fitz.open() as doc:
        doc.new_page();doc.new_page();doc.save(p)
    decisions=[SimpleNamespace(page_index=0,classification=scope.FLOOR_PLAN,is_mixed_sheet=True,
                               title="FLOOR PLAN",view_types=("floor_plan",),viewport_types=("legend",)),
               SimpleNamespace(page_index=1,classification=scope.FLOOR_PLAN,is_mixed_sheet=True,
                               title="FLOOR PLAN",view_types=("floor_plan",),viewport_types=("section",))]
    monkeypatch.setattr(scope,"classify_source_floor_plan_pages",lambda *a,**k:SimpleNamespace(decisions=decisions))
    monkeypatch.setattr(router,"classify_source_page_modality",lambda *a,**k:SimpleNamespace(route='tiled_raster_underlay'))
    calls=[]
    def fake(*a,**k):
        calls.append(a[1])
        assert k["raster_ordered_review"] and not k.get("exterior_only")
        for stage in fixed.PRODUCER_STAGES["tiled_raster_underlay"]:
            k["raster_review_progress"](stage)
        return dict(source_sha256=sha256(p.read_bytes()).hexdigest(),page_index=a[1],
                    raster_ordered_geometry_review=dict(status="CANDIDATE",stage_order=list(fixed.PRODUCER_STAGES["tiled_raster_underlay"]),
                                                       quantity_authorized=False,commercial_publishable=False,
                                                       physical_exterior_authenticated=False,wall_inventory_sha256="a"*64)),None
    monkeypatch.setattr(preview,"source_native_trace_preview",fake)
    monkeypatch.setattr(interior,"trace_approved_interior",lambda *a,**k:(_ for _ in ()).throw(AssertionError("native stage called")))
    report=fixed.run_ordered_geometry(p)
    first,second=report["pages"]
    assert calls==[0] and first["review_only"] and not first["physical_exterior_authenticated"]
    assert not first["quantity_authorized"] and not first["commercial_publishable"]
    assert second["status"]=="ABSTAINED"
    assert first["pipeline_receipt"]["completed_review_stages"]==list(fixed.REVIEW_STAGES)
    assert second["pipeline_receipt"]["completed_review_stages"]==[]


@pytest.mark.parametrize("fault,reason",[
    ("out_of_order","ordered_geometry_stage_sequence_violation"),
    ("duplicate","ordered_geometry_stage_sequence_violation"),
    ("missing","ordered_geometry_stage_receipt_incomplete_or_inconsistent"),
    ("forged_receipt","ordered_geometry_stage_receipt_incomplete_or_inconsistent"),
    ("promotion","ordered_geometry_candidate_authority_violation"),
    ("wrong_source","ordered_geometry_source_identity_mismatch"),
    ("missing_digest","ordered_geometry_wall_lock_digest_missing"),
])
def test_raster_controller_fails_closed_on_invalid_checkpoint(tmp_path,monkeypatch,fault,reason):
    import pb_source_floor_plan_page_scope as scope
    import pb_new_source_modality_router as router
    import pb_new_source_trace_preview as preview
    p=tmp_path/"source.pdf"
    with fitz.open() as doc:
        doc.new_page();doc.save(p)
    monkeypatch.setattr(scope,"classify_source_floor_plan_pages",lambda *a,**k:SimpleNamespace(decisions=[
        SimpleNamespace(page_index=0,classification=scope.FLOOR_PLAN,is_mixed_sheet=False)]))
    monkeypatch.setattr(router,"classify_source_page_modality",lambda *a,**k:SimpleNamespace(route="tiled_raster_underlay"))
    expected=list(fixed.PRODUCER_STAGES["tiled_raster_underlay"])
    called=[]
    def producer(*a,**k):
        emissions=expected[:]
        if fault=="out_of_order": emissions=[expected[1],expected[0],*expected[2:]]
        if fault=="duplicate": emissions=[expected[0],expected[0],*expected[1:]]
        if fault=="missing": emissions=expected[:-1]
        for stage in emissions:
            k["raster_review_progress"](stage)
            called.append(stage)
        return dict(source_sha256="b"*64 if fault=="wrong_source" else sha256(p.read_bytes()).hexdigest(),
                    page_index=0,raster_ordered_geometry_review=dict(status="CANDIDATE",
                    stage_order=expected[::-1] if fault=="forged_receipt" else expected,
                    quantity_authorized=fault=="promotion",commercial_publishable=False,
                    wall_inventory_sha256="" if fault=="missing_digest" else "a"*64)),None
    monkeypatch.setattr(preview,"source_native_trace_preview",producer)
    result=fixed.run_ordered_geometry(p)["pages"][0]
    assert result["status"]=="ABSTAINED" and result["reason"]==reason
    assert not result["pipeline_receipt"]["accepted_candidate"]
    assert not result["quantity_authorized"] and not result["commercial_publishable"]
    if fault=="out_of_order": assert not called
    if fault=="duplicate": assert called==expected[:1]


def test_native_controller_rejects_wall_mutation(tmp_path,monkeypatch):
    import pb_source_floor_plan_page_scope as scope
    import pb_new_source_trace_preview as preview
    import pb_geometry_approved_interior as interior
    p=tmp_path/"source.pdf"
    with fitz.open() as doc:
        doc.new_page();doc.save(p)
    identity=dict(source_sha256=sha256(p.read_bytes()).hexdigest(),page_index=0)
    monkeypatch.setattr(scope,"classify_source_floor_plan_pages",lambda *a,**k:SimpleNamespace(decisions=[
        SimpleNamespace(page_index=0,classification=scope.FLOOR_PLAN,is_mixed_sheet=False)]))
    monkeypatch.setattr(preview,"source_native_trace_preview",lambda *a,**k:(dict(identity,native_preflight_status="CANDIDATE"),None))
    def walls(*a,on_exterior_replayed,**k):
        on_exterior_replayed()
        return dict(identity,status="CANDIDATE",walls=[wall((0,0,100,2))],fills=[],
                    quantity_authorized=False,commercial_publishable=False)
    def mutate(source,baseline,*,progress):
        locked=fixed._wall_inventory_digest(baseline)
        baseline["walls"].append(wall((1,0,10,10)))
        progress("typed_openings_and_open_frames");progress("bounded_regions_and_shared_spaces")
        return dict(identity,status="CANDIDATE",wall_inventory_sha256=locked,
                    quantity_authorized=False,commercial_publishable=False)
    monkeypatch.setattr(interior,"trace_approved_interior",walls)
    monkeypatch.setattr(fixed,"complete_fixed_wall_stage",mutate)
    result=fixed.run_ordered_geometry(p)["pages"][0]
    assert result["status"]=="ABSTAINED" and result["reason"]=="ordered_geometry_wall_inventory_changed"


def test_legend_only_vector_admission_keeps_real_mixed_views_blocked():
    from pb_geometry_approved_interior import structural_plan_with_legend_only
    base=dict(classification="floor_plan",is_mixed_sheet=True,title="PROP. FLOOR PLAN",
              view_types=("floor_plan",))
    for views in (("legend",),("floor_plan","legend")):
        assert structural_plan_with_legend_only(SimpleNamespace(**base,viewport_types=views))
    for views in (("legend","section"),("elevation",),("detail",)):
        assert not structural_plan_with_legend_only(SimpleNamespace(**base,viewport_types=views))
    assert not structural_plan_with_legend_only(SimpleNamespace(**dict(base,title=None),viewport_types=("legend",)))
