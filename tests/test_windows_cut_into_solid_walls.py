import fitz

from pb_residential_wall_gap_openings import detect_drawn_plan_openings, windows_cut_into_solid_walls

MM = 35.278      # 1:100


def _sheet(frame=True, lines=True, strip=(150.0, 201.0)):
    page = fitz.open().new_page(width=400, height=300)
    black, white = (0, 0, 0), (1, 1, 1)
    page.draw_rect(fitz.Rect(60, 100, 320, 102.6), color=None, fill=black)
    page.draw_rect(fitz.Rect(strip[0], 101.2, strip[1], 102.8), color=None, fill=white)
    if lines:
        for y in (101.2, 102.8):
            page.draw_line((strip[0], y), (strip[1], y), color=black, width=0.24)
            if frame:
                page.draw_line((strip[0] + 1, y), (strip[1] - 1, y), color=black, width=0.24)
        page.draw_line((strip[0], 101.2), (strip[0], 102.8), color=black, width=0.24)
    return page.get_drawings()


def test_a_window_drawn_over_part_of_a_solid_wall_is_read_at_the_wall_depth():
    (found,) = windows_cut_into_solid_walls(_sheet(), mm_per_pt=MM)
    assert found["gap_kind"] == "glazed" and abs(found["gap_width_mm"] - 1799.2) < 2
    assert abs(found["wall_thickness_mm"] - 91.7) < 1
    assert windows_cut_into_solid_walls(_sheet(), mm_per_pt=MM, taken=[found["bounds_pdf_pts"]]) == []


def test_a_niche_a_bare_strip_and_a_strip_past_the_wall_end_are_not_windows():
    assert windows_cut_into_solid_walls(_sheet(frame=False), mm_per_pt=MM) == []
    assert windows_cut_into_solid_walls(_sheet(lines=False), mm_per_pt=MM) == []
    assert windows_cut_into_solid_walls(_sheet(strip=(290.0, 330.0)), mm_per_pt=MM) == []


def _painted_over(glass=True, wall_to=320):
    page = fitz.open().new_page(width=400, height=300)
    black, white = (0, 0, 0), (1, 1, 1)
    page.draw_rect(fitz.Rect(60, 100, wall_to, 104.3), color=black, fill=black, width=0.5)
    page.draw_rect(fitz.Rect(150, 100, 175.2, 104.3), color=black, fill=white, width=0.3)
    if glass:
        page.draw_line((150, 102.2), (175.2, 102.2), color=black, width=0.3)
    return page.get_drawings()


def test_a_window_painted_over_the_whole_depth_of_a_solid_wall_is_known_by_its_glass():
    (found,) = windows_cut_into_solid_walls(_painted_over(), mm_per_pt=MM)
    assert abs(found["gap_width_mm"] - 889) < 3 and abs(found["wall_thickness_mm"] - 151.7) < 2
    assert windows_cut_into_solid_walls(_painted_over(glass=False), mm_per_pt=MM) == []              # a doorway, or a patch
    assert windows_cut_into_solid_walls(_painted_over(wall_to=170), mm_per_pt=MM) == []              # no wall past it


def test_it_is_counted_once_with_the_rest_of_the_openings():
    out = detect_drawn_plan_openings(_sheet(), mm_per_pt=MM)
    assert [o["opening_category"] for o in out["openings"]] == ["window"]
