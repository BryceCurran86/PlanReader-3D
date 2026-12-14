"""Source-owned same-view room-area authority.

This authority is intentionally separate from CrossViewRoomAreaProducer. It
uses only an already-authenticated canonical room label on the room's own source
page plus one uniquely witnessed horizontal/vertical figured-dimension pair on
that same page.

No scale is required. Authenticated figured dimensions are an independent
measurement authority. Ambiguous labels or dimension pairs remain fail-closed.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from types import MappingProxyType
from pb_source_room_area_receipt_index import unique_source_room_area_evidence_by
from pb_repeated_room_label_source_shadow import uniquely_owned_repeated_label_lines
from typing import Mapping, Optional, Sequence

from pb_cross_view_room_area_authority import (
    _dimension_is_immediate_label_annotation,
    _figured_pair_scale_consistent,
    _line_inside_dimension_pair,
    _norm_label,
    _trusted_lines_for_page,
    _trusted_native_dimensions_for_page,
    _witness_systems_intersect,
)
from pb_dimension_graph_constraint_engine import DimensionOrientation
from pb_drawing_evidence_binding import DrawingViewType
from pb_live_canonical_room_composition import (
    LiveCanonicalRoomComposition,
    LiveCanonicalRoomObject,
)
from pb_migration_contracts import (
    EvidenceAtom,
    EvidenceResolutionStatus,
    stable_contract_id,
)
from pb_source_room_face_authority import SourceRoomFaceSelector, _polygon_area
from pb_source_visibility_authority import SourceVisibilityProducer


SAME_VIEW_ROOM_AREA_SCHEMA_VERSION = "1.0.0"
SAME_VIEW_ROOM_AREA_RESOLVED = "same_view_room_area_resolved"
SAME_VIEW_ROOM_AREA_PARTIAL = "same_view_room_area_partial"
SAME_VIEW_ROOM_AREA_UNAVAILABLE = "same_view_room_area_unavailable"
SAME_VIEW_ROOM_AREA_CONFLICT = "same_view_room_area_conflict"
SAME_VIEW_ROOM_AREA_LINEAGE_CONFLICT = "same_view_room_area_lineage_conflict"
SAME_VIEW_ROOM_AREA_EVIDENCE_RESOLVED = "authenticated_same_view_room_area"
# A figured pair is accepted for a layered-ring face only when its witness box equals the ring's
# bounding box. 0.5 pt is representation noise between a witness line and a drawn face, far
# below the 2.5 pt production snap, and a hard bound.
_LAYERED_RING_BOX_TOLERANCE_PT = 0.5


def _face_polygon_area_m2_from_figured_pair(
    polygon_pdf_pts: Sequence[Sequence[float]],
    horizontal: object,
    vertical: object,
) -> float | None:
    """Area of the drawn face from unique figured width and depth, not the bounding-box product.

    Each axis keeps its own authenticated millimetres. This is not title-block scaling and not
    a one-axis product. A pair that is not scale-consistent never reaches here.
    """
    points = tuple((float(point[0]), float(point[1])) for point in polygon_pdf_pts)
    if len(points) < 3:
        return None
    width_pt = abs(
        float(horizontal.endpoints_pt[0][0]) - float(horizontal.endpoints_pt[1][0])  # type: ignore[attr-defined]
    )
    height_pt = abs(
        float(vertical.endpoints_pt[0][1]) - float(vertical.endpoints_pt[1][1])  # type: ignore[attr-defined]
    )
    width_mm = float(horizontal.value_mm)  # type: ignore[attr-defined]
    height_mm = float(vertical.value_mm)  # type: ignore[attr-defined]
    return _figured_face_area_kernel(points, width_pt, height_pt, width_mm, height_mm)


from pb_owner_native_page_checkpoint import checkpoint_geometry


@checkpoint_geometry("figured-area")
def _figured_face_area_kernel(points, width_pt, height_pt, width_mm, height_mm):
    area_pt2 = _polygon_area(points)
    if (
        not math.isfinite(area_pt2)
        or area_pt2 <= 0.0
        or width_pt <= 0.0
        or height_pt <= 0.0
        or not math.isfinite(width_mm)
        or not math.isfinite(height_mm)
        or width_mm <= 0.0
        or height_mm <= 0.0
    ):
        return None
    area_m2 = area_pt2 * (width_mm / width_pt) * (height_mm / height_pt) / 1_000_000.0
    if not math.isfinite(area_m2) or area_m2 <= 0.0:
        return None
    return round(area_m2, 6)


def _figured_pair_span_identity(horizontal: object, vertical: object) -> tuple:
    """One physical (width, depth) pair: span plus millimetres, not observation id.

    Two parallel prints of the same ticks are one pair. Distinct millimetre values
    on the same ticks remain competing.
    """
    hx = tuple(sorted((
        float(horizontal.endpoints_pt[0][0]),  # type: ignore[attr-defined]
        float(horizontal.endpoints_pt[1][0]),  # type: ignore[attr-defined]
    )))
    vy = tuple(sorted((
        float(vertical.endpoints_pt[0][1]),  # type: ignore[attr-defined]
        float(vertical.endpoints_pt[1][1]),  # type: ignore[attr-defined]
    )))
    return (hx, vy, float(horizontal.value_mm), float(vertical.value_mm))  # type: ignore[attr-defined]

def _reference_bound_rectangle_pairs(room, dimensions, stage, line, *, companion_page_index=None):
    """Independently trusted printed figures must hash the exact physical face.

    The canonical stage is a corroborating witness, not a source of new metric
    values. No extrapolated or small figure is promoted here. Companion figures must
    be independently re-read from their registered original page.
    """
    if not isinstance(stage, Mapping) or stage.get("status") != "CANDIDATE":
        return {}
    if stage.get("scale", {}).get("status") != "CONSENSUS":
        return {}
    points = tuple(tuple(map(float, p)) for p in room.polygon_pdf_pts)
    if len(points) < 4 or not all(math.isfinite(v) for p in points for v in p):
        return {}
    xs, ys = zip(*points)
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    box_area = (x1-x0)*(y1-y0)
    if box_area <= 0 or abs(_polygon_area(points)-box_area) > 0.01:
        return {}
    # A rectangle may have collinear vertices, but no diagonal or interior edge.
    for a, b in zip(points, points[1:] + points[:1]):
        if not ((a[0] == b[0] and a[0] in (x0, x1)) or
                (a[1] == b[1] and a[1] in (y0, y1))):
            return {}
    cx=(line.bbox[0]+line.bbox[2])/2
    cy=(line.bbox[1]+line.bbox[3])/2
    if not (x0 < cx < x1 and y0 < cy < y1):
        return {}
    tol = _LAYERED_RING_BOX_TOLERANCE_PT
    figures = stage.get("figures", ())
    refs = stage.get("reference_lines", ())
    def accepted(d, axis, lo, hi):
        if d.value_mm <= 400 or len(d.endpoints_pt) != 2:
            return False
        ends = sorted(tuple(p) for p in d.endpoints_pt)
        span = sorted(p[axis] for p in ends)
        if abs(span[0]-lo) > tol or abs(span[1]-hi) > tol:
            return False
        for f in figures:
            if (f.get("small_figure") or f.get("recovered_from_rail_gap") or
                    f.get("companion_page_index") != companion_page_index or f.get("value_mm") != d.value_mm):
                continue
            fe = sorted(tuple(p) for p in f.get("endpoints", ()))
            if len(fe) != 2 or any(math.dist(a,b)>tol for a,b in zip(ends,fe)):
                continue
            oid = f.get("observation_id")
            if not oid:
                continue
            bound = [r for r in refs if r.get("status") == "FACE_BOUND"
                     and oid in r.get("observation_ids", ())
                     and (companion_page_index is None or companion_page_index in r.get("companion_page_indices", ()))
                     and (r.get("bound_strip_keys") or r.get("outer_bound"))
                     and len(r.get("point", ())) == 2 and len(r.get("direction", ())) == 2
                     and abs(r["direction"][axis]) <= 0.01]
            if all(any(abs(r["point"][axis]-edge)<=tol for r in bound) for edge in (lo,hi)):
                return True
        return False
    hs = [d for d in dimensions if d.orientation == DimensionOrientation.HORIZONTAL.value and accepted(d,0,x0,x1)]
    vs = [d for d in dimensions if d.orientation == DimensionOrientation.VERTICAL.value and accepted(d,1,y0,y1)]
    return {_figured_pair_span_identity(h,v):(line,h,v) for h in hs for v in vs
            if _line_inside_dimension_pair(line,h,v)
            and _figured_pair_scale_consistent(page_id=str(room.page_id),horizontal=h,vertical=v)}


def _registered_companion_pairs(source, revision_id, room, stage, line, cache):
    """Read trusted companion dimensions and reprove the registration on source bytes.

    Keep each pair on a single original page. A projected tick or an ambiguous
    registration cannot mint a measurement. Cache per-page extraction, not
    room ownership decisions.
    """
    from pb_dimension_referenced_room_stage import (
        SCOPE_COMPANION, dimension_page_scope, page_role_decision,
        companion_plan_evidence, page_linework, linework_corroboration, _rotate,
    )
    import fitz
    published = source.published_snapshot_for_revision(revision_id)
    if published is None:
        return []
    store = source._producer._store
    payload = store.source_bytes_by_revision.get(revision_id)
    if not isinstance(payload,bytes) or not store.source_bytes_match_revision(revision_id,payload,room.source_sha256):
        return []
    target = int(room.page_id)-1
    decoded = set(published.coverage.decoded_pages)
    results=[]
    for reg in stage.get("companion_registrations", ()):
        index = reg.get("companion_page_index")
        if (reg.get("status") != "REGISTERED" or type(index) is not int
                or index == target or index+1 not in decoded
                or not reg.get("linework",{}).get("corroborated")):
            continue
        key=(target,index)
        if key not in cache:
            cache[key]=()
            try:
                k=reg["quarter_turns"]; ratio=float(reg["scale_ratio"]); tx,ty=map(float,reg["translation_pt"])
                if type(k) is not int or k not in range(4) or ratio<=0 or not all(map(math.isfinite,(ratio,tx,ty))):
                    continue
                with fitz.open(stream=payload,filetype="pdf") as pdf:
                    decision=page_role_decision(pdf[index],index)
                    if dimension_page_scope(decision)!=SCOPE_COMPANION:
                        continue
                    companion=companion_plan_evidence(pdf[index],index,decision)
                    if companion is None:
                        continue
                    structural=page_linework(pdf[target])
                    check=linework_corroboration(companion,structural,k,ratio,tx,ty)
                    if not check["corroborated"]:
                        continue
                    # Independently reject a competing quarter-turn/offset witness
                    # already reported by the canonical registration stage.
                    if check["coinciding_lines"] < 2*reg.get("linework",{}).get("other_rotation_max",0):
                        continue
                dims=_trusted_native_dimensions_for_page(source,revision_id=revision_id,
                      page_id=str(index+1),candidate_lines=(),view_type=DrawingViewType.FLOOR_PLAN.value)
                def xf(p):
                    x,y=_rotate((float(p[0])*ratio,float(p[1])*ratio),k)
                    return (x+tx,y+ty)
                transformed=[]
                for d in dims:
                    ends=tuple(xf(p) for p in d.endpoints_pt)
                    a,b=ends
                    orient=(DimensionOrientation.HORIZONTAL.value if abs(a[1]-b[1])<=0.5 else
                            DimensionOrientation.VERTICAL.value if abs(a[0]-b[0])<=0.5 else None)
                    if orient is not None:
                        transformed.append(replace(d,endpoints_pt=ends,orientation=orient))
                cache[key]=tuple(transformed)
            except (ValueError,TypeError,KeyError,IndexError,AttributeError,RuntimeError):
                continue
        pairs=_reference_bound_rectangle_pairs(room,cache[key],stage,line,companion_page_index=index)
        if pairs:
            results.extend((str(index+1),pair,reg) for pair in pairs.values())
    return results


_PRODUCER_SEAL = object()
_RECORD_SEAL = object()


@dataclass(frozen=True)
class SameViewRoomAreaRecord:
    physical_room_id: str
    source_room_face_record_id: str
    room_label: str
    source_dimension_page_id: str
    source_label_observation_ids: tuple[str, ...]
    source_label_receipt_ids: tuple[str, ...]
    horizontal_dimension_id: str
    vertical_dimension_id: str
    area_evidence: EvidenceAtom
    schema_version: str = SAME_VIEW_ROOM_AREA_SCHEMA_VERSION
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _RECORD_SEAL:
            raise TypeError("SameViewRoomAreaRecord is producer-owned")


@dataclass(frozen=True)
class SameViewRoomAreaResult:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    records: tuple[SameViewRoomAreaRecord, ...]
    unresolved_physical_room_ids: tuple[str, ...]
    schema_version: str = SAME_VIEW_ROOM_AREA_SCHEMA_VERSION
    unresolved_first_failure_codes: tuple[tuple[str, str], ...] = ()

    @property
    def unresolved_first_failure_by_physical_room_id(self) -> Mapping[str, str]:
        return MappingProxyType(dict(self.unresolved_first_failure_codes))

    @property
    def evidence_by_source_room_face_record_id(self) -> Mapping[str, EvidenceAtom]:
        return unique_source_room_area_evidence_by(
            self.records, key="source_room_face_record_id",
            record_type=SameViewRoomAreaRecord,
        )


class SameViewRoomAreaProducer:
    def __init__(
        self,
        *,
        source: SourceVisibilityProducer,
        rooms: LiveCanonicalRoomComposition,
        _seal: object = None,
    ) -> None:
        if _seal is not _PRODUCER_SEAL:
            raise TypeError("SameViewRoomAreaProducer must be obtained from a classmethod")
        if type(source) is not SourceVisibilityProducer:
            raise TypeError("source must be exact SourceVisibilityProducer")
        if type(rooms) is not LiveCanonicalRoomComposition:
            raise TypeError("rooms must be exact LiveCanonicalRoomComposition")
        self._source = source
        self._rooms = rooms

    @classmethod
    def from_source(
        cls,
        *,
        source: SourceVisibilityProducer,
        rooms: LiveCanonicalRoomComposition,
    ) -> "SameViewRoomAreaProducer":
        return cls(source=source, rooms=rooms, _seal=_PRODUCER_SEAL)

    def _layered_ring_bounding_box(self, room: LiveCanonicalRoomObject):
        """(bounding box, face_is_its_rectangle, is_partition_part) of a doorway-closed ring face, else None."""
        binding = self._rooms.room_face_authority_binding_for(room)
        if binding is None:
            return None
        from pb_layered_wall_doorway_room_face_scope_shadow import (
            LAYERED_RING_SCOPE_REASON,
            RING_NOT_A_RECTANGLE_PREFIX,
            RING_PARTITION_PART_PREFIX,
            ring_face_bounding_box,
        )

        scope = binding.authority.resolve_scope(SourceRoomFaceSelector(
            document_id=room.document_id, revision_id=room.revision_id,
            source_sha256=room.source_sha256, snapshot_id=room.snapshot_id,
            page_id=room.page_id, decision_scope_id=room.decision_scope_id,
        ))
        if LAYERED_RING_SCOPE_REASON not in scope.reason_codes:
            return None
        record = next(
            (r for r in scope.records if r.record_id == room.source_room_face_record_id), None,
        )
        if record is None:
            return None
        return (
            ring_face_bounding_box(record),
            f"{RING_NOT_A_RECTANGLE_PREFIX}{record.record_id}" not in scope.reason_codes,
            f"{RING_PARTITION_PART_PREFIX}{record.record_id}" in scope.reason_codes,
        )

    def _finished_face_required(self, room: LiveCanonicalRoomObject) -> bool:
        """True when the authenticated room-face scope marks this face as lacking an established finished face.

        Read from the producer-owned binding for every call, never from an optional argument: a consumer that
        omits layered_ring_box_selection_shadow must not be able to publish a gated frame-face width x depth.
        """
        binding = self._rooms.room_face_authority_binding_for(room)
        if binding is None:
            return False
        from pb_layered_wall_doorway_room_face_scope_shadow import RING_FINISHED_FACE_REQUIRED_PREFIX

        scope = binding.authority.resolve_scope(SourceRoomFaceSelector(
            document_id=room.document_id, revision_id=room.revision_id,
            source_sha256=room.source_sha256, snapshot_id=room.snapshot_id,
            page_id=room.page_id, decision_scope_id=room.decision_scope_id,
        ))
        return f"{RING_FINISHED_FACE_REQUIRED_PREFIX}{room.source_room_face_record_id}" in scope.reason_codes

    def publish(
        self, *, repeated_label_source_ownership_shadow: bool = False,
        layered_ring_box_selection_shadow: bool = False,
        finished_face_polygons_by_source_record_id: Optional[Mapping[str, Sequence[Sequence[float]]]] = None,
        canonical_source_traces: Sequence = (),
    ) -> SameViewRoomAreaResult:
        if type(repeated_label_source_ownership_shadow) is not bool:
            raise TypeError('repeated_label_source_ownership_shadow must be bool')
        if type(layered_ring_box_selection_shadow) is not bool:
            raise TypeError('layered_ring_box_selection_shadow must be bool')
        if finished_face_polygons_by_source_record_id is not None and not isinstance(
            finished_face_polygons_by_source_record_id, Mapping
        ):
            raise TypeError("finished_face_polygons_by_source_record_id must be a mapping")
        rooms = tuple(self._rooms.rooms)
        if not rooms:
            return SameViewRoomAreaResult(
                EvidenceResolutionStatus.ABSTAINED,
                (SAME_VIEW_ROOM_AREA_UNAVAILABLE,),
                (),
                (),
            )

        revision_ids = {str(room.revision_id) for room in rooms}
        document_ids = {str(room.document_id) for room in rooms}
        source_hashes = {str(room.source_sha256).lower() for room in rooms}
        source_snapshots = {str(room.snapshot_id) for room in rooms}
        if (
            len(revision_ids) != 1
            or len(document_ids) != 1
            or len(source_hashes) != 1
            or len(source_snapshots) != 1
        ):
            unresolved_ids = tuple(sorted(str(room.physical_room_id) for room in rooms))
            return SameViewRoomAreaResult(
                EvidenceResolutionStatus.CONFLICT,
                (SAME_VIEW_ROOM_AREA_LINEAGE_CONFLICT,),
                (),
                unresolved_ids,
                unresolved_first_failure_codes=tuple(
                    (room_id, "same_view_source_lineage_conflict")
                    for room_id in unresolved_ids
                ),
            )

        revision_id = next(iter(revision_ids))
        published = self._source.published_snapshot_for_revision(revision_id)
        if (
            published is None
            or published.revision.document_id != next(iter(document_ids))
            or published.revision.source_sha256.lower() != next(iter(source_hashes))
            or published.snapshot.snapshot_id != next(iter(source_snapshots))
        ):
            unresolved_ids = tuple(sorted(str(room.physical_room_id) for room in rooms))
            return SameViewRoomAreaResult(
                EvidenceResolutionStatus.CONFLICT,
                (SAME_VIEW_ROOM_AREA_LINEAGE_CONFLICT,),
                (),
                unresolved_ids,
                unresolved_first_failure_codes=tuple(
                    (room_id, "same_view_source_lineage_conflict")
                    for room_id in unresolved_ids
                ),
            )

        eligible: list[LiveCanonicalRoomObject] = [
            room
            for room in rooms
            if room.geometry_complete
            and str(room.physical_room_id or "").strip()
            and str(room.source_room_face_record_id or "").strip()
            and _norm_label(room.room_label)
            and str(room.room_label_binding_record_id or "").strip()
            and bool(room.room_label_evidence_ids)
        ]
        labels: dict[tuple[str, str], list[LiveCanonicalRoomObject]] = {}
        for room in eligible:
            labels.setdefault(
                (str(room.page_id), _norm_label(room.room_label)),
                [],
            ).append(room)

        duplicate_room_ids = {
            str(room.physical_room_id)
            for group in labels.values()
            if len(group) != 1 and not repeated_label_source_ownership_shadow
            for room in group
        }
        # Two canonical rows asserting one physical room, even under different
        # labels, cannot independently claim two figured areas. Validate the
        # complete room universe, including candidates failing eligibility.
        physical_counts: dict[str, int] = {}
        for source_room in rooms:
            physical_id = str(source_room.physical_room_id or "").strip()
            if physical_id:
                physical_counts[physical_id] = physical_counts.get(physical_id, 0) + 1
        duplicate_physical_ids = {
            room_id for room_id, count in physical_counts.items() if count > 1
        }
        source_face_ids: dict[str, list[str]] = {}
        for source_room in rooms:
            face_id = str(source_room.source_room_face_record_id or "").strip()
            if face_id:
                source_face_ids.setdefault(face_id, []).append(
                    str(source_room.physical_room_id)
                )
        duplicate_face_room_ids = {
            room_id
            for physical_ids in source_face_ids.values()
            if len(physical_ids) > 1
            for room_id in physical_ids
        }
        eligible_object_ids = {id(room) for room in eligible}
        unresolved: set[str] = {
            str(room.physical_room_id)
            for room in rooms
            if id(room) not in eligible_object_ids
        }
        first_failures = {
            room_id: "same_view_room_prerequisites_unavailable"
            for room_id in unresolved
        }
        unresolved.update(duplicate_room_ids)
        first_failures.update({
            room_id: "same_view_room_label_duplicate"
            for room_id in duplicate_room_ids
        })
        unresolved.update(duplicate_physical_ids)
        first_failures.update({
            room_id: "same_view_physical_room_identity_conflict"
            for room_id in duplicate_physical_ids
        })
        unresolved.update(duplicate_face_room_ids)
        first_failures.update({
            room_id: "same_view_source_room_face_identity_conflict"
            for room_id in duplicate_face_room_ids
        })
        conflict_seen = bool(
            duplicate_room_ids or duplicate_physical_ids or duplicate_face_room_ids
        )
        records: list[SameViewRoomAreaRecord] = []
        recovered_rooms: set[str] = set()
        trace_stages = {}
        companion_cache = {}
        for trace in canonical_source_traces:
            if trace.source_sha256.lower() != published.revision.source_sha256.lower():
                continue
            page = str(trace.page_index + 1)
            if page in trace_stages:
                trace_stages[page] = None
                continue
            trace_stages[page] = trace.summary.get("dimension_reference_stage")

        # Authenticate room-label lines only once per original page. Previously
        # every room on a shared plan sheet reran raster word OCR with a
        # different single-label filter. The raw label universe, individual
        # ownership checks and downstream dimension gates remain unchanged.
        page_label_universe: dict[str, set[str]] = {}
        for (source_page_id, normalized_label) in labels:
            page_label_universe.setdefault(source_page_id, set()).add(normalized_label)
        page_trusted_lines: dict[str, tuple] = {}

        def lines_for_label(source_page_id: str, normalized_label: str) -> tuple:
            if source_page_id not in page_trusted_lines:
                page_trusted_lines[source_page_id] = _trusted_lines_for_page(
                    self._source,
                    revision_id=revision_id,
                    page_id=source_page_id,
                    candidate_labels=tuple(sorted(page_label_universe[source_page_id])),
                )
            return tuple(
                line for line in page_trusted_lines[source_page_id]
                if _norm_label(line.text) == normalized_label
            )

        # Default iterates exactly the same unique-label candidates as before.
        # Repeated text is opt-in: never disambiguate by nearest geometry.
        area_rows: list[tuple[str, str, LiveCanonicalRoomObject, object | None]] = []
        for (page_id, label), grouped_rooms in sorted(labels.items()):
            if len(grouped_rooms) == 1:
                area_rows.append((page_id, label, grouped_rooms[0], None))
                continue
            if not repeated_label_source_ownership_shadow:
                continue
            source_lines = lines_for_label(page_id, label)
            owned = uniquely_owned_repeated_label_lines(
                {
                    str(room.physical_room_id): tuple(room.room_label_evidence_ids)
                    for room in grouped_rooms
                }, source_lines,
            )
            if len(owned) != len(grouped_rooms):
                for room in grouped_rooms:
                    room_id = str(room.physical_room_id)
                    unresolved.add(room_id)
                    first_failures[room_id] = (
                        "same_view_repeated_label_source_observation_ambiguous"
                    )
                conflict_seen = True
                continue
            for room in sorted(grouped_rooms, key=lambda r: str(r.physical_room_id)):
                area_rows.append((
                    page_id, label, room, owned[str(room.physical_room_id)],
                ))

        for page_id, label, room, owned_line in area_rows:
            if (
                str(room.physical_room_id) in duplicate_physical_ids
                or str(room.physical_room_id) in duplicate_face_room_ids
            ):
                continue
            lines = (
                (owned_line,) if owned_line is not None
                else lines_for_label(page_id, label)
            )
            if len(lines) != 1:
                unresolved.add(str(room.physical_room_id))
                first_failures[str(room.physical_room_id)] = (
                    "same_view_trusted_label_ambiguous"
                    if len(lines) > 1 else "same_view_trusted_label_unavailable"
                )
                if len(lines) > 1:
                    conflict_seen = True
                continue

            dimensions = _trusted_native_dimensions_for_page(
                self._source,
                revision_id=revision_id,
                page_id=page_id,
                candidate_lines=lines,
                view_type=DrawingViewType.FLOOR_PLAN.value,
            )
            horizontals = tuple(
                item
                for item in dimensions
                if item.orientation == DimensionOrientation.HORIZONTAL.value
            )
            verticals = tuple(
                item
                for item in dimensions
                if item.orientation == DimensionOrientation.VERTICAL.value
            )

            matches = []
            line = lines[0]
            inside_pairs = 0
            scale_consistent_pairs = 0
            witness_pairs = 0
            for horizontal in horizontals:
                for vertical in verticals:
                    if not _line_inside_dimension_pair(line, horizontal, vertical):
                        continue
                    inside_pairs += 1
                    if not _figured_pair_scale_consistent(
                        page_id=page_id,
                        horizontal=horizontal,
                        vertical=vertical,
                    ):
                        continue
                    scale_consistent_pairs += 1
                    if layered_ring_box_selection_shadow:
                        # Offset rails that uniquely hash this ring are the physical
                        # pair. They need not share a vector junction elsewhere on
                        # the sheet.
                        matches.append((line, horizontal, vertical))
                        continue
                    if not _witness_systems_intersect(horizontal, vertical):
                        continue
                    witness_pairs += 1
                    matches.append((line, horizontal, vertical))

            if not matches:
                owned_horizontals = tuple(
                    dimension
                    for dimension in horizontals
                    if _dimension_is_immediate_label_annotation(line, dimension)
                )
                owned_verticals = tuple(
                    dimension
                    for dimension in verticals
                    if _dimension_is_immediate_label_annotation(line, dimension)
                )
                for horizontal in owned_horizontals:
                    for vertical in owned_verticals:
                        if _figured_pair_scale_consistent(
                            page_id=page_id,
                            horizontal=horizontal,
                            vertical=vertical,
                        ):
                            matches.append((line, horizontal, vertical))

            deduped = {
                _figured_pair_span_identity(horizontal, vertical): (
                    owned_line, horizontal, vertical,
                )
                for owned_line, horizontal, vertical in matches
            }
            ring_face = (
                self._layered_ring_bounding_box(room)
                if layered_ring_box_selection_shadow else None
            )
            ring_box = None if ring_face is None else ring_face[0]
            ring_not_rectangle = ring_face is not None and not ring_face[1]
            ring_partition_part = ring_face is not None and ring_face[2]
            ring_finished_face_required = self._finished_face_required(room)
            finished_polygon = None
            if finished_face_polygons_by_source_record_id is not None:
                finished_polygon = finished_face_polygons_by_source_record_id.get(
                    str(room.source_room_face_record_id)
                )
            dimension_page_id = page_id
            registration = None
            ring_box_rejected = False
            if (
                ring_partition_part
                or (ring_finished_face_required and finished_polygon is None)
            ) and deduped:
                # A sliding-leaf part is corroborated by the UNION's pair, which is never a part's
                # area. A gated frame face is not an established finished face. Both stay withdrawn.
                # A non-rectangle with a unique pair keeps that pair: area is the face polygon below.
                deduped = {}
                ring_box_rejected = True
            elif ring_box is not None and deduped:
                # Exact equality with independent physical ink, never a nearest/first/smallest pick:
                # zero equal pairs rejects the room, several equal pairs stay a conflict below.
                # A tick through the owning wall of an inner face is the same witness, not a snap.
                from pb_layered_wall_doorway_room_face_scope_shadow import figured_box_pair_count

                kept = {}
                for pair_key, (pair_line, pair_h, pair_v) in deduped.items():
                    if figured_box_pair_count(
                        ring_box, (pair_h, pair_v),
                        tolerance_pt=_LAYERED_RING_BOX_TOLERANCE_PT,
                        face_polygon=room.polygon_pdf_pts,
                    ) == 1:
                        kept[pair_key] = (pair_line, pair_h, pair_v)
                ring_box_rejected = not kept
                deduped = kept
            # Supplemental exact-face proof is used only where the existing
            # issuer has no pair. Existing or conflicting claims are untouched.
            if (not deduped and not ring_box_rejected and not ring_partition_part
                    and not ring_finished_face_required and trace_stages.get(page_id)):
                binding = self._rooms.room_face_authority_binding_for(room)
                if binding is not None:
                    scope = binding.authority.resolve_scope(SourceRoomFaceSelector(
                        document_id=room.document_id, revision_id=room.revision_id,
                        source_sha256=room.source_sha256, snapshot_id=room.snapshot_id,
                        page_id=room.page_id, decision_scope_id=room.decision_scope_id,
                    ))
                    owned_faces = [r for r in scope.records
                                   if r.record_id == room.source_room_face_record_id]
                    if (scope.status is EvidenceResolutionStatus.CORROBORATED and len(owned_faces)==1
                            and tuple(map(tuple,owned_faces[0].polygon_pdf_pts)) == tuple(map(tuple,room.polygon_pdf_pts))):
                        fallback = _reference_bound_rectangle_pairs(room, dimensions, trace_stages[page_id], line)
                        if len(fallback)==1:
                            deduped = fallback
                            recovered_rooms.add(str(room.physical_room_id))
                        elif not fallback:
                            companions = _registered_companion_pairs(self._source, revision_id, room,
                                trace_stages[page_id], line, companion_cache)
                            if len(companions)==1:
                                dimension_page_id, pair, registration = companions[0]
                                deduped = {_figured_pair_span_identity(pair[1],pair[2]): pair}
                                recovered_rooms.add(str(room.physical_room_id))
            if len(deduped) != 1:
                room_id = str(room.physical_room_id)
                unresolved.add(room_id)
                if ring_finished_face_required and finished_polygon is None:
                    # A figured width x depth is the box between the DRAWN wall faces; the original has not been
                    # shown to make that the exposed finished face, so it is a noncommercial candidate.
                    first_failures[room_id] = "same_view_layered_ring_finished_face_not_established"
                elif ring_partition_part:
                    first_failures[room_id] = "same_view_layered_ring_partition_part"
                elif ring_not_rectangle:
                    first_failures[room_id] = "same_view_layered_ring_not_a_rectangle"
                elif ring_box_rejected:
                    first_failures[room_id] = "same_view_figured_box_differs_from_layered_ring"
                elif len(deduped) > 1:
                    conflict_seen = True
                    first_failures[room_id] = "same_view_multiple_authenticated_dimension_pairs"
                elif not horizontals or not verticals:
                    first_failures[room_id] = "same_view_dimension_orientation_pair_unavailable"
                elif not inside_pairs:
                    first_failures[room_id] = "same_view_label_outside_dimension_box"
                elif not scale_consistent_pairs:
                    first_failures[room_id] = "same_view_figured_pair_scale_inconsistent"
                elif not layered_ring_box_selection_shadow and not witness_pairs:
                    first_failures[room_id] = "same_view_dimension_witness_intersection_unavailable"
                else:
                    first_failures[room_id] = "same_view_dimension_pair_unavailable"
                continue

            owned_line, horizontal, vertical = next(iter(deduped.values()))
            area_polygon = finished_polygon if finished_polygon is not None else room.polygon_pdf_pts
            if ring_not_rectangle or finished_polygon is not None:
                area_m2 = _face_polygon_area_m2_from_figured_pair(
                    area_polygon, horizontal, vertical,
                )
                if area_m2 is None:
                    unresolved.add(str(room.physical_room_id))
                    first_failures[str(room.physical_room_id)] = (
                        "same_view_layered_ring_not_a_rectangle"
                    )
                    continue
            else:
                area_m2 = round(
                    float(horizontal.value_mm)
                    * float(vertical.value_mm)
                    / 1_000_000.0,
                    6,
                )
            if not math.isfinite(area_m2) or area_m2 <= 0.0:
                unresolved.add(str(room.physical_room_id))
                first_failures[str(room.physical_room_id)] = "same_view_metric_area_invalid"
                continue

            horizontal_x = sorted(
                (
                    float(horizontal.endpoints_pt[0][0]),
                    float(horizontal.endpoints_pt[1][0]),
                )
            )
            vertical_y = sorted(
                (
                    float(vertical.endpoints_pt[0][1]),
                    float(vertical.endpoints_pt[1][1]),
                )
            )
            source_dimension_box = (
                horizontal_x[0],
                vertical_y[0],
                horizontal_x[1],
                vertical_y[1],
            )
            registered_metadata = {}
            if registration is not None:
                from pb_dimension_referenced_room_stage import _rotate
                tx, ty = registration["translation_pt"]
                ratio = registration["scale_ratio"]
                k = registration["quarter_turns"]
                x0,y0,x1,y1 = source_dimension_box
                corners = [_rotate(((x-tx)/ratio,(y-ty)/ratio),-k)
                           for x in (x0,x1) for y in (y0,y1)]
                xs,ys = zip(*corners)
                registered_metadata = {"registered_dimension_target_page_id":page_id,
                    "registered_dimension_target_box_pdf_pts":list(source_dimension_box),
                    "registered_dimension_transform": dict(registration),
                    "source_label_page_id":page_id}
                source_dimension_box = (min(xs),min(ys),max(xs),max(ys))
            if str(room.physical_room_id) in recovered_rooms:
                registered_metadata["reference_dimension_recovery"] = True
            evidence_id = stable_contract_id(
                "same_view_room_area",
                {
                    "document_id": room.document_id,
                    "physical_room_id": room.physical_room_id,
                    "source_room_face_record_id": room.source_room_face_record_id,
                    "dimension_page_id": dimension_page_id,
                    "label_receipt_ids": owned_line.receipt_ids,
                    "horizontal_dimension_id": horizontal.dimension_id,
                    "vertical_dimension_id": vertical.dimension_id,
                    "area_m2": area_m2,
                    **({"metric_face_polygon_pdf_pts": tuple(tuple(p) for p in area_polygon)}
                       if ring_not_rectangle or finished_polygon is not None else {}),
                },
                digest_chars=32,
            )
            area_evidence = EvidenceAtom(
                evidence_id=evidence_id,
                document_id=str(room.document_id),
                page_id=str(room.page_id),
                viewport_id=room.viewport_id,
                kind="explicit_room_area",
                method=("authenticated_same_view_figured_dimensions" if dimension_page_id==page_id
                        else "authenticated_cross_view_figured_dimensions"),
                normalized_value=area_m2,
                unit="m2",
                confidence=1.0,
                status=EvidenceResolutionStatus.CORROBORATED,
                reason_codes=(SAME_VIEW_ROOM_AREA_EVIDENCE_RESOLVED,),
                metadata={
                    "physical_room_id": str(room.physical_room_id),
                    "source_room_face_record_id": str(
                        room.source_room_face_record_id
                    ),
                    "room_label_binding_record_id": str(
                        room.room_label_binding_record_id
                    ),
                    "room_label_evidence_ids": list(room.room_label_evidence_ids),
                    "source_dimension_page_id": str(dimension_page_id),
                    **registered_metadata,
                    "source_dimension_snapshot_id": str(
                        published.snapshot.snapshot_id
                    ),
                    "source_label_text": owned_line.text,
                    "source_label_observation_ids": list(
                        owned_line.observation_ids
                    ),
                    "source_label_receipt_ids": list(owned_line.receipt_ids),
                    "source_label_bbox_pdf_pts": list(owned_line.bbox),
                    "source_dimension_box_pdf_pts": list(source_dimension_box),
                    "figured_dimension_ids": [
                        horizontal.dimension_id,
                        vertical.dimension_id,
                    ],
                    "horizontal_dimension_id": horizontal.dimension_id,
                    "horizontal_value_mm": int(horizontal.value_mm),
                    "horizontal_dimension_line_observation_ids": list(
                        horizontal.dimension_line_observation_ids
                    ),
                    "horizontal_witness_observation_ids": list(
                        horizontal.witness_observation_ids
                    ),
                    "vertical_dimension_id": vertical.dimension_id,
                    "vertical_value_mm": int(vertical.value_mm),
                    "vertical_dimension_line_observation_ids": list(
                        vertical.dimension_line_observation_ids
                    ),
                    "vertical_witness_observation_ids": list(
                        vertical.witness_observation_ids
                    ),
                    "room_revision_id": str(room.revision_id),
                    "room_snapshot_id": str(room.snapshot_id),
                    "source_sha256": str(room.source_sha256),
                    "face_polygon_area": bool(ring_not_rectangle or finished_polygon is not None),
                    **({"metric_face_polygon_pdf_pts": tuple(tuple(p) for p in area_polygon)}
                       if ring_not_rectangle or finished_polygon is not None else {}),
                },
            )
            records.append(
                SameViewRoomAreaRecord(
                    physical_room_id=str(room.physical_room_id),
                    source_room_face_record_id=str(
                        room.source_room_face_record_id
                    ),
                    room_label=str(room.room_label),
                    source_dimension_page_id=str(dimension_page_id),
                    source_label_observation_ids=tuple(
                        owned_line.observation_ids
                    ),
                    source_label_receipt_ids=tuple(owned_line.receipt_ids),
                    horizontal_dimension_id=horizontal.dimension_id,
                    vertical_dimension_id=vertical.dimension_id,
                    area_evidence=area_evidence,
                    _seal=_RECORD_SEAL,
                )
            )

        # Figured-dimension witness IDs are source-owned measurements, not
        # reusable inferred sizes. Two independent physical rooms claiming the
        # same native horizontal OR vertical dimension have no unique area
        # ownership, even when their label lines are individually authenticated.
        # Quarantine BOTH claims, not whichever happened to run second.
        # Supplemental claims must not invalidate an already issued native pair.
        original_dims = {(r.source_dimension_page_id, d) for r in records
                         if r.physical_room_id not in recovered_rooms
                         for d in (r.horizontal_dimension_id,r.vertical_dimension_id)}
        rejected_recoveries = {r.physical_room_id for r in records if r.physical_room_id in recovered_rooms
                               and any((r.source_dimension_page_id,d) in original_dims
                                       for d in (r.horizontal_dimension_id,r.vertical_dimension_id))}
        if rejected_recoveries:
            records = [r for r in records if r.physical_room_id not in rejected_recoveries]
            unresolved.update(rejected_recoveries)
            first_failures.update({r: "same_view_reference_recovery_existing_owner" for r in rejected_recoveries})
        dimension_owners: dict[tuple[str, str], set[str]] = {}
        for record in records:
            for dimension_id in (
                record.horizontal_dimension_id,
                record.vertical_dimension_id,
            ):
                dimension_owners.setdefault(
                    (record.source_dimension_page_id, dimension_id), set()
                ).add(record.physical_room_id)
        contested_rooms = set().union(*(
            owners for owners in dimension_owners.values()
            if len(owners) > 1
        ), set())
        if contested_rooms:
            records = [
                record for record in records
                if record.physical_room_id not in contested_rooms
            ]
            unresolved.update(contested_rooms)
            first_failures.update({
                room_id: "same_view_dimension_source_owner_conflict"
                for room_id in contested_rooms
            })
            conflict_seen = True

        records.sort(key=lambda item: item.physical_room_id)
        unresolved_ids = tuple(sorted(unresolved))
        if records and not unresolved_ids:
            status = EvidenceResolutionStatus.CORROBORATED
            reasons = (SAME_VIEW_ROOM_AREA_RESOLVED,)
        elif records:
            status = EvidenceResolutionStatus.CANDIDATE
            reasons = (SAME_VIEW_ROOM_AREA_PARTIAL,)
        elif conflict_seen:
            status = EvidenceResolutionStatus.CONFLICT
            reasons = (SAME_VIEW_ROOM_AREA_CONFLICT,)
        else:
            status = EvidenceResolutionStatus.ABSTAINED
            reasons = (SAME_VIEW_ROOM_AREA_UNAVAILABLE,)
        return SameViewRoomAreaResult(
            status=status,
            reason_codes=reasons,
            records=tuple(records),
            unresolved_physical_room_ids=unresolved_ids,
            unresolved_first_failure_codes=tuple(sorted(
                (room_id, first_failures[room_id])
                for room_id in unresolved_ids if room_id in first_failures
            )),
        )


__all__ = [
    "SAME_VIEW_ROOM_AREA_CONFLICT",
    "SAME_VIEW_ROOM_AREA_EVIDENCE_RESOLVED",
    "SAME_VIEW_ROOM_AREA_LINEAGE_CONFLICT",
    "SAME_VIEW_ROOM_AREA_PARTIAL",
    "SAME_VIEW_ROOM_AREA_RESOLVED",
    "SAME_VIEW_ROOM_AREA_SCHEMA_VERSION",
    "SAME_VIEW_ROOM_AREA_UNAVAILABLE",
    "SameViewRoomAreaProducer",
    "SameViewRoomAreaRecord",
    "SameViewRoomAreaResult",
]
