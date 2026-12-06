"""Source-neutral exact native block lookup parity."""
from types import SimpleNamespace

import pytest

from pb_cross_view_ceiling_finish_authority import _index_room_label_blocks


@pytest.mark.parametrize("count", [12, 1500])
def test_index_matches_exhaustive_native_scope(count):
    keys = [("1", "plan-a"), ("1", "plan-b"), ("2", "plan-a")]
    rows = {
        key: [
            (SimpleNamespace(source_partition_id=f"part-{i % 7}", block_no=i % 31),
             f"room-{i % 11}")
            for i in range(count)
        ]
        for key in keys
    }
    # Repeated label evidence is not deduplicated; ownership conflict checks
    # must still see both entries.
    rows[keys[0]].append(rows[keys[0]][0])
    index = _index_room_label_blocks(rows)
    for key in keys + [("3", "missing")]:
        for partition in ["part-0", "part-2", "missing"]:
            for block in [0, 1, 20, 30, 99]:
                expected = tuple(
                    (line, label) for line, label in rows.get(key, ())
                    if line.source_partition_id == partition and line.block_no == block
                )
                assert index.get((key, partition, block), ()) == expected


def test_empty_index():
    assert _index_room_label_blocks({}) == {}
