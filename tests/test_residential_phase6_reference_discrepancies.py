from copy import deepcopy

import fitz
import pytest

from tools.review_residential_reference_discrepancies import audit_page, review_pdf_report


def _figure(ident, value, a, b):
    return {"observation_id": ident, "value_mm": value, "endpoints": [a,b],
            "small_figure":False,"companion_page_index":None}


def _refs(figure):
    a,b = figure["endpoints"]
    direction=[0,1] if a[1]==b[1] else [1,0]
    key=figure["observation_id"]
    return [{"line_id":f"{key}-{i}","point":p,"direction":direction,
             "observation_ids":[key],"status":"PROJECTED_UNAUTHENTICATED"}
            for i,p in enumerate((a,b))]


def _fixture():
    # 4000 x 3000 reference rectangle; raw face sits 0.5 pt inward.
    r={"region_id":"r1","display_name":"BED","role":"named_region",
       "polygon_pdf_pts":[[20.5,20.5],[119.5,20.5],[119.5,94.5],[20.5,94.5]],
       "interior_hole_rings_pdf_pts":[]}
    result={"source_sha256":"a"*64,"page_index":0,"wall_inventory_sha256":"b"*64,
            "status":"CANDIDATE","quantity_authorized":False,"commercial_publishable":False,
            "regions":[r]}
    figures=[_figure("h",4000,[20,10],[120,10]),_figure("v",3000,[10,20],[10,95])]
    stage={"scale":{"status":"CONSENSUS","mm_per_pt":40.},
           "figures":figures,"reference_lines":[r for f in figures for r in _refs(f)]}
    return result,stage


def test_exact_printed_area_and_independent_rectangle_comparison():
    result,stage=_fixture()
    before=deepcopy((result,stage))
    with fitz.open() as doc:
        p=doc.new_page(width=200,height=200)
        p.insert_text((50,60),"12.00 m²",fontsize=8)
        p.insert_text((130,150),"99.1 m²",fontsize=8)
        out=audit_page(p,result,stage)
    r=out["regions"][0]
    assert r["rectangle_reference_candidate_m2"]==12.
    assert r["unique_printed_area_m2"]==12.
    assert r["raw_candidate_m2"]==11.7216
    assert r["printed_area_delta_m2"]==-.2784
    assert r["span_candidates_x"][0]["envelope_inset_mm"]==[20.,20.]
    assert len(out["unbound_printed_area_claims"])==1
    assert not out["quantity_authorized"] and not r["physical_boundary_authenticated"]
    assert (result,stage)==before


def test_dimension_with_unmatched_hash_internal_chain_and_companion_cannot_authorize():
    result,stage=_fixture()
    # Remove the second reference for width. An unrelated 4040-style
    # outer span with the wrong endpoints, internal rail and foreign sheet
    # must never substitute for it.
    stage["reference_lines"].remove(stage["reference_lines"][1])
    extras=[_figure("outside",4040,[18,10],[119,10]),
            _figure("inside",4000,[20,50],[120,50]),
            dict(_figure("foreign",4000,[20,10],[120,10]),companion_page_index=2)]
    stage["figures"]+=extras
    stage["reference_lines"] += [r for f in extras for r in _refs(f)]
    with fitz.open() as doc:
        r=audit_page(doc.new_page(),result,stage)["regions"][0]
    assert r["span_candidates_x"]==[]
    assert r["rectangle_reference_candidate_m2"] is None


def test_l_shape_and_holes_are_not_replaced_by_rectangle():
    result,stage=_fixture()
    row=result["regions"][0]
    row["polygon_pdf_pts"]=[[20.5,20.5],[119.5,20.5],[119.5,60],[70,60],[70,94.5],[20.5,94.5]]
    with fitz.open() as doc:
        p=doc.new_page()
        rr=audit_page(p,result,stage)["regions"][0]
        assert rr["rectangle_review_status"]=="ABSTAIN_NON_RECTANGULAR_OR_HOLES"
        row["polygon_pdf_pts"]=_fixture()[0]["regions"][0]["polygon_pdf_pts"]
        row["interior_hole_rings_pdf_pts"]=[[[25,25],[30,25],[30,30],[25,30]]]
        rr=audit_page(p,result,stage)["regions"][0]
        assert rr["rectangle_reference_candidate_m2"] is None


def test_repeated_rails_agree_or_competing_dimensions_abstain():
    result,stage=_fixture()
    duplicate=_figure("h2",4000,[20,5],[120,5])
    stage["figures"].append(duplicate);stage["reference_lines"]+=_refs(duplicate)
    with fitz.open() as doc:
        p=doc.new_page()
        assert audit_page(p,result,stage)["regions"][0]["rectangle_reference_candidate_m2"]==12.
        competitor=_figure("h3",4020,[19.75,2],[120.25,2])
        stage["figures"].append(competitor);stage["reference_lines"]+=_refs(competitor)
        assert audit_page(p,result,stage)["regions"][0]["rectangle_reference_candidate_m2"] is None


def test_conflicting_printed_area_claims_not_scored_and_source_mismatch_rejected(tmp_path):
    result,stage=_fixture()
    with fitz.open() as doc:
        p=doc.new_page()
        p.insert_text((40,40),"12.0 m²",fontsize=8)
        p.insert_text((40,60),"12.2 m²",fontsize=8)
        r=audit_page(p,result,stage)["regions"][0]
        assert len(r["printed_area_claims"])==2
        assert r["unique_printed_area_m2"] is None
        f=tmp_path/"test.pdf";doc.save(f)
    with pytest.raises(ValueError,match="identity_mismatch"):
        review_pdf_report(f,{"source_sha256":"a"*64,"quantity_authorized":False})
