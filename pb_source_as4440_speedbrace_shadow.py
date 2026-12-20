"""AS 4440 SpeedBrace / steelbrace shadow parser for nailplated truss roofs.

Shadow-only. Angle/layout defaults are not invented when the source omits them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

SNAP_TOLERANCE_PT: float = 2.5
MAX_SAFETY_CAP_PRIMITIVES: int = 20_000

_TRIGGERS = (
    "SPEEDBRACE",
    "SPEED BRACE",
    "STEELBRACE",
    "STEEL BRACE",
    "ROOF BRACE",
    "TOP CHORD BRACE",
    "AS 4440",
    "AS4440",
)


@dataclass(frozen=True)
class As4440SpeedBraceCandidate:
    raw_text: str
    brace_system: str
    plan_angle_deg: Optional[float]
    both_sides_of_ridge: Optional[bool]
    crosses_every_truss: Optional[bool]
    end_fixing_note: str
    length_m: Optional[float]
    position: Tuple[float, float] = (0.0, 0.0)
    status: str = "CANDIDATE"
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


def snap_point(x: float, y: float, snap_tol: float = SNAP_TOLERANCE_PT) -> Tuple[float, float]:
    if snap_tol <= 0.0:
        return (x, y)
    return (round(x / snap_tol) * snap_tol, round(y / snap_tol) * snap_tol)


def parse_as4440_speedbrace(text: str) -> Optional[Dict[str, Any]]:
    clean = (text or "").strip()
    if not clean:
        return None
    upper = clean.upper()
    if not any(t in upper for t in _TRIGGERS):
        return None

    if "SPEED" in upper:
        system = "SPEEDBRACE"
    elif "STEELBRACE" in upper or "STEEL BRACE" in upper:
        system = "STEELBRACE"
    else:
        system = "ROOF_TOP_CHORD_BRACE"

    angle: Optional[float] = None
    ang = re.search(r"(\d+(?:\.\d+)?)\s*(?:DEG|°)", upper)
    if ang:
        try:
            candidate = float(ang.group(1))
        except (TypeError, ValueError, OverflowError):
            candidate = None
        # AS 4440 practice band commonly cited 30–45°; retain printed value only.
        if candidate is not None and 0.0 < candidate < 90.0:
            angle = candidate

    both_sides: Optional[bool]
    if any(t in upper for t in ("BOTH SIDES", "EACH SIDE", "EITHER SIDE", "BOTH PLANES")):
        both_sides = True
    elif any(t in upper for t in ("ONE SIDE", "SINGLE SIDE")):
        both_sides = False
    else:
        both_sides = None

    crosses: Optional[bool]
    if any(t in upper for t in ("EVERY TRUSS", "EACH TRUSS", "ALL TRUSSES")):
        crosses = True
    elif "ALTERNATE" in upper:
        crosses = False
    else:
        crosses = None

    end_fixing = ""
    if "WRAP" in upper and ("TOP PLATE" in upper or "PLATE" in upper):
        end_fixing = "WRAP_AND_NAIL_TO_TOP_PLATE"
    elif "TOP PLATE" in upper:
        end_fixing = "FIXED_TO_TOP_PLATE"
    elif "NAIL" in upper or "FIX" in upper:
        end_fixing = "SOURCE_NOTED_FIXING"
    else:
        end_fixing = "UNKNOWN"

    length_m: Optional[float] = None
    lm = re.search(r"\b(\d+(?:\.\d+)?)\s*M\b", upper)
    if lm:
        try:
            length_m = float(lm.group(1))
        except (TypeError, ValueError, OverflowError):
            length_m = None
        if length_m is not None and (length_m != length_m or length_m <= 0.0):
            length_m = None

    return {
        "brace_system": system,
        "plan_angle_deg": angle,
        "both_sides_of_ridge": both_sides,
        "crosses_every_truss": crosses,
        "end_fixing_note": end_fixing,
        "length_m": length_m,
    }


class SourceAs4440SpeedBraceShadowAuthority:
    """Extract AS 4440 SpeedBrace / steelbrace notes in shadow mode."""

    def __init__(self, snap_tolerance: float = SNAP_TOLERANCE_PT) -> None:
        self.snap_tolerance = snap_tolerance

    def process_callouts(
        self, raw_callouts: Sequence[Tuple[str, Tuple[float, float]]]
    ) -> List[As4440SpeedBraceCandidate]:
        rows = list(raw_callouts)
        if len(rows) > MAX_SAFETY_CAP_PRIMITIVES:
            rows = rows[:MAX_SAFETY_CAP_PRIMITIVES]
        results: List[As4440SpeedBraceCandidate] = []
        seen = set()
        for text, raw_pos in rows:
            parsed = parse_as4440_speedbrace(text)
            if not parsed:
                continue
            snapped = snap_point(raw_pos[0], raw_pos[1], self.snap_tolerance)
            key = (
                parsed["brace_system"],
                parsed["plan_angle_deg"],
                parsed["both_sides_of_ridge"],
                snapped,
            )
            if key in seen:
                continue
            seen.add(key)
            results.append(
                As4440SpeedBraceCandidate(
                    raw_text=text,
                    brace_system=str(parsed["brace_system"]),
                    plan_angle_deg=parsed["plan_angle_deg"],
                    both_sides_of_ridge=parsed["both_sides_of_ridge"],
                    crosses_every_truss=parsed["crosses_every_truss"],
                    end_fixing_note=str(parsed["end_fixing_note"]),
                    length_m=parsed["length_m"],
                    position=snapped,
                )
            )
        return results
