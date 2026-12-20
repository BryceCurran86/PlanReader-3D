"""DH03.2: bounded translation of independently authenticated parallel walls.

This solver accepts caller-verified physical wall and dimension receipts, not
diagnostic tracer dictionaries. It does not issue physical or quantity authority.
A connected component is solved atomically from independently fixed anchors.
DH04 must reconcile junctions/openings before adopting any proposed translation.
"""
from dataclasses import dataclass
from math import isfinite
from collections import defaultdict, deque


@dataclass(frozen=True)
class WallPosition:
    wall_id: str
    axis: str
    lower_mm: float
    upper_mm: float
    physical_receipt: str
    anchor_receipt: str = ""


@dataclass(frozen=True)
class FiguredSpan:
    observation_id: str
    first_wall: str
    first_face: str
    second_wall: str
    second_face: str
    value_mm: float
    first_endpoint_receipt: str
    second_endpoint_receipt: str


@dataclass(frozen=True)
class CorrectionResult:
    translations_mm: dict[str, float]
    corrected_positions_mm: dict[str, tuple[float, float]]
    rejected: dict[str, str]


def solve_wall_positions(walls, spans, *, max_shift_mm, tolerance_mm=0.1):
    """Propose rigid normal translations; positive dimensions run low to high.

    Receipt strings identify previously independently verified evidence; this
    function does not authenticate them. Reject ambiguous, unanchored,
    inconsistent or excessive-shift components, leaving their walls unchanged.
    """
    if not (isfinite(max_shift_mm) and isfinite(tolerance_mm)
            and 0 < tolerance_mm <= max_shift_mm):
        raise ValueError("invalid correction limits")
    walls = tuple(walls)
    spans = tuple(spans)
    by_id = {w.wall_id: w for w in walls}
    if len(by_id) != len(walls):
        raise ValueError("duplicate wall identity")
    if any(not w.wall_id or not w.physical_receipt or w.axis not in ("x", "y")
           or not isfinite(w.lower_mm) or not isfinite(w.upper_mm)
           or w.lower_mm >= w.upper_mm for w in walls):
        raise ValueError("invalid physical wall input")
    graph = defaultdict(list)
    rejected = {}
    invalid = set()
    counts = defaultdict(int)
    for s in spans:
        counts[s.observation_id] += 1
    for s in spans:
        a, b = by_id.get(s.first_wall), by_id.get(s.second_wall)
        if (not s.observation_id or counts[s.observation_id] != 1
                or a is None or b is None or a == b or a.axis != b.axis
                or s.first_face not in ("lower", "upper")
                or s.second_face not in ("lower", "upper")
                or not s.first_endpoint_receipt or not s.second_endpoint_receipt
                or s.first_endpoint_receipt == s.second_endpoint_receipt
                or not isfinite(s.value_mm) or s.value_mm <= 0):
            rejected[s.observation_id] = "invalid_dimension_binding"
            invalid.update(w.wall_id for w in (a, b) if w is not None)
            continue
        x = getattr(a, s.first_face + "_mm")
        y = getattr(b, s.second_face + "_mm")
        if y <= x:
            rejected[s.observation_id] = "reversed_or_coincident_faces"
            invalid.update((a.wall_id, b.wall_id))
            continue
        delta = s.value_mm - (y - x)
        graph[a.wall_id].append((b.wall_id, delta))
        graph[b.wall_id].append((a.wall_id, -delta))
    translations = {}
    visited = set()
    for root in sorted(graph):
        if root in visited:
            continue
        relative = {root: 0.0}
        queue = deque([root])
        conflict = False
        while queue:
            u = queue.popleft()
            for v, delta in sorted(graph[u]):
                expected = relative[u] + delta
                if v in relative:
                    conflict |= abs(relative[v] - expected) > tolerance_mm
                else:
                    relative[v] = expected
                    queue.append(v)
        visited.update(relative)
        anchors = [-relative[u] for u in sorted(relative) if by_id[u].anchor_receipt]
        reason = None
        if invalid.intersection(relative):
            reason = "invalid_dimension_component"
        elif conflict:
            reason = "conflicting_dimension_cycle"
        elif not anchors:
            reason = "unanchored_component"
        elif max(anchors) - min(anchors) > tolerance_mm:
            reason = "conflicting_fixed_anchors"
        else:
            shifts = {u: (0.0 if by_id[u].anchor_receipt else d + anchors[0])
                      for u, d in relative.items()}
            if any(abs(d) > max_shift_mm for d in shifts.values()):
                reason = "shift_exceeds_limit"
            elif any(abs(shifts[v] - shifts[u] - delta) > tolerance_mm
                     for u in shifts for v, delta in graph[u]):
                reason = "residual_exceeds_tolerance"
            else:
                translations.update(shifts)
        if reason:
            rejected.update({u: reason for u in relative})
    return CorrectionResult(translations, {
        u: (by_id[u].lower_mm + d, by_id[u].upper_mm + d)
        for u, d in translations.items()
    }, rejected)
