import numpy as np
import pb_source_chain_bounded_room_shadow as C


def test_periodic_light_hatch_removes_only_original_narrow_light_rows():
    g=np.full((140,140),255,dtype=np.uint8)
    for y in range(20,120,10):
        g[y,15:125]=160
    g[15:125,65:69]=25
    g[44:47,15:125]=160 # competing wide nonperiodic ink: fail closed
    before=g.copy()
    assert not C._remove_periodic_light_finish_hatch(g,1,(0,0,140,140),8)
    assert np.array_equal(g,before)
    g[44:47,15:125]=255
    g[15:125,65:69]=25
    assert C._remove_periodic_light_finish_hatch(g,1,(0,0,140,140),8)
    assert np.all(g[15:125,65:69]==25)
    assert np.all(g[20,15:65]==255)


def test_printed_area_requires_explicit_unique_square_metre_annotation():
    words=[(10,10,20,15,"12.64",0,0,0),(21,10,25,15,"m²",0,0,1)]
    assert str(C._printed_room_area(words,(0,0,100,100))[0])=="12.64"
    assert C._printed_room_area(words[:1],(0,0,100,100)) is None
    assert C._printed_room_area(words+[(10,20,20,25,"9.1",1,0,0),(21,20,25,25,"m²",1,0,1)],(0,0,100,100)) is None


def test_original_lot16_recovers_exact_bedroom_and_preserves_previous_rooms():
    import os,hashlib
    from pathlib import Path
    import fitz,pytest
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    path=Path(os.environ.get("PLANREADER_LOT16_ORIGINAL_PDF","documents/sources/1. Construction Plans - Lot 16 Power (REV E).pdf"))
    if not path.is_file():
        if "PLANREADER_LOT16_ORIGINAL_PDF" in os.environ:
            pytest.fail("explicit original source missing")
        pytest.skip("original private source unavailable")
    payload=path.read_bytes()
    assert hashlib.sha256(payload).hexdigest()=="10109b4b6e85e6e27af81f6399ce4b92abfdba80f87dc69dd5887bd6f3a65844"
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1,
                                       room_page_indices=(2,),pitch_page_indices=(6,))
    bed=[q for q in result.quantities if q.metadata["location"]=="BED 1"]
    assert len(bed)==2
    floor,=[q for q in bed if q.family=="floor_finish_area"]
    assert floor.value==12.636 and floor.metadata["finish_code"]=="VINYL"
    assert floor.metadata["source_finish_hatch_recovery_id"] in floor.evidence_ids
    assert floor.metadata["source_finish_hatch_recovery"]["printed_area_boxes"]
    assert sorted((q.metadata["location"],q.value) for q in result.quantities
        if q.family=="ceiling_lining" and q.metadata["location"]!="BED 1")==[
            ("ENS",7.471),("GARAGE",39.732),("WIR",3.083)]



def test_original_independent_floor_recovery_does_not_copy_ceiling_profile():
    import os,hashlib
    from pathlib import Path
    import pytest
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    path=Path(os.environ.get("PLANREADER_LOT16_ORIGINAL_PDF","documents/sources/1. Construction Plans - Lot 16 Power (REV E).pdf"))
    if not path.is_file():
        if "PLANREADER_LOT16_ORIGINAL_PDF" in os.environ:
            pytest.fail("explicit original source missing")
        pytest.skip("original private source unavailable")
    payload=path.read_bytes()
    assert hashlib.sha256(payload).hexdigest()=="10109b4b6e85e6e27af81f6399ce4b92abfdba80f87dc69dd5887bd6f3a65844"
    r=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1,
                                 room_page_indices=(2,),pitch_page_indices=(6,))
    rows=[q for q in r.quantities if q.metadata["location"] in ("BED 2","BED 3")]
    assert sorted((q.metadata["location"],q.family,q.value) for q in rows)==[
        ("BED 2","floor_finish_area",11.88),("BED 3","floor_finish_area",11.7)]
    assert all(q.metadata["finish_code"]=="VINYL" for q in rows)
    assert all(q.metadata["source_finish_hatch_recovery_id"] in q.evidence_ids for q in rows)
