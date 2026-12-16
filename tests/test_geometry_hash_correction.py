from dataclasses import replace

import fitz
from shapely.geometry import box

from pb_geometry_hash_correction import reconstruct_hash_geometry
from pb_geometry_only_engine import render_hash_markout
from pb_next_wall_ring_preview import _LayeredPieces, _Strip, _form_layered_rooms
from pb_user_assisted_review_topology import BarrierRecorder, _piece_key


def fixture():
    bounds = [(0,0,10,200), (0,0,220,10), (210,0,220,200),
              (0,190,220,200), (100,10,109,190)]
    strips = tuple(_Strip(i, *b, box(*b)) for i,b in enumerate(bounds))
    pieces = _LayeredPieces(source_sha256="a"*64, page_index=0, strips=strips,
                            other_fills=(), closures=(), closure_rects=(), unresolved=(),
                            domain=box(-20,-20,240,220), gap_count=0, unsupported=0,
                            unplaced_swings=0, ambiguous_swings=0)
    recorder = BarrierRecorder()
    original, _ = _form_layered_rooms(pieces, recorder)
    keys = [str(_piece_key(s.path_index,s.polygon)) for s in strips]
    stage = {"status": "CANDIDATE", "scale": {"status": "CONSENSUS", "mm_per_pt": 10},
             "figures": [{"observation_id": "dim", "endpoints": [[0,-15],[100,-15]],
                          "value_mm": 1010}],
             "reference_lines": [
                 {"status": "FACE_BOUND", "observation_ids": ["dim"],
                  "bound_strip_keys": [keys[0]], "direction": [0,1], "point": [0,-15],
                  "line_id": "a", "outer_bound": True},
                 {"status": "FACE_BOUND", "observation_ids": ["dim"],
                  "bound_strip_keys": [keys[4]], "direction": [0,1], "point": [100,-15],
                  "line_id": "b"}]}
    return pieces, recorder, original, stage, keys


def test_hash_shift_reforms_rooms_through_real_canonical_builder():
    pieces, recorder, original, stage, keys = fixture()
    outer = ((0,0),(220,0),(220,200),(0,200))
    result = reconstruct_hash_geometry(stage, original, recorder, outer,
                                        lambda hook: _form_layered_rooms(pieces, hook)[0])
    assert result["status"] == "CANDIDATE", result
    assert result["translations_mm"] == {keys[4]: 10}
    assert result["source_trace_unchanged"] and not result["takeoff_eligible"]
    assert len(result["rooms"]) == 2
    assert all(r["source_room_id"] != r["corrected_candidate_id"] for r in result["rooms"])
    assert sorted(round(max(p[0] for p in r["polygon_pdf_pts"]), 3)
                  for r in result["rooms"]) == [101, 210]
    assert pieces.strips[4].polygon.bounds == (100,10,109,190)
    assert recorder.strips[_piece_key(4,pieces.strips[4].polygon)].bounds == (100,10,109,190)
    frame = dict(native_width=240, native_height=220, rotation=0)
    png = render_hash_markout(dict(native_page_frame=frame, openings=[]), result)
    assert png.startswith(b"\x89PNG")


def test_unregistered_hash_and_unresolved_gap_do_not_change_geometry():
    pieces, recorder, original, stage, keys = fixture()
    outer = ((0,0),(220,0),(220,200),(0,200))
    def no_rerun(_):
        raise AssertionError("unsafe correction reached room builder")
    stage["figures"][0]["companion_page_index"] = 2
    assert reconstruct_hash_geometry(stage, original, recorder, outer,
                                     no_rerun)["status"] == "ABSTAINED"
    del stage["figures"][0]["companion_page_index"]
    assert reconstruct_hash_geometry(stage, replace(original, unresolved_gap_count=1),
                                     recorder, outer, no_rerun)["status"] == "ABSTAINED"


def test_registered_companion_hash_uses_same_wall_solver():
    pieces, recorder, original, stage, keys = fixture()
    stage["figures"][0]["companion_page_index"] = 2
    stage["companion_registrations"] = [{"companion_page_index": 2, "status": "REGISTERED",
                                          "linework": {"corroborated": True}}]
    for ref in stage["reference_lines"]:
        ref["companion_page_indices"] = [2]
    result = reconstruct_hash_geometry(stage, original, recorder,
                    ((0,0),(220,0),(220,200),(0,200)),
                    lambda hook: _form_layered_rooms(pieces, hook)[0])
    assert result["status"] == "CANDIDATE", result
    assert result["translations_mm"] == {keys[4]: 10}
