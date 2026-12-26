"""CL16: windows drawn inside a wall whose face lines run straight past them, confirmed by the printed tag."""
from pb_residential_wall_gap_openings import detect_drawn_plan_openings, tagged_windows_in_drawn_walls

MM = 10.0    # 1 pt = 10 mm


def line(a, b, width=0.35):
    return {"type": "s", "color": (0, 0, 0), "fill": None, "width": width, "layer": "", "items": [("l", a, b)],
            "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}


def wall(x1=900):
    return [line((0, 100), (x1, 100)), line((0, 124), (x1, 124))]      # both faces unbroken


def jamb(x):
    return line((x, 100), (x, 124))


def frame(x0, x1, ys=(108, 111, 114)):
    return [line((x0, y), (x1, y), 0.2) for y in ys]


def tag(x, text, y=70):
    return (x - 5, y - 4, x + 5, y + 4, text)


def read(drawings, words):
    return tagged_windows_in_drawn_walls(drawings, mm_per_pt=MM, words=words)


def test_window_is_read_between_its_jamb_lines():
    rows = read(wall() + [jamb(200), jamb(380)] + frame(203, 377), [tag(290, "W-04")])
    assert [(r["label"], r["gap_width_mm"], r["wall_thickness_mm"]) for r in rows] == [("W-04", 1800.0, 240.0)]


def test_each_piece_of_evidence_is_needed():
    full = wall() + [jamb(200), jamb(380)] + frame(203, 377)
    assert read(full, []) == []                                                          # no printed tag
    assert read(full, [tag(290, "WC")]) == [] and read(full, [tag(600, "W4")]) == []      # other word, tag elsewhere
    assert read(full, [tag(290, "W4", y=-400)]) == []                                    # tag far off the wall
    assert read(wall() + [jamb(200)] + frame(203, 377), [tag(290, "W4")]) == []          # one jamb only
    assert read(wall() + [jamb(200), jamb(380)], [tag(290, "W4")]) == []                 # no frame
    loose = [jamb(200), jamb(380)] + frame(203, 377)
    assert read(loose, [tag(290, "W4")]) == []                                           # no wall either side
    running = wall() + [jamb(200), jamb(380)] + frame(0, 900)
    assert read(running, [tag(290, "W4")]) == []                                         # lines run on: cavity, not frame


def test_neighbouring_windows_stay_apart_and_the_pier_between_is_wall():
    inner = [line((0, 112), (200, 112)), line((380, 112), (440, 112)), line((620, 112), (900, 112)),
             line((380, 118), (440, 118)), line((0, 118), (200, 118)), line((620, 118), (900, 118)),
             line((380, 100), (440, 100)), line((380, 124), (440, 124))]
    plan = wall() + inner + [jamb(x) for x in (200, 380, 440, 620)] + frame(203, 377, (104, 107, 110)) + frame(443, 617, (104, 107, 110))
    rows = read(plan, [tag(290, "W1"), tag(530, "W2")])
    assert sorted((r["label"], r["gap_width_mm"]) for r in rows) == [("W1", 1800.0), ("W2", 1800.0)]


def test_two_lights_either_side_of_a_mullion_are_one_window():
    plan = wall() + [jamb(200), jamb(290), jamb(380)] + frame(203, 287) + frame(293, 377)
    rows = read(plan, [tag(250, "W1")])
    assert [(r["label"], r["gap_width_mm"]) for r in rows] == [("W1", 1800.0)]


def test_sliding_sashes_on_different_lines_are_read_whole():
    plan = wall() + [jamb(200), jamb(380)] + frame(203, 377, (105, 116)) + frame(203, 291, (108, 109)) + frame(289, 377, (112, 113))
    assert [r["gap_width_mm"] for r in read(plan, [tag(290, "W1")])] == [1800.0]


def test_window_already_read_as_a_gap_is_not_counted_again():
    heavy = [line((0, 100), (200, 100), 0.9), line((380, 100), (900, 100), 0.9), line((0, 124), (200, 124), 0.9),
             line((380, 124), (900, 124), 0.9), line((200, 100), (200, 124), 0.9), line((380, 100), (380, 124), 0.9)]
    r = detect_drawn_plan_openings(heavy + frame(200, 380), mm_per_pt=MM, words=[tag(290, "W1")])
    assert len(r["openings"]) == 1 and r["openings"][0]["opening_category"] == "window" and r["openings"][0]["label"] == "W1"


def test_a_misread_tag_is_not_asked_for_when_the_pdf_text_has_the_tags():
    plan = wall() + [jamb(200), jamb(380)] + frame(203, 377)
    r = detect_drawn_plan_openings(plan, mm_per_pt=MM, words=[tag(290, "W1"), tag(600, "W00")], tag_words=[tag(290, "W1")])
    assert [o["label"] for o in r["openings"]] == ["W1"] and r["printed_tags_exceed_openings"] == []


def test_a_square_tub_with_its_code_beside_it_is_not_a_window():
    def boxed(x1):
        faces = [line((0, 100), (900, 100)), line((0, 147), (900, 147))]
        return faces + [line((200, 100), (200, 147)), line((x1, 100), (x1, 147))] + frame(203, x1 - 3, ys=(110, 120, 130))
    assert read(boxed(250), [tag(225, "W1")]) == []
    assert len(read(boxed(380), [tag(290, "W1")])) == 1                                  # as long as a window, in a wall as deep
