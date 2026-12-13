"""AS 1684 continuous uplift / cyclone-rod tie-down chain shadow model.

Models the roof→plate→stud→slab path as typed CANDIDATE links. A lone connector
callout without a continuous path is retained as incomplete, never as FIRM.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

SNAP_TOLERANCE_PT: float = 2.5
MAX_SAFETY_CAP_PRIMITIVES: int = 20_000

# Ordered AS 1684 uplift path (roof down to footing).
CHAIN_LINK_ORDER: Tuple[str, ...] = (
    "roof_cladding_to_batten",
    "batten_to_truss_or_rafter",
    "truss_or_rafter_to_top_plate",
    "top_plate_to_stud",
    "stud_to_bottom_plate",
    "bottom_plate_to_floor_or_slab",
)

_ROD_TRIGGERS = (
    "CYCLONE ROD",
    "CYCLONE RODS",
    "HOLD DOWN ROD",
    "HOLD-DOWN ROD",
    "HOLDDOWN ROD",
    "TIE DOWN ROD",
    "TIE-DOWN ROD",
    "FULL HEIGHT ROD",
    "FULL-HEIGHT ROD",
    "M10 ROD",
    "M12 ROD",
    "M16 ROD",
    "THREADED ROD",
)

_CONNECTOR_TRIGGERS = (
    "TRIPLE GRIP",
    "MULTIGRIP",
    "MULTI-GRIP",
    "CYCLONE STRAP",
    "GALE STRAP",
    "FRAMING ANCHOR",
    "TRUSS BOOT",
    "TRUSS TIE",
    "RAFTER TIE",
    "TIE-DOWN",
    "TIE DOWN",
)


@dataclass(frozen=True)
class As1684TieDownChainLink:
    link_role: str
    evidence_text: str
    connector_or_member: str
    diameter_mm: Optional[float] = None
    washer_note: str = ""
    status: str = "CANDIDATE"


@dataclass(frozen=True)
class As1684CycloneRodTieDownChainCandidate:
    raw_text: str
    chain_id: str
    links: Tuple[As1684TieDownChainLink, ...]
    continuous: bool
    missing_link_roles: Tuple[str, ...]
    rod_diameter_mm: Optional[float]
    position: Tuple[float, float] = (0.0, 0.0)
    status: str = "CANDIDATE"
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


def snap_point(x: float, y: float, snap_tol: float = SNAP_TOLERANCE_PT) -> Tuple[float, float]:
    if snap_tol <= 0.0:
        return (x, y)
    return (round(x / snap_tol) * snap_tol, round(y / snap_tol) * snap_tol)


def _parse_rod_diameter_mm(upper: str) -> Optional[float]:
    m = re.search(r"\bM\s*(10|12|16|20)\b", upper)
    if m:
        return float(m.group(1))
    m2 = re.search(r"\b(\d{1,2})\s*MM\s*(?:DIA|DIAM(?:ETER)?|ROD)\b", upper)
    if m2:
        val = float(m2.group(1))
        if val in (10.0, 12.0, 16.0, 20.0):
            return val
    return None


def _infer_links_from_text(upper: str, diameter_mm: Optional[float]) -> List[As1684TieDownChainLink]:
    links: List[As1684TieDownChainLink] = []

    def add(role: str, member: str) -> None:
        links.append(
            As1684TieDownChainLink(
                link_role=role,
                evidence_text=upper[:240],
                connector_or_member=member,
                diameter_mm=diameter_mm if "ROD" in member else None,
                washer_note="AS1684_WASHER_REQUIRED" if "ROD" in member and "WASHER" in upper else "",
            )
        )

    if any(t in upper for t in ("ROOF SCREW", "CLADDING SCREW", "SHEET FIXING", "ROOF SHEET")):
        add("roof_cladding_to_batten", "ROOF_SHEET_FASTENER")
    if any(t in upper for t in ("BATTEN", "TOP HAT")):
        add("batten_to_truss_or_rafter", "BATTEN_TO_TRUSS_FIXING")
    if any(
        t in upper
        for t in (
            "TRIPLE GRIP",
            "MULTIGRIP",
            "MULTI-GRIP",
            "CYCLONE STRAP",
            "GALE STRAP",
            "FRAMING ANCHOR",
            "TRUSS BOOT",
            "TRUSS TIE",
            "RAFTER TIE",
        )
    ):
        member = "CYCLONE_STRAP" if "STRAP" in upper else "FRAMING_ANCHOR"
        if "BOOT" in upper:
            member = "TRUSS_BOOT"
        if "TRIPLE" in upper:
            member = "TRIPLE_GRIP"
        add("truss_or_rafter_to_top_plate", member)
    if any(t in upper for t in _ROD_TRIGGERS) or "FULL HEIGHT" in upper:
        add("top_plate_to_stud", "CYCLONE_ROD")
        add("stud_to_bottom_plate", "CYCLONE_ROD")
        if any(t in upper for t in ("SLAB", "FOOTING", "FLOOR", "BOTTOM PLATE", "HOLD DOWN", "HOLD-DOWN")):
            add("bottom_plate_to_floor_or_slab", "CYCLONE_ROD_TO_SLAB")
    elif any(t in upper for t in ("CHEMICAL ANCHOR", "COACH SCREW", "MASONRY ANCHOR", "SLAB BOLT")):
        add("bottom_plate_to_floor_or_slab", "BOTTOM_PLATE_ANCHOR")

    # Deduplicate by role, keep first evidence.
    by_role: Dict[str, As1684TieDownChainLink] = {}
    for link in links:
        by_role.setdefault(link.link_role, link)
    return [by_role[role] for role in CHAIN_LINK_ORDER if role in by_role]


def parse_as1684_cyclone_rod_tie_down_chain(text: str) -> Optional[Dict[str, Any]]:
    clean = (text or "").strip()
    if not clean:
        return None
    upper = clean.upper()
    if not (any(t in upper for t in _ROD_TRIGGERS) or any(t in upper for t in _CONNECTOR_TRIGGERS)):
        return None

    diameter = _parse_rod_diameter_mm(upper)
    links = _infer_links_from_text(upper, diameter)
    if not links:
        # Explicit trigger with no resolvable link roles → incomplete candidate.
        links = [
            As1684TieDownChainLink(
                link_role="truss_or_rafter_to_top_plate",
                evidence_text=upper[:240],
                connector_or_member="UNSPECIFIED_TIE_DOWN",
            )
        ]

    present = {link.link_role for link in links}
    missing = tuple(role for role in CHAIN_LINK_ORDER if role not in present)
    continuous = len(missing) == 0

    mark = re.search(r"\b(?:TD|CR|HD)[-\s]?([A-Z0-9]{1,6})\b", upper)
    chain_id = mark.group(0).replace(" ", "") if mark else "TD_UNMARKED"

    return {
        "chain_id": chain_id,
        "links": tuple(links),
        "continuous": continuous,
        "missing_link_roles": missing,
        "rod_diameter_mm": diameter,
    }


class SourceAs1684CycloneRodTieDownChainShadowAuthority:
    """Build continuous uplift-path candidates in shadow mode."""

    def __init__(self, snap_tolerance: float = SNAP_TOLERANCE_PT) -> None:
        self.snap_tolerance = snap_tolerance

    def process_callouts(
        self, raw_callouts: Sequence[Tuple[str, Tuple[float, float]]]
    ) -> List[As1684CycloneRodTieDownChainCandidate]:
        rows = list(raw_callouts)
        if len(rows) > MAX_SAFETY_CAP_PRIMITIVES:
            rows = rows[:MAX_SAFETY_CAP_PRIMITIVES]
        results: List[As1684CycloneRodTieDownChainCandidate] = []
        seen = set()
        for text, raw_pos in rows:
            parsed = parse_as1684_cyclone_rod_tie_down_chain(text)
            if not parsed:
                continue
            snapped = snap_point(raw_pos[0], raw_pos[1], self.snap_tolerance)
            key = (parsed["chain_id"], parsed["continuous"], snapped, parsed["rod_diameter_mm"])
            if key in seen:
                continue
            seen.add(key)
            results.append(
                As1684CycloneRodTieDownChainCandidate(
                    raw_text=text,
                    chain_id=str(parsed["chain_id"]),
                    links=parsed["links"],
                    continuous=bool(parsed["continuous"]),
                    missing_link_roles=parsed["missing_link_roles"],
                    rod_diameter_mm=parsed["rod_diameter_mm"],
                    position=snapped,
                    metadata={
                        "link_count": len(parsed["links"]),
                        "incomplete_path": not parsed["continuous"],
                    },
                )
            )
        return results
