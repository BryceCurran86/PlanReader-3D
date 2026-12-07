import random
from types import SimpleNamespace

from pb_wall_room_topology_typed_negative_evidence import (
    _source_grid_perpendicular_intersections,
    _source_grid_crossing_index,
    _indexed_source_grid_crossings,
)
from pb_live_canonical_room_composition import _section_labels_by_face


def test_crossing_index_exact_parity():
    rng = random.Random(7231)
    for orientation in ("horizontal", "vertical"):
        for _ in range(100):
            def line():
                return dict(zip(("x1", "y1", "x2", "y2"),
                                (rng.uniform(-100, 100) for _ in range(4))))
            other = [line() for _ in range(80)]
            other.extend(other[:10])
            index = _source_grid_crossing_index(other, orientation)
            for _ in range(20):
                record = line()
                assert _indexed_source_grid_crossings(record, orientation, index) == (
                    _source_grid_perpendicular_intersections(
                        record, orientation=orientation, perpendicular=other))


def test_label_index_keeps_order_and_duplicates():
    rows = tuple(SimpleNamespace(face_id=x, label=str(i))
                 for i, x in enumerate(("a", "b", "a", "a", "c")))
    index = _section_labels_by_face(SimpleNamespace(section_label_records=rows))
    for face in ("a", "b", "c", "missing"):
        assert index.get(face, ()) == tuple(r for r in rows if r.face_id == face)
    assert _section_labels_by_face(None) == {}



def test_canonical_cycle_preserves_all_rotations_and_repeated_vertices():
    from pb_source_room_face_authority import _canonical_cycle
    rng = random.Random(818)
    for n in range(3, 100):
        points = tuple((rng.randrange(5), rng.randrange(5)) for _ in range(n))
        expected = min(tuple(points[(i + d*j) % n] for j in range(n))
                       for i in range(n) for d in (1, -1))
        assert _canonical_cycle(points) == expected
