from types import SimpleNamespace
from shapely.geometry import box
import pb_source_historical_wall_recovery_review as review


def test_review_keeps_native_lineage_and_separates_speculative_jamb_support(monkeypatch):
    rows = [{} for _ in range(9)]
    def strip(*ids):
        return SimpleNamespace(native_path_indices=lambda: ids, polygon=box(0,0,10,2))
    pair, merged, a, b = strip(1,2), strip(3,4), strip(5,6), strip(7,8)
    monkeypatch.setattr(review, "_clip_drawing_items", lambda r,v:r)
    monkeypatch.setattr(review, "_entry_primitive_count", lambda r:9)
    monkeypatch.setattr(review, "collect_source_black_segmented_door_swings", lambda r:())
    monkeypatch.setattr(review, "_collect_stroke_pair_strips", lambda r:[pair])
    monkeypatch.setattr(review, "_collect_merged_collinear_dark_face_strips", lambda r:[merged])
    monkeypatch.setattr(review, "_collect_door_jamb_return_strips",
                        lambda r,w,hosts: [a,b] if len(hosts)==2 else [a])
    out=review.review_scoped_historical_wall_candidates(rows,viewport=(0,0,20,20))
    assert out["merged_face_candidates"][0]["native_path_indices"] == [3,4]
    assert out["independent_paired_jamb_candidate_count"] == 1
    assert [r["independent_paired_jamb_support"] for r in out["door_jamb_candidates"]] == [True,False]
    assert all(not r["physical_wall_authenticated"] and not r["measurement_authorized"]
               for r in out["merged_face_candidates"]+out["door_jamb_candidates"])


def test_review_cap_and_original_digest_fail_closed(monkeypatch):
    monkeypatch.setattr(review, "_entry_primitive_count", lambda r:20001)
    assert review.review_scoped_historical_wall_candidates([],viewport=(0,0,20,20)) is None
    result=review.recover_historical_wall_candidate_review(b"x", [],source_sha256="a"*64,page_index=0)
    assert result["status"] == "ABSTAINED"
    assert not result["applies_to_canonical_barriers"]
