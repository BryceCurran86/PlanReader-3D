"""Shadow net wall face area of a chain-measured room: perimeter x ceiling height minus its tagged doors."""
from __future__ import annotations

import copy
from types import SimpleNamespace

from pb_chain_room_wall_face_shadow import measure_wall_faces, opening_tags_on_page, outer_area_pt2
from pb_migration_contracts import EvidenceResolutionStatus as S

BOX = (100.0, 100.0, 244.0, 302.5)


def room(width=2536.0, depth=3570.0, outline=None, status=S.CANDIDATE, box=BOX, name="OFFICE"):
    rect = width * depth / 1e6
    return SimpleNamespace(record_id=f"room_{name}_{box[0]}", room_name=name, general_ring_bbox=box, status=status,
                           width_mm=width, depth_mm=depth, rectangle_area_m2=rect,
                           outline_area_m2=rect if outline is None else outline)


def ring(closures=("c1",), box=BOX, name="OFFICE"):
    return SimpleNamespace(record_id=f"ring_{name}_{box[0]}", ring_record_id=f"native_{name}_{box[0]}",
                           ring_bbox_pdf_pts=box, room_names=(name,),
                           bounding_closure_ids=tuple(closures))


def door(mark="D15", rings=("ring_OFFICE_100.0",), closure="c1", status=S.CANDIDATE, at=(170.0, 302.0)):
    x, y = at
    return SimpleNamespace(record_id=f"door_{mark}_{closure}_{x}_{y}", mark=mark,
                           status=status, ring_record_ids=tuple(rings), closure_id=closure,
                           width_mm=920.0, height_mm=2040.0, tag_bbox=(x - 6, y - 8, x + 6, y + 8))


def run(rooms, rings, doors, height=2400.0, tags=()):
    heights = {r.record_id: height for r in rooms}
    return measure_wall_faces(rooms, rings, doors, heights, source_sha256="s", opening_tags=tags)


def test_rectangular_room_with_every_opening_tagged_gets_net_wall_area():
    (face,) = run([room()], [ring()], [door()])
    assert face.status is S.CANDIDATE
    assert face.perimeter_mm == 12212.0
    assert face.gross_area_m2 == 29.3088
    assert face.deduction_m2 == 1.8768
    assert face.net_area_m2 == 27.432
    assert face.door_marks == ("D15",)
    assert face.diagnostic_only and not face.takeoff_eligible and not face.commercial_projection_allowed


def test_doorway_without_a_bound_door_holds_the_room_back():
    (face,) = run([room()], [ring(("c1", "c2"))], [door()])
    assert (face.status, face.reason_code) == (S.ABSTAINED, "room_has_an_opening_without_a_bound_door")
    assert face.unresolved_closure_ids == ("c2",)


def test_unbound_opening_tag_on_the_room_edge_holds_the_room_back():
    window = ("W03", (240.0, 200.0, 252.0, 216.0))
    (face,) = run([room()], [ring()], [door()], tags=[window])
    assert face.reason_code == "room_has_an_opening_without_a_bound_door"
    assert "tag:W03" in face.unresolved_closure_ids
    far = ("W03", (600.0, 600.0, 612.0, 616.0))
    (clear,) = run([room()], [ring()], [door()], tags=[far])
    assert clear.status is S.CANDIDATE


def test_a_door_tag_bound_elsewhere_but_printed_on_this_wall_holds_it_back():
    other = door("D03", rings=("ring_AIRLOCK",), closure="c7", status=S.ABSTAINED, at=(246.0, 200.0))
    (face,) = run([room()], [ring()], [door(), other])
    assert "tag:D03" in face.unresolved_closure_ids


def test_ring_with_no_doorway_holds_back():
    (face,) = run([room()], [ring(())], [])
    assert face.reason_code == "room_ring_closes_no_doorway"


def test_room_not_its_chains_rectangle_or_unmeasured_holds_back():
    (shape,) = run([room(outline=8.0)], [ring()], [door()])
    assert shape.reason_code == "room_not_the_rectangle_of_its_chains"
    (unmeasured,) = run([room(status=S.ABSTAINED)], [ring()], [door()])
    assert unmeasured.reason_code == "room_size_not_measured"


def test_missing_ceiling_height_or_missing_ring_holds_back():
    (no_height,) = run([room()], [ring()], [door()], height=None)
    assert no_height.reason_code == "ceiling_height_not_resolved"
    (no_ring,) = run([room()], [], [door()])
    assert no_ring.reason_code == "room_ring_not_found_once"


def test_translation_and_order_do_not_change_the_result():
    moved_box = tuple(v + 50.0 for v in BOX)
    base = run([room()], [ring()], [door()])
    moved = run([room(box=moved_box)], [ring(box=moved_box)],
                [door(rings=("ring_OFFICE_150.0",), at=(220.0, 352.0))])
    assert [(f.status, f.net_area_m2) for f in base] == [(f.status, f.net_area_m2) for f in moved]
    rooms = [room(), room(box=(400.0, 100.0, 544.0, 302.5), name="PWD")]
    rings = [ring(), ring(box=(400.0, 100.0, 544.0, 302.5), name="PWD")]
    assert run(rooms, rings, [door()]) == run(rooms[::-1], rings[::-1], [door()])


def test_replay_is_stable_and_inputs_are_not_mutated():
    rooms, rings, doors = [room()], [ring()], [door()]
    snapshot = copy.deepcopy([vars(x) for x in (*rooms, *rings, *doors)])
    first = run(rooms, rings, doors)
    assert run(rooms, rings, doors) == first
    assert [vars(x) for x in (*rooms, *rings, *doors)] == snapshot


def test_opening_tags_on_page_reads_marks_only():
    words = [(0, 0, 10, 10, "D07"), (0, 0, 10, 10, "W03"), (0, 0, 10, 10, "OFFICE"), (0, 0, 10, 10, "2400")]
    assert [t for t, _b in opening_tags_on_page(words)] == ["D07", "W03"]


RECT = [(BOX[0], BOX[1]), (BOX[2], BOX[1]), (BOX[2], BOX[3]), (BOX[0], BOX[3])]


def faces(r, tags=(), polygon=RECT):
    return measure_wall_faces([r], [ring()], [door()], {r.record_id: 2400.0}, source_sha256="s", opening_tags=tags,
                              ring_polygons={"ring_OFFICE_100.0": polygon})


def test_holes_inside_the_room_do_not_count_against_its_rectangle():
    fixtures = room(outline=2536 * 3570 / 1e6 * 0.97)
    (by_outer,) = faces(fixtures)
    assert by_outer.status is S.CANDIDATE
    notched = [(BOX[0], BOX[1]), (BOX[2], BOX[1]), (BOX[2], BOX[3] - 40), (BOX[0] + 40, BOX[3] - 40),
               (BOX[0] + 40, BOX[3]), (BOX[0], BOX[3])]
    (record,) = faces(fixtures, polygon=notched)
    assert record.reason_code == "room_not_the_rectangle_of_its_chains"


def test_tag_on_an_inner_partition_line_is_not_a_wall_opening():
    y = 200.0  # a partition slit from the left face into the room
    slit = [(BOX[0], BOX[1]), (BOX[2], BOX[1]), (BOX[2], BOX[3]), (BOX[0], BOX[3]), (BOX[0], y + 1.0),
            (BOX[0] + 60.0, y + 1.0), (BOX[0] + 60.0, y), (BOX[0], y)]
    partition_door = ("D06", (BOX[0] + 66.0, y - 7.0, BOX[0] + 78.0, y + 7.0))
    (record,) = faces(room(), tags=[partition_door], polygon=slit)
    assert record.status is S.CANDIDATE
    loose = ("D06", (BOX[0] + 66.0, y + 40.0, BOX[0] + 78.0, y + 54.0))
    (held,) = faces(room(), tags=[loose], polygon=slit)
    assert held.reason_code == "room_has_an_opening_without_a_bound_door"
    (no_partition,) = faces(room(), tags=[partition_door])
    assert no_partition.reason_code == "room_has_an_opening_without_a_bound_door"


def test_outer_area_is_the_shoelace_area():
    assert outer_area_pt2([(0, 0), (4, 0), (4, 3), (0, 3)]) == 12.0

def test_nonrectangular_native_perimeter_uses_actual_edges_and_exact_door_roster():
    # A U-shaped recess adds real wall length, so the rectangular perimeter
    # would be wrong even though both figured axes and bounds agree.
    box = (100.,100.,200.,200.)
    polygon = [(100.,100.),(200.,100.),(200.,200.),(170.,200.),
               (170.,160.),(130.,160.),(130.,200.),(100.,200.)]
    r=room(width=2000.,depth=2000.,outline=3.36,box=box)
    r.chain_mm_per_point=20.
    r.width_dimension_ids=("horizontal",)
    r.depth_dimension_ids=("vertical",)
    binding=ring(box=box)
    d=door(at=(180.,200.))
    def run_shape(points=polygon, doors=(d,), tags=()):
        return measure_wall_faces([r],[binding],doors,{r.record_id:2400.},
             source_sha256="s",ring_polygons={binding.record_id:points},
             opening_tags=tags)[0]
    face=run_shape()
    assert face.status is S.CANDIDATE
    assert face.perimeter_basis=="orthogonal_native_ring"
    assert face.perimeter_mm==9600.
    assert face.gross_area_m2==23.04
    assert face.door_record_ids==(d.record_id,)
    assert face.net_area_m2==21.1632
    assert run_shape(doors=(d,d)).status is S.ABSTAINED
    # An unbound opening in the notch is outside this physical room.
    assert run_shape(tags=(("D99",(149.,184.,151.,186.)),)).status is S.CANDIDATE
    # A tag near a real reentrant face must still block net publication.
    near = run_shape(tags=(("D99",(132.,184.,134.,186.)),))
    assert near.status is S.ABSTAINED
    assert "tag:D99" in near.unresolved_closure_ids
    diagonal=list(polygon)
    diagonal[4]=(160.,160.)
    assert run_shape(diagonal).status is S.ABSTAINED
    r.chain_mm_per_point=18.
    assert run_shape().status is S.ABSTAINED


def test_orthogonal_reentrant_room_measures_actual_perimeter():
    from pb_chain_room_wall_face_shadow import _authenticated_orthogonal_perimeter_mm
    # A notch adds two 1 m returns to a 4 x 4 m bounding rectangle.
    points = ((0,0),(40,0),(40,40),(25,40),(25,30),(15,30),(15,40),(0,40))
    r = room(width=4000, depth=4000, outline=15.0, box=(0,0,40,40))
    r.chain_mm_per_point = 100.0
    r.width_dimension_ids = ("x",)
    r.depth_dimension_ids = ("y",)
    assert _authenticated_orthogonal_perimeter_mm(r, ring(box=r.general_ring_bbox), points) == 18000.0
    b = ring(box=r.general_ring_bbox)
    d = door(rings=(b.record_id,), at=(8,0))
    (face,) = measure_wall_faces([r], [b], [d], {r.record_id:2400}, source_sha256="s",
                                ring_polygons={b.record_id:points})
    assert face.status is S.CANDIDATE
    assert face.perimeter_basis == "orthogonal_native_ring"
    assert face.gross_area_m2 == 43.2
    assert face.net_area_m2 == 41.3232
    assert face.door_record_ids == (d.record_id,)


def test_nonrectangular_perimeter_refuses_inconsistent_scale_or_axis_receipt():
    from pb_chain_room_wall_face_shadow import _authenticated_orthogonal_perimeter_mm
    points = ((0,0),(40,0),(40,40),(25,40),(25,30),(15,30),(15,40),(0,40))
    r = room(width=4000, depth=4000, outline=15.0, box=(0,0,40,40))
    r.chain_mm_per_point = 90.0
    r.width_dimension_ids = ("x",)
    r.depth_dimension_ids = ("y",)
    assert _authenticated_orthogonal_perimeter_mm(r, ring(box=r.general_ring_bbox), points) is None
    r.chain_mm_per_point = 100.0
    r.depth_dimension_ids = ("x",)
    assert _authenticated_orthogonal_perimeter_mm(r, ring(box=r.general_ring_bbox), points) is None


def test_gross_independent_of_unresolved_opening_no_net_issued():
    face,=run([room()],[ring(("c1","c2"))],[door()])
    assert face.status is S.ABSTAINED
    assert face.gross_area_m2 == 29.3088
    assert face.net_area_m2 is None and face.deduction_m2 is None


def test_invalid_door_geometry_and_shared_closure_cannot_issue_net():
    for width,height in ((-920,2040),(920,-2040),(920,2500),(float("nan"),2040),(20000,2000)):
        d=door();d.width_mm=width;d.height_mm=height
        face,=run([room()],[ring()],[d])
        assert face.status is S.ABSTAINED
        assert face.gross_area_m2==29.3088 and face.net_area_m2 is None
    a=door(closure="c1+c2")
    b=door(mark="D16",closure="c2+c3",at=(170.,290.))
    face,=run([room()],[ring(("c1","c2","c3"))],[a,b])
    assert face.status is S.ABSTAINED
    assert face.net_area_m2 is None


def test_nonfinite_or_nonphysical_height_never_issues_wall_quantity():
    for height in (float("nan"),float("inf"),-2400,True):
        (face,)=run([room()],[ring()],[door()],height=height)
        assert face.status is S.ABSTAINED
        assert face.gross_area_m2 is None and face.net_area_m2 is None

def test_schedule_duplicates_preserve_competing_dimension_bases(monkeypatch):
    import fitz
    import pb_opening_schedule_v171
    from pb_chain_room_wall_face_shadow import opening_schedule
    with fitz.open() as doc:
        for _ in range(3):
            p=doc.new_page()
            p.insert_text((40,40),"DOOR SCHEDULE")
        payload=doc.tobytes()
    def parse(page, page_no, **kwargs):
        return (SimpleNamespace(type_mark="D1",width_mm=800,height_mm=2000,
                                dimension_basis="leaf" if page_no<3 else "frame"),)
    monkeypatch.setattr(pb_opening_schedule_v171,"parse_schedule_page",parse)
    rows=opening_schedule(payload)
    assert len(rows)==2
    assert {r.dimension_basis for r in rows}=={"leaf","frame"}
