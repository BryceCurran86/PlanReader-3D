"""Exterior shopfront / curtain-wall glazing runs as footprint continuity only.

A commercial shopfront is drawn as a narrow band of thin parallel strokes
(glass and frame lines) running along the building line, broken into panels
by mullions, with a printed window code beside it. Unlike a punched window it
has no wall fill on either side of each pane, so the paired-chevron window
detector cannot host it and the exterior shell stays open.

This producer recognises such a run from source geometry alone:

* two or more thin, dark, solid, axis-aligned stroke tracks, parallel and no
  more than ``MAX_BAND_WIDTH_PT`` apart (a frame, not a wall band);
* panel breaks (mullions) at matching positions on at least two tracks;
* a printed window code beside the run;
* a native wall band within reach at BOTH ends of the run;
* the tag is claimed by this band alone: a tag reachable from two different
  parallel bands is ambiguous and nothing is emitted for it.

Gaps inside the run (posts, columns, an opening whose glazing line continues
on another track) are joined only up to ``2 * band width``. The output is the
existing :class:`WindowFootprintBridge` so every downstream filter (host
membership, viewport scoping, endpoint review) applies unchanged. It is
topology only: never a physical wall, never a measurement.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, asdict
from typing import Any, Mapping, Sequence

from pb_source_window_footprint_continuity import (
    WindowFootprintBridge,
    _WINDOW_CODE,
    _DOOR_CODE,
    _words,
)

MAX_STROKE_WIDTH_PT = 0.6
MAX_DARK_CHANNEL = 0.3
MIN_SEGMENT_PT = 2.0
TRACK_KEY_PT = 0.05
MULLION_GAP_PT = 4.0
MIN_BAND_WIDTH_PT = 1.5
MAX_BAND_WIDTH_PT = 12.0
MIN_RUN_PT = 60.0
MIN_SHARED_BREAKS = 2
BREAK_MATCH_PT = 0.6
LABEL_REACH_PT = 40.0
MIN_TWO_TRACK_FRACTION = 0.5


def _pt(value: Any) -> tuple[float, float] | None:
    try:
        if hasattr(value, "x") and hasattr(value, "y"):
            x, y = float(value.x), float(value.y)
        else:
            x, y = float(value[0]), float(value[1])
    except (OverflowError, TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return x, y


def _is_thin_dark_solid(row: Mapping[str, Any]) -> bool:
    color = row.get("color")
    if not isinstance(color, (tuple, list)) or len(color) < 3:
        return False
    try:
        channels = tuple(float(c) for c in color[:3])
        if not all(math.isfinite(c) and 0.0 <= c <= MAX_DARK_CHANNEL for c in channels):
            return False
        width = float(row.get("width"))
    except (OverflowError, TypeError, ValueError):
        return False
    if not math.isfinite(width) or not 0.0 <= width <= MAX_STROKE_WIDTH_PT:
        return False
    dashes = str(row.get("dashes") or "").strip()
    if dashes and not dashes.startswith("[]"):
        return False
    return True


def _segments(drawings: Sequence[Mapping[str, Any] | object]):
    """Yield (axis, track coordinate, lo, hi, path id) for thin dark strokes."""
    for idx, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not _is_thin_dark_solid(row):
            continue
        items = row.get("items", ())
        if not isinstance(items, (list, tuple)):
            continue
        for item in items:
            if not isinstance(item, (list, tuple)) or len(item) < 3 or item[0] != "l":
                continue
            a, b = _pt(item[1]), _pt(item[2])
            if a is None or b is None:
                continue
            if abs(a[0] - b[0]) < 0.1 and abs(a[1] - b[1]) >= MIN_SEGMENT_PT:
                yield "v", a[0], min(a[1], b[1]), max(a[1], b[1]), idx
            elif abs(a[1] - b[1]) < 0.1 and abs(a[0] - b[0]) >= MIN_SEGMENT_PT:
                yield "h", a[1], min(a[0], b[0]), max(a[0], b[0]), idx


def _merge(intervals: Sequence[tuple[float, float]], tol: float) -> list[list[float]]:
    out: list[list[float]] = []
    for lo, hi in sorted(intervals):
        if out and lo <= out[-1][1] + tol:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return out


def _breaks(intervals: Sequence[tuple[float, float]], lo: float, hi: float) -> list[float]:
    """Mid-points of short panel breaks (mullions) inside [lo, hi]."""
    raw = _merge(intervals, 0.2)
    out = []
    for (a0, a1), (b0, b1) in zip(raw, raw[1:]):
        gap = b0 - a1
        if 0.2 < gap <= MULLION_GAP_PT and lo < a1 and b0 < hi:
            out.append(0.5 * (a1 + b0))
    return out


def _valid_host_path_ids(bar: Any) -> frozenset[int]:
    path_reader = getattr(bar, "native_path_indices", None)
    if callable(path_reader):
        try:
            path_ids = path_reader()
        except (OverflowError, TypeError, ValueError):
            return frozenset()
    else:
        path_ids = getattr(bar, "path_indices", None) or (
            getattr(bar, "path_index", None),
        )
    if not isinstance(path_ids, (tuple, list, set, frozenset)) or not path_ids:
        return frozenset()
    if any(
        type(path_id) is not int or path_id < 0
        for path_id in path_ids
    ):
        return frozenset()
    return frozenset(path_ids)


def _coincident_terminal_candidates(matches, *, axis: str, outward: float):
    """Collapse only source-connected representations of one terminal plane.

    A tie in distance is not enough. Every tied representation must own
    valid native paths, terminate at the same native station, and be
    connected to the others by both common native ownership and contact
    on that station. Unrelated or merely nearby walls remain ambiguous.
    """
    if not matches:
        return ()
    ordered = sorted(matches, key=lambda item: item[0])
    nearest = ordered[0][0]
    tied = [item for item in ordered
            if math.isclose(nearest, item[0], rel_tol=0., abs_tol=TRACK_KEY_PT)]
    if len(tied) == 1:
        return tuple(tied)
    from shapely.geometry import box

    eps = 1e-6  # numerical contact only; never a drawing-distance snap
    end_index = (2 if outward < 0 else 0) if axis == "h" else (
        3 if outward < 0 else 1
    )
    bounds = [bar.polygon.bounds for _, bar in tied]
    station = bounds[0][end_index]
    if any(abs(bb[end_index] - station) > eps for bb in bounds):
        return ()
    across = (1, 3) if axis == "h" else (0, 2)
    lo = min(bb[across[0]] for bb in bounds)
    hi = max(bb[across[1]] for bb in bounds)
    strip = (box(station-eps, lo, station+eps, hi) if axis == "h"
             else box(lo, station-eps, hi, station+eps))
    owners = [_valid_host_path_ids(bar) for _, bar in tied]
    if any(not ids or getattr(bar, "path_index", None) not in ids
           for (_, bar), ids in zip(tied, owners)):
        return ()
    contacts = [bar.polygon.intersection(strip) for _, bar in tied]
    if any(contact.is_empty for contact in contacts):
        return ()
    reached = {0}
    pending = [0]
    while pending:
        i = pending.pop()
        for j in range(len(tied)):
            if j not in reached and owners[i] & owners[j] and (
                contacts[i].distance(contacts[j]) <= eps
            ):
                reached.add(j)
                pending.append(j)
    return tuple(tied) if len(reached) == len(tied) else ()


def _disjoint_terminal_pair(first, second):
    """Choose stable local witnesses only after both terminal groups resolve.

    Retain the existing disjoint native path requirement. A broad composite
    band spanning both ends cannot stand in for two separate local hosts.
    Selection among equivalent representations is bookkeeping, not new
    physical wall ownership or quantity authority.
    """
    pairs = []
    for left in first:
        for right in second:
            a, b = left[1], right[1]
            ids_a, ids_b = _valid_host_path_ids(a), _valid_host_path_ids(b)
            pa, pb = getattr(a, "path_index", None), getattr(b, "path_index", None)
            if (a is b or type(pa) is not int or type(pb) is not int
                    or pa not in ids_a or pb not in ids_b or ids_a & ids_b):
                continue
            key = (len(ids_a) + len(ids_b), pa, pb,
                   tuple(sorted(ids_a)), tuple(sorted(ids_b)),
                   tuple(a.polygon.bounds), tuple(b.polygon.bounds))
            pairs.append((key, left, right))
    if not pairs:
        return None
    _, left, right = min(pairs, key=lambda pair: pair[0])
    return left, right


def _covered_length(merged: Sequence[Sequence[float]], lo: float, hi: float) -> float:
    return sum(max(0.0, min(b, hi) - max(a, lo)) for a, b in merged)


def _runs_outside_bars(axis, mid, width, intervals, bar_hit, step=1.0):
    """Maximal glazed runs along a band, cut wherever the band is wall.

    A sample counts as glazed when any track is present there and the band
    centre is not inside a native wall band. Gaps without a track (posts,
    columns) are joined up to ``2 * width``; a wall band always cuts.
    """
    if not intervals:
        return []
    lo_all = min(a for a, _ in intervals)
    hi_all = max(b for _, b in intervals)
    runs: list[list[float]] = []
    cur: list[float] | None = None
    s = lo_all
    while s <= hi_all + 1e-9:
        x, y = (s, mid) if axis == "h" else (mid, s)
        if bar_hit(x, y):
            if cur is not None:
                runs.append(cur)
            cur = None
        elif any(a <= s <= b for a, b in intervals):
            if cur is not None and s - cur[1] <= 2.0 * width + step:
                cur[1] = s
            else:
                if cur is not None:
                    runs.append(cur)
                cur = [s, s]
        s += step
    if cur is not None:
        runs.append(cur)
    return [(a, b) for a, b in runs]


@dataclass(frozen=True)
class FramedShopfrontBay:
    window_label: str
    bounds_pdf_pts: tuple[float, float, float, float]
    frame_path_ids: tuple[int, ...]
    entrance_label: str | None = None
    entrance_bounds_pdf_pts: tuple[float, float, float, float] | None = None
    entrance_path_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class FramedShopfrontAssembly:
    """A compound source frame, not one window or a set of physical walls."""
    left_host_path_id: int
    right_host_path_id: int
    bounds_pdf_pts: tuple[float, float, float, float]
    axis: str
    page_index: int
    bays: tuple[FramedShopfrontBay, ...]
    column_path_ids: tuple[int, ...]
    physical_wall_authenticated: bool = False
    measurement_authorized: bool = False

    def to_dict(self):
        return {**asdict(self), "kind": "exterior_framed_shopfront_continuity_only",
                "commercial_publishable": False}


def _span_bounds(axis, lo, hi, c0, c1):
    return (lo, c0, hi, c1) if axis == "h" else (c0, lo, c1, hi)


def _closed_column_masks(drawings, words, axis, cluster, run_lo, run_hi):
    """Compact white-backed, fully drawn native column outlines.

    A COL tag alone, isolated mullion, hatch or nearby fixture is insufficient.
    Require a unique nearby complete rectangle with all four sides drawn in
    the same native stroke colour. The outline must project beyond the
    glazing band and overlap it, unlike a sash frame entirely inside it.
    """
    from shapely.geometry import box
    import re

    c0, c1 = cluster[0], cluster[-1]
    width = c1 - c0
    # POSITIVE structural label, not an arbitrary alphanumeric code.
    tags = _words(words, pattern=re.compile(r"^(?:COL|COLUMN|POST|PIER)$", re.I))
    if not tags:
        return ()
    # Only strokes near this run. The coloured column linework is allowed
    # here, never in the generic dark glazing-track or wall collector.
    sides = defaultdict(list)
    ex0,ey0,ex1,ey1 = _span_bounds(axis, run_lo, run_hi, c0-4*width, c1+4*width)
    for i, row in enumerate(drawings):
        if not isinstance(row, Mapping):
            continue
        col = row.get("color")
        if not isinstance(col, (tuple, list)) or len(col) < 3:
            continue
        try:
            color = tuple(float(v) for v in col[:3])
            pen = float(row.get("width"))
        except (TypeError, ValueError, OverflowError):
            continue
        if (not all(math.isfinite(v) and 0 <= v <= 1 for v in color)
                or min(color) > .3 or not math.isfinite(pen) or not 0 < pen <= 1.2
                or row.get("fill") is not None or
                (str(row.get("dashes") or "").strip() and not
                 str(row.get("dashes") or "").strip().startswith("[]"))):
            continue
        for item in row.get("items", ()):
            if len(item) < 3 or item[0] != "l":
                continue
            a,b = _pt(item[1]),_pt(item[2])
            if a is None or b is None:
                continue
            if (max(a[0],b[0]) < ex0-.05 or min(a[0],b[0]) > ex1+.05
                    or max(a[1],b[1]) < ey0-.05 or min(a[1],b[1]) > ey1+.05):
                continue
            if abs(a[0]-b[0]) <= .05 and abs(a[1]-b[1]) >= .5:
                sides[("v",round(a[0],1),color)].append((min(a[1],b[1]),max(a[1],b[1]),i))
            if abs(a[1]-b[1]) <= .05 and abs(a[0]-b[0]) >= .5:
                sides[("h",round(a[1],1),color)].append((min(a[0],b[0]),max(a[0],b[0]),i))
    masks = []
    for i,row in enumerate(drawings):
        if not isinstance(row, Mapping) or row.get("fill") != (1.,1.,1.):
            continue
        if row.get("fill_opacity", 1.) != 1.:
            continue
        items = row.get("items", ())
        if len(items) != 1 or items[0][0] != "re":
            continue
        try:
            x0,y0,x1,y1 = map(float, items[0][1])
        except (TypeError, ValueError):
            continue
        if not all(map(math.isfinite,(x0,y0,x1,y1))) or x1<=x0 or y1<=y0:
            continue
        lo,hi,b0,b1 = (x0,x1,y0,y1) if axis=="h" else (y0,y1,x0,x1)
        d1,d2=hi-lo,b1-b0
        if (not run_lo < lo < hi < run_hi or
                min(d1,d2)<.5*width or max(d1,d2)>3*width or
                max(d1,d2)>1.9*min(d1,d2) or
                min(b1,c1)-max(b0,c0)<.2*width or
                max(c0-b0,b1-c1)<.5*width):
            continue
        rect=box(x0,y0,x1,y1)
        # Avoid a title-box or a long line through a mask: all four
        # matching source sides must start/end at the mask corners.
        specs=(("h",y0,x0,x1),("h",y1,x0,x1),("v",x0,y0,y1),("v",x1,y0,y1))
        colors={key[2] for key in sides if key[:2]==("h",round(y0,1))}
        outlines=[]
        for color in colors:
            owned=[]
            for orient,station,a,b in specs:
                ids=[pid for u,v,pid in sides.get((orient,round(station,1),color),())
                     if abs(u-a)<=.12 and abs(v-b)<=.12]
                if not ids:
                    break
                owned.extend(ids)
            else:
                outlines.append(tuple(owned))
        if not outlines:
            continue
        masks.append((lo,hi,rect,tuple(sorted({i,*[p for ids in outlines for p in ids]}))))
    hits=defaultdict(list)
    for _,bounds in set(tags):
        glyph=box(*bounds)
        matched=[m for m in masks if m[2].distance(glyph)<=2.5*width
                 and (min(m[1], bounds[2] if axis=="h" else bounds[3])
                      -max(m[0],bounds[0] if axis=="h" else bounds[1])) >= -1.5*width]
        if len(matched)==1:
            hits[matched[0][3]].append(matched[0])
        elif matched:
            # One local label cannot choose between several rectangles.
            return ()
    return tuple(sorted((v[0] for v in hits.values() if len(v)==1), key=lambda m:m[0]))


def _transverse_stations(tracks, axis, cluster, run_lo, run_hi, *, column_face=False):
    """Exact native caps, after consolidating touching collinear stroke fragments."""
    transverse="v" if axis=="h" else "h"
    c0,c1=cluster[0],cluster[-1]
    out={}
    for (orient,t), rows in tracks.items():
        if orient!=transverse or not run_lo-.6 <= t <= run_hi+.6:
            continue
        pieces=[(max(lo,c0),min(hi,c1),pid) for lo,hi,pid in rows
                if hi>c0 and lo<c1 and lo>=c0-2*(c1-c0) and hi<=c1+2*(c1-c0)]
        if not pieces:
            continue
        # A full native cap can be two touching source strokes. A partial
        # mullion, unrelated grid line or extrapolated endpoint is not enough.
        merged=_merge([(lo,hi) for lo,hi,_ in pieces],.12)
        def owned_cap(lo,hi):
            if lo<=c0+.18 and hi>=c1-.18:
                return True
            # The exterior sightline may continue past a steel column.
            # For a separately proven column outline ONLY, accept a native
            # core-frame cap ending at a real track and spanning most of
            # the band. This is not permission to bridge a missing door jamb.
            return (column_face and hi-lo>=.65*(c1-c0)
                    and (lo<=c0+.18 or hi>=c1-.18)
                    and sum(lo-.18<=c<=hi+.18 for c in cluster)>=2)
        if any(owned_cap(lo,hi) for lo,hi in merged):
            out[t]=tuple(sorted({pid for _,_,pid in pieces}))
    return out


def _label_station(axis, box):
    return (box[0]+box[2])/2 if axis=="h" else (box[1]+box[3])/2


def _compound_shopfront(drawings, words, tracks, axis, cluster, run_lo, run_hi,
                         windows, doors, bounds, hosts, page_index):
    """Admit a multi-tag frontage only after independent native bay partition.

    The source column defines each separator; a door may be nested in a
    window assembly with actual separate jambs and native sliding leaf ink.
    An assembly is a single topology bridge with bay/entrance evidence,
    never a physical wall, window quantity, or commercial measurement.
    """
    if len(windows)<2:
        return None
    c0,c1=cluster[0],cluster[-1]
    width=c1-c0
    columns=_closed_column_masks(drawings,words,axis,cluster,run_lo,run_hi)
    if len(columns)!=len(windows)-1:
        return None
    caps=_transverse_stations(tracks,axis,cluster,run_lo,run_hi)
    column_caps=_transverse_stations(tracks,axis,cluster,run_lo,run_hi,column_face=True)
    separators=[]
    used=set()
    for lo,hi,_,paths in columns:
        # Native frame faces around the source post. Only match the
        # observed cap station; never put a transverse line at the tag.
        slack=min(1.1,width*.30)
        left=[t for t in column_caps if abs(t-lo)<=slack]
        right=[t for t in column_caps if abs(t-hi)<=slack]
        if len(left)!=1 or len(right)!=1 or left[0]>=right[0]:
            return None
        l,r=left[0],right[0]
        if l in used or r in used or (separators and l<=separators[-1][1]):
            return None
        used.update((l,r))
        separators.append((l,r,tuple(sorted(set(paths)|set(column_caps[l])|set(column_caps[r])))))
    # Reuse the independently drawn outer cap if there is a unique
    # station at the sampled run end; keep the topology extent separate.
    left_end=[t for t in column_caps if abs(t-run_lo)<=.6]
    right_end=[t for t in column_caps if abs(t-run_hi)<=.6]
    if len(left_end)>1 or len(right_end)>1:
        return None
    limits=[(left_end[0] if left_end else run_lo,separators[0][0])]
    limits.extend((a[1],b[0]) for a,b in zip(separators,separators[1:]))
    limits.append((separators[-1][1],right_end[0] if right_end else run_hi))
    bays=[]
    claimed_doors=set()
    for a,b in limits:
        if b-a<MIN_RUN_PT:
            return None
        w=[(s,bb) for s,bb in windows if a < _label_station(axis,bb) < b]
        if len(w)!=1:
            return None
        d=[(s,bb) for s,bb in doors if a < _label_station(axis,bb) < b]
        if len(d)>1:
            return None
        rail_ids={pid for c in cluster for lo,hi,pid in tracks[(axis,c)]
                  if lo<b and hi>a}
        if not rail_ids:
            return None
        entrance_label=None; entrance_bounds=None; entrance_ids=()
        if d:
            entrance_label,tag=d[0]
            pos=_label_station(axis,tag)
            # Require exactly two actual transverse native jamb caps in
            # this bay, excluding structural column faces. They must enclose
            # the entrance label AND span a native track interruption.
            inland=sorted(t for t in caps if t not in used and a+width<t<b-width)
            if len(inland)!=2 or not inland[0]<pos<inland[1]:
                return None
            dl,dr=inland
            if dr-dl<4*width:
                return None
            # A real threshold has independent parallel rails spanning the
            # jambs, plus left/right leaf strokes crossing the respective
            # jamb on the same pair of nearby parallel tracks. Do not infer
            # an entrance solely from printed D-tags or a drawn gap.
            full_rails=[]; leaf_tracks=[]
            for (orient,c), rows in tracks.items():
                if orient!=axis or not c0-3*width<=c<=c1+3*width:
                    continue
                full=[pid for lo,hi,pid in rows if abs(lo-dl)<=.6 and abs(hi-dr)<=.6]
                if full:
                    full_rails.append((c,full))
                left=[pid for lo,hi,pid in rows if dl-1.0>lo and dl+width<hi<pos]
                right=[pid for lo,hi,pid in rows if pos<lo<dr-width and hi>dr+1.0]
                if left and right and (c<c0-.2 or c>c1+.2):
                    leaf_tracks.append((c,left+right))
            if (len(full_rails)<2 or
                    len(leaf_tracks)<2 or
                    (any(c<c0 for c,_ in leaf_tracks) and
                     any(c>c1 for c,_ in leaf_tracks)) or
                    max(c for c,_ in leaf_tracks)-min(c for c,_ in leaf_tracks)>2*width):
                return None
            entrance_bounds=_span_bounds(axis,dl,dr,c0,c1)
            entrance_ids=tuple(sorted(set(caps[dl])|set(caps[dr])|
                {pid for _,ids in (*full_rails,*leaf_tracks) for pid in ids}))
            claimed_doors.add((entrance_label,tag))
        # Check that all bays and column caps can be joined by native
        # tracks; an unsupported run cannot be rescued by a nearby label.
        pieces=[(max(a,lo),min(b,hi)) for c in cluster
                for lo,hi,_ in tracks[(axis,c)] if lo<b and hi>a]
        joined=_merge(pieces,MULLION_GAP_PT)
        if len(joined)!=1 or joined[0][0]>a+width or joined[0][1]<b-width:
            return None
        frame_ids=rail_ids|set(column_caps.get(a,()))|set(column_caps.get(b,()))
        bays.append(FramedShopfrontBay(w[0][0],_span_bounds(axis,a,b,c0,c1),
                        tuple(sorted(frame_ids)),entrance_label,entrance_bounds,entrance_ids))
    if len(claimed_doors)!=len(doors):
        return None
    return FramedShopfrontAssembly(hosts[0],hosts[1],bounds,axis,page_index,tuple(bays),
                         tuple(sorted({p for _,_,ids in separators for p in ids})))


def detect_exterior_shopfront_glazing_bridges(
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Mapping[str, Any] | Sequence[Any]],
    *,
    page_index: int = -1,
    wall_bars: Sequence[Any] | None = None,
    framed_assemblies: list[FramedShopfrontAssembly] | None = None,
) -> tuple[WindowFootprintBridge, ...]:
    labels = _words(source_words, pattern=_WINDOW_CODE)
    door_labels = _words(source_words, pattern=_DOOR_CODE)
    if not labels or not wall_bars:
        return ()
    bars = [
        bar for bar in wall_bars
        if getattr(bar, "polygon", None) is not None
        and not bar.polygon.is_empty and bar.polygon.is_valid
    ]
    if not bars:
        return ()

    tracks: dict[tuple[str, float], list[tuple[float, float, int]]] = defaultdict(list)
    for axis, coord, lo, hi, idx in _segments(drawings):
        key = (axis, round(coord / TRACK_KEY_PT) * TRACK_KEY_PT)
        tracks[key].append((lo, hi, idx))

    from shapely.geometry import box

    # Only PANELLED tracks (glass/frame lines broken by mullions) can form a
    # shopfront band. Continuous wall faces, slab edges and kerbs are not.
    panelled = {
        key for key, segs in tracks.items()
        if len(_breaks([(s[0], s[1]) for s in segs], -math.inf, math.inf)) >= MIN_SHARED_BREAKS
    }

    from shapely.geometry import Point
    from shapely.strtree import STRtree

    bar_polys = [bar.polygon for bar in bars]
    bar_tree = STRtree(bar_polys)

    def is_pane(i: int, axis: str, glass) -> bool:
        """A "wall band" that is really one glazed pane: two glass lines run along it from end to end, at least one
        of them strictly inside, and both stop with it at a panel break at each end. A solid wall has no such line inside."""
        bx0, by0, bx1, by1 = bar_polys[i].bounds
        lo, hi, c0, c1 = (bx0, bx1, by0, by1) if axis == "h" else (by0, by1, bx0, bx1)
        matched = inside = 0
        for c, raw in glass:
            if not c0 - BREAK_MATCH_PT <= c <= c1 + BREAK_MATCH_PT:
                continue
            for k, (a, b) in enumerate(raw):
                if abs(a - lo) <= BREAK_MATCH_PT and abs(b - hi) <= BREAK_MATCH_PT:
                    before = k > 0 and a - raw[k - 1][1] <= MULLION_GAP_PT
                    after = k + 1 < len(raw) and raw[k + 1][0] - b <= MULLION_GAP_PT
                    if before and after:
                        matched += 1
                        inside += c0 + 2 * TRACK_KEY_PT < c < c1 - 2 * TRACK_KEY_PT
        return matched >= 2 and inside >= 1

    def bar_hit(x: float, y: float, axis: str, glass, panes: dict) -> bool:
        pt = Point(x, y)
        for i in bar_tree.query(pt):
            i = int(i)
            if bar_polys[i].covers(pt):
                if i not in panes:
                    panes[i] = is_pane(i, axis, glass)
                if not panes[i]:
                    return True
        return False

    candidates: list[tuple[tuple[str, float, float], WindowFootprintBridge]] = []
    compound_candidates = []
    claims: dict[tuple[str, float, float], set[tuple[str, int]]] = defaultdict(set)
    seen: set[tuple[str, int, int, int]] = set()
    for axis in ("h", "v"):
        coords = sorted(c for a, c in panelled if a == axis)
        # Cluster parallel tracks into narrow bands.
        clusters: list[list[float]] = []
        for c in coords:
            if clusters and c - clusters[-1][0] <= MAX_BAND_WIDTH_PT:
                clusters[-1].append(c)
            else:
                clusters.append([c])
        for cluster in clusters:
            if len(cluster) < 2:
                continue
            lo_c, hi_c = cluster[0], cluster[-1]
            width = hi_c - lo_c
            if not MIN_BAND_WIDTH_PT <= width <= MAX_BAND_WIDTH_PT:
                continue
            per_track = {
                c: _merge([(s[0], s[1]) for s in tracks[(axis, c)]], MULLION_GAP_PT)
                for c in cluster
            }
            glass = [(c, _merge([(s[0], s[1]) for s in tracks[(axis, c)]], 0.2)) for c in cluster]
            panes: dict[int, bool] = {}
            for run_lo, run_hi in _runs_outside_bars(
                axis, 0.5 * (lo_c + hi_c), width,
                [tuple(iv) for c in cluster for iv in per_track[c]],
                lambda x, y: bar_hit(x, y, axis, glass, panes),
            ):
                length = run_hi - run_lo
                if length < MIN_RUN_PT:
                    continue
                # Most of the run carries two or more tracks: a frame band,
                # not a single kerb or slab edge line.
                step = max(1.0, length / 200.0)
                n = two = 0
                s = run_lo + 0.5 * step
                while s < run_hi:
                    n += 1
                    if sum(
                        any(a <= s <= b for a, b in per_track[c]) for c in cluster
                    ) >= 2:
                        two += 1
                    s += step
                if n == 0 or two / n < MIN_TWO_TRACK_FRACTION:
                    continue
                # Mullions: panel breaks at matching positions on >= 2 tracks.
                brk = {
                    c: _breaks([(x[0], x[1]) for x in tracks[(axis, c)]], run_lo, run_hi)
                    for c in cluster
                }
                shared = 0
                pool = sorted({b for c in cluster for b in brk[c]})
                last = -math.inf
                for b in pool:
                    if b - last <= 2 * BREAK_MATCH_PT:
                        continue
                    if sum(any(abs(b - x) <= BREAK_MATCH_PT for x in brk[c]) for c in cluster) >= 2:
                        shared += 1
                        last = b
                if shared < MIN_SHARED_BREAKS:
                    continue
                # A matching printed tag names one source-owned glazed
                # assembly, not an entire façade containing distinct windows
                # or an entrance. Never choose the first tag in PDF order.
                # Splitting a run at tag positions would invent jambs;
                # separately bounded native runs remain eligible.
                mid_c = 0.5 * (lo_c + hi_c)

                def in_run(bounds):
                    x0, y0, x1, y1 = bounds
                    along = 0.5 * (x0 + x1) if axis == "h" else 0.5 * (y0 + y1)
                    across = 0.5 * (y0 + y1) if axis == "h" else 0.5 * (x0 + x1)
                    return run_lo <= along <= run_hi and abs(across - mid_c) <= LABEL_REACH_PT

                matching = {
                    (text.upper(), bounds)
                    for text, bounds in labels if in_run(bounds)
                }
                local_doors = {(text.upper(), bounds) for text, bounds in door_labels if in_run(bounds)}
                compound = len(matching)>1 or bool(local_doors)
                if not matching or (compound and framed_assemblies is None):
                    continue
                if not compound:
                    key_text, label_box = next(iter(matching))
                    label_text = next(text for text, bounds in labels
                                      if text.upper() == key_text and bounds == label_box)
                    label_key = key_text, round(label_box[0], 1), round(label_box[1], 1)
                # Native wall bands within reach at both ends.
                reach = max(2.0 * width, MULLION_GAP_PT)

                def _end_box(end: float, outward: float):
                    a, b = sorted((end, end + outward * reach))
                    if axis == "h":
                        return box(a, lo_c, b, hi_c)
                    return box(lo_c, a, hi_c, b)

                def _host(end: float, outward: float):
                    probe = _end_box(end, outward)
                    matches = []
                    for bar in bars:
                        if bar.polygon.intersects(probe):
                            d = bar.polygon.distance(
                                _end_box(end, 0.0001 * outward)
                            )
                            matches.append((d, bar))
                    if compound:
                        # Preserve the independently tested compound frontage
                        # host policy; this recovery is for single windows.
                        if not matches:
                            return ()
                        matches.sort(key=lambda match: match[0])
                        if len(matches) > 1 and math.isclose(matches[0][0], matches[1][0], abs_tol=TRACK_KEY_PT):
                            return ()
                        return (matches[0],)
                    return _coincident_terminal_candidates(
                        matches, axis=axis, outward=outward,
                    )

                pair = _disjoint_terminal_pair(
                    _host(run_lo, -1.0), _host(run_hi, 1.0),
                )
                if pair is None:
                    continue
                first, second = pair
                first_id = getattr(first[1], "path_index", -1)
                second_id = getattr(second[1], "path_index", -1)
                first_paths = _valid_host_path_ids(first[1])
                second_paths = _valid_host_path_ids(second[1])
                if (
                    type(first_id) is not int
                    or type(second_id) is not int
                    or first_id not in first_paths
                    or second_id not in second_paths
                    or first_paths.intersection(second_paths)
                ):
                    continue
                lo_ext = run_lo - first[0] - 0.5
                hi_ext = run_hi + second[0] + 0.5
                if axis == "h":
                    bounds = (lo_ext, lo_c, hi_ext, hi_c)
                else:
                    bounds = (lo_c, lo_ext, hi_c, hi_ext)
                if compound:
                    assembly = _compound_shopfront(drawings, source_words, tracks, axis, cluster,
                        run_lo, run_hi, matching, local_doors, tuple(float(v) for v in bounds),
                        (first_id, second_id), page_index)
                    if assembly is not None:
                        keys = tuple((text, round(bb[0],1), round(bb[1],1))
                                     for text,bb in matching)
                        for claim in keys:
                            claims[claim].add((axis,int(round(mid_c*10))))
                        compound_candidates.append((keys,assembly))
                    continue
                outer_ids = sorted({x[2] for c in (lo_c, hi_c) for x in tracks[(axis, c)]
                                    if x[0] < run_hi and x[1] > run_lo})
                markers = (outer_ids[0], outer_ids[-1]) if outer_ids else (-1, -1)
                key = (axis, int(round(mid_c * 10)), int(round(run_lo)), int(round(run_hi)))
                if key in seen:
                    continue
                seen.add(key)
                claims[label_key].add((axis, int(round(mid_c * 10))))
                candidates.append((label_key, WindowFootprintBridge(
                    left_host_path_id=int(getattr(first[1], "path_index", -1)),
                    right_host_path_id=int(getattr(second[1], "path_index", -1)),
                    marker_path_ids=markers,
                    label_text=label_text,
                    bounds_pdf_pts=tuple(float(v) for v in bounds),
                    axis=axis,
                    page_index=page_index,
                )))
    # Ambiguity: one printed tag claimed by two different parallel bands
    # (e.g. a glazing line and a bench or sill line) names neither; abstain.
    if framed_assemblies is not None:
        # A normal single-window or competing assembly must not seize the
        # same printed occurrence from a different native band.
        framed_assemblies.extend(assembly for keys,assembly in compound_candidates
            if all(len(claims[key])==1 for key in keys)
            and all(sum(key in other_keys for other_keys,_ in compound_candidates)==1
                    for key in keys)
            and not any(key==other_key for key in keys for other_key,_ in candidates))
    return tuple(
        bridge for label_key, bridge in candidates if len(claims[label_key]) == 1
        and not any(label_key in keys for keys,_ in compound_candidates)
    )
