"""Live canonical room/space projection from source-authenticated room faces.

This module preserves producer-owned physical room identity and exact page-space
geometry for downstream canonical-building consumers. It does not mint metric
geometry, names, levels, finishes, quantities, or commercial authority.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import math
from typing import Collection, Mapping, Optional

from pb_drawing_evidence_binding import DrawingViewType
from pb_live_wall_opening_authority_composition import (
    LiveWallOpeningAuthorityComposition,
)
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_physical_wall_candidate_authority import (
    PhysicalWallCandidateProducer,
    PhysicalWallCandidateSelector,
)
from pb_source_room_face_authority import (
    SourceRoomFaceAuthority,
    SourceRoomFaceSelector,
    build_source_room_face_authority,
)
from pb_source_composite_room_face_authority import (
    SOURCE_COMPOSITE_ROOM_FACE_RESOLVED,
    compose_grid_separated_room_faces,
)
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_source_room_label_authority import (
    SourceRoomLabelProducer,
    SourceRoomLabelRecord,
    SourceRoomLabelWordEvidence,
    SourceRoomLabelSelector,
)


LIVE_CANONICAL_ROOM_SCHEMA_VERSION = "1.2.0"
LIVE_PHYSICAL_ROOM_IDENTITY_SCHEMA_VERSION = "1.0.0"
LIVE_CANONICAL_ROOM_RESOLVED = "live_canonical_room_composition_resolved"
LIVE_CANONICAL_ROOM_PARTIAL = "live_canonical_room_composition_partial"
LIVE_CANONICAL_ROOM_FACE_UNIVERSE_PARTIAL = "live_canonical_room_face_universe_partial"
LIVE_CANONICAL_ROOM_UNAVAILABLE = "live_canonical_room_composition_unavailable"
LIVE_CANONICAL_ROOM_VIEWPORT_FALLBACK_RESOLVED = (
    "live_canonical_room_viewport_fallback_resolved"
)
LIVE_CANONICAL_ROOM_GRID_COMPOSITE_RESOLVED = (
    "live_canonical_room_grid_composite_resolved"
)

_ROOM_FACE_AUTHORITY_BINDING_SEAL = object()


@dataclass(frozen=True)
class _RoomFaceAuthorityBinding:
    snapshot_id: str
    page_id: str
    decision_scope_id: str
    source_room_face_record_ids: tuple[str, ...]
    viewport_id: Optional[str]
    viewport_bbox: Optional[tuple[float, float, float, float]]
    viewport_view_type: Optional[str]
    authority: SourceRoomFaceAuthority = field(repr=False, compare=False)
    _seal: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if (
            self._seal is not _ROOM_FACE_AUTHORITY_BINDING_SEAL
            or type(self.authority) is not SourceRoomFaceAuthority
        ):
            raise TypeError("room-face authority binding is producer-owned")


@dataclass(frozen=True)
class LiveCanonicalRoomObject:
    """Stable physical room identity with source-owned page-space geometry."""

    canonical_room_id: str
    physical_room_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    viewport_id: Optional[str]
    decision_scope_id: str
    polygon_pdf_pts: tuple[tuple[float, float], ...]
    bounding_wall_ids: tuple[str, ...]
    canonical_bounding_wall_ids: tuple[str, ...]
    wall_relationships_complete: bool
    area_page_pts2: float
    source_room_face_record_id: str
    evidence_ids: tuple[str, ...]
    geometry_complete: bool
    metric_geometry_complete: bool
    room_label: Optional[str] = None
    room_label_binding_record_id: Optional[str] = None
    room_label_evidence_ids: tuple[str, ...] = ()
    room_label_reason_codes: tuple[str, ...] = ()
    coordinate_unit: str = "pdf_pt"
    schema_version: str = LIVE_CANONICAL_ROOM_SCHEMA_VERSION
    # Recovery inventory only: never replaces the all-or-nothing canonical
    # boundary set or grants finished-face/metric/quantity authority.
    partial_boundary_wall_links: tuple[tuple[str, str], ...] = ()
    section_labels: tuple[str, ...] = ()
    section_label_evidence_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "canonical_room_id": self.canonical_room_id,
            "physical_room_id": self.physical_room_id,
            "document_id": self.document_id,
            "revision_id": self.revision_id,
            "source_sha256": self.source_sha256,
            "snapshot_id": self.snapshot_id,
            "page_id": self.page_id,
            "viewport_id": self.viewport_id,
            "decision_scope_id": self.decision_scope_id,
            "polygon_pdf_pts": [list(point) for point in self.polygon_pdf_pts],
            "bounding_wall_ids": list(self.bounding_wall_ids),
            "canonical_bounding_wall_ids": list(self.canonical_bounding_wall_ids),
            **({"partial_boundary_wall_links": [list(link) for link in self.partial_boundary_wall_links]}
               if self.partial_boundary_wall_links else {}),
            **({"section_labels": list(self.section_labels),
                "section_label_evidence_ids": list(self.section_label_evidence_ids)}
               if self.section_labels else {}),
            "wall_relationships_complete": self.wall_relationships_complete,
            "area_page_pts2": self.area_page_pts2,
            "source_room_face_record_id": self.source_room_face_record_id,
            "evidence_ids": list(self.evidence_ids),
            "geometry_complete": self.geometry_complete,
            "metric_geometry_complete": self.metric_geometry_complete,
            "room_label": self.room_label,
            "room_label_binding_record_id": self.room_label_binding_record_id,
            "room_label_evidence_ids": list(self.room_label_evidence_ids),
            "room_label_reason_codes": list(self.room_label_reason_codes),
            "coordinate_unit": self.coordinate_unit,
            "schema_version": self.schema_version,
        }


@dataclass(frozen=True, order=True)
class ViewportWallIdentityLink:
    """A drawing-area wall candidate and the whole-page candidate that traces the same wall."""

    page_id: str
    viewport_decision_scope_id: str
    viewport_wall_candidate_id: str
    page_wall_candidate_id: str


@dataclass(frozen=True)
class LiveCanonicalRoomComposition:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    rooms: tuple[LiveCanonicalRoomObject, ...]
    source_pages: tuple[int, ...]
    schema_version: str = LIVE_CANONICAL_ROOM_SCHEMA_VERSION
    _room_face_authority_bindings: tuple[_RoomFaceAuthorityBinding, ...] = field(
        default_factory=tuple,
        repr=False,
        compare=False,
    )
    # The links rooms used to name their walls; only with viewport_wall_identity_links.
    viewport_wall_identity_links: tuple[ViewportWallIdentityLink, ...] = ()

    def room_face_authority_binding_for(
        self,
        room: LiveCanonicalRoomObject,
    ) -> Optional[_RoomFaceAuthorityBinding]:
        """Return the exact sealed room-face authority that published the room.

        This runtime-only handoff prevents downstream consumers from rebuilding
        a page-wide authority when a room was recovered from an authenticated
        viewport scope. Manual/caller-created compositions carry no bindings.
        """
        if type(room) is not LiveCanonicalRoomObject:
            return None
        owned = [
            candidate
            for candidate in self.rooms
            if (
                candidate.canonical_room_id == room.canonical_room_id
                and candidate.source_room_face_record_id == room.source_room_face_record_id
                and candidate.snapshot_id == room.snapshot_id
                and candidate.page_id == room.page_id
                and candidate.decision_scope_id == room.decision_scope_id
            )
        ]
        if len(owned) != 1:
            return None

        # This binding was minted only after the exact producer-owned room-face
        # scope resolved CORROBORATED + complete. Replaying that immutable
        # authority scope once per room is redundant on dense CAD plans; exact
        # membership remains sealed below.
        matches = [
            binding
            for binding in self._room_face_authority_bindings
            if (
                binding._seal is _ROOM_FACE_AUTHORITY_BINDING_SEAL
                and binding.snapshot_id == room.snapshot_id
                and binding.page_id == room.page_id
                and binding.decision_scope_id == room.decision_scope_id
                and room.source_room_face_record_id in binding.source_room_face_record_ids
            )
        ]
        if len(matches) != 1:
            return None
        binding = matches[0]
        if room.viewport_id:
            if (
                binding.viewport_id != room.viewport_id
                or binding.viewport_bbox is None
            ):
                return None
        return binding

    def room_face_authority_for(
        self,
        room: LiveCanonicalRoomObject,
    ) -> Optional[SourceRoomFaceAuthority]:
        binding = self.room_face_authority_binding_for(room)
        return None if binding is None else binding.authority


def _authority_binding(
    authority: object,
    selector: SourceRoomFaceSelector,
    records: Collection[object],
    *,
    viewport_id: Optional[str] = None,
    viewport_bbox: Optional[Collection[float]] = None,
    viewport_view_type: Optional[str] = None,
) -> Optional[_RoomFaceAuthorityBinding]:
    if type(authority) is not SourceRoomFaceAuthority:
        return None
    record_ids = tuple(
        sorted(
            {
                str(getattr(record, "record_id", "") or "").strip()
                for record in records
                if str(getattr(record, "record_id", "") or "").strip()
            }
        )
    )
    if not record_ids:
        return None
    normalized_bbox: Optional[tuple[float, float, float, float]] = None
    if viewport_id is not None:
        if viewport_bbox is None:
            return None
        try:
            candidate_bbox = tuple(float(value) for value in viewport_bbox)
        except (TypeError, ValueError):
            return None
        if (
            len(candidate_bbox) != 4
            or candidate_bbox[2] <= candidate_bbox[0]
            or candidate_bbox[3] <= candidate_bbox[1]
        ):
            return None
        normalized_bbox = candidate_bbox
    return _RoomFaceAuthorityBinding(
        snapshot_id=str(selector.snapshot_id),
        page_id=str(selector.page_id),
        decision_scope_id=str(selector.decision_scope_id),
        source_room_face_record_ids=record_ids,
        viewport_id=(None if viewport_id is None else str(viewport_id)),
        viewport_bbox=normalized_bbox,
        viewport_view_type=(
            None if viewport_view_type is None else str(viewport_view_type)
        ),
        authority=authority,
        _seal=_ROOM_FACE_AUTHORITY_BINDING_SEAL,
    )


def _dedupe(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))


def _viewport_to_page_wall_candidate_ids(page_scope, viewport_scope) -> dict[str, str]:
    """Drawing-area wall candidate ID -> whole-page candidate ID, only where both trace the same wall.

    Candidate IDs hash their scope, so one wall has a different ID in each scope. The same wall means the identical traced path
    and the identical source primitive IDs on the same source page. Anything not exactly one-to-one in both scopes stays
    unlinked: no proximity, no string rewriting, no tie-break.
    """
    lineage_fields = ("document_id", "revision_id", "source_sha256", "snapshot_id", "page_id")
    page_lineage = tuple(getattr(page_scope, name, None) for name in lineage_fields)
    if (
        any(scope.status is not EvidenceResolutionStatus.CORROBORATED
            for scope in (page_scope, viewport_scope))
        or any(type(value) is not str or not value or value.strip() != value
               for value in page_lineage)
        or page_lineage != tuple(getattr(viewport_scope, name, None) for name in lineage_fields)
    ):
        return {}

    def canonical_source_path(path):
        # A scope boundary can split an unchanged native straight segment into
        # multiple graph edges. Remove only exactly collinear forward vertices;
        # no tolerance, extension, backtracking or geometric approximation.
        from fractions import Fraction
        reduced = []
        for point in path:
            if reduced and reduced[-1] == point:
                continue
            while len(reduced) >= 2:
                a, b = reduced[-2:]
                ax, ay = map(lambda v: Fraction(str(v)), a)
                bx, by = map(lambda v: Fraction(str(v)), b)
                cx, cy = map(lambda v: Fraction(str(v)), point)
                dx, dy = bx-ax, by-ay
                ex, ey = cx-bx, cy-by
                if dx*ey != dy*ex or dx*ex+dy*ey <= 0:
                    break
                reduced.pop()
            reduced.append(point)
        result = tuple(reduced)
        return min(result, tuple(reversed(result)))

    def unique_by_signature(scope) -> dict:
        from pb_physical_wall_candidate_authority import PhysicalWallCandidateScopeResult
        from pb_w4_room_face_owner_map import w4_scope_owner_map
        records = scope.records
        owner_map = (w4_scope_owner_map(scope)
                     if type(scope) is PhysicalWallCandidateScopeResult else None)
        by_signature: dict = {}
        candidate_counts = Counter(record.wall_candidate_id for record in records)
        for record in records:
            identity = record.physical_identity
            if identity is None:
                continue
            path = identity.path_fingerprint
            primitives = identity.source_primitive_ids
            if (
                not isinstance(path, tuple) or len(path) < 2
                or any(not isinstance(point, tuple) or len(point) != 2
                       or any(type(value) not in (int, float) or not math.isfinite(value)
                              for value in point) for point in path)
                or len(set(path)) < 2
                or not isinstance(primitives, tuple) or not primitives
                or any(type(value) is not str or not value or value.strip() != value
                       for value in primitives)
                or len(set(primitives)) != len(primitives)
            ):
                continue
            # Identical native ancestry and a direction-invariant exact path
            # can be traversed in a different order by the viewport producer.
            # Do not extend, snap, or approximate any path.
            signature = (canonical_source_path(path), tuple(sorted(primitives)))
            usable = (
                candidate_counts[record.wall_candidate_id] == 1
                and identity.usable
                and identity.wall_candidate_id == record.wall_candidate_id
                and (not getattr(scope, "decision_scope_id", None)
                     or identity.viewport_id == scope.decision_scope_id)
                and (owner_map is None or all(
                    owner_map.wall_owner_of.get(primitive) == (record.wall_candidate_id,)
                    for primitive in primitives))
                and type(record.wall_candidate_id) is str
                and bool(record.wall_candidate_id.strip())
                and record.wall_candidate_id.strip() == record.wall_candidate_id
            )
            # Even a blocked or duplicate candidate competes for a signature.
            # Dropping it before counting would manufacture apparent uniqueness.
            by_signature.setdefault(signature, []).append(
                record.wall_candidate_id if usable else None
            )
        return {signature: ids[0] for signature, ids in by_signature.items()
                if len(ids) == 1 and ids[0] is not None}

    page = unique_by_signature(page_scope)
    return {
        viewport_id: page[signature]
        for signature, viewport_id in unique_by_signature(viewport_scope).items()
        if signature in page
    }


def _canonical_polygon_identity(
    polygon: Collection[Collection[float]],
) -> tuple[tuple[float, float], ...]:
    """Normalize page-space room geometry before physical identity hashing.

    Source room faces already use this six-decimal cyclic/reversal-invariant
    geometry contract. Repeating it at the canonical identity boundary prevents
    representation-order churn from changing a physical room id if another
    trusted producer supplies the same polygon with a different start vertex or
    winding.
    """

    points = tuple(
        (round(float(point[0]), 6), round(float(point[1]), 6))
        for point in polygon
    )
    # A NaN/Inf coordinate cannot identify a source-owned physical room.
    # Do not hash JSON non-finite tokens into a persistent canonical ID.
    if any(not (math.isfinite(x) and math.isfinite(y)) for x, y in points):
        raise ValueError("non-finite source room polygon coordinate")

    # An explicitly closed PDF ring and its otherwise identical open ring
    # are one physical boundary, not two canonical room identities.
    if len(points) > 1 and points[0] == points[-1]:
        points = points[:-1]
    # Consecutive duplicate source vertices represent a zero-length edge;
    # normalize only identity hashing, never mutate the source geometry.
    distinct_consecutive = []
    for vertex in points:
        if not distinct_consecutive or distinct_consecutive[-1] != vertex:
            distinct_consecutive.append(vertex)
    points = tuple(distinct_consecutive)
    # An empty/collinear ring has no enclosed source-owned physical area.
    # Refuse to generate a shared sentinel identity for degenerate rooms.
    if len(set(points)) < 3 or math.fsum(
        points[i][0] * points[(i + 1) % len(points)][1]
        - points[(i + 1) % len(points)][0] * points[i][1]
        for i in range(len(points))
    ) == 0.0:
        raise ValueError("degenerate source room polygon identity")
    variants: list[tuple[tuple[float, float], ...]] = []
    for start in range(len(points)):
        variants.append(
            tuple(points[(start + offset) % len(points)] for offset in range(len(points)))
        )
        variants.append(
            tuple(points[(start - offset) % len(points)] for offset in range(len(points)))
        )
    return min(variants)


def _physical_room_id(record, *, viewport_id: Optional[str]) -> str:
    """Physical room identity separate from revision/evidence fingerprints.

    SourceRoomFace record ids deliberately remain revision/snapshot specific for
    reproducibility. A canonical physical room is instead scoped by the logical
    document, source page/view and the already-canonical source-room polygon.
    Producer version, revision SHA, snapshot id, source-face record id and wall
    evidence ids therefore cannot churn the physical room id when geometry is
    unchanged.
    """
    return stable_contract_id(
        "live_physical_room",
        {
            "identity_schema_version": LIVE_PHYSICAL_ROOM_IDENTITY_SCHEMA_VERSION,
            "document_id": str(record.document_id),
            "page_id": str(record.page_id),
            "viewport_id": str(viewport_id or ""),
            "polygon_pdf_pts": _canonical_polygon_identity(
                record.polygon_pdf_pts
            ),
        },
        digest_chars=32,
    )


def _unique_source_room_labels_by_face(
    labels: Collection[SourceRoomLabelRecord],
) -> dict[str, SourceRoomLabelRecord]:
    """Retain only uniquely source-owned face labels; never last-write-wins.

    Exact repeated publication of one immutable label receipt is idempotent.
    Competing records for one physical face revoke the semantic label only,
    never the producer-authenticated physical room geometry.
    """
    candidates = tuple(
        label for label in labels if type(label) is SourceRoomLabelRecord
    )
    # A producer-sealed record with malformed native word inventory may not
    # project a label, nor poison a correctly typed independent room. Do this
    # before Counter or set comprehensions can raise on nested/nonhashable IDs.
    invalid_source_faces: set[str] = set()
    for label in candidates:
        face = label.face_id
        if type(face) is not str or not face or face != face.strip():
            continue
        observations = label.observation_ids
        words = label.word_evidence
        if (
            type(observations) is not tuple or type(words) is not tuple
            or not observations or len(observations) != len(words)
            or any(
                type(observation) is not str or not observation
                or observation != observation.strip()
                for observation in observations
            )
            or len(set(observations)) != len(observations)
            or any(type(word) is not SourceRoomLabelWordEvidence for word in words)
        ):
            invalid_source_faces.add(face)
    # One producer source-label receipt cannot authenticate two different
    # physical room faces, regardless of iteration order.
    source_receipt_faces: dict[str, set[str]] = {}
    for label in candidates:
        if isinstance(label.record_id, str) and label.record_id.strip():
            source_receipt_faces.setdefault(label.record_id, set()).add(
                str(label.face_id or "").strip()
            )
    # The same original source word cannot belong to two different
    # physical rooms. Detect aliasing across the entire sealed label universe.
    source_word_faces: dict[str, set[str]] = {}
    for label in candidates:
        for observation_id in (
            label.observation_ids if type(label.observation_ids) is tuple else ()
        ):
            if type(observation_id) is str and observation_id and observation_id == observation_id.strip():
                source_word_faces.setdefault(observation_id, set()).add(
                    str(label.face_id or "").strip()
                )
    # Distinct native word IDs alone do not make receipt provenance unique.
    # Two face labels may not reuse the same original trusted-text / OCR
    # authority receipt under different observation IDs.
    source_proof_faces: dict[str, set[str]] = {}
    for label in candidates:
        face_id = label.face_id
        if type(face_id) is not str or not face_id or face_id != face_id.strip():
            continue
        for word in (
            label.word_evidence if type(label.word_evidence) is tuple else ()
        ):
            if type(word) is not SourceRoomLabelWordEvidence:
                continue
            for proof_id in (word.receipt_id, word.authority_record_id):
                if type(proof_id) is str and proof_id and proof_id == proof_id.strip():
                    source_proof_faces.setdefault(proof_id, set()).add(face_id)

    owned: dict[str, SourceRoomLabelRecord] = {}
    conflicted: set[str] = invalid_source_faces | {
        face
        for faces in (
            *source_receipt_faces.values(),
            *source_word_faces.values(),
            *source_proof_faces.values(),
        )
        if len(faces) > 1
        for face in faces
    }
    for label in candidates:
        if type(label) is not SourceRoomLabelRecord:
            continue
        face_id = str(label.face_id or "").strip()
        if not face_id or face_id in conflicted:
            continue
        previous = owned.get(face_id)
        if previous is not None and previous != label:
            owned.pop(face_id, None)
            conflicted.add(face_id)
        elif previous is None:
            owned[face_id] = label
    return owned


def _verified_source_room_label_for_face(
    record: object,
    label: Optional[SourceRoomLabelRecord],
) -> Optional[SourceRoomLabelRecord]:
    """At canonical publication, prove the semantic label owns this exact face.

    Face id alone is insufficient: a stale or unrelated scope must not
    relabel valid source geometry. Physical rooms remain publishable unlabeled.
    """
    if type(label) is not SourceRoomLabelRecord:
        return None
    if label.status is not EvidenceResolutionStatus.CORROBORATED:
        return None
    # Missing, padded, or non-string scope values must not become a
    # superficially matching pair via str(None) or whitespace coercion.
    for attr in (
        "document_id", "revision_id", "source_sha256", "snapshot_id",
        "page_id", "decision_scope_id", "face_id",
    ):
        expected = getattr(record, attr, None)
        actual = getattr(label, attr, None)
        if (
            not isinstance(expected, str) or not expected
            or expected != expected.strip() or actual != expected
        ):
            return None
    source_receipt = getattr(record, "record_id", None)
    if (
        not isinstance(source_receipt, str) or not source_receipt
        or source_receipt != source_receipt.strip()
        or label.source_room_face_record_id != source_receipt
    ):
        return None
    if (
        not isinstance(label.record_id, str) or not label.record_id
        or label.record_id != label.record_id.strip()
        or type(label.observation_ids) is not tuple
        or type(label.word_evidence) is not tuple
        or not label.observation_ids or not label.word_evidence
        or len(label.observation_ids) != len(label.word_evidence)
        or any(
            type(observation_id) is not str
            or not observation_id
            or observation_id != observation_id.strip()
            for observation_id in label.observation_ids
        )
        or len(set(label.observation_ids)) != len(label.observation_ids)
    ):
        return None
    for observation_id, word in zip(label.observation_ids, label.word_evidence):
        if (
            type(word) is not SourceRoomLabelWordEvidence
            or not isinstance(observation_id, str) or not observation_id.strip()
            or observation_id != observation_id.strip()
            or word.observation_id != observation_id
            or not isinstance(word.receipt_id, str) or not word.receipt_id.strip()
            or not isinstance(word.authority_record_id, str)
            or not word.authority_record_id.strip()
            or not isinstance(word.trusted_text, str) or not word.trusted_text.strip()
            or word.authority_kind not in {
                "native_text_integrity",
                "raster_text_corroboration",
                "raster_text_line_corroboration",
            }
            or type(word.word_no) is not int or word.word_no < 0
            or not isinstance(word.geometry, tuple)
            or len(word.geometry) != 4
            or any(type(v) not in (int, float) or not math.isfinite(v)
                   for v in word.geometry)
            or word.geometry[0] >= word.geometry[2]
            or word.geometry[1] >= word.geometry[3]
        ):
            return None
    # Per-word receipts each own their own authentication. The existing
    # producer's two-render whole-line OCR fallback deliberately emits ONE
    # source-line authority receipt, shared by its otherwise independently
    # owned native words. Do not conflate these two evidence contracts.
    words = label.word_evidence
    if len({word.receipt_id for word in words}) != len(words):
        return None
    kinds = {word.authority_kind for word in words}
    if "raster_text_line_corroboration" in kinds:
        if kinds != {"raster_text_line_corroboration"}:
            return None
        authorities = {word.authority_record_id for word in words}
        authority_prefix = "source_room_label_line_raster_corroboration_"
        line_authority = next(iter(authorities)) if len(authorities) == 1 else ""
        digest = (
            line_authority[len(authority_prefix):]
            if line_authority.startswith(authority_prefix)
            else ""
        )
        if (
            len(authorities) != 1
            or len(digest) != 32
            or any(character not in "0123456789abcdef" for character in digest)
            or len({word.word_no for word in words}) != len(words)
            or tuple(word.word_no for word in words)
            != tuple(sorted(word.word_no for word in words))
            or label.label != " ".join(word.trusted_text.strip() for word in words)
        ):
            return None
    elif len({word.authority_record_id for word in words}) != len(words):
        return None
    return label


def _source_room_geometry_complete_diagnostic_only(record) -> bool:
    """Reject incomplete original source rings before canonical completeness.

    A positive planar source area or producer-issued face identity does not
    imply a valid, non-self-intersecting physical ring. This only restricts
    the existing canonical completeness flag: it never repairs vertices,
    applies PDF-point scale, or changes source identity and evidence.
    """
    vertices = getattr(record, "polygon_pdf_pts", None)
    area = getattr(record, "area_page_pts2", None)
    if (
        not isinstance(vertices, (tuple, list)) or len(vertices) < 3
        or type(area) not in (int, float)
        or not math.isfinite(area) or area <= 0
    ):
        return False
    if any(
        not isinstance(point, (tuple, list)) or len(point) != 2
        or any(type(v) not in (int, float) or not math.isfinite(v)
               for v in point)
        for point in vertices
    ):
        return False
    from shapely.geometry import Polygon
    from shapely.errors import GEOSException
    try:
        original = Polygon(vertices)
        return (
            not original.is_empty
            and original.is_valid
            and original.area > 0
            and len(original.interiors) == 0
        )
    except (GEOSException, TypeError, ValueError, OverflowError):
        return False


def _section_labels_by_face(label_result):
    by_face = {}
    for record in getattr(label_result, "section_label_records", ()):
        by_face.setdefault(record.face_id, []).append(record)
    return {face: tuple(records) for face, records in by_face.items()}


class _NormalizedUnresolvedWallIds(frozenset):
    pass


def _normalized_unresolved_wall_ids(values):
    if type(values) is _NormalizedUnresolvedWallIds:
        return values
    return _NormalizedUnresolvedWallIds(str(value) for value in (values or ()) if str(value))


def _resolved_wall_mapping(wall_ids, unresolved_ids):
    """Do not let a canonical alias bypass an unresolved source wall."""
    valid = {key: value for key, value in (wall_ids or {}).items()
             if type(key) is str and key and key.strip() == key
             and type(value) is str and value and value.strip() == value}
    blocked = {valid[key] for key in unresolved_ids if key in valid}
    return {key: value for key, value in valid.items()
            if key not in unresolved_ids and value not in blocked}


def _room_object_from_record(
    record,
    *,
    viewport_id: Optional[str],
    canonical_wall_ids_by_candidate: Optional[Mapping[str, str]],
    unresolved_wall_candidate_ids: Optional[Collection[str]],
    room_label_record: Optional[SourceRoomLabelRecord] = None,
    section_label_records: tuple[SourceRoomLabelRecord, ...] = (),
) -> LiveCanonicalRoomObject:
    canonical_boundary_ids: tuple[str, ...] = ()
    wall_relationships_complete = False
    partial_boundary_wall_links: tuple[tuple[str, str], ...] = ()
    if canonical_wall_ids_by_candidate is not None:
        mapped = [
            str(canonical_wall_ids_by_candidate.get(wall_id) or "")
            for wall_id in record.bounding_wall_ids
        ]
        if mapped and not all(mapped):
            partial_boundary_wall_links = tuple(dict.fromkeys(
                (str(wall_id), canonical_id)
                for wall_id, canonical_id in zip(record.bounding_wall_ids, mapped)
                if canonical_id
            ))
        if mapped and all(mapped):
            canonical_boundary_ids = tuple(dict.fromkeys(mapped))
            unresolved_ids = _normalized_unresolved_wall_ids(unresolved_wall_candidate_ids)
            resolved = _resolved_wall_mapping(canonical_wall_ids_by_candidate, unresolved_ids)
            wall_relationships_complete = all(
                wall_id in resolved for wall_id in record.bounding_wall_ids
            )

    physical_room_id = _physical_room_id(record, viewport_id=viewport_id)
    source_geometry_complete = _source_room_geometry_complete_diagnostic_only(record)
    room_label_record = _verified_source_room_label_for_face(record, room_label_record)
    label_evidence_ids: tuple[str, ...] = ()
    label_reason_codes: tuple[str, ...] = ()
    if room_label_record is not None:
        label_evidence_ids = _dedupe(
            [
                *[str(value) for value in room_label_record.observation_ids],
                *[
                    str(word.authority_record_id)
                    for word in room_label_record.word_evidence
                ],
            ]
        )
        label_reason_codes = tuple(room_label_record.reason_codes)
    from shapely.geometry import Polygon, box
    shape = Polygon(record.polygon_pdf_pts)
    sections = tuple(r for r in section_label_records
                     if _verified_source_room_label_for_face(record, r) is not None
                     and shape.is_valid and shape.contains(box(*r.source_bbox)))
    if (len(sections) < 2 or len(sections) != len(section_label_records)
            or len({r.label.casefold() for r in sections}) != len(sections)
            or len({o for r in sections for o in r.observation_ids})
            != sum(len(r.observation_ids) for r in sections)):
        sections = ()
    return LiveCanonicalRoomObject(
        canonical_room_id=physical_room_id,
        physical_room_id=physical_room_id,
        document_id=record.document_id,
        revision_id=record.revision_id,
        source_sha256=record.source_sha256,
        snapshot_id=record.snapshot_id,
        page_id=record.page_id,
        viewport_id=viewport_id,
        decision_scope_id=record.decision_scope_id,
        polygon_pdf_pts=record.polygon_pdf_pts,
        bounding_wall_ids=record.bounding_wall_ids,
        canonical_bounding_wall_ids=canonical_boundary_ids,
        wall_relationships_complete=wall_relationships_complete,
        partial_boundary_wall_links=partial_boundary_wall_links,
        area_page_pts2=float(record.area_page_pts2),
        source_room_face_record_id=record.record_id,
        evidence_ids=(record.record_id,),
        geometry_complete=source_geometry_complete,
        metric_geometry_complete=False,
        room_label=(
            str(room_label_record.label)
            if room_label_record is not None
            else None
        ),
        room_label_binding_record_id=(
            str(room_label_record.record_id)
            if room_label_record is not None
            else None
        ),
        room_label_evidence_ids=label_evidence_ids,
        room_label_reason_codes=label_reason_codes,
        section_labels=tuple(r.label for r in sections),
        section_label_evidence_ids=tuple(r.record_id for r in sections),
    )


def _canonical_composite_supersedence(
    source_room_face_records,
    composite_records,
):
    """Project non-overlapping authenticated room composites, never their cells.

    Original producer-owned SourceRoomFace records remain available for audit.
    The canonical projection must not expose the same physical area as both
    its component cells and a larger authenticated composite room: doing so
    would duplicate canonical floors and downstream takeoff candidates.
    Any unexpected missing or duplicate constituent reference fails closed
    for the affected composite, preserving its original source-room cells.
    """
    originals = tuple(source_room_face_records)
    composites = tuple(composite_records)
    # The original physical face universe must itself be unique. Otherwise
    # retiring an identity could erase multiple source faces with one claim.
    # Eight independent fail-closed source-identity gates. Do not stringify
    # malformed IDs (None, numbers or whitespace) into plausible face IDs.
    def source_id(value):
        return value if isinstance(value, str) and value and value == value.strip() else None

    valid_originals = tuple(
        (source_id(getattr(record, "face_id", None)),
         source_id(getattr(record, "record_id", None)))
        for record in originals
    )
    face_counts = Counter(face for face, _ in valid_originals if face is not None)
    receipt_counts = Counter(receipt for _, receipt in valid_originals if receipt is not None)
    originals_by_face = {
        face: record
        for record, (face, _) in zip(originals, valid_originals)
        if face is not None
    }
    # A duplicate composite identity cannot be a deterministic projection.
    # Composite physical face IDs may not alias source cells or one another.
    composite_face_ids = Counter(
        source_id(getattr(composite, "face_id", None))
        for composite in composites
        if getattr(composite, "face_id", None) is not None
    )
    composite_ids = Counter(
        source_id(getattr(composite, "record_id", None))
        for composite in composites
    )
    claimed = Counter(
        face
        for composite in composites
        for values in (getattr(composite, "constituent_face_ids", None),)
        if isinstance(values, (tuple, list))
        for value in values
        if (face := source_id(value)) is not None
    )
    accepted = []
    suppressed = set()
    for composite in composites:
        composite_id = source_id(getattr(composite, "record_id", None))
        raw_ids = getattr(composite, "constituent_face_ids", ()) or ()
        raw_receipts = getattr(
            composite, "constituent_source_room_face_record_ids", ()
        ) or ()
        # Protect against malformed scalar strings and non-sequence claims.
        if (
            composite_id is None
            or composite_ids[composite_id] != 1
            or (getattr(composite, "face_id", None) is not None and (
                source_id(composite.face_id) is None
                or composite_face_ids[source_id(composite.face_id)] != 1
                or source_id(composite.face_id) in face_counts
            ))
            or not isinstance(raw_ids, (tuple, list))
            or not isinstance(raw_receipts, (tuple, list))
        ):
            continue
        ids = tuple(source_id(value) for value in raw_ids)
        receipts = tuple(source_id(value) for value in raw_receipts)
        if (
            len(ids) < 2
            or len(ids) != len(receipts)
            or any(value is None for value in ids + receipts)
            or len(ids) != len(set(ids))
            or len(receipts) != len(set(receipts))
            or any(
                face_counts[face] != 1
                or claimed[face] != 1
                or receipt_counts[receipt] != 1
                or originals_by_face[face].record_id != receipt
                for face, receipt in zip(ids, receipts)
            )
        ):
            continue
        accepted.append(composite)
        suppressed.update(ids)
    return (
        tuple(
            record for record in originals
            if source_id(getattr(record, "face_id", None)) not in suppressed
        ),
        tuple(accepted),
    )


def _room_object_from_composite_record(
    record,
    *,
    viewport_id: Optional[str],
    canonical_wall_ids_by_candidate: Optional[Mapping[str, str]],
    unresolved_wall_candidate_ids: Optional[Collection[str]],
) -> LiveCanonicalRoomObject:
    canonical_boundary_ids: tuple[str, ...] = ()
    wall_relationships_complete = False
    partial_boundary_wall_links: tuple[tuple[str, str], ...] = ()
    if canonical_wall_ids_by_candidate is not None:
        mapped = [
            str(canonical_wall_ids_by_candidate.get(wall_id) or "")
            for wall_id in record.bounding_wall_ids
        ]
        if mapped and not all(mapped):
            partial_boundary_wall_links = tuple(dict.fromkeys(
                (str(wall_id), canonical_id)
                for wall_id, canonical_id in zip(record.bounding_wall_ids, mapped)
                if canonical_id
            ))
        if mapped and all(mapped):
            canonical_boundary_ids = tuple(dict.fromkeys(mapped))
            unresolved_ids = _normalized_unresolved_wall_ids(unresolved_wall_candidate_ids)
            resolved = _resolved_wall_mapping(canonical_wall_ids_by_candidate, unresolved_ids)
            wall_relationships_complete = all(
                wall_id in resolved for wall_id in record.bounding_wall_ids
            )

    physical_room_id = _physical_room_id(record, viewport_id=viewport_id)
    source_geometry_complete = _source_room_geometry_complete_diagnostic_only(record)
    return LiveCanonicalRoomObject(
        canonical_room_id=physical_room_id,
        physical_room_id=physical_room_id,
        document_id=record.document_id,
        revision_id=record.revision_id,
        source_sha256=record.source_sha256,
        snapshot_id=record.snapshot_id,
        page_id=record.page_id,
        viewport_id=viewport_id,
        decision_scope_id=record.decision_scope_id,
        polygon_pdf_pts=record.polygon_pdf_pts,
        bounding_wall_ids=record.bounding_wall_ids,
        canonical_bounding_wall_ids=canonical_boundary_ids,
        wall_relationships_complete=wall_relationships_complete,
        partial_boundary_wall_links=partial_boundary_wall_links,
        area_page_pts2=float(record.area_page_pts2),
        source_room_face_record_id=record.record_id,
        evidence_ids=tuple(record.evidence_ids),
        geometry_complete=source_geometry_complete,
        metric_geometry_complete=False,
        room_label=str(record.label),
        room_label_binding_record_id=str(record.label_candidate_record_id),
        room_label_evidence_ids=tuple(record.label_evidence_ids),
        room_label_reason_codes=(SOURCE_COMPOSITE_ROOM_FACE_RESOLVED,),
        section_labels=getattr(record, 'section_labels', ()),
        section_label_evidence_ids=getattr(record, 'section_label_evidence_ids', ()),
    )


def _needs_automatic_room_recovery(result, wall_ids, unresolved_ids):
    """A nonempty planar face inventory is not proof of a physical room universe."""
    if (result.status is not EvidenceResolutionStatus.CORROBORATED
            or not result.scope_complete or not result.records):
        return True
    if not result.face_universe_complete:
        return True
    # One complete room cannot establish the remaining page faces. Request
    # source-owned recovery for incomplete scopes; reconciliation retains
    # every accepted face and refuses overlapping additions.
    resolved = _resolved_wall_mapping(wall_ids, unresolved_ids)
    return not all(_source_room_geometry_complete_diagnostic_only(record)
                   and record.bounding_wall_ids
                   and all(w in resolved for w in record.bounding_wall_ids)
                   for record in result.records)


def compose_live_canonical_rooms(
    *,
    source_visibility_producer: SourceVisibilityProducer,
    wall_opening_composition: LiveWallOpeningAuthorityComposition,
    canonical_wall_ids_by_candidate: Optional[Mapping[str, str]] = None,
    unresolved_wall_candidate_ids: Optional[Collection[str]] = None,
    layered_doorway_room_rings: bool = False,
    layered_sliding_leaf_closure: bool = False,
    layered_partition_witness: bool = False,
    layered_finished_face_gate: bool = False,
    layered_dark_painted_wall_source: bool = False,
    layered_wall_end_stroke_closures: bool = False,
    layered_wall_mounted_symbol_exclusion: bool = False,
    layered_door_jamb_returns: bool = False,
    viewport_wall_identity_links: bool = False,
    automatic_doorway_room_recovery: bool = False,
) -> LiveCanonicalRoomComposition:
    """Project sealed room-face authority into persistent canonical room objects.

    ``layered_doorway_room_rings`` (default False: nothing changes) replaces the page room-face
    scope with doorway-closed rings read from the SHA-pinned native wall-layer ink, for pages
    where at least one ring closes. The W2/W4 wall scope that walls and openings use is untouched.

    ``viewport_wall_identity_links`` (default False: nothing changes) lets a room recovered from an authenticated drawing area name
    its walls in ``canonical_wall_ids_by_candidate``, which is keyed by the whole-page scope. A drawing-area wall is linked only to
    the one page wall with the identical traced path and source primitives; the links used are recorded on the composition.
    """

    if type(layered_doorway_room_rings) is not bool:
        raise ValueError("layered_doorway_room_rings must be an explicit boolean")
    if type(layered_sliding_leaf_closure) is not bool:
        raise ValueError("layered_sliding_leaf_closure must be an explicit boolean")
    if layered_sliding_leaf_closure and not layered_doorway_room_rings:
        raise ValueError("layered_sliding_leaf_closure needs layered_doorway_room_rings")
    if type(layered_partition_witness) is not bool:
        raise ValueError("layered_partition_witness must be an explicit boolean")
    if layered_partition_witness and not layered_sliding_leaf_closure:
        raise ValueError("layered_partition_witness needs layered_sliding_leaf_closure")
    if type(layered_finished_face_gate) is not bool:
        raise ValueError("layered_finished_face_gate must be an explicit boolean")
    if layered_finished_face_gate and not layered_doorway_room_rings:
        raise ValueError("layered_finished_face_gate needs layered_doorway_room_rings")
    if type(layered_dark_painted_wall_source) is not bool:
        raise ValueError("layered_dark_painted_wall_source must be an explicit boolean")
    if layered_dark_painted_wall_source and not (
        layered_doorway_room_rings and layered_finished_face_gate
    ):
        raise ValueError(
            "layered_dark_painted_wall_source requires layered_doorway_room_rings"
            " and layered_finished_face_gate"
        )
    if type(layered_door_jamb_returns) is not bool:
        raise ValueError("layered_door_jamb_returns must be an explicit boolean")
    if layered_door_jamb_returns and not layered_dark_painted_wall_source:
        raise ValueError("layered_door_jamb_returns requires layered_dark_painted_wall_source")
    if type(layered_wall_mounted_symbol_exclusion) is not bool:
        raise ValueError("layered_wall_mounted_symbol_exclusion must be an explicit boolean")
    if layered_wall_mounted_symbol_exclusion and not layered_dark_painted_wall_source:
        raise ValueError("layered_wall_mounted_symbol_exclusion requires layered_dark_painted_wall_source")
    if type(layered_wall_end_stroke_closures) is not bool:
        raise ValueError("layered_wall_end_stroke_closures must be an explicit boolean")
    if type(viewport_wall_identity_links) is not bool:
        raise ValueError("viewport_wall_identity_links must be an explicit boolean")
    if layered_wall_end_stroke_closures and not layered_dark_painted_wall_source:
        raise ValueError(
            "layered_wall_end_stroke_closures requires layered_dark_painted_wall_source"
        )
    if type(source_visibility_producer) is not SourceVisibilityProducer:
        raise TypeError("source_visibility_producer must be producer-owned")
    if type(wall_opening_composition) is not LiveWallOpeningAuthorityComposition:
        raise TypeError("wall_opening_composition must be live producer-owned composition")

    published = source_visibility_producer.published_snapshot_for_revision(
        wall_opening_composition.revision_id
    )
    if published is None:
        return LiveCanonicalRoomComposition(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(LIVE_CANONICAL_ROOM_UNAVAILABLE,),
            rooms=(),
            source_pages=(),
        )

    if type(automatic_doorway_room_recovery) is not bool:
        raise ValueError("automatic doorway recovery requires explicit boolean")
    unresolved_wall_candidate_ids = _normalized_unresolved_wall_ids(unresolved_wall_candidate_ids)
    baseline = None
    ring_overrides = {}
    if automatic_doorway_room_recovery and not layered_doorway_room_rings:
        # Keep every existing authenticated page face. Recover only a page
        # where the original authority has no publishable geometry.
        from pb_layered_wall_doorway_room_face_scope_shadow import layered_ring_scope_overrides
        baseline = build_source_room_face_authority(
            wall_opening_composition.physical_wall_candidate_authority)
        missing = []
        for page_id in wall_opening_composition.page_ids:
            selector = SourceRoomFaceSelector(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=published.snapshot.snapshot_id,
                page_id=page_id, decision_scope_id=f"wall-source:page-{page_id}")
            result = baseline.resolve_scope(selector)
            if _needs_automatic_room_recovery(result, canonical_wall_ids_by_candidate or {},
                                               unresolved_wall_candidate_ids):
                missing.append(page_id)
        if missing:
            ring_overrides = layered_ring_scope_overrides(
                source_visibility_producer,
                revision_id=wall_opening_composition.revision_id,
                page_ids=tuple(missing), finished_face_gate=True,
                dark_painted_wall_source=True, sliding_leaf_frame_closure=True,
                partition_witness=True, wall_end_stroke_closures=True,
                wall_mounted_symbol_exclusion=True, door_jamb_returns=True,
                aperture_complete_closures=True,
            )
            # Reconcile on the same producer-owned scope rather than replacing
            # previously authenticated room identities with a shadow inventory.
            from pb_layered_wall_doorway_room_face_scope_shadow import reconcile_automatic_ring_scope
            reconciled = {}
            for key, issued in ring_overrides.items():
                selector = SourceRoomFaceSelector(*key)
                original = baseline.resolve_scope(selector)
                merged = reconcile_automatic_ring_scope(baseline, selector, issued)
                if merged is not None:
                    reconciled[key] = merged
            ring_overrides = reconciled
            # A partial recovered page is not a complete room inventory.
            # Use the ordinary recovered scope as the next pass's baseline,
            # so outline recovery may add disjoint authenticated rooms without
            # replacing any accepted source face or metric identity.
            complete_pages = {key[4] for key, issued in reconciled.items()
                              if not _needs_automatic_room_recovery(
                                  issued.scope, canonical_wall_ids_by_candidate or {},
                                  unresolved_wall_candidate_ids)}
            retry_pages = tuple(page for page in missing if page not in complete_pages)
            if retry_pages:
                outlined = layered_ring_scope_overrides(
                    source_visibility_producer,
                    revision_id=wall_opening_composition.revision_id,
                    page_ids=retry_pages, finished_face_gate=True,
                    dark_painted_wall_source=True, sliding_leaf_frame_closure=True,
                    partition_witness=True, wall_end_stroke_closures=True,
                    wall_mounted_symbol_exclusion=True, door_jamb_returns=True,
                    aperture_complete_closures=True, wall_outline_continuity=True)
                ordinary_authority = (
                    build_source_room_face_authority(
                        wall_opening_composition.physical_wall_candidate_authority,
                        scope_overrides=ring_overrides,
                    ) if ring_overrides else baseline
                )
                for key, issued in outlined.items():
                    if key[4] not in retry_pages:
                        continue
                    selector = SourceRoomFaceSelector(*key)
                    merged = reconcile_automatic_ring_scope(ordinary_authority, selector, issued)
                    if merged is not None:
                        ring_overrides[key] = merged
    if layered_doorway_room_rings:
        from pb_layered_wall_doorway_room_face_scope_shadow import (
            layered_ring_scope_overrides,
        )

        ring_overrides = layered_ring_scope_overrides(
            source_visibility_producer,
            revision_id=wall_opening_composition.revision_id,
            page_ids=wall_opening_composition.page_ids,
            sliding_leaf_frame_closure=layered_sliding_leaf_closure,
            partition_witness=layered_partition_witness,
            finished_face_gate=layered_finished_face_gate,
            dark_painted_wall_source=layered_dark_painted_wall_source,
            wall_end_stroke_closures=layered_wall_end_stroke_closures,
            **({"wall_mounted_symbol_exclusion": True} if layered_wall_mounted_symbol_exclusion else {}),
            **({"door_jamb_returns": True} if layered_door_jamb_returns else {}),
        )
    authority = baseline if baseline is not None and not ring_overrides else build_source_room_face_authority(
        wall_opening_composition.physical_wall_candidate_authority,
        **({"scope_overrides": ring_overrides} if ring_overrides else {}),
    )

    # Resolve the cheap sealed room-face scopes before constructing any
    # semantic label producer. Pages that cannot publish a page-wide room scope
    # are handled by the authenticated viewport fallback below; OCR/text
    # corroboration for those pages must not be performed once here and then
    # repeated again against the fallback authority.
    page_room_results = {}
    page_room_selectors = {}
    page_label_ids: list[str] = []
    for page_id in wall_opening_composition.page_ids:
        selector = SourceRoomFaceSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            page_id=page_id,
            decision_scope_id=f"wall-source:page-{page_id}",
        )
        result = authority.resolve_scope(selector)
        page_room_selectors[page_id] = selector
        page_room_results[page_id] = result
        if (
            result.status is EvidenceResolutionStatus.CORROBORATED
            and result.scope_complete
            and result.records
        ):
            page_label_ids.append(str(page_id))

    page_label_authority = None
    if page_label_ids:
        try:
            page_label_authority = SourceRoomLabelProducer.from_authorities(
                source_visibility_producer,
                authority,
                page_ids=tuple(page_label_ids),
            ).authority()
        except Exception:
            # Room labels are semantic annotation only. A label-authority failure
            # must never destroy already-proven room geometry.
            page_label_authority = None

    rooms: list[LiveCanonicalRoomObject] = []
    reasons: list[str] = []
    resolved_pages: set[int] = set()
    room_pages: set[int] = set()
    unresolved_pages: list[str] = []
    viewport_fallback_used = False
    authority_bindings: list[_RoomFaceAuthorityBinding] = []
    used_wall_links: set[ViewportWallIdentityLink] = set()

    for page_id in wall_opening_composition.page_ids:
        selector = page_room_selectors[page_id]
        result = page_room_results[page_id]
        if (
            result.status is EvidenceResolutionStatus.CORROBORATED
            and result.scope_complete
            and result.records
        ):
            if str(page_id).isdigit():
                room_pages.add(int(page_id))
                if result.face_universe_complete:
                    resolved_pages.add(int(page_id))
                else:
                    reasons.append(LIVE_CANONICAL_ROOM_FACE_UNIVERSE_PARTIAL)
            label_records_by_face: dict[str, SourceRoomLabelRecord] = {}
            label_result = None
            if page_label_authority is not None:
                label_result = page_label_authority.resolve_scope(
                    SourceRoomLabelSelector(
                        document_id=selector.document_id,
                        revision_id=selector.revision_id,
                        source_sha256=selector.source_sha256,
                        snapshot_id=selector.snapshot_id,
                        page_id=selector.page_id,
                        decision_scope_id=selector.decision_scope_id,
                    )
                )
                label_records_by_face = _unique_source_room_labels_by_face(
                    label_result.records
                )

            composite_records = ()
            if label_result is not None and label_result.split_face_candidates:
                wall_scope = (
                    wall_opening_composition.physical_wall_candidate_authority.resolve_scope(
                        PhysicalWallCandidateSelector(
                            document_id=selector.document_id,
                            revision_id=selector.revision_id,
                            source_sha256=selector.source_sha256,
                            snapshot_id=selector.snapshot_id,
                            page_id=selector.page_id,
                            decision_scope_id=selector.decision_scope_id,
                        )
                    )
                )
                composite_result = compose_grid_separated_room_faces(
                    wall_scope=wall_scope,
                    room_scope=result,
                    label_scope=label_result,
                )
                composite_records = composite_result.records
                if composite_records:
                    reasons.append(LIVE_CANONICAL_ROOM_GRID_COMPOSITE_RESOLVED)

            binding = _authority_binding(authority, selector, result.records)
            if binding is not None:
                authority_bindings.append(binding)

            canonical_source_records, composite_records = (
                _canonical_composite_supersedence(result.records, composite_records)
            )
            sections_by_face = _section_labels_by_face(label_result)
            rooms.extend(
                _room_object_from_record(
                    record,
                    viewport_id=None,
                    canonical_wall_ids_by_candidate=canonical_wall_ids_by_candidate,
                    unresolved_wall_candidate_ids=unresolved_wall_candidate_ids,
                    room_label_record=label_records_by_face.get(str(record.face_id)),
                    section_label_records=sections_by_face.get(record.face_id, ()),
                )
                for record in canonical_source_records
            )
            rooms.extend(
                _room_object_from_composite_record(
                    record,
                    viewport_id=None,
                    canonical_wall_ids_by_candidate=canonical_wall_ids_by_candidate,
                    unresolved_wall_candidate_ids=unresolved_wall_candidate_ids,
                )
                for record in composite_records
            )
        else:
            reasons.extend(result.reason_codes)
            unresolved_pages.append(str(page_id))

    # Page-wide ownership can abstain when unrelated reference furniture shares
    # the sheet with a physical drawing. Only for those pages, ask the existing
    # producer-owned viewport wall authority for authenticated floor-plan scopes.
    # No caller-supplied title, bbox, geometry, wall list, or completeness flag
    # enters this fallback.
    if unresolved_pages:
        viewport_wall_producer = (
            PhysicalWallCandidateProducer.from_authenticated_viewports(
                source_visibility_producer,
                page_ids=tuple(unresolved_pages),
            )
        )
        viewport_wall_authority = viewport_wall_producer.authority()
        viewport_published = source_visibility_producer.published_snapshot_for_revision(
            wall_opening_composition.revision_id
        )
        if (
            viewport_published is not None
            and viewport_published.revision.document_id
            == published.revision.document_id
            and viewport_published.revision.revision_id
            == published.revision.revision_id
            and viewport_published.revision.source_sha256
            == published.revision.source_sha256
        ):
            viewport_room_authority = build_source_room_face_authority(
                viewport_wall_authority
            )
            try:
                viewport_label_authority = SourceRoomLabelProducer.from_authorities(
                    source_visibility_producer,
                    viewport_room_authority,
                    page_ids=tuple(unresolved_pages),
                ).authority()
            except Exception:
                viewport_label_authority = None

            for page_id in unresolved_pages:
                # Canonical room geometry is topology authority. Semantic/support
                # plans must not mint or replace physical room faces merely
                # because they contain linework.
                selectors = (
                    viewport_wall_authority.selectors_for_authenticated_viewports(
                        document_id=viewport_published.revision.document_id,
                        revision_id=viewport_published.revision.revision_id,
                        source_sha256=viewport_published.revision.source_sha256,
                        snapshot_id=viewport_published.snapshot.snapshot_id,
                        page_id=page_id,
                        view_type=DrawingViewType.FLOOR_PLAN.value,
                    )
                )
                page_resolved = False
                page_face_universe_complete = True
                page_wall_scope = None
                if viewport_wall_identity_links and canonical_wall_ids_by_candidate is not None:
                    # The same page scope the canonical wall map was keyed from.
                    page_wall_scope = wall_opening_composition.physical_wall_candidate_authority.resolve_scope(
                        PhysicalWallCandidateSelector(
                            document_id=published.revision.document_id,
                            revision_id=published.revision.revision_id,
                            source_sha256=published.revision.source_sha256,
                            snapshot_id=published.snapshot.snapshot_id,
                            page_id=page_id,
                            decision_scope_id=f"wall-source:page-{page_id}",
                        )
                    )
                for wall_selector in selectors:
                    wall_scope = viewport_wall_authority.resolve_scope(wall_selector)
                    if (
                        wall_scope.status is not EvidenceResolutionStatus.CORROBORATED
                        or not wall_scope.records
                    ):
                        reasons.extend(wall_scope.reason_codes)
                        continue

                    room_result = viewport_room_authority.resolve_scope(
                        SourceRoomFaceSelector(
                            document_id=wall_selector.document_id,
                            revision_id=wall_selector.revision_id,
                            source_sha256=wall_selector.source_sha256,
                            snapshot_id=wall_selector.snapshot_id,
                            page_id=wall_selector.page_id,
                            decision_scope_id=wall_selector.decision_scope_id,
                        )
                    )
                    if (
                        room_result.status is not EvidenceResolutionStatus.CORROBORATED
                        or not room_result.scope_complete
                        or not room_result.records
                    ):
                        reasons.extend(room_result.reason_codes)
                        continue

                    label_records_by_face: dict[str, SourceRoomLabelRecord] = {}
                    label_result = None
                    if viewport_label_authority is not None:
                        label_result = viewport_label_authority.resolve_scope(
                            SourceRoomLabelSelector(
                                document_id=wall_selector.document_id,
                                revision_id=wall_selector.revision_id,
                                source_sha256=wall_selector.source_sha256,
                                snapshot_id=wall_selector.snapshot_id,
                                page_id=wall_selector.page_id,
                                decision_scope_id=wall_selector.decision_scope_id,
                            )
                        )
                        label_records_by_face = _unique_source_room_labels_by_face(
                            label_result.records
                        )

                    composite_records = ()
                    if label_result is not None and label_result.split_face_candidates:
                        composite_result = compose_grid_separated_room_faces(
                            wall_scope=wall_scope,
                            room_scope=room_result,
                            label_scope=label_result,
                        )
                        composite_records = composite_result.records
                        if composite_records:
                            reasons.append(
                                LIVE_CANONICAL_ROOM_GRID_COMPOSITE_RESOLVED
                            )

                    room_selector = SourceRoomFaceSelector(
                        document_id=wall_selector.document_id,
                        revision_id=wall_selector.revision_id,
                        source_sha256=wall_selector.source_sha256,
                        snapshot_id=wall_selector.snapshot_id,
                        page_id=wall_selector.page_id,
                        decision_scope_id=wall_selector.decision_scope_id,
                    )
                    binding = _authority_binding(
                        viewport_room_authority,
                        room_selector,
                        room_result.records,
                        viewport_id=(
                            None
                            if wall_scope.viewport_id is None
                            else str(wall_scope.viewport_id)
                        ),
                        viewport_bbox=getattr(wall_scope, "viewport_bbox", None),
                        viewport_view_type=getattr(
                            wall_scope,
                            "viewport_view_type",
                            None,
                        ),
                    )
                    if binding is not None:
                        authority_bindings.append(binding)

                    canonical_source_records, composite_records = (
                        _canonical_composite_supersedence(
                            room_result.records, composite_records
                        )
                    )
                    wall_ids_by_candidate = canonical_wall_ids_by_candidate
                    unresolved_ids = unresolved_wall_candidate_ids
                    wall_links: dict[str, str] = {}
                    if page_wall_scope is not None:
                        wall_links = {
                            viewport_wall: page_wall
                            for viewport_wall, page_wall in _viewport_to_page_wall_candidate_ids(
                                page_wall_scope, wall_scope
                            ).items()
                            if page_wall in canonical_wall_ids_by_candidate
                            and viewport_wall not in canonical_wall_ids_by_candidate
                        }
                    if wall_links:
                        page_unresolved = unresolved_wall_candidate_ids
                        wall_ids_by_candidate = {
                            **canonical_wall_ids_by_candidate,
                            **{v: canonical_wall_ids_by_candidate[w] for v, w in wall_links.items()},
                        }
                        # A link never resolves a wall: an unresolved page wall stays unresolved.
                        unresolved_ids = _normalized_unresolved_wall_ids(page_unresolved | {v for v, w in wall_links.items() if w in page_unresolved})
                    sections_by_face = _section_labels_by_face(label_result)
                    viewport_rooms = [
                        _room_object_from_record(
                            record,
                            viewport_id=wall_scope.viewport_id,
                            canonical_wall_ids_by_candidate=wall_ids_by_candidate,
                            unresolved_wall_candidate_ids=unresolved_ids,
                            room_label_record=label_records_by_face.get(str(record.face_id)),
                            section_label_records=sections_by_face.get(record.face_id, ()),
                        )
                        for record in canonical_source_records
                    ]
                    viewport_rooms.extend(
                        _room_object_from_composite_record(
                            record,
                            viewport_id=wall_scope.viewport_id,
                            canonical_wall_ids_by_candidate=wall_ids_by_candidate,
                            unresolved_wall_candidate_ids=unresolved_ids,
                        )
                        for record in composite_records
                    )
                    rooms.extend(viewport_rooms)
                    used_wall_links.update(
                        ViewportWallIdentityLink(
                            str(page_id), str(wall_selector.decision_scope_id), str(wall_id), wall_links[wall_id]
                        )
                        for room in viewport_rooms
                        if room.canonical_bounding_wall_ids
                        for wall_id in room.bounding_wall_ids
                        if wall_id in wall_links
                    )
                    page_resolved = True
                    if not room_result.face_universe_complete:
                        page_face_universe_complete = False
                        reasons.append(LIVE_CANONICAL_ROOM_FACE_UNIVERSE_PARTIAL)
                    viewport_fallback_used = True

                if page_resolved and str(page_id).isdigit():
                    room_pages.add(int(page_id))
                    if page_face_universe_complete:
                        resolved_pages.add(int(page_id))

    rooms.sort(key=lambda room: (room.page_id, room.canonical_room_id))
    if rooms and len(resolved_pages) == len(wall_opening_composition.page_ids):
        return LiveCanonicalRoomComposition(
            status=EvidenceResolutionStatus.CORROBORATED,
            reason_codes=(
                (LIVE_CANONICAL_ROOM_RESOLVED,)
                if not viewport_fallback_used
                else (
                    LIVE_CANONICAL_ROOM_RESOLVED,
                    LIVE_CANONICAL_ROOM_VIEWPORT_FALLBACK_RESOLVED,
                )
            ),
            rooms=tuple(rooms),
            source_pages=tuple(sorted(room_pages)),
            _room_face_authority_bindings=tuple(authority_bindings),
            viewport_wall_identity_links=tuple(sorted(used_wall_links)),
        )
    if rooms:
        return LiveCanonicalRoomComposition(
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=(
                LIVE_CANONICAL_ROOM_PARTIAL,
                *(
                    (LIVE_CANONICAL_ROOM_VIEWPORT_FALLBACK_RESOLVED,)
                    if viewport_fallback_used
                    else ()
                ),
                *_dedupe(reasons),
            ),
            rooms=tuple(rooms),
            source_pages=tuple(sorted(room_pages)),
            _room_face_authority_bindings=tuple(authority_bindings),
            viewport_wall_identity_links=tuple(sorted(used_wall_links)),
        )
    return LiveCanonicalRoomComposition(
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_codes=(LIVE_CANONICAL_ROOM_UNAVAILABLE, *_dedupe(reasons)),
        rooms=(),
        source_pages=(),
    )


__all__ = [
    "ViewportWallIdentityLink",
    "LIVE_CANONICAL_ROOM_PARTIAL",
    "LIVE_CANONICAL_ROOM_FACE_UNIVERSE_PARTIAL",
    "LIVE_CANONICAL_ROOM_RESOLVED",
    "LIVE_CANONICAL_ROOM_SCHEMA_VERSION",
    "LIVE_CANONICAL_ROOM_UNAVAILABLE",
    "LIVE_CANONICAL_ROOM_VIEWPORT_FALLBACK_RESOLVED",
    "LIVE_CANONICAL_ROOM_GRID_COMPOSITE_RESOLVED",
    "LIVE_PHYSICAL_ROOM_IDENTITY_SCHEMA_VERSION",
    "LiveCanonicalRoomComposition",
    "LiveCanonicalRoomObject",
    "compose_live_canonical_rooms",
]
