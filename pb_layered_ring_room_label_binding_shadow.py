"""Shadow only: name layered doorway rings from the page's own room text (default off, 12 December 2026).

``pb_layered_wall_doorway_room_ring_shadow`` closes a room's outline with wall ink and source-attested doorway
closures. On drawings whose floor tiles cut the plan into hundreds of cells (Maryborough A110), those rings are the
only outlines that stop at a door. This module pairs each CANDIDATE ring with the whole-line room names printed on
the same page, using the existing room-name vocabulary (``pb_source_room_label_authority._normalized_room_line``).

A ring is bound only when it holds exactly one room name and that name lies inside no other candidate ring. Every
other ring keeps a reason: no name, two or more names, or a name shared with another ring. Nothing here is a
measurement: no area is issued unless the caller passes a page scale it already owns, and even then every record is
``diagnostic_only`` with ``takeoff_eligible=False``. Nothing reads or changes customer rows.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from shapely.geometry import Point, Polygon

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "layered_ring_room_label_binding_shadow/1.0.0"
REASON_BOUND = "layered_ring_one_source_room_name"
REASON_NO_NAME = "layered_ring_no_source_room_name"
REASON_MANY_NAMES = "layered_ring_several_source_room_names"
REASON_NAME_SHARED = "source_room_name_inside_several_rings"
REASON_RING_NOT_CANDIDATE = "layered_ring_not_candidate"

# The flags under which the ring builder reads dark-painted walls, keeps door strokes out of walls, adds door jamb
# returns, closes wall-end strokes and complete apertures, and reads the page's own opening notes.
RING_FLAGS = dict(dark_painted_wall_source=True, door_jamb_returns=True, wall_end_stroke_closures=True,
                  aperture_complete_closures=True, read_source_opening_text=True)


@dataclass(frozen=True)
class SourceRoomName:
    text: str
    bbox: tuple[float, float, float, float]
    word_ids: tuple[str, ...]

    @property
    def centre(self) -> tuple[float, float]:
        return ((self.bbox[0] + self.bbox[2]) / 2.0, (self.bbox[1] + self.bbox[3]) / 2.0)


@dataclass(frozen=True)
class RingRoomBinding:
    record_id: str
    ring_record_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    room_names: tuple[str, ...]
    ring_area_pt2: float
    ring_bbox_pdf_pts: tuple[float, float, float, float]
    bounding_closure_ids: tuple[str, ...]
    review_area_m2: Optional[float] = None
    schema_version: str = SCHEMA_VERSION
    diagnostic_only: bool = True
    takeoff_eligible: bool = False
    commercial_projection_allowed: bool = False
    physical_room_identity_issued: bool = False

    def to_dict(self) -> dict:
        return {
            "record_id": self.record_id, "ring_record_id": self.ring_record_id, "status": self.status.value,
            "reason_code": self.reason_code, "room_names": list(self.room_names),
            "ring_area_pt2": self.ring_area_pt2, "ring_bbox_pdf_pts": list(self.ring_bbox_pdf_pts),
            "bounding_closure_ids": list(self.bounding_closure_ids), "review_area_m2": self.review_area_m2,
            "schema_version": self.schema_version, "diagnostic_only": True, "takeoff_eligible": False,
            "commercial_projection_allowed": False, "physical_room_identity_issued": False,
        }


def source_room_names(words: Sequence[Sequence[Any]]) -> tuple[SourceRoomName, ...]:
    """Whole native text lines that are room names, from PyMuPDF ``get_text('words')`` tuples."""
    from pb_source_room_label_authority import _normalized_room_line

    lines: dict[tuple[int, int], list] = {}
    for word in words:
        x0, y0, x1, y1, text, block, line, number = word[:8]
        lines.setdefault((int(block), int(line)), []).append((int(number), float(x0), float(y0), float(x1),
                                                              float(y1), str(text)))
    names = []
    for key in sorted(lines):
        row = sorted(lines[key])
        if len({w[0] for w in row}) != len(row):
            continue
        text = _normalized_room_line(" ".join(w[5] for w in row))
        if text is None:
            continue
        bbox = (min(w[1] for w in row), min(w[2] for w in row), max(w[3] for w in row), max(w[4] for w in row))
        names.append(SourceRoomName(text.upper(), bbox, tuple(f"w:{key[0]}:{key[1]}:{w[0]}" for w in row)))
    return tuple(sorted(names, key=lambda n: (n.bbox, n.text)))


def bind_ring_room_names(rings: Sequence[Any], names: Sequence[SourceRoomName], *, source_sha256: str,
                         page_index: int, mm_per_point: Optional[float] = None) -> tuple[RingRoomBinding, ...]:
    """One binding per ring. ``mm_per_point`` is a scale the caller already owns; without it no area is given."""
    if mm_per_point is not None and (type(mm_per_point) is not float or not mm_per_point > 0):
        raise ValueError("mm_per_point must be a positive float the caller owns, or None")
    polygons = []
    for ring in rings:
        polygon = Polygon(ring.polygon_pdf_pts, getattr(ring, "interior_hole_rings_pdf_pts", ()) or ())
        polygons.append(polygon if polygon.is_valid else None)
    candidate = [ring.status is EvidenceResolutionStatus.CANDIDATE and polygons[i] is not None
                 for i, ring in enumerate(rings)]
    holders = {}
    for n, name in enumerate(names):
        point = Point(*name.centre)
        holders[n] = tuple(i for i, polygon in enumerate(polygons) if candidate[i] and polygon.contains(point))
    out = []
    for i, ring in enumerate(rings):
        inside = tuple(n for n, held in holders.items() if i in held)
        texts = tuple(names[n].text for n in inside)
        if not candidate[i]:
            status, reason = EvidenceResolutionStatus.ABSTAINED, REASON_RING_NOT_CANDIDATE
        elif not inside:
            status, reason = EvidenceResolutionStatus.ABSTAINED, REASON_NO_NAME
        elif len(inside) > 1:
            status, reason = EvidenceResolutionStatus.CONFLICT, REASON_MANY_NAMES
        elif len(holders[inside[0]]) > 1:
            status, reason = EvidenceResolutionStatus.CONFLICT, REASON_NAME_SHARED
        else:
            status, reason = EvidenceResolutionStatus.CANDIDATE, REASON_BOUND
        area = round(float(ring.area_pt2), 3)
        review = (round(area * (mm_per_point / 1000.0) ** 2, 3)
                  if mm_per_point is not None and status is EvidenceResolutionStatus.CANDIDATE else None)
        record_id = stable_contract_id("layered_ring_room_label_binding", {
            "source_sha256": source_sha256, "page_index": page_index, "ring": ring.record_id,
            "names": [(names[n].text, list(names[n].word_ids)) for n in inside], "reason": reason})
        out.append(RingRoomBinding(record_id, ring.record_id, status, reason, texts, area,
                                   tuple(round(float(v), 3) for v in ring.bbox_pdf_pts),
                                   tuple(ring.bounding_closure_ids), review))
    return tuple(sorted(out, key=lambda b: (b.ring_bbox_pdf_pts, b.record_id)))


def bind_page(source_bytes: bytes, *, source_sha256: str, page_index: int,
              mm_per_point: Optional[float] = None) -> tuple[RingRoomBinding, ...]:
    """Build the page's layered rings and room names from the original bytes, then bind them."""
    if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        return ()
    import fitz
    from pb_layered_wall_doorway_room_ring_shadow import build_from_pdf_bytes

    result = build_from_pdf_bytes(source_bytes, source_sha256=source_sha256, page_index=page_index, **RING_FLAGS)
    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        words = document[page_index].get_text("words")
    return bind_ring_room_names(result.rings, source_room_names(words), source_sha256=source_sha256,
                                page_index=page_index, mm_per_point=mm_per_point)


__all__ = ["RING_FLAGS", "RingRoomBinding", "SourceRoomName", "bind_page", "bind_ring_room_names",
           "source_room_names"]
