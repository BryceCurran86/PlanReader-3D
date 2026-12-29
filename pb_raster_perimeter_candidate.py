"""Closed source-raster inside-face review, never physical or metric authority."""
from __future__ import annotations

from pb_shared_native_vector_inventory import picture_info


def source_neutral_line_barrier(rgb, *, pixels_per_pt):
    """Original neutral ink barrier; never extends or closes unpainted runs."""
    import cv2
    import numpy as np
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
    return barrier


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
    barrier = source_neutral_line_barrier(rgb, pixels_per_pt=pixels_per_pt)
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
            return None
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
                        return dx,dy,step
                    break
                if selected[b,a]:
                    break
        return None
    # A junction can lack a straight normal through paint even when the
    # original paint is connected to outside. Recover only bounded four-
    # connected paint paths, not inferred wall faces or opening closures.
    # Keep these receipts separate from the established straight witnesses.
    from collections import deque
    hi, lo = rgb.max(axis=2), rgb.min(axis=2)
    actual_paint = (barrier != 0) & ~selected & (hi <= 150) & (hi-lo <= 22)
    junction_receipts = {}
    def junction_path(x, y, normals, *, paint_start=False):
        if not (0 <= x < width and 0 <= y < height and selected[y,x]):
            return ()
        if paint_start:
            if not (barrier[y,x] and hi[y,x]<=150 and hi[y,x]-lo[y,x]<=22):
                return ()
        elif barrier[y,x]:
            return ()
        key = (x,y,normals,paint_start)
        if key in junction_receipts:
            return junction_receipts[key]
        parents = {}
        queue = deque()
        for dx,dy in normals:
            a,b=x+dx,y+dy
            if 0 <= a < width and 0 <= b < height:
                if paint_start and outside[b,a] and not barrier[b,a] and not selected[b,a] and hi[b,a]>150:
                    result=((x,y),(a,b))
                    junction_receipts[key]=result
                    return result
                if actual_paint[b,a]:
                    parents[(a,b)] = (None,1)
                    queue.append((a,b))
        result = ()
        while queue:
            a,b = queue.popleft()
            parent,depth = parents[(a,b)]
            for dx,dy in directions:
                u,v=a+dx,b+dy
                if not (0 <= u < width and 0 <= v < height) or selected[v,u]:
                    continue
                if outside[v,u] and not barrier[v,u] and (not paint_start or hi[v,u]>150):
                    path=[(u,v),(a,b)]
                    while parent is not None:
                        path.append(parent)
                        parent=parents[parent][0]
                    result=tuple(reversed(path+[(x,y)]))
                    break
                if depth < max_band+1 and actual_paint[v,u] and (u,v) not in parents:
                    parents[(u,v)] = ((a,b),depth+1)
                    queue.append((u,v))
            if result:
                break
        junction_receipts[key] = result
        return result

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
        straight_receipts=[witness(x0+i*sx,y0+i*sy,normals) if normals else None for i in range(n+1)]
        flags=[bool(receipt) for receipt in straight_receipts]
        # Recover corner/junction evidence separately. For a diagonal step
        # both adjacent outward axial directions are eligible, but the path
        # must leave the selected component and stay in actual paint.
        junction_normals = normals or directions
        paths = {}
        partition_paths = {}
        partition_runs = []
        steps=[a and b for a,b in zip(flags,flags[1:])]
        # At a T-junction, the selected union contains the internal partition
        # paint itself. The inner face is locally hidden, not a missing wall.
        # Accept a bounded continuation only between two observed collinear
        # normals with each original painted cross-section verified inside
        # their measured depth interval. Preserve the actual span type.
        i = 0
        while i <= n:
            if flags[i]:
                i += 1
                continue
            first = i
            while i <= n and not flags[i]:
                i += 1
            if first == 0 or i > n or i-first > max_band:
                continue
            before, after = straight_receipts[first-1], straight_receipts[i]
            if before is None or after is None or before[:2] != after[:2]:
                continue
            dx,dy,_ = before
            low_depth, high_depth = sorted((before[2], after[2]))
            candidate = {}
            for j in range(first,i):
                x,y=x0+j*sx,y0+j*sy
                if not (selected[y,x] and barrier[y,x] and hi[y,x] <= 150 and hi[y,x]-lo[y,x] <= 22):
                    break
                # Cross-section depths may differ by an actual painted taper.
                # Every intermediate station must independently reach outside
                # through uninterrupted source paint within the measured
                # anchor depth interval. No interpolation across blank pixels.
                path=[(x,y)]
                for depth in range(1,high_depth+1):
                    a,b=x+dx*depth,y+dy*depth
                    if not (0 <= a < width and 0 <= b < height):
                        break
                    path.append((a,b))
                    if actual_paint[b,a]:
                        continue
                    if low_depth <= depth and outside[b,a] and not barrier[b,a] and not selected[b,a]:
                        candidate[j]=tuple(path)
                    break
                if j not in candidate:
                    break
            if len(candidate)==i-first:
                partition_paths.update(candidate)
                partition_runs.append({"first_sample_index":first, "last_sample_index":i-1,
                                       "before_sample_index":first-1, "after_sample_index":i,
                                       "outward_normal": [dx,dy],
                                       **({"outside_depth":low_depth} if low_depth==high_depth
                                          else {"anchor_outside_depths":[before[2],after[2]]})})
        paint_contact_paths={}
        for i in range(n+1):
            if flags[i] or i in partition_paths:
                continue
            x,y=x0+i*sx,y0+i*sy
            path=junction_path(x,y,junction_normals)
            if path:
                paths[i]=path
            elif selected[y,x] and barrier[y,x] and hi[y,x]<=150 and hi[y,x]-lo[y,x]<=22:
                # A contour following a rasterized jamb/partition join may
                # include a real painted cell rather than free space. Retain
                # that exact contact separately; it does not prove the hidden
                # finished face or the opening's physical identity.
                path=junction_path(x,y,directions,paint_start=True)
                if path:
                    paint_contact_paths[i]=path
        kinds=[]
        for i,straight in enumerate(steps):
            if straight:
                kinds.append("SOURCE_PAINT_OUTSIDE_WITNESSED")
            elif (flags[i] or i in paths or i in partition_paths or i in paint_contact_paths) and (flags[i+1] or i+1 in paths or i+1 in partition_paths or i+1 in paint_contact_paths):
                if i in paint_contact_paths or i+1 in paint_contact_paths:
                    kinds.append("SOURCE_PAINT_BOUNDARY_CONTACT_WITNESSED")
                else:
                    kinds.append("SOURCE_PAINT_PARTITION_JUNCTION_WITNESSED" if i in partition_paths or i+1 in partition_paths else "SOURCE_PAINT_JUNCTION_WITNESSED")
            else:
                kinds.append("UNRESOLVED")
        spans=[]
        start=0
        for stop in range(1,n+1):
            if stop==n or kinds[stop]!=kinds[start]:
                spans.append({"pixel_start": [x0+start*sx,y0+start*sy],
                              "pixel_end": [x0+stop*sx,y0+stop*sy],
                              "steps": stop-start,
                              "status": kinds[start]})
                start=stop
        edges.append({"pixel_start": [x0,y0], "pixel_end": [x1,y1],
                      "steps":n,"witnessed_steps":sum(steps),
                      "junction_witnessed_steps":kinds.count("SOURCE_PAINT_JUNCTION_WITNESSED"),
                      "partition_junction_witnessed_steps":kinds.count("SOURCE_PAINT_PARTITION_JUNCTION_WITNESSED"),
                      "partition_junction_runs":partition_runs,
                      "paint_boundary_contact_steps":kinds.count("SOURCE_PAINT_BOUNDARY_CONTACT_WITNESSED"),
                      "paint_boundary_contact_paths":[{"sample_index":i,"pixel_path":[list(p) for p in path]}
                                                       for i,path in sorted(paint_contact_paths.items())],
                      "partition_junction_paths": [{"sample_index":i,"pixel_path":[list(p) for p in path]} for i,path in sorted(partition_paths.items())],
                      "junction_paths": [{"sample_index":i,"pixel_path":[list(p) for p in path]}
                                         for i,path in sorted(paths.items())
                                         if (i > 0 and kinds[i-1] == "SOURCE_PAINT_JUNCTION_WITNESSED")
                                         or (i < n and kinds[i] == "SOURCE_PAINT_JUNCTION_WITNESSED")],
                      "spans":spans})
    total=sum(e["steps"] for e in edges)
    supported=sum(e["witnessed_steps"] for e in edges)
    junction_supported=sum(e["junction_witnessed_steps"] for e in edges)
    partition_supported=sum(e["partition_junction_witnessed_steps"] for e in edges)
    contact_supported=sum(e["paint_boundary_contact_steps"] for e in edges)
    return {"schema":"raster_boundary_pixel_witness_v3",
            "frame_shape": [height,width],
            "frame_rgb_sha256": hashlib.sha256(np.ascontiguousarray(rgb).tobytes()).hexdigest(),
            "contour_edge_count":len(edges),"lattice_step_count":total,
            "source_paint_outside_witnessed_steps":supported,
            "source_paint_junction_witnessed_steps":junction_supported,
            "source_paint_partition_junction_witnessed_steps":partition_supported,
            "source_paint_boundary_contact_steps":contact_supported,
            "unresolved_steps":total-supported-junction_supported-partition_supported-contact_supported,
            "all_steps_paint_witnessed":bool(total and total==supported+junction_supported+partition_supported+contact_supported),
            "edges":edges,"physical_exterior_authenticated":False,
            "opening_identity_authenticated":False,"commercial_publishable":False}


def _single_raster_viewport(value, page_rect):
    """Normalize a single native page-space scope without clipping source ink."""
    import math
    if not isinstance(value, (tuple, list)):
        return None
    if len(value) == 1 and isinstance(value[0], (tuple, list)):
        value = value[0]
    if len(value) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in value):
        return None
    x0, y0, x1, y1 = map(float, value)
    if not (page_rect.x0 <= x0 < x1 <= page_rect.x1
            and page_rect.y0 <= y0 < y1 <= page_rect.y1):
        return None
    return x0, y0, x1, y1


def trace_source_raster_inside_face_candidate(page, *, source_raster_xrefs, boundary_evidence=None, viewport_pdf_pts=None, source_pixel_lattice=None):
    """Use the native image tile lattice, excluding unrelated vector overlays."""
    import math
    from io import BytesIO
    from PIL import Image
    import numpy as np
    if boundary_evidence is not None:
        boundary_evidence.clear()
    if source_pixel_lattice is not None:
        source_pixel_lattice.clear()
    rect = page.rect
    if page.rotation != 0 or rect.x0 != 0 or rect.y0 != 0 or rect.width <= 0 or rect.height <= 0:
        return (), "raster_perimeter_frame_unavailable"
    viewport = None
    if viewport_pdf_pts is not None:
        viewport = _single_raster_viewport(viewport_pdf_pts, rect)
        if viewport is None:
            return (), "raster_perimeter_viewport_invalid_or_ambiguous"
    tiles = []
    for info in picture_info(page):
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
    # Never crop before tracing: a viewport edge is not a source wall.
    # Only accept the complete full-page contour if every point is strictly
    # inside the unique requested viewport.
    if ring and viewport is not None:
        x0, y0, x1, y1 = viewport
        if not all(x0 < x/sx < x1 and y0 < y/sy < y1 for x, y in ring):
            if boundary_evidence is not None:
                boundary_evidence.clear()
            return (), "raster_perimeter_ring_outside_viewport"
    if boundary_evidence is not None and ring:
        if viewport is not None:
            boundary_evidence["viewport_pdf_pts"] = list(viewport)
        boundary_evidence["pixels_per_pdf_pt"] = [sx,sy]
        boundary_evidence["tile_xrefs"] = sorted({i["xref"] for i in tiles})
        for edge in boundary_evidence["edges"]:
            for span in edge["spans"]:
                span["pdf_start"] = [round(span["pixel_start"][0]/sx,6),round(span["pixel_start"][1]/sy,6)]
                span["pdf_end"] = [round(span["pixel_end"][0]/sx,6),round(span["pixel_end"][1]/sy,6)]
    if source_pixel_lattice is not None and ring:
        source_pixel_lattice.update(rgb=np.asarray(stitched), pixels_per_pt=(sx,sy))
    return tuple((round(x/sx,6),round(y/sy,6)) for x,y in ring),reason
