from dataclasses import dataclass

from shapely.geometry import box

import pb_source_wall_joint_paint_continuity as joint


@dataclass
class Bar:
    polygon: object
    path: int

    def native_path_indices(self):
        return (self.path,)


def row(scope=""):
    return {"layer": "A-WALL", "fill": (0, 0, 0),
            "fill_opacity": 1.0, "viewport_id": scope}


def test_repeated_unscoped_joints_share_combined_outline(monkeypatch):
    # Two disconnected corners with a common viewport, each bounded by
    # actual paint along its left and bottom edges.
    drawings = [row("plan"), row(), row("plan"), row(), row(), row()]
    bars = [Bar(box(-2, 0, 0, 4), 0), Bar(box(0, -2, 4, 0), 1),
            Bar(box(18, 0, 20, 4), 2), Bar(box(20, -2, 24, 0), 3)]
    pieces = [(4, box(0, 0, 4, 4)), (5, box(20, 0, 24, 4))]
    original = joint._outline_segments
    calls = []

    def observed(scoped_bars):
        calls.append(tuple(bar.path for bar in scoped_bars))
        return original(scoped_bars)

    monkeypatch.setattr(joint, "_outline_segments", observed)
    result = joint.detect_source_wall_joint_paint(
        pieces, source_drawings=drawings, wall_bars=bars, page_index=0)
    assert [item.source_path_id for item in result] == [4, 5]
    assert calls == [(0, 2, 1, 3)]
    assert all(not item.measurement_authorized for item in result)


def test_unscoped_joint_cannot_join_distinct_viewports():
    drawings = [row("plan-a"), row("plan-b"), row()]
    bars = [Bar(box(-2, 0, 0, 4), 0), Bar(box(0, -2, 4, 0), 1)]
    assert not joint.detect_source_wall_joint_paint(
        [(2, box(0, 0, 4, 4))], source_drawings=drawings, wall_bars=bars)


def test_declared_viewport_does_not_borrow_unscoped_second_face():
    drawings = [row("plan-a"), row(), row("plan-a")]
    bars = [Bar(box(-2, 0, 0, 4), 0), Bar(box(0, -2, 4, 0), 1)]
    assert not joint.detect_source_wall_joint_paint(
        [(2, box(0, 0, 4, 4))], source_drawings=drawings, wall_bars=bars)
