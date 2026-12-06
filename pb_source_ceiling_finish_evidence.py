"""Producer-owned ceiling-finish evidence from trusted native PDF text.

This adapter removes caller-supplied page text and text bboxes from the C15
ceiling-finish path. It consumes only the complete text-observation universe
retained by SourceVisibilityProducer and only words independently resolved by
PdfTextIntegrityAuthority.

Phrase reconstruction is intentionally narrow and fail-closed:
- words may combine only when producer receipts share exact page/block/line;
- every word in the reconstructed native line must resolve as trusted text;
- word_no values must be unique and contiguous;
- every participating word must lie fully inside the trusted viewport bbox;
- no proximity or nearest-neighbour grouping is used.

The output remains unscoped EvidenceAtom candidates. Room ownership is still
resolved separately by pb_ceiling_lining_scope_binder.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import OrderedDict
from dataclasses import replace
import hashlib
import threading
from typing import Optional
from weakref import WeakKeyDictionary

from pb_ceiling_lining_finish_evidence import (
    collect_unscoped_ceiling_finish_candidates,
)
from pb_ceiling_lining_quantity import iter_explicit_ceiling_finish_occurrences
from pb_migration_contracts import (
    EvidenceAtom,
    EvidenceResolutionStatus,
    ViewportEvidence,
    ViewportResolutionStatus,
    stable_contract_id,
)
from pb_migration_provider_envelope import ProviderContext
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import SourceVisibilityProducer


SOURCE_CEILING_FINISH_METHOD = "producer_owned_pdf_text_integrity"


def _clean(value: object) -> str:
    return str(value if value is not None else "").strip()


def _inside(
    bbox: tuple[float, float, float, float],
    outer: tuple[float, float, float, float],
    *,
    tolerance: float = 1e-6,
) -> bool:
    return (
        bbox[0] >= outer[0] - tolerance
        and bbox[1] >= outer[1] - tolerance
        and bbox[2] <= outer[2] + tolerance
        and bbox[3] <= outer[3] + tolerance
    )


def _bbox(value: object) -> Optional[tuple[float, float, float, float]]:
    try:
        values = tuple(float(item) for item in value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if len(values) != 4:
        return None
    x0, y0, x1, y1 = values
    if x1 < x0 or y1 < y0:
        return None
    return (x0, y0, x1, y1)


_PAGE_OBS_INDEX_CACHE_MAX = 8
_PAGE_OBS_INDEX_CACHE_LOCK = threading.Lock()
_PAGE_OBS_INDEX_CACHE: WeakKeyDictionary[
    object,
    OrderedDict[
        tuple[str, str, str, str, tuple[str, ...]],
        tuple[int, dict[str, tuple[str, ...]]],
    ],
] = WeakKeyDictionary()


def _receipts_fingerprint(authority: object, snapshot_id: str, obs_ids: tuple[str, ...]) -> int:
    """Cheap fingerprint of the authority's receipt objects for this snapshot.

    Detects in-place receipt upgrades (e.g. upgrade_glyph_only_text) or tamper
    so cached page partitions can never outlive the current receipt map.
    """
    receipts = getattr(authority, "_receipts", None)
    if not isinstance(receipts, dict):
        return -1
    return hash(
        (
            len(receipts),
            tuple(id(receipts.get((snapshot_id, oid))) for oid in obs_ids),
        )
    )


def _source_bytes_still_intact(
    source_visibility_producer: SourceVisibilityProducer,
    published: object,
) -> bool:
    """Re-verify source bytes integrity against the published revision before any cache hit."""
    producer = getattr(source_visibility_producer, "_producer", None)
    store = getattr(producer, "_store", None)
    if store is None:
        return True
    rev_id = str(published.revision.revision_id)
    expected_sha = str(published.revision.source_sha256)
    source_map = getattr(store, "source_bytes_by_revision", None)
    if not isinstance(source_map, dict) or rev_id not in source_map:
        return True
    payload = source_map.get(rev_id)
    if payload is None:
        return False
    data = payload if type(payload) is bytes else bytes(payload)
    match_fn = getattr(store, "source_bytes_match_revision", None)
    if callable(match_fn):
        return bool(match_fn(rev_id, data, expected_sha))
    return hashlib.sha256(data).hexdigest() == expected_sha


def _page_observation_ids_for_snapshot(
    source_visibility_producer: SourceVisibilityProducer,
    authority: object,
    published: object,
) -> dict[str, tuple[str, ...]]:
    """Partition snapshot text observation IDs by page once per producer lifecycle.

    The cache is strictly owned by ``source_visibility_producer`` via a
    ``WeakKeyDictionary`` (no ``id()`` recycling, automatic GC eviction) and
    stores only the page-to-observation-ID partition — never cached trust
    results. Callers still resolve every observation on the requested page
    freshly via ``authority.resolve_text(selector)`` so tamper or integrity
    failures can never return a stale receipt.
    """
    obs_ids = tuple(published.text_observation_ids)
    snapshot_id = str(published.snapshot.snapshot_id)
    cache_key = (
        str(published.revision.document_id),
        str(published.revision.revision_id),
        str(published.revision.source_sha256),
        snapshot_id,
        obs_ids,
    )
    fingerprint = _receipts_fingerprint(authority, snapshot_id, obs_ids)
    intact = _source_bytes_still_intact(source_visibility_producer, published)

    if intact and fingerprint != -1:
        with _PAGE_OBS_INDEX_CACHE_LOCK:
            producer_cache = _PAGE_OBS_INDEX_CACHE.get(source_visibility_producer)
            if producer_cache is not None:
                entry = producer_cache.get(cache_key)
                if entry is not None and entry[0] == fingerprint:
                    producer_cache.move_to_end(cache_key)
                    return entry[1]

    by_page_lists: dict[str, list[str]] = {}
    for observation_id in obs_ids:
        selector = ObservationSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            observation_id=observation_id,
        )
        result = authority.resolve_text(selector)
        receipt = result.receipt
        if receipt is None:
            continue
        if (
            receipt.block_no is None
            or receipt.line_no is None
            or receipt.word_no is None
        ):
            continue
        by_page_lists.setdefault(receipt.page_id, []).append(observation_id)

    by_page = {pid: tuple(oids) for pid, oids in by_page_lists.items()}
    if intact and fingerprint != -1:
        with _PAGE_OBS_INDEX_CACHE_LOCK:
            producer_cache = _PAGE_OBS_INDEX_CACHE.get(source_visibility_producer)
            if producer_cache is None:
                producer_cache = OrderedDict()
                _PAGE_OBS_INDEX_CACHE[source_visibility_producer] = producer_cache
            producer_cache[cache_key] = (fingerprint, by_page)
            producer_cache.move_to_end(cache_key)
            while len(producer_cache) > _PAGE_OBS_INDEX_CACHE_MAX:
                producer_cache.popitem(last=False)
    return by_page


def _matching_word_indexes(
    starts: tuple[int, ...],
    ends: tuple[int, ...],
    match_start: int,
    match_end: int,
) -> range:
    """Return the same ordered overlaps as scanning every native word span."""
    return range(
        bisect_right(ends, match_start),
        bisect_left(starts, match_end),
    )


def collect_source_owned_ceiling_finish_candidates(
    *,
    source_visibility_producer: SourceVisibilityProducer,
    context: ProviderContext,
    viewport: ViewportEvidence,
    page_no: int,
) -> tuple[EvidenceAtom, ...]:
    """Collect explicit ceiling-finish candidates from producer-owned text only."""

    revision_id = _clean(context.current_revision_id)
    if (
        not revision_id
        or context.revision_id != context.current_revision_id
        or viewport.document_id != context.document_id
        or viewport.viewport_id not in context.trusted_viewport_ids()
        or viewport.status
        not in (ViewportResolutionStatus.RESOLVED, ViewportResolutionStatus.DERIVED)
        or int(page_no) not in context.trusted_page_numbers()
    ):
        return ()

    mapped_page = context.page_for_viewport(viewport.viewport_id)
    if mapped_page is not None and int(mapped_page) != int(page_no):
        return ()
    if _clean(viewport.page_id) != str(int(page_no)):
        return ()

    published = source_visibility_producer.published_snapshot_for_revision(revision_id)
    if published is None:
        return ()
    if (
        published.revision.document_id != context.document_id
        or published.revision.revision_id != revision_id
        or published.revision.source_sha256 != context.source_sha256
        or int(page_no) not in set(published.coverage.decoded_pages)
    ):
        return ()

    authority = source_visibility_producer.text_integrity_authority()
    # Partition observation IDs by page once per producer lifecycle, then
    # resolve every observation on the target page freshly via resolve_text
    # so integrity checks always execute against live authority/store state.
    page_obs_ids = _page_observation_ids_for_snapshot(
        source_visibility_producer, authority, published
    ).get(viewport.page_id, ())

    line_results: dict[tuple[str, int, int], list[tuple[int, object, object]]] = {}
    for observation_id in page_obs_ids:
        selector = ObservationSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            observation_id=observation_id,
        )
        result = authority.resolve_text(selector)
        receipt = result.receipt
        if receipt is None or receipt.page_id != viewport.page_id:
            continue
        if (
            receipt.block_no is None
            or receipt.line_no is None
            or receipt.word_no is None
        ):
            continue
        key = (receipt.page_id, int(receipt.block_no), int(receipt.line_no))
        line_results.setdefault(key, []).append(
            (int(receipt.word_no), result, receipt)
        )

    atoms: list[EvidenceAtom] = []
    viewport_bbox = tuple(float(value) for value in viewport.bbox)

    for key in sorted(line_results):
        entries = line_results[key]
        word_numbers = [item[0] for item in entries]
        if len(word_numbers) != len(set(word_numbers)):
            continue
        ordered = sorted(entries, key=lambda item: item[0])
        ordered_numbers = [item[0] for item in ordered]
        if ordered_numbers != list(
            range(ordered_numbers[0], ordered_numbers[-1] + 1)
        ):
            continue

        # Reject the WHOLE native line if any word is not trusted. Otherwise
        # omission of an unsafe word could fabricate a semantic phrase.
        if any(
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or not _clean(result.trusted_text)
            for _, result, _ in ordered
        ):
            continue

        boxes = [_bbox(receipt.geometry) for _, _, receipt in ordered]
        if any(box is None for box in boxes):
            continue
        trusted_boxes = tuple(box for box in boxes if box is not None)
        if any(not _inside(box, viewport_bbox) for box in trusted_boxes):
            continue

        texts = [_clean(result.trusted_text) for _, result, _ in ordered]
        line_text = " ".join(texts)
        matches = iter_explicit_ceiling_finish_occurrences(line_text)
        if not matches:
            continue

        # Character offsets let each semantic match retain only its native word
        # geometry rather than the bbox of unrelated words on the same line.
        spans: list[tuple[int, int]] = []
        cursor = 0
        for text in texts:
            start = cursor
            end = start + len(text)
            spans.append((start, end))
            cursor = end + 1

        starts = tuple(start for start, _ in spans)
        ends = tuple(end for _, end in spans)
        for raw_match, match_start, match_end in matches:
            selected_indexes = _matching_word_indexes(
                starts, ends, match_start, match_end,
            )
            if not selected_indexes:
                continue
            selected_boxes = [trusted_boxes[index] for index in selected_indexes]
            match_bbox = (
                min(box[0] for box in selected_boxes),
                min(box[1] for box in selected_boxes),
                max(box[2] for box in selected_boxes),
                max(box[3] for box in selected_boxes),
            )
            parent_ids = tuple(
                ordered[index][2].parent_observation_id
                for index in selected_indexes
            )
            receipt_ids = tuple(
                ordered[index][2].receipt_id
                for index in selected_indexes
            )
            candidates = collect_unscoped_ceiling_finish_candidates(
                page_text=raw_match,
                document_id=published.revision.document_id,
                source_sha256=published.revision.source_sha256,
                revision_id=published.revision.revision_id,
                page_id=viewport.page_id,
                page_no=int(page_no),
                viewport_id=viewport.viewport_id,
                text_geometry=({"raw_text": raw_match, "bbox": match_bbox},),
                method=SOURCE_CEILING_FINISH_METHOD,
                confidence=1.0,
            )
            for candidate in candidates:
                metadata = dict(candidate.metadata or {})
                metadata.update(
                    {
                        "producer_owned_text_line": True,
                        "native_block_no": key[1],
                        "native_line_no": key[2],
                        "source_text_observation_ids": parent_ids,
                        "text_integrity_receipt_ids": receipt_ids,
                    }
                )
                evidence_id = stable_contract_id(
                    "ev",
                    {
                        "kind": candidate.kind,
                        "method": SOURCE_CEILING_FINISH_METHOD,
                        "document_id": candidate.document_id,
                        "source_sha256": published.revision.source_sha256,
                        "revision_id": published.revision.revision_id,
                        "page_id": candidate.page_id,
                        "page_no": int(page_no),
                        "viewport_id": candidate.viewport_id,
                        "raw_text": candidate.raw_text,
                        "bbox": candidate.bbox,
                        "parent_observation_ids": parent_ids,
                        "receipt_ids": receipt_ids,
                    },
                )
                atoms.append(
                    replace(
                        candidate,
                        evidence_id=evidence_id,
                        metadata=metadata,
                    )
                )

    unique = {atom.evidence_id: atom for atom in atoms}
    return tuple(unique[key] for key in sorted(unique))


__all__ = [
    "SOURCE_CEILING_FINISH_METHOD",
    "collect_source_owned_ceiling_finish_candidates",
]
