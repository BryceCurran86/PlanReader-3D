"""Kitchens and bathrooms on a plan that is a picture."""
from collections import Counter

import cv2
import fitz
import numpy as np
import pytest

import pb_residential_picture_fittings as P
from pb_residential_drawn_fixtures import drawn_fixtures

MM = 35.277778                          # 1:100
PER = 300.0 / 72.0                      # pixels to a point


def px(mm):
    return int(round(mm / MM * PER))


def sheet(paint, wide=6000, high=5000):
    """A page that is one picture at 300 dots to the inch, painted in millimetres of the house."""
    grey = np.full((px(high), px(wide)), 255, np.uint8)
    paint(grey)
    doc = fitz.open()
    page = doc.new_page(width=grey.shape[1] / PER, height=grey.shape[0] / PER)
    page.insert_image(page.rect, stream=cv2.imencode(".png", grey)[1].tobytes())
    return page


def rect(g, x0, y0, x1, y1, tone=40, pen=1):
    cv2.rectangle(g, (px(x0), px(y0)), (px(x1), px(y1)), tone, pen)


def room(name, x0, y0, x1, y1):
    return {"display_name": name, "polygon_pdf_pts": [[v / MM for v in p] for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]}


def read(page, rooms, words=()):
    area = [(min(x for x, _ in r["polygon_pdf_pts"]) - 8, min(y for _, y in r["polygon_pdf_pts"]) - 8, max(x for x, _ in r["polygon_pdf_pts"]) + 8,
             max(y for _, y in r["polygon_pdf_pts"]) + 8) for r in rooms]
    lines = P.drawings_in_the_picture(page, area, words, mm_per_pt=MM)
    return drawn_fixtures(lines, rooms, mm_per_pt=MM, words=words, pictured=True)


def walls(g, x0, y0, x1, y1):
    for t in range(0, 100, 20):
        rect(g, x0 - t, y0 - t, x1 + t, y1 + t, 0, 4)


def basin(g, x0, y0):
    rect(g, x0, y0, x0 + 420, y0 + 400)
    c = (px(x0 + 210), px(y0 + 200))
    for x, y in ((x0, y0), (x0 + 420, y0), (x0, y0 + 400), (x0 + 420, y0 + 400)):
        cv2.line(g, (px(x), px(y)), c, 40, 1)
    cv2.circle(g, c, px(50), 40, 1)


def test_a_kitchen_off_a_picture():
    def paint(g):
        walls(g, 400, 400, 5400, 4400)
        cv2.line(g, (px(400), px(1000)), (px(5400), px(1000)), 40, 1)              # the bench
        rect(g, 1200, 480, 1780, 920)
        for x in (1350, 1630):
            for y in (590, 810):
                cv2.circle(g, (px(x), px(y)), px(80), 40, 1)
        rect(g, 3000, 480, 3760, 920)
        for x in (3040, 3400):
            rect(g, x, 520, x + 320, 880)
            cv2.circle(g, (px(x + 160), px(700)), px(45), 40, 1)
        rect(g, 1500, 2200, 4200, 3100)                                            # the island
        for y in range(1100, 4400, 150):                                           # floorboards in pale grey
            cv2.line(g, (px(400), px(y)), (px(1480), px(y)), 190, 1)
    got = Counter(f["kind"] for f in read(sheet(paint), [room("KITCHEN", 400, 400, 5400, 4400)]))
    assert got["cooktop"] == 1 and got["kitchen_bench"] == 1 and got["kitchen_island"] == 1 and got["kitchen_sink"] == 1


def bathroom(g):
    walls(g, 400, 400, 2900, 3400)
    cv2.line(g, (px(400), px(950)), (px(1900), px(950)), 40, 1)                    # the vanity
    cv2.line(g, (px(1900), px(400)), (px(1900), px(950)), 40, 1)
    basin(g, 900, 480)
    rect(g, 400, 2400, 1500, 3400)                                                 # the tray and its waste
    cv2.circle(g, (px(950), px(2900)), px(45), 40, 1)


def test_a_bathroom_off_a_picture():
    got = Counter(f["kind"] for f in read(sheet(bathroom), [room("BATH", 400, 400, 2900, 3400)]))
    assert got == {"vanity": 1, "shower": 1}


@pytest.mark.parametrize("tone", [200, 40])
def test_floor_tiles_pale_or_black_are_not_fittings(tone):
    def paint(g):
        for v in range(650, 3400, 300):
            cv2.line(g, (px(400), px(v)), (px(2900), px(v)), tone, 1)
        for v in range(600, 2900, 300):
            cv2.line(g, (px(v), px(400)), (px(v), px(3400)), tone, 1)
        walls(g, 400, 400, 2900, 3400)
    assert not read(sheet(paint), [room("BATH", 400, 400, 2900, 3400)])


def test_a_tag_in_its_pill_is_not_a_basin():
    def paint(g):
        walls(g, 400, 400, 2900, 3400)
        for d in (0, 40):
            cv2.ellipse(g, (px(1600), px(700)), (px(280 - d), px(200 - d)), 0, 0, 360, 40, 1)
    assert not read(sheet(paint), [room("BATH", 400, 400, 2900, 3400)])


def test_a_word_printed_against_a_line_leaves_the_line_whole():
    ink = np.zeros((60, 200), np.uint8)
    ink[30, 10:190] = 1
    ink[10:20, 60:66] = 1
    left = P._without_lettering(ink, [(50, 8, 90, 32)])
    assert left[30, 10:190].all() and not left[10:20, 60:66].any()


def test_a_plan_drawn_in_lines_is_left_to_the_usual_reading():
    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    page.draw_rect(fitz.Rect(10, 10, 300, 300))
    assert P.drawings_of_fittings(page, [room("KITCHEN", 400, 400, 5400, 4400)], (), mm_per_pt=MM) == []
