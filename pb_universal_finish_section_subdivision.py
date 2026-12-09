"""Universal nonrectangular finish-section subdivision & open-plan label grouping (AG19 / AG16–AG18).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.

Core capabilities:
1. Nonrectangular section subdivision (`subdivide_authenticated_room_polygon`):
   - Accepts any authenticated simple parent polygon (rectangles, L-shapes, U-shapes,
     arbitrary simple polygons) plus zero or more authenticated interior exclusion holes
     (structural cores, shafts, cold rooms, voids).
   - Subdivides the parent net polygon ONLY along caller-supplied authenticated physical
     divider strokes (`SectionDividerStroke`), NEVER inventing dividing walls or closing
     artificial rings around room labels.
   - Deduces exact shared-boundary divider receipt ownership for each resulting sub-polygon,
     preserves interior exclusion holes, conserves exact net area
     (`sum(section.area_m2) == parent_net_area_m2`), and fails closed on open/dangling
     dividers, self-intersecting rings, or unowned areas.
2. Generic physical-room label grouping (`group_labelled_sections_by_finish`):
   - Multiple labelled sections inside one main physical room (with zero invented dividing
     walls) are aggregated once by `(finish_code, semantic_finish)` without duplicating
     repeated finish labels, while keeping all section labels in location/finish metadata.
   - Independently bounded distinct finish extents are emitted separately without overlap.

Non-negotiable invariants:
- Producer-sealed receipts (`_SUBDIVISION_SEAL`).
- Shadow / non-publishing boundary (`commercial_projection_allowed=False`,
  `takeoff_eligible=False`) until connected to an authorized commercial exporter.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence, Tuple

from shapely.geometry import LineString, MultiLineString, Point, Polygon
from shapely.ops import polygonize, unary_union

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_SUBDIVISION_SEAL = object()


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _valid_number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value))


def _clean_ring(
    ring: Sequence[Tuple[float, float]],
) -> Tuple[Tuple[float, float], ...] | None:
    if not isinstance(ring, (tuple, list)):
        return None
    seq = tuple(ring)
    if len(seq) >= 4 and seq[0] == seq[-1]:
        seq = seq[:-1]
    if len(seq) < 3:
        return None
    cleaned = []
    for pt in seq:
        if not isinstance(pt, (tuple, list)) or len(pt) != 2:
            return None
        if not _valid_number(pt[0]) or not _valid_number(pt[1]):
            return None
        cleaned.append((float(pt[0]), float(pt[1])))
    if len(set(cleaned)) < 3:
        return None
    return tuple(cleaned)


def _build_parent_polygon(
    outer_ring: Sequence[Tuple[float, float]],
    hole_rings: Sequence[Sequence[Tuple[float, float]]] = (),
) -> Polygon | None:
    outer = _clean_ring(outer_ring)
    if outer is None:
        return None
    outer_poly = Polygon(outer)
    if (
        not outer_poly.is_valid
        or not outer_poly.exterior.is_simple
        or not math.isfinite(outer_poly.area)
        or outer_poly.area <= 0
    ):
        return None
    holes: list[Tuple[Tuple[float, float], ...]] = []
    hole_polys: list[Polygon] = []
    for raw_hole in hole_rings:
        ch = _clean_ring(raw_hole)
        if ch is None:
            return None
        hp = Polygon(ch)
        if not hp.is_valid or not hp.exterior.is_simple or hp.area <= 0:
            return None
        if not outer_poly.contains(hp):
            return None
        if any(hp.intersects(other) for other in hole_polys):
            return None
        hole_polys.append(hp)
        holes.append(ch)
    poly = Polygon(outer, holes)
    if not poly.is_valid or not math.isfinite(poly.area) or poly.area <= 0:
        return None
    return poly


@dataclass(frozen=True)
class SectionDividerStroke:
    """One authenticated physical finish-transition divider stroke inside a room."""

    receipt_id: str
    points_pdf_pts: Tuple[Tuple[float, float], ...]
    divider_kind: str = "finish_transition_strip"


@dataclass(frozen=True)
class SubdividedFinishSection:
    section_id: str
    polygon_pdf_pts: Tuple[Tuple[float, float], ...]
    hole_rings_pdf_pts: Tuple[Tuple[Tuple[float, float], ...], ...]
    area_pdf_pt2: float
    area_share: float
    area_m2: float | None
    shared_divider_receipt_ids: Tuple[str, ...]

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "section_id": self.section_id,
            "polygon_pdf_pts": [list(p) for p in self.polygon_pdf_pts],
            "hole_rings_pdf_pts": [[list(p) for p in h] for h in self.hole_rings_pdf_pts],
            "area_pdf_pt2": self.area_pdf_pt2,
            "area_share": self.area_share,
            "area_m2": self.area_m2,
            "shared_divider_receipt_ids": list(self.shared_divider_receipt_ids),
        }


@dataclass(frozen=True)
class FinishSectionSubdivisionReceipt:
    receipt_id: str
    parent_room_id: str
    source_sha256: str
    revision_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    parent_net_area_pdf_pt2: float
    parent_net_area_m2: float | None
    excluded_hole_count: int
    excluded_hole_area_pdf_pt2: float
    sections: Tuple[SubdividedFinishSection, ...] = ()
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _SUBDIVISION_SEAL:
            raise TypeError("FinishSectionSubdivisionReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "parent_room_id": self.parent_room_id,
            "source_sha256": self.source_sha256,
            "revision_id": self.revision_id,
            "status": self.status.value,
            "reason_code": self.reason_code,
            "parent_net_area_pdf_pt2": self.parent_net_area_pdf_pt2,
            "parent_net_area_m2": self.parent_net_area_m2,
            "excluded_hole_count": self.excluded_hole_count,
            "excluded_hole_area_pdf_pt2": self.excluded_hole_area_pdf_pt2,
            "sections": [s.to_dict() for s in self.sections],
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


def _abstain_subdivision(
    *,
    parent_room_id: str,
    source_sha256: str,
    revision_id: str,
    reason_code: str,
    parent_net_area_pdf_pt2: float = 0.0,
    parent_net_area_m2: float | None = None,
    excluded_hole_count: int = 0,
    excluded_hole_area_pdf_pt2: float = 0.0,
) -> FinishSectionSubdivisionReceipt:
    rid = stable_contract_id(
        "universal_finish_section_subdivision",
        {
            "status": EvidenceResolutionStatus.ABSTAINED.value,
            "parent_room_id": parent_room_id,
            "source_sha256": source_sha256.lower(),
            "revision_id": revision_id,
            "reason_code": reason_code,
        },
        digest_chars=24,
    )
    return FinishSectionSubdivisionReceipt(
        receipt_id=rid,
        parent_room_id=parent_room_id,
        source_sha256=source_sha256.lower(),
        revision_id=revision_id,
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_code=reason_code,
        parent_net_area_pdf_pt2=round(parent_net_area_pdf_pt2, 6),
        parent_net_area_m2=parent_net_area_m2,
        excluded_hole_count=excluded_hole_count,
        excluded_hole_area_pdf_pt2=round(excluded_hole_area_pdf_pt2, 6),
        sections=(),
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_SUBDIVISION_SEAL,
    )


def subdivide_authenticated_room_polygon(
    *,
    parent_room_id: str,
    source_sha256: str,
    revision_id: str,
    parent_ring_pdf_pts: Sequence[Tuple[float, float]],
    interior_holes_pdf_pts: Sequence[Sequence[Tuple[float, float]]] = (),
    divider_strokes: Sequence[SectionDividerStroke] = (),
    parent_net_area_m2: float | None = None,
    endpoint_snap_pt: float = 1e-3,
) -> FinishSectionSubdivisionReceipt:
    """Subdivide any simple (including L/U-shaped, multi-hole) parent room polygon
    along ONLY authenticated physical divider strokes.

    - If ``divider_strokes`` is empty, returns the single whole net parent room
      without inventing any partition.
    - If ``divider_strokes`` is non-empty, every divider must clip cleanly inside
      the parent and contribute to a closed partition of the parent net area
      (dangling/incomplete dividers fail closed).
    - Interior exclusion holes are never measured and are preserved inside the
      sub-section(s) containing them.
    """
    if not _valid_token(parent_room_id) or not _valid_sha256(source_sha256) or not _valid_token(revision_id):
        return _abstain_subdivision(
            parent_room_id=str(parent_room_id or ""),
            source_sha256=str(source_sha256 or ""),
            revision_id=str(revision_id or ""),
            reason_code="invalid_parent_lineage",
        )
    if parent_net_area_m2 is not None and (
        not _valid_number(parent_net_area_m2) or float(parent_net_area_m2) <= 0.0
    ):
        return _abstain_subdivision(
            parent_room_id=parent_room_id,
            source_sha256=source_sha256,
            revision_id=revision_id,
            reason_code="invalid_parent_net_area_m2",
        )
    if not _valid_number(endpoint_snap_pt) or float(endpoint_snap_pt) < 0:
        return _abstain_subdivision(
            parent_room_id=parent_room_id,
            source_sha256=source_sha256,
            revision_id=revision_id,
            reason_code="invalid_endpoint_snap_tolerance",
        )

    parent = _build_parent_polygon(parent_ring_pdf_pts, interior_holes_pdf_pts)
    if parent is None:
        return _abstain_subdivision(
            parent_room_id=parent_room_id,
            source_sha256=source_sha256,
            revision_id=revision_id,
            reason_code="invalid_parent_or_hole_polygon",
        )

    outer_only = Polygon(parent.exterior.coords)
    hole_area = outer_only.area - parent.area
    hole_count = len(parent.interiors)
    parent_area_f = None if parent_net_area_m2 is None else float(parent_net_area_m2)

    # Validate divider strokes
    validated_dividers: list[tuple[str, LineString]] = []
    seen_div_ids: set[str] = set()
    for stroke in divider_strokes:
        if (
            not isinstance(stroke, SectionDividerStroke)
            or not _valid_token(stroke.receipt_id)
            or stroke.receipt_id in seen_div_ids
            or not isinstance(stroke.points_pdf_pts, (tuple, list))
            or len(stroke.points_pdf_pts) < 2
        ):
            return _abstain_subdivision(
                parent_room_id=parent_room_id,
                source_sha256=source_sha256,
                revision_id=revision_id,
                reason_code="invalid_or_duplicate_divider_stroke",
                parent_net_area_pdf_pt2=parent.area,
                parent_net_area_m2=parent_area_f,
                excluded_hole_count=hole_count,
                excluded_hole_area_pdf_pt2=hole_area,
            )
        pts = []
        for pt in stroke.points_pdf_pts:
            if not isinstance(pt, (tuple, list)) or len(pt) != 2 or not _valid_number(pt[0]) or not _valid_number(pt[1]):
                return _abstain_subdivision(
                    parent_room_id=parent_room_id,
                    source_sha256=source_sha256,
                    revision_id=revision_id,
                    reason_code="malformed_divider_coordinates",
                    parent_net_area_pdf_pt2=parent.area,
                    parent_net_area_m2=parent_area_f,
                    excluded_hole_count=hole_count,
                    excluded_hole_area_pdf_pt2=hole_area,
                )
            pts.append((float(pt[0]), float(pt[1])))
        line = LineString(pts)
        if not line.is_valid or not line.is_simple or line.length <= 1e-6:
            return _abstain_subdivision(
                parent_room_id=parent_room_id,
                source_sha256=source_sha256,
                revision_id=revision_id,
                reason_code="degenerate_or_self_intersecting_divider",
                parent_net_area_pdf_pt2=parent.area,
                parent_net_area_m2=parent_area_f,
                excluded_hole_count=hole_count,
                excluded_hole_area_pdf_pt2=hole_area,
            )
        seen_div_ids.add(stroke.receipt_id)
        validated_dividers.append((stroke.receipt_id, line))

    if not validated_dividers:
        # Whole authenticated net room — no invented partitions!
        ext_pts = tuple((round(x, 4), round(y, 4)) for x, y in list(parent.exterior.coords)[:-1])
        h_pts = tuple(
            tuple((round(x, 4), round(y, 4)) for x, y in list(interior.coords)[:-1])
            for interior in parent.interiors
        )
        sec_id = stable_contract_id(
            "subdivided_finish_section",
            {"parent": parent_room_id, "ring": [list(p) for p in ext_pts], "holes": len(h_pts)},
            digest_chars=24,
        )
        sec = SubdividedFinishSection(
            section_id=sec_id,
            polygon_pdf_pts=ext_pts,
            hole_rings_pdf_pts=h_pts,
            area_pdf_pt2=round(parent.area, 6),
            area_share=1.0,
            area_m2=None if parent_area_f is None else round(parent_area_f, 6),
            shared_divider_receipt_ids=(),
        )
        rid = stable_contract_id(
            "universal_finish_section_subdivision",
            {
                "status": EvidenceResolutionStatus.CANDIDATE.value,
                "parent_room_id": parent_room_id,
                "source_sha256": source_sha256.lower(),
                "revision_id": revision_id,
                "section_ids": (sec_id,),
            },
            digest_chars=24,
        )
        return FinishSectionSubdivisionReceipt(
            receipt_id=rid,
            parent_room_id=parent_room_id,
            source_sha256=source_sha256.lower(),
            revision_id=revision_id,
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="whole_parent_room_without_dividers",
            parent_net_area_pdf_pt2=round(parent.area, 6),
            parent_net_area_m2=parent_area_f,
            excluded_hole_count=hole_count,
            excluded_hole_area_pdf_pt2=round(hole_area, 6),
            sections=(sec,),
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            _seal=_SUBDIVISION_SEAL,
        )

    # Clip dividers to parent and polygonize parent boundary + clipped dividers
    clipped_lines: list[tuple[str, Any]] = []
    for div_id, line in validated_dividers:
        clipped = line.intersection(parent)
        if clipped.is_empty or clipped.length <= 1e-6:
            return _abstain_subdivision(
                parent_room_id=parent_room_id,
                source_sha256=source_sha256,
                revision_id=revision_id,
                reason_code="divider_outside_parent_room",
                parent_net_area_pdf_pt2=parent.area,
                parent_net_area_m2=parent_area_f,
                excluded_hole_count=hole_count,
                excluded_hole_area_pdf_pt2=hole_area,
            )
        clipped_lines.append((div_id, clipped))

    network = unary_union([parent.boundary, *(geom for _, geom in clipped_lines)])
    raw_faces = list(polygonize(network))
    # Retain only faces lying inside the parent net polygon (excluding holes!)
    net_faces: list[Polygon] = []
    for face in raw_faces:
        if not face.is_valid or face.area <= 1e-6 * parent.area:
            continue
        if parent.contains(face.representative_point()):
            net_faces.append(face)

    # Verify exact net area conservation & no unclosed/dangling dividers
    if not net_faces:
        return _abstain_subdivision(
            parent_room_id=parent_room_id,
            source_sha256=source_sha256,
            revision_id=revision_id,
            reason_code="divider_failed_to_partition_parent",
            parent_net_area_pdf_pt2=parent.area,
            parent_net_area_m2=parent_area_f,
            excluded_hole_count=hole_count,
            excluded_hole_area_pdf_pt2=hole_area,
        )

    face_union = unary_union(net_faces)
    if (
        abs(math.fsum(f.area for f in net_faces) - parent.area) > 1e-5 * parent.area
        or face_union.symmetric_difference(parent).area > 1e-5 * parent.area
    ):
        return _abstain_subdivision(
            parent_room_id=parent_room_id,
            source_sha256=source_sha256,
            revision_id=revision_id,
            reason_code="subdivision_area_conservation_failed",
            parent_net_area_pdf_pt2=parent.area,
            parent_net_area_m2=parent_area_f,
            excluded_hole_count=hole_count,
            excluded_hole_area_pdf_pt2=hole_area,
        )

    # Verify every supplied divider actually forms a shared boundary between >=2 faces
    # (rejects dangling/open strokes that failed to close a section!)
    for div_id, clipped in clipped_lines:
        touching_faces = [
            f for f in net_faces
            if f.boundary.intersection(clipped).length > 1e-4
        ]
        if len(touching_faces) < 2:
            return _abstain_subdivision(
                parent_room_id=parent_room_id,
                source_sha256=source_sha256,
                revision_id=revision_id,
                reason_code="dangling_or_unclosed_divider_stroke",
                parent_net_area_pdf_pt2=parent.area,
                parent_net_area_m2=parent_area_f,
                excluded_hole_count=hole_count,
                excluded_hole_area_pdf_pt2=hole_area,
            )

    # Build deterministic sorted SubdividedFinishSection entries
    sections: list[SubdividedFinishSection] = []
    # Sort deterministically by representative point (y, x)
    ordered_faces = sorted(
        net_faces,
        key=lambda f: (round(f.representative_point().y, 3), round(f.representative_point().x, 3)),
    )
    for face in ordered_faces:
        ext_pts = tuple((round(x, 4), round(y, 4)) for x, y in list(face.exterior.coords)[:-1])
        h_pts = tuple(
            tuple((round(x, 4), round(y, 4)) for x, y in list(interior.coords)[:-1])
            for interior in face.interiors
        )
        shared_ids = tuple(
            sorted(
                div_id
                for div_id, clipped in clipped_lines
                if face.boundary.intersection(clipped).length > 1e-4
            )
        )
        share = face.area / parent.area
        area_m2 = None if parent_area_f is None else round(parent_area_f * share, 6)
        sec_id = stable_contract_id(
            "subdivided_finish_section",
            {
                "parent": parent_room_id,
                "ring": [list(p) for p in ext_pts],
                "dividers": shared_ids,
            },
            digest_chars=24,
        )
        sections.append(
            SubdividedFinishSection(
                section_id=sec_id,
                polygon_pdf_pts=ext_pts,
                hole_rings_pdf_pts=h_pts,
                area_pdf_pt2=round(face.area, 6),
                area_share=round(share, 6),
                area_m2=area_m2,
                shared_divider_receipt_ids=shared_ids,
            )
        )

    rid = stable_contract_id(
        "universal_finish_section_subdivision",
        {
            "status": EvidenceResolutionStatus.CANDIDATE.value,
            "parent_room_id": parent_room_id,
            "source_sha256": source_sha256.lower(),
            "revision_id": revision_id,
            "section_ids": tuple(s.section_id for s in sections),
        },
        digest_chars=24,
    )
    return FinishSectionSubdivisionReceipt(
        receipt_id=rid,
        parent_room_id=parent_room_id,
        source_sha256=source_sha256.lower(),
        revision_id=revision_id,
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_code="authenticated_nonrectangular_subdivision_resolved",
        parent_net_area_pdf_pt2=round(parent.area, 6),
        parent_net_area_m2=parent_area_f,
        excluded_hole_count=hole_count,
        excluded_hole_area_pdf_pt2=round(hole_area, 6),
        sections=tuple(sections),
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_SUBDIVISION_SEAL,
    )


@dataclass(frozen=True)
class RoomSectionFinishLabel:
    """One labelled location/finish mark inside an authenticated room or sub-section."""

    label_id: str
    section_label: str
    point_pdf_pt: Tuple[float, float]
    finish_code: str
    semantic_finish: str


@dataclass(frozen=True)
class GroupedRoomFinishExtent:
    finish_code: str
    semantic_finish: str
    section_ids: Tuple[str, ...]
    section_labels: Tuple[str, ...]
    label_ids: Tuple[str, ...]
    area_share: float
    area_m2: float | None

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "finish_code": self.finish_code,
            "semantic_finish": self.semantic_finish,
            "section_ids": list(self.section_ids),
            "section_labels": list(self.section_labels),
            "label_ids": list(self.label_ids),
            "area_share": self.area_share,
            "area_m2": self.area_m2,
        }


@dataclass(frozen=True)
class GroupedRoomFinishResolution:
    status: EvidenceResolutionStatus
    reason_code: str
    parent_room_id: str
    groups: Tuple[GroupedRoomFinishExtent, ...] = ()
    unlabelled_section_ids: Tuple[str, ...] = ()
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _SUBDIVISION_SEAL:
            raise TypeError("GroupedRoomFinishResolution is producer-owned")


def group_labelled_sections_by_finish(
    subdivision: FinishSectionSubdivisionReceipt,
    *,
    labels: Sequence[RoomSectionFinishLabel],
) -> GroupedRoomFinishResolution:
    """Bind section labels onto subdivided sections and aggregate same-finish areas once.

    - Multiple labels sharing the same finish inside one undivided room/section
      do NOT duplicate area; all labels are preserved as location metadata.
    - Two conflicting finish codes inside the same undivided section fail closed
      (`ABSTAINED: competing_finish_codes_in_undivided_section`).
    - Distinct finishes in separately bounded sections are emitted once per
      distinct `(finish_code, semantic_finish)` without overlap.
    """
    if not isinstance(subdivision, FinishSectionSubdivisionReceipt) or subdivision.status != EvidenceResolutionStatus.CANDIDATE:
        return GroupedRoomFinishResolution(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="subdivision_not_resolved",
            parent_room_id=getattr(subdivision, "parent_room_id", ""),
            _seal=_SUBDIVISION_SEAL,
        )

    section_polys: list[tuple[SubdividedFinishSection, Polygon]] = []
    for sec in subdivision.sections:
        poly = Polygon(sec.polygon_pdf_pts, sec.hole_rings_pdf_pts)
        section_polys.append((sec, poly))

    per_section_labels: dict[str, list[RoomSectionFinishLabel]] = {
        sec.section_id: [] for sec in subdivision.sections
    }
    seen_label_ids: set[str] = set()
    for lbl in labels:
        if (
            not isinstance(lbl, RoomSectionFinishLabel)
            or not _valid_token(lbl.label_id)
            or lbl.label_id in seen_label_ids
            or not _valid_token(lbl.section_label)
            or not _valid_token(lbl.finish_code)
            or not _valid_token(lbl.semantic_finish)
            or not isinstance(lbl.point_pdf_pt, (tuple, list))
            or len(lbl.point_pdf_pt) != 2
            or not _valid_number(lbl.point_pdf_pt[0])
            or not _valid_number(lbl.point_pdf_pt[1])
        ):
            return GroupedRoomFinishResolution(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_code="invalid_or_duplicate_section_label",
                parent_room_id=subdivision.parent_room_id,
                _seal=_SUBDIVISION_SEAL,
            )
        seen_label_ids.add(lbl.label_id)
        pt = Point(float(lbl.point_pdf_pt[0]), float(lbl.point_pdf_pt[1]))
        matched = [sec.section_id for sec, poly in section_polys if poly.contains(pt)]
        if len(matched) == 1:
            per_section_labels[matched[0]].append(lbl)

    grouped: dict[tuple[str, str], list[tuple[SubdividedFinishSection, list[RoomSectionFinishLabel]]]] = {}
    unlabelled: list[str] = []
    for sec in subdivision.sections:
        sec_lbls = per_section_labels[sec.section_id]
        if not sec_lbls:
            unlabelled.append(sec.section_id)
            continue
        distinct = {
            (l.finish_code.upper(), " ".join(l.semantic_finish.split()))
            for l in sec_lbls
        }
        if len(distinct) != 1:
            return GroupedRoomFinishResolution(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_code="competing_finish_codes_in_undivided_section",
                parent_room_id=subdivision.parent_room_id,
                _seal=_SUBDIVISION_SEAL,
            )
        key = next(iter(distinct))
        grouped.setdefault(key, []).append((sec, sec_lbls))

    if not grouped:
        return GroupedRoomFinishResolution(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="no_labels_inside_authenticated_sections",
            parent_room_id=subdivision.parent_room_id,
            unlabelled_section_ids=tuple(sorted(unlabelled)),
            _seal=_SUBDIVISION_SEAL,
        )

    out: list[GroupedRoomFinishExtent] = []
    for (code, semantic), items in sorted(grouped.items()):
        sec_ids = tuple(sorted(sec.section_id for sec, _ in items))
        sec_labels = tuple(sorted({l.section_label for _, lbls in items for l in lbls}))
        lbl_ids = tuple(sorted(l.label_id for _, lbls in items for l in lbls))
        share = round(math.fsum(sec.area_share for sec, _ in items), 6)
        area_m2 = (
            None
            if any(sec.area_m2 is None for sec, _ in items)
            else round(math.fsum(float(sec.area_m2) for sec, _ in items), 6)
        )
        out.append(
            GroupedRoomFinishExtent(
                finish_code=code,
                semantic_finish=semantic,
                section_ids=sec_ids,
                section_labels=sec_labels,
                label_ids=lbl_ids,
                area_share=share,
                area_m2=area_m2,
            )
        )

    return GroupedRoomFinishResolution(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_code=(
            "grouped_room_finish_complete"
            if not unlabelled
            else "grouped_room_finish_partial_with_unlabelled_sections"
        ),
        parent_room_id=subdivision.parent_room_id,
        groups=tuple(out),
        unlabelled_section_ids=tuple(sorted(unlabelled)),
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_SUBDIVISION_SEAL,
    )
