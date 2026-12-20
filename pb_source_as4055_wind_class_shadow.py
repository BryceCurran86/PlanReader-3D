"""AS 4055 site wind-class shadow parser for Australian residential carpentry.

Shadow-only. Detection of a wind-class token is not measurement authority and
never becomes FIRM capacity, bracing demand, or commercial quantity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

SNAP_TOLERANCE_PT: float = 2.5
MAX_SAFETY_CAP_PRIMITIVES: int = 20_000

# Explicit AS 4055 residential classes only. No invented N2 default.
_VALID_CLASSES = frozenset(
    {f"N{i}" for i in range(1, 7)} | {f"C{i}" for i in range(1, 5)}
)

_CLASS_RE = re.compile(
    r"\b(?:WIND\s*(?:CLASS|RATING|CATEGORY)?\s*[:=\-]?\s*)?"
    r"(?P<cls>[NC][1-6])\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class As4055WindClassCandidate:
    raw_text: str
    wind_class: str
    region_kind: str  # "non_cyclonic" | "cyclonic" | "unknown"
    position: Tuple[float, float] = (0.0, 0.0)
    status: str = "CANDIDATE"
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


def snap_point(x: float, y: float, snap_tol: float = SNAP_TOLERANCE_PT) -> Tuple[float, float]:
    if snap_tol <= 0.0:
        return (x, y)
    return (round(x / snap_tol) * snap_tol, round(y / snap_tol) * snap_tol)


def parse_as4055_wind_class(text: str) -> Optional[Dict[str, Any]]:
    """Parse an explicit AS 4055 N1–N6 / C1–C4 token from callout text.

    Returns None when no explicit class is present. Never invents N2/N3.
    Ambiguous multi-class strings without a single owned token abstain.
    """
    clean = (text or "").strip()
    if not clean:
        return None
    upper = clean.upper()
    # Require wind context OR an unambiguous class token next to WIND / AS 4055.
    has_wind_context = any(
        token in upper
        for token in (
            "WIND CLASS",
            "WIND RATING",
            "WIND CATEGORY",
            "AS 4055",
            "AS4055",
            "SITE WIND",
            "DESIGN WIND",
        )
    )
    matches = [m.group("cls").upper() for m in _CLASS_RE.finditer(upper)]
    matches = [c for c in matches if c in _VALID_CLASSES]
    if not matches:
        return None
    unique = sorted(set(matches))
    if len(unique) != 1:
        return {
            "wind_class": "UNKNOWN",
            "region_kind": "unknown",
            "status_reason": "conflicting_or_multiple_wind_classes",
            "observed_classes": tuple(unique),
        }
    cls = unique[0]
    if not has_wind_context and "WIND" not in upper and cls[0] == "C":
        # Bare "C2" alone (finish code etc.) is not wind authority.
        if "CYCLON" not in upper:
            return None
    if not has_wind_context and cls[0] == "N" and "WIND" not in upper:
        # Bare "N3" without wind wording is not owned.
        return None
    region = "cyclonic" if cls.startswith("C") else "non_cyclonic"
    return {
        "wind_class": cls,
        "region_kind": region,
        "status_reason": "explicit_as4055_token",
        "observed_classes": (cls,),
    }


class SourceAs4055WindClassShadowAuthority:
    """Extract job wind-class badges in shadow candidate mode."""

    def __init__(self, snap_tolerance: float = SNAP_TOLERANCE_PT) -> None:
        self.snap_tolerance = snap_tolerance

    def process_callouts(
        self, raw_callouts: Sequence[Tuple[str, Tuple[float, float]]]
    ) -> List[As4055WindClassCandidate]:
        rows = list(raw_callouts)
        if len(rows) > MAX_SAFETY_CAP_PRIMITIVES:
            rows = rows[:MAX_SAFETY_CAP_PRIMITIVES]
        results: List[As4055WindClassCandidate] = []
        seen = set()
        for text, raw_pos in rows:
            parsed = parse_as4055_wind_class(text)
            if not parsed:
                continue
            snapped = snap_point(raw_pos[0], raw_pos[1], self.snap_tolerance)
            key = (parsed["wind_class"], snapped)
            if key in seen:
                continue
            seen.add(key)
            results.append(
                As4055WindClassCandidate(
                    raw_text=text,
                    wind_class=str(parsed["wind_class"]),
                    region_kind=str(parsed["region_kind"]),
                    position=snapped,
                    metadata={
                        "status_reason": parsed.get("status_reason"),
                        "observed_classes": list(parsed.get("observed_classes") or ()),
                    },
                )
            )
        return results
