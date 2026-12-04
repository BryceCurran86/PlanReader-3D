"""Room areas from figured dimensions that name their room: two plan conventions and abstentions."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import fitz

from pb_source_room_tagged_dimension_area_shadow import (
    STATUS_ABSTAINED,
    STATUS_RESOLVED,
    resolve_room_tagged_areas,
)


class _Words:
    def __init__(self):
        self.rows = []
        self.block = 0

    def line(self, x, y, text, *, vertical=False, size=9.0):
        """One native text line in its own block; vertical lines are rotated (taller than wide)."""
        self.block += 1
        cursor = x if not vertical else y
        for n, token in enumerate(text.split()):
            length = size * 0.6 * len(token)
            if vertical:
                self.rows.append((x, cursor, x + size, cursor + length, token, self.block, 0, n))
            else:
                self.rows.append((cursor, y, cursor + length, y + size, token, self.block, 0, n))
            cursor += length + size * 0.3
        return self

    def label(self, x, y, name, finish):
        self.line(x, y, name, size=10.0)
        if finish:
            self.line(x + 4, y + 11.0, finish, size=6.0)
        return self


def _by_label(results):
    return {r.room_label: r for r in results}


def test_abbreviated_tags_with_rotated_vertical_dimensions():
    # Australian template style: tags abbreviate the room ("B2"), vertical dimensions are rotated text.
    w = _Words()
    w.label(300, 300, "BED 2", "VINYL").label(500, 300, "MEDIA", "VINYL")
    w.line(290, 600, "3,000 B2").line(80, 280, "4,200 B2", vertical=True)
    w.line(490, 60, "4,200 MEDIA").line(60, 300, "3,130 MEDIA", vertical=True)
    out = _by_label(resolve_room_tagged_areas(w.rows))
    assert out["BED 2"].status == STATUS_RESOLVED and out["BED 2"].area_m2 == Decimal("12.6")
    assert out["BED 2"].floor_finish == "VINYL"
    assert out["MEDIA"].area_m2 == Decimal("13.146")


def test_full_room_names_with_other_finishes():
    # A second convention: full names, two-word labels, carpet and tiles, numbering inside the name.
    w = _Words()
    w.label(200, 200, "LOUNGE", "CARPET").label(400, 200, "BEDROOM 1", "CARPET").label(600, 200, "ENSUITE", "TILES")
    w.line(190, 40, "4,500 LOUNGE").line(30, 190, "5,100 LOUNGE", vertical=True)
    w.line(390, 40, "3,300 BR1").line(30, 380, "3,600 BR1", vertical=True)
    w.line(590, 40, "1,800 ENSUITE").line(30, 560, "2,400 ENSUITE", vertical=True)
    out = _by_label(resolve_room_tagged_areas(w.rows))
    assert out["LOUNGE"].area_m2 == Decimal("22.95") and out["LOUNGE"].floor_finish == "CARPET"
    assert out["BEDROOM 1"].area_m2 == Decimal("11.88")
    assert out["ENSUITE"].area_m2 == Decimal("4.32") and out["ENSUITE"].floor_finish == "TILES"


def test_joinery_without_floor_finish_is_not_a_room():
    w = _Words()
    w.line(100, 100, "VANITY", size=10.0)
    w.line(90, 40, "1,800 VANITY").line(30, 90, "1,800 VANITY", vertical=True)
    (result,) = resolve_room_tagged_areas(w.rows)
    assert result.status == STATUS_ABSTAINED and result.reason == "no_floor_finish_under_label"


def test_repeated_label_abstains():
    w = _Words()
    w.label(100, 100, "WIR", "CARPET").label(400, 100, "WIR", "CARPET")
    w.line(90, 40, "1,500 WIR").line(30, 90, "2,000 WIR", vertical=True)
    assert {r.status for r in resolve_room_tagged_areas(w.rows)} == {STATUS_ABSTAINED}


def test_missing_axis_abstains():
    w = _Words()
    w.label(100, 100, "STUDY", "VINYL")
    w.line(90, 40, "2,700 STUDY")
    (result,) = resolve_room_tagged_areas(w.rows)
    assert result.status == STATUS_ABSTAINED and result.reason == "no_v_tagged_dimension"


def _obs(value, orientation, bbox, ends, dim_id):
    return SimpleNamespace(value=value, orientation=orientation, bbox=bbox, endpoints=ends, dimension_id=dim_id)


def _wall(x0, y0, x1, y1):
    return {"fill": (0.0, 0.0, 0.0), "rect": fitz.Rect(x0, y0, x1, y1)}


def _two_chain_scene():
    w = _Words()
    w.label(300, 300, "BED 2", "VINYL").label(200, 300, "BED 3", "VINYL")
    w.line(300, 600, "3,000 B2").line(200, 600, "3,000 B3")
    w.line(900, 300, "4,200 B2 & B3", vertical=True).line(880, 300, "3,600 B2 & B3", vertical=True)
    words = w.rows
    b2_h = next(r for r in words if r[4] == "3,000" and r[0] == 300)
    v42 = next(r for r in words if r[4] == "4,200")
    v36 = next(r for r in words if r[4] == "3,600")
    obs = [
        _obs(3000.0, "horizontal", b2_h[:4], ((290.0, 610.0), (375.0, 610.0)), "h-b2"),
        _obs(4200.0, "vertical", v42[:4], ((910.0, 250.0), (910.0, 369.0)), "v-4200"),
        _obs(3600.0, "vertical", v36[:4], ((890.0, 267.0), (890.0, 369.0)), "v-3600"),
    ]
    return words, obs


def test_competing_chains_resolved_by_wall_faces_and_shared_with_named_sibling():
    words, obs = _two_chain_scene()
    walls = [
        _wall(180.0, 248.0, 380.0, 250.0),   # wall across both rooms, face at 250
        _wall(180.0, 369.0, 380.0, 372.0),   # external wall, face at 369
        _wall(373.0, 250.0, 375.0, 267.0),   # a robe return ending at 267: a wall END, not a face
        _wall(371.0, 265.0, 375.0, 267.0),   # small cap at 267, far too short to be the room's face
    ]
    out = _by_label(resolve_room_tagged_areas(words, walls, obs))
    assert out["BED 2"].status == STATUS_RESOLVED and out["BED 2"].depth_mm == 4200.0
    assert out["BED 2"].area_m2 == Decimal("12.6")
    assert out["BED 3"].status == STATUS_RESOLVED and out["BED 3"].area_m2 == Decimal("12.6")
    assert out["BED 3"].reason == "room_tagged_figured_dimensions_shared_chain"


def test_competing_chains_without_wall_evidence_abstain():
    words, obs = _two_chain_scene()
    out = _by_label(resolve_room_tagged_areas(words, (), obs))
    assert out["BED 2"].status == STATUS_ABSTAINED
    assert out["BED 3"].status == STATUS_ABSTAINED


def test_input_order_does_not_change_results():
    words, obs = _two_chain_scene()
    walls = [_wall(180.0, 248.0, 380.0, 250.0), _wall(180.0, 369.0, 380.0, 372.0)]
    forward = resolve_room_tagged_areas(words, walls, obs)
    backward = resolve_room_tagged_areas(list(reversed(words)), list(reversed(walls)), list(reversed(obs)))
    assert forward == backward
