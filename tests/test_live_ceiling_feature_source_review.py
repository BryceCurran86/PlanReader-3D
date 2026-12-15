import fitz
import pytest
from shapely.geometry import box
from pb_live_ceiling_feature_source_review import discover_native_ceiling_features
from pb_cursor_feature_ceiling_commercial_integration_shadow import integrate_feature_ceiling_measurement_for_commercial


def read(label, *, duplicate=False, width=120):
    with fitz.open() as doc:
        p=doc.new_page(width=500,height=500)
        p.draw_rect(fitz.Rect(100,100,100+width,160),color=(0,0,0),width=.5)
        if duplicate:
            p.draw_rect(fitz.Rect(100,100,100+width,160),color=(0,0,0),width=.5)
        p.insert_text((103,130),label,fontsize=4)
        return discover_native_ceiling_features(p.get_drawings(),p.get_text("words"),
            host=box(50,50,300,300),sx=10.,sy=10.,source_sha256="a"*64,page_id="1",metric_id="metric")


def test_original_native_feature_geometry_and_explicit_depth_reach_calculator():
    specs,reason=read("COFFER 1200 X 600 MM DEPTH 200 MM")
    assert reason=="native_feature_geometry_candidate"
    assert len(specs)==1
    result=integrate_feature_ceiling_measurement_for_commercial(
        host_ceiling_id="c",source_sha256="a"*64,revision_id="r",
        host_gross_area_m2=6.25,features=specs)
    assert result["status"]=="CANDIDATE" and not result["measurement_authorized"]
    assert result["feature_receipt"]["host_deducted_area_m2"]==.72
    assert result["feature_receipt"]["total_vertical_fascia_and_shaft_m2"]==.72


def test_feature_never_invents_depth_or_extent():
    assert not read("COFFER 1200 X 600 MM")[0]
    assert not read("COFFER 1200 X 600 MM DEPTH 200 MM",duplicate=True)[0]
    assert not read("COFFER 1200 X 600 MM DEPTH 200 MM",width=125)[0]
    assert not read("SENSOR")[0]


def test_flat_chain_source_feature_composition_publishes_one_reconciled_quantity(monkeypatch):
    from test_source_chain_bounded_room_shadow import sheet,PT
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    # Original synthetic source: 2.89m x 1.9m room, coffer strictly inside it.
    # Use a compact label at real 1:100 scale; avoid obscuring structural walls.
    with fitz.open(stream=sheet(),filetype="pdf") as doc:
        p=doc[0]
        x,y=128.,128.
        p.draw_rect(fitz.Rect(x,y,x+1200*PT,y+600*PT),color=(0,0,0),width=.1)
        p.insert_text((x+1,y+5),"COFFER 1200 X 600 MM DEPTH 200 MM",fontsize=1.5)
        payload=doc.tobytes()
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1)
    q,=[q for q in result.quantities if q.family=="ceiling_lining"]
    assert q.value==6.307, result.not_published
    proof=q.metadata["source_flat_feature_lining"]
    assert proof["host_net_m2"]==4.771
    assert proof["feature_horizontal_m2"]==.72
    assert proof["feature_vertical_m2"]==.72
    assert q.metadata["source_flat_feature_lining_id"] in q.evidence_ids
    assert len(result.quantities)==len(result.customer_rows)==2



def test_explicit_skylight_shaft_and_hatch_void_are_sealed_without_guessing():
    import fitz
    from test_source_chain_bounded_room_shadow import sheet,PT
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    for label,expected in [
        ("SKYLIGHT 1200 X 600 MM LINED SHAFT DEPTH 200 MM",5.587),
        ("ACCESS HATCH 1200 X 600 MM CEILING OPENING",4.867),
    ]:
        with fitz.open(stream=sheet(),filetype="pdf") as doc:
            p=doc[0];x,y=128.,128.
            p.draw_rect(fitz.Rect(x,y,x+1200*PT,y+600*PT),color=(0,0,0),width=.1)
            p.insert_text((x+1,y+5),label,fontsize=1.1)
            payload=doc.tobytes()
        result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1)
        q,=[q for q in result.quantities if q.family=="ceiling_lining"]
        assert q.value==expected
        assert q.metadata["source_flat_feature_lining_id"] in q.evidence_ids
        assert len(result.customer_rows)==2


@pytest.mark.parametrize("label,duplicate,width", [
    ("COFFER 1200 X 600 MM", False, 1200),
    ("COFFER 1200 X 600 MM DEPTH 200 MM", True, 1200),
    ("COFFER 1200 X 600 MM DEPTH 200 MM", False, 1250),
    ("ACCESS HATCH 1200 X 600 MM", False, 1200),
    ("SKYLIGHT 1200 X 600 MM DEPTH 200 MM", False, 1200),
])
def test_unresolved_feature_cannot_publish_undifferentiated_gross_ceiling(label, duplicate, width):
    from test_source_chain_bounded_room_shadow import sheet, PT
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    from pb_customer_output_verification import verify_sealed_customer_output
    with fitz.open(stream=sheet(), filetype="pdf") as doc:
        page=doc[0]; x,y=128.,128.
        rect=fitz.Rect(x,y,x+width*PT,y+600*PT)
        page.draw_rect(rect,color=(0,0,0),width=.1)
        if duplicate:
            page.draw_rect(rect,color=(0,0,0),width=.1)
        page.insert_text((x+1,y+5),label,fontsize=1.1)
        payload=doc.tobytes()
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1)
    assert len(result.quantities)==1
    assert result.quantities[0].family=="floor_area"
    assert len(result.customer_rows)==1
    review, = [r["source_ceiling_review"] for r in result.not_published
               if r["reason"]=="native_ceiling_feature_present_but_composition_unresolved"]
    assert review["gross_host_with_allowance_m2"]==5.587
    assert review["feature_mentions"] and not review["measurement_authorized"]
    assert not review["commercial_publishable"]
    verify_sealed_customer_output(result.sealed_run, result.customer_rows)
    # Gross host independently seals without inserting a new billable/net row
    # or changing the signed regular quantity roster.
    from pb_source_closed_run_export import sealed_source_closed_run_from_dict
    from pb_auto_geometry_v1219 import _physical_gross_ceiling_reference_rows, TAKEOFF_ROW_FIELDS
    assert review["gross_reference_authenticated"]
    row=review["gross_reference_row"]
    run=sealed_source_closed_run_from_dict(review["gross_reference_seal"])
    assert verify_sealed_customer_output(run,(row,)).verified_quantity_ids==(row["quantity_id"],)
    assert row["quantity_family"]=="ceiling_gross_area" and row["quantity"]==5.587
    assert row["inclusion_status"]=="EXCLUSION" and row["row_role"]=="reference_only"
    item={"source_ceiling_review":review}
    refs=_physical_gross_ceiling_reference_rows((item,),workspace_id=1,source_sha256=review["source_sha256"])
    mapped,=[dict(zip(TAKEOFF_ROW_FIELDS,r)) for r in refs]
    assert mapped["quantity"]==5.587 and mapped["inclusion_status"]=="EXCLUSION"
    assert mapped["row_role"]=="reference_only"
    import copy
    corrupted=copy.deepcopy(item)
    corrupted["source_ceiling_review"]["gross_reference_row"]["quantity"]=99.
    with pytest.raises((ValueError,RuntimeError)):
        _physical_gross_ceiling_reference_rows((corrupted,),workspace_id=1,source_sha256=review["source_sha256"])


def test_unrelated_native_feature_note_outside_host_does_not_block_plain_ceiling():
    from test_source_chain_bounded_room_shadow import sheet
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    with fitz.open(stream=sheet(),filetype="pdf") as doc:
        doc[0].insert_text((350,250),"ACCESS HATCH",fontsize=6)
        payload=doc.tobytes()
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1)
    q,=[q for q in result.quantities if q.family=="ceiling_lining"]
    assert q.value==5.587
    assert not any(r["reason"]=="native_ceiling_feature_present_but_composition_unresolved"
                   for r in result.not_published)


def test_reentrant_room_feature_scope_does_not_consume_label_in_missing_corner():
    from types import SimpleNamespace
    from pb_live_ceiling_feature_source_review import chain_room_has_native_feature_mention
    room=SimpleNamespace(rect_pdf_pts=(0,0,100,100),parts=((0,0,100,40),(0,40,40,100)))
    def label(x,y):
        return [(x,y,x+10,y+4,"SKYLIGHT",0,0,0)]
    assert not chain_room_has_native_feature_mention(label(60,60),room)
    assert chain_room_has_native_feature_mention(label(10,60),room)
    assert chain_room_has_native_feature_mention(label(35,60),room)


@pytest.mark.parametrize("label,duplicate,width", [
    ("COFFER 1200 X 600 MM", False, 1200),
    ("COFFER 1200 X 600 MM DEPTH 200 MM", True, 1200),
    ("COFFER 1200 X 600 MM DEPTH 200 MM", False, 1250),
    ("ACCESS HATCH 1200 X 600 MM", False, 1200),
    ("SKYLIGHT 1200 X 600 MM DEPTH 200 MM", False, 1200),
])
def test_unresolved_feature_cannot_publish_undifferentiated_gross_ceiling(label, duplicate, width):
    from test_source_chain_bounded_room_shadow import sheet, PT
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    from pb_customer_output_verification import verify_sealed_customer_output
    with fitz.open(stream=sheet(), filetype="pdf") as doc:
        page=doc[0]; x,y=128.,128.
        rect=fitz.Rect(x,y,x+width*PT,y+600*PT)
        page.draw_rect(rect,color=(0,0,0),width=.1)
        if duplicate:
            page.draw_rect(rect,color=(0,0,0),width=.1)
        page.insert_text((x+1,y+5),label,fontsize=1.1)
        payload=doc.tobytes()
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1)
    assert len(result.quantities)==1
    assert result.quantities[0].family=="floor_area"
    assert len(result.customer_rows)==1
    assert any(r["reason"]=="native_ceiling_feature_present_but_composition_unresolved"
               for r in result.not_published)
    verify_sealed_customer_output(result.sealed_run, result.customer_rows)


def test_unrelated_native_feature_note_outside_host_does_not_block_plain_ceiling():
    from test_source_chain_bounded_room_shadow import sheet
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    with fitz.open(stream=sheet(),filetype="pdf") as doc:
        doc[0].insert_text((350,250),"ACCESS HATCH",fontsize=6)
        payload=doc.tobytes()
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1)
    q,=[q for q in result.quantities if q.family=="ceiling_lining"]
    assert q.value==5.587
    assert not any(r["reason"]=="native_ceiling_feature_present_but_composition_unresolved"
                   for r in result.not_published)


def test_reentrant_room_feature_scope_does_not_consume_label_in_missing_corner():
    from types import SimpleNamespace
    from pb_live_ceiling_feature_source_review import chain_room_has_native_feature_mention
    room=SimpleNamespace(rect_pdf_pts=(0,0,100,100),parts=((0,0,100,40),(0,40,40,100)))
    def label(x,y):
        return [(x,y,x+10,y+4,"SKYLIGHT",0,0,0)]
    assert not chain_room_has_native_feature_mention(label(60,60),room)
    assert chain_room_has_native_feature_mention(label(10,60),room)
    assert chain_room_has_native_feature_mention(label(35,60),room)


@pytest.mark.parametrize("position,expected", [
    ((10, 15), 0.64),    # fully inside the independently figured arm
    ((65, 65), None),    # missing corner, not part of the host
    ((30, 50), None),    # crosses the reentrant boundary
])
def test_compose_features_in_figured_l_shaped_ceiling(position, expected):
    from decimal import Decimal
    from pb_source_chain_bounded_room_shadow import ChainRoom, STATUS_RESOLVED
    from pb_live_ceiling_feature_source_review import compose_documented_flat_chain_features
    with fitz.open() as doc:
        p = doc.new_page(width=200,height=200)
        p.insert_text((5,9),"[FLAT CEILING]",fontsize=2)
        x,y=position
        p.draw_rect(fitz.Rect(x,y,x+20,y+20),color=(0,0,0),width=.1)
        p.insert_text((x+1,y+5),"COFFER 200 X 200 MM DEPTH 100 MM",fontsize=.8)
        words=p.get_text("words")
        from pb_source_chain_bounded_room_shadow import room_tags
        tag,tag_box=room_tags(words)[0]
        room=ChainRoom(STATUS_RESOLVED,"printed_chain_l_shape_bounded_by_walls",
            tag,tag_box,(0,0,100,100),1000,1000,Decimal("0.6400"),
            figure_boxes=((1,110,2,111),(3,110,4,111),(5,110,6,111),
                          (7,110,8,111),(9,110,10,111)),
            parts=((0,0,100,40),(0,40,40,100)))
        result=compose_documented_flat_chain_features(page=p,words=words,room=room,
            source_sha256="a"*64,page_no=1,metric_id="metric")
        if expected is None:
            assert result is None
        else:
            assert result is not None
            area,proof,_=result
            assert area==pytest.approx(expected+.08)
            assert proof["host_parts"]==room.parts
            assert proof["host_net_m2"]==pytest.approx(.60)
            assert proof["feature_horizontal_m2"]==pytest.approx(.04)
            assert proof["feature_vertical_m2"]==pytest.approx(.08)
            from dataclasses import replace
            assert compose_documented_flat_chain_features(page=p,words=words,
                room=replace(room,area_m2=Decimal("0.6500")),source_sha256="a"*64,
                page_no=1,metric_id="metric") is None


def test_explicit_unlined_skylight_deducts_opening_without_assuming_shaft():
    from test_source_chain_bounded_room_shadow import sheet, PT
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    with fitz.open(stream=sheet(),filetype="pdf") as doc:
        page=doc[0];x,y=128.,128.
        page.draw_rect(fitz.Rect(x,y,x+1200*PT,y+600*PT),color=(0,0,0),width=.1)
        page.insert_text((x+1,y+5),"SKYLIGHT 1200 X 600 MM UNLINED OPENING",fontsize=1.1)
        payload=doc.tobytes()
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1)
    q,=[q for q in result.quantities if q.family=="ceiling_lining"]
    assert q.value==4.867
    proof=q.metadata["source_flat_feature_lining"]
    assert proof["feature_vertical_m2"]==0
    assert proof["feature_horizontal_m2"]==0
    assert q.metadata["source_flat_feature_lining_id"] in q.evidence_ids
    assert not read("SKYLIGHT 1200 X 600 MM UNLINED OPENING DEPTH 200 MM")[0]
    assert not read("COFFER 1200 X 600 MM UNLINED OPENING")[0]
    assert not read("SKYLIGHT 1200 X 600 MM")[0]
