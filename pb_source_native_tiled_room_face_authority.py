"""Native PDF tile-faced room candidate, owned by physical ink and two raster reads.

This is a reusable ORIGINAL PlanReader source witness, not a parallel takeoff
engine, quantity issuer, estimate, or benchmark lookup.  The original PDF
drawings prove each boundary; OCR may NAME a bounded scope but cannot create it.
An ambiguous or unowned scope returns no source-owned room face.
"""
from __future__ import annotations

from pb_shared_native_vector_inventory import shared_native_drawings

from dataclasses import dataclass
import io
import math
import re
from collections.abc import Sequence
from typing import Any

import fitz
from PIL import Image
from shapely.geometry import Point, Polygon

from pb_portable_raster_ocr_authority import RapidOCRBackend
from pb_source_coincident_fixture_boundary_support_shadow import (
    evaluate_coincident_fixture_boundary_support_shadow,
)
from pb_source_multi_wall_open_room_face_shadow import (
    MarkedOpeningOrFinishThresholdInput,
    MultiWallOpenRoomFaceResult,
    SourceWallSegmentInput,
    compose_multi_wall_open_room_face_shadow,
)
from pb_source_same_page_figured_scale_shadow import (
    DEFAULT_MAX_REL_SCALE_TOLERANCE,
    OrthogonalFiguredSpanWitness,
    SamePageFiguredScaleReport,
    ShadowRoomMetricEstimate,
    corroborate_same_page_figured_scale_shadow,
    measure_room_face_from_same_page_scale_shadow,
)

SOURCE_PRIMITIVE_CAP = 20_000
SOURCE_SNAP_PT = 2.5
# PDF-native coordinate float32 jitter is not a physical wall/junction snap.
# This tolerance is 25,000 times smaller than SOURCE_SNAP_PT.
SOURCE_PDF_FLOAT_EPS_PT = 0.0001


@dataclass(frozen=True)
class NativeTiledRoomFace:
    page_number: int
    source_boundary_path_id: int
    room_label: str
    source_bbox_pts: tuple[float, float, float, float]
    finished_width_pts: float
    finished_depth_pts: float
    wall_support_source_path_ids: tuple[int, ...]
    hatch_support_source_path_ids: tuple[int, ...]
    raster_ocr_render_dpis: tuple[int, ...]
    physical_source_verified: bool = True
    commercial_permission: bool = False
    polygon_pdf_pts: tuple[tuple[float, float], ...] = ()
    boundary_source_path_ids: tuple[int, ...] = ()


def _norm_room_label(word: str) -> str:
    return re.sub(r"[^A-Z0-9 ]", "", str(word).upper()).strip()


def _segments(path: dict[str, Any]) -> tuple[tuple[float, float, float, float], ...]:
    result = []
    for item in path.get("items", ()):
        if not isinstance(item, (tuple, list)) or len(item) < 3 or item[0] != "l":
            return ()
        try:
            x1, y1, x2, y2 = (float(item[1].x), float(item[1].y),
                             float(item[2].x), float(item[2].y))
        except (ValueError, TypeError, AttributeError):
            return ()
        if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
            return ()
        if min(abs(x1 - x2), abs(y1 - y2)) > 0.1:
            return ()
        if math.hypot(x1 - x2, y1 - y2) < 0.1:
            return ()
        result.append((x1, y1, x2, y2))
    return tuple(result)


def _candidate_ring(path: dict[str, Any]):
    if (
        type(path) is not dict or path.get("type") != "s"
        or tuple(path.get("color") or ()) != (0.0, 0.0, 0.0)
        or not isinstance(path.get("width"), (float, int))
        or not 0.12 <= float(path["width"]) <= 0.6
    ):
        return None
    items = path.get("items", ())
    if not isinstance(items, (list, tuple)) or not 8 <= len(items) <= 64:
        return None
    segments = _segments(path)
    if len(segments) != len(items):
        return None
    for previous, next_seg in zip(segments, segments[1:]):
        if math.dist(previous[2:], next_seg[:2]) > 0.1:
            return None
    if math.dist(segments[-1][2:], segments[0][:2]) > 0.1:
        return None
    polygon = Polygon(tuple((seg[0], seg[1]) for seg in segments))
    if not polygon.is_valid or not polygon.is_simple:
        return None
    x0, y0, x1, y1 = polygon.bounds
    w, h = x1 - x0, y1 - y0
    if (
        w < 35 or h < 35 or w > 350 or h > 350
        or not 0.25 < w / h < 4.0
        or polygon.area < 600 or polygon.area / (w * h) < 0.85
    ):
        return None

    horizontals = sorted((
        (min(x, X), max(x, X), (y + Y) / 2)
        for x, y, X, Y in segments
        if abs(y - Y) <= 0.1
    ), key=lambda z: z[1] - z[0], reverse=True)
    if not horizontals:
        return None
    longest = horizontals[0]
    if longest[1] - longest[0] < 0.65 * w:
        return None
    equal_longest = [
        item for item in horizontals
        if abs((item[1] - item[0]) - (longest[1] - longest[0])) <= 0.1
    ]
    if any(
        abs(item[0] - longest[0]) > 0.1
        or abs(item[1] - longest[1]) > 0.1
        for item in equal_longest
    ):
        return None
    verticals = sorted((
        (min(y, Y), max(y, Y), (x + X) / 2)
        for x, y, X, Y in segments
        if abs(x - X) <= 0.1
    ), key=lambda z: z[1] - z[0], reverse=True)
    matching = sorted({round(item[2], 3) for item in equal_longest})
    if len(matching) == 2 and matching[1] - matching[0] >= 0.7 * h:
        # Preserve the existing source-CAD grouping/quantity precision.
        # The rounded boundary may exceed the raw float32 polygon by <0.0001pt,
        # far below the physical snap threshold. Validate that difference
        # numerically rather than rejecting a genuinely native closed face.
        top, bottom = matching
    elif verticals and verticals[0][1] - verticals[0][0] >= 0.7 * h:
        top, bottom = verticals[0][:2]
    else:
        return None
    box = (longest[0], top, longest[1], bottom)
    if (not 0 < box[2] - box[0] <= w
            or not 0 < box[3] - box[1] <= h + SOURCE_PDF_FLOAT_EPS_PT):
        return None
    return polygon, box


def _side_support(drawings, bbox):
    x0, y0, x1, y1 = bbox
    sides = (("L", x0, y0, y1), ("R", x1, y0, y1),
             ("T", y0, x0, x1), ("B", y1, x0, x1))
    found = {}
    for side, at, start, end in sides:
        intervals = []
        for path_id, path in enumerate(drawings):
            if (
                path.get("type") != "s" or
                tuple(path.get("color") or ()) != (0.0, 0.0, 0.0) or
                not isinstance(path.get("width"), (float, int)) or
                not 0.72 <= float(path["width"]) <= 2.4
            ):
                continue
            rect = path.get("rect")
            if rect is None:
                continue
            if side in ("L", "R"):
                if rect.x0 > at + SOURCE_SNAP_PT or rect.x1 < at - SOURCE_SNAP_PT:
                    continue
            else:
                if rect.y0 > at + SOURCE_SNAP_PT or rect.y1 < at - SOURCE_SNAP_PT:
                    continue
            for X, Y, XX, YY in _segments(path):
                if side in ("L", "R"):
                    if abs(X - XX) > 0.1 or abs(X - at) > SOURCE_SNAP_PT:
                        continue
                    low, high = min(Y, YY), max(Y, YY)
                else:
                    if abs(Y - YY) > 0.1 or abs(Y - at) > SOURCE_SNAP_PT:
                        continue
                    low, high = min(X, XX), max(X, XX)
                lo, hi = max(start, low), min(end, high)
                if hi - lo > 0.1:
                    intervals.append((lo, hi, path_id))
        if not intervals:
            return ()
        intervals.sort()
        union = []
        for lo, hi, _ in intervals:
            if not union or lo > union[-1][1] + .05:
                union.append([lo, hi])
            else:
                union[-1][1] = max(union[-1][1], hi)
        covered = sum(b - a for a, b in union) / (end - start)
        if covered < 0.40:
            return ()
        found[side] = tuple(idx for _, _, idx in intervals)
    return tuple(sorted({idx for ids in found.values() for idx in ids}))


def _tiled_hatch_ids(drawings, box):
    x0, y0, x1, y1 = box
    h, v = set(), set()
    used = 0
    for path_id, path in enumerate(drawings):
        if (
            path.get("type") != "s"
            or tuple(path.get("color") or ()) != (0.0, 0.0, 0.0)
            or not isinstance(path.get("width"), (float, int))
            or not .1 <= float(path["width"]) <= .6
        ):
            continue
        rect = path.get("rect")
        if rect is None or (rect.x1 < x0 or rect.x0 > x1
                            or rect.y1 < y0 or rect.y0 > y1):
            continue
        for X, Y, XX, YY in _segments(path):
            used += 1
            if used > SOURCE_PRIMITIVE_CAP:
                return ()
            if (
                min(X, XX) <= x0 + .2 or max(X, XX) >= x1 - .2 or
                min(Y, YY) <= y0 + .2 or max(Y, YY) >= y1 - .2
            ):
                continue
            length = math.hypot(X - XX, Y - YY)
            if not 4 <= length <= 20:
                continue
            if abs(X - XX) < .1:
                v.add(path_id)
            if abs(Y - YY) < .1:
                h.add(path_id)
    if len(h) < 12 or len(v) < 12 or len(h | v) < 20:
        return ()
    return tuple(sorted(h | v))


def _source_ocr_label(page: fitz.Page, polygon, bbox, room_label: str, ocr):
    """Return only independently agreeing original raster label witnesses.

    The original Q5446 ground ENS is confidently ENS on 216/360 dpi but
    slightly below threshold at 288. One uncertain view may abstain without
    erasing two independent strong reads; conflicting room labels or locations
    always ABSTAIN, even if two other views support the requested name.
    """
    observed: list[tuple[int, float, float]] = []
    room_words = frozenset({
        "ENS", "BATH", "LDRY", "LAUNDRY", "WC", "POWDER", "BED",
        "BEDROOM", "LIVING", "FAMILY", "MEALS", "KITCHEN",
        "WIR", "GARAGE", "GUEST", "OFFICE", "ENTRY", "MPR",
    })
    from shapely.prepared import prep as _prep_geom

    prepared_polygon = _prep_geom(polygon)
    for dpi in (216, 288, 360):
        clip = fitz.Rect(*bbox) + (-2.0, -2.0, 2.0, 2.0)
        pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72),
                              clip=clip, alpha=False)
        try:
            if hasattr(pix, "samples") and hasattr(pix, "n") and hasattr(pix, "width") and hasattr(pix, "height"):
                mode = "RGB" if pix.n == 3 else ("L" if pix.n == 1 else "RGBA")
                image = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
                if mode != "RGB":
                    image = image.convert("RGB")
            else:
                image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
        finally:
            del pix
        matches = []
        for line in ocr.extract_lines(image, dpi=dpi):
            if line.confidence is None or line.confidence < .90:
                continue
            cx = clip.x0 + (line.bbox_pt[0] + line.bbox_pt[2]) / 2
            cy = clip.y0 + (line.bbox_pt[1] + line.bbox_pt[3]) / 2
            if not prepared_polygon.contains(Point(cx, cy)):
                continue
            text = _norm_room_label(line.text)
            if text != room_label and text in room_words:
                # A confident different room name must never be outvoted.
                # Fixture labels and door dimensions are not room identities.
                return None
            if text == room_label:
                matches.append((cx, cy))
        if len(matches) > 1:
            return None
        if matches:
            observed.append((dpi, *matches[0]))
    if len(observed) < 2 or any(
        math.dist(a[1:], b[1:]) > SOURCE_SNAP_PT
        for i, a in enumerate(observed) for b in observed[i + 1:]
    ):
        return None
    return tuple(dpi for dpi, _, _ in observed)


def _fixture_backed_full_face(drawings, bbox, support):
    """Extend a hatch face over a built-in fixture only with original wall/frame ink.

    The known hatch-front line is not a room wall. A unique perpendicular
    continuation on both exact inner faces, a complete rear edge with native
    wall returns and a fully framed gap, plus nested fixture outlines within
    the added band must agree. No expected area or room name is consulted.
    """
    if (not support.supported
            or support.support_mode != "three_structural_walls_plus_coincident_fixture_edge"):
        return None
    side = support.coincident_fixture_side
    if side not in {"L", "R", "T", "B"}:
        return None
    x0,y0,x1,y1 = bbox
    across = (y0,y1) if side in {"L","R"} else (x0,x1)
    origin = {"L":x0,"R":x1,"T":y0,"B":y1}[side]
    sign = -1 if side in {"L","T"} else 1
    span = across[1]-across[0]
    if not all(math.isfinite(v) for v in bbox) or x1<=x0 or y1<=y0:
        return None
    eps = .02  # native coordinate precision, not a wall search/snap distance
    def uv(x,y):
        u,v = (y,x) if side in {"L","R"} else (x,y)
        return u-across[0], sign*(v-origin)
    def xy(u,v):
        a,b = u+across[0], origin+sign*v
        return (b,a) if side in {"L","R"} else (a,b)
    segments = []
    fixture_boxes = []
    for idx,path in enumerate(drawings):
        width = path.get("width")
        if (path.get("type") != "s" or tuple(path.get("color") or ()) != (0.,0.,0.)
                or not isinstance(width,(int,float)) or not .12 <= width <= 2.4):
            continue
        for a,b,c,d in _segments(path):
            u,v = uv(a,b); U,V = uv(c,d)
            if abs(u-U)<=eps or abs(v-V)<=eps:
                segments.append((u,v,U,V,idx,width))
        # A native rectangular/quadrilateral fixture symbol, not a guessed
        # hatch continuation. Two nested outlines independently corroborate it.
        items=path.get("items",())
        if (len(items)==1 and items[0][0] in {"qu","re"} and width < .72
                and path.get("rect") is not None):
            r=path["rect"]
            if items[0][0]=="qu":
                q=items[0][1]
                corners=((r.x0,r.y0),(r.x0,r.y1),(r.x1,r.y0),(r.x1,r.y1))
                if any(not any(math.dist(tuple(point),c)<=eps for c in corners) for point in q):
                    continue
            a,b=uv(r.x0,r.y0); c,d=uv(r.x1,r.y1)
            fixture_boxes.append((min(a,c),min(b,d),max(a,c),max(b,d),idx))
    # Two existing inner-wall strokes must extend beyond the hatch front and
    # terminate at precisely the same transverse coordinate.
    ends=[]
    for at in (0.,span):
        ends.append([(max(v,V),i) for u,v,U,V,i,w in segments
                     if w>=.72 and abs(u-at)<=eps and abs(U-at)<=eps
                     and min(v,V)<=eps and 2.5<max(v,V)<=35.])
    depths={round((a+b)/2,3) for a,_ in ends[0] for b,_ in ends[1] if abs(a-b)<=eps}
    matches=[]
    for depth in depths:
        left=[i for a,i in ends[0] if abs(a-depth)<=eps]
        right=[i for a,i in ends[1] if abs(a-depth)<=eps]
        rear=[]
        for u,v,U,V,i,w in segments:
            if abs(v-depth)<=eps and abs(V-depth)<=eps:
                lo,hi=sorted((u,U))
                if lo>=-eps and hi<=span+eps and hi-lo>eps:
                    rear.append((max(0.,lo),min(span,hi),i,w))
        # No independently drawn structural divider may cross the added strip.
        if any(w>=.72 and (
            (abs(v-V)<=eps and eps<v<depth-eps and min(u,U)<span-eps and max(u,U)>eps)
            or (abs(u-U)<=eps and eps<u<span-eps and min(v,V)<depth-eps and max(v,V)>eps)
        ) for u,v,U,V,i,w in segments):
            continue
        # Genuine wall returns at both jamb ends and one gap with a thin
        # original inner frame, a parallel outer frame, and both end caps.
        ls=[x for x in rear if x[3]>=.72 and x[0]<=eps]
        rs=[x for x in rear if x[3]>=.72 and x[1]>=span-eps]
        if not ls or not rs: continue
        l=max(x[1] for x in ls); r=min(x[0] for x in rs)
        if l<=eps or r>=span-eps or r-l<=eps: continue
        frames=[i for a,b,i,w in rear if w<.72 and abs(a-l)<=eps and abs(b-r)<=eps]
        if not frames: continue
        outers=[((v+V)/2,i) for u,v,U,V,i,w in segments
                if w<.72 and abs(v-V)<=eps and depth+eps<v<=depth+12.
                and abs(min(u,U)-l)<=eps and abs(max(u,U)-r)<=eps]
        frame_ids=[]
        for outer,oid in outers:
            caps=[[i for u,v,U,V,i,w in segments if w<.72
                   and abs(u-at)<=eps and abs(U-at)<=eps
                   and abs(min(v,V)-depth)<=eps and abs(max(v,V)-outer)<=eps]
                  for at in (l,r)]
            if all(caps): frame_ids.extend([oid,*caps[0],*caps[1]])
        if not frame_ids: continue
        fixtures=[x for x in fixture_boxes if x[0]>eps and x[1]>eps
                  and x[2]<span-eps and x[3]<depth-eps]
        nested=[(a[4],b[4]) for a in fixtures for b in fixtures
                if a[0]<b[0] and a[1]<b[1] and a[2]>b[2] and a[3]>b[3]
                and (a[2]-a[0])>=.5*span and (a[3]-a[1])>=.5*depth
                and all(abs(v-w)<2.5 for v,w in zip(a[:4],b[:4]))]
        if len(nested)!=1: continue
        p,q=xy(0.,depth),xy(span,depth)
        full=(min(x0,p[0],q[0]),min(y0,p[1],q[1]),max(x1,p[0],q[0]),max(y1,p[1],q[1]))
        ids=tuple(sorted(set((*left,*right,*frames,*frame_ids,*nested[0],
                              *(x[2] for x in (*ls,*rs))))))
        matches.append((full,ids))
    return matches[0] if len(matches)==1 else None


def find_unique_native_tiled_room_face(
    *,
    page: fitz.Page,
    page_number: int,
    room_label: str,
    allow_coincident_fixture_boundary: bool = True,
    source_sha256: str | None = None,
) -> NativeTiledRoomFace | None:
    """One physical, uniquely named, cross-ink corroborated tile region.

    No caller-supplied OCR words, geometry, benchmark IDs or expected areas.
    This returns a NON-COMMERCIAL source-face witness; semantic and metric
    authorization remain independent issuer gates.
    """
    if type(allow_coincident_fixture_boundary) is not bool:
        raise ValueError("allow_coincident_fixture_boundary must be an explicit boolean")
    if type(page_number) is not int or page_number < 1:
        return None
    if source_sha256 is not None:
        if (
            type(source_sha256) is not str
            or len(source_sha256) != 64
            or any(c not in "0123456789abcdefABCDEF" for c in source_sha256)
        ):
            return None
        resolved_sha = source_sha256.lower()
    else:
        resolved_sha = "0" * 64
    label = _norm_room_label(room_label)
    if not label or len(label) > 32:
        return None
    drawings = shared_native_drawings(page)
    if len(drawings) > SOURCE_PRIMITIVE_CAP:
        return None
    ocr = RapidOCRBackend()
    if not ocr.is_available():
        return None
    matches = []
    for path_id, path in enumerate(drawings):
        candidate = _candidate_ring(path)
        if candidate is None:
            continue
        polygon, box = candidate
        supports = _side_support(drawings, box)
        hatch_ids = _tiled_hatch_ids(drawings, box)
        if not hatch_ids:
            continue
        fixture_support = None
        if not supports and allow_coincident_fixture_boundary:
            fixture_support = evaluate_coincident_fixture_boundary_support_shadow(
                drawings=drawings,
                bbox_pts=box,
                source_sha256=resolved_sha,
                page_number=page_number,
                hatch_support_count=len(hatch_ids),
                exclude_ring_path_id=path_id,
                structural_snap_pt=SOURCE_SNAP_PT,
            )
            if fixture_support.supported:
                supports = fixture_support.all_support_path_ids
        if not supports:
            continue
        accepted_dpis = _source_ocr_label(page, polygon, polygon.bounds, label, ocr)
        if accepted_dpis is None:
            continue
        extension = (_fixture_backed_full_face(drawings, box, fixture_support)
                     if fixture_support is not None and fixture_support.supported else None)
        if extension is not None:
            full, extension_ids = extension
            x0,y0,x1,y1 = full
            # Keep the independently read hatch-room label and all original
            # support IDs. The added band is proven by wall/frame and fixture
            # ink, not by a second OCR read of the fixture's own label.
            ids = tuple(sorted(set((*supports, *extension_ids, path_id))))
            matches.append(NativeTiledRoomFace(
                page_number=page_number, source_boundary_path_id=path_id,
                room_label=label, source_bbox_pts=full,
                finished_width_pts=x1-x0, finished_depth_pts=y1-y0,
                wall_support_source_path_ids=ids,
                hatch_support_source_path_ids=hatch_ids,
                raster_ocr_render_dpis=accepted_dpis,
                polygon_pdf_pts=((x0,y0),(x1,y0),(x1,y1),(x0,y1)),
                boundary_source_path_ids=ids,
            ))
            continue
        matches.append(NativeTiledRoomFace(
            page_number=page_number, source_boundary_path_id=path_id,
            room_label=label, source_bbox_pts=box,
            # Preserve accepted original-source quantity precision across
            # source-native float jitter, not a new metric or scale authority.
            finished_width_pts=round(box[2] - box[0], 5),
            finished_depth_pts=round(box[3] - box[1], 5),
            wall_support_source_path_ids=supports,
            hatch_support_source_path_ids=hatch_ids,
            raster_ocr_render_dpis=accepted_dpis,
        ))
    return matches[0] if len(matches) == 1 else None


def native_polygon_boundary_coverage(polygon_pts, drawings, path_ids, *, tolerance_pts=0.15):
    """Recheck each polygon edge against its retained original wall paths.

    Only native straight segments on the same axis can own an edge; endpoint
    contacts, transverse crossings and invented links cannot supply coverage.
    """
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    if not math.isfinite(tolerance_pts) or not 0 < tolerance_pts <= 0.15:
        return False
    poly = Polygon(polygon_pts)
    if not poly.is_valid or poly.area <= 0 or not path_ids:
        return False
    if any(type(i) is not int or not 0 <= i < len(drawings) for i in path_ids):
        return False
    segments = []
    for i in set(path_ids):
        for item in drawings[i].get("items", ()):
            if item[0] == "l":
                segments.append((tuple(item[1]), tuple(item[2])))
            elif item[0] == "re":
                r = item[1]
                corners = [(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1)]
                segments.extend(zip(corners, corners[1:]+corners[:1]))
    # Reconstruct structural paired faces independently from retained paths.
    # Keep the original indices, and never admit unrelated drawing ink.
    from pb_layered_wall_doorway_room_ring_shadow import (
        _collect_stroke_pair_strips, _collect_merged_collinear_dark_face_strips,
    )
    selected = set(path_ids)
    owned_drawings = [row if i in selected else {} for i,row in enumerate(drawings)]
    # The collectors independently require paired structural native strokes.
    strips = (_collect_stroke_pair_strips(owned_drawings)
              + _collect_merged_collinear_dark_face_strips(owned_drawings))
    for strip in strips:
        if not set(strip.native_path_indices()) <= selected:
            continue
        corners = list(strip.polygon.exterior.coords)
        segments.extend(zip(corners,corners[1:]))
    coords = list(poly.exterior.coords)
    for a,b in zip(coords,coords[1:]):
        edge = LineString((a,b))
        length = edge.length
        if length <= 1e-8:
            return False
        ux,uy = (b[0]-a[0])/length,(b[1]-a[1])/length
        supports = []
        for c,d in segments:
            span = math.hypot(d[0]-c[0],d[1]-c[1])
            if span <= 1e-8 or abs(ux*(d[1]-c[1])-uy*(d[0]-c[0]))/span > .001:
                continue
            if max(abs(ux*(v[1]-a[1])-uy*(v[0]-a[0])) for v in (c,d)) > tolerance_pts:
                continue
            lo,hi = sorted((ux*(v[0]-a[0])+uy*(v[1]-a[1]) for v in (c,d)))
            lo,hi = max(0.,lo),min(length,hi)
            if hi > lo:
                supports.append(LineString(((lo,0),(hi,0))))
        if not supports or length-unary_union(supports).length > tolerance_pts:
            return False
    return True


# Page divisors for a window centred on the printed room name, widest first.
LABEL_WINDOW_PAGE_DIVISORS = (1, 2, 3, 4, 5, 6)


def _label_window_scopes(drawings, page, page_number, anchor):
    """The two widest windows around the printed room name within the ink cap.

    Used only where the canonical tracer found no closed exterior to crop by.
    A window limits which ink is read; it proves nothing about the room.
    """
    from pb_external_footprint_first_trace import bound_native_drawings_to_window
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    scopes = []
    for divisor in LABEL_WINDOW_PAGE_DIVISORS:
        half_w, half_h = width / divisor / 2, height / divisor / 2
        window = (max(0.0, anchor.x - half_w), max(0.0, anchor.y - half_h),
                  min(width, anchor.x + half_w), min(height, anchor.y + half_h))
        if not (window[0] < window[2] and window[1] < window[3]):
            return ()
        scope = bound_native_drawings_to_window(
            drawings, native_bbox=window, page_index=page_number-1)
        if scope.status == "CANDIDATE":
            scopes.append((scope, window))
            if len(scopes) == 2:
                return tuple(scopes)
    # One reading cannot show that the window did not shape the room.
    return ()


def _rings_agreed_by_both_windows(readings):
    """Rings strictly inside both windows with exactly the same outline in both.

    The wider window reads more ink, so it may credit more wall paths to the
    same edge; every path the narrower one credits must still be among them.
    """
    def outline(ring):
        return tuple((round(x, 4), round(y, 4)) for x, y in ring.polygon_pdf_pts)

    def inside(ring, window):
        return all(window[0] < x < window[2] and window[1] < y < window[3]
                   for x, y in ring.polygon_pdf_pts)

    (wide, wide_window), (narrow, narrow_window) = readings
    confirmed = {outline(ring): set(ring.bounding_wall_path_indices)
                 for ring in narrow if inside(ring, narrow_window)}
    return tuple(
        ring for ring in wide
        if inside(ring, wide_window) and outline(ring) in confirmed
        and confirmed[outline(ring)] <= set(ring.bounding_wall_path_indices))


def find_footprint_bounded_native_tiled_room_face(
    *, pdf_bytes: bytes, source_sha256: str, page: fitz.Page,
    page_number: int, room_label: str,
    require_plan_tile_hatch: bool = True,
) -> NativeTiledRoomFace | None:
    """Recover physical geometry; material authorization remains with the issuer.

    A named specification scope may independently establish the finish.
    The default still requires genuine in-polygon hatch evidence.
    """
    if type(require_plan_tile_hatch) is not bool:
        raise TypeError("require_plan_tile_hatch must be boolean")
    from pb_canonical_source_trace_runtime import (
        canonical_external_footprint_trace,
        trace_canonical_source_bytes,
    )
    from pb_external_footprint_first_trace import (
        bound_native_drawings_to_footprint,
    )
    from pb_layered_wall_doorway_room_ring_shadow import build_layered_wall_doorway_room_rings
    from pb_migration_contracts import EvidenceResolutionStatus
    from pb_source_ocr_glyph_fastpath import get_source_words_with_glyph_fastpath
    from shapely.geometry import LineString
    from hashlib import sha256
    if sha256(pdf_bytes).hexdigest() != source_sha256 or page.number != page_number-1:
        return None
    label = _norm_room_label(room_label)
    if not label:
        return None
    # Label discovery is only a candidate selector; independently verify inside
    # the actual polygon below. Preserve original path IDs through the crop.
    words = get_source_words_with_glyph_fastpath(page, dpi=216)
    anchors = [Point((w[0]+w[2])/2, (w[1]+w[3])/2)
               for w in words if _norm_room_label(w[4]) == label]
    if len(anchors) != 1:
        return None
    canonical_trace = trace_canonical_source_bytes(
        pdf_bytes,
        page_number - 1,
        expected_source_sha256=source_sha256,
        include_preview_png=False,
    )
    trace = canonical_external_footprint_trace(canonical_trace)
    drawings = shared_native_drawings(page)
    def rings_in(scope):
        return build_layered_wall_doorway_room_rings(
            scope.drawings, source_sha256=source_sha256, page_index=page_number-1,
            dark_painted_wall_source=True, door_jamb_returns=True,
            jamb_caps_must_be_wall_ends=True, wall_mounted_symbol_exclusion=True,
            sliding_leaf_frame_closure=True, aperture_complete_closures=True).rings

    if trace.status == "CANDIDATE":
        scope = bound_native_drawings_to_footprint(
            drawings, trace=trace, expected_source_sha256=source_sha256)
        if scope.status != "CANDIDATE":
            return None
        rings = rings_in(scope)
        retained = set(scope.selected_source_path_indices)
    else:
        # An open exterior is not evidence against one fully enclosed room.
        # The exterior only crops a dense page here, so read the ink around the
        # printed name instead and require two different crops to agree.
        windows = _label_window_scopes(drawings, page, page_number, anchors[0])
        if not windows:
            return None
        rings = _rings_agreed_by_both_windows(tuple(
            (rings_in(scope), window) for scope, window in windows))
        retained = set(windows[0][0].selected_source_path_indices)
    matches = []
    ocr = RapidOCRBackend()
    if not ocr.is_available():
        return None
    for ring in rings:
        if (ring.status is not EvidenceResolutionStatus.CANDIDATE
                or ring.hole_count or ring.bounding_closure_ids
                or len(ring.edge_owner_ids) != len(ring.polygon_pdf_pts)
                or not all(ring.edge_owner_ids)
                or not ring.bounding_wall_path_indices
                or not set(ring.bounding_wall_path_indices) <= retained):
            continue
        poly = Polygon(ring.polygon_pdf_pts)
        if not poly.is_valid or poly.area <= 0 or not poly.contains(anchors[0]):
            continue
        if not require_plan_tile_hatch and not native_polygon_boundary_coverage(
            ring.polygon_pdf_pts, drawings, ring.bounding_wall_path_indices,
        ):
            continue
        # Hatch evidence must be inside the polygon, not just its bounding box.
        hatch = tuple(i for i in _tiled_hatch_ids(drawings, poly.bounds)
                      if any(poly.contains(LineString(((x,y),(X,Y))))
                             for x,y,X,Y in _segments(drawings[i])))
        if len(hatch) < 20:
            if require_plan_tile_hatch:
                continue
            hatch = ()
        dpis = _source_ocr_label(page, poly, poly.bounds, label, ocr)
        if not dpis:
            continue
        x0,y0,x1,y1 = poly.bounds
        ids = tuple(sorted(set(ring.bounding_wall_path_indices)))
        matches.append(NativeTiledRoomFace(
            page_number, ids[0], label, tuple(poly.bounds), x1-x0, y1-y0,
            ids, hatch, dpis, polygon_pdf_pts=tuple(ring.polygon_pdf_pts),
            boundary_source_path_ids=ids))
    return matches[0] if len(matches)==1 else None


def compose_multi_wall_open_room_face_evidence(
    *,
    wall_segments: tuple[SourceWallSegmentInput, ...] | list[SourceWallSegmentInput],
    thresholds: tuple[MarkedOpeningOrFinishThresholdInput, ...] | list[MarkedOpeningOrFinishThresholdInput],
    room_label: str,
    room_label_anchor_pts: tuple[float, float],
    source_sha256: str,
    page_id: str,
    viewport_id: str,
    mm_per_pt_x: float | None = None,
    mm_per_pt_y: float | None = None,
) -> MultiWallOpenRoomFaceResult:
    """Generic multi-wall room-face evidence entrypoint for non-single-path rooms.

    Returns a NON-COMMERCIAL shadow candidate (commercial_projection_allowed=False).
    """
    return compose_multi_wall_open_room_face_shadow(
        wall_segments=wall_segments,
        thresholds=thresholds,
        room_label=room_label,
        room_label_anchor_pts=room_label_anchor_pts,
        source_sha256=source_sha256,
        page_id=page_id,
        viewport_id=viewport_id,
        mm_per_pt_x=mm_per_pt_x,
        mm_per_pt_y=mm_per_pt_y,
    )


@dataclass(frozen=True)
class NativeTiledRoomFaceSamePageScaleShadowResult:
    """Shadow-only consumer wiring linking a verified room face to viewport-bound same-page scale."""

    status: str  # "SHADOW_ROOM_FACE_SCALE_CORROBORATED" | "ABSTAINED"
    room_label: str
    page_number: int
    viewport_id: str
    scale_report: SamePageFiguredScaleReport
    metric_estimate: ShadowRoomMetricEstimate | None
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    shadow_only: bool = True

    def __post_init__(self) -> None:
        if self.commercial_projection_allowed is not False:
            raise ValueError("NativeTiledRoomFaceSamePageScaleShadowResult cannot authorize commercial projection")
        if self.takeoff_eligible is not False:
            raise ValueError("NativeTiledRoomFaceSamePageScaleShadowResult cannot be takeoff-eligible")
        if self.shadow_only is not True:
            raise ValueError("NativeTiledRoomFaceSamePageScaleShadowResult must remain shadow_only=True")


def corroborate_native_tiled_room_face_same_page_scale_shadow(
    *,
    face: NativeTiledRoomFace,
    source_sha256: str,
    target_viewport_id: str,
    page_rect_pts: tuple[float, float, float, float],
    same_page_witnesses: tuple[OrthogonalFiguredSpanWitness, ...] | list[OrthogonalFiguredSpanWitness],
    target_viewport_bbox_pdf_pts: tuple[float, float, float, float] | None = None,
    reference_mm_per_pt_x: float | None = None,
    reference_mm_per_pt_y: float | None = None,
    reference_page_rect_pts: tuple[float, float, float, float] | None = None,
    max_rel_tolerance: float = DEFAULT_MAX_REL_SCALE_TOLERANCE,
) -> NativeTiledRoomFaceSamePageScaleShadowResult:
    """Source-neutral shadow consumer wiring for viewport-bound same-page orthogonal scale.

    Requires an already-verified NativeTiledRoomFace plus explicit same-page, same-viewport
    source-owned orthogonal figured-span witnesses. Never authorizes commercial projection.
    """
    if (
        not isinstance(face, NativeTiledRoomFace)
        or not face.physical_source_verified
        or face.commercial_permission
    ):
        empty_report = corroborate_same_page_figured_scale_shadow(
            source_sha256="",
            page_number=0,
            target_viewport_id="",
            page_rect_pts=(0.0, 0.0, 1.0, 1.0),
            witnesses=(),
        )
        return NativeTiledRoomFaceSamePageScaleShadowResult(
            status="ABSTAINED",
            room_label="",
            page_number=0,
            viewport_id="",
            scale_report=empty_report,
            metric_estimate=None,
            reason_codes=("unverified_or_invalid_native_tiled_room_face",),
        )

    scale_report = corroborate_same_page_figured_scale_shadow(
        source_sha256=source_sha256,
        page_number=face.page_number,
        target_viewport_id=target_viewport_id,
        page_rect_pts=page_rect_pts,
        witnesses=same_page_witnesses,
        target_viewport_bbox_pdf_pts=target_viewport_bbox_pdf_pts,
        target_room_bbox_pdf_pts=face.source_bbox_pts,
        reference_mm_per_pt_x=reference_mm_per_pt_x,
        reference_mm_per_pt_y=reference_mm_per_pt_y,
        reference_page_rect_pts=reference_page_rect_pts,
        max_rel_tolerance=max_rel_tolerance,
    )
    if scale_report.status != "CORROBORATED_SAME_PAGE_FIGURED_SCALE_SHADOW":
        return NativeTiledRoomFaceSamePageScaleShadowResult(
            status="ABSTAINED",
            room_label=face.room_label,
            page_number=face.page_number,
            viewport_id=scale_report.viewport_id,
            scale_report=scale_report,
            metric_estimate=None,
            reason_codes=scale_report.reason_codes,
        )

    estimate = measure_room_face_from_same_page_scale_shadow(
        scale_report=scale_report,
        finished_width_pts=face.finished_width_pts,
        finished_depth_pts=face.finished_depth_pts,
    )
    if estimate.status != "SHADOW_METRIC_COMPUTED":
        return NativeTiledRoomFaceSamePageScaleShadowResult(
            status="ABSTAINED",
            room_label=face.room_label,
            page_number=face.page_number,
            viewport_id=scale_report.viewport_id,
            scale_report=scale_report,
            metric_estimate=estimate,
            reason_codes=estimate.reason_codes,
        )

    return NativeTiledRoomFaceSamePageScaleShadowResult(
        status="SHADOW_ROOM_FACE_SCALE_CORROBORATED",
        room_label=face.room_label,
        page_number=face.page_number,
        viewport_id=scale_report.viewport_id,
        scale_report=scale_report,
        metric_estimate=estimate,
        reason_codes=tuple(sorted(set(scale_report.reason_codes) | set(estimate.reason_codes))),
    )
