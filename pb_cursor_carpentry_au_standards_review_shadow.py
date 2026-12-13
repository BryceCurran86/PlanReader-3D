"""Aggregate Australian carpentry standards evidence into a review packet.

Shadow-only. Combines AS 4055 wind class, AS 1684 bracing units, continuous
tie-down / cyclone-rod chains, AS 4440 SpeedBrace, and existing truss
tie-down / pitch shadows. Never takeoff-eligible; never commercial.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from pb_source_as4055_wind_class_shadow import (
    As4055WindClassCandidate,
    SourceAs4055WindClassShadowAuthority,
)
from pb_source_as1684_wall_bracing_unit_shadow import (
    As1684WallBracingUnitCandidate,
    SourceAs1684WallBracingUnitShadowAuthority,
)
from pb_source_as1684_cyclone_rod_tie_down_chain_shadow import (
    As1684CycloneRodTieDownChainCandidate,
    SourceAs1684CycloneRodTieDownChainShadowAuthority,
)
from pb_source_as4440_speedbrace_shadow import (
    As4440SpeedBraceCandidate,
    SourceAs4440SpeedBraceShadowAuthority,
)
from pb_source_truss_tie_down_shadow import (
    SourceTrussTieDownShadowAuthority,
    TrussTieDownCallout,
)


@dataclass
class CarpentryAuStandardsReviewPacket:
    wind_classes: List[As4055WindClassCandidate] = field(default_factory=list)
    bracing_units: List[As1684WallBracingUnitCandidate] = field(default_factory=list)
    tie_down_chains: List[As1684CycloneRodTieDownChainCandidate] = field(default_factory=list)
    speedbrace: List[As4440SpeedBraceCandidate] = field(default_factory=list)
    truss_connectors: List[TrussTieDownCallout] = field(default_factory=list)
    status: str = "CANDIDATE"
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    job_wind_class: Optional[str] = None
    holds: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        def _rows(items: Sequence[Any]) -> List[Dict[str, Any]]:
            out: List[Dict[str, Any]] = []
            for item in items:
                if hasattr(item, "__dataclass_fields__"):
                    out.append(asdict(item))
                else:
                    out.append(dict(item))  # type: ignore[arg-type]
            return out

        return {
            "status": self.status,
            "commercial_projection_allowed": False,
            "takeoff_eligible": False,
            "job_wind_class": self.job_wind_class,
            "holds": list(self.holds),
            "wind_classes": _rows(self.wind_classes),
            "bracing_units": _rows(self.bracing_units),
            "tie_down_chains": _rows(self.tie_down_chains),
            "speedbrace": _rows(self.speedbrace),
            "truss_connectors": _rows(self.truss_connectors),
            "metadata": dict(self.metadata),
        }


def _resolve_job_wind_class(
    wind_rows: Sequence[As4055WindClassCandidate],
) -> Tuple[Optional[str], List[str]]:
    holds: List[str] = []
    owned = [
        row.wind_class
        for row in wind_rows
        if row.wind_class and row.wind_class != "UNKNOWN"
    ]
    unique = sorted(set(owned))
    if not unique:
        holds.append("as4055_wind_class_required")
        return None, holds
    if len(unique) > 1:
        holds.append("as4055_wind_class_conflict")
        return None, holds
    return unique[0], holds


def build_carpentry_au_standards_review_packet(
    callouts: Sequence[Tuple[str, Tuple[float, float]]],
    *,
    snap_tolerance: float = 2.5,
) -> CarpentryAuStandardsReviewPacket:
    """Build a source-backed carpentry AU standards review packet from callouts."""
    wind_auth = SourceAs4055WindClassShadowAuthority(snap_tolerance=snap_tolerance)
    brace_auth = SourceAs1684WallBracingUnitShadowAuthority(snap_tolerance=snap_tolerance)
    chain_auth = SourceAs1684CycloneRodTieDownChainShadowAuthority(
        snap_tolerance=snap_tolerance
    )
    speed_auth = SourceAs4440SpeedBraceShadowAuthority(snap_tolerance=snap_tolerance)
    td_auth = SourceTrussTieDownShadowAuthority(snap_tolerance=snap_tolerance)

    wind_rows = wind_auth.process_callouts(callouts)
    bracing_rows = brace_auth.process_callouts(callouts)
    chain_rows = chain_auth.process_callouts(callouts)
    speed_rows = speed_auth.process_callouts(callouts)
    connector_rows = td_auth.process_callouts(list(callouts))

    job_wind, holds = _resolve_job_wind_class(wind_rows)
    if not bracing_rows:
        holds.append("as1684_wall_bracing_units_required")
    if chain_rows and any(not row.continuous for row in chain_rows):
        holds.append("as1684_tie_down_chain_incomplete")
    if not speed_rows and any(
        "TRUSS" in (text or "").upper() for text, _ in callouts
    ):
        holds.append("as4440_speedbrace_note_missing_for_truss_roof")

    return CarpentryAuStandardsReviewPacket(
        wind_classes=wind_rows,
        bracing_units=bracing_rows,
        tie_down_chains=chain_rows,
        speedbrace=speed_rows,
        truss_connectors=connector_rows,
        job_wind_class=job_wind,
        holds=holds,
        metadata={
            "callout_count": len(callouts),
            "standards": ("AS_4055", "AS_1684", "AS_4440"),
            "review_only": True,
        },
    )


def carpentry_boq_holds_from_review(
    packet: CarpentryAuStandardsReviewPacket | Mapping[str, Any],
) -> List[str]:
    """Return BOQ hold codes; never invent quantities from missing standards evidence."""
    if isinstance(packet, CarpentryAuStandardsReviewPacket):
        return list(packet.holds)
    holds = packet.get("holds")
    if isinstance(holds, list):
        return [str(h) for h in holds]
    return []
