"""Historical fast paths must preserve source scope and exact grid semantics."""
from types import SimpleNamespace

import pytest

from pb_cross_view_ceiling_finish_authority import _index_room_label_blocks
from pb_page_title_authority import _cover


def test_native_block_index_keeps_partition_and_viewport_collisions_separate():
    # Same block number and text can belong to different source partitions,
    # pages or viewports. Neither deduplication nor cross-scope leakage is valid.
    def line(partition, receipt):
        return SimpleNamespace(source_partition_id=partition, block_no=7,
                               receipt_ids=(receipt,))

    a, b, c, d = (line("native", "a"), line("native", "b"),
                  line("raster", "c"), line("native", "d"))
    rows = {
        ("1", "view-a"): [(a, "ROOM"), (b, "ROOM"), (a, "ROOM"),
                         (c, "ROOM"), (a, "OTHER")],
        ("1", "view-b"): [(d, "ROOM")],
        ("2", "view-a"): [(c, "ROOM")],
        ("3", "empty"): [],
    }
    indexed = _index_room_label_blocks(rows)
    expected = {
        (("1", "view-a"), "native", 7): ((a, "ROOM"), (b, "ROOM"),
                                         (a, "ROOM"), (a, "OTHER")),
        (("1", "view-a"), "raster", 7): ((c, "ROOM"),),
        (("1", "view-b"), "native", 7): ((d, "ROOM"),),
        (("2", "view-a"), "raster", 7): ((c, "ROOM"),),
    }
    assert indexed == expected
    assert indexed[(("1", "view-a"), "native", 7)][0][0] is a
    assert indexed[(("1", "view-a"), "native", 7)][1][0] is b
    assert (("3", "empty"), "native", 7) not in indexed


def _historical_cover(boxes, region, steps):
    # Exact pre-optimisation grid, including Python round and slice semantics.
    x0, y0, x1, y1 = region
    if x1 <= x0 or y1 <= y0:
        return 0.0
    rows = [bytearray(steps) for _ in range(steps)]
    sx, sy = steps / (x1 - x0), steps / (y1 - y0)
    for box in boxes:
        c0 = max(0, int(round((box[0] - x0) * sx)))
        c1 = min(steps, int(round((box[2] - x0) * sx)))
        r0 = max(0, int(round((box[1] - y0) * sy)))
        r1 = min(steps, int(round((box[3] - y0) * sy)))
        if c1 > c0:
            for row in rows[r0:r1]:
                row[c0:c1] = b"\x01" * (c1 - c0)
    return sum(row.count(1) for row in rows) / float(steps * steps)


@pytest.mark.parametrize("steps", [1, 3, 8, 64])
@pytest.mark.parametrize("region", [(0., 0., 8., 8.), (10., 20., 18., 28.),
                                   (0., 0., 0., 8.), (0., 8., 8., 0.)])
def test_title_coverage_exact_boundary_and_empty_box_parity(steps, region):
    x, y = region[:2]
    cases = [
        [],
        [(x, y, x, y)],
        [(x, y, x + 8, y + 8)],
        [(x - 8, y - 8, x, y)],
        [(x + 8, y, x + 16, y + 8)],
        [(x, y + 8, x + 8, y + 16)],
        [(x + .5, y + .5, x + 3.5, y + 3.5),
         (x + 2.5, y + 2.5, x + 7.5, y + 7.5)],
        [(x - 2, y + 2, x + 4, y + 6),
         (x + 4, y + 2, x + 10, y + 6)],
        [(x + 5, y + 5, x + 2, y + 2)],
        [(x, y, x + 8, y), (x, y, x, y + 8)],
    ]
    for boxes in cases:
        assert _cover(boxes, region, steps) == _historical_cover(boxes, region, steps)
