"""Drawn wall-outline pieces that the long-wall collectors leave out (topology only, opt-in).

The wall collectors of ``pb_layered_wall_doorway_room_ring_shadow`` need long or cleanly paired faces. Three kinds of real wall
ink therefore never become a barrier, and two rooms merge through a crack a few points wide:

* the frame and the end cap drawn beside a door, between the door's own interval and the next wall;
* the short stub that carries a door off a longer wall;
* a short step in a wall, whose two faces are each drawn as several close lines.

This module only re-reads ink the source drew. It never extends, snaps or joins a stroke, never closes a doorway and never bridges
blank paper. Two rules, both on black visible axis-aligned strokes that no door symbol owns:

* ``door frame chain``: from each end of an already closed swing doorway, strokes inside the depth of that door's own wall, touching
  one another and ending on wall ink;
* ``wall step chain``: strokes shorter than the merged-face minimum, joined end point to end point, that start and finish at the end
  points of long wall faces two different wall strips already own (a shower screen, shelf or bench end does not). A stroke longer than a wall is thick also needs its other wall face drawn
  beside it, so a single line from wall to wall (a bench front, a finish boundary, a robe track) never becomes a wall.

``doorway_frame_leaks`` is the fail-closed half: a region that two sides of one closed door share only through a crack beside its frame
is two rooms drawn as one, and must not be reported as a room.

No wall, opening, length, area, quantity or authority follows from anything here.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from typing import Any, Iterable, Mapping, Sequence

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

_EXACT_PT = 0.05       # representation noise only
_TOUCH_PT = 0.35       # the collectors' own face tolerance (two lines drawn for one face)
_PAIR_MIN_PT = 1.2     # the collectors' wall thickness limits
_PAIR_MAX_PT = 8.0
_WALL_THICK_MAX_PT = 14.0
_LONG_FACE_PT = 40.0   # from here on the merged-face collector reads the stroke itself
_HALF_PT = _PAIR_MIN_PT / 2.0
_JAMB_STEP_PT = 2.0    # a rebated jamb is drawn as steps; the next piece starts this close to the last
_SPACING_NOISE_PT = 0.6  # a pattern's drawn lines are rounded to the plotter step at each end
_DEPTH_MARGIN_PT = 2.0  # linings and double face lines drawn just outside the jamb's own depth

Door = tuple[bool, float, float, float]  # horizontal, perpendicular position of the closed leaf, along lo, along hi
Line = tuple[int, bool, float, float, float]  # native path index, horizontal, perpendicular position, along lo, along hi


def _short_black_lines(drawings: Sequence[Any], excluded: frozenset[int]) -> list[Line]:
    from pb_layered_wall_doorway_room_ring_shadow import _is_black, _visible_source_stroke_paint, _xy

    out: list[Line] = []
    for index, row in enumerate(drawings):
        if index in excluded or not isinstance(row, Mapping) or row.get("fill") is not None:
            continue
        if not _is_black(row.get("color")) or not _visible_source_stroke_paint(row):
            continue
        for item in row.get("items") or ():
            if not item or item[0] != "l":
                continue
            (ax, ay), (bx, by) = _xy(item[1]), _xy(item[2])
            if not all(math.isfinite(v) for v in (ax, ay, bx, by)):
                continue
            if abs(ay - by) <= _EXACT_PT < abs(ax - bx):
                out.append((index, True, (ay + by) / 2.0, min(ax, bx), max(ax, bx)))
            elif abs(ax - bx) <= _EXACT_PT < abs(ay - by):
                out.append((index, False, (ax + bx) / 2.0, min(ay, by), max(ay, by)))
    return out


def _ends(line: Line) -> tuple[tuple[float, float], tuple[float, float]]:
    _index, horizontal, perp, lo, hi = line
    return ((lo, perp), (hi, perp)) if horizontal else ((perp, lo), (perp, hi))


def _barrier(line: Line) -> Any:
    _index, horizontal, perp, lo, hi = line
    if horizontal:
        return box(lo, perp - _HALF_PT, hi, perp + _HALF_PT)
    return box(perp - _HALF_PT, lo, perp + _HALF_PT, hi)


def _drawn_rect(line: Line, pad: float) -> tuple[float, float, float, float]:
    _index, horizontal, perp, lo, hi = line
    return (lo - pad, perp - pad, hi + pad, perp + pad) if horizontal else (perp - pad, lo - pad, perp + pad, hi + pad)


def _touch(a: Line, b: Line) -> bool:
    """Two strokes drawn to meet: they cross or come within the face tolerance of one another."""
    ax0, ay0, ax1, ay1 = _drawn_rect(a, 0.0)
    bx0, by0, bx1, by1 = _drawn_rect(b, _TOUCH_PT)
    return ax0 <= bx1 and bx0 <= ax1 and ay0 <= by1 and by0 <= ay1


def _visible(drawings: Sequence[Any], line: Line) -> bool:
    from pb_layered_wall_doorway_room_ring_shadow import _clip_allows_point, _later_opaque_fill_covers

    (ax, ay), (bx, by) = _ends(line)
    x, y = (ax + bx) / 2.0, (ay + by) / 2.0
    return _clip_allows_point(drawings[line[0]], x, y) and not _later_opaque_fill_covers(drawings, line[0], x, y)


def _door_frames(
    lines: Sequence[Line], doors: Iterable[Door], wall_ink: Any,
) -> list[tuple[set[Line], tuple[bool, bool]]]:
    """For every door: the strokes linking a closed door's interval to the wall ink beside it. ``doors``: (horizontal, perpendicular, lo, hi).

    At each end the wall's own depth is read from the square jamb strokes drawn at that end. Only strokes inside that depth and
    outside the door's interval are walked, so nothing in either room is picked up and nothing crosses the doorway. The two flags say
    whether each end reached wall ink.
    """
    usable = [line for line in lines if line[4] - line[3] < _LONG_FACE_PT]
    frames: list[tuple[set[Line], tuple[bool, bool]]] = []
    for horizontal, perp, low_end, high_end in doors:
        admitted: set[Line] = set()
        reaches = [False, False]
        for side, (end, outward) in enumerate(((low_end, -1.0), (high_end, 1.0))):
            jambs = [line for line in usable if line[1] != horizontal and abs(line[2] - end) <= 1.0
                     and line[4] - line[3] <= _WALL_THICK_MAX_PT and max(abs(line[3] - perp), abs(line[4] - perp)) <= _WALL_THICK_MAX_PT]
            depth = [perp, perp]  # grows over jamb strokes that continue one another from the door's own line
            grown = True
            while grown:
                grown = False
                for line in jambs:
                    if line[3] <= depth[1] + _JAMB_STEP_PT and line[4] >= depth[0] - _JAMB_STEP_PT and (
                            line[3] < depth[0] or line[4] > depth[1]):
                        depth, grown = [min(depth[0], line[3]), max(depth[1], line[4])], True
            if not _PAIR_MIN_PT <= depth[1] - depth[0] <= _WALL_THICK_MAX_PT:
                continue
            low, high = depth[0] - _DEPTH_MARGIN_PT, depth[1] + _DEPTH_MARGIN_PT
            local = []
            for line in usable:
                if line[1] == horizontal:  # along the wall: starts beside the door and runs away from it
                    near, far = (line[4], line[3]) if outward < 0 else (line[3], line[4])
                    if low <= line[2] <= high and -1.0 <= outward * (near - end) <= _WALL_THICK_MAX_PT < _LONG_FACE_PT \
                            and outward * (far - end) > 0:
                        local.append(line)
                elif (low <= line[3] and line[4] <= high and line[4] - line[3] <= _WALL_THICK_MAX_PT
                      and -1.0 <= outward * (line[2] - end) <= _WALL_THICK_MAX_PT):
                    local.append(line)
            x, y = (end, perp) if horizontal else (perp, end)
            reached = {line for line in local
                       if line[1] != horizontal and abs(line[2] - end) <= 1.0
                       or any(abs(ex - x) <= _TOUCH_PT and abs(ey - y) <= _TOUCH_PT for ex, ey in _ends(line))}
            queue = sorted(reached)
            while queue:
                line = queue.pop()
                for other in local:
                    if other not in reached and _touch(line, other):
                        reached.add(other)
                        queue.append(other)
            # a stroke whose end meets nothing drawn is not part of this frame
            kept = set(reached)
            changed = True
            while changed:
                free = {line for line in kept if any(
                    Point(point).distance(wall_ink) > _TOUCH_PT + _HALF_PT
                    and not (abs(point[0] - x) <= _TOUCH_PT and abs(point[1] - y) <= _TOUCH_PT)
                    and not any(other != line and _point_on(point, other) for other in kept)
                    for point in _ends(line))}
                changed = bool(free)
                kept -= free
            if any(_barrier(line).distance(wall_ink) <= _EXACT_PT for line in kept):
                admitted |= kept
                reaches[side] = True
        frames.append((admitted, (reaches[0], reaches[1])))
    return frames


def _point_on(point: tuple[float, float], line: Line) -> bool:
    x0, y0, x1, y1 = _drawn_rect(line, _TOUCH_PT)
    return x0 <= point[0] <= x1 and y0 <= point[1] <= y1


def _node(point: tuple[float, float]) -> tuple[int, int]:
    return round(point[0] / 0.1), round(point[1] / 0.1)


def _near_nodes(point: tuple[float, float]) -> Iterable[tuple[int, int]]:
    x, y = _node(point)
    return ((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))


def _wall_step_chain(lines: Sequence[Line], strips: Sequence[Any], frames: Sequence[set[Line]] = ()) -> set[Line]:
    """Short strokes joined end to end between the end points of long faces owned by two different wall strips (or door frames)."""
    owners: dict[int, list[int]] = defaultdict(list)
    for number, strip in enumerate(strips):
        for index in strip.native_path_indices():
            owners[index].append(number)
    ends: list[tuple[tuple[float, float], int]] = []
    loose: list[Line] = []
    candidates = [line for line in lines if line[0] in owners and line[4] - line[3] >= _LONG_FACE_PT]
    # a wall has two faces: a long line nothing long runs beside (a bench front) is not one
    faces = {line for line in candidates if any(
        other[1] == line[1] and _PAIR_MIN_PT <= abs(other[2] - line[2]) <= _WALL_THICK_MAX_PT
        and min(other[4], line[4]) - max(other[3], line[3]) >= _LONG_FACE_PT / 2.0 for other in candidates)}
    for line in lines:
        if line in faces:
            for point in _ends(line):
                ends.extend((point, number) for number in owners[line[0]]
                            if strips[number].polygon.distance(Point(point)) <= _TOUCH_PT)
        if line[4] - line[3] < _LONG_FACE_PT:
            loose.append(line)
    for number, pieces in enumerate(frames, start=len(strips)):  # an admitted door frame is wall outline too
        ends.extend((point, number) for line in pieces for point in _ends(line))
    framed = set().union(*frames)
    owned = sorted(faces)
    at: dict[tuple[int, int], list[tuple[tuple[float, float], int]]] = defaultdict(list)
    for point, number in ends:
        at[_node(point)].append((point, number))

    def same(a: tuple[float, float], b: tuple[float, float]) -> bool:
        return abs(a[0] - b[0]) <= _EXACT_PT and abs(a[1] - b[1]) <= _EXACT_PT

    # a face drawn as several strokes end to end is one face, however it is split
    run_of: dict[Line, Line] = {}
    runs: list[Line] = []
    current: list[Line] = []
    for line in sorted((line for line in loose if line[0] not in owners), key=lambda item: (item[1], round(item[2], 1), item[3], item[4])):
        if current and (line[1] != current[0][1] or abs(line[2] - current[0][2]) > _EXACT_PT
                        or line[3] > max(item[4] for item in current) + _EXACT_PT):
            current = []
        current.append(line)
        if len(current) == 1:
            runs.append(line)
        first = current[0]
        runs[-1] = (first[0], first[1], first[2], first[3], max(item[4] for item in current))
        for item in current:
            run_of[item] = runs[-1]
    by_axis: dict[bool, list[Line]] = {axis: sorted((line for line in (*lines, *runs) if line[1] == axis), key=lambda item: item[2])
                                       for axis in (True, False)}
    stations = {axis: [line[2] for line in group] for axis, group in by_axis.items()}

    def has_other_face(piece: Line) -> bool:
        line = run_of[piece]
        length = line[4] - line[3]
        if length <= _WALL_THICK_MAX_PT:
            return True
        near = by_axis[line[1]][bisect_left(stations[line[1]], line[2] - _PAIR_MAX_PT - _EXACT_PT):
                                bisect_right(stations[line[1]], line[2] + _PAIR_MAX_PT + _EXACT_PT)]
        for other in near:
            gap = abs(other[2] - line[2])
            if _PAIR_MIN_PT <= gap <= _PAIR_MAX_PT and min(other[4], line[4]) - max(other[3], line[3]) >= 0.7 * length:
                return True
        # the same wall face drawn on past a stub: an owned long face on this very line, a wall's thickness further on, and an owned
        # long face opposite within the thickest wall
        on = any(other[1] == line[1] and abs(other[2] - line[2]) <= _EXACT_PT
                 and 0.0 < max(line[3] - other[4], other[3] - line[4]) <= _WALL_THICK_MAX_PT for other in owned)
        return on and any(other[1] == line[1] and _PAIR_MIN_PT <= abs(other[2] - line[2]) <= _WALL_THICK_MAX_PT
                          and min(other[4], line[4]) - max(other[3], line[3]) >= 0.7 * length for other in owned)

    # only strokes an existing collector did not read, and whose other face is drawn when they are long
    usable = [line for line in loose if line[0] not in owners and line not in framed and has_other_face(line)]
    nodes: dict[tuple[int, int], list[tuple[tuple[float, float], Line]]] = defaultdict(list)
    for line in usable:
        for point in _ends(line):
            nodes[_node(point)].append((point, line))
    walls_at: dict[tuple[Line, int], frozenset[int]] = {}
    links: dict[tuple[Line, int], set[Line]] = {}
    for line in usable:
        for side, point in enumerate(_ends(line)):
            walls_at[line, side] = frozenset(
                number for key in _near_nodes(point) for other, number in at.get(key, ()) if same(point, other))
            links[line, side] = {
                other for key in _near_nodes(point) for q, other in nodes.get(key, ()) if other != line and same(point, q)}
    # drop every stroke with an end that meets neither a wall stroke's end nor another kept stroke
    kept = set(usable)
    changed = True
    while changed:
        loose_ends = {line for line in kept
                      if any(not walls_at[line, side] and not (links[line, side] & kept) for side in (0, 1))}
        changed = bool(loose_ends)
        kept -= loose_ends
    admitted: set[Line] = set()
    unseen = set(kept)
    while unseen:
        stack = [min(unseen)]
        component: set[Line] = set()
        while stack:
            line = stack.pop()
            if line in component:
                continue
            component.add(line)
            stack.extend(((links[line, 0] | links[line, 1]) & kept) - component)
        unseen -= component
        reached = [walls_at[line, side] for line in component for side in (0, 1) if walls_at[line, side]]
        if len(reached) > 1 and len(frozenset().union(*reached)) > 1 and not frozenset.intersection(*reached):
            admitted |= component
    return admitted


def source_painted_t_junctions(drawings, gaps, *, excluded_paths=()):
    """Recover a wall-body junction, never a doorway or a guessed gap.

    The far face must be one continuous shared native stroke. The other
    face must terminate at both exact stem faces, which run outwards and
    enclose original continuous wall-body paint. Only the small junction
    rectangle inside those drawn faces is returned, with all native owners.
    """
    from pb_stacked_band_wall_body_shadow import _fill_bands
    from pb_layered_wall_doorway_room_ring_shadow import _DARK_FILL_THICK_MAX
    candidates = [g for g in gaps if g.collinear
                  and g.left_path_indices and g.right_path_indices
                  and set(g.left_path_indices) & set(g.right_path_indices)
                  and _PAIR_MIN_PT <= g.hi-g.lo <= _DARK_FILL_THICK_MAX
                  and _PAIR_MIN_PT <= g.band[1]-g.band[0] <= _DARK_FILL_THICK_MAX
                  and .5 <= (g.hi-g.lo)/(g.band[1]-g.band[0]) <= 2]
    if not candidates:
        return ()
    lines = _short_black_lines(drawings, frozenset(excluded_paths))
    bands = _fill_bands(drawings)
    out = []
    for gap in candidates:
        horizontal = gap.horizontal
        lo, hi = gap.lo, gap.hi
        left, right = set(gap.left_path_indices), set(gap.right_path_indices)
        matches = []
        for far, near, direction in ((gap.band[0],gap.band[1],1),
                                     (gap.band[1],gap.band[0],-1)):
            shared = {line for line in lines if line[0] in left & right
                      and line[1] == horizontal and abs(line[2]-far)<=_EXACT_PT
                      and line[3]<lo-_EXACT_PT and line[4]>hi+_EXACT_PT
                      and _visible(drawings,line)}
            if not shared:
                continue
            side_a = {line for line in lines if line[0] in left
                      and line[1]==horizontal and abs(line[2]-near)<=_EXACT_PT
                      and abs(line[4]-lo)<=_EXACT_PT and _visible(drawings,line)}
            side_b = {line for line in lines if line[0] in right
                      and line[1]==horizontal and abs(line[2]-near)<=_EXACT_PT
                      and abs(line[3]-hi)<=_EXACT_PT and _visible(drawings,line)}
            if not side_a or not side_b:
                continue
            depth = 2*(hi-lo)
            stop = near+direction*depth
            def stem(station):
                return {line for line in lines if line[1]!=horizontal
                        and abs(line[2]-station)<=_EXACT_PT
                        and (abs(line[3]-near)<=_EXACT_PT and line[4]>=stop-_EXACT_PT
                             if direction==1 else abs(line[4]-near)<=_EXACT_PT and line[3]<=stop+_EXACT_PT)
                        and _visible(drawings,line)}
            a,b=stem(lo),stem(hi)
            if not a or not b:
                continue
            if any(station[0] in {x[0] for x in a} for station in b):
                continue
            p0,p1=sorted((near,stop))
            target=box(lo,p0,hi,p1) if horizontal else box(p0,lo,p1,hi)
            paint=[]
            for band in bands:
                if band.horizontal==horizontal or band.across[0]<lo-_EXACT_PT or band.across[1]>hi+_EXACT_PT:
                    continue
                u,v=max(p0,band.along[0]),min(p1,band.along[1])
                if v<=u:
                    continue
                c,d=max(lo,band.across[0]),min(hi,band.across[1])
                if d>c:
                    paint.append((band.path,box(c,u,d,v) if horizontal else box(u,c,v,d)))
            if not paint or not unary_union([rect for _,rect in paint]).buffer(_EXACT_PT).covers(target):
                continue
            owners=tuple(sorted({line[0] for line in shared|side_a|side_b|a|b}
                                | {index for index,_ in paint}))
            matches.append(owners)
        if len(matches)==1:
            out.append((gap,matches[0]))
    return tuple(out)


def source_painted_recess_bodies(drawings, gaps, *, excluded_paths=()):
    """Paired native U-shaped wall faces with fully drawn opaque wall paint.

    A recess interrupts several parallel wall-face runs but is not a door.
    Require exact native end ownership, a closed detour on the inner face,
    a matching thicker outer detour, and continuous source paint over the
    three *wall* sections. The open recess is never bridged. This is
    topology evidence only; competing geometries are left unresolved.
    """
    from pb_stacked_band_wall_body_shadow import _fill_bands
    from pb_layered_wall_doorway_room_ring_shadow import (
        _source_wall_ink_role, _ROLE_WALL_SUPPORT, _STRUCTURAL_ROLES,
    )
    if len(gaps) < 2:
        return ()
    excluded_paths = frozenset(excluded_paths)
    lines = [line for line in _short_black_lines(drawings, excluded_paths)
             if _source_wall_ink_role(drawings[line[0]]) == _ROLE_WALL_SUPPORT]
    bands = [band for band in _fill_bands(drawings)
             if band.path not in excluded_paths
             and _source_wall_ink_role(drawings[band.path]) in _STRUCTURAL_ROLES]
    # Stations remain original drawing coordinates; no nearest-line snapping.
    grouped = defaultdict(list)
    by_path = defaultdict(list)
    for line in lines:
        grouped[line[1], round(line[2], 1)].append(line)
        by_path[line[0]].append(line)
    visibility = {}
    def visible(line):
        if line not in visibility:
            visibility[line] = _visible(drawings, line)
        return visibility[line]
    def at(axis, station):
        for key in {round(station + shift, 1) for shift in (-.05, 0, .05)}:
            for line in grouped.get((axis,key), ()):
                if abs(line[2]-station)<=_EXACT_PT and visible(line):
                    yield line
    def cover(axis, station, low, high):
        low,high=sorted((low,high))
        selected=[]
        for line in at(axis,station):
            a,b=max(low,line[3]),min(high,line[4])
            if b-a>_EXACT_PT:
                selected.append((a,b,line[0]))
        merged=[]
        for a,b,_ in sorted(selected):
            if merged and a<=merged[-1][1]+_EXACT_PT:
                merged[-1][1]=max(merged[-1][1],b)
            else:
                merged.append([a,b])
        ratio=sum(b-a for a,b in merged)/(high-low) if high>low else 0.
        return ratio, {i for _,_,i in selected}
    def end_faces(g):
        if not g.collinear or not g.left_path_indices or not g.right_path_indices:
            return []
        left=[line for i in g.left_path_indices for line in by_path[i]
              if line[1]==g.horizontal and g.band[0]-_EXACT_PT<=line[2]<=g.band[1]+_EXACT_PT
              and abs(line[4]-g.lo)<=_EXACT_PT and visible(line)]
        right=[line for i in g.right_path_indices for line in by_path[i]
               if line[1]==g.horizontal and abs(line[3]-g.hi)<=_EXACT_PT and visible(line)]
        return [(a[2],{a[0],b[0]}) for a in left for b in right
                if a[0]!=b[0] and abs(a[2]-b[2])<=_EXACT_PT]
    faces=[]
    for gap in gaps:
        if gap.hi-gap.lo<8:
            continue
        stations={}
        for station,ids in end_faces(gap):
            stations.setdefault(station,set()).update(ids)
        for station,ids in stations.items():
            faces.append((gap,station,ids))
    if len(faces)<2:
        return ()
    def rect(horizontal,s0,t0,s1,t1):
        s0,s1=sorted((s0,s1)); t0,t1=sorted((t0,t1))
        return box(s0,t0,s1,t1) if horizontal else box(t0,s0,t1,s1)
    proposals={}
    for inner,a,inner_ids in faces:
        axis=inner.horizontal
        lo,hi=inner.lo,inner.hi
        for outer,c,outer_ids in faces:
            if inner is outer or outer.horizontal!=axis:
                continue
            thick=abs(c-a)
            if not _PAIR_MIN_PT<=thick<=_WALL_THICK_MAX_PT:
                continue
            if abs(lo-outer.lo-thick)>_TOUCH_PT or abs(outer.hi-hi-thick)>_TOUCH_PT:
                continue
            direction=1 if c>a else -1
            # The inner return itself supplies possible back-face stations.
            backs={line[4] if direction==1 else line[3] for line in at(not axis,lo)
                   if (line[3]<=a+_EXACT_PT<line[4] if direction==1
                       else line[3]<a-_EXACT_PT<=line[4])}
            for b in backs:
                if direction*(b-a)<2*thick:
                    continue
                d=b+direction*thick
                tests=[cover(not axis,lo,a,b),cover(not axis,hi,a,b),
                       cover(axis,b,lo,hi),cover(axis,d,outer.lo,outer.hi),
                       cover(not axis,outer.lo,c,d),cover(not axis,outer.hi,c,d)]
                # Both inner returns/back and the outer back must be drawn end
                # to end. At junctions a short part of the outer returns can
                # be represented by the actual opaque paint instead of ink.
                if any(v<.999 for v,_ in tests[:4]) or any(v<.70 for v,_ in tests[4:]):
                    continue
                source_ids=inner_ids|outer_ids|set().union(*(ids for _,ids in tests))
                if len(source_ids)<8:
                    continue
                target=unary_union([rect(axis,outer.lo,a,lo,d),
                                    rect(axis,lo,b,hi,d),
                                    rect(axis,hi,a,outer.hi,d)])
                painted=[]
                for band in bands:
                    if band.path in excluded_paths:
                        continue
                    p=rect(band.horizontal,band.along[0],band.across[0],band.along[1],band.across[1])
                    if p.intersection(target).area>_EXACT_PT:
                        painted.append((band.path,p))
                if not painted or not unary_union([p for _,p in painted]).buffer(_EXACT_PT).covers(target):
                    continue
                source_ids|={i for i,_ in painted}
                # Only gaps with independently owned native ends within this
                # proved same-wall thickness and return stations are siblings.
                resolved={id(inner):inner,id(outer):outer}
                for g,t,ids in faces:
                    if (g.horizontal==axis and min(a,c)-_EXACT_PT<=t<=max(a,c)+_EXACT_PT
                            and outer.lo-_EXACT_PT<=g.lo<=lo+_EXACT_PT
                            and hi-_EXACT_PT<=g.hi<=outer.hi+_EXACT_PT):
                        resolved[id(g)]=g; source_ids.update(ids)
                key=(axis,round(a,3),round(b,3),round(c,3),round(d,3),
                     round(lo,3),round(hi,3),round(outer.lo,3),round(outer.hi,3))
                proposals[key]=(target,tuple(sorted(source_ids)),tuple(resolved.values()))
    counts=defaultdict(int)
    for _,_,resolved in proposals.values():
        for gap in resolved:
            counts[id(gap)]+=1
    return tuple((poly,ids,resolved) for poly,ids,resolved in proposals.values()
                 if all(counts[id(g)]==1 for g in resolved))


def wall_outline_continuity_pieces(
    drawings: Sequence[Any], strips: Sequence[Any], wall_ink: Any,
    doors: Iterable[Door], door_symbol_paths: Iterable[int],
) -> tuple[tuple[int, Any], ...]:
    """(native path index, barrier polygon) of every drawn wall-outline piece the two rules admit, in source order."""
    lines = _short_black_lines(drawings, frozenset(door_symbol_paths))
    frames = [pieces for pieces, _reaches in _door_frames(lines, tuple(doors), wall_ink)]
    steps = _wall_step_chain(lines, strips, frames)
    return tuple((line[0], _barrier(line)) for line in sorted(steps.union(*frames)))


def framed_leaf_doorways(
    drawings: Sequence[Any], wall_ink: Any, leaves: Sequence[Door], door_symbol_paths: Iterable[int],
) -> tuple[Any, ...]:
    """For each closed leaf no wall gap hosts: its drawn frame (a geometry) when that frame reaches wall ink at BOTH ends, else None.

    The doorway is then the leaf's own closed line, nothing longer. A leaf whose line already runs through wall ink, or that meets
    another leaf's line, is refused.
    """
    lines = _short_black_lines(drawings, frozenset(door_symbol_paths))
    spans = [box(lo, perp - _HALF_PT, hi, perp + _HALF_PT) if horizontal else box(perp - _HALF_PT, lo, perp + _HALF_PT, hi)
             for horizontal, perp, lo, hi in leaves]
    accepted = []
    for number, (pieces, reaches) in enumerate(_door_frames(lines, leaves, wall_ink)):
        span = spans[number]
        clear = span.intersection(wall_ink).area <= 0.1 * span.area
        alone = not any(other != number and span.distance(spans[other]) <= _TOUCH_PT for other in range(len(spans)))
        accepted.append(unary_union([_barrier(line) for line in sorted(pieces)]) if all(reaches) and clear and alone else None)
    return tuple(accepted)


def same_framed_doorway(gap: tuple[bool, tuple[float, float], float, float], door: Door, frame: Any) -> bool:
    """True when a wall gap is only the other face of one closed, framed doorway: it runs beside the closed leaf within one wall
    thickness, spans the same opening, and the door's own frame strokes are drawn at both of the gap's ends."""
    horizontal, band, lo, hi = gap
    if horizontal != door[0] or max(abs(band[0] - door[1]), abs(band[1] - door[1])) > _WALL_THICK_MAX_PT:
        return False
    if max(abs(lo - door[2]), abs(hi - door[3])) > _WALL_THICK_MAX_PT:
        return False
    ends = [LineString(((at, band[0]), (at, band[1]))) if horizontal else LineString(((band[0], at), (band[1], at))) for at in (lo, hi)]
    return all(end.distance(frame) <= _PAIR_MIN_PT for end in ends)


def floor_pattern_runs_through(drawings: Sequence[Any], gap: tuple[bool, tuple[float, float], float, float]) -> bool:
    """True when one drawn floor pattern stops at this wall on both sides of the gap and runs through it unbroken inside the gap.

    The pattern is a family of visible lines, neither black nor filled, of one colour and one width, square to the wall and evenly
    spaced. Needed: at least two members crossing the whole wall depth inside the gap and reaching one spacing past both faces; the
    next member beyond EACH end of the gap drawn up to a wall face and not across it; no other member crossing the wall there. A
    pattern drawn over the walls, dimension strings, a single grid line and a pattern that stops at the gap all fail.
    """
    from pb_layered_wall_doorway_room_ring_shadow import _is_black, _visible_source_stroke_paint, _xy

    horizontal, band, lo, hi = gap
    width = hi - lo
    if width <= 0:
        return False
    families: dict[tuple[Any, ...], list[tuple[float, float, float]]] = defaultdict(list)
    for row in drawings:
        if not isinstance(row, Mapping) or row.get("fill") is not None or row.get("color") is None or _is_black(row.get("color")):
            continue
        if not _visible_source_stroke_paint(row):
            continue
        style = (tuple(round(float(v), 3) for v in row["color"]), round(float(row.get("width") or 0.0), 3), str(row.get("dashes") or ""))
        for item in row.get("items") or ():
            if not item or item[0] != "l":
                continue
            (ax, ay), (bx, by) = _xy(item[1]), _xy(item[2])
            if not horizontal:
                ax, ay, bx, by = ay, ax, by, bx
            # now the wall runs along the first axis and the pattern along the second
            if abs(ax - bx) > _EXACT_PT or not lo - 2 * width <= ax <= hi + 2 * width:
                continue
            first, last = min(ay, by), max(ay, by)
            if last >= band[0] - _TOUCH_PT and first <= band[1] + _TOUCH_PT and last - first > _WALL_THICK_MAX_PT:
                families[style].append(((ax + bx) / 2.0, first, last))
    for members in families.values():
        joined: list[list[Any]] = []
        for at, first, last in sorted(set(members)):
            if joined and abs(joined[-1][0] - at) <= _EXACT_PT:
                joined[-1][1].append((first, last))
            else:
                joined.append([at, [(first, last)]])
        inside = [entry for entry in joined if lo < entry[0] < hi]
        below = [entry for entry in joined if entry[0] < lo]
        above = [entry for entry in joined if entry[0] > hi]
        if len(inside) < 2 or not below or not above:
            continue
        run = [below[-1], *inside, above[0]]
        steps = [b[0] - a[0] for a, b in zip(run, run[1:])]
        pitch = sum(steps) / len(steps)
        if max(steps) - min(steps) > _SPACING_NOISE_PT:
            continue
        through = all(any(first <= band[0] - pitch and last >= band[1] + pitch for first, last in spans) for _at, spans in inside)
        stops = all(
            not any(first < band[0] - _TOUCH_PT and last > band[1] + _TOUCH_PT for first, last in spans)
            and any(abs(last - band[0]) <= _PAIR_MIN_PT or abs(first - band[1]) <= _PAIR_MIN_PT for first, last in spans)
            for _at, spans in (below[-1], above[0]))
        if through and stops:
            return True
    return False


def enclosed_wall_outlines(barrier: Any, enclosed_parts: Sequence[Any], rooms: Sequence[tuple[str, Any]],
                           doorways: Sequence[tuple[str, Any]]) -> tuple[dict[str, Any], ...]:
    """The outside edge of every connected body of walls, with everything it encloses filled in.

    A lone line hanging off a wall (a kerb, a grid line, a dimension) encloses nothing and is one stroke band wide, so it is dropped;
    nothing is extended or joined. Reported only when the body holds at least one room candidate and one closed doorway: a legend or a
    title block has cells but no door. An attached yard or screened enclosure belongs to the outline when its walls are drawn connected.
    A wall has two faces. Where most of the edge is one line with enclosed space right behind it (a site boundary, a frame round the
    plan) the outline stays ``unresolved``. The edge is the outer side of the drawn stroke bands. It is not an authenticated exterior wall, a footprint or an area.
    """
    filled = unary_union([barrier, *enclosed_parts])
    # a region no deeper than the thickest wall is the hollow of a wall, not a room behind it
    rooms = [(name, room) for name, room in rooms if not room.buffer(-_WALL_THICK_MAX_PT / 2.0, join_style=2).is_empty]
    reach = _HALF_PT + 2 * _EXACT_PT
    solid = filled.buffer(-reach, join_style=2).buffer(reach, join_style=2)
    out = []
    for body in getattr(solid, "geoms", (solid,)):
        if body.is_empty:
            continue
        shape = Polygon(body.exterior)
        room_ids = tuple(sorted(name for name, room in rooms if shape.covers(room.representative_point())))
        doorway_ids = tuple(sorted(name for name, doorway in doorways if shape.covers(doorway.centroid)))
        if room_ids and doorway_ids:
            behind_one_line = unary_union([room.buffer(2 * _PAIR_MIN_PT - _EXACT_PT, join_style=2) for _name, room in rooms])
            # tails no wider than a wall (a boundary line running on past the corner) say nothing about the edge: leave them out
            body_only = shape.buffer(-_WALL_THICK_MAX_PT / 2.0, join_style=2).buffer(_WALL_THICK_MAX_PT / 2.0, join_style=2)
            edge = shape.exterior.intersection(body_only.boundary.buffer(_EXACT_PT))
            depth = 1.0 - edge.intersection(behind_one_line).length / edge.length if edge.length else 0.0
            out.append({
                "status": "candidate" if depth >= 0.5 else "unresolved",
                "reason_code": "edge_has_wall_depth" if depth >= 0.5 else "edge_is_mostly_a_single_line",
                "edge_fraction_with_wall_depth": round(depth, 3),
                "polygon_pdf_pts": tuple((round(x, 4), round(y, 4)) for x, y in list(body.exterior.coords)[:-1]),
                "room_candidate_ids": room_ids, "doorway_closure_ids": doorway_ids,
                "exterior_physical_wall_authenticated": False, "metric_area_issued": False,
            })
    return tuple(sorted(out, key=lambda row: (row["polygon_pdf_pts"], row["room_candidate_ids"])))


def doorway_frame_leaks(part: Any, door: tuple[bool, tuple[float, float], float, float], min_room_inset: float) -> bool:
    """True when this region's two sides of one closed door meet only through a crack beside the door's frame.

    Widening the closed interval by one wall thickness at each end, over one wall thickness of depth, would then cut the region in
    two real rooms. A door between two places that also join elsewhere is not a leak.
    """
    horizontal, band, lo, hi = door
    centre = (band[0] + band[1]) / 2.0
    depth = (min(band[0], centre - _PAIR_MAX_PT), max(band[1], centre + _PAIR_MAX_PT))
    reach = (lo - _WALL_THICK_MAX_PT, hi + _WALL_THICK_MAX_PT)
    plug = (box(reach[0], depth[0], reach[1], depth[1]) if horizontal else box(depth[0], reach[0], depth[1], reach[1]))
    if not part.intersects(plug):
        return False
    rest = part.difference(plug)
    rooms = [piece for piece in getattr(rest, "geoms", (rest,))
             if not piece.is_empty and not piece.buffer(-min_room_inset, join_style=2).is_empty]
    if len(rooms) < 2:
        return False
    # both sides of the door must be among the separated rooms; a nook cut off by the plug itself is not a leak
    mid = (lo + hi) / 2.0
    step = _EXACT_PT * 4
    probes = ((Point(mid, depth[0] - step), Point(mid, depth[1] + step)) if horizontal
              else (Point(depth[0] - step, mid), Point(depth[1] + step, mid)))
    sides = [next((number for number, piece in enumerate(rooms) if piece.covers(probe)), None) for probe in probes]
    return None not in sides and sides[0] != sides[1]


__all__ = ["doorway_frame_leaks", "enclosed_wall_outlines", "floor_pattern_runs_through", "framed_leaf_doorways", "same_framed_doorway", "wall_outline_continuity_pieces"]
