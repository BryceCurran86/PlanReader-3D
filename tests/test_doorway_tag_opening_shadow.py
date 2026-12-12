"""Shadow door instances from a schedule tag printed in a doorway between two named rooms."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from types import SimpleNamespace

from pb_doorway_tag_opening_shadow import bind_door_tags, sheet_ratio
from pb_migration_contracts import EvidenceResolutionStatus as S

RATIO = 17.6  # mm per point


@dataclass(frozen=True)
class Closure:
    closure_id: str
    horizontal: bool
    band: tuple
    gap_interval: tuple


def ring(record_id, name, closures, status=S.CANDIDATE):
    return SimpleNamespace(record_id=record_id, room_names=(name,), bounding_closure_ids=tuple(closures),
                           status=status, ring_bbox_pdf_pts=(1000.0, 1000.0, 1100.0, 1100.0))


def entry(mark, width=920, height=2040):
    return SimpleNamespace(type_mark=mark, width_mm=width, height_mm=height, dimension_basis="leaf")


def door(closure_id="c1", x0=100.0, y=200.0, width_mm=920.0):
    return Closure(closure_id, True, (y, y + 1.2), (x0, x0 + width_mm / RATIO))


def tag(text, x, y):
    return (text, (x - 6.0, y - 8.0, x + 6.0, y + 8.0))


def scene(dx=0.0, dy=0.0):
    closure = door(x0=100.0 + dx, y=200.0 + dy)
    rings = [ring("r_wc", "WC & SHOWER", ["c1"]), ring("r_air", "AIRLOCK", ["c1"])]
    return [tag("D07", 126.0 + dx, 200.6 + dy)], [closure], rings, [entry("D07")]


def bind(tags, closures, rings, schedule, ratio=RATIO):
    return bind_door_tags(tags, closures, rings, schedule, mm_per_point=ratio, source_sha256="s", page_index=6)


def test_tag_in_doorway_between_two_rooms_takes_the_scheduled_size():
    (record,) = bind(*scene())
    assert record.status is S.CANDIDATE
    assert record.room_names == ("AIRLOCK", "WC & SHOWER")
    assert (record.width_mm, record.height_mm) == (920.0, 2040.0)
    assert abs(record.gap_mm - 920.0) < 1.0
    assert record.diagnostic_only and not record.takeoff_eligible and not record.commercial_projection_allowed


def test_both_faces_of_one_doorway_are_one_doorway():
    tags, closures, rings, schedule = scene()
    closures = closures + [Closure("c2", True, (205.0, 206.2), (100.0, 100.0 + 918 / RATIO))]
    rings = [ring("r_wc", "WC & SHOWER", ["c1"]), ring("r_air", "AIRLOCK", ["c2"])]
    (record,) = bind(tags, closures, rings, schedule)
    assert record.status is S.CANDIDATE


def test_tag_away_from_every_doorway_abstains():
    tags, closures, rings, schedule = scene()
    (record,) = bind([tag("D07", 400.0, 400.0)], closures, rings, schedule)
    assert (record.status, record.reason_code) == (S.ABSTAINED, "door_tag_not_in_one_doorway")


def test_tag_on_two_different_doorways_abstains():
    tags, closures, rings, schedule = scene()
    crossing = Closure("c9", False, (125.4, 126.6), (190.0, 240.0))
    (record,) = bind(tags, closures + [crossing], rings, schedule)
    assert record.reason_code == "door_tag_not_in_one_doorway"


def test_doorway_of_one_room_binds_to_it_and_three_rooms_abstain():
    tags, closures, rings, schedule = scene()
    (one,) = bind(tags, closures, rings[:1], schedule)
    assert (one.status, one.room_names) == (S.CANDIDATE, ("WC & SHOWER",))
    (none,) = bind(tags, closures, [], schedule)
    (three,) = bind(tags, closures, rings + [ring("r_x", "LAUNDRY", ["c1"])], schedule)
    assert none.reason_code == three.reason_code == "doorway_closes_no_named_room_or_more_than_two"


def test_unnamed_or_unresolved_ring_does_not_count():
    tags, closures, rings, schedule = scene()
    rings = [ring("r_air", "AIRLOCK", ["c1"], status=S.ABSTAINED)]
    (record,) = bind(tags, closures, rings, schedule)
    assert record.reason_code == "doorway_closes_no_named_room_or_more_than_two"


def test_mark_scheduled_twice_or_without_a_height_abstains():
    tags, closures, rings, _ = scene()
    (twice,) = bind(tags, closures, rings, [entry("D07"), entry("D07", 820)])
    (no_height,) = bind(tags, closures, rings, [entry("D07", height=None)])
    assert twice.reason_code == no_height.reason_code == "door_mark_not_scheduled_once_with_width_and_height"


def test_doorway_narrower_than_the_scheduled_door_conflicts():
    tags, closures, rings, _ = scene()
    (record,) = bind(tags, closures, rings, [entry("D07", width=1200)])
    assert (record.status, record.reason_code) == (S.CONFLICT, "doorway_gap_disagrees_with_scheduled_width")


def test_no_proven_sheet_ratio_abstains():
    (record,) = bind(*scene(), ratio=None)
    assert record.reason_code == "sheet_ratio_unproven"


def test_two_tags_in_one_doorway_keep_neither():
    tags, closures, rings, schedule = scene()
    tags = tags + [tag("D08", 140.0, 200.6)]
    records = bind(tags, closures, rings, schedule + [entry("D08")])
    assert {r.status for r in records} == {S.CONFLICT}


def test_translation_and_input_order_do_not_change_the_result():
    base = bind(*scene())
    moved = bind(*scene(dx=333.0, dy=-41.0))
    assert [(r.status, r.room_names, r.width_mm) for r in base] == [(r.status, r.room_names, r.width_mm)
                                                                    for r in moved]
    tags, closures, rings, schedule = scene()
    assert bind(tags, closures[::-1], rings[::-1], schedule[::-1]) == base


def test_replay_is_stable_and_inputs_are_not_mutated():
    tags, closures, rings, schedule = scene()
    snapshot = copy.deepcopy((tags, closures, [vars(r) for r in rings], [vars(e) for e in schedule]))
    first = bind(tags, closures, rings, schedule)
    assert bind(tags, closures, rings, schedule) == first
    assert (tags, closures, [vars(r) for r in rings], [vars(e) for e in schedule]) == snapshot


def test_sheet_ratio_needs_agreeing_chain_figures():
    ok = [SimpleNamespace(status=S.CANDIDATE, chain_mm_per_point=17.62),
          SimpleNamespace(status=S.CANDIDATE, chain_mm_per_point=17.64),
          SimpleNamespace(status=S.ABSTAINED, chain_mm_per_point=40.0)]
    assert abs(sheet_ratio(ok) - 17.63) < 1e-9
    assert sheet_ratio(ok + [SimpleNamespace(status=S.CANDIDATE, chain_mm_per_point=18.5)]) is None
    assert sheet_ratio([]) is None


def test_frame_trace_wider_than_the_leaf_is_the_same_doorway():
    tags, closures, rings, schedule = scene()
    frame = Closure("c1f", True, (200.2, 201.4), (98.0, 98.0 + 1040 / RATIO))
    (record,) = bind(tags, closures + [frame], rings, schedule)
    assert record.status is S.CANDIDATE
    too_wide = Closure("c1w", True, (200.2, 201.4), (95.0, 95.0 + 1200 / RATIO))
    (wide,) = bind(tags, closures + [too_wide], rings, schedule)
    assert wide.status is not S.CANDIDATE


def test_doorway_against_one_named_room_face_binds_to_that_room():
    # the room's ring is closed by the leaf drawn shut; the doorway closure lies 1.3 pt outside its end face
    room_box = (0.0, 150.0, 98.7, 260.0)
    closure = Closure("c_end", False, (100.0, 101.2), (180.0, 180.0 + 920 / RATIO))
    rings = [SimpleNamespace(record_id="r_air", room_names=("AIRLOCK",), bounding_closure_ids=("other",),
                             status=S.CANDIDATE, ring_bbox_pdf_pts=room_box)]
    (record,) = bind([tag("D03", 104.0, 200.0)], [closure], rings, [entry("D03")])
    assert (record.status, record.reason_code, record.room_names) == (
        S.CANDIDATE, "door_tag_in_doorway_against_named_room_face", ("AIRLOCK",))
    far = Closure("c_far", False, (110.0, 111.2), (180.0, 180.0 + 920 / RATIO))
    (away,) = bind([tag("D03", 113.0, 200.0)], [far], rings, [entry("D03")])
    assert away.status is S.ABSTAINED
    twin = SimpleNamespace(record_id="r_x", room_names=("STORE",), bounding_closure_ids=(), status=S.CANDIDATE,
                           ring_bbox_pdf_pts=(102.5, 150.0, 200.0, 260.0))
    (both,) = bind([tag("D03", 104.0, 200.0)], [closure], rings + [twin], [entry("D03")])
    assert both.status is S.ABSTAINED
