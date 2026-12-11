"""Exact native annotation components; candidate opposing evidence only.

Inputs must be authenticated by the source producer before authority consumers
use this shadow geometry result. This does not measure or remove geometry.
"""
from __future__ import annotations

import marshal
import math
from bisect import bisect_left, bisect_right
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from hashlib import sha256

from pb_figured_dimension_evidence import classify_dimension_token
from pb_migration_contracts import EvidenceAtom, EvidenceResolutionStatus, stable_contract_id
from pb_wall_room_topology_typed_negative_evidence import KIND_DIMENSION, POLARITY_OPPOSING


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def _unit(a):
    length = math.hypot(*a)
    return None if not math.isfinite(length) or length <= 1e-9 else (a[0] / length, a[1] / length)


def _opposite_pairs(rows):
    """Retain all source pairs, rather than ranking coincident alternatives."""
    return tuple((a, b) for i, a in enumerate(rows) for b in rows[i + 1:]
        if _dot(a[1], b[1]) < 0 and abs(_cross(a[1], b[1])) <= .08)


def _source_lines(segments):
    """Retain all axes and exact connected splits, without bridging gaps.

    A queried witness need not itself be the dimension axis. Compile the page's
    source components first, then require complete coverage of the query.
    """
    lines = {i: tuple(line) for i, line in segments.items()
        if len(line) == 4 and all(math.isfinite(v) for v in line)
        and _unit(_sub(line[2:], line[:2])) is not None}
    at_endpoint = {}
    for i, line in lines.items():
        for point in (line[:2], line[2:]):
            at_endpoint.setdefault(point, set()).add(i)
    originals = tuple((frozenset((i,)), line) for i, line in lines.items())
    components = set()
    visited = set()
    for i in sorted(lines):
        if i in visited:
            continue
        line = lines[i]
        axis = _unit(_sub(line[2:], line[:2]))
        members, pending = set(), [i]
        while pending:
            member = pending.pop()
            if member in members:
                continue
            other = lines[member]
            other_axis = _unit(_sub(other[2:], other[:2]))
            # Exact collinearity avoids cumulative drift through a chain.
            if (abs(_cross(axis, other_axis)) > 1e-6
                    or any(abs(_cross(axis, _sub(p, line[:2]))) > 1e-6
                        for p in (other[:2], other[2:]))):
                continue
            members.add(member)
            for point in (other[:2], other[2:]):
                pending.extend(sorted(at_endpoint[point] - members))
        visited.update(members)
        points = {p for member in members
            for p in (lines[member][:2], lines[member][2:])}
        ordered = sorted(points, key=lambda p: (_dot(_sub(p, line[:2]), axis), p))
        components.add((frozenset(members), (*ordered[0], *ordered[-1])))
    return tuple(sorted(set((*originals, *components)),
        key=lambda r: (tuple(sorted(r[0])), r[1])))


def _dimension_end_reaches_geometry(point, direction, axis, segments, excluded, *, gap=3.0, feature_ids=None):
    """Follow the extension ray to source geometry, not another tick-only axis.

    A finite drafting gap is allowed at the final feature. Require a source
    corner/edge extending along the measured axis, away from a tick junction.
    Do not bridge arbitrary gaps between extension segments.
    """
    along = []
    edges = []
    diagonals = []
    for sid, line in segments.items():
        if sid in excluded or len(line)!=4: continue
        a,b=line[:2],line[2:]; d=_unit(_sub(b,a))
        if d is None: continue
        aa,bb=_sub(a,point),_sub(b,point)
        t0,t1=_dot(aa,direction),_dot(bb,direction)
        n0,n1=_dot(aa,axis),_dot(bb,axis)
        if abs(_cross(d,direction))<=1e-4 and max(abs(n0),abs(n1))<=.02:
            along.append(tuple(sorted((t0,t1))))
        elif (feature_ids is None or sid in feature_ids) and abs(_cross(d,axis))<=1e-4 and min(n0,n1)<=.02 and max(n0,n1)>=-.02 and abs(n1-n0)>=8:
            edges.append((t0,min(n0,n1),max(n0,n1)))
        elif .4<=abs(_dot(d,axis))<=.9:
            for t,n in ((t0,n0),(t1,n1)):
                if abs(n)<=.02: diagonals.append(t)
    end=0.
    for lo,hi in sorted(along):
        if lo>end+.03: break
        if hi>end: end=hi
    if end<=0: return False
    # A qualifying building feature must be beyond the originating hash,
    # near the extension terminus, and not itself another dimension hash.
    # The extension must terminate at a unique feature station. Multiple
    # fragments of one collinear edge are harmless; competing parallel faces
    # within the drafting gap are not independently owned endpoints.
    stations = sorted(t for t,_,_ in edges
                      if t>1 and abs(t-end)<=gap
                      and not any(abs(t-v)<=.1 for v in diagonals))
    if not stations:
        return False
    exact = [t for t in stations if abs(t-end)<=.03]
    if exact:
        return max(exact)-min(exact)<=.03
    return stations[-1]-stations[0]<=.03


# What a page's exact lines and words compile to; the facts are tuples of text and numbers, so they are shared.
_COMPILED: OrderedDict[bytes, tuple] = OrderedDict()
_COMPILED_MAX = 16


def compile_native_dimension_cap_components(
    *, segments: Mapping[str, Sequence[float]], words: Sequence[Mapping], include_spans: bool = False, feature_ids=None,
):
    """Compile immutable source geometry facts; no authority or dimension value.

    One sheet is compiled several times in a run. The facts depend on these arguments alone, so the same arguments,
    to the last bit, are compiled once.
    """
    try:
        key = sha256(marshal.dumps((
            [(i, tuple(line)) for i, line in segments.items()], [dict(word) for word in words], bool(include_spans),
            None if feature_ids is None else sorted(feature_ids),
        ), 2)).digest()
    except (TypeError, ValueError):  # an argument that is not plain text and numbers
        key = None
    known = _COMPILED.get(key)
    if known is None:
        known = _compile_native_dimension_cap_components(
            segments=segments, words=words, include_spans=include_spans, feature_ids=feature_ids)
        if key is not None:
            _COMPILED[key] = known
            while len(_COMPILED) > _COMPILED_MAX:
                _COMPILED.popitem(last=False)
    return known


def _compile_native_dimension_cap_components(
    *, segments: Mapping[str, Sequence[float]], words: Sequence[Mapping], include_spans: bool = False, feature_ids=None,
):
    """Compile immutable source geometry facts; no authority or dimension value.

    A native axis needs same-side perpendicular witnesses and an opposite pair
    of diagonal tick halves at BOTH terminators. Each axis endpoint must lie
    within the terminator tick's radius. Trusted numeric text must
    lie between those terminators and have matching native text direction.
    """
    # Exact endpoint addressing avoids rescanning the whole page for each
    # printed word. The same Euclidean equality predicate is applied below.
    endpoints = sorted((x, y, i, ox, oy)
        for i, line in segments.items() if len(line) == 4 and all(math.isfinite(v) for v in line)
        for (x, y), (ox, oy) in ((line[:2], line[2:]), (line[2:], line[:2])))
    components = []
    # Native text was already authenticated by SourceVisibilityProducer.
    # Defer until the first admissible original source axis, then classify
    # and spatially index each unchanged source word once rather than once
    # per split axis.
    word_index = None
    for line_ids, line in _source_lines(segments):
        if len(line) != 4 or not all(math.isfinite(v) for v in line):
            continue
        start, end = line[:2], line[2:]
        axis = _unit(_sub(end, start))
        if axis is None:
            continue
        length = math.hypot(*_sub(end, start))
        normal = (-axis[1], axis[0])
        if word_index is None:
            raw_dim_words = []
            for word in words:
                if not classify_dimension_token(str(word['text'])).is_linear_dimension:
                    continue
                text_axis = _unit(tuple(word['axis']))
                if text_axis is None:
                    continue
                x0, y0, x1, y1 = word['bbox']
                cx = (x0 + x1) / 2.0
                cy = (y0 + y1) / 2.0
                span = abs(x1 - x0) + abs(y1 - y0)
                pad = 1.5 * span + max(1e-6, span * 1e-4) + 1e-3
                raw_dim_words.append((cx, cy, x0, y0, x1, y1, text_axis, word, pad))
            if not raw_dim_words:
                return ()
            max_pad = max(item[8] for item in raw_dim_words)
            horiz_words = sorted(
                (item for item in raw_dim_words if abs(item[6][1]) <= 2.5e-4),
                key=lambda item: item[1],
            )
            horiz_cys = [item[1] for item in horiz_words]
            vert_words = sorted(
                (item for item in raw_dim_words if abs(item[6][0]) <= 2.5e-4),
                key=lambda item: item[0],
            )
            vert_cxs = [item[0] for item in vert_words]
            all_words = sorted(raw_dim_words, key=lambda item: item[0])
            all_cxs = [item[0] for item in all_words]
            word_index = (max_pad, horiz_words, horiz_cys, vert_words, vert_cxs, all_words, all_cxs)
        max_pad, horiz_words, horiz_cys, vert_words, vert_cxs, all_words, all_cxs = word_index
        sx, sy = start
        ex, ey = end
        min_x = sx if sx <= ex else ex
        max_x = ex if sx <= ex else sx
        min_y = sy if sy <= ey else ey
        max_y = ey if sy <= ey else sy
        if abs(axis[1]) <= 1e-4:
            w_lo = bisect_left(horiz_cys, min_y - max_pad)
            w_hi = bisect_right(horiz_cys, max_y + max_pad)
            candidate_words = horiz_words[w_lo:w_hi]
        elif abs(axis[0]) <= 1e-4:
            w_lo = bisect_left(vert_cxs, min_x - max_pad)
            w_hi = bisect_right(vert_cxs, max_x + max_pad)
            candidate_words = vert_words[w_lo:w_hi]
        else:
            w_lo = bisect_left(all_cxs, min_x - max_pad)
            w_hi = bisect_right(all_cxs, max_x + max_pad)
            candidate_words = all_words[w_lo:w_hi]
        for cx, cy, x0, y0, x1, y1, text_axis, word, _pad in candidate_words:
            if cx < min_x - max_pad or cx > max_x + max_pad or cy < min_y - max_pad or cy > max_y + max_pad:
                continue
            if abs(_cross(axis, text_axis)) > 1e-4:
                continue
            center = (cx, cy)
            height = abs(normal[0]) * (x1 - x0) + abs(normal[1]) * (y1 - y0)
            tolerance = max(1e-6, height * 1e-4)
            along = _dot(_sub(center, start), axis)
            across = abs(_dot(_sub(center, start), normal))
            if height <= 0 or not -tolerance <= along <= length + tolerance:
                continue
            if not tolerance < across <= height * 1.5:
                continue
            if word.get("native_writing_side"):
                # In PDF user-space the printed text sits to the right of
                # its directed baseline normal (above left-to-right text).
                # Only authenticated native writing direction enables this.
                if _cross(text_axis, _sub(center, start)) >= -tolerance:
                    continue
            terminators = []
            # A tick junction may be inside an overhanging native axis. Find
            # all perpendicular source witnesses crossing that axis; never
            # choose a nearest or first junction.
            lo = bisect_left(endpoints, (min(start[0], end[0]) - tolerance,))
            hi = bisect_right(endpoints, (max(start[0], end[0]) + tolerance, math.inf))
            junctions = set()
            for x, y, other_id, ox, oy in endpoints[lo:hi]:
                if other_id in line_ids:
                    continue
                point = (x, y)
                away = _unit(_sub((ox, oy), point))
                u = _dot(_sub(point, start), axis)
                if (away is not None and abs(_dot(axis, away)) <= 1e-4
                        and abs(_dot(_sub(point, start), normal)) <= tolerance
                        and -tolerance <= u <= length + tolerance):
                    junctions.add(point)
            for endpoint in sorted(junctions):
                caps, ticks = [], []
                lo = bisect_left(endpoints, (endpoint[0] - tolerance,))
                hi = bisect_right(endpoints, (endpoint[0] + tolerance, math.inf))
                for x, y, other_id, ox, oy in endpoints[lo:hi]:
                    if other_id in line_ids:
                        continue
                    if math.hypot(*_sub((x, y), endpoint)) > tolerance:
                        continue
                    away = _sub((ox, oy), endpoint)
                    direction = _unit(away)
                    if direction is None:
                        continue
                    cosine = abs(_dot(axis, direction))
                    if cosine <= 1e-4:
                        caps.append((other_id, direction))
                    elif .4 <= cosine <= .9 and .2 * height <= math.hypot(*away) <= height:
                        ticks.append((other_id, direction, math.hypot(*away)))
                tick_pairs = _opposite_pairs(ticks)
                if not caps or not tick_pairs:
                    continue
                u = _dot(_sub(endpoint, start), axis)
                terminators.append((u, caps, tick_pairs))
            for first in terminators:
                for last in terminators:
                    u0, caps0, ticks0 = first
                    u1, caps1, ticks1 = last
                    if u1 - u0 <= tolerance or not u0 - tolerance <= along <= u1 + tolerance:
                        continue
                    # Entire native axis coverage requires both terminal
                    # overhangs to be bounded by their own diagonal ticks.
                    # A valid *interior* figured dimension (e.g. 90 mm
                    # between two ticks on a long 1360/90/450 chain) need
                    # not terminate the complete collinear source axis.
                    # The original endpoint-overhang gate still applies to
                    # outside terminators. For interior terminators, require
                    # source-owned separate cap and opposing diagonal tick
                    # halves at BOTH exact axis intersections. Do not infer
                    # a cap or gap from text or a nearest point.
                    def local_native_terminator(u, ticks, caps, *, is_first):
                        radius = max(t[2] for pair in ticks for t in pair)
                        outer_overhang = u if is_first else length - u
                        if outer_overhang <= radius + tolerance:
                            return ticks
                        # Strictly interior terminators must be *actual*
                        # meeting endpoints of two different collinear PDF
                        # primitives extending in opposite axis directions.
                        # A single long overhanging witness never qualifies:
                        # this preserves the existing anti-false-opening test.
                        junction = (start[0] + axis[0]*u, start[1] + axis[1]*u)
                        before_ids, after_ids = set(), set()
                        for sid in line_ids:
                            segment = segments[sid]
                            a, b = segment[:2], segment[2:]
                            if (math.hypot(*_sub(a, junction)) > tolerance
                                    and math.hypot(*_sub(b, junction)) > tolerance):
                                continue
                            other = b if math.hypot(*_sub(a, junction)) <= tolerance else a
                            direction = _dot(_sub(other, junction), axis)
                            if direction < -tolerance:
                                before_ids.add(sid)
                            elif direction > tolerance:
                                after_ids.add(sid)
                        if not before_ids or not after_ids:
                            return ()
                        return tuple(pair for pair in ticks
                            if len({pair[0][0], pair[1][0]}) == 2
                            and all(t[0] not in line_ids for t in pair)
                            and any(cap[0] not in line_ids
                                    and cap[0] not in {pair[0][0], pair[1][0]}
                                    for cap in caps))
                    valid0 = local_native_terminator(u0, ticks0, caps0, is_first=True)
                    valid1 = local_native_terminator(u1, ticks1, caps1, is_first=False)
                    # Outer-axis overhangs retain the pre-existing strict
                    # terminal tick-radius condition, not the interior rule.
                    if u0 < 0 or u1 > length:
                        continue
                    cap_pairs = tuple((a, b) for a in caps0 for b in caps1
                        if _dot(a[1], b[1]) > 0 and abs(_cross(a[1], b[1])) <= 1e-4)
                    if not valid0 or not valid1 or not cap_pairs:
                        continue
                    covered = set(line_ids)
                    covered.update(t[0] for pair in (*valid0, *valid1) for t in pair)
                    covered.update(t[0] for pair in cap_pairs for t in pair)
                    component = (tuple(sorted(line_ids)), str(word['id']), frozenset(covered))
                    if include_spans:
                        # A figured chain owns only the adjacent tick interval containing its text.
                        if any(u0 + tolerance < t[0] < u1 - tolerance for t in terminators):
                            continue
                        if abs(along - (u0+u1)/2) > max(0.5, (u1-u0)*.05):
                            continue
                        p0 = tuple(start[i]+axis[i]*u0 for i in range(2))
                        p1 = tuple(start[i]+axis[i]*u1 for i in range(2))
                        if not any(_dimension_end_reaches_geometry(p0, a[1], axis, segments, line_ids, feature_ids=feature_ids)
                                   and _dimension_end_reaches_geometry(p1, b[1], axis, segments, line_ids, feature_ids=feature_ids)
                                   for a,b in cap_pairs):
                            continue
                        component += (u1-u0,)
                    components.append(component)
    return tuple(sorted(set(components),
        key=lambda row: (row[0], row[1], tuple(sorted(row[2])), row[3:])))


def native_dimension_cap_evidence_from_components(
    *, components, selected_ids: Sequence[str], document_id: str, page_id: str,
    revision_id: str, source_sha256: str, snapshot_id: str,
) -> tuple[EvidenceAtom, ...]:
    """Nominate fully covered supports from previously compiled source facts.

    This geometry helper is not an authority. Producer callers must reprove all
    current source receipts before supplying immutable compiled facts.
    """
    selected = frozenset(selected_ids)
    if not selected:
        return ()
    covered_ids = frozenset(i for _lines, _word, covered in components for i in covered)
    if not selected <= covered_ids:
        return ()
    atoms = []
    for line_ids, word_id, covered in sorted(set(components),
            key=lambda row: (row[0], row[1], tuple(sorted(row[2])))):
        if not selected & covered:
            continue
        metadata = dict(revision_id=revision_id, source_sha256=source_sha256,
            snapshot_id=snapshot_id, polarity=POLARITY_OPPOSING,
            dimension_line_observation_ids=line_ids, text_observation_id=word_id,
            source_observation_ids=tuple(sorted(covered)),
            opening_support_observation_ids=tuple(sorted(selected)),
            all_opening_support_covered=True)
        atoms.append(EvidenceAtom(
            evidence_id=stable_contract_id('native_dimension_cap_evidence', metadata),
            document_id=document_id, page_id=page_id, kind=KIND_DIMENSION,
            method='native_dimension_cap_source_topology',
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=('native_dimension_cap_tick_text_topology',), metadata=metadata))
    return tuple(atoms)


def collect_native_dimension_cap_evidence(
    *, segments: Mapping[str, Sequence[float]], words: Sequence[Mapping],
    selected_ids: Sequence[str], document_id: str, page_id: str,
    revision_id: str, source_sha256: str, snapshot_id: str,
) -> tuple[EvidenceAtom, ...]:
    """Compile and nominate complete components without measuring text."""
    selected = frozenset(selected_ids)
    if not selected or not selected <= segments.keys():
        return ()
    if any(len(segments[i]) != 4 or not all(math.isfinite(v) for v in segments[i]) for i in selected):
        return ()
    components = compile_native_dimension_cap_components(segments=segments, words=words)
    return native_dimension_cap_evidence_from_components(components=components,
        selected_ids=tuple(selected), document_id=document_id, page_id=page_id,
        revision_id=revision_id, source_sha256=source_sha256, snapshot_id=snapshot_id)
