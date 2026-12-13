"""AS 1684 timber wall bracing-unit shadow parser.

Produces CANDIDATE bracing units from schedule/plan callouts. Capacity (kN/m)
is retained only when the source prints it; length alone never invents capacity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

SNAP_TOLERANCE_PT: float = 2.5
MAX_SAFETY_CAP_PRIMITIVES: int = 20_000

_BRACE_TRIGGERS = (
    "BRACING UNIT",
    "WALL BRACING",
    "BRACING PANEL",
    "PLY BRACE",
    "PLYWOOD BRACE",
    "SHEET BRACE",
    "METAL ANGLE BRACE",
    "STRAP BRACE",
    "DIAGONAL BRACE",
    "METHOD A",
    "METHOD B",
    "TYPE A BRACE",
    "TYPE B BRACE",
)

_TYPE_MAP = (
    (("PLYWOOD", "PLY BRACE", "PLY "), "PLYWOOD_SHEET"),
    (("HARDBOARD", "TEMPEST"), "HARDBOARD_SHEET"),
    (("METAL ANGLE", "ANGLE BRACE"), "METAL_ANGLE"),
    (("STRAP", "SPEEDBRACE", "STEELBRACE"), "METAL_STRAP"),
    (("SHEET BRACE", "SHEET BRACING"), "STRUCTURAL_SHEET"),
    (("METHOD A", "TYPE A"), "METHOD_A"),
    (("METHOD B", "TYPE B"), "METHOD_B"),
)


@dataclass(frozen=True)
class As1684WallBracingUnitCandidate:
    raw_text: str
    bracing_system: str
    unit_mark: str
    length_m: Optional[float]
    height_m: Optional[float]
    capacity_kn_per_m: Optional[float]
    position: Tuple[float, float] = (0.0, 0.0)
    status: str = "CANDIDATE"
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


def snap_point(x: float, y: float, snap_tol: float = SNAP_TOLERANCE_PT) -> Tuple[float, float]:
    if snap_tol <= 0.0:
        return (x, y)
    return (round(x / snap_tol) * snap_tol, round(y / snap_tol) * snap_tol)


def _optional_float(match: Optional[re.Match[str]]) -> Optional[float]:
    if match is None:
        return None
    try:
        value = float(match.group(1))
    except (TypeError, ValueError, OverflowError):
        return None
    if value != value or value <= 0.0:  # NaN / non-positive
        return None
    return value


def parse_as1684_wall_bracing_unit(text: str) -> Optional[Dict[str, Any]]:
    clean = (text or "").strip()
    if not clean:
        return None
    upper = clean.upper()
    if not any(trig in upper for trig in _BRACE_TRIGGERS):
        return None

    bracing_system = "UNKNOWN"
    for keys, label in _TYPE_MAP:
        if any(k in upper for k in keys):
            bracing_system = label
            break

    # Require a separator or trailing digit so "BRACING" is not a unit mark.
    mark_match = re.search(
        r"\b(?:BU|BR|WB)(?:[-\s]?([A-Z]*\d[A-Z0-9]{0,5})|(\d{1,4}))\b",
        upper,
    )
    unit_mark = mark_match.group(0).replace(" ", "") if mark_match else ""

    length_m = _optional_float(
        re.search(r"(?:L(?:ENGTH)?|PANEL)\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*M\b", upper)
    )
    if length_m is None:
        # Common schedule form: "2400 lg" / "2.4m long"
        mm_match = re.search(r"\b(\d{3,5})\s*(?:LG|LONG|MM)\b", upper)
        if mm_match:
            mm_val = float(mm_match.group(1))
            if 300.0 <= mm_val <= 12000.0:
                length_m = mm_val / 1000.0
        else:
            length_m = _optional_float(
                re.search(r"\b(\d+(?:\.\d+)?)\s*M\s*(?:LG|LONG|LENGTH)\b", upper)
            )

    height_m = _optional_float(
        re.search(r"(?:H(?:EIGHT)?|WALL\s*H)\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*M\b", upper)
    )
    if height_m is None:
        hm = re.search(r"\b(\d{3,4})\s*H(?:IGH)?\b", upper)
        if hm:
            hm_val = float(hm.group(1))
            if 1800.0 <= hm_val <= 4000.0:
                height_m = hm_val / 1000.0

    capacity = _optional_float(
        re.search(
            r"(\d+(?:\.\d+)?)\s*KN\s*(?:/\s*|PER\s*)M(?:ETRE|ETER)?\b",
            upper,
        )
    )

    return {
        "bracing_system": bracing_system,
        "unit_mark": unit_mark,
        "length_m": length_m,
        "height_m": height_m,
        "capacity_kn_per_m": capacity,
    }


class SourceAs1684WallBracingUnitShadowAuthority:
    """Extract AS 1684 wall bracing units in shadow candidate mode."""

    def __init__(self, snap_tolerance: float = SNAP_TOLERANCE_PT) -> None:
        self.snap_tolerance = snap_tolerance

    def process_callouts(
        self, raw_callouts: Sequence[Tuple[str, Tuple[float, float]]]
    ) -> List[As1684WallBracingUnitCandidate]:
        rows = list(raw_callouts)
        if len(rows) > MAX_SAFETY_CAP_PRIMITIVES:
            rows = rows[:MAX_SAFETY_CAP_PRIMITIVES]
        results: List[As1684WallBracingUnitCandidate] = []
        seen = set()
        for text, raw_pos in rows:
            parsed = parse_as1684_wall_bracing_unit(text)
            if not parsed:
                continue
            snapped = snap_point(raw_pos[0], raw_pos[1], self.snap_tolerance)
            key = (
                parsed["bracing_system"],
                parsed["unit_mark"],
                parsed["length_m"],
                parsed["capacity_kn_per_m"],
                snapped,
            )
            if key in seen:
                continue
            seen.add(key)
            results.append(
                As1684WallBracingUnitCandidate(
                    raw_text=text,
                    bracing_system=str(parsed["bracing_system"]),
                    unit_mark=str(parsed["unit_mark"]),
                    length_m=parsed["length_m"],
                    height_m=parsed["height_m"],
                    capacity_kn_per_m=parsed["capacity_kn_per_m"],
                    position=snapped,
                )
            )
        return results
