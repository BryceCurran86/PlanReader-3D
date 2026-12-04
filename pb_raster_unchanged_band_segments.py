"""Perception-only terminal runs of original raster bands with unchanged paint.

No native overlay is interpreted. A changed pixel splits source coverage; it
can never extend or bridge a run. All boxes come from the existing bounded
raster source compiler, and all geometry is in render pixels / PDF points.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math

import cv2
import numpy as np

from pb_raster_opening_source_primitives import (
    MASS_THRESHOLD, RASTER_WALL_BAND_END, RASTER_WALL_BAND_FACE,
    detect_raster_opening_source_primitives,
)
from pb_raster_visible_segment_detector import RasterDetectedSegment, _MIN_LINE_LENGTH_PT
from pb_wall_room_topology_stage_a import DEFAULT_GAP_SNAP_TOLERANCE_PT

UNCHANGED_BAND_IDENTITY_VERSION = "unchanged_terminal_band_v1"
UNCHANGED_BAND_DETECTOR_VERSION = "unchanged_terminal_band_v1"


@dataclass(frozen=True)
class UnchangedRasterBandSegment(RasterDetectedSegment):
    pixel_support_bounds: tuple[int, int, int, int]


def _closed_source_boxes(primitives):
    faces, starts, ends = defaultdict(set), defaultdict(set), set()
    for p in primitives:
        x0, y0, x1, y1 = p.pixel_geometry
        if p.primitive_kind == RASTER_WALL_BAND_FACE:
            if y0 == y1 and x0 < x1:
                faces[("horizontal", x0, x1)].add(y0)
            elif x0 == x1 and y0 < y1:
                faces[("vertical", y0, y1)].add(x0)
        elif p.primitive_kind == RASTER_WALL_BAND_END:
            ends.add(p.pixel_geometry)
            if x0 == x1 and y0 < y1:
                starts[("horizontal", x0, y0)].add(y1)
            elif y0 == y1 and x0 < x1:
                starts[("vertical", y0, x0)].add(x1)
    boxes = set()
    for (axis, lo, hi), offsets in faces.items():
        for a in offsets:
            for b in starts.get((axis, lo, a), ()):
                if b not in offsets:
                    continue
                opposite = (hi, a, hi, b) if axis == "horizontal" else (a, hi, b, hi)
                box = (lo, a, hi, b) if axis == "horizontal" else (a, lo, b, hi)
                if opposite in ends and all(int(v) == v for v in box):
                    boxes.add((axis, tuple(int(v) for v in box)))
    return tuple(sorted(boxes))


from collections import OrderedDict
import hashlib
import threading

_DECODED_PNG_BGR_CACHE_MAX = 4
_DECODED_PNG_BGR_CACHE: "OrderedDict[str, np.ndarray]" = OrderedDict()
_DECODED_PNG_BGR_CACHE_LOCK = threading.Lock()


def _decode_png_bgr_cached(png: bytes) -> np.ndarray | None:
    """Decode immutable PNG bytes to a read-only BGR ndarray with bounded SHA-256 LRU reuse."""
    if not isinstance(png, (bytes, bytearray, memoryview)):
        return None
    raw = bytes(png) if not isinstance(png, bytes) else png
    key = hashlib.sha256(raw).hexdigest()
    with _DECODED_PNG_BGR_CACHE_LOCK:
        cached = _DECODED_PNG_BGR_CACHE.get(key)
        if cached is not None:
            _DECODED_PNG_BGR_CACHE.move_to_end(key)
            return cached
    decoded = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if decoded is None:
        return None
    decoded.flags.writeable = False
    with _DECODED_PNG_BGR_CACHE_LOCK:
        _DECODED_PNG_BGR_CACHE[key] = decoded
        _DECODED_PNG_BGR_CACHE.move_to_end(key)
        while len(_DECODED_PNG_BGR_CACHE) > _DECODED_PNG_BGR_CACHE_MAX:
            _DECODED_PNG_BGR_CACHE.popitem(last=False)
    return decoded


def detect_unchanged_terminal_band_segments(
    image_png: bytes, full_png: bytes, *, dpi: int,
    registration_scale: tuple[float, float] = (1.0, 1.0),
    shadow_inclusive_source_cells: bool = False,
) -> tuple[UnchangedRasterBandSegment, ...]:
    """Return solid unchanged terminal runs; opt-in inclusive source shadow only.

    The production default intentionally retains the historical endpoint-centre
    rule and therefore cannot churn signed source snapshots or W4/host receipts.
    The alternative counts painted SOURCE PIXEL CELLS (not inferred wall
    length), solely for read-only original source-stage diagnostics.
    """
    if type(dpi) is not int or dpi <= 0:
        raise ValueError("positive integer DPI required")
    if type(shadow_inclusive_source_cells) is not bool:
        raise ValueError("shadow source-cell mode must be bool")
    image, full = _decode_png_bgr_cached(image_png), _decode_png_bgr_cached(full_png)
    if image is None or full is None or image.shape != full.shape:
        raise ValueError("matched source render extents required")
    primitives = detect_raster_opening_source_primitives(
        image_png, dpi=dpi, registration_scale=registration_scale,
    )
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    result = set()
    for axis, (x0, y0, x1, y1) in _closed_source_boxes(primitives):
        if min(x0, y0) < 0 or x1 >= image.shape[1] or y1 >= image.shape[0]:
            continue
        if min(x1 - x0, y1 - y0) < 2:
            continue
        a, b = image[y0:y1+1, x0:x1+1], full[y0:y1+1, x0:x1+1]
        g = gray[y0:y1+1, x0:x1+1]
        # Along-axis rows, cross-axis columns. Every retained cross-section
        # must have solid original core and complete unchanged centerline.
        if axis == "horizontal":
            a, b, g = a.transpose(1, 0, 2), b.transpose(1, 0, 2), g.T
        mid = (g.shape[1] - 1) / 2.0
        low, high = math.floor(mid), math.ceil(mid) + 1
        solid = np.all(g[:, 1:-1] < MASS_THRESHOLD, axis=1)
        solid &= np.all(g[:, low:high] < MASS_THRESHOLD, axis=1)
        equal = np.all(a[:, 1:-1] == b[:, 1:-1], axis=(1, 2))
        equal &= np.all(a[:, low:high] == b[:, low:high], axis=(1, 2))
        changes = np.flatnonzero(np.diff(np.r_[False, solid & equal, False]))
        for first, stop in zip(changes[::2], changes[1::2]):
            first, last = int(first), int(stop) - 1
            if first != 0 and stop != len(solid):
                continue
            # The normal producer keeps endpoint-centre distance unchanged.
            # Read-only source shadow may count all actual original RGB-equal
            # pixel CELLS, including both end cells. Neither calculation may
            # become physical wall, metric or quantity authority by itself.
            painted_cells = last - first + (1 if shadow_inclusive_source_cells else 0)
            if painted_cells * 72.0 / dpi < _MIN_LINE_LENGTH_PT:
                continue
            if axis == "horizontal":
                bounds = (x0 + first, y0, x0 + last, y1)
                center = (y0 + y1) / 2.0
                pixel = (float(bounds[0]), center, float(bounds[2]), center)
            else:
                bounds = (x0, y0 + first, x1, y0 + last)
                center = (x0 + x1) / 2.0
                pixel = (center, float(bounds[1]), center, float(bounds[3]))
            geometry = tuple(round(v * 72.0 / dpi, 6) for v in pixel)
            result.add(UnchangedRasterBandSegment(pixel, geometry, axis, bounds))
    return tuple(sorted(result, key=lambda s: (s.orientation, s.geometry_pt, s.pixel_geometry)))



# A separate original-source identity: unlike the ordinary two-ended band
# detector, these are one-ended G17 source flank *candidates*. Their original
# opening, image-region ownership and face/end closure are proven upstream.
ORIGINAL_G17_ONE_END_SOURCE_IDENTITY_VERSION = "original_g17_one_end_paint_v1"
ORIGINAL_G17_ONE_END_SOURCE_DETECTOR_VERSION = "original_g17_one_end_paint_v1"


def detect_original_one_ended_ink_band_segments(
    image_png: bytes, full_png: bytes, *, dpi: int,
    source_closed_flank_boxes,
) -> tuple[UnchangedRasterBandSegment, ...]:
    """Describe actual one-ended original paint without inventing an end cap.

    The source producer must independently prove both original G17 flanks
    through their physical-opening issuer before passing these boxes here.
    This pure pixel observer is NEVER structural-role, W4, host or quantity
    authority. It explicitly cannot accept a drawn bridging line, loose text
    or incomplete unclosed source boxes as a source ownership assertion.
    """
    if type(dpi) is not int or dpi <= 0:
        raise ValueError("positive original-source integer DPI required")
    if not isinstance(source_closed_flank_boxes, (list, tuple)):
        raise ValueError("source-closed flank inventory required")
    image, full = _decode_png_bgr_cached(image_png), _decode_png_bgr_cached(full_png)
    if image is None or full is None or image.shape != full.shape:
        raise ValueError("identical native-frame source renders required")
    found = set()
    seen_boxes = set()
    for item in source_closed_flank_boxes:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("original source flank address malformed")
        axis, bounds = item
        if axis not in ("horizontal", "vertical"):
            raise ValueError("unsupported original flank orientation")
        if (not isinstance(bounds, (list, tuple)) or len(bounds) != 4
                or any(type(v) not in (int, float) or not math.isfinite(v)
                       for v in bounds)):
            raise ValueError("original source flank coordinates invalid")
        source_address = (axis, tuple(float(v) for v in bounds))
        if source_address in seen_boxes:
            raise ValueError("duplicate original G17 source flank address")
        seen_boxes.add(source_address)
        pixel_values = tuple(float(v) * dpi / 72.0 for v in bounds)
        pixel = tuple(int(round(v)) for v in pixel_values)
        if any(abs(a-b)>1e-4 for a,b in zip(pixel_values,pixel)):
            # A source box cannot borrow paint from adjacent raster pixels.
            raise ValueError("original source flank off the authenticated lattice")
        x0,y0,x1,y1 = pixel
        if (x0<0 or y0<0 or x1>=image.shape[1] or y1>=image.shape[0]
                or x1-x0<2 or y1-y0<2):
            continue
        a = image[y0:y1+1, x0:x1+1]
        b = full[y0:y1+1, x0:x1+1]
        gray = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
        middle = ((a.shape[0] if axis=="horizontal" else a.shape[1])-1)/2.0
        lo, hi = math.floor(middle), math.ceil(middle)
        centre = ((slice(lo,hi+1),slice(None)) if axis=="horizontal"
                  else (slice(None),slice(lo,hi+1)))
        core = (slice(1,-1),slice(1,-1))
        solid = bool(np.all(gray[core]<MASS_THRESHOLD)
                     and np.all(gray[centre]<MASS_THRESHOLD))
        unchanged = bool(np.array_equal(a[core],b[core])
                         and np.array_equal(a[centre],b[centre]))
        painted_cells = (x1-x0+1 if axis=="horizontal" else y1-y0+1)
        # Exactly the historical >=4pt rule: count physical printed cells
        # because a 17-cell unmodified band has 4.08pt of actual source ink.
        if (not solid or not unchanged
                or painted_cells*72.0/dpi < _MIN_LINE_LENGTH_PT):
            continue
        # A source-authenticated 17-cell G17 jamb is 4.08pt of actual
        # ORIGINAL ink, although 17 pixel centre addresses span just 3.84pt.
        # If and ONLY if the cell-coverage minimum passes but the centre-span
        # fails the unchanged 4pt source threshold, emit that exact ink-cell
        # outer extent (half a cell at each end). This is observed physical
        # pixel footprint, not an interpolated or guessed wall extension.
        # Longer already-accepted opening flanks retain their old coordinates
        # byte-for-byte. The historic two-ended detector is NEVER changed.
        cell_edge_extent = (
            (painted_cells - 1) * 72.0 / dpi < _MIN_LINE_LENGTH_PT
        )
        inset = 0.5 if cell_edge_extent else 0.0
        if axis=="horizontal":
            mid=(y0+y1)/2.0
            line=(float(x0)-inset,mid,float(x1)+inset,mid)
        else:
            mid=(x0+x1)/2.0
            line=(mid,float(y0)-inset,mid,float(y1)+inset)
        geometry=tuple(round(v*72.0/dpi,6) for v in line)
        found.add(UnchangedRasterBandSegment(
            line,geometry,axis,(x0,y0,x1,y1)))
    return tuple(sorted(found,key=lambda seg:(
        seg.orientation,seg.geometry_pt,seg.pixel_geometry)))

ORIGINAL_G17_JAMB_PARTIAL_IDENTITY_VERSION = "original_g17_jamb_partial_paint_v1"
ORIGINAL_G17_JAMB_PARTIAL_DETECTOR_VERSION = "original_g17_jamb_partial_paint_v1"

# Each source policy has a distinct frozen identity namespace. Adding an
# original nomination must not reindex the historical family.
ORIGINAL_G17_EXACT_ONE_END_IDENTITY_VERSION = "original_g17_exact_one_end_paint_v1"
ORIGINAL_G17_EXACT_PARTIAL_IDENTITY_VERSION = "original_g17_exact_jamb_partial_paint_v1"
ORIGINAL_G17_CORE_STRIP_IDENTITY_VERSION = "original_g17_exact_jamb_core_strip_v1"
OPENING_LOCAL_SOURCE_IDENTITY_VERSIONS = frozenset((
    UNCHANGED_BAND_IDENTITY_VERSION,
    ORIGINAL_G17_ONE_END_SOURCE_IDENTITY_VERSION,
    ORIGINAL_G17_JAMB_PARTIAL_IDENTITY_VERSION,
    ORIGINAL_G17_EXACT_ONE_END_IDENTITY_VERSION,
    ORIGINAL_G17_EXACT_PARTIAL_IDENTITY_VERSION,
    ORIGINAL_G17_CORE_STRIP_IDENTITY_VERSION,
))


def detect_original_jamb_anchored_ink_segments(
    image_png: bytes, full_png: bytes, *, dpi: int,
    original_source_jambs,
    core_strip_recovery_only: bool = False,
) -> tuple[UnchangedRasterBandSegment, ...]:
    """Observe only an uninterrupted painted run touching a SOURCE-OWNED jamb.

    Each item must be issued by the producer's proven G17 pair of face
    primitives and exact perpendicular original end cap. A white/overpainted
    pixel is a HARD terminal: never bridge it to a remote painted component.
    This is a source-ink geometry nomination, never an entire-flank wall role,
    host, frame, second cap, dimension or signed quantity.
    """
    if type(dpi) is not int or dpi <= 0:
        raise ValueError("positive integer original source DPI required")
    if type(core_strip_recovery_only) is not bool:
        raise TypeError("core strip recovery must be explicit bool")
    if not isinstance(original_source_jambs, (tuple, list)):
        raise ValueError("source-issued jamb inventory required")
    source, full = _decode_png_bgr_cached(image_png), _decode_png_bgr_cached(full_png)
    if source is None or full is None or source.shape != full.shape:
        raise ValueError("different source and full render frames")
    emitted = set()
    seen = set()
    for item in original_source_jambs:
        if not isinstance(item, (tuple, list)) or len(item) != 3:
            raise ValueError("source jamb shape missing")
        axis, bounds, source_end = item
        if axis not in ("horizontal", "vertical"):
            raise ValueError("source jamb orientation unavailable")
        if (not isinstance(bounds, (tuple, list)) or len(bounds) != 4
                or any(type(v) not in (int, float) or not math.isfinite(v)
                       for v in bounds)
                or type(source_end) not in (int, float)
                or not math.isfinite(source_end)):
            raise ValueError("invalid original jamb geometry")
        fingerprint = (axis, tuple(float(v) for v in bounds), float(source_end))
        if fingerprint in seen:
            raise ValueError("duplicate source jamb address")
        seen.add(fingerprint)
        x0, y0, x1, y1 = (
            int(round(v * dpi / 72.0)) for v in bounds
        )
        values = tuple(v * dpi / 72.0 for v in bounds)
        if any(abs(v-p)>1e-4 for v,p in zip(values,(x0,y0,x1,y1))):
            raise ValueError("jamb flank not on original raster lattice")
        end_pixel_float = source_end * dpi / 72.0
        end_pixel = int(round(end_pixel_float))
        if abs(end_pixel_float-end_pixel) > 1e-4:
            raise ValueError("source jamb cap off pixel lattice")
        lo, hi = (x0,x1) if axis=="horizontal" else (y0,y1)
        if end_pixel not in (lo,hi):
            raise ValueError("source cap not an original band endpoint")
        if (min(x0,y0)<0 or x1>=source.shape[1] or y1>=source.shape[0]
                or x1-x0<2 or y1-y0<2):
            continue
        a = source[y0:y1+1, x0:x1+1]
        b = full[y0:y1+1, x0:x1+1]
        gray = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
        if axis=="horizontal":
            count=x1-x0+1
            mid=(a.shape[0]-1)/2.0
            low, high=math.floor(mid),math.ceil(mid)
            solid=np.all(gray[1:-1,:]<MASS_THRESHOLD,axis=0)
            solid &= np.all(gray[low:high+1,:]<MASS_THRESHOLD,axis=0)
            equal=np.all(a[1:-1,:,:]==b[1:-1,:,:],axis=(0,2))
            equal &= np.all(a[low:high+1,:,:]==b[low:high+1,:,:],axis=(0,2))
        else:
            count=y1-y0+1
            mid=(a.shape[1]-1)/2.0
            low, high=math.floor(mid),math.ceil(mid)
            solid=np.all(gray[:,1:-1]<MASS_THRESHOLD,axis=1)
            solid &= np.all(gray[:,low:high+1]<MASS_THRESHOLD,axis=1)
            equal=np.all(a[:,1:-1,:]==b[:,1:-1,:],axis=(1,2))
            equal &= np.all(a[:,low:high+1,:]==b[:,low:high+1,:],axis=(1,2))
        eligible = solid & equal
        # Scan from the REAL original source cap inward and stop at first
        # missing/changed pixel. A distant run cannot become a wall flank.
        at_high = end_pixel==hi
        order = range(count-1,-1,-1) if at_high else range(count)
        painted=0
        for i in order:
            if not bool(eligible[i]):
                break
            painted+=1
        if core_strip_recovery_only:
            # An existing full-core run always retains its original identity.
            # A separate source-only strip may rescue a damaged edge, but
            # cannot bridge missing/changed centre paint or assert full width.
            if painted*72.0/dpi >= _MIN_LINE_LENGTH_PT:
                continue
            from pb_raster_opening_source_primitives import POCHE_MIN_PT
            stations = a.transpose(1,0,2) if axis=="horizontal" else a
            rendered = b.transpose(1,0,2) if axis=="horizontal" else b
            high_rgb, low_rgb = stations.max(axis=2), stations.min(axis=2)
            intact = ((high_rgb <= 150) & ((high_rgb-low_rgb) <= 22)
                      & np.all(stations==rendered,axis=2))
            # Never use the antialiased outside edge. Retain the unique
            # continuous strip containing BOTH original centre cells, common
            # to every station since the authenticated jamb cap.
            cross_count = stations.shape[1]
            centre_lo, centre_hi = (cross_count-1)//2, cross_count//2
            left, right = 1, cross_count-2
            min_width = max(2, math.ceil(POCHE_MIN_PT*dpi/72.0))
            painted = 0
            for station in order:
                row = intact[station]
                if not bool(np.all(row[centre_lo:centre_hi+1])):
                    break
                l,r=centre_lo,centre_hi
                while l>left and row[l-1]:
                    l-=1
                while r<right and row[r+1]:
                    r+=1
                if r-l+1 < min_width:
                    break
                left,right=l,r
                painted+=1
            # Use actual centre-to-centre span (the downstream W2 minimum).
            # No half-cell extension, gap fill or width interpolation.
            if (painted-1)*72.0/dpi < _MIN_LINE_LENGTH_PT:
                continue
            if axis=="horizontal":
                y0,y1=y0+left,y0+right
            else:
                x0,x1=x0+left,x0+right
        elif painted*72.0/dpi<_MIN_LINE_LENGTH_PT:
            continue
        first = count-painted if at_high else 0
        last = count-1 if at_high else painted-1
        if axis=="horizontal":
            centre=(y0+y1)/2.0
            line=(float(x0+first),centre,float(x0+last),centre)
            pixel_bounds=(x0+first,y0,x0+last,y1)
        else:
            centre=(x0+x1)/2.0
            line=(centre,float(y0+first),centre,float(y0+last))
            pixel_bounds=(x0,y0+first,x1,y0+last)
        point_line=tuple(round(v*72.0/dpi,6) for v in line)
        emitted.add(UnchangedRasterBandSegment(
            line,point_line,axis,pixel_bounds))
    return tuple(sorted(emitted,key=lambda v:(
        v.orientation,v.geometry_pt,v.pixel_geometry)))


def band_segment_already_observed(segment, ordinary_segments, *, dpi: int, ordinary_dpi: int) -> bool:
    """Avoid a second representation of the same already captured solid run.

    This is nomination deduplication, not physical wall equivalence. Existing
    source contact at either real band end is enough to withhold a redundant
    nomination; it does not grant that source or its W4 owner host authority.
    The original topology snap bound is used only for nomination suppression.
    """
    bounds = tuple(v * 72.0 / dpi for v in segment.pixel_support_bounds)
    tol = 72.0 / dpi + 72.0 / ordinary_dpi
    x0, y0, x1, y1 = segment.geometry_pt
    for old in ordinary_segments:
        if old.orientation != segment.orientation:
            continue
        a, b, c, d = old.geometry_pt
        if segment.orientation == 'horizontal':
            overlap = min(c, x1) - max(a, x0)
            contact = min(abs(a-x0), abs(a-x1), abs(c-x0), abs(c-x1))
            covered = a <= x0 + tol and c >= x1 - tol
            if (overlap > 72.0/dpi
                    and (covered or contact <= DEFAULT_GAP_SNAP_TOLERANCE_PT)
                    and bounds[1] - tol <= b <= bounds[3] + tol):
                return True
        else:
            overlap = min(d, y1) - max(b, y0)
            contact = min(abs(b-y0), abs(b-y1), abs(d-y0), abs(d-y1))
            covered = b <= y0 + tol and d >= y1 - tol
            if (overlap > 72.0/dpi
                    and (covered or contact <= DEFAULT_GAP_SNAP_TOLERANCE_PT)
                    and bounds[0] - tol <= a <= bounds[2] + tol):
                return True
    return False


def band_segment_exactly_observed(segment, ordinary_segments, *, dpi: int, ordinary_dpi: int) -> bool:
    """Deduplicate identical source geometry without suppressing alternatives.

    A touching or nearby coarse-DPI line is not the same observed original
    span. Retain every nonidentical nomination for downstream source-owned
    role/equivalence resolution. This function grants no physical identity.
    """
    if any(type(v) is not int or v <= 0 for v in (dpi, ordinary_dpi)):
        raise ValueError("positive original source integer DPIs required")
    return any(old.orientation == segment.orientation
               and tuple(old.geometry_pt) == tuple(segment.geometry_pt)
               for old in ordinary_segments)


@dataclass(frozen=True, order=True)
class RasterFinishedFacePairCandidate:
    """Two observed, parallel raster paint boundaries, never a wall or room seal.

    Bounds are half-open pixel CELL bounds. No end cap, room, structural role,
    physical identity or finish extent is inferred from the end of a run.
    """
    orientation: str
    pixel_cell_bounds: tuple[int, int, int, int]
    face_segments_pdf_pts: tuple[tuple[float, float, float, float], ...]
    commercial_quantity_authority: bool = False


def detect_unchanged_raster_finished_face_pairs(
    image_png: bytes, full_png: bytes, *, dpi: int,
) -> tuple[RasterFinishedFacePairCandidate, ...]:
    """Recover parallel native paint faces even when junctions lack end caps.

    Unlike the terminal-band detector, this emits only the two observed sides.
    Every slice is solid neutral dark original paint with unchanged RGB and
    unchanged light pixels on both sides. A changed pixel, edge of the render,
    or altered cross-section splits a run. Nothing bridges missing paint.
    """
    from pb_raster_opening_source_primitives import (
        POCHE_MIN_PT, BAND_MAX_THICKNESS_PT, MAX_PRIMITIVES,
    )
    if type(dpi) is not int or dpi <= 0:
        raise ValueError("positive original-source integer DPI required")
    image, full = _decode_png_bgr_cached(image_png), _decode_png_bgr_cached(full_png)
    if image is None or full is None or image.shape != full.shape:
        raise ValueError("matched original raster render extents required")
    # Bound memory and work before allocating the per-pixel witness masks.
    if image.shape[0] * image.shape[1] > 25_000_000:
        raise ValueError("raster face-pair pixel safety bound exceeded")
    high = image.max(axis=2)
    low = image.min(axis=2)
    dark = (high <= 125) & ((high - low) <= 20)
    light = low >= 200
    unchanged = np.all(image == full, axis=2)
    min_thick = max(2, round(POCHE_MIN_PT * dpi / 72))
    max_thick = round(BAND_MAX_THICKNESS_PT * dpi / 72)
    min_span = max(2, math.ceil(_MIN_LINE_LENGTH_PT * dpi / 72))
    scale = 72.0 / dpi
    result = set()
    for axis, mask, clear, equal in (
        ("horizontal", dark.T, light.T, unchanged.T),
        ("vertical", dark, light, unchanged),
    ):
        active = {}
        def emit(bounds, first, stop):
            low_edge, high_edge = bounds
            if stop - first < max(min_span, 2 * (high_edge - low_edge)):
                return
            if axis == "horizontal":
                box = (first, low_edge, stop, high_edge)
                edges = ((first, low_edge, stop, low_edge),
                         (first, high_edge, stop, high_edge))
            else:
                box = (low_edge, first, high_edge, stop)
                edges = ((low_edge, first, low_edge, stop),
                         (high_edge, first, high_edge, stop))
            result.add(RasterFinishedFacePairCandidate(
                axis, box, tuple(tuple(round(v * scale, 6) for v in e) for e in edges),
            ))
            if len(result) > MAX_PRIMITIVES // 2:
                raise ValueError("raster face-pair primitive safety bound exceeded")
        for station, profile in enumerate(mask):
            # Dark runs are determined before applying the overlay check. An
            # occluded core must not be reinterpreted as a thinner new band.
            transitions = np.flatnonzero(np.diff(profile, prepend=False, append=False))
            current = set()
            for lo, hi in zip(transitions[::2], transitions[1::2]):
                lo, hi = int(lo), int(hi)
                if not (min_thick <= hi - lo <= max_thick and lo > 0 and hi < len(profile)):
                    continue
                if not (clear[station, lo-1] and clear[station, hi]):
                    continue
                if not bool(np.all(equal[station, lo-1:hi+1])):
                    continue
                current.add((lo, hi))
            for bounds in active.keys() - current:
                emit(bounds, active[bounds], station)
            active = {bounds: active.get(bounds, station) for bounds in current}
        for bounds, first in active.items():
            emit(bounds, first, len(mask))
    return tuple(sorted(result))



def cross_render_lines_share_exact_painted_span(
    fine_line, coarse_line, image_png, full_png, *, dpi, ordinary_dpi,
) -> bool:
    """Both complete source centre spans must occupy one uninterrupted paint strip.

    This is a pixel witness, not a wall equivalence decision. Endpoints must
    agree within the combined half-cell sampling uncertainty; no snap,
    extension, missing pixel, coloured ink or native overlay is accepted.
    """
    if (type(dpi) is not int or type(ordinary_dpi) is not int
            or dpi <= ordinary_dpi or ordinary_dpi <= 0):
        return False
    def axis_line(values):
        if (not isinstance(values,(tuple,list)) or len(values)!=4
                or any(type(v) not in (int,float) or not math.isfinite(v) for v in values)):
            return None
        x0,y0,x1,y1=values
        if y0==y1 and x0!=x1:
            return (0,min(x0,x1),max(x0,x1),y0)
        if x0==x1 and y0!=y1:
            return (1,min(y0,y1),max(y0,y1),x0)
        return None
    a,b=axis_line(fine_line),axis_line(coarse_line)
    if a is None or b is None or a[0]!=b[0]:
        return False
    # The transverse offset is authenticated by common paint, not distance.
    # Longitudinal extent is strictly limited to sampling roundoff.
    tolerance=36.0/dpi+36.0/ordinary_dpi+1e-6
    if abs(a[1]-b[1])>tolerance or abs(a[2]-b[2])>tolerance:
        return False
    if abs(a[3]-b[3])>72.0/dpi+72.0/ordinary_dpi+1e-6:
        return False
    if min(a[2],b[2])-max(a[1],b[1])<_MIN_LINE_LENGTH_PT:
        return False
    image,full=_decode_png_bgr_cached(image_png),_decode_png_bgr_cached(full_png)
    if image is None or full is None or image.shape!=full.shape:
        return False
    l,h=round(min(a[1],b[1])*dpi/72.0),round(max(a[2],b[2])*dpi/72.0)
    c,d=round(min(a[3],b[3])*dpi/72.0),round(max(a[3],b[3])*dpi/72.0)
    x0,y0,x1,y1=(l,c,h,d) if a[0]==0 else (c,l,d,h)
    if not (0<=x0<=x1<image.shape[1] and 0<=y0<=y1<image.shape[0]):
        return False
    pixels=image[y0:y1+1,x0:x1+1]
    hi,lo=pixels.max(axis=2),pixels.min(axis=2)
    return bool(np.all((hi<=150)&((hi-lo)<=22)) and np.array_equal(pixels,full[y0:y1+1,x0:x1+1]))
