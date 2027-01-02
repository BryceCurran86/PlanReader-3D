"""The floor plan itself as a picture the 3D editor can lay under the house, one for each storey.

Each is cut to the plan and turned the way the model stands. Beside it go the size of a dot and where its first one lies, so a click on the
picture is a place in the house."""
from __future__ import annotations

from typing import Any, Mapping

import fitz

LONGEST_PX = 3000
ROUND_IT_M = 1.0
NAME = "plan_picture_{page}.png"


def plan_pictures(pdf: bytes, report: Mapping[str, Any], design: Mapping[str, Any], workspace_id: str = "") -> tuple[dict[str, Any] | None, dict[str, bytes]]:
    """What the manifest says of the pictures, and the pictures by file name. None where the design does not say where its storeys lie."""
    from pb_sheet_orientation import drawn_upright

    frames = ((design.get("orderedGeometrySummary") or {}).get("planFrames")) or []
    if not frames:
        return None, {}
    pages = {int(p["page_index"]): p for p in report.get("pages") or () if p.get("page_index") is not None}
    storeys, files, drawn = [], {}, {}
    with fitz.open(stream=drawn_upright(pdf, report), filetype="pdf") as doc:
        for f in frames:
            n, scale = int(f["page"]), float(f["metresPerPt"])
            page = pages.get(n)
            if page is None or n >= len(doc) or scale <= 0:
                continue
            if n not in drawn:
                made = _cut(doc[n], page, scale)
                if made is None:
                    continue
                drawn[n] = made
                files[NAME.format(page=n)] = made["png"]
            d = drawn[n]
            storeys.append({"levelId": f["levelId"], "page": n, "widthPx": d["w"], "heightPx": d["h"], "metresPerPx": round(scale / d["zoom"], 8),
                            "originX": round(d["x0"] * scale - float(f["fromX"]), 4), "originZ": round(d["y0"] * scale - float(f["fromZ"]), 4),
                            "url": picture_url(workspace_id, n)})
    return ({"storeys": storeys}, files) if storeys else (None, {})


def picture_url(workspace_id: str, page: int) -> str:
    return f"/api/editor/workspaces/{workspace_id}/plan-picture/{page}"


def _cut(sheet: fitz.Page, page: Mapping[str, Any], scale: float) -> dict[str, Any] | None:
    rings = [r.get("polygon_pdf_pts") or () for r in page.get("regions") or ()] + [(page.get("exterior_wall_envelope") or {}).get("outer_ring_pdf_pts") or ()]
    points = [(float(p[0]), float(p[1])) for ring in rings for p in ring]
    if len(points) < 3:
        return None
    rim = ROUND_IT_M / scale
    turned = sheet.rotation                                         # the model stands in the sheet's own axes, before it is turned to be read
    sheet.set_rotation(0)
    try:
        box = fitz.Rect(min(x for x, _ in points) - rim, min(y for _, y in points) - rim, max(x for x, _ in points) + rim, max(y for _, y in points) + rim) & sheet.rect
        if box.is_empty:
            return None
        zoom = LONGEST_PX / max(box.width, box.height)
        # whole dots, so that the first dot lies exactly where it is said to
        shot = sheet.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=box, alpha=False)
        return {"png": shot.tobytes("png"), "w": shot.width, "h": shot.height, "zoom": zoom, "x0": shot.x / zoom, "y0": shot.y / zoom}
    finally:
        sheet.set_rotation(turned)


__all__ = ["NAME", "picture_url", "plan_pictures"]
