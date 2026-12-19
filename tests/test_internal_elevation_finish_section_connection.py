"""Real PDF bytes -> sealed authority fixture -> registered finish review.

The upstream authorities are fixture-sealed, as in the existing authority
unit tests. Source visibility, native PDF extraction and allocation are real.
These cases do not establish automatic recognition on an owner project.
"""
from dataclasses import replace
import fitz
import pytest
from shapely.geometry import box

import pb_internal_elevation_wall_face_authority as face
import pb_physical_wall_candidate_authority as wall
import pb_source_material_semantic_authority as mat
import pb_gross_wall_geometry_authority as gross
import pb_net_wall_boolean_union_authority as net
import pb_physical_scale_authority as scale
from pb_internal_elevation_finish_binding_authority import InternalElevationFinishBindingProducer
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_migration_contracts import EvidenceResolutionStatus as S
from tests.test_internal_elevation_finish_binding_authority_v1 import (
    _mapping_record, _wall_record, _occurrence, TARGET_WALL, VIEW)


def context(*, gap=False, unresolved=False, foreign=False, bad_scale=False,
            missing_paint=False, asymmetric=False):
    with fitz.open() as d:
        d.new_page(width=600,height=400)
        p=d.new_page(width=600,height=400)
        p.draw_rect(fitz.Rect(100,100,500,340),color=(0,0,0))
        if asymmetric:
            paint=(250,100,500,340); tile=(100,100,250,340)
            pos=((300,160),(130,180))
        else:
            paint=(100,100,500,215 if gap else 220); tile=(100,220,500,340)
            pos=((150,150),(150,270))
        p.draw_rect(fitz.Rect(*paint),color=(0,0,0),fill=(.8,.8,.8))
        p.draw_rect(fitz.Rect(*tile),color=(0,0,0),
                    fill=None if missing_paint else (.4,.6,.7))
        p.insert_text(pos[0],"IPF2",fontsize=10)
        p.insert_text(pos[1],"WT1",fontsize=10)
        payload=d.tobytes()
    source=SourceVisibilityProducer(producer_method="h55-section-test",producer_version="1")
    published=source.ingest_native_pdf_bytes(document_id="finish-test",
                   source_bytes=payload,source_locator="memory:finish-test.pdf")
    root=dict(document_id=published.revision.document_id,
              revision_id=published.revision.revision_id,
              source_sha256=published.revision.source_sha256,
              snapshot_id=published.snapshot.snapshot_id)
    selector=face.InternalElevationWallFaceSelector(**root,source_page_id="1",
                             target_page_id="2",physical_wall_id="wall-1")
    mapping=_mapping_record(**root)
    face_auth=face.InternalElevationWallFaceAuthority({selector.key:
        face.InternalElevationWallFaceResult(S.CORROBORATED,
            (face.INTERNAL_ELEVATION_WALL_FACE_RESOLVED,),mapping)},_seal=face._AUTHORITY_SEAL)
    scope_id="wall-source:viewport:2:"+VIEW+":test"
    record=_wall_record(TARGET_WALL)
    record=replace(record,wall_candidate=replace(record.wall_candidate,
                         centerline_pts=((110.,200.),(490.,200.))))
    scope=wall.PhysicalWallCandidateScopeResult(status=S.CORROBORATED,
        scope_complete=True,records=(record,),source_observation_ids=(),
        **root,page_id="2",decision_scope_id=scope_id,reason_codes=(),
        scope_kind="viewport",viewport_id=VIEW,viewport_bbox=(0.,0.,600.,400.),
        viewport_view_type="elevation",viewport_status="resolved",
        viewport_boundary_source="vector_frame")
    wall_auth=wall.PhysicalWallCandidateAuthority({wall._ScopeKey(**root,page_id="2",
          decision_scope_id=scope_id):scope},_seal=wall._AUTHORITY_SEAL)
    target=dict(**root,page_id="2",viewport_id=VIEW)
    with fitz.open(stream=payload,filetype="pdf") as d:
        marks={w[4]:tuple(w[:4]) for w in d[1].get_text("words")}
    definitions={}; occurrences=[]
    for code,semantic in (("IPF2","paint"),("WT1","tile")):
        definition=mat.SourceMaterialDefinitionRecord(record_id="def-"+code,
            **root,code=code,description="wall "+semantic,substrate="wall",
            finish=semantic,semantic_finish=semantic,source_definition_ids=("schedule-"+code,),
            source_page_ids=("1",),source_viewport_ids=("schedule",))
        definitions[mat.SourceMaterialDefinitionSelector(**root,code=code).key]=(
            mat.SourceMaterialDefinitionResult(S.CORROBORATED,(),definition))
        occ=replace(_occurrence(record_id="occ-"+code,code=code,
                  semantic_finish=semantic,definition_record_id=definition.record_id),
                  **target,bbox_pdf_pts=marks[code],raw_text=code)
        if foreign and code=="WT1":
            occ=replace(occ,source_sha256="b"*64)
        occurrences.append(occ)
    material=mat.SourceMaterialSemanticAuthority(definitions,{
        mat.SourceMaterialOccurrenceSelector(**target).key:
        mat.SourceMaterialOccurrenceScopeResult(S.CORROBORATED,(),True,tuple(occurrences))},
        _seal=mat._AUTHORITY_SEAL)
    ss=scale.PhysicalScaleSelector(**target)
    mm=12.0 if bad_scale else 10.0
    ev=scale.PhysicalScaleEvidence(ss,"scale","native_graphic_scale_bar",
            100.,100.*mm,1/mm,mm,("scale-stroke",),("scale-text",),VIEW)
    scale_auth=scale.PhysicalScaleAuthority({ss.key:scale.PhysicalScaleResult(
        S.CORROBORATED,(),ev)},_seal=scale._AUTHORITY_SEAL)
    physical=dict(**root,page_id="1",decision_scope_id=mapping.physical_wall_decision_scope_id,
                  physical_wall_id="wall-1")
    gs=gross.GrossWallGeometrySelector(**physical)
    ns=net.NetWallBooleanUnionSelector(**physical,trade_scope_id="internal_wall_finish")
    g=box(0,0,4,2.4); n=g.difference(box(.5,0,1.3,2.1))
    gr=gross.GrossWallGeometryRecord(record_id="gross",**physical,wall_local_frame_id="frame",
             length_m=4.,height_m=2.4,gross_area_m2=g.area,polygon_wkb_hex=g.wkb_hex,
             member_wall_candidate_ids=("wall-1",))
    nr=net.NetWallBooleanUnionRecord(record_id="net",**physical,
        gross_geometry_record_id="gross",opening_universe_record_id="opening-universe",
        deduction_record_ids=("deduction",),union_geometry_id="union",
        net_area_m2=n.area,gross_area_m2=g.area,void_union_area_m2=g.area-n.area,
        net_geometry_wkb_hex=n.wkb_hex,trade_scope_id=ns.trade_scope_id)
    ga=gross.GrossWallGeometryAuthority({gs.key:gross.GrossWallGeometryResult(
             S.CORROBORATED,(),gr)},_seal=gross._AUTHORITY_SEAL)
    na=net.NetWallBooleanUnionAuthority({ns.key:net.NetWallBooleanUnionResult(
        S.ABSTAINED if unresolved else S.CORROBORATED,
        (net.NET_WALL_BOOLEAN_UNION_RESOLVED,),None if unresolved else nr)},
        _seal=net._AUTHORITY_SEAL)
    producer=InternalElevationFinishBindingProducer.from_authorities(
        wall_face_authority=face_auth,material_authority=material,
        physical_wall_authority=wall_auth)
    return producer,selector,dict(source=source,gross_authority=ga,net_authority=na,
                                   scale_authority=scale_auth,trade_scope_id=ns.trade_scope_id)


def test_registered_source_regions_reconcile_against_canonical_net():
    producer,selector,kw=context()
    review=producer.review_sections(selector,**kw)
    assert review["status"]=="CANDIDATE",review
    areas={r["finish_code"]:r["net_area_m2"] for r in review["sections"]}
    assert areas==pytest.approx({"WT1":3.84,"IPF2":4.08})
    assert not review["commercial_publishable"]


@pytest.mark.parametrize("case,reason",[
    ("gap","incomplete gross wall finish coverage"),
    ("unresolved","original_gross_net_wall_unresolved"),
    ("foreign","original_elevation_finish_occurrence_lineage_conflict"),
    ("bad_scale","unique_original_gross_elevation_outline_unresolved"),
    ("missing_paint","complete_mixed_wall_finish_partition_unresolved"),
    ("asymmetric","wall face horizontal orientation affects opening allocation"),
])
def test_registered_source_negatives_fail_closed(case,reason):
    producer,selector,kw=context(**{case:True})
    review=producer.review_sections(selector,**kw)
    assert review["status"]=="ABSTAINED",review
    assert review["reason"]==reason
    assert not review["sections"]


def physical_batch(**options):
    from types import SimpleNamespace
    from pb_live_external_physical_net_wall_publication import _retain_physical_finish_geometry
    from pb_live_registered_wall_finish_composition import _batch_from_review
    producer,selector,kw=context(**options)
    gs=gross.GrossWallGeometrySelector(document_id=selector.document_id,
         revision_id=selector.revision_id,source_sha256=selector.source_sha256,
         snapshot_id=selector.snapshot_id,page_id="1",
         decision_scope_id="wall-source:page-1",physical_wall_id="wall-1")
    gr=kw["gross_authority"].resolve(gs).record
    n=box(0,0,4,2.4).difference(box(.5,0,1.3,2.1))
    receipt=_retain_physical_finish_geometry(selector=gs,gross_record=gr,
        universe_id="opening-universe",void_records=(SimpleNamespace(record_id="original-void"),),
        net_polygon=n)
    kw.pop("net_authority");kw.pop("trade_scope_id")
    review=producer.review_sections(selector,**kw,physical_net_receipt=receipt)
    assert review["status"]=="CANDIDATE",review
    batch=_batch_from_review(review)
    assert batch is not None
    return batch


def test_physical_net_finish_batch_is_sealed_and_projected_without_trade_rules():
    from pb_live_registered_wall_finish_composition import project_live_registered_wall_finish_batches
    from pb_quantity_takeoff_adapter import existing_commercial_gate_results
    batch=physical_batch()
    rows,diagnostics=project_live_registered_wall_finish_batches((batch,),
        workspace_id=7,project_id="customer-workspace:7")
    assert not diagnostics
    assert len(rows)==2
    assert sorted(r["quantity"] for r in rows)==pytest.approx([3.84,4.08])
    for row in rows:
        assert row["quantity_status"]=="To review"
        assert row["origin"]=="AI"
        assert row["row_role"]=="wall_finish"
        assert row["inclusion_status"]=="PROVISIONAL"
        assert all(not allowed for allowed,_ in existing_commercial_gate_results(row).values())


def test_existing_or_repeated_face_never_double_publishes():
    from pb_live_registered_wall_finish_composition import project_live_registered_wall_finish_batches
    batch=physical_batch()
    kw=dict(workspace_id=7,project_id="customer-workspace:7")
    rows,diagnostics=project_live_registered_wall_finish_batches((batch,batch),**kw)
    assert not rows and diagnostics
    rows,diagnostics=project_live_registered_wall_finish_batches((batch,),**kw,
        existing_finish_reports=({"physical_face_ids":["physical-face-1"],
                                  "physical_wall_ids":["wall-1"]},))
    assert not rows and diagnostics
    rows,diagnostics=project_live_registered_wall_finish_batches((batch,),**kw,
        existing_finish_reports=({"quantity_m2":7.92},))
    assert not rows and diagnostics


def test_normal_analyse_writer_preserves_source_quantities_and_review_state():
    from types import SimpleNamespace
    from pb_auto_geometry_v1219 import _registered_wall_finish_rows, TAKEOFF_ROW_FIELDS
    batch=physical_batch()
    app=SimpleNamespace(_live_registered_wall_finish_batches_by_workspace={7:[batch]},
                        _ag09_family_coverage_by_workspace={7:{"family_gaps":{}}})
    rows,reports=_registered_wall_finish_rows(app,7,existing_finish_rows=(),
                                 existing_finish_reports=(),other_rows=())
    assert len(rows)==len(reports)==2,app._ag09_family_coverage_by_workspace
    named=[dict(zip(TAKEOFF_ROW_FIELDS,row)) for row in rows]
    assert sorted(r["quantity"] for r in named)==pytest.approx([3.84,4.08])
    assert all(r["quantity_status"]=="To review" and r["inclusion_status"]=="PROVISIONAL"
               and r["rate_per_unit"]==0 for r in named)
    assert not app._live_registered_wall_finish_batches_by_workspace
