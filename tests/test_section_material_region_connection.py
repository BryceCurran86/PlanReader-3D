from types import SimpleNamespace
from dataclasses import replace
import fitz
import pytest
from pb_section_source_authentication import _recover_closed_material_regions
from pb_authenticated_section_metric import SectionMetric
from test_commercial_section_quantity import parent, binding, rect
from test_section_source_closed_export import seal


@pytest.mark.parametrize('role,family,parent_family', [('floor','floor_finish_area','floor_area'),('ceiling','ceiling_lining','ceiling_area')])
def test_material_owned_boundary_reaches_metric_and_customer_seal(monkeypatch, role, family, parent_family):
    ring=rect(0,0,10,10)
    owner={'physical_room_id':'shared','sections':({'section_id':'room','label_bounds_pdf_pts':(1,1,2,2)},)}
    native=fitz.Rect(4,0,10,10)
    outline=dict(type='s',stroke_opacity=1.,width=.5,color=(0,0,0),items=[('re',native,1)])
    fill=dict(type='f',fill_opacity=1.,fill=(.4,.6,.8),items=[('re',native,1)])
    words=((5,3,6,4,'F1',2,0,0),)
    mark=SimpleNamespace(code='F1',bbox_pdf_pts=words[0][:4],record_id='occ-a')
    def recover(drawings,marks=(mark,)):
        return _recover_closed_material_regions(drawings,words,owner,ring,role=role,occurrences=marks)
    result=recover([outline,fill])
    assert len(result)==1
    section=result[0]
    assert len(section.source_section_boundary_ids)==2
    assert section.source_section_id!='room'
    b=replace(binding(family=family),metric=SectionMetric(section.source_section_id,section.source_section_boundary_ids,section.source_pdf_ring))
    rows,traces,sealed,remainder=seal(monkeypatch,(b,),p=parent(parent_family))
    assert len(rows)==len(traces)==len(sealed.quantities)==1
    assert rows[0].value==pytest.approx(12)
    assert remainder==pytest.approx(8)
    assert sealed.quantities[0].lineage_ok
    assert not recover([outline])
    assert not recover([outline,dict(fill,fill=(1.,1.,1.))])
    assert not recover([outline,dict(fill,layer='Equipment')])
    assert not recover([outline,fill,fill])
    assert not recover([outline,outline,fill])
    assert not recover([outline,fill],(mark,SimpleNamespace(code='F2',bbox_pdf_pts=(7,5,8,6),record_id='other')))


@pytest.mark.parametrize('role,parent_family', [('floor','floor_area'),('ceiling','ceiling_area')])
def test_adapter_recomputes_pdf_and_seals_without_mocking_binding(monkeypatch, role, parent_family):
    import hashlib
    import pb_section_source_authentication as auth
    import pb_cross_view_floor_finish_authority as floor
    import pb_cross_view_ceiling_finish_authority as ceiling
    from pb_migration_contracts import EvidenceResolutionStatus as Status
    from pb_section_source_closed_export import seal_authenticated_section_finishes
    from test_section_source_closed_export import trace
    with fitz.open() as doc:
        page=doc.new_page(width=100,height=100)
        r=fitz.Rect(40,5,95,95)
        page.draw_rect(r,color=None,fill=(.4,.6,.8))
        page.insert_text((55,30),'F1',fontsize=8)
        page.draw_line((1,1),(2,2),color=(0,0,0),width=.5)
        page.draw_rect(r,color=(0,0,0),width=.5)
        page.insert_text((5,30),'ROOM',fontsize=8)
        payload=doc.tobytes()
    with fitz.open(stream=payload,filetype='pdf') as doc:
        words=doc[0].get_text('words')
    glyph=next(w for w in words if w[4]=='F1')[:4]
    room=next(w for w in words if w[4]=='ROOM')[:4]
    digest=hashlib.sha256(payload).hexdigest()
    p=parent(parent_family)
    p=replace(p,metadata={**p.metadata,'source_sha256':digest})
    source=object.__new__(auth.SourceVisibilityProducer)
    N=SimpleNamespace
    published=N(snapshot=N(snapshot_id='snap'),revision=N(revision_id='rev',source_sha256=digest),coverage=N(decoded_pages=(1,)))
    monkeypatch.setattr(auth.SourceVisibilityProducer,'published_snapshot_for_revision',lambda self,rev:published)
    monkeypatch.setattr(ceiling,'_source_bytes',lambda *a:payload)
    monkeypatch.setattr(ceiling,'_rcp_viewports',lambda *a,**k:{('1','v'):(0,0,100,100)})
    monkeypatch.setattr(floor,'_floor_finish_viewports',lambda *a,**k:{('1','v'):(0,0,100,100)})
    monkeypatch.setattr(ceiling,'_definition_is_ceiling_finish',lambda d:True)
    monkeypatch.setattr(floor,'_definition_is_floor_finish',lambda d:True)
    occ=N(code='F1',bbox_pdf_pts=glyph,record_id='occ',page_id='1',viewport_id='v',revision_id='rev',source_sha256=digest,snapshot_id='snap',document_id='doc',definition_record_id='def',semantic_finish='finish',source_evidence_id='obs')
    definition=N(record_id='def',semantic_finish='finish')
    producer=N(publish=lambda rev:N(resolve_definition=lambda selector:N(status=Status.CORROBORATED,record=definition)),published_occurrence_results=lambda:(N(records=(occ,),status=Status.CORROBORATED,scope_complete=True),))
    monkeypatch.setattr(auth.SourceMaterialSemanticProducer,'from_source_visibility_producer',lambda src:producer)
    owner={'physical_room_id':'shared','sections':({'section_id':'room','label':'ROOM','label_bounds_pdf_pts':room},)}
    rows,traces,sealed,remainder=seal_authenticated_section_finishes(source=source,parent=p,parent_trace=replace(trace(p),source_bbox=(0,0,100,100)),parent_ring=rect(0,0,100,100),ownership=owner,parent_metric_receipt_id='metric',existing_finish_quantities=())
    assert len(rows)==len(traces)==len(sealed.quantities)==1
    assert rows[0].value==pytest.approx(9.9)
    assert remainder==pytest.approx(10.1)
    assert sealed.quantities[0].lineage_ok


@pytest.mark.parametrize("role", ["floor", "ceiling"])
def test_repeated_native_marks_recover_one_bounded_region(role):
    from types import SimpleNamespace as NS
    native=fitz.Rect(4,0,10,10)
    outline=dict(type="s",stroke_opacity=1.,width=.5,color=(0,0,0),items=[("re",native,1)])
    fill=dict(type="f",fill_opacity=1.,fill=(.4,.6,.8),items=[("re",native,1)])
    words=((5,3,6,4,"F1",2,0,0),(7,5,8,6,"F1",2,1,0))
    marks=tuple(NS(code="F1",bbox_pdf_pts=w[:4],record_id="occ-"+str(i),
                   definition_record_id="def",semantic_finish="finish") for i,w in enumerate(words))
    owner={"physical_room_id":"shared","sections":()}
    def recover(drawings=(outline,fill), glyphs=words, occurrences=marks):
        return _recover_closed_material_regions(drawings,glyphs,owner,rect(0,0,10,10),
                    role=role,occurrences=occurrences)
    result=recover()
    assert len(result)==1 and len(result[0].source_section_mark_receipts)==2
    from shapely.geometry import Polygon
    assert Polygon(result[0].source_pdf_ring).area==60
    assert recover(occurrences=marks[::-1])==result
    assert not recover(glyphs=words+((8,7,9,8,"F1",2,2,0),))
    assert not recover(occurrences=(marks[0],NS(**{**vars(marks[1]),"definition_record_id":"other"})))
    assert not recover(drawings=(outline,fill,fill))
    assert not recover(drawings=(dict(outline,dashes="[2 2] 0"),fill))
    assert not recover(drawings=(outline,))


def test_repeated_material_region_reaches_original_source_seal(monkeypatch):
    import hashlib
    import pb_section_source_authentication as auth
    import pb_cross_view_floor_finish_authority as floor
    import pb_cross_view_ceiling_finish_authority as ceiling
    from pb_migration_contracts import EvidenceResolutionStatus as Status
    from pb_section_source_closed_export import seal_authenticated_section_finishes
    from test_section_source_closed_export import trace
    with fitz.open() as doc:
        page=doc.new_page(width=100,height=100)
        region=fitz.Rect(40,5,95,95)
        page.draw_rect(region,color=None,fill=(.4,.6,.8))
        page.insert_text((55,30),"F1",fontsize=8)
        page.insert_text((70,60),"F1",fontsize=8)
        page.draw_rect(region,color=(0,0,0),width=.5)
        payload=doc.tobytes()
    with fitz.open(stream=payload,filetype="pdf") as doc:
        glyphs=[w[:4] for w in doc[0].get_text("words") if w[4]=="F1"]
    digest=hashlib.sha256(payload).hexdigest()
    p=parent()
    p=replace(p,metadata={**p.metadata,"source_sha256":digest})
    source=object.__new__(auth.SourceVisibilityProducer)
    N=SimpleNamespace
    published=N(snapshot=N(snapshot_id="snap"),revision=N(revision_id="rev",source_sha256=digest),coverage=N(decoded_pages=(1,)))
    monkeypatch.setattr(auth.SourceVisibilityProducer,"published_snapshot_for_revision",lambda self,rev:published)
    monkeypatch.setattr(ceiling,"_source_bytes",lambda *a:payload)
    monkeypatch.setattr(floor,"_floor_finish_viewports",lambda *a,**k:{("1","v"):(0,0,100,100)})
    monkeypatch.setattr(floor,"_definition_is_floor_finish",lambda d:True)
    occurrences=tuple(N(code="F1",bbox_pdf_pts=glyph,record_id=f"occ-{i}",page_id="1",viewport_id="v",revision_id="rev",source_sha256=digest,snapshot_id="snap",document_id="doc",definition_record_id="def",semantic_finish="finish",source_evidence_id=f"obs-{i}") for i,glyph in enumerate(glyphs))
    producer=N(publish=lambda rev:N(resolve_definition=lambda selector:N(status=Status.CORROBORATED,record=N(record_id="def",semantic_finish="finish"))),published_occurrence_results=lambda:(N(records=occurrences,status=Status.CORROBORATED,scope_complete=True),))
    monkeypatch.setattr(auth.SourceMaterialSemanticProducer,"from_source_visibility_producer",lambda src:producer)
    owner={"physical_room_id":"shared","sections":tuple({"section_id":o.record_id,"label":"F1","label_bounds_pdf_pts":o.bbox_pdf_pts} for o in occurrences)}
    rows,traces,sealed,remainder=seal_authenticated_section_finishes(source=source,parent=p,parent_trace=replace(trace(p),source_bbox=(0,0,100,100)),parent_ring=rect(0,0,100,100),ownership=owner,parent_metric_receipt_id="metric",existing_finish_quantities=())
    assert len(rows)==len(traces)==len(sealed.quantities)==1
    assert rows[0].value==pytest.approx(9.9)
    assert rows[0].metadata["additional_finish_mark_pairs"]==(("occ-1","obs-1"),)
    assert remainder==pytest.approx(10.1)


def test_mixed_layered_and_painted_sections_preserve_independent_source_owners():
    from pb_gpt1_figured_metric_plane_shadow import OriginalInternalSourceSection
    from pb_section_source_authentication import _admit_disjoint_recovered_sections
    def section(name, bounds, refs=None, marks=None):
        return OriginalInternalSourceSection(name, refs or ("b-"+name,), rect(*bounds), marks or ("m-"+name,))
    original = section("layered", (0, 0, 3, 10))
    separate = section("painted", (3, 0, 5, 10))
    conflict_a = section("conflict-a", (6, 0, 9, 10))
    conflict_b = section("conflict-b", (8, 0, 10, 10))
    overlap = section("overlap-original", (1, 0, 2, 10))
    reused = section("reused-original", (5, 0, 6, 10), refs=original.source_section_boundary_ids)
    wrong_mark = section("reused-mark", (5, 0, 6, 10), marks=original.source_section_mark_receipts)
    for candidates in ((separate, conflict_a, conflict_b, overlap, reused, wrong_mark),
                       (wrong_mark, reused, overlap, conflict_b, conflict_a, separate)):
        assert _admit_disjoint_recovered_sections((original,), candidates) == (original, separate)


@pytest.mark.parametrize("role,parent_family", [("floor","floor_area"), ("ceiling","ceiling_area")])
def test_mixed_native_regions_reach_independent_source_seals(monkeypatch, role, parent_family):
    import hashlib
    import pb_section_source_authentication as auth
    import pb_cross_view_floor_finish_authority as floor
    import pb_cross_view_ceiling_finish_authority as ceiling
    from pb_gpt1_figured_metric_plane_shadow import OriginalInternalSourceSection
    from pb_migration_contracts import EvidenceResolutionStatus as Status
    from pb_section_source_closed_export import seal_authenticated_section_finishes
    from test_section_source_closed_export import trace
    with fitz.open() as doc:
        page = doc.new_page(width=100,height=100)
        region = fitz.Rect(40,5,95,95)
        page.draw_rect(region,color=None,fill=(.4,.6,.8))
        page.draw_rect(region,color=(0,0,0),width=.5)
        page.insert_text((55,30),"F1",fontsize=8)
        page.insert_text((10,30),"F2",fontsize=8)
        payload=doc.tobytes()
    with fitz.open(stream=payload,filetype="pdf") as doc:
        glyphs={w[4]:w[:4] for w in doc[0].get_text("words")}
    digest=hashlib.sha256(payload).hexdigest()
    p=parent(parent_family)
    p=replace(p,metadata={**p.metadata,"source_sha256":digest})
    source=object.__new__(auth.SourceVisibilityProducer)
    N=SimpleNamespace
    published=N(snapshot=N(snapshot_id="snap"),revision=N(revision_id="rev",source_sha256=digest),coverage=N(decoded_pages=(1,)))
    monkeypatch.setattr(auth.SourceVisibilityProducer,"published_snapshot_for_revision",lambda self,rev:published)
    monkeypatch.setattr(ceiling,"_source_bytes",lambda *a:payload)
    monkeypatch.setattr(floor,"_floor_finish_viewports",lambda *a,**k:{("1","v"):(0,0,100,100)})
    monkeypatch.setattr(ceiling,"_rcp_viewports",lambda *a,**k:{("1","v"):(0,0,100,100)})
    monkeypatch.setattr(floor,"_definition_is_floor_finish",lambda d:True)
    monkeypatch.setattr(ceiling,"_definition_is_ceiling_finish",lambda d:True)
    occurrences=tuple(N(code=code,bbox_pdf_pts=glyph,record_id="occ-"+code,page_id="1",viewport_id="v",revision_id="rev",source_sha256=digest,snapshot_id="snap",document_id="doc",definition_record_id="def-"+code,semantic_finish="finish-"+code,source_evidence_id="obs-"+code) for code,glyph in glyphs.items())
    producer=N(publish=lambda rev:N(resolve_definition=lambda selector:N(status=Status.CORROBORATED,record=N(record_id="def-"+selector.code,semantic_finish="finish-"+selector.code))),published_occurrence_results=lambda:(N(records=occurrences,status=Status.CORROBORATED,scope_complete=True),))
    monkeypatch.setattr(auth.SourceMaterialSemanticProducer,"from_source_visibility_producer",lambda src:producer)
    owner={"physical_room_id":"shared","sections":tuple({"section_id":o.record_id,"label":o.code,"label_bounds_pdf_pts":o.bbox_pdf_pts} for o in occurrences)}
    explicit=OriginalInternalSourceSection("layered-id",("layered-native-path",),rect(5,5,35,95),("layered-native-mark",))
    monkeypatch.setattr(auth,"authenticate_marked_section_boundaries",lambda *a,**k:(explicit,))
    rows,traces,sealed,remainder=seal_authenticated_section_finishes(source=source,parent=p,parent_trace=replace(trace(p),source_bbox=(0,0,100,100)),parent_ring=rect(0,0,100,100),ownership=owner,parent_metric_receipt_id="metric",existing_finish_quantities=())
    assert len(rows)==len(traces)==len(sealed.quantities)==2
    assert sorted(q.value for q in rows)==pytest.approx([5.4,9.9])
    assert remainder==pytest.approx(4.7)
    assert all(q.lineage_ok for q in sealed.quantities)
    assert {q.metadata["finish_code"] for q in rows}=={"F1","F2"}
