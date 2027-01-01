"""Windows laid over the wall in a colour of their own, and cavity doors drawn half out of their pocket. 1 pt is 50 mm."""
import fitz
import pytest

from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_openings_in_plain_pen import cavity_doors_half_open, coloured_boxes_over_walls
from pb_residential_room_cells import spelled_out

MM = 50.0
WALL = [(0.72, 1, 100.0, 0.0, 200.0, 0), (0.72, 1, 101.8, 0.0, 200.0, 1)]                 # two faces 90 mm apart, running down the sheet


def _box(x0=99.6, x1=102.4, y0=40.0, y1=76.0, color=(1.0, 0.0, 1.0)):
    line = lambda a, b: {"color": color, "width": 0.72, "dashes": "[] 0", "items": [("l", fitz.Point(*a), fitz.Point(*b))]}
    return [line((x0, y0), (x0, y1)), line((x1, y0), (x1, y1)), line((x0, y0), (x1, y0)), line((x0, y1), (x1, y1))]


def _word(text, x=90.0, y=58.0):
    return (x - 5, y - 3, x + 5, y + 3, text)


def _read(drawings=None, segs=WALL, words=(_word("W1"),)):
    return [(o["label"], o["opening_category"], o["gap_width_mm"], o["wall_thickness_mm"]) for o in
            coloured_boxes_over_walls(_box() if drawings is None else drawings, segs, list(words), mm_per_pt=MM)]


def test_a_tagged_box_in_its_own_colour_over_both_faces_is_the_opening():
    assert _read() == [("W1", "window", 1800.0, 90.0)]
    assert _read(words=[_word("SLD1")]) == [("SLD1", "sliding_door", 1800.0, 90.0)]


@pytest.mark.parametrize("how", [
    {"words": ()}, {"words": [_word("W1", y=90.0)]}, {"words": [_word("SKL")]},             # no tag beside it, or not an opening's
    {"drawings": _box(color=(0.5, 0.5, 0.5))}, {"drawings": _box(x0=60.0, x1=62.8)},          # furniture in grey; a box off the wall
    {"segs": WALL[:1]}, {"segs": [(0.72, 1, 100.0, 0.0, 50.0, 0), (0.72, 1, 101.8, 0.0, 50.0, 1)]},
])
def test_anything_less_is_not(how):
    assert _read(**how) == []


# a pocket from 30 to 60, its end drawn across at 30; the leaf stands from 20 to 36; the door shuts against the jamb at 14
POCKET = [(0.72, 0, 10.0, 30.0, 60.0, 0), (0.72, 0, 11.8, 30.0, 60.0, 1), (0.72, 1, 30.0, 9.7, 12.1, 2), (0.72, 1, 14.0, 9.7, 12.1, 3),
          (0.72, 0, 10.5, 20.0, 36.0, 4), (0.72, 0, 11.3, 20.0, 36.0, 5)]


def test_a_leaf_half_out_of_its_pocket_is_a_cavity_door():
    got = cavity_doors_half_open(POCKET, mm_per_pt=MM)
    assert [(o["opening_category"], o["gap_width_mm"], o["wall_thickness_mm"]) for o in got] == [("cavity_slider", 800.0, 90.0)]


@pytest.mark.parametrize("without", [(0,), (2,), (3,), (4,)])
def test_every_part_of_it_is_needed(without):
    assert cavity_doors_half_open([s for s in POCKET if s[5] not in without], mm_per_pt=MM) == []


def test_a_wall_running_on_through_the_doorway_is_no_doorway():
    assert cavity_doors_half_open([*POCKET, (0.72, 0, 10.0, 0.0, 30.0, 6)], mm_per_pt=MM) == []


def test_a_laundry_printed_short_is_a_laundry():
    for short in ("LAUN", "LAUND", "LAUNDRY"):
        assert _OUTLINED_ROOM_RE.fullmatch(short) and spelled_out(short) == "LAUNDRY"
    assert not _OUTLINED_ROOM_RE.search("LAUNCH")


# a frame of glass from 0 to 100, its faces at 10.0 and 12.0; the door is hung at 40 and shuts against 64
class _Arc:
    centre, start, end = (40.0, 10.0), (64.0, 10.0), (40.0, -14.0)


FRAME = [(0.5, 0, 10.0, 0.0, 100.0, 0), (0.5, 0, 12.0, 0.0, 100.0, 1), (0.5, 1, 40.0, 10.0, 12.0, 2), (0.5, 1, 64.0, 10.0, 12.0, 3), (0.5, 1, 40.0, -14.0, 10.0, 4)]


def test_a_door_hung_in_a_glass_frame_has_its_doorway():
    from pb_residential_openings_in_plain_pen import doorways_in_a_glass_frame

    read = lambda segs, arcs, glass=((66.0, 10.0, 90.0, 12.0),), **k: doorways_in_a_glass_frame(segs, arcs, glass=glass, **k)

    assert [(o["bounds_pdf_pts"], o["gap_width_mm"]) for o in read(FRAME, [_Arc], mm_per_pt=MM)] == [([40.0, 10.0, 64.0, 12.0], 1200.0)]
    for missing in (0, 1, 2, 3):
        assert read([s for s in FRAME if s[5] != missing], [_Arc], mm_per_pt=MM) == []
    assert read(FRAME, [_Arc], mm_per_pt=MM, taken=[(50.0, 10.0, 60.0, 12.0)]) == []
    for elsewhere in ((), ((80.0, 10.0, 95.0, 12.0),), ((66.0, 30.0, 90.0, 32.0),)):                 # a solid wall, or glass somewhere else
        assert read(FRAME, [_Arc], mm_per_pt=MM, glass=elsewhere) == []


def test_a_name_hidden_at_sheet_size_is_read_close_up():
    from types import SimpleNamespace

    from shapely.geometry import box

    from pb_residential_names_close_up import names_read_close_up

    page = fitz.open().new_page(width=400, height=300)
    page.set_rotation(270)
    cell, other = box(50, 60, 120, 130), box(200, 60, 280, 130)
    said = lambda text, sure=0.99: lambda _pic: SimpleNamespace(txts=(text,), scores=(sure,), boxes=[[(100, 100), (160, 100), (160, 120), (100, 120)]])
    read = lambda engine, names=(("BED 1", 240.0, 90.0),): names_read_close_up(page, [cell, other], list(names), _OUTLINED_ROOM_RE, engine, mm_per_pt=MM)
    got = read(said("Ensuite"))
    assert [n for n, _x, _y in got] == ["ENSUITE"] and cell.contains(box(got[0][1], got[0][2], got[0][1] + 0.1, got[0][2] + 0.1))
    assert read(said("Ensuite", 0.6)) == [] and read(said("SEE NOTE 4")) == [] and read(None) == []
    assert read(said("Ensuite"), names=(("BED 1", 240.0, 90.0), ("WC", 80.0, 90.0))) == []


def test_a_code_printed_as_one_word_makes_the_gap_a_cavity_door():
    from pb_residential_wall_gap_openings import cavity_doors_by_their_code

    def read(text, wide=17.4, **more):
        o = {"opening_category": "window", "label": None, "bounds_pdf_pts": [10.0, 10.0, 10.0 + wide, 12.0], **more}
        cavity_doors_by_their_code([o], [_word(text, 18, 8)], mm_per_pt=MM)
        return o["opening_category"], o.get("printed_width_mm")

    assert read("CSD870") == read("870CSD") == ("cavity_slider", 870.0)
    assert read("CSD870", wide=36.0) == ("window", None) and read("870") == ("window", None) and read("CSD870", label="W4") == ("window", None)


def _landing_case(**room):
    stair = {"bbox_pdf_pts": [100.0, 100.0, 154.0, 134.0], "width_mm": 2700, "depth_mm": 1700, "area_m2": 4.59, "tread_lines": [7, 7], "directions": []}
    ring = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    half = lambda x0, x1: {"role": "unclassified_enclosed_region", "region_id": str(x0), "polygon_pdf_pts": ring(x0, 76.0, x1, 98.0), "area_m2": 1.3, **room}
    return [half(101.0, 126.0), half(128.0, 153.0)], [stair]


def test_floor_where_the_flights_turn_goes_with_the_stair():
    from pb_residential_stair_wells import landings_kept_with_their_stair

    rooms, stairs = landings_kept_with_their_stair(*_landing_case(), MM)
    assert rooms == [] and stairs[0]["landings_pdf_pts"] == [[100.0, 76.0, 154.0, 100.0]] and stairs[0]["landing_m2"] == 3.24
    rooms, stairs = landings_kept_with_their_stair(*_landing_case(role="named_region"), MM)
    assert len(rooms) == 2 and "landings_pdf_pts" not in stairs[0]                          # a hall at the foot of it keeps its floor
    one = _landing_case()
    assert len(landings_kept_with_their_stair(one[0][:1], one[1], MM)[0]) == 1              # half the width of it is no landing
