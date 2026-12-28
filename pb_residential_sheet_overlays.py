"""CL46: every sheet the take-off was read from, with what was read marked on it in the owner's colours.

Floor plans carry the walls and every opening as counted. Elevations carry each frame an opening's height was read from.
The roof plan carries each slope that was measured. Only what the reading already holds is drawn; nothing is traced here.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import fitz

WINDOW, DOOR, PASSAGE, SLOPE = (0.95, 0.52, 0.05), (0.08, 0.72, 0.22), (0.95, 0.85, 0.05), (0.45, 0.25, 0.80)


def frames_read(page: Mapping[str, Any]) -> dict[int, list[dict[str, Any]]]:
    """By sheet, the frames on the elevations that gave this floor plan's openings their heights."""
    audit = (page.get("residential_review") or {}).get("opening_completeness_audit") or {}
    out: dict[int, list[dict[str, Any]]] = {}
    for o in audit.get("openings") or ():
        proof = o.get("height_evidence") or {}
        box, sheet = proof.get("height_frame_pdf_pts"), proof.get("height_page_index")
        if isinstance(sheet, int) and isinstance(box, (list, tuple)) and len(box) == 4:
            out.setdefault(sheet, []).append({"box": tuple(float(v) for v in box), "category": o.get("opening_category"), "height_mm": proof.get("height_mm"),
                                              "at_plan_scale": str(proof.get("height_source") or "").startswith("elevation_frame"),
                                              "opening_id": o.get("opening_id")})
    return out


def slopes_read(page: Mapping[str, Any]) -> tuple[int | None, list[dict[str, Any]]]:
    """The sheet each roof slope is placed on, and its outline in PDF points: the floor plan once the roof was laid over it, else the roof plan."""
    take = (page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}
    roof = ((take.get("roof_and_exterior") or {}).get("roof_and_drainage") or {}).get("roof_plan_reading") or {}
    over = bool(roof.get("laid_over_floor_plan"))
    mm = float((page if over else roof).get("mm_per_pt") or 0.0)
    if not isinstance(roof.get("page_index"), int) or mm <= 0:
        return None, []
    return int(page["page_index"] if over else roof["page_index"]), [{"ring": [(x * 1000.0 / mm, y * 1000.0 / mm) for x, y in s["outline_m"]], "pitch": s.get("pitch_deg"), "area": s.get("plan_m2")}
                                     for s in roof.get("slopes") or () if len(s.get("outline_m") or ()) >= 3]


def _words_on(sheet, at, text, size=7.0) -> None:
    sheet.insert_text(at, text, fontsize=size, color=(0.1, 0.1, 0.1), render_mode=0)


def coloured_sheets(pdf: bytes, report: Mapping[str, Any]) -> bytes:
    """One PDF: each measured floor plan, then the elevations and roof plans that were read for it."""
    from pb_geometry_fixed_wall_pipeline import render_colour_coded_trace_overlay
    from pb_residential_opening_heights import elevation_to_plan_scale
    from pb_residential_whole_building import storeys
    from pb_shared_native_vector_inventory import shared_native_words
    from pb_sheet_orientation import drawn_upright

    pages = [p for p, _s, _n in storeys(report)]
    frames: dict[int, list[tuple[float, dict[str, Any]]]] = {}
    slopes: dict[int, list[dict[str, Any]]] = {}
    with fitz.open(stream=drawn_upright(pdf, report), filetype="pdf") as source, fitz.open() as out:
        def copy(index: int):
            was = source[index]
            sheet = out.new_page(width=was.rect.width, height=was.rect.height)
            sheet.show_pdf_page(sheet.rect, source, index)
            return sheet

        for page in pages:
            at = source[page["page_index"]]
            sheet = out.new_page(width=at.rect.width, height=at.rect.height)
            sheet.insert_image(sheet.rect, stream=fitz.Pixmap(render_colour_coded_trace_overlay(at, page)).tobytes("jpg", jpg_quality=88))
            _words_on(sheet, (14, 14), "Walls blue, doors green, windows orange, open passages yellow, sizes not matched red.")
            for index, rows in frames_read(page).items():
                # frames off an elevation are kept at the floor plan's scale: back to this sheet's own
                k = elevation_to_plan_scale(shared_native_words(source[index]), float(page["mm_per_pt"]))
                frames.setdefault(index, []).extend((k if k and r["at_plan_scale"] else 1.0, r) for r in rows)
            index, rows = slopes_read(page)
            if index is not None:
                slopes.setdefault(index, []).extend(r for r in rows if r not in slopes.get(index, []))
        for index, rows in sorted(frames.items()):
            sheet = copy(index)
            for k, row in rows:
                rect = fitz.Rect(*(v / k for v in row["box"]))
                colour = WINDOW if row["category"] == "window" else PASSAGE if row["category"] == "open_passage" else DOOR
                sheet.draw_rect(rect, color=colour, fill=colour, fill_opacity=0.35, width=1.2)
                if isinstance(row["height_mm"], (int, float)):
                    _words_on(sheet, (rect.x0 + 1, rect.y0 - 2), f"{row['height_mm']:,.0f} high", 6.0)
            _words_on(sheet, (14, 14), "Each frame a height was read from: windows orange, doors green. Sizes printed on the floor plan are not marked here.")
        for index, rows in sorted(slopes.items()):
            sheet = copy(index)
            for row in rows:
                shape = sheet.new_shape()
                shape.draw_polyline([fitz.Point(*p) for p in row["ring"]])
                shape.finish(color=SLOPE, fill=SLOPE, fill_opacity=0.15, width=1.6, closePath=True)
                shape.commit()
                from shapely.geometry import Polygon
                spot = Polygon(row["ring"]).buffer(0).representative_point()
                _words_on(sheet, (spot.x - 20, spot.y), f"{float(row['pitch'] or 0):g} deg, {float(row['area'] or 0):,.1f} m2 on plan", 7.5)
            _words_on(sheet, (14, 14), "Each roof slope measured, with its pitch and its area on plan. A roof plan that fits the floor plan is shown laid over it.")
        if not out.page_count:
            raise ValueError("No measured floor plan to colour.")
        return out.tobytes(garbage=3, deflate=True)


__all__ = ["coloured_sheets", "frames_read", "slopes_read"]
