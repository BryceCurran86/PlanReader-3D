import numpy as np
from pb_drawn_opening_symbol_shadow import _closed_leaf_source
from pb_physical_opening_authority import _RasterDoorSwingSolution


def test_closed_leaf_uses_source_hinge_face_and_rejects_competing_swing(monkeypatch):
    import pb_physical_opening_authority as A
    dark=np.ones((300,300),dtype=bool)
    mask=np.zeros_like(dark)
    k=300/72
    def solution(mask,pair,**kw):
        assert kw["dpi"]==300
        return (_RasterDoorSwingSolution("low",pair.gap_x0,1,pair.row1,1,100,100,.9,.9),)
    monkeypatch.setattr(A,"_raster_door_swing_solutions",solution)
    gap=(10.,20.,40.,24.)
    line,proof=_closed_leaf_source(dark,mask,k,"horizontal",gap)
    assert line[0][0]==10 and line[1][0]==40
    assert abs(line[0][1]-24)<.3
    assert line[0][1]==line[1][1] and line[0][1]!=22
    assert proof["arc_coverage"]==.9
    monkeypatch.setattr(A,"_raster_door_swing_solutions",lambda *a,**kw:())
    assert _closed_leaf_source(dark,mask,k,"horizontal",gap)==((),None)



def test_cavity_leaf_requires_two_capped_rails_and_continuous_original_pocket():
    import numpy as np
    from pb_drawn_opening_symbol_shadow import _closed_cavity_leaf_source
    dark=np.zeros((160,260),dtype=bool)
    mask=np.zeros_like(dark)
    # opening x=50..150, wall rows=60..76, leaf at rows 64/69.
    dark[60:76,:50]=True;dark[60:76,150:]=True
    mask[60:76,:50]=True;mask[60:76,150:]=True
    dark[64,100:]=True;dark[69,100:]=True
    dark[65:69,101:]=False;dark[64:70,100]=True
    line,proof=_closed_cavity_leaf_source(dark,mask,1.,"horizontal",(50.,60.,150.,76.),100.,8.)
    assert line==((50.,66.5),(150.,66.5)) and proof["pocket_end"]=="high"
    assert proof["leaf_thickness_mm"]==40.
    no_cap=dark.copy();no_cap[65:69,100]=False
    assert _closed_cavity_leaf_source(no_cap,mask,1.,"horizontal",(50.,60.,150.,76.),100.,8.)==((),None)
    no_slot=dark.copy();no_slot[65:69,150:]=True
    assert _closed_cavity_leaf_source(no_slot,mask,1.,"horizontal",(50.,60.,150.,76.),100.,8.)==((),None)



def test_original_lot16_resolved_hinges_and_cavity_have_unique_source_leaf_lines():
    import hashlib,os
    from pathlib import Path
    import fitz,pytest
    from pb_drawn_opening_symbol_shadow import find_drawn_openings
    from pb_cursor_missing_measurement_recovery_shadow import recover_missing_measurements_for_commercial
    path=Path(os.environ.get("PLANREADER_LOT16_ORIGINAL_PDF","documents/sources/1. Construction Plans - Lot 16 Power (REV E).pdf"))
    if not path.is_file():
        if "PLANREADER_LOT16_ORIGINAL_PDF" in os.environ:
            pytest.fail("explicit original source missing")
        pytest.skip("original private source unavailable")
    payload=path.read_bytes()
    digest=hashlib.sha256(payload).hexdigest()
    assert digest=="10109b4b6e85e6e27af81f6399ce4b92abfdba80f87dc69dd5887bd6f3a65844"
    with fitz.open(stream=payload,filetype="pdf") as doc:
        doors=[d for d in find_drawn_openings(doc[2]) if d.kind=="door" and d.status=="RESOLVED"]
    assert len(doors)==11
    assert all(d.closed_leaf_line_pdf_pts and d.closed_leaf_source_evidence for d in doors)
    cavity,=[d for d in doors if "CSD" in d.label]
    proof=cavity.closed_leaf_source_evidence
    assert proof["source_kind"]=="paired_capped_cavity_leaf_and_pocket"
    assert proof["leaf_edge_rows_px"]==(1378,1383)
    assert cavity.closed_leaf_line_pdf_pts==((633.36,331.32),(658.32,331.32))
    result=recover_missing_measurements_for_commercial(source_sha256=digest,page_index=2,drawn_openings=doors,
        existing_opening_boxes_pdf_pts=(cavity.opening_box,))
    all_rows=(*result["recoverable_openings"],*result["unresolved_openings"])
    assert len(all_rows)==11 and all(r["closed_leaf_source_evidence_id"] for r in all_rows)
    kept,=[r for r in all_rows if r["label"]==cavity.label]
    assert kept["status"]=="KEPT"
    assert kept["closed_leaf_source_evidence"]["source_sha256"]==digest
    assert not result["commercial_publishable"]
