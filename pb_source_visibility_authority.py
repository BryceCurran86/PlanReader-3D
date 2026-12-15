"""Producer-owned PDF source-visibility authority for G17 source roots.

This layer is intentionally narrower than physical-opening authority. It proves
only that a native PDF segment is eligible as an authority-visible source
observation. It does not prove opening existence, identity, dimensions, host
binding, physical voids, deductions, or commercial quantities.

Visibility is deliberately conservative:
- clip association unknown -> not authority-visible
- active clips require exact axis-aligned rectangular shape proof from the
  extended PDF drawing path; PyMuPDF scissor alone is never authority
- clipped segments are published only when their full native geometry is
  contained by the proven rectangular clip intersection
- non-rectangular, partially intersecting, or otherwise unresolved clips
  remain fail-closed
- finite, non-degenerate segments with proven no-clip or proven-contained
  rectangular-clip state become native_pdf_visible_segment observations

Raw native observations remain preserved by ``SourceObservationProducer``.
"""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, fields, replace
from copy import deepcopy
import hashlib
import json
import math
from operator import attrgetter, is_
import os
from typing import Any, Mapping, Optional, Sequence

import fitz

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_raster_visible_segment_detector import (
    RASTER_VISIBLE_SEGMENT_DETECTOR_VERSION,
    detect_axis_aligned_raster_segments,
)
from pb_raster_unchanged_band_segments import (
    UNCHANGED_BAND_IDENTITY_VERSION,
    UNCHANGED_BAND_DETECTOR_VERSION,
    detect_unchanged_terminal_band_segments,
    detect_original_one_ended_ink_band_segments,
    ORIGINAL_G17_ONE_END_SOURCE_IDENTITY_VERSION,
    ORIGINAL_G17_ONE_END_SOURCE_DETECTOR_VERSION,
    ORIGINAL_G17_JAMB_PARTIAL_IDENTITY_VERSION,
    ORIGINAL_G17_JAMB_PARTIAL_DETECTOR_VERSION,
    ORIGINAL_G17_EXACT_ONE_END_IDENTITY_VERSION,
    ORIGINAL_G17_EXACT_PARTIAL_IDENTITY_VERSION,
    ORIGINAL_G17_CORE_STRIP_IDENTITY_VERSION,
    OPENING_LOCAL_SOURCE_IDENTITY_VERSIONS,
    band_segment_exactly_observed,
    detect_original_jamb_anchored_ink_segments,
    band_segment_already_observed,
)
from pb_raster_opening_source_primitives import (
    RASTER_OPENING_PRIMITIVE_DETECTOR_VERSION,
    RASTER_LINE_RUN,
    RASTER_THIN_INK_RUN,
    RASTER_WALL_BAND_END,
    RASTER_WALL_BAND_FACE,
    RasterOpeningSourcePrimitive,
    detect_raster_opening_source_primitives,
)
from pb_pdf_text_integrity_authority import (
    NativeTextIntegrityDecision,
    PdfTextIntegrityAuthority,
    PdfTextIntegrityReceipt,
    _PDF_TEXT_AUTHORITY_SEAL,
    build_pdf_text_integrity_receipt,
    classify_native_word_integrity,
    held_page_content,
)
from pb_source_observation_authority import (
    _REGISTERED_STORES_BY_SNAPSHOT,
    get_source_observation_store_for_snapshot,
    _bind_record_to_snapshot,
    _clone_observation,
    _clone_result,
    NativePageImagePlacement,
    OBSERVATION_UNAVAILABLE,
    PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
    PRODUCER_INTEGRITY_FAILURE,
    ObservationSelector,
    ProducerSnapshotRecord,
    PublishedSourceSnapshot,
    SourceDecodeCoverageRecord,
    SourceObservationAuthority,
    SourceObservationAuthorityResult,
    SourceObservationProducer,
    SourceObservationRecord,
    SourceRevisionRecord,
    _content_sha256,
    _record_payload,
    committed_record_is_trusted,
)
from pb_source_run_workers import MISSING, ready_value
from pb_vector_geometry_v130 import extract_native_page, native_word_primitive_ref, _extract_native_page_and_drawings


_obs_set_payload_sha256 = _clone_observation._slot_setters["observation_payload_sha256"]
SOURCE_VISIBILITY_SCHEMA_VERSION = "1.3.0"
NATIVE_PDF_VISIBLE_SEGMENT = "native_pdf_visible_segment"
RASTER_PDF_SEGMENT = "raster_pdf_segment"
RASTER_PDF_VISIBLE_SEGMENT = "raster_pdf_visible_segment"
RASTER_OPENING_PRIMITIVE_SEGMENT = "raster_opening_primitive_segment"
RASTER_OPENING_VISIBLE_PRIMITIVE_KINDS = frozenset(
    (
        RASTER_WALL_BAND_FACE,
        RASTER_WALL_BAND_END,
        RASTER_LINE_RUN,
        RASTER_THIN_INK_RUN,
    )
)
VISIBLE_SEGMENT_ORIGIN_KIND = "producer_visibility_no_active_clip"
RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND = (
    "producer_visibility_exact_rectangular_clip"
)
RASTER_SEGMENT_ORIGIN_KIND = "producer_raster_page_render_segment"
RASTER_VISIBLE_SEGMENT_ORIGIN_KIND = "producer_raster_visibility"
RASTER_OPENING_PRIMITIVE_ORIGIN_KIND = "producer_raster_opening_source_primitive"
RASTER_OPENING_VISIBLE_PRIMITIVE_ORIGIN_KIND = (
    "producer_raster_opening_primitive_visibility"
)
VISIBLE_SOURCE_OBSERVATION_EXISTS = "visible_source_observation_exists"
RASTER_RENDER_DPI = 144
RASTER_OPENING_PRIMITIVE_RENDER_DPI = 300
RASTER_OPENING_PRIMITIVE_IDENTITY_VERSION = "2.0.0"
# Frozen source-identity schema for raster primitives. Detector implementation
# version is provenance only; changing it must not churn physical/source ids
# when the producer-owned detected geometry is unchanged. Keep this value
# stable unless the physical identity contract itself is intentionally migrated.
RASTER_VISIBLE_SEGMENT_IDENTITY_VERSION = "1.0.0"
# Segments detected on the images-only render (opt-in); the ref's render hash is that render's.
RASTER_PICTURE_SEGMENT_IDENTITY_VERSION = "picture-1.0.0"
# Raster detector and native image-region geometry are emitted to four decimal
# page-point precision. One least-significant unit is the only ownership slack.
_RASTER_GEOMETRY_QUANTIZATION_TOLERANCE_PT = 1e-4

VISIBILITY_CLIP_ASSOCIATION_UNKNOWN = "visibility_clip_association_unknown"
VISIBILITY_ACTIVE_CLIP_UNRESOLVED = "visibility_active_clip_unresolved"
VISIBILITY_GEOMETRY_INVALID = "visibility_geometry_invalid"
VISIBILITY_CLIP_STATE_INCONSISTENT = "visibility_clip_state_inconsistent"
VISIBILITY_PROVEN_NO_ACTIVE_CLIP = "visibility_proven_no_active_clip"
VISIBILITY_PROVEN_RECTANGULAR_CLIP = (
    "visibility_proven_rectangular_clip_contains_segment"
)
VISIBILITY_RECTANGULAR_CLIP_EXCLUDES_SEGMENT = (
    "visibility_rectangular_clip_excludes_or_intersects_segment"
)
VISIBILITY_RECEIPT_UNAVAILABLE = "visibility_receipt_unavailable"
VISIBILITY_PARENT_MISMATCH = "visibility_parent_mismatch"


# Per-producer visibility derivation cache bound to one immutable source snapshot.
# Cached values contain only source-derived decisions and never outlive the
# SourceVisibilityProducer run that owns their snapshot/provenance state.
_VISIBILITY_PAGE_CACHE_MAX_PAGES = 24


@dataclass(frozen=True)
class NativePaintFact:
    """What the source itself says about how one native visible segment is painted.

    Authenticated against the source bytes and the visibility receipts (see
    ``SourceVisibilityProducer.native_paint_facts``). It is provenance, not a role: nothing here says whether a line is
    wall, glazing, a frame, an annotation or decoration, and ``asserts_role`` can only be False. Stroke and fill
    opacity are reported as the PDF holds them, so a consumer can tell opaque ink from partially transparent or fully
    transparent paint before it treats any observation as visible structural ink; the opacity of a fill-only path's
    stroke is None because it has no stroke. ``sequence_number`` is
    the PDF's own paint order for the page; ``path_index`` is the drawing path the segment belongs to (the four edges
    of one rectangle share one)."""

    observation_id: str
    source_primitive_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    geometry: tuple[float, float, float, float]
    kind: str
    paint_type: Optional[str]
    stroke_color: Optional[tuple[float, ...]]
    stroke_width: Optional[float]
    stroke_opacity: Optional[float]
    dashes: str
    layer: str
    fill: Optional[tuple[float, ...]]
    fill_opacity: Optional[float]
    path_index: int
    item_index: int
    edge_index: Optional[int]
    sequence_number: int
    clip_bbox: Optional[tuple[float, ...]]
    clip_known: bool
    clip_shape_known: bool
    clip_exact_rect: Optional[tuple[float, ...]]
    asserts_role: bool = False

    def __post_init__(self) -> None:
        if self.asserts_role is not False:
            raise ValueError("a native paint fact asserts no role")

    @property
    def stroke_is_transparent(self) -> bool:
        """The segment is stroked but its stroke is fully transparent (opacity 0): paint that leaves no visible ink."""
        return self.stroke_color is not None and self.stroke_opacity is not None and self.stroke_opacity <= 0.0

    @property
    def stroke_is_partially_transparent(self) -> bool:
        """The segment is stroked with an opacity strictly between 0 and 1: ink that does not fully cover what is under it."""
        return (self.stroke_color is not None and self.stroke_opacity is not None
                and 0.0 < self.stroke_opacity < 1.0)


@dataclass(frozen=True)
class _CachedVisibilityWord:
    raw_text: str
    geometry: tuple[float, ...]
    primitive_ref: str
    decision: Any
    block_no: Any
    line_no: Any
    word_no: Any


@dataclass(frozen=True)
class _CachedVisibleSegment:
    raw_segment_id: str
    geometry: tuple[float, float, float, float]
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class _CachedVisibilityPage:
    words: tuple[_CachedVisibilityWord, ...]
    visible_segments: tuple[_CachedVisibleSegment, ...]


def _native_word_integrity_for_receipt(
    page: fitz.Page,
    word: Mapping[str, Any],
    *,
    source_native_finish_text_shadow: bool,
    source_raster_text_receipt_replay: bool,
) -> Any:
    """Reprove an original raster receipt without hiding newer native failures.

    The optional embedded-symbol proof can turn an old glyph-unverified native
    receipt into a trusted one. Those different receipt bodies have different
    IDs. The replay policy keeps the original native proof stage so downstream
    raster authorities can reissue its historical evidence. Current native
    contradictions, clipping, paint and other failures always veto that path.
    A returned glyph-unverified receipt is NOT text authority: the existing
    independent raster corroboration still has to succeed.
    """
    decision = classify_native_word_integrity(
        page, word,
        **({
            "source_symbol_font_chain_shadow": True,
            "source_raw_no_active_text_clip_shadow": True,
        } if source_native_finish_text_shadow else {}),
    )
    if (
        source_raster_text_receipt_replay
        and decision.trusted is True
        and not decision.reason_codes
    ):
        return classify_native_word_integrity(
            page, word,
            source_raw_no_active_text_clip_shadow=True,
        )
    return decision


def _derive_visibility_page(
    page: fitz.Page,
    *,
    native_page: Optional[Mapping[str, Any]] = None,
    source_native_finish_text_shadow: bool = False,
    source_raster_text_receipt_replay: bool = False,
) -> _CachedVisibilityPage:
    if type(source_native_finish_text_shadow) is not bool:
        raise ValueError("source_finish_text_shadow_requires_explicit_bool")
    if type(source_raster_text_receipt_replay) is not bool:
        raise ValueError("source_raster_receipt_replay_requires_explicit_bool")
    if source_raster_text_receipt_replay and not source_native_finish_text_shadow:
        raise ValueError("source_raster_receipt_replay_requires_native_source_scope")
    native = native_page if native_page is not None else extract_native_page(page)
    words: list[_CachedVisibilityWord] = []
    visible_segments: list[_CachedVisibleSegment] = []
    with held_page_content(page):
        for word in native.get("words") or ():
            raw_text = str(word.get("text") or "")
            geometry = tuple(float(value) for value in (word.get("bbox") or ()))
            words.append(
                _CachedVisibilityWord(
                    raw_text=raw_text,
                    geometry=geometry,
                    primitive_ref=native_word_primitive_ref(word),
                    decision=_native_word_integrity_for_receipt(
                        page, word,
                        source_native_finish_text_shadow=source_native_finish_text_shadow,
                        source_raster_text_receipt_replay=source_raster_text_receipt_replay,
                    ),
                    block_no=word.get("block_no"),
                    line_no=word.get("line_no"),
                    word_no=word.get("word_no"),
                )
            )
    for segment in native.get("segments") or ():
        decision = classify_native_segment_visibility(segment)
        if not decision.visible:
            continue
        raw_segment_id = str(segment.get("id") or "").strip()
        if not raw_segment_id:
            continue
        visible_segments.append(
            _CachedVisibleSegment(
                raw_segment_id=raw_segment_id,
                geometry=tuple(float(value) for value in decision.geometry),
                reason_codes=tuple(decision.reason_codes),
            )
        )
    return _CachedVisibilityPage(
        words=tuple(words),
        visible_segments=tuple(visible_segments),
    )


def _checkpoint_source_visibility_page(
    page: fitz.Page, *, source_sha256: str, native_page: Mapping[str, Any],
    source_native_finish_text_shadow: bool = False,
    source_raster_text_receipt_replay: bool = False, require_cached: bool = False,
) -> _CachedVisibilityPage:
    """Retain completed producer-owned page classification in an owner-private run.

    The pinned application, authenticated PDF bytes, exact page and text policy
    bind the local receipt. This contains only source classification values,
    never live authority objects, source snapshots or signed measurements.
    Ingestion below must still construct and bind all parent/child observations
    and integrity receipts through the normal producer path.
    """
    from pb_owner_native_page_checkpoint import cached_geometry_stage

    policy = (source_sha256, int(page.number) + 1,
              source_native_finish_text_shadow, source_raster_text_receipt_replay)

    def classify(native):
        derived = _derive_visibility_page(
            page, native_page=native,
            source_native_finish_text_shadow=source_native_finish_text_shadow,
            source_raster_text_receipt_replay=source_raster_text_receipt_replay,
        )
        return (
            tuple((w.raw_text, w.geometry, w.primitive_ref,
                   tuple(getattr(w.decision, field.name) for field in fields(NativeTextIntegrityDecision)),
                   w.block_no, w.line_no, w.word_no) for w in derived.words),
            tuple((v.raw_segment_id, v.geometry, v.reason_codes) for v in derived.visible_segments),
        )

    def compute():
        if require_cached:
            raise ValueError("source visibility checkpoint was not persisted")
        native_words = native_page.get("words") or ()
        if len(native_words) <= 128:
            return classify(native_page)
        # Long CAD sheets must save progress inside a page. Text visibility is
        # independently source-proved for each word against this same PDF page;
        # the immutable page model is still reused within each worker. Retain
        # exact extraction order and never mint a partial visibility snapshot.
        words = []
        for start in range(0, len(native_words), 128):
            stop = min(start + 128, len(native_words))
            batch, _ = cached_geometry_stage(
                "native-source-visibility-chunk", (*policy, "words", len(native_words), start, stop),
                lambda: classify({"words": native_words[start:stop], "segments": ()}),
            )
            if len(batch) != stop - start:
                raise ValueError("source visibility checkpoint word count mismatch")
            words.extend(batch)
        _, segments = cached_geometry_stage(
            "native-source-visibility-chunk", (*policy, "segments", len(native_page.get("segments") or ())),
            lambda: classify({"words": (), "segments": native_page.get("segments") or ()}),
        )
        return tuple(words), segments

    words, segments = cached_geometry_stage(
        "native-source-visibility", policy, compute,
    )
    return _CachedVisibilityPage(
        words=tuple(_CachedVisibilityWord(text, geom, ref, NativeTextIntegrityDecision(*decision),
                                          block, line, word)
                    for text, geom, ref, decision, block, line, word in words),
        visible_segments=tuple(_CachedVisibleSegment(*segment) for segment in segments),
    )


# Structural in-process construction seal. This is not a security boundary
# against equal-privilege Python code; it prevents ordinary caller-provided
# receipt maps from self-certifying visibility through the public constructor.
_VISIBILITY_AUTHORITY_SEAL = object()


@dataclass(frozen=True)
class NativeSegmentVisibilityDecision:
    visible: bool
    geometry: tuple[float, float, float, float]
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class RasterSegmentVisibilityReceipt:
    parent_observation_id: str
    page_parent_observation_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    source_partition_id: str
    image_sha256: str
    dpi: int
    pixel_geometry: tuple[float, float, float, float]
    geometry: tuple[float, float, float, float]
    detector_version: str = RASTER_VISIBLE_SEGMENT_DETECTOR_VERSION
    visibility_render_sha256: Optional[str] = None


@dataclass(frozen=True)
class RasterOpeningPrimitiveVisibilityReceipt:
    parent_observation_id: str
    page_parent_observation_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    source_partition_id: str
    render_sha256: str
    primitive_kind: str
    dpi: int
    pixel_geometry: tuple[float, float, float, float]
    geometry: tuple[float, float, float, float]
    detector_version: str = RASTER_OPENING_PRIMITIVE_DETECTOR_VERSION


class _ChangeCountedReceipts(dict):
    """A receipt table that counts every write made through it.

    A reader that saw the same table and the same count knows no receipt was added, replaced or removed since,
    without comparing them all. Reads are unchanged.
    """

    changes = 0

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.page_filters: dict = {}

    def __setitem__(self, key, value) -> None:
        self.changes += 1
        super().__setitem__(key, value)

    def __delitem__(self, key) -> None:
        self.changes += 1
        super().__delitem__(key)

    def pop(self, *args):
        self.changes += 1
        return super().pop(*args)

    def popitem(self):
        self.changes += 1
        return super().popitem()

    def clear(self) -> None:
        self.changes += 1
        super().clear()

    def update(self, *args, **kwargs) -> None:
        self.changes += 1
        super().update(*args, **kwargs)

    def setdefault(self, key, default=None):
        self.changes += 1
        return super().setdefault(key, default)

    def __ior__(self, other):
        self.changes += 1
        super().update(other)
        return self


@dataclass(frozen=True)
class PublishedVisibleSourceSnapshot:
    revision: SourceRevisionRecord
    coverage: SourceDecodeCoverageRecord
    snapshot: ProducerSnapshotRecord
    base_source_snapshot_id: str
    visible_observation_ids: tuple[str, ...]
    text_observation_ids: tuple[str, ...] = ()
    ocr_tag_observation_ids: tuple[str, ...] = ()
    raster_opening_primitive_observation_ids: tuple[str, ...] = ()
    schema_version: str = SOURCE_VISIBILITY_SCHEMA_VERSION


def _segment_geometry(segment: Mapping[str, object]) -> tuple[float, float, float, float]:
    try:
        geometry = (
            float(segment["x1"]),
            float(segment["y1"]),
            float(segment["x2"]),
            float(segment["y2"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(VISIBILITY_GEOMETRY_INVALID) from exc
    if not all(math.isfinite(value) for value in geometry):
        raise ValueError(VISIBILITY_GEOMETRY_INVALID)
    if math.hypot(geometry[2] - geometry[0], geometry[3] - geometry[1]) < 0.5:
        raise ValueError(VISIBILITY_GEOMETRY_INVALID)
    return geometry


def _finite_rect(
    value: object,
) -> Optional[tuple[float, float, float, float]]:
    if value is None:
        return None
    try:
        x0, y0, x1, y1 = (float(item) for item in value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(item) for item in (x0, y0, x1, y1)):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def _exact_clip_rect(
    segment: Mapping[str, object],
) -> Optional[tuple[float, float, float, float]]:
    return _finite_rect(segment.get("clip_exact_rect"))


def _geometry_fully_inside_rect(
    geometry: tuple[float, float, float, float],
    rect: tuple[float, float, float, float],
    *,
    tolerance: float = 1e-6,
) -> bool:
    x0, y0, x1, y1 = rect
    for x, y in ((geometry[0], geometry[1]), (geometry[2], geometry[3])):
        if (
            x < x0 - tolerance
            or x > x1 + tolerance
            or y < y0 - tolerance
            or y > y1 + tolerance
        ):
            return False
    return True


def _rect_fully_inside_rect(
    inner: tuple[float, float, float, float],
    outer: tuple[float, float, float, float],
    *,
    tolerance: float = 1e-6,
) -> bool:
    return (
        inner[0] >= outer[0] - tolerance
        and inner[1] >= outer[1] - tolerance
        and inner[2] <= outer[2] + tolerance
        and inner[3] <= outer[3] + tolerance
    )


def classify_native_segment_visibility(
    segment: Mapping[str, object],
) -> NativeSegmentVisibilityDecision:
    """Return the authority-visibility decision for one native segment.

    An active clip becomes positive only when the vector extractor has
    independently proven the actual clip path is an axis-aligned rectangle and
    the full segment lies inside the exact rectangular intersection. scissor
    remains diagnostic and is never accepted as clip-shape proof.
    """

    try:
        geometry = _segment_geometry(segment)
    except ValueError:
        return NativeSegmentVisibilityDecision(
            visible=False,
            geometry=(0.0, 0.0, 0.0, 0.0),
            reason_codes=(VISIBILITY_GEOMETRY_INVALID,),
        )

    clip_known = segment.get("clip_known") is True
    clip_present = segment.get("clip_present") is True
    clip = segment.get("clip")

    if not clip_known:
        return NativeSegmentVisibilityDecision(
            visible=False,
            geometry=geometry,
            reason_codes=(VISIBILITY_CLIP_ASSOCIATION_UNKNOWN,),
        )
    if clip_present:
        if segment.get("clip_shape_known") is not True:
            return NativeSegmentVisibilityDecision(
                visible=False,
                geometry=geometry,
                reason_codes=(VISIBILITY_ACTIVE_CLIP_UNRESOLVED,),
            )
        exact_rect = _exact_clip_rect(segment)
        if exact_rect is None:
            return NativeSegmentVisibilityDecision(
                visible=False,
                geometry=geometry,
                reason_codes=(VISIBILITY_CLIP_STATE_INCONSISTENT,),
            )

        # PyMuPDF's diagnostic scissor is never clip-shape authority. When
        # present, it may only veto the independently proven exact rectangle:
        # malformed scissor data, or a scissor that cannot contain the exact
        # clip intersection, is contradictory producer evidence and fails
        # closed. A missing scissor does not weaken the source-owned exact-path
        # proof and therefore is not itself a contradiction.
        if clip is not None:
            diagnostic_clip = _finite_rect(clip)
            if diagnostic_clip is None or not _rect_fully_inside_rect(
                exact_rect,
                diagnostic_clip,
            ):
                return NativeSegmentVisibilityDecision(
                    visible=False,
                    geometry=geometry,
                    reason_codes=(VISIBILITY_CLIP_STATE_INCONSISTENT,),
                )

        if not _geometry_fully_inside_rect(geometry, exact_rect):
            return NativeSegmentVisibilityDecision(
                visible=False,
                geometry=geometry,
                reason_codes=(VISIBILITY_RECTANGULAR_CLIP_EXCLUDES_SEGMENT,),
            )
        return NativeSegmentVisibilityDecision(
            visible=True,
            geometry=geometry,
            reason_codes=(VISIBILITY_PROVEN_RECTANGULAR_CLIP,),
        )
    if clip is not None:
        return NativeSegmentVisibilityDecision(
            visible=False,
            geometry=geometry,
            reason_codes=(VISIBILITY_CLIP_STATE_INCONSISTENT,),
        )
    return NativeSegmentVisibilityDecision(
        visible=True,
        geometry=geometry,
        reason_codes=(VISIBILITY_PROVEN_NO_ACTIVE_CLIP,),
    )


def _native_parent_observation_id(
    *,
    document_id: str,
    revision_id: str,
    page_id: str,
    partition_id: str,
    primitive_ref: str,
    geometry: Sequence[float],
) -> str:
    identity = {
        "document_id": document_id,
        "revision_id": revision_id,
        "partition_id": partition_id,
        "page_id": page_id,
        "kind": "native_pdf_segment",
        "primitive_ref": primitive_ref,
        "raw_text": "",
        "geometry": tuple(float(value) for value in geometry),
    }
    return stable_contract_id("source_observation", identity, digest_chars=32)


def _native_word_observation_id(
    *,
    document_id: str,
    revision_id: str,
    page_id: str,
    partition_id: str,
    primitive_ref: str,
    raw_text: str,
    geometry: Sequence[float],
) -> str:
    identity = {
        "document_id": document_id,
        "revision_id": revision_id,
        "partition_id": partition_id,
        "page_id": page_id,
        "kind": "native_pdf_word",
        "primitive_ref": primitive_ref,
        "raw_text": raw_text,
        "geometry": tuple(float(value) for value in geometry),
    }
    return stable_contract_id("source_observation", identity, digest_chars=32)


def _visible_observation_id(
    *,
    document_id: str,
    revision_id: str,
    page_id: str,
    partition_id: str,
    primitive_ref: str,
    parent_observation_id: str,
    geometry: Sequence[float],
    origin_kind: str = VISIBLE_SEGMENT_ORIGIN_KIND,
) -> str:
    payload = {
        "document_id": document_id,
        "revision_id": revision_id,
        "page_id": page_id,
        "partition_id": partition_id,
        "kind": NATIVE_PDF_VISIBLE_SEGMENT,
        "primitive_ref": primitive_ref,
        "origin_kind": origin_kind,
        "parents": (parent_observation_id,),
        "raw_text": "",
        "geometry": tuple(float(value) for value in geometry),
    }
    return stable_contract_id("source_observation", payload, digest_chars=32)


def _native_visible_alias(
    parent: SourceObservationRecord,
    snapshot: ProducerSnapshotRecord,
    visible_id: str,
    origin_kind: str,
) -> SourceObservationRecord:
    """One visible reading of a native line, sharing that line's geometry.

    The returned record is a read view. It is not a second stored geometry.
    """

    if origin_kind not in (
        VISIBLE_SEGMENT_ORIGIN_KIND,
        RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND,
    ):
        raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
    view = _clone_observation(
        parent,
        observation_id=str(visible_id),
        snapshot_id=snapshot.snapshot_id,
        producer_generation=snapshot.producer_generation,
        observation_kind=NATIVE_PDF_VISIBLE_SEGMENT,
        source_primitive_ref=f"visible:{parent.source_primitive_ref}",
        origin_kind=origin_kind,
        derivation_parent_ids=(parent.observation_id,),
        raw_text="",
        viewport_id=None,
        observation_payload_sha256="",
    )
    _obs_set_payload_sha256(view, _native_alias_hashes(parent, view.observation_id, origin_kind, view)[1])
    return view


# The two hashes of a visible reading are pure functions of these parent fields, the visible id and the origin kind.
_NATIVE_ALIAS_PARENT_FIELDS = attrgetter(
    "document_id", "revision_id", "source_sha256", "page_id", "source_partition_id", "source_primitive_ref",
    "observation_id", "geometry", "producer_method", "producer_version",
)
_NATIVE_ALIAS_HASHES: dict[str, list] = {}
_NATIVE_ALIAS_HASHES_MAX = 524288


def _native_alias_hashes(
    parent: SourceObservationRecord, visible_id: str, origin_kind: str, view: SourceObservationRecord | None = None,
) -> tuple[bool, str]:
    """Whether the visible id is the one issued for ``parent``, and the payload hash of ``view`` of it.

    Each visible line is resolved several times per page. A hash is reused only while every parent field it was
    computed from is still the very same object, so a replaced or edited record is hashed again."""

    fields = _NATIVE_ALIAS_PARENT_FIELDS(parent)
    known = _NATIVE_ALIAS_HASHES.get(visible_id)
    if known is None or known[0] != origin_kind or not all(map(is_, known[1], fields)):
        known = [origin_kind, fields, None, None]
        if type(parent.geometry) is tuple:
            if len(_NATIVE_ALIAS_HASHES) >= _NATIVE_ALIAS_HASHES_MAX:
                _NATIVE_ALIAS_HASHES.clear()
            _NATIVE_ALIAS_HASHES[visible_id] = known
    if view is None:
        if known[2] is None:
            known[2] = visible_id == _visible_observation_id(
                document_id=parent.document_id,
                revision_id=parent.revision_id,
                page_id=parent.page_id,
                partition_id=parent.source_partition_id,
                primitive_ref=f"visible:{parent.source_primitive_ref}",
                parent_observation_id=parent.observation_id,
                geometry=parent.geometry,
                origin_kind=origin_kind,
            )
    elif known[3] is None:
        known[3] = _content_sha256(_record_payload(view))
    return known[2], known[3]


def _native_visible_alias_identity_holds(
    parent: SourceObservationRecord,
    visible_id: str,
    origin_kind: str,
) -> bool:
    """True when ``visible_id`` is the id this native record's visible line was issued under.

    A visible id hashes the line's document, revision, page, partition, parent id, geometry and origin kind. The view
    is built from the parent, so comparing view fields with the parent proves nothing; recomputing the id does: a
    receipt re-pointed at a different native record, or a parent whose geometry was replaced, yields another id.
    """

    try:
        return _native_alias_hashes(parent, str(visible_id), origin_kind)[0]
    except (TypeError, ValueError):
        return False


def _canonical_raster_geometry(
    geometry: Sequence[float],
) -> tuple[float, float, float, float]:
    if len(geometry) != 4:
        raise ValueError(VISIBILITY_GEOMETRY_INVALID)
    values = tuple(round(float(value), 6) for value in geometry)
    if not all(math.isfinite(value) for value in values):
        raise ValueError(VISIBILITY_GEOMETRY_INVALID)
    first = (values[0], values[1])
    second = (values[2], values[3])
    if second < first:
        first, second = second, first
    if first == second:
        raise ValueError(VISIBILITY_GEOMETRY_INVALID)
    return (first[0], first[1], second[0], second[1])


def _raster_segment_observation_id(
    *,
    document_id: str,
    revision_id: str,
    page_id: str,
    partition_id: str,
    image_sha256: str,
    identity_version: str,
    pixel_geometry: Sequence[float],
    geometry: Sequence[float],
    index: int,
    visibility_render_sha256: Optional[str] = None,
) -> str:
    """Stable raster source identity with detector version kept as provenance.

    The payload deliberately preserves the historical v1 identity shape so
    current source ids do not migrate. ``identity_version`` is frozen by this
    module; the live detector version is retained separately in the visibility
    receipt. Canonical producer ordering below keeps ``index`` stable whenever
    the detected geometry set is unchanged.
    """
    payload = {
        "document_id": document_id,
        "revision_id": revision_id,
        "page_id": page_id,
        "partition_id": partition_id,
        "kind": RASTER_PDF_SEGMENT,
        "image_sha256": image_sha256,
        "detector_version": str(identity_version),
        "pixel_geometry": tuple(float(v) for v in pixel_geometry),
        "geometry": tuple(float(v) for v in geometry),
        "index": int(index),
    }
    if visibility_render_sha256 is not None:
        payload['visibility_render_sha256'] = visibility_render_sha256
    return stable_contract_id("source_observation", payload, digest_chars=32)


_HEX_DIGIT_SET = frozenset('0123456789abcdef')
_RASTER_RECEIPT_MATCH_CACHE: dict = {}
_RASTER_RECEIPT_MATCH_CACHE_MAX = 65536


def _raster_segment_receipt_matches_parent(
    receipt: RasterSegmentVisibilityReceipt, parent: SourceObservationRecord,
) -> bool:
    """Memoize the pure receipt/parent binding check on every value it reads.

    The check is a deterministic function of the receipt fields and the parent
    primitive ref / observation id below plus the module constants. The key
    holds all of those values (never object identity), so a replaced or
    altered receipt or record always misses and is fully re-verified. Anything
    unhashable falls back to the uncached check.
    """
    try:
        key = (
            receipt.dpi, receipt.visibility_render_sha256, receipt.image_sha256,
            receipt.pixel_geometry, receipt.geometry, receipt.document_id,
            receipt.revision_id, receipt.page_id, receipt.source_partition_id,
            parent.source_primitive_ref, parent.observation_id,
            RASTER_RENDER_DPI, RASTER_OPENING_PRIMITIVE_RENDER_DPI,
            RASTER_VISIBLE_SEGMENT_IDENTITY_VERSION,
            id(OPENING_LOCAL_SOURCE_IDENTITY_VERSIONS),
        )
        cached = _RASTER_RECEIPT_MATCH_CACHE.get(key)
    except (TypeError, AttributeError):
        return _raster_segment_receipt_matches_parent_uncached(receipt, parent)
    if cached is not None:
        return cached
    result = _raster_segment_receipt_matches_parent_uncached(receipt, parent)
    if len(_RASTER_RECEIPT_MATCH_CACHE) >= _RASTER_RECEIPT_MATCH_CACHE_MAX:
        _RASTER_RECEIPT_MATCH_CACHE.clear()
    _RASTER_RECEIPT_MATCH_CACHE[key] = result
    return result


def _raster_segment_receipt_matches_parent_uncached(
    receipt: RasterSegmentVisibilityReceipt, parent: SourceObservationRecord,
) -> bool:
    """Bind registration facts to the authenticated immutable source parent.

    Detector version remains provenance; the historical identity version is
    fixed independently. A replaced receipt cannot change pixel geometry,
    render identity or DPI while borrowing an already verified source record.
    """
    try:
        parts = str(parent.source_primitive_ref).split(":")
        if len(parts) == 4:
            prefix, render_sha, identity_version, index = parts
            if (receipt.dpi != RASTER_RENDER_DPI
                    or identity_version not in (RASTER_VISIBLE_SEGMENT_IDENTITY_VERSION,
                                               RASTER_PICTURE_SEGMENT_IDENTITY_VERSION)
                    or receipt.visibility_render_sha256 is not None):
                return False
        elif len(parts) == 5:
            prefix, render_sha, identity_version, full_sha, index = parts
            if (receipt.dpi != RASTER_OPENING_PRIMITIVE_RENDER_DPI
                    or identity_version not in OPENING_LOCAL_SOURCE_IDENTITY_VERSIONS
                    or full_sha != receipt.visibility_render_sha256
                    or len(full_sha) != 64
                    or not _HEX_DIGIT_SET.issuperset(full_sha)):
                return False
        else:
            return False
        if (prefix != "raster_segment" or render_sha != receipt.image_sha256
                or len(render_sha) != 64
                or not _HEX_DIGIT_SET.issuperset(render_sha)
                or str(int(index)) != index or int(index) < 0):
            return False
        expected_geometry = tuple(round(float(value) * 72.0 / receipt.dpi, 6)
                                  for value in receipt.pixel_geometry)
        if expected_geometry != tuple(receipt.geometry):
            return False
        expected_id = _raster_segment_observation_id(
            document_id=receipt.document_id, revision_id=receipt.revision_id,
            page_id=receipt.page_id, partition_id=receipt.source_partition_id,
            image_sha256=receipt.image_sha256, identity_version=identity_version,
            pixel_geometry=receipt.pixel_geometry, geometry=receipt.geometry,
            index=int(index),
            visibility_render_sha256=receipt.visibility_render_sha256,
        )
        return expected_id == parent.observation_id
    except (TypeError, ValueError, OverflowError, ZeroDivisionError):
        return False


def _unchanged_segment_inside_flank(segment, flank, *, dpi):
    axis, (x0, y0, x1, y1) = flank
    if axis != segment.orientation:
        return False
    a, b, c, d = segment.geometry_pt
    tol = 72.0 / dpi
    if axis == 'horizontal':
        return (a >= x0 - tol and c <= x1 + tol and y0 <= b <= y1
                and (abs(a-x0) <= tol or abs(c-x1) <= tol))
    return (b >= y0 - tol and d <= y1 + tol and x0 <= a <= x1
            and (abs(b-y0) <= tol or abs(d-y1) <= tol))


def _axis_aligned_geometry_fully_covered_by_rect_union(
    geometry: Sequence[float],
    rects: Sequence[Sequence[float]],
    *,
    tolerance: float = _RASTER_GEOMETRY_QUANTIZATION_TOLERANCE_PT,
) -> bool:
    """Prove an axis-aligned segment is fully covered by source image regions.

    A midpoint hit is not source ownership: rendered vector annotation can cross
    a raster image and share its midpoint. Coverage may span multiple adjacent
    image tiles, which is common for tiled raster plan sheets.
    """
    x0, y0, x1, y1 = _canonical_raster_geometry(geometry)
    horizontal = abs(y1 - y0) <= tolerance
    vertical = abs(x1 - x0) <= tolerance
    if not horizontal and not vertical:
        return False

    if horizontal:
        start, end, fixed = x0, x1, (y0 + y1) / 2.0
    else:
        start, end, fixed = y0, y1, (x0 + x1) / 2.0

    covered: list[tuple[float, float]] = []
    for raw_rect in rects:
        rect = _finite_rect(raw_rect)
        if rect is None:
            continue
        rx0, ry0, rx1, ry1 = rect
        if horizontal:
            if not (ry0 - tolerance <= fixed <= ry1 + tolerance):
                continue
            first, second = max(start, rx0), min(end, rx1)
        else:
            if not (rx0 - tolerance <= fixed <= rx1 + tolerance):
                continue
            first, second = max(start, ry0), min(end, ry1)
        if second + tolerance >= first:
            covered.append((first, second))

    if not covered:
        return False
    covered.sort()
    cursor = start
    for first, second in covered:
        if first > cursor + tolerance:
            return False
        cursor = max(cursor, second)
        if cursor >= end - tolerance:
            return True
    return cursor >= end - tolerance


def _raster_visible_observation_id(
    *,
    document_id: str,
    revision_id: str,
    page_id: str,
    partition_id: str,
    parent_observation_id: str,
    geometry: Sequence[float],
) -> str:
    payload = {
        "document_id": document_id,
        "revision_id": revision_id,
        "page_id": page_id,
        "partition_id": partition_id,
        "kind": RASTER_PDF_VISIBLE_SEGMENT,
        "origin_kind": RASTER_VISIBLE_SEGMENT_ORIGIN_KIND,
        "parents": (parent_observation_id,),
        "geometry": tuple(float(v) for v in geometry),
    }
    return stable_contract_id("source_observation", payload, digest_chars=32)


def _raster_opening_primitive_observation_id(
    *,
    document_id: str,
    revision_id: str,
    page_id: str,
    partition_id: str,
    primitive: RasterOpeningSourcePrimitive,
) -> str:
    payload = {
        "document_id": document_id,
        "revision_id": revision_id,
        "page_id": page_id,
        "partition_id": partition_id,
        "kind": RASTER_OPENING_PRIMITIVE_SEGMENT,
        "identity_version": RASTER_OPENING_PRIMITIVE_IDENTITY_VERSION,
        "primitive_kind": primitive.primitive_kind,
        "geometry": tuple(float(value) for value in primitive.geometry_pt),
    }
    return stable_contract_id("source_observation", payload, digest_chars=32)


def _raster_opening_visible_primitive_id(
    *,
    document_id: str,
    revision_id: str,
    page_id: str,
    partition_id: str,
    parent_observation_id: str,
    primitive: RasterOpeningSourcePrimitive,
) -> str:
    payload = {
        "document_id": document_id,
        "revision_id": revision_id,
        "page_id": page_id,
        "partition_id": partition_id,
        "kind": primitive.primitive_kind,
        "origin_kind": RASTER_OPENING_VISIBLE_PRIMITIVE_ORIGIN_KIND,
        "parents": (parent_observation_id,),
        "primitive_kind": primitive.primitive_kind,
        "geometry": tuple(float(value) for value in primitive.geometry_pt),
    }
    return stable_contract_id("source_observation", payload, digest_chars=32)


def _raster_opening_receipt_matches_parent(
    receipt: RasterOpeningPrimitiveVisibilityReceipt,
    parent: SourceObservationRecord,
    observation: SourceObservationRecord,
) -> bool:
    """Bind original render and pixel registration to immutable opening IDs.

    Opening and ordinary W4 raster primitives have distinct source namespaces.
    Checking the page and PDF geometry alone must not let a replaced receipt
    borrow a different render, DPI or pixel interval for the same source parent.
    No rendering, source mutation or new geometry is performed by this reader.
    """
    try:
        prefix, render_sha, version, kind, index = parent.source_primitive_ref.split(":")
        if (prefix != "raster_opening_primitive"
                or version != RASTER_OPENING_PRIMITIVE_IDENTITY_VERSION
                or kind != receipt.primitive_kind
                or kind not in RASTER_OPENING_VISIBLE_PRIMITIVE_KINDS
                or render_sha != receipt.render_sha256
                or len(render_sha) != 64
                or any(c not in "0123456789abcdef" for c in render_sha)
                or str(int(index)) != index or int(index) < 0
                or type(receipt.dpi) is not int
                or receipt.dpi != RASTER_OPENING_PRIMITIVE_RENDER_DPI
                or type(receipt.pixel_geometry) is not tuple
                or len(receipt.pixel_geometry) != 4
                or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0
                       for v in receipt.pixel_geometry)):
            return False
        # Source band edges have integer pixel coordinates; thin-run centres
        # may be half pixels. Sub-lattice perturbations cannot borrow the
        # rounded six-decimal PDF geometry of an authentic source interval.
        if any(not (float(v) * 2.0).is_integer() for v in receipt.pixel_geometry):
            return False
        registered = tuple(round(v * 72.0 / receipt.dpi, 6)
                           for v in receipt.pixel_geometry)
        if registered != tuple(receipt.geometry) or registered != tuple(parent.geometry):
            return False
        x1, y1, x2, y2 = registered
        if not ((x1 == x2 and y1 != y2) or (y1 == y2 and x1 != x2)):
            return False
        primitive = RasterOpeningSourcePrimitive(kind, receipt.pixel_geometry, registered)
        args = dict(document_id=receipt.document_id, revision_id=receipt.revision_id,
                    page_id=receipt.page_id, partition_id=receipt.source_partition_id,
                    primitive=primitive)
        return (
            _raster_opening_primitive_observation_id(**args) == parent.observation_id
            and _raster_opening_visible_primitive_id(
                **args, parent_observation_id=parent.observation_id,
            ) == observation.observation_id
        )
    except (AttributeError, TypeError, ValueError, OverflowError, ZeroDivisionError):
        return False


def _native_dimension_component_inputs_fingerprint(*, segments, words) -> str:
    """Exact original-source canonical SHA cache key without cloning JSON trees.

    The producer has already authenticated the native scalar geometry/text
    receipts before reaching this internal cache. For primitive dictionaries
    and tuples, direct strict JSON encoding is byte-identical to the original
    canonical_contract_json(_plain(payload)) computation. Every source input
    value still participates in SHA-256; no observational proof is cached.
    """
    payload = {
        'segments': tuple(sorted(segments.items())),
        'words': tuple(sorted(
            (w['id'], w['text'], tuple(w['bbox']), tuple(w['axis']))
            for w in words
        )),
    }
    canonical_bytes = json.dumps(
        payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
        allow_nan=False,
    ).encode('utf-8')
    return 'native_dimension_component_inputs_' + hashlib.sha256(
        canonical_bytes
    ).hexdigest()[:20]


def _source_attested_overprint_word_glyphs(*, page, receipt, font_key, spans):
    """One logical glyph run from source-authenticated complementary paints.

    The outer producer already authenticates immutable source bytes. Recheck
    receipt sequence ownership and embedded font here. Keep every foreign span
    in BOTH glyph checks; exclude only the attested opposite source paint.
    Generic word_glyphs ambiguity rules remain unchanged.
    """
    from pb_font_glyph_mapping_corroboration_shadow import word_glyphs
    from pb_pdf_text_integrity_authority import _matching_trace_spans
    from pb_source_glyph_ledger_text_trust import is_glyph_only_untrusted

    if not is_glyph_only_untrusted(receipt):
        return None
    try:
        if (type(page) is not fitz.Page
                or str(page.number + 1) != receipt.page_id
                or type(font_key) is not str or len(font_key) != 64
                or receipt.font_xref is None):
            return None
        program = page.parent.extract_font(int(receipt.font_xref))[3]
        if not program or hashlib.sha256(program).hexdigest() != font_key:
            return None
        owned, _text, reasons = _matching_trace_spans(
            page, {"text": receipt.raw_text, "bbox": receipt.geometry})
        expected = tuple(receipt.trace_sequence_numbers)
        actual = tuple(span.get("seqno") for span in owned)
        if (reasons or len(owned) < 2 or len(set(actual)) != len(actual)
                or any(type(seq) is not int or seq < 0 for seq in actual)
                or tuple(sorted(actual)) != tuple(sorted(expected))):
            return None
        # Match each newly source-resolved span to EXACTLY one cached span.
        # No seqno-only exclusion may conceal another span carrying that ID.
        matched = []
        for owner in owned:
            matches = [span for span in spans if span == owner]
            if len(matches) != 1:
                return None
            matched.append(matches[0])
        fills = {id(span) for span in matched if span.get("type") == 0}
        strokes = {id(span) for span in matched if span.get("type") == 1}
        if (not fills or len(fills) != len(strokes)
                or len(fills) + len(strokes) != len(matched)):
            return None
        args = (receipt.parent_observation_id, receipt.raw_text,
                font_key, receipt.geometry)
        fill_run = word_glyphs(*args, tuple(span for span in spans if id(span) not in strokes))
        stroke_run = word_glyphs(*args, tuple(span for span in spans if id(span) not in fills))
        return fill_run if fill_run is not None and fill_run == stroke_run else None
    except (AttributeError, TypeError, ValueError, RuntimeError, IndexError, KeyError):
        return None


_IMMUTABLE_EVIDENCE_SCALARS = frozenset((str, int, float, bool, bytes, type(None)))


def _clone_evidence_value(value: Any) -> Any:
    vtype = type(value)
    if vtype in _IMMUTABLE_EVIDENCE_SCALARS:
        return value
    if vtype is tuple:
        for item in value:
            if type(item) not in _IMMUTABLE_EVIDENCE_SCALARS:
                return tuple(_clone_evidence_value(elem) for elem in value)
        return value
    if vtype is dict:
        return {k: _clone_evidence_value(v) for k, v in value.items()}
    if vtype is list:
        return [_clone_evidence_value(item) for item in value]
    if vtype is set:
        return {_clone_evidence_value(item) for item in value}
    return deepcopy(value)


def _clone_evidence_atoms(atoms: tuple[Any, ...]) -> tuple[Any, ...]:
    """Return defensive clones of cached frozen EvidenceAtom tuples without deepcopy overhead."""
    if not atoms:
        return ()
    new_instance = object.__new__
    set_attribute = object.__setattr__
    cloned_items = []
    for atom in atoms:
        state = getattr(atom, "__dict__", None)
        if state is None:
            cloned_items.append(deepcopy(atom))
            continue
        cloned = new_instance(type(atom))
        copied_state = state.copy()
        meta = copied_state.get("metadata")
        if type(meta) is dict:
            copied_state["metadata"] = {k: _clone_evidence_value(v) for k, v in meta.items()}
        elif meta is not None:
            copied_state["metadata"] = _clone_evidence_value(meta)
        set_attribute(cloned, "__dict__", copied_state)
        cloned_items.append(cloned)
    return tuple(cloned_items)


class SourceVisibilityProducer:
    """Trusted producer wrapper that mints visibility receipts from PDF bytes.

    The underlying generic ``SourceObservationProducer`` is deliberately not
    exposed. Ordinary consumers receive read-only producer-owned authorities.
    """

    def __init__(self, *, producer_method: str, producer_version: str,
                 raster_paired_outer_faces_shadow: bool = False,
                 exact_g17_nomination_shadow: bool = False,
                 source_native_finish_text_shadow: bool = False,
                 source_raster_text_receipt_replay: bool = False,
                 raster_double_face_negative_shadow: bool = False,
                 source_glyph_ledger_text_trust: bool = False,
                 raster_corner_framed_opening_shadow: bool = False,
                 angled_opening_precision_shadow: bool = False,
                 crossing_wall_negative_shadow: bool = False,
                 raster_picture_detection_shadow: bool = False) -> None:
        if type(raster_picture_detection_shadow) is not bool:
            raise ValueError("raster picture detection shadow must be explicit boolean")
        self._raster_picture_detection_shadow = raster_picture_detection_shadow
        if type(crossing_wall_negative_shadow) is not bool:
            raise ValueError("crossing wall negative shadow must be explicit boolean")
        self._crossing_wall_negative_shadow = crossing_wall_negative_shadow
        if type(angled_opening_precision_shadow) is not bool:
            raise ValueError("angled opening precision shadow must be explicit boolean")
        self._angled_opening_precision_shadow = angled_opening_precision_shadow
        if type(raster_double_face_negative_shadow) is not bool:
            raise ValueError("double-face negative shadow requires an explicit boolean")
        self._raster_double_face_negative_shadow = raster_double_face_negative_shadow
        if type(raster_paired_outer_faces_shadow) is not bool:
            raise ValueError("raster paired outer faces shadow must be explicit boolean")
        self._raster_paired_outer_faces_shadow = raster_paired_outer_faces_shadow
        if type(raster_corner_framed_opening_shadow) is not bool:
            raise ValueError("raster corner framed opening shadow must be explicit boolean")
        self._raster_corner_framed_opening_shadow = raster_corner_framed_opening_shadow
        if type(exact_g17_nomination_shadow) is not bool:
            raise ValueError("exact G17 nomination shadow must be explicit boolean")
        self._exact_g17_nomination_shadow = exact_g17_nomination_shadow
        if type(source_native_finish_text_shadow) is not bool:
            raise ValueError("source_finish_text_shadow_requires_explicit_bool")
        self._source_native_finish_text_shadow = source_native_finish_text_shadow
        if type(source_raster_text_receipt_replay) is not bool:
            raise ValueError("source_raster_receipt_replay_requires_explicit_bool")
        if source_raster_text_receipt_replay and not source_native_finish_text_shadow:
            raise ValueError("source_raster_receipt_replay_requires_native_source_scope")
        self._source_raster_text_receipt_replay = source_raster_text_receipt_replay
        # Default-off: words whose ONLY text-integrity blocker is the glyph proof may be
        # trusted through sealed raster corroboration plus verified glyph mappings.
        if type(source_glyph_ledger_text_trust) is not bool:
            raise ValueError("source_glyph_ledger_text_trust_requires_explicit_bool")
        self._source_glyph_ledger_text_trust = source_glyph_ledger_text_trust
        self._glyph_ledger_raster_producer = None
        self._glyph_ledger_pass_policy: dict[str, tuple] = {}
        self._producer = SourceObservationProducer(
            producer_method=producer_method,
            producer_version=producer_version,
        )
        self._visibility_receipts: dict[tuple[str, str], str] = _ChangeCountedReceipts()
        self._visible_origin_kinds: dict[tuple[str, str], str] = _ChangeCountedReceipts()
        self._raster_visibility_receipts: dict[
            tuple[str, str], RasterSegmentVisibilityReceipt
        ] = _ChangeCountedReceipts()
        self._raster_opening_primitive_receipts: dict[
            tuple[str, str], RasterOpeningPrimitiveVisibilityReceipt
        ] = _ChangeCountedReceipts()
        self._visibility_page_cache: (
            "OrderedDict[tuple[str, str, int, bool, bool], _CachedVisibilityPage]"
        ) = OrderedDict()
        # One source-bound physical-opening authority per producer.  The
        # visibility authority it wraps is a live read-only view over this
        # producer's store/receipt maps, so later producer-owned augmentation is
        # visible without rebuilding opening candidate caches.
        self._physical_opening_authority_cache = None
        self._physical_source_capture_authority_cache = None
        # Scoped original-page proof; never persistent source permission.
        self._native_dimension_proof_batch = None
        # Physical scale is likewise source-owned and selector-keyed. Reuse one
        # producer so wall, opening-void, and gross-wall compositions share the
        # same immutable page/viewport analysis instead of rescanning it.
        self._physical_scale_producer_cache = None
        # Physical-wall source-page reconstruction is deterministic for an
        # immutable published snapshot and decision scope. Keep this cache on
        # the source producer so page-wide wall authority and later authenticated
        # viewport fallback can reuse the same exact decoded source page without
        # introducing module-global state or weakening source lineage.
        self._physical_wall_page_segments_cache: dict[
            tuple[object, ...],
            tuple[tuple[dict[str, object], ...], tuple[str, ...], float, float],
        ] = {}
        # Page-scope wall assembly already segments the immutable native page to
        # evaluate scope boundaries. Reuse that exact producer-owned viewport
        # census if a later room fallback asks for authenticated viewport wall
        # scopes, rather than reopening and segmenting the same page again.
        self._physical_wall_page_viewports_cache: dict[
            tuple[str, str, str, str, str],
            object,
        ] = {}
        # Raster extraction is deterministic for immutable source bytes, the
        # fixed render DPI, and the detector version. Cache successful render
        # attempts per revision/page so repeated downstream compositions do not
        # rerender and republish the same page into ever-growing snapshots.
        self._raster_visibility_attempted_pages: set[tuple[str, str]] = set()
        self._raster_opening_primitive_attempted_pages: set[
            tuple[str, str]
        ] = set()
        self._text_integrity_receipts: dict[
            tuple[str, str], PdfTextIntegrityReceipt
        ] = _ChangeCountedReceipts()
        self._native_paint_page_cache: OrderedDict = OrderedDict()
        self._native_paint_facts_page_cache: OrderedDict = OrderedDict()
        self._native_dimension_component_page_cache: OrderedDict = OrderedDict()
        self._native_dimension_page_text_dirs_cache: OrderedDict = OrderedDict()
        self._native_dimension_page_word_cache: OrderedDict = OrderedDict()
        # Exactly one immutable original G17 page render pair. Bound to source
        # revision+snapshot+page+DPI; never reusable after augmentation or
        # across independent SourceVisibilityProducer instances. Opt-in only.
        self._g17_original_render_pair_cache: OrderedDict = OrderedDict()
        self._published_by_revision: dict[str, PublishedVisibleSourceSnapshot] = {}

    def _original_g17_render_pair_shadow(
        self, *, document_id: str, revision_id: str,
        source_sha256: str, snapshot_id: str, page_id: str, dpi: int,
    ):
        """Reuse ORIGINAL immutable image/full render once per exact source scope.

        This is a bounded source-performance cache, not a provider substitute,
        visibility receipt, structural wall, host, opening or quantity proof.
        The original parent, frame and immutable PDF SHA are rechecked even on
        hits. No caller pixels, geometry or semantic metadata are accepted.
        """
        if type(dpi) is not int or dpi <= 0:
            raise ValueError("original G17 render DPI must be positive integer")
        published = self.published_snapshot_for_revision(revision_id)
        if (published is None
                or published.revision.document_id != document_id
                or published.revision.source_sha256 != source_sha256
                or published.snapshot.snapshot_id != snapshot_id
                or type(page_id) is not str or not page_id.isdecimal()
                or str(int(page_id)) != page_id or int(page_id) < 1):
            raise ValueError("original G17 render selector foreign or stale")
        # This read is tied to the producer's actually decoded source page;
        # a caller may NOT use the original PDF hash to render a page which
        # was never authenticated in this revision or was marked failed.
        if (int(page_id) not in published.coverage.decoded_pages
                or int(page_id) in published.coverage.failed_pages):
            raise ValueError("original G17 render page not decoded successfully")
        original = self._producer._store.source_bytes_by_revision.get(revision_id)
        if not original or hashlib.sha256(original).hexdigest() != source_sha256:
            raise ValueError("original G17 immutable PDF SHA mismatch")
        key = (document_id, revision_id, source_sha256, snapshot_id, page_id, dpi)
        cached = self._g17_original_render_pair_cache.get(key)
        if cached is not None:
            self._g17_original_render_pair_cache.move_to_end(key)
            return cached
        args = dict(
            document_id=document_id, revision_id=revision_id,
            source_sha256=source_sha256, snapshot_id=snapshot_id,
            page_id=page_id, dpi=float(dpi), include_native_frame=True,
        )
        image = self._producer.render_native_page_png(**args, images_only=True)
        full = self._producer.render_native_page_png(**args)
        # Do not turn mismatched original source render frames into a cache hit.
        # The caller still owns the existing render-contradiction ABSTAIN.
        result = (image, full)
        if (image[1] == full[1] and image[2] == full[2]
                and isinstance(image[0], bytes) and isinstance(full[0], bytes)):
            self._g17_original_render_pair_cache[key] = result
            while len(self._g17_original_render_pair_cache) > 1:
                self._g17_original_render_pair_cache.popitem(last=False)
        # The first successful lookup must return the EXACT cached immutable
        # pair, not a reconstructed outer tuple. Downstream source listeners
        # and the retention comparator depend on stable per-scope identity.
        return result

    def authority(self) -> "SourceVisibilityAuthority":
        return SourceVisibilityAuthority(
            self._producer.authority(),
            self._visibility_receipts,
            self._raster_visibility_receipts,
            self._raster_opening_primitive_receipts,
            visible_origin_kinds=self._visible_origin_kinds,
            _seal=_VISIBILITY_AUTHORITY_SEAL,
        )

    def render_raster_opening_source_page(
        self,
        revision_id: str,
        page_id: str,
    ):
        """Return the producer-owned images-only raster evidence for one page.

        Callers may address only a current ingested revision/page. They cannot
        supply pixels, DPI, crop geometry, masks, thresholds, candidate bands,
        openings, or expected values. This is source evidence only; it grants no
        physical-opening proposition.
        """

        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            raise ValueError(OBSERVATION_UNAVAILABLE)
        clean_page_id = str(page_id).strip()
        if not clean_page_id:
            raise ValueError(OBSERVATION_UNAVAILABLE)
        decoded_page_ids = {
            str(int(value)) for value in published.coverage.decoded_pages
        }
        if clean_page_id not in decoded_page_ids:
            raise ValueError(OBSERVATION_UNAVAILABLE)

        png_bytes, page_parent, native_frame = (
            self._producer.render_native_page_png(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=published.snapshot.snapshot_id,
                page_id=clean_page_id,
                dpi=float(RASTER_OPENING_PRIMITIVE_RENDER_DPI),
                include_native_frame=True,
                images_only=True,
            )
        )
        return (
            bytes(png_bytes),
            replace(page_parent),
            native_frame,
            RASTER_OPENING_PRIMITIVE_RENDER_DPI,
        )

    @staticmethod
    def _registration_scale_from_image_placements(
        placements: Sequence[NativePageImagePlacement],
    ) -> tuple[float, float] | None:
        """Return one page-wide anisotropy descriptor when tiles agree.

        This helper is registration evidence only. Raster primitive extraction
        remains page-coordinate based and does not depend on page-wide
        agreement; swing G17 consumes placement transforms locally per aperture.
        """

        factors: list[tuple[float, float]] = []
        for placement in placements:
            x0, y0, x1, y1 = placement.bbox_pt
            sx = (float(x1) - float(x0)) / float(placement.pixel_width)
            sy = (float(y1) - float(y0)) / float(placement.pixel_height)
            if (
                not math.isfinite(sx)
                or not math.isfinite(sy)
                or sx <= 0.0
                or sy <= 0.0
            ):
                continue
            reference = math.sqrt(sx * sy)
            factors.append((sx / reference, sy / reference))
        if not factors:
            return None
        first_x, first_y = factors[0]
        if any(
            not (
                math.isclose(x, first_x, rel_tol=1e-4, abs_tol=1e-6)
                and math.isclose(y, first_y, rel_tol=1e-4, abs_tol=1e-6)
            )
            for x, y in factors[1:]
        ):
            return None
        return (float(first_x), float(first_y))

    def native_unstroked_fill_evidence(
        self, selector: ObservationSelector, *, support_observation_ids: Sequence[str]
    ):
        """Reprove that all selected native edges are unpainted white-fill paths.

        Raw geometry remains available. These candidate opposing atoms neither
        assert physical non-existence nor close the opening candidate universe.
        Cached paint facts never replace observation/receipt authentication.
        """
        from pb_migration_contracts import EvidenceAtom
        from pb_vector_geometry_v130 import extract_native_page
        from pb_wall_room_topology_typed_negative_evidence import (
            KIND_ANNOTATION_BORDER, POLARITY_OPPOSING,
        )

        published = self.published_snapshot_for_revision(selector.revision_id)
        if (published is None or published.snapshot.snapshot_id != selector.snapshot_id
                or published.revision.document_id != selector.document_id
                or published.revision.source_sha256 != selector.source_sha256):
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        source_bytes = self._producer._store.source_bytes_by_revision.get(selector.revision_id)
        if not source_bytes or not self._producer._store.source_bytes_match_revision(
            selector.revision_id, source_bytes, selector.source_sha256
        ):
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        selected = frozenset(str(i) for i in support_observation_ids)
        if not selected or selector.observation_id not in selected:
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        # The W4 source-page transaction authenticates all visible receipts
        # on entry and reauthenticates the complete original source on exit.
        # Reuse those already-proven rows inside that transaction instead of
        # resolving each identical support receipt for every door candidate.
        # All standalone or nonmatching calls retain scalar authentication.
        batch = self._native_dimension_proof_batch
        batch_rows = None
        if batch is not None and batch['published'] is published:
            by_id = batch.get('paint_observation_rows_by_id')
            if by_id is None:
                by_id = {i: r for i, r in batch['rows']}
                batch['paint_observation_rows_by_id'] = by_id
            if (selector.observation_id in by_id
                    and str(by_id[selector.observation_id].page_id) == batch['page_id']
                    and selected.issubset(by_id)):
                batch_rows = {i: by_id[i] for i in sorted(selected)}
        if batch_rows is not None:
            records = batch_rows
        else:
            records = {}
            visibility = self.authority()
            for observation_id in sorted(selected):
                result = visibility.resolve_visible(replace(selector, observation_id=observation_id))
                if result.status is not EvidenceResolutionStatus.CORROBORATED or result.observation is None:
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                records[observation_id] = result.observation
        if any(r.observation_kind != NATIVE_PDF_VISIBLE_SEGMENT for r in records.values()):
            return ()
        page_ids = {r.page_id for r in records.values()}
        if len(page_ids) != 1:
            return ()
        page_id = next(iter(page_ids))
        cache_key = (selector.source_sha256, page_id)
        paint = self._native_paint_page_cache.get(cache_key)
        rich_paint = self._native_paint_facts_page_cache.get(cache_key) if paint is None else None
        if paint is None and rich_paint is None:
            try:
                with fitz.open(stream=source_bytes, filetype='pdf') as pdf:
                    page = pdf[int(page_id) - 1]
                    native, drawings = _extract_native_page_and_drawings(page)
                    segments = native['segments']
                    paint = {}
                    for segment in segments:
                        drawing = drawings[segment['path_index']]
                        paint[segment['id']] = (
                            tuple(segment[k] for k in ('x1','y1','x2','y2')),
                            segment['kind'], drawing.get('type'), drawing.get('color'),
                            drawing.get('fill'), drawing.get('fill_opacity'),
                            drawing.get('seqno'),
                        )
            except (ValueError, IndexError, KeyError, RuntimeError):
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            self._native_paint_page_cache[cache_key] = paint
            while len(self._native_paint_page_cache) > 2:
                self._native_paint_page_cache.popitem(last=False)
        if paint is not None:
            self._native_paint_page_cache.move_to_end(cache_key)
        else:
            self._native_paint_facts_page_cache.move_to_end(cache_key)
        owned = []
        supported_fills = []
        for observation_id, record in sorted(records.items()):
            primitive = record.source_primitive_ref.removeprefix('visible:segment:')
            if paint is not None:
                facts = paint.get(primitive)
            else:
                # Read the richer existing cache directly, only for the
                # requested primitive. Do not duplicate the page inventory.
                held = rich_paint.get(primitive)
                facts = None if held is None else (
                    held['geometry'], held['kind'], held['paint_type'],
                    held['stroke_color'], held['fill'], held['fill_opacity'],
                    held['sequence_number'],
                )
            if facts is None or tuple(record.geometry) != facts[0]:
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            geometry, kind, paint_type, color, fill, opacity, seqno = facts
            # A fill-only *very pale neutral* rectangle is a printed layout
            # mask, not a stroked line. The entire native six-edge support
            # must independently have that exact owned paint role. Dark fills,
            # chromatic room shading, mixed strokes or translucency abstain.
            # These are opposing CANDIDATE atoms, never non-existence proof.
            if (kind != 'rect_edge' or paint_type != 'f' or color is not None
                    or not isinstance(fill, (tuple, list)) or len(fill) != 3
                    or any(type(v) not in (int, float) or not math.isfinite(v)
                           for v in fill)
                    or min(fill) < .95 or max(fill) > 1.
                    or max(fill) - min(fill) > (1. / 255.)
                    or opacity != 1.):
                return ()
            owned.append((primitive, observation_id, geometry, seqno))
            supported_fills.append(tuple(fill))
        palette = tuple(sorted(set(supported_fills)))
        # Preserve the exact prior atom identity and metadata when every fill
        # is white. Source-role extension must not churn existing receipts.
        all_white = palette == ((1., 1., 1.),)
        metadata = dict(revision_id=selector.revision_id, source_sha256=selector.source_sha256,
            snapshot_id=selector.snapshot_id, polarity=POLARITY_OPPOSING,
            source_primitive_ids=tuple(sorted(p for p,_,_,_ in owned)),
            source_observation_ids=tuple(sorted(selected)),
            primitive_paint_ownership=tuple(owned),
            all_source_primitives_covered=True, paint_type='f', fill=(1.,1.,1.),
            fill_opacity=1., stroke=None)
        if not all_white:
            metadata['fill_palette'] = palette
            metadata['fill'] = None
        return (EvidenceAtom(
            evidence_id=stable_contract_id(
                'native_unstroked_white_fill' if all_white
                else 'native_unstroked_pale_neutral_fill', metadata),
            document_id=selector.document_id, page_id=page_id, kind=KIND_ANNOTATION_BORDER,
            method='native_pdf_unstroked_fill_source_role', status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=(('native_unstroked_white_fill_boundary' if all_white
                           else 'native_unstroked_pale_neutral_fill_boundary'),),
            metadata=metadata),)

    def native_paint_facts(
        self, selector: ObservationSelector, *, observation_ids: Sequence[str]
    ) -> tuple[NativePaintFact, ...]:
        """Authenticated paint provenance for the named native visible observations. Asserts no role.

        Re-proves the source exactly as ``native_unstroked_fill_evidence`` does (published snapshot, source bytes hash,
        a CORROBORATED visibility receipt for every observation, and the observation's geometry equal to the painted
        segment's), then reports the facts the PDF itself holds about each segment: kind, paint type, stroke colour
        and width, dashes, layer, fill and opacity, drawing path, paint order and clip. Missing or damaged evidence
        raises the existing integrity error; consumers must not mistake a failed authentication for no facts.
        Non-native observations, or observations on more than one page, yield ``()``. The result is ordered by
        observation id and does not depend on the order or repetition of the request. Read-only: it writes only its own
        immutable page cache, and the paint cache the fill-evidence sibling reads is untouched.
        """
        from pb_vector_geometry_v130 import extract_native_page

        published = self.published_snapshot_for_revision(selector.revision_id)
        if (published is None or published.snapshot.snapshot_id != selector.snapshot_id
                or published.revision.document_id != selector.document_id
                or published.revision.source_sha256 != selector.source_sha256):
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        source_bytes = self._producer._store.source_bytes_by_revision.get(selector.revision_id)
        if not source_bytes or not self._producer._store.source_bytes_match_revision(
            selector.revision_id, source_bytes, selector.source_sha256
        ):
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        selected = frozenset(str(i) for i in observation_ids)
        if not selected or selector.observation_id not in selected:
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        records = {}
        visibility = self.authority()
        for observation_id in sorted(selected):
            result = visibility.resolve_visible(replace(selector, observation_id=observation_id))
            if result.status is not EvidenceResolutionStatus.CORROBORATED or result.observation is None:
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            records[observation_id] = result.observation
        if any(r.observation_kind != NATIVE_PDF_VISIBLE_SEGMENT for r in records.values()):
            return ()
        page_ids = {r.page_id for r in records.values()}
        if len(page_ids) != 1:
            return ()
        page_id = next(iter(page_ids))
        cache_key = (selector.source_sha256, page_id)
        page_facts = self._native_paint_facts_page_cache.get(cache_key)
        if page_facts is None:
            try:
                with fitz.open(stream=source_bytes, filetype='pdf') as pdf:
                    page = pdf[int(page_id) - 1]
                    native, drawings = _extract_native_page_and_drawings(page)
                    page_facts = {}
                    for segment in native['segments']:
                        drawing = drawings[segment['path_index']]
                        color = drawing.get('color')
                        fill = drawing.get('fill')
                        clip = segment.get('clip')
                        exact = segment.get('clip_exact_rect')
                        page_facts[segment['id']] = dict(
                            geometry=tuple(float(segment[k]) for k in ('x1', 'y1', 'x2', 'y2')),
                            kind=str(segment['kind']), paint_type=drawing.get('type'),
                            stroke_color=None if color is None else tuple(float(v) for v in color),
                            stroke_width=(float(drawing['width']) if color is not None and drawing.get('width') is not None
                                          else None),
                            stroke_opacity=(None if drawing.get('stroke_opacity') is None
                                            else float(drawing['stroke_opacity'])),
                            dashes=str(segment.get('dashes') or ''), layer=str(segment.get('layer') or ''),
                            fill=None if fill is None else tuple(float(v) for v in fill),
                            fill_opacity=(None if drawing.get('fill_opacity') is None
                                          else float(drawing['fill_opacity'])),
                            path_index=int(segment['path_index']), item_index=int(segment['item_index']),
                            edge_index=(None if segment.get('edge_index') is None else int(segment['edge_index'])),
                            sequence_number=int(segment['sequence_number']),
                            clip_bbox=None if clip is None else tuple(float(v) for v in clip),
                            clip_known=bool(segment.get('clip_known')),
                            clip_shape_known=bool(segment.get('clip_shape_known')),
                            clip_exact_rect=None if exact is None else tuple(float(v) for v in exact))
            except (ValueError, IndexError, KeyError, TypeError, RuntimeError):
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            self._native_paint_facts_page_cache[cache_key] = page_facts
            while len(self._native_paint_facts_page_cache) > 2:
                self._native_paint_facts_page_cache.popitem(last=False)
        self._native_paint_facts_page_cache.move_to_end(cache_key)
        facts = []
        for observation_id, record in sorted(records.items()):
            primitive = record.source_primitive_ref.removeprefix('visible:segment:')
            held = page_facts.get(primitive)
            if held is None or tuple(record.geometry) != held['geometry']:
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            facts.append(NativePaintFact(
                observation_id=observation_id, source_primitive_id=primitive, document_id=selector.document_id,
                revision_id=selector.revision_id, source_sha256=selector.source_sha256,
                snapshot_id=selector.snapshot_id, page_id=str(page_id), **held))
        return tuple(facts)

    @contextmanager
    def _native_dimension_source_proof_batch(self, published, *, page_id: str):
        """Authenticate original page opposition before and after a producer batch.

        The scope is internal to the complete W4 source-page proof, not an
        independently reusable permission. An original source/parent/receipt
        mutation, revision switch, or changed authenticated native text aborts
        before any caller may publish a batch result.
        """
        if self._native_dimension_proof_batch is not None:
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        if self.published_snapshot_for_revision(published.revision.revision_id) != published:
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        rows = self.authority().authenticated_visible_observations(
            published, bind_page_id=str(page_id)
        )
        batch = dict(published=published, page_id=str(page_id), rows=rows,
                     first_selector=None, first_support=(), cache_key=None,
                     components=(), source_segment_ids=frozenset(),
                     selected_evidence_cache=OrderedDict())
        self._native_dimension_proof_batch = batch
        try:
            # Independently authenticate original source bytes and ALL native
            # text/geometry inputs before candidate enumeration. A candidate
            # with inapplicable native annotation support may ABSTAIN without
            # poisoning a complete, otherwise valid source-page transaction.
            source_bytes = self._producer._store.source_bytes_by_revision.get(
                published.revision.revision_id
            )
            if source_bytes is None or not self._producer._store.source_bytes_match_revision(
                published.revision.revision_id,
                source_bytes,
                published.revision.source_sha256,
            ):
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            first_native = next((
                obs_id for obs_id, observation in rows
                if str(observation.page_id) == str(page_id)
                and observation.observation_kind == NATIVE_PDF_VISIBLE_SEGMENT
            ), None)
            if first_native is not None:
                selector = ObservationSelector(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    source_sha256=published.revision.source_sha256,
                    snapshot_id=published.snapshot.snapshot_id,
                    observation_id=first_native,
                )
                # `rows` was authenticated a few lines above for this exact
                # published snapshot; do not repeat the identical whole-source
                # authentication immediately.
                self._native_dimension_cap_evidence(
                    selector, opening_support_ids=(first_native,),
                    authenticated=(published, rows),
                )
            # Expose the same already fully authenticated source rows to the
            # internal W4 G17 caller. The enclosing transaction still performs
            # its independent full snapshot+text validation on exit. This
            # replaces a redundant pre-entry authentication, not either
            # mandatory before/after source proof.
            yield rows
            # Revalidate the FULL original visible source, including original
            # parent lineage and the complete competitor inventory.
            self._native_dimension_proof_batch = None
            fresh = self.authority().authenticated_visible_observations(
                published, bind_page_id=str(page_id)
            )
            if fresh != rows or self.published_snapshot_for_revision(
                published.revision.revision_id
            ) != published:
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            if batch['first_selector'] is not None:
                # This non-batch path independently re-proves ALL original text
                # word receipts, source bytes, and exact full-page geometry.
                # Reusing the old component SHA after a changed text/segment
                # input is explicitly forbidden, even when atoms look alike.
                # `fresh` is the exit authentication performed immediately
                # above for this exact published snapshot; reuse it for the
                # final reproof instead of authenticating the whole source a
                # second time back to back. Source bytes, every text receipt
                # and the full-page geometry are still re-proved by this call.
                self._native_dimension_cap_evidence(
                    batch['first_selector'],
                    opening_support_ids=batch['first_support'],
                    authenticated=(published, fresh),
                )
                if (not self._native_dimension_component_page_cache
                    or next(reversed(self._native_dimension_component_page_cache))
                        != batch['cache_key']):
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        except BaseException:
            # A failed transaction cannot leave stale positive opening/page
            # proofs available to a later caller after damaged source evidence.
            for physical in (self._physical_opening_authority_cache,
                             self._physical_source_capture_authority_cache):
                if physical is None:
                    continue
                # The failure can occur after candidate and negative
                # snapshot evidence have been cached. Evict every affected
                # source-dependent memo, not just positive page proofs.
                physical._invalidate_snapshot_caches_after_failed_source_batch(
                    published.snapshot.snapshot_id
                )
            raise
        finally:
            self._native_dimension_proof_batch = None

    def native_dimension_cap_evidence(
        self, selector: ObservationSelector, *, opening_support_ids: Sequence[str]
    ):
        """Reprove exact native annotation opposition from this source only.

        Missing or damaged source receipts raise the existing integrity error;
        consumers must not mistake failed authentication for no opposition.
        Results are candidate EvidenceAtoms, never metric or non-existence authority.
        """
        return self._native_dimension_cap_evidence(
            selector, opening_support_ids=opening_support_ids, authenticated=None,
        )

    def _native_dimension_cap_evidence(
        self, selector: ObservationSelector, *, opening_support_ids: Sequence[str],
        authenticated,
    ):
        """native_dimension_cap_evidence with an optional just-proven source read.

        The public method always authenticates the full visible source itself.
        _native_dimension_source_proof_batch has already done exactly that
        (same published snapshot, no code in between) at entry and again at
        exit, so it hands that fresh (published, rows) read to this method
        instead of repeating the identical whole-source authentication a
        second time back to back. Rows are accepted only for the exact
        published snapshot this call re-derives from the producer; everything
        else (source bytes, every text receipt, geometry, fingerprints) is
        still re-proved here on every call.
        """
        from pb_native_dimension_cap_evidence import (
            compile_native_dimension_cap_components,
            native_dimension_cap_evidence_from_components,
        )

        published = self.published_snapshot_for_revision(selector.revision_id)
        if (published is None or published.snapshot.snapshot_id != selector.snapshot_id
                or published.revision.document_id != selector.document_id
                or published.revision.source_sha256 != selector.source_sha256):
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        visibility = self.authority()
        selected = frozenset(opening_support_ids)
        if selector.observation_id not in selected:
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        batch = self._native_dimension_proof_batch
        if batch is not None and batch['cache_key'] is not None:
            if batch['published'] != published:
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            # Source-authenticated membership only. Every selected fragment
            # must belong to the original native page's entire validated set.
            selected = frozenset(opening_support_ids)
            if (not selected or selector.observation_id not in selected
                or not selected <= batch['source_segment_ids']):
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            # The complete source was authenticated on batch entry and will
            # be re-proved on exit. Repeated OPENING candidates routinely
            # address the same immutable set of original page fragments.
            # Cache the compiled candidate atoms only within THIS
            # unpublished source-proof transaction; the standalone public
            # entrypoint continues to prove the whole original source.
            # EvidenceAtom is frozen, but its metadata is a dict: never
            # return a cached object to a caller without a defensive clone.
            ordered_ids = tuple(sorted(selected))
            cached = batch['selected_evidence_cache'].get(ordered_ids)
            if cached is None:
                cached = native_dimension_cap_evidence_from_components(
                    components=batch['components'], selected_ids=ordered_ids,
                    document_id=selector.document_id, page_id=batch['page_id'],
                    revision_id=selector.revision_id,
                    source_sha256=selector.source_sha256,
                    snapshot_id=selector.snapshot_id,
                )
                # Even a genuine empty source-negative result is worth
                # caching: it does not assert wall or opening nonexistence.
                cache = batch['selected_evidence_cache']
                cache[ordered_ids] = cached
                if len(cache) > 64:
                    cache.popitem(last=False)
            else:
                batch['selected_evidence_cache'].move_to_end(ordered_ids)
            return _clone_evidence_atoms(cached)
        if authenticated is None:
            rows = visibility.authenticated_visible_observations(published)
        else:
            authenticated_published, rows = authenticated
            if authenticated_published is not published and authenticated_published != published:
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        records = {i: r for i, r in rows if r.observation_kind == NATIVE_PDF_VISIBLE_SEGMENT}
        if not selected or not selected <= records.keys():
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        page_id = records[selector.observation_id].page_id
        if any(records[i].page_id != page_id for i in selected):
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        segments = {i: tuple(r.geometry) for i, r in records.items() if r.page_id == page_id}
        source_bytes = self._producer._store.source_bytes_by_revision.get(selector.revision_id)
        if source_bytes is None or not self._producer._store.source_bytes_match_revision(
            selector.revision_id, source_bytes, selector.source_sha256
        ):
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        # Re-authenticate the exact original PDF bytes on EVERY call above.
        # Only source-native immutable text directions, not decisions or atoms,
        # may be cached against that cryptographic byte hash and page.
        directions_key = (selector.source_sha256, page_id)
        directions = self._native_dimension_page_text_dirs_cache.get(directions_key)
        if directions is None:
            try:
                with fitz.open(stream=source_bytes, filetype='pdf') as pdf:
                    page = pdf[int(page_id) - 1]
                    directions = {(bi, li): tuple(line.get('dir', (0., 0.)))
                        for bi, block in enumerate(page.get_text('dict', flags=fitz.TEXTFLAGS_WORDS)['blocks'])
                        for li, line in enumerate(block.get('lines', []))}
            except (ValueError, IndexError, RuntimeError):
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            self._native_dimension_page_text_dirs_cache[directions_key] = directions
            while len(self._native_dimension_page_text_dirs_cache) > 2:
                self._native_dimension_page_text_dirs_cache.popitem(last=False)
        self._native_dimension_page_text_dirs_cache.move_to_end(directions_key)
        text_authority = self.text_integrity_authority()
        source_authority = self._producer.authority()
        store = self._producer._store
        revision = store.revisions.get(selector.revision_id)
        snapshot_obj = store.snapshots.get(selector.snapshot_id)
        text_identity: list[tuple] = []
        identity_reusable = revision is not None and snapshot_obj is not None
        if identity_reusable:
            for observation_id in published.text_observation_ids:
                key = (selector.snapshot_id, observation_id)
                record = store.observations.get(key)
                verified = store.verified_resolution_cache.get(key)
                fingerprint = store.record_fingerprints.get(key)
                if (
                    record is None
                    or verified is None
                    or verified[0] is not revision
                    or verified[1] is not snapshot_obj
                    or verified[2] is not record
                    or verified[3] != fingerprint
                    or any(
                        (selector.snapshot_id, parent_id) not in store.observations
                        for parent_id in record.derivation_parent_ids
                    )
                ):
                    identity_reusable = False
                    break
                receipt = self._text_integrity_receipts.get(key)
                text_identity.append((
                    observation_id, record, record.raw_text, record.geometry, receipt,
                ))
        word_key = (selector.source_sha256, selector.snapshot_id, str(page_id))
        cached_words = self._native_dimension_page_word_cache.get(word_key)
        if (
            identity_reusable
            and cached_words is not None
            and cached_words[0] == tuple(text_identity)
        ):
            words = cached_words[1]
        else:
            words = []
            page_records = text_identity if identity_reusable else None
            if page_records is None:
                for observation_id in published.text_observation_ids:
                    word_selector = replace(selector, observation_id=observation_id)
                    source_result = source_authority.resolve(word_selector)
                    record = source_result.observation
                    if source_result.status is not EvidenceResolutionStatus.CORROBORATED or record is None:
                        raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                    if record.page_id != page_id:
                        continue
                    text = text_authority.resolve_text(word_selector)
                    if text.receipt is None or text.status is EvidenceResolutionStatus.CONFLICT:
                        raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                    if text.status is not EvidenceResolutionStatus.CORROBORATED or text.receipt is None:
                        continue
                    receipt = text.receipt
                    words.append(dict(id=observation_id, text=text.trusted_text,
                        bbox=receipt.geometry,
                        axis=directions.get((receipt.block_no, receipt.line_no), (0., 0.))))
            else:
                for observation_id, record, _raw_text, _geometry, _receipt in page_records:
                    if record.page_id != page_id:
                        continue
                    word_selector = replace(selector, observation_id=observation_id)
                    text = text_authority.resolve_text(word_selector)
                    if text.receipt is None or text.status is EvidenceResolutionStatus.CONFLICT:
                        raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                    if text.status is not EvidenceResolutionStatus.CORROBORATED or text.receipt is None:
                        continue
                    receipt = text.receipt
                    words.append(dict(id=observation_id, text=text.trusted_text,
                        bbox=receipt.geometry,
                        axis=directions.get((receipt.block_no, receipt.line_no), (0., 0.))))
                self._native_dimension_page_word_cache[word_key] = (
                    tuple(text_identity), words,
                )
                while len(self._native_dimension_page_word_cache) > 2:
                    self._native_dimension_page_word_cache.popitem(last=False)
                self._native_dimension_page_word_cache.move_to_end(word_key)
        # Cache immutable geometry facts only. Every source byte, observation
        # and text receipt above is reauthenticated before even a cache hit.
        # The full authenticated inputs key the cache, not a caller's role or
        # a source address alone. Fresh EvidenceAtoms are built for each query.
        fingerprint = _native_dimension_component_inputs_fingerprint(
            segments=segments, words=words,
        )
        cache_key = (selector.source_sha256, selector.snapshot_id, page_id, fingerprint)
        components = self._native_dimension_component_page_cache.get(cache_key)
        if components is None:
            components = compile_native_dimension_cap_components(segments=segments, words=words)
            self._native_dimension_component_page_cache[cache_key] = components
            while len(self._native_dimension_component_page_cache) > 2:
                self._native_dimension_component_page_cache.popitem(last=False)
        self._native_dimension_component_page_cache.move_to_end(cache_key)
        if batch is not None:
            if (batch['published'] != published
                or batch['page_id'] != str(page_id)):
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            batch['first_selector'] = selector
            batch['first_support'] = tuple(selected)
            batch['cache_key'] = cache_key
            batch['components'] = components
            batch['source_segment_ids'] = frozenset(
                i for i, r in records.items() if str(r.page_id) == str(page_id)
            )
        atoms = native_dimension_cap_evidence_from_components(components=components,
            selected_ids=tuple(selected), document_id=selector.document_id, page_id=page_id,
            revision_id=selector.revision_id, source_sha256=selector.source_sha256,
            snapshot_id=selector.snapshot_id)
        # Seed the per-source transaction's same-selector positive/negative
        # memo only after the original source, receipt and page component
        # ownership gates above succeed. Full independent exit proof
        # deliberately does NOT reuse this memo.
        if batch is not None:
            cache = batch['selected_evidence_cache']
            cache[tuple(sorted(selected))] = atoms
            if len(cache) > 64:
                cache.popitem(last=False)
            return _clone_evidence_atoms(atoms)
        return atoms

    def raster_opening_image_placements(
        self,
        revision_id: str,
        page_id: str,
    ) -> tuple[NativePageImagePlacement, ...]:
        """Return producer-owned embedded-image registration evidence."""

        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            raise ValueError(OBSERVATION_UNAVAILABLE)
        clean_page_id = str(page_id).strip()
        if not clean_page_id:
            raise ValueError(OBSERVATION_UNAVAILABLE)
        return self._producer.native_page_image_placements(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            page_id=clean_page_id,
        )

    def raster_opening_registration_scale(
        self,
        revision_id: str,
        page_id: str,
    ) -> tuple[float, float] | None:
        """Return page-wide registration only when every image tile agrees.

        This is intentionally not a prerequisite for primitive publication.
        Local swing candidates use raster_opening_image_placements() instead.
        """

        return self._registration_scale_from_image_placements(
            self.raster_opening_image_placements(revision_id, page_id)
        )

    def physical_opening_authority(self):
        """Return one cached opening authority bound to this producer.

        The returned authority remains source-owned: callers cannot inject
        observations or candidate sets, and its underlying visibility reader
        sees only this producer's immutable lineage and producer-owned receipt
        maps.  Reuse prevents repeated page candidate/existence reconstruction
        across wall, semantic-opening, host-binding, and downstream live stages.
        """
        if self._physical_opening_authority_cache is None:
            from pb_physical_opening_authority import PhysicalOpeningAuthority

            self._physical_opening_authority_cache = (
                PhysicalOpeningAuthority.from_source_visibility_producer(self)
            )
        if getattr(self._physical_opening_authority_cache, "_raster_paired_outer_faces_shadow", False) != self._raster_paired_outer_faces_shadow:
            raise RuntimeError("original raster source policy changed after authority creation")
        if self._physical_opening_authority_cache._raster_double_face_negative_shadow != self._raster_double_face_negative_shadow:
            raise RuntimeError("original raster negative policy changed after authority creation")
        if getattr(self._physical_opening_authority_cache, "_raster_corner_framed_opening_shadow", False) != self._raster_corner_framed_opening_shadow:
            raise RuntimeError("original raster corner policy changed after authority creation")
        return self._physical_opening_authority_cache

    def physical_scale_producer(self):
        """Return one cached physical-scale producer bound to this source root."""
        if self._physical_scale_producer_cache is None:
            from pb_physical_scale_authority import PhysicalScaleProducer

            self._physical_scale_producer_cache = (
                PhysicalScaleProducer.from_source_visibility_producer(self)
            )
        return self._physical_scale_producer_cache

    def text_integrity_authority(self) -> PdfTextIntegrityAuthority:
        return PdfTextIntegrityAuthority(
            self._producer.authority(),
            self._text_integrity_receipts,
            _seal=_PDF_TEXT_AUTHORITY_SEAL,
        )

    def upgrade_glyph_only_text(
        self,
        revision_id: str,
        *,
        page_ids: Optional[Sequence[str]] = None,
        min_words: int = 2,
        max_attempts: Optional[int] = None,
    ):
        """Trust words whose ONLY blocker is the glyph proof, through sealed raster corroboration.

        Requires the explicit construction option. Outcomes come from this producer's own
        RasterTextCorroborationProducer (a sealed CORROBORATED record), never from a caller.
        A word is upgraded when it was corroborated itself or every glyph in it is verified by
        at least ``min_words`` corroborated words and none contradicts it. A new receipt is
        minted; any word with another blocker (clip, paint, trace, font binding, Unicode) is
        never touched. ``page_ids=None`` considers every ingested page, which can be slow.
        One pass fixes the proof policy for the immutable revision. Repeating
        it is a no-op; a different policy requires a fresh producer, so a new
        ledger cannot forget votes behind words already upgraded here.
        """
        if not self._source_glyph_ledger_text_trust:
            raise RuntimeError("glyph_ledger_text_trust_not_enabled")
        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            raise KeyError(f"revision {revision_id!r} is not published by this producer")
        from pb_font_glyph_mapping_corroboration_shadow import word_glyphs
        from pb_pdf_text_integrity_authority import _texttrace_spans
        from pb_raster_text_corroboration_authority import (
            RasterTextCorroborationProducer,
            RasterTextCorroborationSelector,
        )
        from pb_source_glyph_ledger_text_trust import (
            GlyphTextCandidate,
            decide_glyph_text_trust,
            is_glyph_only_untrusted,
            upgraded_text_integrity_receipt,
        )

        snapshot_id = published.snapshot.snapshot_id
        wanted = None if page_ids is None else {str(item) for item in page_ids}
        policy = (
            frozenset(str(page) for page in published.coverage.decoded_pages)
            if wanted is None else frozenset(wanted),
            min_words, max_attempts, self._source_native_finish_text_shadow,
        )
        if str(revision_id) in self._glyph_ledger_pass_policy:
            if self._glyph_ledger_pass_policy[str(revision_id)] != policy:
                raise ValueError("glyph_ledger_proof_policy_already_fixed_for_revision")
            return decide_glyph_text_trust(
                (), lambda _observation_id: False,
                min_words=min_words, max_attempts=max_attempts)
        base = {
            observation_id: receipt
            for (receipt_snapshot_id, observation_id), receipt
            in self._text_integrity_receipts.items()
            if receipt_snapshot_id == snapshot_id
            and is_glyph_only_untrusted(receipt)
            and (wanted is None or str(receipt.page_id) in wanted)
        }
        candidates = []
        if base:
            store = self._producer._store
            source_bytes = store.source_bytes_by_revision.get(published.revision.revision_id)
            if (
                not isinstance(source_bytes, bytes)
                or not store.source_bytes_match_revision(
                    published.revision.revision_id, source_bytes,
                    published.revision.source_sha256)
            ):
                raise RuntimeError(f"{PRODUCER_INTEGRITY_FAILURE}: source bytes unavailable")
            pdf = fitz.open(stream=source_bytes, filetype="pdf")
            try:
                program_keys: dict[int, Optional[str]] = {}
                spans_by_page: dict[str, Any] = {}
                for observation_id in sorted(base):
                    receipt = base[observation_id]
                    page_key = str(receipt.page_id)
                    if page_key not in spans_by_page:
                        try:
                            spans_by_page[page_key] = _texttrace_spans(
                                pdf.load_page(int(page_key) - 1))
                        except Exception:
                            spans_by_page[page_key] = None
                    spans = spans_by_page[page_key]
                    program_key = None
                    if receipt.font_xref is not None:
                        xref = int(receipt.font_xref)
                        if xref not in program_keys:
                            try:
                                program = pdf.extract_font(xref)[3]
                            except Exception:
                                program = b""
                            program_keys[xref] = (
                                hashlib.sha256(program).hexdigest() if program else None)
                        program_key = program_keys[xref]
                    word = None
                    if spans and program_key is not None:
                        word = word_glyphs(
                            observation_id, receipt.raw_text, program_key,
                            receipt.geometry, spans)
                        if word is None and self._source_native_finish_text_shadow:
                            word = _source_attested_overprint_word_glyphs(
                                page=pdf.load_page(int(page_key) - 1),
                                receipt=receipt, font_key=program_key, spans=spans)
                    candidates.append(GlyphTextCandidate(observation_id, word))
            finally:
                pdf.close()

        def corroborate(observation_id: str) -> bool:
            if self._glyph_ledger_raster_producer is None:
                # Both options are explicit and default off. The existing
                # isolated-word mode still requires literal native equality;
                # material quote comparison must never cast native glyph votes.
                factory = (
                    RasterTextCorroborationProducer.for_native_word_recognition_shadow
                    if self._source_native_finish_text_shadow
                    else RasterTextCorroborationProducer.from_source_visibility_producer
                )
                self._glyph_ledger_raster_producer = (
                    factory(self))
            outcome = self._glyph_ledger_raster_producer.publish(
                RasterTextCorroborationSelector(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    source_sha256=published.revision.source_sha256,
                    snapshot_id=snapshot_id,
                    observation_id=observation_id,
                ))
            return (
                outcome.status is EvidenceResolutionStatus.CORROBORATED
                and outcome.record is not None
            )

        result = decide_glyph_text_trust(
            candidates, corroborate, min_words=min_words, max_attempts=max_attempts)
        upgrades = {
            (snapshot_id, observation_id): upgraded_text_integrity_receipt(
                base[observation_id], decision)
            for observation_id, decision in result.decisions.items()
            if decision.status is EvidenceResolutionStatus.CORROBORATED
        }
        self._glyph_ledger_pass_policy[str(revision_id)] = policy
        self._text_integrity_receipts.update(upgrades)
        return result

    def schedule_binding_scope_complete(self, revision_id: str) -> bool:
        """Recovered #660: omitted pages must be proven irrelevant BOQ pages.

        Re-read immutable producer bytes; no caller-supplied page roles.
        Do not grant document-wide schedule uniqueness from local decode alone.
        """
        import re
        published = self.published_snapshot_for_revision(revision_id)
        if published is None:
            return False
        coverage = published.coverage
        decoded = tuple(coverage.decoded_pages)
        total = coverage.total_pages
        if (coverage.failed_pages or type(total) is not int or total < 1
                or not decoded or any(type(n) is not int or not 1 <= n <= total for n in decoded)
                or len(set(decoded)) != len(decoded)):
            return False
        if coverage.state == "complete":
            return len(decoded) == total
        if coverage.state != "partial":
            return False
        payload = self._producer._store.source_bytes_by_revision.get(revision_id)
        if not payload or hashlib.sha256(payload).hexdigest() != published.revision.source_sha256:
            return False
        boq = re.compile(r"bills?\\s*of\\s*quantit|\\brate\\b.{0,80}\\bamount\\b", re.I | re.S)
        drawing = re.compile(r"\\b(?:door|window|glazing|opening|schedule|plan|elevation|section|drawing|sheet)\\b", re.I)
        try:
            with fitz.open(stream=payload, filetype="pdf") as pdf:
                if pdf.page_count != total:
                    return False
                for number in sorted(set(range(1, total + 1)) - set(decoded)):
                    page = pdf.load_page(number - 1)
                    text = page.get_text("text") or ""
                    if not boq.search(text) or drawing.search(text):
                        return False
                    # Stricter than the archived 25% raster threshold: an
                    # omitted page containing image or vector drawing ink is
                    # not a proven text-only BOQ exclusion.
                    if page.get_images(full=True) or page.get_image_info() or page.get_drawings():
                        return False
        except Exception:
            return False
        return True

    def published_snapshot_for_revision(
        self, revision_id: str
    ) -> Optional[PublishedVisibleSourceSnapshot]:
        """Producer-owned lookup of a prior ingestion's own complete snapshot.

        Reads only this producer's own private cache -- there is no way for a
        caller to inject or narrow an entry here. Downstream consumers that
        need the COMPLETE, un-narrowable text-observation universe for a
        revision (rather than a caller-curated subset) must go through this,
        never accept an id list as an argument.
        """
        return self._published_by_revision.get(str(revision_id))

    def augment_with_raster_ocr_tags(
        self,
        revision_id: str,
        *,
        viewport_decision,
    ) -> tuple[tuple[object, ...], PublishedVisibleSourceSnapshot]:
        """Publish producer-owned OCR opening tags into this exact source snapshot.

        Callers provide only an already-authenticated viewport decision. OCR
        pixels, backend choice, parent observation ids, partition ids, tag text,
        geometry and expected quantities remain producer-owned. The returned
        tags are evidence only; this method does not bind them to openings or
        publish commercial counts.
        """
        return self._augment_with_raster_ocr_tags(
            revision_id,
            viewport_decision=viewport_decision,
            test_backend=None,
        )

    def augment_with_raster_ocr_tags_for_tests(
        self,
        revision_id: str,
        *,
        viewport_decision,
        backend,
    ) -> tuple[tuple[object, ...], PublishedVisibleSourceSnapshot]:
        """Deterministic test-only OCR handoff accepting exact MockOCRBackend."""
        from pb_portable_raster_ocr_authority import MockOCRBackend

        if type(backend) is not MockOCRBackend:
            raise TypeError("test OCR augmentation requires exact MockOCRBackend")
        return self._augment_with_raster_ocr_tags(
            revision_id,
            viewport_decision=viewport_decision,
            test_backend=backend,
        )

    def _augment_with_raster_ocr_tags(
        self,
        revision_id: str,
        *,
        viewport_decision,
        test_backend,
    ) -> tuple[tuple[object, ...], PublishedVisibleSourceSnapshot]:
        from pb_portable_raster_ocr_authority import PortableRasterOCRSelector
        from pb_raster_ocr_tag_observation_bridge import RasterOCRTagObservationProducer

        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            raise ValueError(OBSERVATION_UNAVAILABLE)

        page_id = str(getattr(getattr(viewport_decision, "viewport", None), "page_number", "") or "")
        viewport_id = str(getattr(getattr(viewport_decision, "viewport", None), "view_id", "") or "")
        if not page_id or not viewport_id:
            return (), published

        selector = PortableRasterOCRSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            page_id=page_id,
            viewport_id=viewport_id,
        )
        bridge = (
            RasterOCRTagObservationProducer.create_for_tests(
                source_producer=self._producer,
                backend=test_backend,
                dpi=300,
            )
            if test_backend is not None
            else RasterOCRTagObservationProducer.create(
                source_producer=self._producer,
                dpi=300,
            )
        )
        tags, final_snapshot_id = bridge.publish(
            selector=selector,
            viewport_decision=viewport_decision,
        )
        if not tags or final_snapshot_id == published.snapshot.snapshot_id:
            return tuple(tags), published

        snapshot = self._producer._store.snapshots.get(final_snapshot_id)
        if snapshot is None:
            raise RuntimeError(f"{PRODUCER_INTEGRITY_FAILURE}: OCR snapshot unavailable")

        old_snapshot_id = published.snapshot.snapshot_id
        for observation_id in published.visible_observation_ids:
            native_parent = self._visibility_receipts.get((old_snapshot_id, observation_id))
            if native_parent is not None:
                self._visibility_receipts[(final_snapshot_id, observation_id)] = native_parent
                origin_kind = self._visible_origin_kinds.get((old_snapshot_id, observation_id))
                if origin_kind is None:
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                self._visible_origin_kinds[(final_snapshot_id, observation_id)] = origin_kind
            raster_receipt = self._raster_visibility_receipts.get((old_snapshot_id, observation_id))
            if raster_receipt is not None:
                self._raster_visibility_receipts[(final_snapshot_id, observation_id)] = raster_receipt

        for observation_id in published.text_observation_ids:
            receipt = self._text_integrity_receipts.get((old_snapshot_id, observation_id))
            if receipt is not None:
                self._text_integrity_receipts[(final_snapshot_id, observation_id)] = receipt
        for observation_id in published.raster_opening_primitive_observation_ids:
            receipt = self._raster_opening_primitive_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if receipt is not None:
                self._raster_opening_primitive_receipts[
                    (final_snapshot_id, observation_id)
                ] = receipt

        tag_ids = tuple(
            dict.fromkeys(
                [
                    *published.ocr_tag_observation_ids,
                    *(str(getattr(tag, "observation_id", "")) for tag in tags),
                ]
            )
        )
        if any(not observation_id for observation_id in tag_ids):
            raise RuntimeError(f"{PRODUCER_INTEGRITY_FAILURE}: OCR tag id unavailable")

        updated = PublishedVisibleSourceSnapshot(
            revision=replace(published.revision),
            coverage=replace(published.coverage),
            snapshot=replace(snapshot),
            base_source_snapshot_id=published.base_source_snapshot_id,
            visible_observation_ids=tuple(published.visible_observation_ids),
            text_observation_ids=tuple(published.text_observation_ids),
            ocr_tag_observation_ids=tag_ids,
            raster_opening_primitive_observation_ids=tuple(
                published.raster_opening_primitive_observation_ids
            ),
        )
        self._published_by_revision[updated.revision.revision_id] = updated
        return tuple(tags), updated

    def authenticated_ocr_tag_observations(
        self,
        revision_id: str,
    ) -> tuple[object, ...]:
        """Return the producer-owned OCR tag universe for the current snapshot.

        Every returned observation is independently re-resolved and must be an
        OCR text observation derived directly from the immutable native page.
        """
        published = self._published_by_revision.get(str(revision_id))
        if published is None or not published.ocr_tag_observation_ids:
            return ()

        from pb_raster_ocr_tag_observation_bridge import (
            OCR_TAG_OBSERVATION_KIND,
            OCR_TAG_OBSERVATION_ORIGIN_KIND,
        )

        authority = self._producer.authority()
        records: list[object] = []
        for observation_id in published.ocr_tag_observation_ids:
            result = authority.resolve(
                ObservationSelector(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    source_sha256=published.revision.source_sha256,
                    snapshot_id=published.snapshot.snapshot_id,
                    observation_id=observation_id,
                )
            )
            observation = result.observation
            if (
                result.status is not EvidenceResolutionStatus.CORROBORATED
                or observation is None
                or observation.observation_kind != OCR_TAG_OBSERVATION_KIND
                or observation.origin_kind != OCR_TAG_OBSERVATION_ORIGIN_KIND
                or len(observation.derivation_parent_ids) != 1
            ):
                raise RuntimeError(f"{PRODUCER_INTEGRITY_FAILURE}: invalid OCR tag observation")

            parent_result = authority.resolve(
                ObservationSelector(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    source_sha256=published.revision.source_sha256,
                    snapshot_id=published.snapshot.snapshot_id,
                    observation_id=observation.derivation_parent_ids[0],
                )
            )
            parent = parent_result.observation
            if (
                parent_result.status is not EvidenceResolutionStatus.CORROBORATED
                or parent is None
                or parent.observation_kind != "native_pdf_page"
                or parent.origin_kind != "native"
                or parent.document_id != observation.document_id
                or parent.revision_id != observation.revision_id
                or parent.source_sha256 != observation.source_sha256
                or parent.page_id != observation.page_id
                or parent.source_partition_id != observation.source_partition_id
            ):
                raise RuntimeError(f"{PRODUCER_INTEGRITY_FAILURE}: OCR tag parent mismatch")
            records.append(observation)
        return tuple(records)

    def optional_content_state_for_scope(
        self,
        revision_id: str,
        *,
        page_ids: Sequence[str] | None = None,
    ) -> str:
        """Return producer-derived optional-content state for an exact source scope.

        "known_visible" is returned only when the immutable stored PDF has no
        Optional Content Groups at all. Any OCG presence, source mismatch, bad
        page address, or decode error remains "unresolved".
        """
        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            return "unresolved"
        decoded = {str(int(value)) for value in published.coverage.decoded_pages}
        requested = (
            decoded
            if page_ids is None
            else {
                str(page_id).strip()
                for page_id in page_ids
                if str(page_id).strip()
            }
        )
        if not requested or not requested <= decoded:
            return "unresolved"

        source_bytes = self._producer._store.source_bytes_by_revision.get(
            str(revision_id)
        )
        if not source_bytes:
            return "unresolved"
        if not self._producer._store.source_bytes_match_revision(
            str(revision_id), source_bytes, published.revision.source_sha256
        ):
            return "unresolved"

        try:
            pdf = fitz.open(stream=source_bytes, filetype="pdf")
        except Exception:
            return "unresolved"
        try:
            try:
                ocgs = pdf.get_ocgs() or {}
            except Exception:
                return "unresolved"
            return "known_visible" if not ocgs else "unresolved"
        finally:
            pdf.close()

    def xobject_traversal_truncated_for_scope(
        self,
        revision_id: str,
        *,
        page_ids: Sequence[str] | None = None,
    ) -> bool:
        """Conservatively flag scopes containing unresolved Form XObjects.

        Native page extraction currently has no producer receipt proving that
        every Form XObject was semantically traversed. Therefore any Form
        XObject in a requested page, invalid page address, source mismatch, or
        decode failure is treated as truncated/unresolved. Image XObjects are
        handled separately by the raster visibility augmentation path.
        """
        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            return True
        decoded = {str(int(value)) for value in published.coverage.decoded_pages}
        requested = (
            decoded
            if page_ids is None
            else {
                str(page_id).strip()
                for page_id in page_ids
                if str(page_id).strip()
            }
        )
        if not requested or not requested <= decoded:
            return True

        source_bytes = self._producer._store.source_bytes_by_revision.get(
            str(revision_id)
        )
        if not source_bytes:
            return True
        if not self._producer._store.source_bytes_match_revision(
            str(revision_id), source_bytes, published.revision.source_sha256
        ):
            return True

        try:
            pdf = fitz.open(stream=source_bytes, filetype="pdf")
        except Exception:
            return True
        try:
            for page_id in requested:
                try:
                    page_index = int(page_id) - 1
                except (TypeError, ValueError):
                    return True
                if page_index < 0 or page_index >= int(pdf.page_count):
                    return True
                try:
                    if pdf.load_page(page_index).get_xobjects():
                        return True
                except Exception:
                    return True
            return False
        finally:
            pdf.close()
    def opening_dimension_authority(self):
        """Return the read-only dimension resolver bound to this producer."""
        from pb_opening_dimension_authority import (
            OpeningDimensionAuthority,
            _OPENING_DIMENSION_AUTHORITY_SEAL,
        )

        return OpeningDimensionAuthority(
            self.authority(),
            self.text_integrity_authority(),
            physical_opening_authority=self.physical_opening_authority(),
            _seal=_OPENING_DIMENSION_AUTHORITY_SEAL,
        )

    def release_transient_geometry_caches(self) -> None:
        """Drop reconstructible working data, never source records or receipts."""
        if self._native_dimension_proof_batch is not None:
            raise RuntimeError("cannot release caches during active source proof")
        for cache in (
            self._physical_wall_page_segments_cache,
            self._physical_wall_page_viewports_cache,
            self._native_paint_page_cache,
            self._native_paint_facts_page_cache,
            self._native_dimension_component_page_cache,
            self._native_dimension_page_text_dirs_cache,
            self._native_dimension_page_word_cache,
            self._g17_original_render_pair_cache,
            self._visibility_page_cache,
            self._producer._native_page_decode_cache,
            self._producer._native_clip_display_lists,
            self._producer._native_image_only_png_cache,
            self._producer._native_clip_png_cache,
            self._producer._native_image_scope_cache,
        ):
            cache.clear()
        store = self._producer._store
        store.visible_authentication_cache.clear()
        store.visible_page_index.clear()
        store.visible_page_bound_rows = None

    def ingest_native_pdf_bytes(
        self,
        *,
        document_id: str,
        source_bytes: bytes | bytearray | memoryview,
        source_locator: str,
        page_ids: Sequence[str] | None = None,
    ) -> PublishedVisibleSourceSnapshot:
        immutable_bytes = bytes(source_bytes)
        base: PublishedSourceSnapshot = self._producer.ingest_native_pdf_bytes(
            document_id=document_id,
            source_bytes=immutable_bytes,
            source_locator=source_locator,
            page_ids=page_ids,
        )
        cached = self._published_by_revision.get(base.revision.revision_id)
        if cached is not None:
            return cached

        snapshot = base.snapshot
        visible_ids: list[str] = []
        visible_aliases: list[tuple[str, str, str, tuple[float, ...]]] = []
        text_receipts: list[tuple[str, PdfTextIntegrityReceipt]] = []
        pdf: Optional[fitz.Document] = None
        try:
            for page_number in base.coverage.decoded_pages:
                page_index = int(page_number) - 1
                page_id = str(page_number)
                partition_id = f"page:{page_number}"
                visibility_cache_key = (
                    base.revision.source_sha256,
                    base.snapshot.snapshot_id,
                    int(page_number),
                    self._source_native_finish_text_shadow,
                    self._source_raster_text_receipt_replay,
                )
                derived = self._visibility_page_cache.get(visibility_cache_key)
                if derived is not None:
                    self._visibility_page_cache.move_to_end(visibility_cache_key)
                if derived is None:
                    if pdf is None:
                        pdf = fitz.open(stream=immutable_bytes, filetype="pdf")
                    page = pdf.load_page(page_index)
                    native_cached = self._producer._cached_native_page(
                        base.revision.source_sha256, int(page_number)
                    )
                    ready = ready_value(("page", int(page_number)), (
                        "visible", base.revision.source_sha256, int(page_number),
                        self._source_native_finish_text_shadow, self._source_raster_text_receipt_replay,
                    ))
                    if ready is not MISSING:
                        derived = ready
                    elif (self._producer._producer_method == "live-physical-net-wall"
                            and os.environ.get("PB_OWNER_NATIVE_PAGE_CACHE")
                            and native_cached is not None and not native_cached.failed
                            and native_cached.native_page is not None):
                        derived = _checkpoint_source_visibility_page(
                            page, source_sha256=base.revision.source_sha256,
                            native_page=native_cached.native_page,
                            source_native_finish_text_shadow=self._source_native_finish_text_shadow,
                            source_raster_text_receipt_replay=self._source_raster_text_receipt_replay,
                        )
                    else:
                        derived = _derive_visibility_page(
                            page,
                            native_page=(
                                None
                                if native_cached is None or native_cached.failed
                                else native_cached.native_page
                            ),
                            **({
                                "source_native_finish_text_shadow": True
                            } if self._source_native_finish_text_shadow else {}),
                            **({
                                "source_raster_text_receipt_replay": True
                            } if self._source_raster_text_receipt_replay else {}),
                        )
                    self._visibility_page_cache[visibility_cache_key] = derived
                    self._visibility_page_cache.move_to_end(visibility_cache_key)
                    while (
                        len(self._visibility_page_cache)
                        > _VISIBILITY_PAGE_CACHE_MAX_PAGES
                    ):
                        self._visibility_page_cache.popitem(last=False)

                for word in derived.words:
                    parent_id = _native_word_observation_id(
                        document_id=base.revision.document_id,
                        revision_id=base.revision.revision_id,
                        page_id=page_id,
                        partition_id=partition_id,
                        primitive_ref=word.primitive_ref,
                        raw_text=word.raw_text,
                        geometry=word.geometry,
                    )
                    text_receipts.append(
                        (
                            parent_id,
                            build_pdf_text_integrity_receipt(
                                parent_observation_id=parent_id,
                                document_id=base.revision.document_id,
                                revision_id=base.revision.revision_id,
                                source_sha256=base.revision.source_sha256,
                                page_id=page_id,
                                source_partition_id=partition_id,
                                geometry=word.geometry,
                                decision=word.decision,
                                block_no=word.block_no,
                                line_no=word.line_no,
                                word_no=word.word_no,
                            ),
                        )
                    )
                for segment in derived.visible_segments:
                    parent_ref = f"segment:{segment.raw_segment_id}"
                    parent_id = _native_parent_observation_id(
                        document_id=base.revision.document_id,
                        revision_id=base.revision.revision_id,
                        page_id=page_id,
                        partition_id=partition_id,
                        primitive_ref=parent_ref,
                        geometry=segment.geometry,
                    )
                    visible_ref = f"visible:{parent_ref}"
                    origin_kind = (
                        RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND
                        if VISIBILITY_PROVEN_RECTANGULAR_CLIP in segment.reason_codes
                        else VISIBLE_SEGMENT_ORIGIN_KIND
                    )
                    visible_id = _visible_observation_id(
                        document_id=base.revision.document_id,
                        revision_id=base.revision.revision_id,
                        page_id=page_id,
                        partition_id=partition_id,
                        primitive_ref=visible_ref,
                        parent_observation_id=parent_id,
                        geometry=segment.geometry,
                        origin_kind=origin_kind,
                    )
                    visible_aliases.append(
                        (
                            visible_id,
                            parent_id,
                            origin_kind,
                            tuple(float(value) for value in segment.geometry),
                        )
                    )
                    visible_ids.append(visible_id)
        finally:
            if pdf is not None:
                pdf.close()

        if visible_aliases:
            snapshot = self._producer.fork_derived_snapshot(
                document_id=base.revision.document_id,
                revision_id=base.revision.revision_id,
                base_snapshot_id=base.snapshot.snapshot_id,
                derived_observation_ids=visible_ids,
            )

        published = PublishedVisibleSourceSnapshot(
            revision=replace(base.revision),
            coverage=replace(base.coverage),
            snapshot=replace(snapshot),
            base_source_snapshot_id=base.snapshot.snapshot_id,
            visible_observation_ids=tuple(sorted(set(visible_ids))),
            text_observation_ids=tuple(sorted({item[0] for item in text_receipts})),
        )
        store = self._producer._store
        for visible_id, parent_id, origin_kind, geometry in visible_aliases:
            parent = store.observations.get(
                (published.snapshot.snapshot_id, parent_id)
            )
            if (
                parent is None
                or parent.observation_kind != "native_pdf_segment"
                or parent.origin_kind != "native"
                or tuple(parent.geometry) != geometry
                or origin_kind not in (
                    VISIBLE_SEGMENT_ORIGIN_KIND,
                    RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND,
                )
            ):
                raise RuntimeError(
                    f"{PRODUCER_INTEGRITY_FAILURE}: visible receipt missing parent"
                )
            self._visibility_receipts[
                (published.snapshot.snapshot_id, visible_id)
            ] = parent_id
            self._visible_origin_kinds[
                (published.snapshot.snapshot_id, visible_id)
            ] = origin_kind

        for observation_id, receipt in text_receipts:
            observation = store.observations.get(
                (published.snapshot.snapshot_id, observation_id)
            )
            if (
                observation is None
                or observation.observation_kind != "native_pdf_word"
                or observation.origin_kind != "native"
                or observation.observation_id != receipt.parent_observation_id
                or observation.document_id != receipt.document_id
                or observation.revision_id != receipt.revision_id
                or observation.source_sha256 != receipt.source_sha256
                or observation.page_id != receipt.page_id
                or observation.source_partition_id != receipt.source_partition_id
                or observation.raw_text != receipt.raw_text
                or tuple(observation.geometry) != tuple(receipt.geometry)
            ):
                raise RuntimeError(
                    f"{PRODUCER_INTEGRITY_FAILURE}: text integrity receipt parent mismatch"
                )
            key = (published.snapshot.snapshot_id, observation_id)
            prior = self._text_integrity_receipts.get(key)
            if prior is not None and prior != receipt:
                raise RuntimeError(
                    f"{PRODUCER_INTEGRITY_FAILURE}: text integrity receipt differs"
                )
            self._text_integrity_receipts[key] = receipt

        # The committed records and receipts are the source. The raw page
        # decode and the derived page used to build them are not read again.
        source_sha = published.revision.source_sha256
        for cache_key in [
            key for key in self._producer._native_page_decode_cache if key[0] == source_sha
        ]:
            self._producer._native_page_decode_cache.pop(cache_key, None)
        for cache_key in [
            key for key in self._visibility_page_cache if key[0] == source_sha
        ]:
            self._visibility_page_cache.pop(cache_key, None)

        self._published_by_revision[published.revision.revision_id] = published
        try:
            _REGISTERED_STORES_BY_SNAPSHOT[published.snapshot.snapshot_id] = self._producer._store
            _REGISTERED_STORES_BY_SNAPSHOT[published.revision.revision_id] = self._producer._store
        except Exception:
            pass
        if self._source_glyph_ledger_text_trust:
            self.upgrade_glyph_only_text(
                published.revision.revision_id, page_ids=page_ids)
        return published



    def augment_with_raster_visible_segments(
        self,
        revision_id: str,
        *,
        page_ids: Sequence[str] | None = None,
    ) -> PublishedVisibleSourceSnapshot:
        """Production entry: historical exact source API and identity policy."""
        return self._augment_with_raster_visible_segments_source_impl(
            revision_id, page_ids=page_ids,
        )

    def augment_with_unmeasured_g17_flanks_source_shadow(
        self,
        revision_id: str,
        *,
        page_ids: Sequence[str] | None = None,
    ) -> PublishedVisibleSourceSnapshot:
        """Produce one new source-ink-closed G17 capture in an isolated page.

        A previous ordinary or alternate page raster capture cannot silently
        be reused for this stronger source policy: the historical attempt
        marker does not encode which policy generated the source snapshot.
        Treat that reuse as a hard failure, NEVER an empty shadow result or
        a false claim that the new source wall has been investigated.
        """
        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            raise ValueError(OBSERVATION_UNAVAILABLE)
        if (
            not isinstance(page_ids, (list, tuple))
            or len(page_ids) != 1
            or type(page_ids[0]) is not str
            or not page_ids[0].isdecimal()
            or str(int(page_ids[0])) != page_ids[0]
            or int(page_ids[0]) < 1
        ):
            raise ValueError("G17 shadow requires one canonical source page")
        page = page_ids[0]
        # A still-byte-valid ORIGINAL PDF can belong to an obsolete source
        # revision. The optional new G17 ink-policy may never publish such
        # stale wall/host observations into the active physical source root.
        # This check deliberately precedes rendering and the attempt cache.
        if self._producer.current_revision_id(
            published.revision.document_id
        ) != str(revision_id):
            raise ValueError("original G17 source revision superseded or unauthenticated")
        decoded = {str(int(p)) for p in published.coverage.decoded_pages}
        if page not in decoded or int(page) in published.coverage.failed_pages:
            raise ValueError(OBSERVATION_UNAVAILABLE)
        if (str(revision_id), page) in self._raster_visibility_attempted_pages:
            raise RuntimeError(
                "G17 shadow requires a fresh source producer: "
                "prior raster page capture has a different or unknown policy"
            )
        return self._augment_with_raster_visible_segments_source_impl(
            revision_id, page_ids=(page,),
            include_unmeasured_ink_closed_flanks_shadow=True,
        )

    def fork_native_source_shadow(
        self, revision_id: str, *,
        raster_paired_outer_faces_shadow: bool = False,
        exact_g17_nomination_shadow: bool = False,
        include_revision_ancestry_shadow: bool = False,
        raster_double_face_negative_shadow: bool = False,
        raster_corner_framed_opening_shadow: bool = False,
    ):
        """Replay an independent source policy without rewriting this issuer.

        The fork has its own observation store, receipts, current snapshots and
        physical authorities. It reingests immutable original bytes using the
        original source locator and decoded-page addressing; no serialized wall,
        physical opening, signature or caller geometry is imported or aliased.
        Source roots after augmentation must remain explicitly distinct.
        """
        if any(type(flag) is not bool for flag in (
                raster_paired_outer_faces_shadow, exact_g17_nomination_shadow,
                include_revision_ancestry_shadow, raster_double_face_negative_shadow,
                raster_corner_framed_opening_shadow)):
            raise ValueError("source fork policies require explicit booleans")
        published = self.published_snapshot_for_revision(revision_id)
        if (published is None or self._producer.current_revision_id(
                published.revision.document_id) != revision_id):
            raise ValueError("source fork requires the current authenticated revision")
        revision = published.revision
        if revision.supersedes_revision_id is not None and not include_revision_ancestry_shadow:
            raise ValueError("source fork requires original revision ancestry replay")
        store = self._producer._store
        lineage = []
        cursor = revision
        seen = set()
        while cursor is not None:
            if (cursor.revision_id in seen or cursor.document_id != revision.document_id
                    or cursor.producer_method != revision.producer_method
                    or cursor.producer_version != revision.producer_version):
                raise ValueError("source fork revision ancestry is contradictory")
            seen.add(cursor.revision_id)
            payload = store.source_bytes_by_revision.get(cursor.revision_id)
            coverage = store.coverage_by_revision.get(cursor.revision_id)
            if type(payload) is not bytes or hashlib.sha256(payload).hexdigest() != cursor.source_sha256:
                raise ValueError("source fork original bytes unavailable or changed")
            if coverage is None or not coverage.decoded_pages or coverage.failed_pages:
                raise ValueError("source fork requires successfully decoded original pages")
            if (coverage.document_id != cursor.document_id or coverage.revision_id != cursor.revision_id
                    or type(coverage.total_pages) is not int or coverage.total_pages < 1
                    or coverage.state not in ("complete", "partial")
                    or any(type(p) is not int or not 1 <= p <= coverage.total_pages for p in coverage.decoded_pages)
                    or tuple(sorted(set(coverage.decoded_pages))) != coverage.decoded_pages
                    or (coverage.state == "complete" and coverage.decoded_pages != tuple(range(1, coverage.total_pages+1)))):
                raise ValueError("source fork original decode coverage is contradictory")
            lineage.append((cursor, payload, coverage))
            parent = cursor.supersedes_revision_id
            cursor = None if parent is None else store.revisions.get(parent)
            if parent is not None and cursor is None:
                raise ValueError("source fork revision ancestor unavailable")
        fork = SourceVisibilityProducer(
            producer_method=revision.producer_method,
            producer_version=revision.producer_version,
            raster_paired_outer_faces_shadow=raster_paired_outer_faces_shadow,
            exact_g17_nomination_shadow=exact_g17_nomination_shadow,
            raster_double_face_negative_shadow=raster_double_face_negative_shadow,
            raster_corner_framed_opening_shadow=raster_corner_framed_opening_shadow,
        )
        for ancestor, payload, coverage in reversed(lineage):
            replay = fork.ingest_native_pdf_bytes(
                document_id=ancestor.document_id, source_bytes=payload,
                source_locator=ancestor.source_locator,
                page_ids=None if coverage.state == "complete" else coverage.decoded_pages)
            if (replay.revision.revision_id != ancestor.revision_id
                    or replay.revision.supersedes_revision_id != ancestor.supersedes_revision_id
                    or fork._producer._store.coverage_by_revision.get(ancestor.revision_id) != coverage):
                raise ValueError("source fork revision ancestry changed during native replay")
        if self.published_snapshot_for_revision(revision_id) is not published:
            raise RuntimeError("source fork mutated original issuer")
        return fork, replay

    def _augment_with_raster_visible_segments_source_impl(
        self,
        revision_id: str,
        *,
        page_ids: Sequence[str] | None = None,
        include_unmeasured_ink_closed_flanks_shadow: bool = False,
    ) -> PublishedVisibleSourceSnapshot:
        """Original raster-visible source capture; shadow gate only if explicit."""
        if type(include_unmeasured_ink_closed_flanks_shadow) is not bool:
            raise TypeError("unmeasured G17 flank capture must be an explicit boolean")
        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            raise ValueError(OBSERVATION_UNAVAILABLE)

        old_snapshot_id = published.snapshot.snapshot_id
        pages_with_visible: set[str] = set()
        store = self._producer._store
        for observation_id in published.visible_observation_ids:
            parent_id = self._visibility_receipts.get((old_snapshot_id, observation_id))
            if parent_id is not None:
                observation = store.observations.get((old_snapshot_id, parent_id))
            else:
                observation = store.observations.get((old_snapshot_id, observation_id))
            if observation is None:
                raise RuntimeError(
                    f"{PRODUCER_INTEGRITY_FAILURE}: visible observation missing"
                )
            pages_with_visible.add(str(observation.page_id))

        snapshot = published.snapshot
        visible_ids = list(published.visible_observation_ids)
        new_receipts: dict[str, RasterSegmentVisibilityReceipt] = {}
        completed_attempts: set[tuple[str, str]] = set()

        decoded_page_ids = {
            str(int(value)) for value in published.coverage.decoded_pages
        }
        if page_ids is None:
            selected_page_ids = decoded_page_ids
        else:
            selected_page_ids = {
                str(page_id).strip()
                for page_id in page_ids
                if str(page_id).strip()
            }
            if not selected_page_ids:
                raise ValueError("page_ids must contain at least one source page")
            if not selected_page_ids <= decoded_page_ids:
                raise ValueError(OBSERVATION_UNAVAILABLE)

        for page_number in sorted(
            {int(value) for value in selected_page_ids}
        ):
            page_id = str(page_number)
            raster_attempt_key = (published.revision.revision_id, page_id)
            if raster_attempt_key in self._raster_visibility_attempted_pages:
                continue

            image_regions = self._producer.native_page_image_regions(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=snapshot.snapshot_id,
                page_id=page_id,
            )
            if page_id in pages_with_visible and not image_regions:
                continue

            # Opt-in: on a page with line work AND pictures, line work and text drawn over a picture already have native
            # observations, so picture walls are detected on the picture alone (never on the full render).
            picture_only = bool(self._raster_picture_detection_shadow and image_regions and page_id in pages_with_visible)
            png_bytes, page_parent = self._producer.render_native_page_png(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=snapshot.snapshot_id,
                page_id=page_id,
                dpi=float(RASTER_RENDER_DPI),
                **({"images_only": True} if picture_only else {}),
            )
            image_sha256 = hashlib.sha256(png_bytes).hexdigest()
            threshold_from = {}
            if picture_only:
                # Classify the picture's pixels with the full page's threshold: the same pixels read the same way.
                full_png = self._producer.render_native_page_png(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    source_sha256=published.revision.source_sha256,
                    snapshot_id=snapshot.snapshot_id,
                    page_id=page_id,
                    dpi=float(RASTER_RENDER_DPI),
                )[0]
                threshold_from = {"threshold_reference_png": full_png}
            segments = MISSING if picture_only else ready_value(
                ("page", page_number), ("raster_lines", image_sha256, RASTER_RENDER_DPI)
            )
            if segments is MISSING:
                segments = detect_axis_aligned_raster_segments(
                    png_bytes,
                    dpi=RASTER_RENDER_DPI,
                    **threshold_from,
                )
            # Once render + detection complete successfully, repeating the same
            # immutable revision/page cannot produce new source evidence.

            if page_id in pages_with_visible and image_regions:
                segments = tuple(
                    segment
                    for segment in segments
                    if _axis_aligned_geometry_fully_covered_by_rect_union(
                        segment.geometry_pt, image_regions
                    )
                )
            # Visibility publishes each proven source-owned primitive regardless
            # of whether enough neighbouring primitives exist to prove a wall or
            # opening. Object-completeness gates belong downstream. Re-sort using
            # the detector's historical v1 canonical ordering so detector output
            # iteration order cannot affect the frozen raster identity index.
            segments = tuple(
                sorted(
                    segments,
                    key=lambda segment: (
                        str(segment.orientation),
                        tuple(float(value) for value in segment.geometry_pt),
                        tuple(float(value) for value in segment.pixel_geometry),
                    ),
                )
            )

            # Supplemental geometry has its own frozen identity namespace;
            # existing ordinary render geometry and index order stay intact.
            families = [(segments, image_sha256, RASTER_RENDER_DPI,
                         RASTER_PICTURE_SEGMENT_IDENTITY_VERSION if picture_only
                         else RASTER_VISIBLE_SEGMENT_IDENTITY_VERSION,
                         RASTER_VISIBLE_SEGMENT_DETECTOR_VERSION, None)]
            if image_regions and published.raster_opening_primitive_observation_ids:
                # Source nomination is limited to the complete independently
                # proven raster-opening support inventory. Check that inventory
                # BEFORE expensive 300-DPI renders & unchanged-band detection:
                # pages with zero proven flanks/jambs cannot emit any
                # supplemental segment, so skipping dead 300-DPI renders is
                # 100% bit-exact with zero semantic or receipt difference.
                if include_unmeasured_ink_closed_flanks_shadow:
                    flank_boxes, partial_source_jambs, individual_ink_positive_boxes = self._proven_raster_opening_flank_boxes(
                        published, page_id,
                        include_unmeasured_ink_closed_flanks_shadow=True,
                        include_original_partial_jamb_receipts_shadow=True,
                    )
                else:
                    flank_boxes = self._proven_raster_opening_flank_boxes(
                        published, page_id,
                    )
                    partial_source_jambs = ()
                    individual_ink_positive_boxes = ()
                if flank_boxes or individual_ink_positive_boxes or partial_source_jambs:
                    render_args = dict(
                        document_id=published.revision.document_id,
                        revision_id=published.revision.revision_id,
                        source_sha256=published.revision.source_sha256,
                        snapshot_id=snapshot.snapshot_id, page_id=page_id,
                        dpi=float(RASTER_OPENING_PRIMITIVE_RENDER_DPI),
                        include_native_frame=True,
                    )
                    image_png, image_parent, image_frame = self._producer.render_native_page_png(
                        **render_args, images_only=True,
                    )
                    full_png, full_parent, full_frame = self._producer.render_native_page_png(**render_args)
                    if image_parent != full_parent or image_frame != full_frame:
                        raise RuntimeError(f"{PRODUCER_INTEGRITY_FAILURE}: raster render frames differ")
                    if int(image_frame.rotation) == 0:
                        if flank_boxes:
                            supplemental = detect_unchanged_terminal_band_segments(
                                image_png, full_png, dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                registration_scale=(self.raster_opening_registration_scale(
                                    published.revision.revision_id, page_id) or (1.0, 1.0)),
                            )
                            supplemental = tuple(s for s in supplemental
                                if _axis_aligned_geometry_fully_covered_by_rect_union(s.geometry_pt, image_regions)
                                and not band_segment_already_observed(s, segments,
                                    dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI, ordinary_dpi=RASTER_RENDER_DPI)
                                and any(_unchanged_segment_inside_flank(s, box,
                                    dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI) for box in flank_boxes))
                        else:
                            supplemental = ()
                        # Keep the existing normal two-ended source band family
                        # byte-for-byte and index-for-index. Short opening flanks
                        # have ONE original jamb end, so the ordinary detector's
                        # second-end closure cannot legitimately nominate them.
                        extra_one_ended = ()
                        new_band_duplicate = (
                            band_segment_exactly_observed
                            if self._exact_g17_nomination_shadow
                            else band_segment_already_observed
                        )
                        if include_unmeasured_ink_closed_flanks_shadow:
                            source_owned_new_boxes = tuple(sorted(
                                set(flank_boxes) | set(individual_ink_positive_boxes)
                            ))
                            if source_owned_new_boxes:
                                nominal = detect_original_one_ended_ink_band_segments(
                                    image_png, full_png,
                                    dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                    source_closed_flank_boxes=source_owned_new_boxes,
                                )
                                extra_one_ended = tuple(seg for seg in nominal
                                    if _axis_aligned_geometry_fully_covered_by_rect_union(
                                        seg.geometry_pt, image_regions)
                                    and not new_band_duplicate(
                                        seg,segments,dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                        ordinary_dpi=RASTER_RENDER_DPI)
                                    and not band_segment_already_observed(
                                        seg,supplemental,
                                        dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                        ordinary_dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI)
                                    and any(_unchanged_segment_inside_flank(
                                        seg, box, dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI
                                    ) for box in source_owned_new_boxes))
                        image_png_sha = hashlib.sha256(image_png).hexdigest()
                        full_png_sha = hashlib.sha256(full_png).hexdigest()
                        families.append((supplemental, image_png_sha,
                            RASTER_OPENING_PRIMITIVE_RENDER_DPI, UNCHANGED_BAND_IDENTITY_VERSION,
                            UNCHANGED_BAND_DETECTOR_VERSION, full_png_sha))
                        if extra_one_ended:
                            families.append((extra_one_ended, image_png_sha,
                                RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                (ORIGINAL_G17_EXACT_ONE_END_IDENTITY_VERSION
                                 if self._exact_g17_nomination_shadow
                                 else ORIGINAL_G17_ONE_END_SOURCE_IDENTITY_VERSION),
                                ORIGINAL_G17_ONE_END_SOURCE_DETECTOR_VERSION,
                                full_png_sha))
                        if partial_source_jambs:
                            partial = detect_original_jamb_anchored_ink_segments(
                                image_png, full_png, dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                original_source_jambs=partial_source_jambs,
                            )
                            partial = tuple(seg for seg in partial
                                if _axis_aligned_geometry_fully_covered_by_rect_union(
                                    seg.geometry_pt, image_regions)
                                and not new_band_duplicate(
                                    seg, segments,
                                    dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                    ordinary_dpi=RASTER_RENDER_DPI))
                            if partial:
                                families.append((
                                    partial, image_png_sha,
                                    RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                    (ORIGINAL_G17_EXACT_PARTIAL_IDENTITY_VERSION
                                     if self._exact_g17_nomination_shadow
                                     else ORIGINAL_G17_JAMB_PARTIAL_IDENTITY_VERSION),
                                    ORIGINAL_G17_JAMB_PARTIAL_DETECTOR_VERSION,
                                    full_png_sha,
                                ))
                            if self._exact_g17_nomination_shadow:
                                core_strips = detect_original_jamb_anchored_ink_segments(
                                    image_png, full_png, dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                    original_source_jambs=partial_source_jambs,
                                    core_strip_recovery_only=True,
                                )
                                core_strips = tuple(seg for seg in core_strips
                                    if _axis_aligned_geometry_fully_covered_by_rect_union(
                                        seg.geometry_pt, image_regions)
                                    and not any(band_segment_exactly_observed(
                                        seg, family, dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                        ordinary_dpi=family_dpi)
                                        for family, _, family_dpi, *_ in families))
                                if core_strips:
                                    families.append((core_strips, image_png_sha,
                                        RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                                        ORIGINAL_G17_CORE_STRIP_IDENTITY_VERSION,
                                        ORIGINAL_G17_CORE_STRIP_IDENTITY_VERSION, full_png_sha))

            segment_specs: list[dict[str, object]] = []
            visible_specs: list[dict[str, object]] = []
            page_receipts: list[
                tuple[str, RasterSegmentVisibilityReceipt]
            ] = []

            source_segments = [(index, segment, render_sha, render_dpi, identity_version,
                                detector_version, full_sha)
                              for family_segments, render_sha, render_dpi, identity_version,
                                  detector_version, full_sha in families
                              for index, segment in enumerate(family_segments)]
            if not source_segments:
                completed_attempts.add(raster_attempt_key)
                continue
            for index, segment, render_sha, render_dpi, identity_version, detector_version, full_sha in source_segments:
                segment_id = _raster_segment_observation_id(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    page_id=page_id,
                    partition_id=page_parent.source_partition_id,
                    image_sha256=render_sha,
                    identity_version=identity_version,
                    pixel_geometry=segment.pixel_geometry,
                    geometry=segment.geometry_pt,
                    index=index,
                    visibility_render_sha256=full_sha,
                )
                segment_ref = (
                    f"raster_segment:{render_sha}:"
                    f"{identity_version}:"
                    + (f"{full_sha}:" if full_sha is not None else "")
                    + str(index)
                )
                segment_specs.append(
                    {
                        "page_id": page_id,
                        "source_partition_id": page_parent.source_partition_id,
                        "observation_kind": RASTER_PDF_SEGMENT,
                        "source_primitive_ref": segment_ref,
                        "origin_kind": RASTER_SEGMENT_ORIGIN_KIND,
                        "parent_observation_ids": (
                            page_parent.observation_id,
                        ),
                        "raw_text": "",
                        "geometry": segment.geometry_pt,
                        "viewport_id": None,
                        "observation_id": segment_id,
                    }
                )

                visible_ref = f"visible:{segment_ref}"
                visible_id = _raster_visible_observation_id(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    page_id=page_id,
                    partition_id=page_parent.source_partition_id,
                    parent_observation_id=segment_id,
                    geometry=segment.geometry_pt,
                )
                visible_specs.append(
                    {
                        "page_id": page_id,
                        "source_partition_id": page_parent.source_partition_id,
                        "observation_kind": RASTER_PDF_VISIBLE_SEGMENT,
                        "source_primitive_ref": visible_ref,
                        "origin_kind": RASTER_VISIBLE_SEGMENT_ORIGIN_KIND,
                        "parent_observation_ids": (segment_id,),
                        "raw_text": "",
                        "geometry": segment.geometry_pt,
                        "viewport_id": None,
                        "observation_id": visible_id,
                    }
                )
                page_receipts.append(
                    (
                        visible_id,
                        RasterSegmentVisibilityReceipt(
                            parent_observation_id=segment_id,
                            page_parent_observation_id=page_parent.observation_id,
                            document_id=published.revision.document_id,
                            revision_id=published.revision.revision_id,
                            source_sha256=published.revision.source_sha256,
                            page_id=page_id,
                            source_partition_id=page_parent.source_partition_id,
                            image_sha256=render_sha,
                            dpi=render_dpi,
                            pixel_geometry=tuple(segment.pixel_geometry),
                            geometry=tuple(segment.geometry_pt),
                            detector_version=detector_version,
                            visibility_render_sha256=full_sha,
                        ),
                    )
                )

            snapshot = self._producer.publish_derived_observations(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                base_snapshot_id=snapshot.snapshot_id,
                observations=segment_specs,
            )
            snapshot = self._producer.publish_derived_observations(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                base_snapshot_id=snapshot.snapshot_id,
                observations=visible_specs,
            )
            for visible_id, receipt in page_receipts:
                visible_ids.append(visible_id)
                new_receipts[visible_id] = receipt
            completed_attempts.add(raster_attempt_key)

        if snapshot.snapshot_id == old_snapshot_id:
            self._raster_visibility_attempted_pages.update(completed_attempts)
            return published

        final_snapshot_id = snapshot.snapshot_id
        for observation_id in published.visible_observation_ids:
            native_parent = self._visibility_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if native_parent is not None:
                self._visibility_receipts[
                    (final_snapshot_id, observation_id)
                ] = native_parent
                origin_kind = self._visible_origin_kinds.get(
                    (old_snapshot_id, observation_id)
                )
                if origin_kind is None:
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                self._visible_origin_kinds[
                    (final_snapshot_id, observation_id)
                ] = origin_kind
            raster_receipt = self._raster_visibility_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if raster_receipt is not None:
                self._raster_visibility_receipts[
                    (final_snapshot_id, observation_id)
                ] = raster_receipt

        for observation_id in published.text_observation_ids:
            receipt = self._text_integrity_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if receipt is not None:
                self._text_integrity_receipts[
                    (final_snapshot_id, observation_id)
                ] = receipt

        for observation_id, receipt in new_receipts.items():
            self._raster_visibility_receipts[
                (final_snapshot_id, observation_id)
            ] = receipt
        for observation_id in published.raster_opening_primitive_observation_ids:
            receipt = self._raster_opening_primitive_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if receipt is not None:
                self._raster_opening_primitive_receipts[
                    (final_snapshot_id, observation_id)
                ] = receipt

        updated = PublishedVisibleSourceSnapshot(
            revision=replace(published.revision),
            coverage=replace(published.coverage),
            snapshot=replace(snapshot),
            base_source_snapshot_id=published.base_source_snapshot_id,
            visible_observation_ids=tuple(sorted(set(visible_ids))),
            text_observation_ids=tuple(published.text_observation_ids),
            ocr_tag_observation_ids=tuple(published.ocr_tag_observation_ids),
            raster_opening_primitive_observation_ids=tuple(
                published.raster_opening_primitive_observation_ids
            ),
        )
        self._published_by_revision[updated.revision.revision_id] = updated
        self._raster_visibility_attempted_pages.update(completed_attempts)
        return updated

    def _proven_raster_opening_flank_boxes(
        self, published, page_id, *,
        include_unmeasured_ink_closed_flanks_shadow: bool = False,
        include_original_partial_jamb_receipts_shadow: bool = False,
    ):
        """Nominate real source paint into raster capture, never a host or count.

        The default figured-area nomination stays byte-for-byte unchanged.
        Explicit shadow scope may also nominate otherwise unmeasured flanks,
        but ONLY after the original producer has independently re-proven both
        closed G17 face/end groups and solid unchanged source ink. This changes
        a shadow source snapshot and is not a commercial promotion.
        """
        if type(include_unmeasured_ink_closed_flanks_shadow) is not bool:
            raise TypeError("unmeasured G17 flank capture must be an explicit boolean")
        if type(include_original_partial_jamb_receipts_shadow) is not bool:
            raise TypeError("partial original G17 receipt flag must be boolean")
        if (include_original_partial_jamb_receipts_shadow
                and not include_unmeasured_ink_closed_flanks_shadow):
            raise ValueError("partial G17 original source requires opt-in")
        partial_jambs = set()
        individual_ink_positive_boxes = set()
        physical = self.physical_opening_authority()
        if self._raster_paired_outer_faces_shadow and not include_unmeasured_ink_closed_flanks_shadow:
            # Preserve the original 21/15/9/8 production-source capture
            # semantics when the paired-face hypothesis is observation-only.
            # For a deliberately isolated EXTRA G17 ink capture, the caller
            # explicitly selects the new opening policy and must separately
            # reprove complete old customer/physical issuer retention.
            if self._physical_source_capture_authority_cache is None:
                from pb_physical_opening_authority import PhysicalOpeningAuthority
                self._physical_source_capture_authority_cache = (
                    PhysicalOpeningAuthority.from_source_visibility_producer(
                        self, raster_paired_outer_faces_shadow=False
                    )
                )
            physical = self._physical_source_capture_authority_cache
        visibility = self.authority()
        # The existing source compiler reauthenticates the *complete* isolated
        # snapshot in one batch. A seed addresses that inventory; it does not
        # select an opening or omit competing source records.
        seed_selector = ObservationSelector(published.revision.document_id,
            published.revision.revision_id, published.revision.source_sha256,
            published.snapshot.snapshot_id, published.raster_opening_primitive_observation_ids[0])
        seed = visibility.resolve_raster_opening_primitive(seed_selector)
        if seed.status is not EvidenceResolutionStatus.CORROBORATED or seed.observation is None:
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        all_records, failures = physical._raster_primitive_snapshot_records(seed)
        if failures:
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
        records = tuple(r for r in all_records if r.page_id == page_id)
        selectors = {r.observation_id: replace(seed_selector, observation_id=r.observation_id)
                     for r in records}
        if not records:
            return ((), (), ()) if include_original_partial_jamb_receipts_shadow else ()
        # Enumerate all raw candidates from the existing compiler, not a
        # nearest/first support or a caller-narrowed candidate universe.
        candidates = physical._raster_framed_candidates_for(records[0], tuple(records))
        openings = {}
        # Only selectors that independently re-prove the exact original
        # physical identity may address that opening. Selecting min() over
        # ALL source members can choose a G17 support member whose own
        # existence proposition is unresolved or conflicting.
        original_positive_selectors: dict[str, list[str]] = {}
        for oid in sorted({oid for c in candidates for oid in c.source_observation_ids}):
            result = physical.prove_existence(selectors[oid])
            opening = result.existence_record
            if (result.status is EvidenceResolutionStatus.CORROBORATED
                    and opening is not None):
                prior = openings.get(opening.record_id)
                if prior is not None and prior != opening:
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                openings[opening.record_id] = opening
                original_positive_selectors.setdefault(opening.record_id, []).append(oid)
        by_id = {r.observation_id: r for r in records}
        boxes = set()
        from pb_opening_label_dimension_authority import OpeningLabelDimensionProducer
        labels = OpeningLabelDimensionProducer.from_source_visibility_producer(self)
        for opening in openings.values():
            # This recovery path addresses individually measurable source
            # objects. A complete independently authenticated dimension
            # product nominates capture; its numeric value never determines
            # geometry, role, host choice or any detector threshold.
            results = tuple(labels.publish_scope(selectors[oid])
                for oid in opening.source_observation_ids if oid in selectors)
            has_source_issued_area = any(
                r.status is EvidenceResolutionStatus.CORROBORATED
                and r.evidence is not None and r.evidence.area_m2 is not None
                for r in results
            )
            if not has_source_issued_area:
                if not include_unmeasured_ink_closed_flanks_shadow:
                    continue
                # The extra source capture is NOT controlled by an opening
                # label, benchmark item, or a guessed wall. It depends on the
                # exact producer-issued G17 physical identity and a separate
                # original-pixel source test. No partial flank may enter W2.
                from pb_opening_local_g17_wall_shadow import (
                    build_opening_local_g17_wall_shadow,
                )
                trusted_addresses = tuple(sorted(
                    original_positive_selectors.get(opening.record_id, ())
                ))
                if not trusted_addresses:
                    continue
                original_selector = selectors[trusted_addresses[0]]
                ink = build_opening_local_g17_wall_shadow(
                    self, original_selector,
                    original_ink_render_cache_shadow=True,
                )
                if (ink.physical_opening_id != opening.record_id
                        or len(ink.flanks) != 2):
                    continue
                if include_original_partial_jamb_receipts_shadow:
                    for flank in ink.flanks:
                        support = [by_id[oid] for oid in flank.source_observation_ids
                                   if oid in by_id]
                        faces = [r for r in support
                                 if r.observation_kind == RASTER_WALL_BAND_FACE]
                        ends = [r for r in support
                                if r.observation_kind == RASTER_WALL_BAND_END]
                        if len(support) != 3 or len(faces) != 2 or len(ends) != 1:
                            continue
                        a, b = (tuple(float(v) for v in x.geometry) for x in faces)
                        cap = tuple(float(v) for v in ends[0].geometry)
                        if (a[1] == a[3] and b[1] == b[3]
                                and a[0] == b[0] and a[2] == b[2]
                                and a[1] != b[1]):
                            off = sorted((a[1], b[1]))
                            if (cap[0] != cap[2] or cap[0] not in (a[0],a[2])
                                    or sorted((cap[1],cap[3])) != off):
                                continue
                            item=("horizontal",(a[0],off[0],a[2],off[1]),cap[0])
                        elif (a[0] == a[2] and b[0] == b[2]
                                and a[1] == b[1] and a[3] == b[3]
                                and a[0] != b[0]):
                            off = sorted((a[0], b[0]))
                            if (cap[1] != cap[3] or cap[1] not in (a[1],a[3])
                                    or sorted((cap[0],cap[2])) != off):
                                continue
                            item=("vertical",(off[0],a[1],off[1],a[3]),cap[1])
                        else:
                            continue
                        if flank.source_ink_supported:
                            individual_ink_positive_boxes.add((item[0],item[1]))
                        else:
                            partial_jambs.add(item)
                if not all(flank.source_ink_supported for flank in ink.flanks):
                    continue
            faces = [by_id[oid].geometry for oid in opening.source_observation_ids
                     if by_id[oid].observation_kind == RASTER_WALL_BAND_FACE]
            grouped = {}
            for x0, y0, x1, y1 in faces:
                if y0 == y1 and x0 < x1:
                    grouped.setdefault(('horizontal', x0, x1), []).append(y0)
                elif x0 == x1 and y0 < y1:
                    grouped.setdefault(('vertical', y0, y1), []).append(x0)
            for (axis, lo, hi), offsets in grouped.items():
                if len(offsets) == 2:
                    a, b = sorted(offsets)
                    box = (lo, a, hi, b) if axis == 'horizontal' else (a, lo, b, hi)
                    boxes.add((axis, box))
        if include_original_partial_jamb_receipts_shadow:
            return (
                tuple(sorted(boxes)),
                tuple(sorted(partial_jambs)),
                tuple(sorted(individual_ink_positive_boxes)),
            )
        return tuple(sorted(boxes))

    def augment_with_raster_opening_primitives(
        self,
        revision_id: str,
        *,
        page_ids: Sequence[str] | None = None,
    ) -> PublishedVisibleSourceSnapshot:
        """Publish source-owned raster primitives without granting opening authority.

        The renderer is producer-owned and images-only. Callers can address pages
        but cannot provide pixels, DPI, geometry, primitive roles, gaps, openings,
        hosts, dimensions, or quantities. Published primitives are intentionally
        isolated from visible_observation_ids so existing G17 paths cannot consume
        them until an explicit authority-promotion step does so.
        """

        published = self._published_by_revision.get(str(revision_id))
        if published is None:
            raise ValueError(OBSERVATION_UNAVAILABLE)

        old_snapshot_id = published.snapshot.snapshot_id
        snapshot = published.snapshot
        primitive_ids = list(
            published.raster_opening_primitive_observation_ids
        )
        new_receipts: dict[
            str, RasterOpeningPrimitiveVisibilityReceipt
        ] = {}

        decoded_page_ids = {
            str(int(value)) for value in published.coverage.decoded_pages
        }
        if page_ids is None:
            selected_page_ids = decoded_page_ids
        else:
            selected_page_ids = {
                str(page_id).strip()
                for page_id in page_ids
                if str(page_id).strip()
            }
            if not selected_page_ids:
                raise ValueError("page_ids must contain at least one source page")
            if not selected_page_ids <= decoded_page_ids:
                raise ValueError(OBSERVATION_UNAVAILABLE)

        for page_number in sorted({int(value) for value in selected_page_ids}):
            page_id = str(page_number)
            attempt_key = (published.revision.revision_id, page_id)
            if attempt_key in self._raster_opening_primitive_attempted_pages:
                continue

            image_regions, source_frame = self._producer.native_page_image_regions(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=snapshot.snapshot_id,
                page_id=page_id,
                include_native_frame=True,
            )
            if not image_regions or source_frame.rotation != 0:
                # Existing raster-opening evidence cannot be registered from
                # rotated images-only pixels. Preserve the original ABSTAIN
                # without cloning/redacting/rendering an unusable CAD page.
                self._raster_opening_primitive_attempted_pages.add(attempt_key)
                continue

            png_bytes, page_parent, native_frame = self._producer.render_native_page_png(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=snapshot.snapshot_id,
                page_id=page_id,
                dpi=float(RASTER_OPENING_PRIMITIVE_RENDER_DPI),
                include_native_frame=True,
                images_only=True,
            )
            self._raster_opening_primitive_attempted_pages.add(attempt_key)
            if int(getattr(native_frame, "rotation", 0) or 0) != 0:
                continue

            registration_scale = self.raster_opening_registration_scale(
                published.revision.revision_id,
                page_id,
            )
            primitives = detect_raster_opening_source_primitives(
                png_bytes,
                dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                registration_scale=(
                    registration_scale
                    if registration_scale is not None
                    else (1.0, 1.0)
                ),
            )
            if not primitives:
                continue
            render_sha256 = hashlib.sha256(png_bytes).hexdigest()

            parent_specs: list[dict[str, object]] = []
            visible_specs: list[dict[str, object]] = []
            page_receipts: list[
                tuple[str, RasterOpeningPrimitiveVisibilityReceipt]
            ] = []
            for index, primitive in enumerate(primitives):
                parent_id = _raster_opening_primitive_observation_id(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    page_id=page_id,
                    partition_id=page_parent.source_partition_id,
                    primitive=primitive,
                )
                parent_ref = (
                    f"raster_opening_primitive:{render_sha256}:"
                    f"{RASTER_OPENING_PRIMITIVE_IDENTITY_VERSION}:"
                    f"{primitive.primitive_kind}:{index}"
                )
                parent_specs.append(
                    {
                        "page_id": page_id,
                        "source_partition_id": page_parent.source_partition_id,
                        "observation_kind": RASTER_OPENING_PRIMITIVE_SEGMENT,
                        "source_primitive_ref": parent_ref,
                        "origin_kind": RASTER_OPENING_PRIMITIVE_ORIGIN_KIND,
                        "parent_observation_ids": (page_parent.observation_id,),
                        "raw_text": "",
                        "geometry": primitive.geometry_pt,
                        "viewport_id": None,
                        "observation_id": parent_id,
                    }
                )
                visible_id = _raster_opening_visible_primitive_id(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    page_id=page_id,
                    partition_id=page_parent.source_partition_id,
                    parent_observation_id=parent_id,
                    primitive=primitive,
                )
                visible_specs.append(
                    {
                        "page_id": page_id,
                        "source_partition_id": page_parent.source_partition_id,
                        "observation_kind": primitive.primitive_kind,
                        "source_primitive_ref": f"visible:{parent_ref}",
                        "origin_kind": RASTER_OPENING_VISIBLE_PRIMITIVE_ORIGIN_KIND,
                        "parent_observation_ids": (parent_id,),
                        "raw_text": "",
                        "geometry": primitive.geometry_pt,
                        "viewport_id": None,
                        "observation_id": visible_id,
                    }
                )
                page_receipts.append(
                    (
                        visible_id,
                        RasterOpeningPrimitiveVisibilityReceipt(
                            parent_observation_id=parent_id,
                            page_parent_observation_id=page_parent.observation_id,
                            document_id=published.revision.document_id,
                            revision_id=published.revision.revision_id,
                            source_sha256=published.revision.source_sha256,
                            page_id=page_id,
                            source_partition_id=page_parent.source_partition_id,
                            render_sha256=render_sha256,
                            primitive_kind=primitive.primitive_kind,
                            dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,
                            pixel_geometry=tuple(primitive.pixel_geometry),
                            geometry=tuple(primitive.geometry_pt),
                        ),
                    )
                )

            snapshot = self._producer.publish_derived_observations(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                base_snapshot_id=snapshot.snapshot_id,
                observations=parent_specs,
            )
            snapshot = self._producer.publish_derived_observations(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                base_snapshot_id=snapshot.snapshot_id,
                observations=visible_specs,
            )
            for visible_id, receipt in page_receipts:
                primitive_ids.append(visible_id)
                new_receipts[visible_id] = receipt

        if snapshot.snapshot_id == old_snapshot_id:
            return published

        final_snapshot_id = snapshot.snapshot_id
        for observation_id in published.visible_observation_ids:
            native_parent = self._visibility_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if native_parent is not None:
                self._visibility_receipts[(final_snapshot_id, observation_id)] = (
                    native_parent
                )
                origin_kind = self._visible_origin_kinds.get(
                    (old_snapshot_id, observation_id)
                )
                if origin_kind is None:
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                self._visible_origin_kinds[(final_snapshot_id, observation_id)] = (
                    origin_kind
                )
            raster_receipt = self._raster_visibility_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if raster_receipt is not None:
                self._raster_visibility_receipts[
                    (final_snapshot_id, observation_id)
                ] = raster_receipt

        for observation_id in published.text_observation_ids:
            text_receipt = self._text_integrity_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if text_receipt is not None:
                self._text_integrity_receipts[
                    (final_snapshot_id, observation_id)
                ] = text_receipt

        for observation_id in published.raster_opening_primitive_observation_ids:
            receipt = self._raster_opening_primitive_receipts.get(
                (old_snapshot_id, observation_id)
            )
            if receipt is not None:
                self._raster_opening_primitive_receipts[
                    (final_snapshot_id, observation_id)
                ] = receipt
        for observation_id, receipt in new_receipts.items():
            self._raster_opening_primitive_receipts[
                (final_snapshot_id, observation_id)
            ] = receipt

        updated = PublishedVisibleSourceSnapshot(
            revision=replace(published.revision),
            coverage=replace(published.coverage),
            snapshot=replace(snapshot),
            base_source_snapshot_id=published.base_source_snapshot_id,
            visible_observation_ids=tuple(published.visible_observation_ids),
            text_observation_ids=tuple(published.text_observation_ids),
            ocr_tag_observation_ids=tuple(published.ocr_tag_observation_ids),
            raster_opening_primitive_observation_ids=tuple(
                sorted(set(primitive_ids))
            ),
        )
        self._published_by_revision[updated.revision.revision_id] = updated
        return updated


def _bound_clone_matches(clone, record, snapshot) -> bool:
    """True when a returned frozen clone still matches the store record.

    snapshot_id and producer_generation are taken from the snapshot being
    read. Every other field must still equal the stored record, so an
    object.__setattr__ on the returned clone cannot be served again.
    """
    if type(clone) is type(record) is SourceObservationRecord:
        return (
            clone.snapshot_id == snapshot.snapshot_id
            and clone.producer_generation == snapshot.producer_generation
            and _SHARED_RECORD_FIELDS(clone) == _SHARED_RECORD_FIELDS(record)
        )
    for field in fields(type(clone)):
        value = getattr(clone, field.name)
        if field.name == "snapshot_id":
            if value != snapshot.snapshot_id:
                return False
        elif field.name == "producer_generation":
            if value != snapshot.producer_generation:
                return False
        elif getattr(record, field.name) != value:
            return False
    return True


_SHARED_RECORD_FIELDS = attrgetter(*(
    field.name for field in fields(SourceObservationRecord)
    if field.name not in ("snapshot_id", "producer_generation")
))


class SourceVisibilityAuthority:
    """Read-only authority for producer-receipted visible segment observations.

    Obtain instances from ``SourceVisibilityProducer.authority()``. Direct
    construction with caller-provided receipt maps is rejected.
    """

    def __init__(
        self,
        source_authority: SourceObservationAuthority,
        visibility_receipts: Mapping[tuple[str, str], str],
        raster_visibility_receipts: Mapping[
            tuple[str, str], RasterSegmentVisibilityReceipt
        ],
        raster_opening_primitive_receipts: Mapping[
            tuple[str, str], RasterOpeningPrimitiveVisibilityReceipt
        ],
        *,
        visible_origin_kinds: Mapping[tuple[str, str], str] | None = None,
        _seal: object = None,
    ) -> None:
        if _seal is not _VISIBILITY_AUTHORITY_SEAL:
            raise TypeError(
                "SourceVisibilityAuthority must be obtained from "
                "SourceVisibilityProducer.authority()"
            )
        self._source_authority = source_authority
        self._visibility_receipts = visibility_receipts
        self._raster_visibility_receipts = raster_visibility_receipts
        self._raster_opening_primitive_receipts = (
            raster_opening_primitive_receipts
        )
        self._visible_origin_kinds = (
            {} if visible_origin_kinds is None else visible_origin_kinds
        )

    def _blocked(self, reason: str) -> SourceObservationAuthorityResult:
        return SourceObservationAuthorityResult(
            status=EvidenceResolutionStatus.ABSTAINED,
            proposition=None,
            physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
            reason_codes=(reason,),
        )

    def _conflict(self, reason: str) -> SourceObservationAuthorityResult:
        return SourceObservationAuthorityResult(
            status=EvidenceResolutionStatus.CONFLICT,
            proposition=None,
            physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
            reason_codes=(reason,),
        )

    def resolve_raster_opening_primitive(
        self,
        selector: ObservationSelector,
    ) -> SourceObservationAuthorityResult:
        """Authenticate one isolated raster-opening source primitive.

        This reader proves source ownership only. A successful result is not a
        physical opening, host, dimension, or quantity proposition.
        """

        receipt = self._raster_opening_primitive_receipts.get(
            (selector.snapshot_id, selector.observation_id)
        )
        if receipt is None:
            return self._blocked(VISIBILITY_RECEIPT_UNAVAILABLE)

        result = self._source_authority.resolve(selector)
        observation = result.observation
        if (
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or observation is None
        ):
            return result
        if (
            observation.observation_kind not in RASTER_OPENING_VISIBLE_PRIMITIVE_KINDS
            or observation.observation_kind != receipt.primitive_kind
            or observation.origin_kind
            != RASTER_OPENING_VISIBLE_PRIMITIVE_ORIGIN_KIND
            or observation.viewport_id is not None
            or observation.derivation_parent_ids
            != (receipt.parent_observation_id,)
            or observation.document_id != receipt.document_id
            or observation.revision_id != receipt.revision_id
            or observation.source_sha256 != receipt.source_sha256
            or observation.page_id != receipt.page_id
            or observation.source_partition_id != receipt.source_partition_id
            or observation.raw_text
            or tuple(observation.geometry) != tuple(receipt.geometry)
        ):
            return self._conflict(PRODUCER_INTEGRITY_FAILURE)

        parent_result = self._source_authority.resolve(
            ObservationSelector(
                document_id=selector.document_id,
                revision_id=selector.revision_id,
                source_sha256=selector.source_sha256,
                snapshot_id=selector.snapshot_id,
                observation_id=receipt.parent_observation_id,
            )
        )
        parent = parent_result.observation
        if (
            parent_result.status is not EvidenceResolutionStatus.CORROBORATED
            or parent is None
            or parent.observation_kind != RASTER_OPENING_PRIMITIVE_SEGMENT
            or not _raster_opening_receipt_matches_parent(receipt, parent, observation)
            or parent.origin_kind != RASTER_OPENING_PRIMITIVE_ORIGIN_KIND
            or parent.derivation_parent_ids
            != (receipt.page_parent_observation_id,)
            or parent.document_id != observation.document_id
            or parent.revision_id != observation.revision_id
            or parent.source_sha256 != observation.source_sha256
            or parent.page_id != observation.page_id
            or parent.source_partition_id != observation.source_partition_id
            or parent.raw_text
            or parent.geometry != observation.geometry
            or observation.source_primitive_ref
            != f"visible:{parent.source_primitive_ref}"
        ):
            return self._conflict(VISIBILITY_PARENT_MISMATCH)

        page_result = self._source_authority.resolve(
            ObservationSelector(
                document_id=selector.document_id,
                revision_id=selector.revision_id,
                source_sha256=selector.source_sha256,
                snapshot_id=selector.snapshot_id,
                observation_id=receipt.page_parent_observation_id,
            )
        )
        page_parent = page_result.observation
        if (
            page_result.status is not EvidenceResolutionStatus.CORROBORATED
            or page_parent is None
            or page_parent.observation_kind != "native_pdf_page"
            or page_parent.origin_kind != "native"
            or page_parent.derivation_parent_ids
            or page_parent.document_id != observation.document_id
            or page_parent.revision_id != observation.revision_id
            or page_parent.source_sha256 != observation.source_sha256
            or page_parent.page_id != observation.page_id
            or page_parent.source_partition_id != observation.source_partition_id
        ):
            return self._conflict(VISIBILITY_PARENT_MISMATCH)
        return result

    def visible_observation_ids_for_snapshot(self, snapshot_id: str) -> frozenset[str]:
        """Return producer-receipted visible ids for one immutable snapshot.

        This is an addressing index only.  Consumers must still call
        ``resolve_visible`` for every returned id before using its observation.
        """
        snapshot_id = str(snapshot_id)
        ids = {
            observation_id
            for (receipt_snapshot_id, observation_id) in self._visibility_receipts
            if receipt_snapshot_id == snapshot_id
        }
        ids.update(
            observation_id
            for (receipt_snapshot_id, observation_id) in self._raster_visibility_receipts
            if receipt_snapshot_id == snapshot_id
        )
        return frozenset(ids)

    def raster_visible_observation_ids_for_page(
        self, snapshot_id: str, page_id: str
    ) -> frozenset[str]:
        """Address raster-segment receipts without authenticating their claims.

        ``resolve_visible`` takes its native branch whenever a native receipt
        exists; that branch cannot yield RASTER_PDF_VISIBLE_SEGMENT. Other
        missing/foreign-page raster receipts cannot yield such a line on this
        page either. Every retained ID still requires full resolve_visible.
        """
        snapshot_id, page_id = str(snapshot_id), str(page_id)
        return frozenset(
            observation_id
            for (receipt_snapshot_id, observation_id), receipt
            in self._raster_visibility_receipts.items()
            if receipt_snapshot_id == snapshot_id
            and self._visibility_receipts.get((snapshot_id, observation_id)) is None
            and str(receipt.page_id) == page_id
        )

    def raster_opening_primitive_observation_ids_for_snapshot(
        self, snapshot_id: str
    ) -> frozenset[str]:
        """Address isolated raster observations without granting authority.

        Include the sealed snapshot inventory as well as the receipt index so
        a missing receipt cannot hide an opening from a completeness audit.
        Every returned ID must still pass ``resolve_visible``.
        """
        snapshot_id = str(snapshot_id)
        ids = {
            observation_id
            for receipt_snapshot_id, observation_id
            in self._raster_opening_primitive_receipts
            if receipt_snapshot_id == snapshot_id
        }
        store = self._source_authority._store
        snapshot = store.snapshots.get(snapshot_id)
        if snapshot is not None:
            for observation_id in snapshot.observation_ids:
                record = store.observations.get((snapshot_id, observation_id))
                if (
                    record is None
                    or record.origin_kind
                    == RASTER_OPENING_VISIBLE_PRIMITIVE_ORIGIN_KIND
                ):
                    ids.add(observation_id)
        return frozenset(ids)

    def visible_observation_ids_for_page(
        self,
        snapshot_id: str,
        page_id: str,
    ) -> frozenset[str]:
        """Return receipt-backed visible ids addressable to one source page.

        Addressing is not authority. Every returned id must still pass
        resolve_visible() before its observation can be used.
        """
        snapshot_id = str(snapshot_id)
        page_id = str(page_id)
        store = self._source_authority._store
        snapshot = store.snapshots.get(snapshot_id)
        if snapshot is None:
            return frozenset()

        ids: set[str] = set()
        for receipt_snapshot_id, observation_id in self._visibility_receipts:
            if receipt_snapshot_id != snapshot_id:
                continue
            parent_id = self._visibility_receipts[(receipt_snapshot_id, observation_id)]
            record = store.observations.get((snapshot_id, parent_id))
            if (
                record is not None
                and str(record.page_id) == page_id
                and store.snapshot_contains_observation(snapshot, parent_id)
            ):
                ids.add(str(observation_id))
        for (
            receipt_snapshot_id,
            observation_id,
        ), receipt in self._raster_visibility_receipts.items():
            if (
                receipt_snapshot_id == snapshot_id
                and str(receipt.page_id) == page_id
            ):
                record = store.observations.get((snapshot_id, observation_id))
                if (
                    record is not None
                    and str(record.page_id) == page_id
                    and store.snapshot_contains_observation(
                        snapshot, observation_id
                    )
                ):
                    ids.add(str(observation_id))
        return frozenset(ids)

    def _reusable_visible_rows(
        self,
        store,
        snapshot_id: str,
        snapshot,
        published: "PublishedVisibleSourceSnapshot",
    ):
        """Return the prior bound rows only while every store object is unchanged.

        A mutated returned clone, a replaced record, or a replaced receipt misses
        and the caller rebuilds from the store. That keeps the batch exit check
        able to see a row that was changed after it was first returned.
        """
        cached = store.visible_authentication_cache.get(snapshot_id)
        if cached is None:
            return None
        cached_snapshot, identity, rows = cached
        visible_ids = tuple(str(item) for item in published.visible_observation_ids)
        if cached_snapshot is not snapshot or len(identity) != len(visible_ids):
            return None
        for item, observation_id in zip(identity, visible_ids):
            key = (snapshot_id, observation_id)
            record = store.observations.get(key)
            native = self._visibility_receipts.get(key)
            raster = self._raster_visibility_receipts.get(key)
            if native is None and raster is None:
                return None
            if raster is None:
                parent = store.observations.get((snapshot_id, native))
                page_parent = None
                if parent is None:
                    return None
            else:
                if record is None:
                    return None
                parent = store.observations.get(
                    (snapshot_id, raster.parent_observation_id)
                )
                page_parent = store.observations.get(
                    (snapshot_id, raster.page_parent_observation_id)
                )
            (
                cached_id, cached_record, cached_native, cached_raster,
                cached_parent, cached_page_parent,
            ) = item
            # A native visible line is not a second stored record. Reuse holds
            # while the native parent object and the receipt are unchanged.
            alias = native is not None and record is None
            if (
                cached_id != observation_id
                or (not alias and cached_record is not record)
                or cached_native is not native
                or cached_raster is not raster
                or cached_parent is not parent
                or cached_page_parent is not page_parent
                or (native is not None and item[1].origin_kind !=
                    self._visible_origin_kinds.get(key))
            ):
                return None
        for (observation_id, bound), item in zip(rows, identity):
            if observation_id != item[0] or not _bound_clone_matches(
                bound, item[1], snapshot
            ):
                return None
        # Python may return the same tuple from tuple() or a full slice.
        # Unpacking builds a distinct exit tuple while the bound records stay
        # shared, so the universe is not cloned again.
        return (*rows,)

    def _remember_page_index(
        self, store, snapshot_id, snapshot, published, page_ids, receipts
    ) -> None:
        ensure_observations = getattr(store.observations, "ensure_flat", None)
        ensure_fingerprints = getattr(store.record_fingerprints, "ensure_flat", None)
        if ensure_observations is None or ensure_fingerprints is None:
            store.visible_page_index.pop(snapshot_id, None)
            return
        observations = ensure_observations(snapshot_id)
        fingerprints = ensure_fingerprints(snapshot_id)
        if observations is None or fingerprints is None:
            store.visible_page_index.pop(snapshot_id, None)
            return
        # These are disposable flat-map read indices, not source history.
        # Keeping an older index would pin its entire flattened snapshot
        # after the observation store deliberately releases that read cache.
        store.visible_page_index.clear()
        store.visible_page_bound_rows = None
        store.visible_page_index[snapshot_id] = (
            published,
            snapshot,
            observations,
            fingerprints,
            {page_id: tuple(ids) for page_id, ids in page_ids.items()},
            tuple((observation_id, native, raster,
                   self._visible_origin_kinds.get((snapshot_id, observation_id)))
                  for observation_id, native, raster in receipts),
            self._receipt_tables_now(),
        )

    def _receipt_tables_now(self) -> tuple | None:
        """Each receipt table with its write count, or None when a table does not count its writes."""
        tables = (self._visibility_receipts, self._raster_visibility_receipts, self._visible_origin_kinds)
        if any(type(table) is not _ChangeCountedReceipts for table in tables):
            return None
        return tuple((table, table.changes) for table in tables)

    def visible_observations_on_pages(
        self, published: "PublishedVisibleSourceSnapshot", page_ids: Sequence[str],
    ) -> dict[str, SourceObservationRecord] | None:
        """Every visible observation on these pages, or None when any visible line of the source does not resolve.

        The whole visible source is authenticated together, so a caller that gets None resolves each line by itself
        and sees which one failed and why."""
        if type(published) is not PublishedVisibleSourceSnapshot:
            return None
        found: dict[str, SourceObservationRecord] = {}
        try:
            for page_id in page_ids:
                found.update(self.authenticated_visible_observations(published, bind_page_id=str(page_id)))
        except RuntimeError:
            return None
        return found

    def _reusable_page_rows(
        self, store, snapshot_id, snapshot, published, bind_page_id: str
    ):
        cached = store.visible_page_index.get(snapshot_id)
        if cached is None:
            return None
        (
            cached_published,
            cached_snapshot,
            observations,
            fingerprints,
            ids_by_page,
            receipts,
            tables,
        ) = cached
        if cached_published is not published or cached_snapshot is not snapshot:
            return None
        observation_snaps = getattr(store.observations, "_snaps", None)
        fingerprint_snaps = getattr(store.record_fingerprints, "_snaps", None)
        if observation_snaps is None or fingerprint_snaps is None:
            return None
        observation_snap = observation_snaps.get(snapshot_id)
        fingerprint_snap = fingerprint_snaps.get(snapshot_id)
        if (
            observation_snap is None
            or fingerprint_snap is None
            or observation_snap.flat is not observations
            or fingerprint_snap.flat is not fingerprints
        ):
            return None
        now = self._receipt_tables_now()
        unwritten = tables is not None and now is not None and all(
            table is then and changes == count for (table, changes), (then, count) in zip(now, tables)
        )
        # No receipt was written since they were all compared: comparing them again finds the same objects.
        for observation_id, parent, raster, origin in () if unwritten else receipts:
            if (
                self._visibility_receipts.get((snapshot_id, observation_id))
                is not parent
                or self._raster_visibility_receipts.get(
                    (snapshot_id, observation_id)
                )
                is not raster
                or self._visible_origin_kinds.get((snapshot_id, observation_id))
                != origin
            ):
                return None
        prior = store.visible_page_bound_rows
        if (prior is not None and prior[0] == snapshot_id
                and prior[1] == bind_page_id
                and prior[2] is observations and prior[3] is fingerprints):
            prior_rows, witnesses = prior[4:]
            valid = len(prior_rows) == len(witnesses)
            for (observation_id, bound), witness in zip(prior_rows, witnesses):
                (saved_id, saved_record, saved_native, saved_origin,
                 saved_parent, saved_page_parent, private_view) = witness
                key = (snapshot_id, observation_id)
                native = self._visibility_receipts.get(key)
                raster = self._raster_visibility_receipts.get(key)
                parent_id = native if native is not None else (
                    None if raster is None else raster.parent_observation_id
                )
                page_parent_id = None if raster is None else raster.page_parent_observation_id
                if (observation_id != saved_id
                        or observations.get(observation_id) is not saved_record
                        or native != saved_native
                        or self._visible_origin_kinds.get(key) != saved_origin
                        or observations.get(parent_id) is not saved_parent
                        or observations.get(page_parent_id) is not saved_page_parent
                        or not _bound_clone_matches(bound, private_view, snapshot)):
                    valid = False
                    break
            if valid:
                return (*prior_rows,)
            return None
        rows: list[tuple[str, object]] = []
        witnesses: list[tuple] = []
        for observation_id in ids_by_page.get(bind_page_id, ()):
            record = observations.get(observation_id)
            key = (snapshot_id, observation_id)
            native = self._visibility_receipts.get(key)
            raster = self._raster_visibility_receipts.get(key)
            origin_kind = self._visible_origin_kinds.get(key)
            parent_id = native if native is not None else (
                None if raster is None else raster.parent_observation_id
            )
            parent = observations.get(parent_id)
            page_parent = None if raster is None else observations.get(
                raster.page_parent_observation_id
            )
            stored_record = record
            if record is None:
                if parent is None or origin_kind is None:
                    return None
                record = _native_visible_alias(
                    parent, snapshot, observation_id, origin_kind
                )
            rows.append((observation_id, _bind_record_to_snapshot(record, snapshot)))
            witnesses.append((observation_id, stored_record, native, origin_kind,
                              parent, page_parent, record))
        result = tuple(rows)
        store.visible_page_bound_rows = (
            snapshot_id, bind_page_id, observations, fingerprints,
            result, tuple(witnesses),
        )
        return result

    def authenticated_visible_observations(
        self,
        published: "PublishedVisibleSourceSnapshot",
        *,
        bind_page_id: str | None = None,
    ) -> tuple[tuple[str, object], ...]:
        """Bulk-authenticate the producer-owned visible universe for one snapshot.

        This is semantically equivalent to resolving every visible id separately,
        but validates shared revision/source/snapshot integrity once and reuses
        the producer-owned identity-bound verified-record cache. Cache misses or
        replaced/tampered records fall back to scalar source authority validation.
        Receipt and full parent-lineage predicates remain unchanged.
        """
        if type(published) is not PublishedVisibleSourceSnapshot:
            raise TypeError("published must be PublishedVisibleSourceSnapshot")

        store = self._source_authority._store
        document_id = str(published.revision.document_id)
        revision_id = str(published.revision.revision_id)
        source_sha256 = str(published.revision.source_sha256)
        snapshot_id = str(published.snapshot.snapshot_id)

        current = store.current_revision_by_document.get(document_id)
        revision = store.revisions.get(revision_id)
        source_bytes = store.source_bytes_by_revision.get(revision_id)
        snapshot = store.snapshots.get(snapshot_id)
        if (
            current != revision_id
            or revision is None
            or source_bytes is None
            or revision.source_sha256 != source_sha256
            or not store.source_bytes_match_revision(
                revision_id, source_bytes, source_sha256
            )
            or snapshot is None
            or snapshot.document_id != document_id
            or snapshot.revision_id != revision_id
            or snapshot.source_sha256 != source_sha256
        ):
            raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)

        # A page proof still checks every visible observation. After one
        # successful check, a later page keeps a bound copy of that page only
        # while the snapshot's records and receipts are still the same objects.
        if bind_page_id is not None:
            # A prior whole-source clone hint may belong to an older snapshot.
            # Page proofs retain only their bounded page representation.
            store.visible_authentication_cache.clear()
            reused_page = self._reusable_page_rows(
                store, snapshot_id, snapshot, published, str(bind_page_id)
            )
            if reused_page is not None:
                return reused_page
        else:
            store.visible_page_bound_rows = None
            reused = self._reusable_visible_rows(
                store, snapshot_id, snapshot, published
            )
            if reused is not None:
                return reused

        def _record(observation_id: str):
            observation_id = str(observation_id)
            key = (snapshot_id, observation_id)
            record = store.observations.get(key)
            if record is None or not store.snapshot_contains_observation(
                snapshot, observation_id
            ):
                raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            expected = store.record_fingerprints.get(key)
            cached = store.verified_resolution_cache.get(key)
            cache_hit = (
                expected is not None
                and cached is not None
                and cached[0] is revision
                and cached[1] is snapshot
                and cached[2] is record
                and cached[3] == expected
                and all(
                    (snapshot_id, parent_id) in store.observations
                    for parent_id in record.derivation_parent_ids
                )
            )
            if not cache_hit and not committed_record_is_trusted(
                store, snapshot_id, record, expected
            ):
                resolved = self._source_authority.resolve(
                    ObservationSelector(
                        document_id=document_id,
                        revision_id=revision_id,
                        source_sha256=source_sha256,
                        snapshot_id=snapshot_id,
                        observation_id=observation_id,
                    )
                )
                if (
                    resolved.status is not EvidenceResolutionStatus.CORROBORATED
                    or resolved.observation is None
                ):
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                record = store.observations.get(key)
                if record is None:
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
            return record

        rows: list[tuple[str, object]] = []
        identity: list[tuple] = []
        page_ids: dict[str, list[str]] = {}
        receipts: list[tuple] = []
        for observation_id in published.visible_observation_ids:
            observation_id = str(observation_id)
            expected_parent = self._visibility_receipts.get(
                (snapshot_id, observation_id)
            )
            raster_receipt = self._raster_visibility_receipts.get(
                (snapshot_id, observation_id)
            )
            if expected_parent is None and raster_receipt is None:
                raise RuntimeError(VISIBILITY_RECEIPT_UNAVAILABLE)

            if expected_parent is not None:
                parent = _record(expected_parent)
                origin_kind = self._visible_origin_kinds.get(
                    (snapshot_id, observation_id)
                )
                if origin_kind not in (
                    VISIBLE_SEGMENT_ORIGIN_KIND,
                    RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND,
                ):
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                if not _native_visible_alias_identity_holds(
                    parent, observation_id, origin_kind
                ):
                    raise RuntimeError(VISIBILITY_PARENT_MISMATCH)
                page_parent = None
                page_key = str(parent.page_id)
                if bind_page_id is not None and page_key != str(bind_page_id):
                    if (
                        parent.observation_kind != "native_pdf_segment"
                        or parent.origin_kind != "native"
                    ):
                        raise RuntimeError(VISIBILITY_PARENT_MISMATCH)
                    page_ids.setdefault(page_key, []).append(observation_id)
                    receipts.append((observation_id, expected_parent, raster_receipt))
                    continue
                observation = _native_visible_alias(
                    parent, snapshot, observation_id, origin_kind
                )
                if (
                    observation.observation_kind != NATIVE_PDF_VISIBLE_SEGMENT
                    or observation.origin_kind not in (
                        VISIBLE_SEGMENT_ORIGIN_KIND,
                        RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND,
                    )
                    or observation.viewport_id is not None
                    or observation.derivation_parent_ids != (expected_parent,)
                    or parent.observation_kind != "native_pdf_segment"
                    or parent.origin_kind != "native"
                    or parent.document_id != observation.document_id
                    or parent.revision_id != observation.revision_id
                    or parent.source_sha256 != observation.source_sha256
                    or parent.page_id != observation.page_id
                    or parent.source_partition_id != observation.source_partition_id
                    or parent.geometry != observation.geometry
                    or observation.source_primitive_ref
                    != f"visible:{parent.source_primitive_ref}"
                ):
                    raise RuntimeError(VISIBILITY_PARENT_MISMATCH)
            else:
                observation = _record(observation_id)
                assert raster_receipt is not None
                if (
                    observation.observation_kind != RASTER_PDF_VISIBLE_SEGMENT
                    or observation.origin_kind != RASTER_VISIBLE_SEGMENT_ORIGIN_KIND
                    or observation.viewport_id is not None
                    or observation.derivation_parent_ids
                    != (raster_receipt.parent_observation_id,)
                    or observation.document_id != raster_receipt.document_id
                    or observation.revision_id != raster_receipt.revision_id
                    or observation.source_sha256 != raster_receipt.source_sha256
                    or observation.page_id != raster_receipt.page_id
                    or observation.source_partition_id
                    != raster_receipt.source_partition_id
                    or tuple(observation.geometry) != tuple(raster_receipt.geometry)
                ):
                    raise RuntimeError(PRODUCER_INTEGRITY_FAILURE)
                parent = _record(raster_receipt.parent_observation_id)
                if (
                    parent.observation_kind != RASTER_PDF_SEGMENT
                    or not _raster_segment_receipt_matches_parent(raster_receipt, parent)
                    or parent.origin_kind != RASTER_SEGMENT_ORIGIN_KIND
                    or parent.derivation_parent_ids
                    != (raster_receipt.page_parent_observation_id,)
                    or parent.document_id != observation.document_id
                    or parent.revision_id != observation.revision_id
                    or parent.source_sha256 != observation.source_sha256
                    or parent.page_id != observation.page_id
                    or parent.source_partition_id != observation.source_partition_id
                    or parent.geometry != observation.geometry
                    or observation.source_primitive_ref
                    != f"visible:{parent.source_primitive_ref}"
                ):
                    raise RuntimeError(VISIBILITY_PARENT_MISMATCH)
                page_parent = _record(raster_receipt.page_parent_observation_id)
                if (
                    page_parent.observation_kind != "native_pdf_page"
                    or page_parent.origin_kind != "native"
                    or page_parent.derivation_parent_ids
                    or page_parent.document_id != observation.document_id
                    or page_parent.revision_id != observation.revision_id
                    or page_parent.source_sha256 != observation.source_sha256
                    or page_parent.page_id != observation.page_id
                    or page_parent.source_partition_id != observation.source_partition_id
                ):
                    raise RuntimeError(VISIBILITY_PARENT_MISMATCH)

            page_key = str(observation.page_id)
            page_ids.setdefault(page_key, []).append(observation_id)
            receipts.append((observation_id, expected_parent, raster_receipt))
            if bind_page_id is not None and page_key != str(bind_page_id):
                continue
            bound = _bind_record_to_snapshot(observation, snapshot)
            rows.append((observation_id, bound))
            identity.append((
                observation_id,
                observation,
                expected_parent,
                raster_receipt,
                parent,
                page_parent,
            ))
        self._remember_page_index(
            store, snapshot_id, snapshot, published, page_ids, receipts
        )
        if bind_page_id is not None:
            # The first full proof already built private aliases. Retain only
            # its requested page, with distinct returned clones for mutation
            # detection on the next entry/exit proof.
            page_index = store.visible_page_index.get(snapshot_id)
            if page_index is not None:
                observations, fingerprints = page_index[2:4]
                witnesses = tuple(
                    (observation_id, observations.get(observation_id), native,
                     self._visible_origin_kinds.get((snapshot_id, observation_id)),
                     parent, page_parent, observation)
                    for (observation_id, observation, native, _raster,
                         parent, page_parent) in identity
                )
                store.visible_page_bound_rows = (
                    snapshot_id, str(bind_page_id), observations, fingerprints,
                    tuple(rows), witnesses,
                )
            return tuple(rows)
        store.visible_authentication_cache.clear()
        store.visible_authentication_cache[snapshot_id] = (
            snapshot, tuple(identity), tuple(rows),
        )
        return tuple(rows)

    def resolve_visible(self, selector: ObservationSelector) -> SourceObservationAuthorityResult:
        expected_parent = self._visibility_receipts.get(
            (selector.snapshot_id, selector.observation_id)
        )
        raster_receipt = self._raster_visibility_receipts.get(
            (selector.snapshot_id, selector.observation_id)
        )
        if expected_parent is None and raster_receipt is None:
            return self._blocked(VISIBILITY_RECEIPT_UNAVAILABLE)

        if expected_parent is not None and (
            selector.snapshot_id, selector.observation_id
        ) not in self._source_authority._store.observations:
            parent_result = self._source_authority.resolve(
                ObservationSelector(
                    document_id=selector.document_id,
                    revision_id=selector.revision_id,
                    source_sha256=selector.source_sha256,
                    snapshot_id=selector.snapshot_id,
                    observation_id=expected_parent,
                )
            )
            parent = parent_result.observation
            if parent_result.status != EvidenceResolutionStatus.CORROBORATED:
                # The visible line is a read view of this native record, so it fails exactly as the stored visible
                # record used to: a stale revision stays stale_revision, an integrity conflict stays a conflict.
                return parent_result
            if parent is None:
                return self._blocked(OBSERVATION_UNAVAILABLE)
            origin_kind = self._visible_origin_kinds.get(
                (selector.snapshot_id, selector.observation_id)
            )
            if origin_kind not in (
                VISIBLE_SEGMENT_ORIGIN_KIND,
                RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND,
            ):
                return self._conflict(PRODUCER_INTEGRITY_FAILURE)
            if (
                parent.observation_kind != "native_pdf_segment"
                or parent.origin_kind != "native"
                or parent_result.snapshot is None
            ):
                return self._conflict(VISIBILITY_PARENT_MISMATCH)
            if not _native_visible_alias_identity_holds(
                parent, selector.observation_id, origin_kind
            ):
                return self._conflict(VISIBILITY_PARENT_MISMATCH)
            observation = _native_visible_alias(
                parent,
                parent_result.snapshot,
                selector.observation_id,
                origin_kind,
            )
            if (
                parent.document_id != observation.document_id
                or parent.revision_id != observation.revision_id
                or parent.source_sha256 != observation.source_sha256
                or parent.page_id != observation.page_id
                or parent.source_partition_id != observation.source_partition_id
                or parent.geometry != observation.geometry
                or observation.source_primitive_ref
                != f"visible:{parent.source_primitive_ref}"
                or observation.derivation_parent_ids != (expected_parent,)
            ):
                return self._conflict(VISIBILITY_PARENT_MISMATCH)
            return _clone_result(
                parent_result,
                proposition=VISIBLE_SOURCE_OBSERVATION_EXISTS,
                reason_codes=("producer_owned_visible_source_observation_resolved",),
                observation=observation,
            )

        result = self._source_authority.resolve(selector)
        observation = result.observation
        if observation is None or result.status != EvidenceResolutionStatus.CORROBORATED:
            return result

        if expected_parent is not None:
            if (
                observation.observation_kind != NATIVE_PDF_VISIBLE_SEGMENT
                or observation.origin_kind not in (
                    VISIBLE_SEGMENT_ORIGIN_KIND,
                    RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND,
                )
                or observation.viewport_id is not None
                or observation.derivation_parent_ids != (expected_parent,)
            ):
                return self._conflict(PRODUCER_INTEGRITY_FAILURE)

            parent_result = self._source_authority.resolve(
                ObservationSelector(
                    document_id=selector.document_id,
                    revision_id=selector.revision_id,
                    source_sha256=selector.source_sha256,
                    snapshot_id=selector.snapshot_id,
                    observation_id=expected_parent,
                )
            )
            parent = parent_result.observation
            if parent is None or parent_result.status != EvidenceResolutionStatus.CORROBORATED:
                return self._blocked(OBSERVATION_UNAVAILABLE)
            if (
                parent.observation_kind != "native_pdf_segment"
                or parent.origin_kind != "native"
                or parent.document_id != observation.document_id
                or parent.revision_id != observation.revision_id
                or parent.source_sha256 != observation.source_sha256
                or parent.page_id != observation.page_id
                or parent.source_partition_id != observation.source_partition_id
                or parent.geometry != observation.geometry
                or observation.source_primitive_ref
                != f"visible:{parent.source_primitive_ref}"
            ):
                return self._conflict(VISIBILITY_PARENT_MISMATCH)
        else:
            assert raster_receipt is not None
            if (
                observation.observation_kind != RASTER_PDF_VISIBLE_SEGMENT
                or observation.origin_kind != RASTER_VISIBLE_SEGMENT_ORIGIN_KIND
                or observation.viewport_id is not None
                or observation.derivation_parent_ids
                != (raster_receipt.parent_observation_id,)
                or observation.document_id != raster_receipt.document_id
                or observation.revision_id != raster_receipt.revision_id
                or observation.source_sha256 != raster_receipt.source_sha256
                or observation.page_id != raster_receipt.page_id
                or observation.source_partition_id
                != raster_receipt.source_partition_id
                or tuple(observation.geometry) != tuple(raster_receipt.geometry)
            ):
                return self._conflict(PRODUCER_INTEGRITY_FAILURE)

            parent_result = self._source_authority.resolve(
                ObservationSelector(
                    document_id=selector.document_id,
                    revision_id=selector.revision_id,
                    source_sha256=selector.source_sha256,
                    snapshot_id=selector.snapshot_id,
                    observation_id=raster_receipt.parent_observation_id,
                )
            )
            parent = parent_result.observation
            if parent is None or parent_result.status != EvidenceResolutionStatus.CORROBORATED:
                return self._blocked(OBSERVATION_UNAVAILABLE)
            if (
                parent.observation_kind != RASTER_PDF_SEGMENT
                or not _raster_segment_receipt_matches_parent(raster_receipt, parent)
                or parent.origin_kind != RASTER_SEGMENT_ORIGIN_KIND
                or parent.derivation_parent_ids
                != (raster_receipt.page_parent_observation_id,)
                or parent.document_id != observation.document_id
                or parent.revision_id != observation.revision_id
                or parent.source_sha256 != observation.source_sha256
                or parent.page_id != observation.page_id
                or parent.source_partition_id != observation.source_partition_id
                or parent.geometry != observation.geometry
                or observation.source_primitive_ref
                != f"visible:{parent.source_primitive_ref}"
            ):
                return self._conflict(VISIBILITY_PARENT_MISMATCH)

            page_result = self._source_authority.resolve(
                ObservationSelector(
                    document_id=selector.document_id,
                    revision_id=selector.revision_id,
                    source_sha256=selector.source_sha256,
                    snapshot_id=selector.snapshot_id,
                    observation_id=raster_receipt.page_parent_observation_id,
                )
            )
            page_parent = page_result.observation
            if page_parent is None or page_result.status != EvidenceResolutionStatus.CORROBORATED:
                return self._blocked(OBSERVATION_UNAVAILABLE)
            if (
                page_parent.observation_kind != "native_pdf_page"
                or page_parent.origin_kind != "native"
                or page_parent.derivation_parent_ids
                or page_parent.document_id != observation.document_id
                or page_parent.revision_id != observation.revision_id
                or page_parent.source_sha256 != observation.source_sha256
                or page_parent.page_id != observation.page_id
                or page_parent.source_partition_id != observation.source_partition_id
            ):
                return self._conflict(VISIBILITY_PARENT_MISMATCH)

        return replace(
            result,
            proposition=VISIBLE_SOURCE_OBSERVATION_EXISTS,
            reason_codes=("producer_owned_visible_source_observation_resolved",),
        )


__all__ = [
    "NATIVE_PDF_VISIBLE_SEGMENT",
    "RASTER_PDF_SEGMENT",
    "RASTER_PDF_VISIBLE_SEGMENT",
    "RASTER_RENDER_DPI",
    "RASTER_SEGMENT_ORIGIN_KIND",
    "RASTER_VISIBLE_SEGMENT_ORIGIN_KIND",
    "RECTANGULAR_CLIP_VISIBLE_SEGMENT_ORIGIN_KIND",
    "SOURCE_VISIBILITY_SCHEMA_VERSION",
    "VISIBLE_SEGMENT_ORIGIN_KIND",
    "VISIBLE_SOURCE_OBSERVATION_EXISTS",
    "VISIBILITY_ACTIVE_CLIP_UNRESOLVED",
    "VISIBILITY_CLIP_ASSOCIATION_UNKNOWN",
    "VISIBILITY_CLIP_STATE_INCONSISTENT",
    "VISIBILITY_GEOMETRY_INVALID",
    "VISIBILITY_PARENT_MISMATCH",
    "VISIBILITY_PROVEN_NO_ACTIVE_CLIP",
    "VISIBILITY_PROVEN_RECTANGULAR_CLIP",
    "VISIBILITY_RECTANGULAR_CLIP_EXCLUDES_SEGMENT",
    "VISIBILITY_RECEIPT_UNAVAILABLE",
    "NativePaintFact",
    "NativeSegmentVisibilityDecision",
    "RasterSegmentVisibilityReceipt",
    "PublishedVisibleSourceSnapshot",
    "SourceVisibilityAuthority",
    "SourceVisibilityProducer",
    "classify_native_segment_visibility",
]
