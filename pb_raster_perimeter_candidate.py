"""Closed source-raster inside-face review, never physical or metric authority."""
from __future__ import annotations


def trace_closed_inside_face_pixels(rgb, *, pixels_per_pt, boundary_evidence=None):
    """Trace bounded free space using observed neutral ink, without gap closing.

    The selected component is a review candidate only: furniture and title
    blocks can also enclose pixels. No exterior role or opening is certified.
    """
    import math
    import cv2
    import numpy as np
    if boundary_evidence is not None:
        boundary_evidence.clear()
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or
            rgb.ndim != 3 or rgb.shape[2] != 3 or
            not math.isfinite(pixels_per_pt) or pixels_per_pt <= 0 or
            rgb.shape[0] * rgb.shape[1] > 25_000_000):
        return (), "raster_perimeter_invalid_frame"
    hi, lo = rgb.max(axis=2), rgb.min(axis=2)
    dark = ((hi <= 125) & (hi - lo <= 20)).astype(np.uint8)
    length = max(3, round(8.4 * pixels_per_pt))
    thickness = max(2, round(1.2 * pixels_per_pt))
    h = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((thickness, length), np.uint8)) & dark
    v = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((length, thickness), np.uint8)) & dark
    barrier = h | v
    neutral = ((hi <= 150) & (hi - lo <= 22)).astype(np.uint8)
    for ink, anchor, dest in ((neutral, h, barrier), (neutral.T, v.T, barrier.T)):
        for i, line in enumerate(ink):
            edges = np.flatnonzero(np.diff(line, prepend=0, append=0))
            for a, b in zip(edges[::2], edges[1::2]):
                if b-a >= length and anchor[i, a:b].sum() >= max(2, round(4.8*pixels_per_pt)):
                    dest[i, a:b] = 1
    # All barrier pixels remain actual source ink. No morphological closing,
    # Hough extension, guessed door closure, or enclosing box is used.
    _, labels, _, _ = cv2.connectedComponentsWithStats(1-barrier, connectivity=4)
    border = np.unique(np.concatenate((labels[0], labels[-1], labels[:,0], labels[:,-1])))
    outside = np.isin(labels, border[border != 0])
    inside = (labels != 0) & ~outside
    internal = np.zeros_like(barrier)
    external = np.zeros_like(barrier)
    max_band = max(2, round(8.4 * pixels_per_pt))
    for mask, out, ins, dest, ext in ((barrier, outside, inside, internal, external),
            (barrier.T, outside.T, inside.T, internal.T, external.T)):
        for i, row in enumerate(mask):
            edges = np.flatnonzero(np.diff(row, prepend=0, append=0))
            for a,b in zip(edges[::2], edges[1::2]):
                if a == 0 or b >= len(row) or b-a > max_band:
                    continue
                if ins[i,a-1] and ins[i,b]:
                    dest[i,a:b] = 1
                if (ins[i,a-1] and out[i,b]) or (out[i,a-1] and ins[i,b]):
                    ext[i,a:b] = 1
    # Retain internal partition paint only where bounded on both sides.
    enclosed = (inside | ((internal != 0) & (external == 0))).astype(np.uint8)
    count, groups, stats, _ = cv2.connectedComponentsWithStats(enclosed, connectivity=4)
    substantial = [i for i in range(1, count) if stats[i,4] >= 1600*pixels_per_pt**2]
    if not substantial:
        return (), "raster_perimeter_no_substantial_closed_region"
    substantial.sort(key=lambda i: int(stats[i,4]), reverse=True)
    biggest = substantial[0]
    if any(stats[i,4] >= .1*stats[biggest,4] for i in substantial[1:]):
        return (), "raster_perimeter_competing_closed_regions"
    contours, _ = cv2.findContours((groups==biggest).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if len(contours) != 1:
        return (), "raster_perimeter_contour_unavailable"
    ring = tuple((int(x), int(y)) for x,y in contours[0].reshape(-1,2))
    from shapely.geometry import Polygon
    polygon = Polygon(ring) if len(ring) >= 4 else None
    if polygon is None or not polygon.is_valid or polygon.area <= 0:
        return (), "raster_perimeter_invalid_cycle"
    if boundary_evidence is not None:
        boundary_evidence.update(_audit_boundary_pixels(
            ring, groups == biggest, barrier, outside, rgb,
            max_band=max_band,
        ))
    return ring, "raster_closed_inside_face_candidate_unverified"


def _audit_boundary_pixels(ring, selected, barrier, outside, rgb, *, max_band):
    """Certify observed pixel transitions, NOT physical wall or opening roles.

    Each contour sample must be inside the chosen component and adjacent to
    original neutral paint, with a straight uninterrupted paint run ending
    in border-connected free space. Test only directions facing out of the
    chosen component. A corner or partition join without such a witness is
    explicitly unresolved. Never extend a span or close a gap to pass a gate.
    """
    import hashlib
    import numpy as np
    height, width = selected.shape
    directions = ((0, -1), (1, 0), (0, 1), (-1, 0))
    def witness(x, y, normals):
        if not (0 <= x < width and 0 <= y < height and selected[y,x] and not barrier[y,x]):
            return False
        for dx, dy in normals:
            a,b = x+dx,y+dy
            if not (0 <= a < width and 0 <= b < height) or selected[b,a]:
                continue
            for step in range(1, max_band+2):
                a,b = x+dx*step,y+dy*step
                if not (0 <= a < width and 0 <= b < height):
                    break
                if not barrier[b,a]:
                    if step > 1 and outside[b,a]:
                        return True
                    break
                if selected[b,a]:
                    break
        return False
    # CHAIN_APPROX_SIMPLE compresses only horizontal, vertical and diagonal
    # lattice steps. Re-expand each exact edge; do not use rounded sampling.
    edges = []
    for (x0,y0),(x1,y1) in zip(ring, ring[1:]+ring[:1]):
        dx,dy=x1-x0,y1-y0
        n=max(abs(dx),abs(dy))
        if not n or (dx and dy and abs(dx)!=abs(dy)):
            raise ValueError("invalid original contour edge")
        sx,sy=dx//n,dy//n
        normals = tuple((a,b) for a,b in directions if a*sx+b*sy == 0)
        # A diagonal corner is a pixel stair step, not a straight certified
        # wall face. Leave it unresolved rather than select a normal for it.
        flags=[bool(normals) and witness(x0+i*sx,y0+i*sy,normals) for i in range(n+1)]
        # Each step is supported only if both endpoints have witnesses.
        # Preserve partial edges with exact subspan coordinates.
        steps=[a and b for a,b in zip(flags,flags[1:])]
        spans=[]
        start=0
        for stop in range(1,n+1):
            if stop==n or steps[stop]!=steps[start]:
                spans.append({"pixel_start": [x0+start*sx,y0+start*sy],
                              "pixel_end": [x0+stop*sx,y0+stop*sy],
                              "steps": stop-start,
                              "status": "SOURCE_PAINT_OUTSIDE_WITNESSED" if steps[start] else "UNRESOLVED"})
                start=stop
        edges.append({"pixel_start": [x0,y0], "pixel_end": [x1,y1],
                      "steps":n,"witnessed_steps":sum(steps),"spans":spans})
    total=sum(e["steps"] for e in edges)
    supported=sum(e["witnessed_steps"] for e in edges)
    return {"schema":"raster_boundary_pixel_witness_v1",
            "frame_shape": [height,width],
            "frame_rgb_sha256": hashlib.sha256(np.ascontiguousarray(rgb).tobytes()).hexdigest(),
            "contour_edge_count":len(edges),"lattice_step_count":total,
            "source_paint_outside_witnessed_steps":supported,
            "unresolved_steps":total-supported,
            "all_steps_paint_witnessed":bool(total and total==supported),
            "edges":edges,"physical_exterior_authenticated":False,
            "opening_identity_authenticated":False,"commercial_publishable":False}


def trace_source_raster_inside_face_candidate(page, *, source_raster_xrefs, boundary_evidence=None):
    """Use the native image tile lattice, excluding unrelated vector overlays."""
    import math
    from io import BytesIO
    from PIL import Image
    import numpy as np
    if boundary_evidence is not None:
        boundary_evidence.clear()
    rect = page.rect
    if page.rotation != 0 or rect.x0 != 0 or rect.y0 != 0 or rect.width <= 0 or rect.height <= 0:
        return (), "raster_perimeter_frame_unavailable"
    tiles = []
    for info in page.get_image_info(xrefs=True):
        xref = info.get("xref")
        if xref not in source_raster_xrefs or type(xref) is not int or xref <= 0:
            continue
        x0,y0,x1,y1 = info["bbox"]
        if (x1-x0)*(y1-y0) < .04*rect.get_area():
            continue
        a,b,c,d,e,f = info["transform"]
        if abs(b)>1e-4 or abs(c)>1e-4 or a<=0 or d<=0:
            return (), "raster_perimeter_transform_unavailable"
        tiles.append(info)
    if len(tiles)<4:
        return (), "raster_perimeter_tiles_incomplete"
    # Use native sampling, not a reduced preview. Refuse unbounded frames.
    scale = min(300/72, min(min(i["width"]/(i["bbox"][2]-i["bbox"][0]),
                                i["height"]/(i["bbox"][3]-i["bbox"][1])) for i in tiles))
    width,height=round(rect.width*scale),round(rect.height*scale)
    if min(width,height)<1 or width*height>25_000_000:
        return (), "raster_perimeter_frame_exceeds_cap"
    sx,sy=width/rect.width,height/rect.height
    stitched=Image.new("RGB",(width,height),"white")
    covered=np.zeros((height,width),dtype=bool)
    for info in tiles:
        x0,y0,x1,y1=info["bbox"]
        a,b,c,d=round(x0*sx),round(y0*sy),round(x1*sx),round(y1*sy)
        if not (0<=a<c<=width and 0<=b<d<=height) or covered[b:d,a:c].any():
            return (), "raster_perimeter_tiles_overlap_or_outside"
        try:
            with Image.open(BytesIO(page.parent.extract_image(info["xref"])["image"])) as image:
                stitched.paste(image.convert("RGB").resize((c-a,d-b),Image.Resampling.NEAREST),(a,b))
        except (KeyError, ValueError, OSError, TypeError):
            return (), "raster_perimeter_tile_decode_failed"
        covered[b:d,a:c]=True
    if not covered.all():
        return (), "raster_perimeter_tiles_incomplete"
    ring, reason = trace_closed_inside_face_pixels(np.asarray(stitched),pixels_per_pt=min(sx,sy), boundary_evidence=boundary_evidence)
    if boundary_evidence is not None and ring:
        boundary_evidence["pixels_per_pdf_pt"] = [sx,sy]
        boundary_evidence["tile_xrefs"] = sorted({i["xref"] for i in tiles})
        for edge in boundary_evidence["edges"]:
            for span in edge["spans"]:
                span["pdf_start"] = [round(span["pixel_start"][0]/sx,6),round(span["pixel_start"][1]/sy,6)]
                span["pdf_end"] = [round(span["pixel_end"][0]/sx,6),round(span["pixel_end"][1]/sy,6)]
    return tuple((round(x/sx,6),round(y/sy,6)) for x,y in ring),reason
