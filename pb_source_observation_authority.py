"""G17 phase-1 producer-owned source observation and immutable lineage boundary.

The strongest positive proposition here is ``SOURCE_OBSERVATION_EXISTS``.
Physical-opening existence, identity, semantic enumeration completeness,
decision-complete scope, dimensions, host binding, physical voids and net wall
area remain unavailable.  The in-process producer/query split prevents ordinary
consumer self-certification structurally; it is not a security boundary against
equal-privilege Python code.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import OrderedDict
from collections.abc import Iterator, MutableMapping
import dataclasses
from dataclasses import dataclass, replace
import gc
import hashlib
import json
import math
from operator import attrgetter
from typing import Any, Mapping, Optional, Sequence
import weakref

import fitz

from pb_migration_contracts import (
    EvidenceResolutionStatus,
    canonical_contract_json,
    stable_contract_id,
)
from pb_native_page_frame import NativePageFrameUnresolved, native_page_frame
from pb_source_run_workers import MISSING, ready_value
from pb_vector_geometry_v130 import extract_native_page, native_word_primitive_ref


SOURCE_OBSERVATION_AUTHORITY_SCHEMA_VERSION = "1.0.0"
SOURCE_OBSERVATION_EXISTS = "source_observation_exists"
PHYSICAL_OPENING_EXISTENCE_UNRESOLVED = "physical_opening_existence_unresolved"
SOURCE_UNAVAILABLE = "source_unavailable"
OBSERVATION_UNAVAILABLE = "observation_unavailable"
STALE_REVISION = "stale_revision"
SOURCE_HASH_MISMATCH = "source_hash_mismatch"
SNAPSHOT_MISMATCH = "snapshot_mismatch"
INVALID_RENDER_CLIP = "invalid_render_clip"
LINEAGE_UNAVAILABLE = "lineage_unavailable"
PRODUCER_INTEGRITY_FAILURE = "producer_integrity_failure"


# Bounded native PDF decode caches are owned by SourceObservationProducer.
# They preserve repeated-page performance within one authority run without
# leaking decoded observations or cache state across independent producers.
_NATIVE_PAGE_DECODE_CACHE_MAX_PAGES = 24
# Bound retained decoded primitives as well as page count. A single complex
# architectural sheet can contain hundreds of thousands of native primitives.
_NATIVE_PAGE_DECODE_CACHE_MAX_ITEMS = 100_000
_NATIVE_PAGE_COUNT_CACHE_MAX_DOCUMENTS = 16
_NATIVE_IMAGE_PLACEMENT_CACHE_MAX_PAGES = 3
_NATIVE_CLIP_DISPLAY_LIST_CACHE_MAX_PAGES = 2
_NATIVE_IMAGE_ONLY_PNG_CACHE_MAX_ENTRIES = 3
_NATIVE_IMAGE_ONLY_PNG_CACHE_MAX_BYTES = 8 * 1024 * 1024
_NATIVE_RENDER_METHODS = (fitz.Page.get_pixmap, fitz.Page.get_displaylist)
_FZ_ERROR_SYSTEM_TYPE = getattr(getattr(fitz, "mupdf", None), "FzErrorSystem", MemoryError)
_NATIVE_DISPLAY_LIST_OOM_ERRORS: tuple[type[BaseException], ...] = (
    (MemoryError, _FZ_ERROR_SYSTEM_TYPE)
    if _FZ_ERROR_SYSTEM_TYPE is not MemoryError
    else (MemoryError,)
)
_HISTORIC_VERIFIED_CACHE_TARGET = 150_000
_SNAPSHOT_MEMBERSHIP_CACHE_MAX_SNAPSHOTS = 3
# Representation cache only. Lookups stay the same above and below this size.
_SNAPSHOT_FLATTEN_MIN = 4096


@dataclass(frozen=True)
class _NativePageDecodeCacheEntry:
    failed: bool
    pending_items: tuple[
        tuple[str, str, str, str, str, tuple[float, ...]], ...
    ]
    # Producer-neutral output from extract_native_page().  Visibility and
    # other source-owned consumers may reuse this immutable in-process decode
    # instead of asking PyMuPDF to rebuild the same words/drawings again.
    native_page: Optional[Mapping[str, Any]] = None


def _decode_native_page_for_cache(
    pdf: fitz.Document, page_number: int, *, checkpoint_source_sha256: str | None = None
) -> _NativePageDecodeCacheEntry:
    page_index = int(page_number) - 1
    page_id = str(page_number)
    partition_id = f"page:{page_number}"
    items: list[tuple[str, str, str, str, str, tuple[float, ...]]] = []
    try:
        page = pdf.load_page(page_index)
        if checkpoint_source_sha256 is None:
            native = extract_native_page(page)
        else:
            from pb_owner_native_page_checkpoint import cached_native_page
            native = cached_native_page(page, source_sha256=checkpoint_source_sha256,
                                        page_number=page_number, extract=extract_native_page)
        items.append(
            (
                page_id,
                partition_id,
                "native_pdf_page",
                f"page:{page_number}",
                "",
                (float(native["width"]), float(native["height"])),
            )
        )
        for segment in native.get("segments") or []:
            items.append(
                (
                    page_id,
                    partition_id,
                    "native_pdf_segment",
                    f"segment:{segment.get('id')}",
                    "",
                    (
                        float(segment["x1"]),
                        float(segment["y1"]),
                        float(segment["x2"]),
                        float(segment["y2"]),
                    ),
                )
            )
        for word in native.get("words") or []:
            items.append(
                (
                    page_id,
                    partition_id,
                    "native_pdf_word",
                    native_word_primitive_ref(word),
                    str(word.get("text") or ""),
                    _finite_tuple(word.get("bbox") or ()),
                )
            )
        for rect_index, rect in enumerate(native.get("rects") or []):
            items.append(
                (
                    page_id,
                    partition_id,
                    "native_pdf_rect",
                    f"rect:{rect_index}",
                    "",
                    _finite_tuple(rect.get("bbox") or ()),
                )
            )
        return _NativePageDecodeCacheEntry(False, tuple(items), native)
    except Exception:
        # Preserve the historical fail-closed page decode outcome.  Any items
        # prepared before the failure remain visible exactly as in the old
        # append-as-you-go path, while coverage marks the page failed.
        return _NativePageDecodeCacheEntry(True, tuple(items), None)


class ProducerIntegrityError(RuntimeError):
    """Producer-owned records violate an immutable identity/integrity rule."""


def _nonempty(value: str, field_name: str) -> str:
    clean = str(value or "").strip()
    if not clean:
        raise ValueError(f"{field_name} must be a non-empty string")
    return clean


def _finite_tuple(values: Sequence[float]) -> tuple[float, ...]:
    result = tuple(float(v) for v in values)
    if not all(math.isfinite(v) for v in result):
        raise ValueError("geometry values must be finite")
    return result


def _content_sha256(payload: object) -> str:
    return hashlib.sha256(canonical_contract_json(payload).encode("utf-8")).hexdigest()


def _native_payload_sha256(payload: dict) -> str:
    """Hash the fixed native record schema; callers normalize fields first.

    This is not a replacement for the generic contract encoder. The only
    caller uses exact strings, finite float tuples, empty parent tuples and
    None from the producer's native decode path.
    """
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")).hexdigest()


class _NativeRecordHasher:
    """Canonical native identity and payload hashing with shared JSON fragments.

    Only the producer's normalized native fields reach this helper. Encode
    geometry and text once per primitive and constant lineage once per page.
    The fragments follow canonical_contract_json's exact sorted key order.
    No digest or observation identity is restored from external state.
    """

    def __init__(self, document_id, revision_id, source_sha256, method, version):
        quote = json.encoder.encode_basestring
        self.document = quote(document_id)
        self.revision = quote(revision_id)
        self.method = quote(method)
        self.version = quote(version)
        self.source = quote(source_sha256)
        self.scope = {}

    def hashes(self, page_id, partition_id, kind, primitive_ref, raw_text, geometry):
        key = (page_id, partition_id, kind)
        parts = self.scope.get(key)
        quote = json.encoder.encode_basestring
        if parts is None:
            page, partition, kind_json = map(quote, key)
            parts = (
                '{"document_id":' + self.document + ',"geometry":',
                ',"kind":' + kind_json + ',"page_id":' + page + ',"partition_id":' + partition + ',"primitive_ref":',
                '{"derivation_parent_ids":[],"document_id":' + self.document + ',"geometry":',
                ',"observation_kind":' + kind_json + ',"origin_kind":"native","page_id":' + page + ',"producer_method":' + self.method + ',"producer_version":' + self.version + ',"raw_text":',
                ',"revision_id":' + self.revision + ',"source_partition_id":' + partition + ',"source_primitive_ref":',
            )
            self.scope[key] = parts
        head, middle, payload_head, payload_middle, payload_tail = parts
        geom = json.dumps(geometry, separators=(",", ":"), allow_nan=False)
        primitive = quote(primitive_ref)
        text = quote(raw_text)
        identity = head + geom + middle + primitive + ',"raw_text":' + text + ',"revision_id":' + self.revision + '}'
        observation_id = 'source_observation_' + hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32]
        payload = (payload_head + geom + ',"observation_id":"' + observation_id + '"' + payload_middle
                   + text + payload_tail + primitive + ',"source_sha256":' + self.source + ',"viewport_id":null}')
        return observation_id, hashlib.sha256(payload.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class SourceRevisionRecord:
    document_id: str
    revision_id: str
    source_sha256: str
    source_locator: str
    partition_ids: tuple[str, ...]
    producer_method: str
    producer_version: str
    producer_generation: int
    supersedes_revision_id: Optional[str] = None
    status: EvidenceResolutionStatus = EvidenceResolutionStatus.CORROBORATED
    schema_version: str = SOURCE_OBSERVATION_AUTHORITY_SCHEMA_VERSION


@dataclass(frozen=True)
class SourceDecodeCoverageRecord:
    document_id: str
    revision_id: str
    total_pages: int
    decoded_pages: tuple[int, ...]
    failed_pages: tuple[int, ...]
    state: str


@dataclass(frozen=True)
class NativePageImagePlacement:
    bbox_pt: tuple[float, float, float, float]
    pixel_width: int
    pixel_height: int


@dataclass(frozen=True)
class ProducerSnapshotRecord:
    snapshot_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    observation_ids: tuple[str, ...]
    producer_method: str
    producer_version: str
    producer_generation: int
    parent_snapshot_id: Optional[str] = None
    status: EvidenceResolutionStatus = EvidenceResolutionStatus.CORROBORATED
    schema_version: str = SOURCE_OBSERVATION_AUTHORITY_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class SourceObservationRecord:
    observation_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    source_partition_id: str
    page_id: str
    viewport_id: Optional[str]
    observation_kind: str
    source_primitive_ref: str
    raw_text: str
    geometry: tuple[float, ...]
    origin_kind: str
    derivation_parent_ids: tuple[str, ...]
    producer_method: str
    producer_version: str
    producer_generation: int
    snapshot_id: str
    observation_payload_sha256: str
    status: EvidenceResolutionStatus = EvidenceResolutionStatus.RAW
    schema_version: str = SOURCE_OBSERVATION_AUTHORITY_SCHEMA_VERSION


@dataclass(frozen=True)
class ObservationSelector:
    """Consumer selector only; never an authoritative observation body."""

    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    observation_id: str


@dataclass(frozen=True, slots=True)
class SourceObservationAuthorityResult:
    status: EvidenceResolutionStatus
    proposition: Optional[str]
    physical_opening_existence: str
    reason_codes: tuple[str, ...]
    source_revision: Optional[SourceRevisionRecord] = None
    snapshot: Optional[ProducerSnapshotRecord] = None
    observation: Optional[SourceObservationRecord] = None
    semantic_enumeration_complete: Optional[bool] = None
    decision_scope_complete: Optional[bool] = None


@dataclass(frozen=True)
class PublishedSourceSnapshot:
    revision: SourceRevisionRecord
    coverage: SourceDecodeCoverageRecord
    snapshot: ProducerSnapshotRecord


class _Layer:
    __slots__ = ("parent", "values", "deleted", "frozen")

    def __init__(self, parent: "_Layer | None") -> None:
        self.parent = parent
        self.values: dict[str, Any] = {}
        self.deleted: set[str] = set()
        self.frozen = False


class _Snap:
    __slots__ = ("layer", "count", "flat")

    def __init__(self, layer: _Layer, count: int) -> None:
        self.layer = layer
        self.count = count
        self.flat: dict[str, Any] | None = None


class _SnapshotChainMap(MutableMapping[tuple[str, str], Any]):
    """Per-snapshot view of one shared record chain.

    A derived snapshot keeps the parent layer and stores only its own writes.
    Replacing or deleting one snapshot cannot change any other snapshot.
    """

    def __init__(self) -> None:
        self._snaps: dict[str, _Snap] = {}
        self._logical = 0

    def has_snapshot(self, snapshot_id: str) -> bool:
        return snapshot_id in self._snaps

    def open_snapshot(self, snapshot_id: str) -> None:
        if snapshot_id in self._snaps:
            raise KeyError(snapshot_id)
        self._snaps[snapshot_id] = _Snap(_Layer(None), 0)

    def fork(self, snapshot_id: str, parent_snapshot_id: str) -> None:
        if snapshot_id in self._snaps:
            raise KeyError(snapshot_id)
        parent = self._snaps.get(parent_snapshot_id)
        if parent is None:
            raise KeyError(parent_snapshot_id)
        parent.layer.frozen = True
        self._snaps[snapshot_id] = _Snap(_Layer(parent.layer), parent.count)
        self._logical += parent.count

    def ensure_flat(self, snapshot_id: str) -> dict[str, Any] | None:
        """Return this snapshot's flat record view, building it if needed.

        A later write clears the view, so the same dict object means no write
        has landed since it was built.
        """

        snap = self._snaps.get(snapshot_id)
        if snap is None:
            return None
        if snap.flat is None:
            snap.flat = _materialize(snap.layer)
        return snap.flat

    def retain_flats(self, keep: set[str]) -> None:
        for snapshot_id, snap in self._snaps.items():
            if snapshot_id not in keep:
                snap.flat = None
        for snapshot_id in keep:
            snap = self._snaps.get(snapshot_id)
            if snap is None or snap.flat is not None or snap.count < _SNAPSHOT_FLATTEN_MIN:
                continue
            snap.flat = _materialize(snap.layer)

    def stored_entry_count(self) -> int:
        total = 0
        seen: set[int] = set()
        for snap in self._snaps.values():
            layer: _Layer | None = snap.layer
            while layer is not None and id(layer) not in seen:
                seen.add(id(layer))
                total += len(layer.values)
                layer = layer.parent
        return total

    def get_pair(
        self, snapshot_id: str, observation_id: str, default: Any = None
    ) -> Any:
        snap = self._snaps.get(snapshot_id)
        if snap is None:
            return default
        flat = snap.flat
        if flat is not None:
            return flat.get(observation_id, default)
        found, value = _find(snap.layer, observation_id)
        return value if found else default

    def get(self, key: tuple[str, str], default: Any = None) -> Any:
        if type(key) is not tuple or len(key) != 2:
            return default
        snapshot_id, observation_id = key
        return self.get_pair(snapshot_id, observation_id, default)

    def __getitem__(self, key: tuple[str, str]) -> Any:
        snapshot_id, observation_id = key
        try:
            snap = self._snaps[snapshot_id]
        except KeyError:
            raise KeyError(key) from None
        if snap.flat is not None:
            try:
                return snap.flat[observation_id]
            except KeyError:
                raise KeyError(key) from None
        found, value = _find(snap.layer, observation_id)
        if not found:
            raise KeyError(key)
        return value

    def __setitem__(self, key: tuple[str, str], value: Any) -> None:
        snapshot_id, observation_id = key
        try:
            snap = self._snaps[snapshot_id]
        except KeyError:
            raise KeyError(key) from None
        existed = _contains(snap, observation_id)
        layer = _writable(snap)
        layer.deleted.discard(observation_id)
        layer.values[observation_id] = value
        if not existed:
            snap.count += 1
            self._logical += 1

    def __delitem__(self, key: tuple[str, str]) -> None:
        snapshot_id, observation_id = key
        try:
            snap = self._snaps[snapshot_id]
        except KeyError:
            raise KeyError(key) from None
        if not _contains(snap, observation_id):
            raise KeyError(key)
        layer = _writable(snap)
        layer.values.pop(observation_id, None)
        layer.deleted.add(observation_id)
        snap.count -= 1
        self._logical -= 1

    def __iter__(self) -> Iterator[tuple[str, str]]:
        for snapshot_id, snap in self._snaps.items():
            flat = snap.flat if snap.flat is not None else _materialize(snap.layer)
            for observation_id in flat:
                yield (snapshot_id, observation_id)

    def __len__(self) -> int:
        return self._logical

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, tuple) or len(key) != 2:
            return False
        snapshot_id, observation_id = key
        snap = self._snaps.get(snapshot_id)
        if snap is None:
            return False
        return _contains(snap, observation_id)


def _find(layer: _Layer | None, observation_id: str) -> tuple[bool, Any]:
    while layer is not None:
        if observation_id in layer.deleted:
            return False, None
        value = layer.values.get(observation_id)
        if value is not None or observation_id in layer.values:
            return True, layer.values[observation_id]
        layer = layer.parent
    return False, None


def _contains(snap: _Snap, observation_id: str) -> bool:
    if snap.flat is not None:
        return observation_id in snap.flat
    found, _value = _find(snap.layer, observation_id)
    return found


def _writable(snap: _Snap) -> _Layer:
    layer = snap.layer
    if layer.frozen:
        layer = _Layer(layer)
        snap.layer = layer
    snap.flat = None
    return layer


def _materialize(layer: _Layer | None) -> dict[str, Any]:
    layers: list[_Layer] = []
    while layer is not None:
        layers.append(layer)
        layer = layer.parent
    flat: dict[str, Any] = {}
    for item in reversed(layers):
        for observation_id in item.deleted:
            flat.pop(observation_id, None)
        flat.update(item.values)
    return flat


def committed_record_is_trusted(store: "_SourceObservationStore", snapshot_id: str, record: "SourceObservationRecord", expected: str | None) -> bool:
    """True when this object is still the record committed for this snapshot.

    A replaced object misses. The payload hash is not recomputed for the
    committed object, matching a verified-cache hit.
    """

    if record is None or expected is None:
        return False
    if record.observation_payload_sha256 != expected:
        return False
    if id(record) not in store.committed_record_ids:
        return False
    return all(
        (snapshot_id, parent_id) in store.observations
        for parent_id in record.derivation_parent_ids
    )



_REGISTERED_STORES_BY_SNAPSHOT: weakref.WeakValueDictionary[str, "_SourceObservationStore"] = weakref.WeakValueDictionary()


def get_source_observation_store_for_snapshot(snapshot_id: str) -> Optional["_SourceObservationStore"]:
    """Retrieve authentic _SourceObservationStore for a producer-issued snapshot_id."""
    return _REGISTERED_STORES_BY_SNAPSHOT.get(str(snapshot_id))


class _SourceObservationStore:
    def __init__(self) -> None:
        self.generation = 0
        self.revisions: dict[str, SourceRevisionRecord] = {}
        self.current_revision_by_document: dict[str, str] = {}
        self.source_bytes_by_revision: dict[str, bytes] = {}
        # Cache the exact immutable bytes object together with the digest that
        # was verified for a revision. Replacing the bytes object or expected
        # digest always forces a fresh SHA-256 integrity check.
        self.verified_source_integrity_by_revision: dict[
            str, tuple[bytes, str]
        ] = {}
        self.coverage_by_revision: dict[str, SourceDecodeCoverageRecord] = {}
        self.snapshots: dict[str, ProducerSnapshotRecord] = {}
        # Identity-bound O(1) membership index for immutable snapshot records.
        # Replacement of a snapshot object causes the index to be rebuilt from
        # that replacement, preserving the previous resolution semantics.
        self.snapshot_observation_id_sets: OrderedDict[
            str, tuple[ProducerSnapshotRecord, frozenset[str]]
        ] = OrderedDict()
        self.source_snapshot_by_revision: dict[str, str] = {}
        # Derived snapshots share unchanged records. Each snapshot stores only
        # its own writes, and a write on one snapshot cannot change another.
        self.observations: _SnapshotChainMap = _SnapshotChainMap()
        self.record_fingerprints: _SnapshotChainMap = _SnapshotChainMap()
        self.committed_record_ids: set[int] = set()
        # Verified read cache bound to exact immutable store object identities.
        # Replacing a revision, snapshot, record, or fingerprint invalidates the
        # entry automatically; parent lineage presence is still checked on use.
        self.verified_resolution_cache: dict[
            tuple[str, str],
            tuple[
                SourceRevisionRecord,
                ProducerSnapshotRecord,
                SourceObservationRecord,
                str,
                SourceObservationAuthorityResult,
            ],
        ] = {}
        # One authenticated visible-universe read for the snapshot currently
        # being proved. Object identity, not a timer, decides reuse. A replaced
        # record, receipt, or parent misses this cache and is revalidated.
        self.visible_authentication_cache: dict[str, tuple] = {}
        # One checked snapshot, shared by later page reads. The flat dicts are
        # the records themselves; a write clears them. This does not retain a
        # bound copy of every page.
        self.visible_page_index: dict[str, tuple] = {}
        # One page's private read views and validated returned clones. This
        # replaces its predecessor; source observations are never evicted.
        self.visible_page_bound_rows: tuple | None = None
        self._last_snapshot_membership_id: str | None = None

    def source_bytes_match_revision(
        self,
        revision_id: str,
        source_bytes: bytes,
        expected_sha256: str,
    ) -> bool:
        rev_key = revision_id if type(revision_id) is str else str(revision_id)
        exp_sha = expected_sha256 if type(expected_sha256) is str else str(expected_sha256)
        cached = self.verified_source_integrity_by_revision.get(rev_key)
        if (
            cached is not None
            and cached[0] is source_bytes
            and cached[1] == exp_sha
        ):
            return True

        actual = hashlib.sha256(source_bytes).hexdigest()
        if actual != exp_sha:
            self.verified_source_integrity_by_revision.pop(rev_key, None)
            return False

        self.verified_source_integrity_by_revision[rev_key] = (
            source_bytes,
            actual,
        )
        return True

    def cache_snapshot_membership(self, snapshot: ProducerSnapshotRecord):
        """Bound read hints; immutable source inventories remain authoritative."""
        cached = (snapshot, frozenset(snapshot.observation_ids))
        self.snapshot_observation_id_sets[snapshot.snapshot_id] = cached
        self.snapshot_observation_id_sets.move_to_end(snapshot.snapshot_id)
        self._last_snapshot_membership_id = snapshot.snapshot_id
        _REGISTERED_STORES_BY_SNAPSHOT[snapshot.snapshot_id] = self
        _REGISTERED_STORES_BY_SNAPSHOT[snapshot.revision_id] = self
        while len(self.snapshot_observation_id_sets) > _SNAPSHOT_MEMBERSHIP_CACHE_MAX_SNAPSHOTS:
            self.snapshot_observation_id_sets.popitem(last=False)
        return cached

    def snapshot_contains_observation(
        self,
        snapshot: ProducerSnapshotRecord,
        observation_id: str,
    ) -> bool:
        snap_id = snapshot.snapshot_id
        cached = self.snapshot_observation_id_sets.get(snap_id)
        if cached is None or cached[0] is not snapshot:
            cached = self.cache_snapshot_membership(snapshot)
        elif self._last_snapshot_membership_id != snap_id:
            self.snapshot_observation_id_sets.move_to_end(snap_id)
            self._last_snapshot_membership_id = snap_id
        obs_key = observation_id if type(observation_id) is str else str(observation_id)
        return obs_key in cached[1]

    def next_generation(self) -> int:
        self.generation += 1
        return self.generation


def _observation_ids_with_derived(
    parent_ids: tuple[str, ...],
    derived_ids: Sequence[str],
) -> tuple[str, ...]:
    """Sorted union. Parent ids are already sorted. Equal ids stay once."""

    if not derived_ids:
        return parent_ids
    count = len(parent_ids)
    if count == 0:
        return tuple(sorted(set(derived_ids)))
    # When adding a small batch of derived IDs to a large sorted parent tuple,
    # avoid allocating a full-size set(parent_ids) and scanning all elements in
    # Python; use C bisect_left + slice copies instead (100% identical output).
    if count > 64 and len(derived_ids) * 8 < count:
        unique_derived = sorted(set(derived_ids))
        extra_positions: list[tuple[int, str]] = []
        lo = 0
        for observation_id in unique_derived:
            pos = bisect_left(parent_ids, observation_id, lo)
            lo = pos
            if pos < count and parent_ids[pos] == observation_id:
                continue
            extra_positions.append((pos, observation_id))
        if not extra_positions:
            return parent_ids
        merged: list[str] = []
        index = 0
        for pos, observation_id in extra_positions:
            if pos > index:
                merged.extend(parent_ids[index:pos])
            merged.append(observation_id)
            index = pos
        if index < count:
            merged.extend(parent_ids[index:])
        return tuple(merged)

    known = set(parent_ids)
    extra = sorted({observation_id for observation_id in derived_ids if observation_id not in known})
    if not extra:
        return parent_ids
    merged = []
    index = 0
    for observation_id in extra:
        pos = bisect_left(parent_ids, observation_id, index)
        if pos > index:
            merged.extend(parent_ids[index:pos])
        merged.append(observation_id)
        index = pos
    if index < count:
        merged.extend(parent_ids[index:])
    return tuple(merged)


def _record_payload(record: SourceObservationRecord) -> dict[str, object]:
    return {
        "observation_id": record.observation_id,
        "document_id": record.document_id,
        "revision_id": record.revision_id,
        "source_sha256": record.source_sha256,
        "source_partition_id": record.source_partition_id,
        "page_id": record.page_id,
        "viewport_id": record.viewport_id,
        "observation_kind": record.observation_kind,
        "source_primitive_ref": record.source_primitive_ref,
        "raw_text": record.raw_text,
        "geometry": record.geometry,
        "origin_kind": record.origin_kind,
        "derivation_parent_ids": record.derivation_parent_ids,
        "producer_method": record.producer_method,
        "producer_version": record.producer_version,
    }


def _shallow_cloner(cls):
    """Return ``clone(obj, **changes)``: exactly what ``dataclasses.replace`` builds for ``cls``, faster.

    The authority hands out a fresh defensive copy of a frozen value on every read, and
    ``dataclasses.replace`` (keyword plumbing plus a re-run ``__init__``) was a fifth of a complete
    project run. For these classes ``replace`` does nothing but pass every declared field to the
    generated ``__init__``, so copying the declared fields straight onto a new instance is the same
    object. That only holds while the class has no ``__post_init__``, no ``init=False`` / ``InitVar``
    field and is a frozen dataclass; those preconditions are asserted at import time so a later change
    to a class cannot silently make the clone differ from ``replace``. Only declared fields are copied
    (never stray attributes), field values are shared exactly as ``replace`` shares them, and unknown
    field names raise ``TypeError`` like ``replace`` does.
    """
    fields = dataclasses.fields(cls)
    names = tuple(field.name for field in fields)
    if (
        not dataclasses.is_dataclass(cls)
        or not cls.__dataclass_params__.frozen
        or hasattr(cls, "__post_init__")
        or any(not field.init for field in fields)
        or len(cls.__dataclass_fields__) != len(fields)
        or len(names) < 2
    ):
        raise TypeError(f"{cls.__name__} is not safe to clone field for field")
    known = frozenset(names)
    field_count = len(names)
    getter = attrgetter(*names)
    new_instance = object.__new__
    set_attribute = object.__setattr__
    slotted = "__slots__" in cls.__dict__

    if slotted:
        slot_setters = {name: getattr(cls, name).__set__ for name in names}
        ns: dict[str, Any] = {"_new": new_instance, "_cls": cls}
        defaults = ["_new=_new", "_cls=_cls"]
        body = ["    copy = _new(_cls)"]
        for idx, name in enumerate(names):
            ns[f"_g{idx}"] = getattr(cls, name).__get__
            ns[f"_s{idx}"] = slot_setters[name]
            defaults.append(f"_g{idx}=_g{idx}")
            defaults.append(f"_s{idx}=_s{idx}")
            body.append(f"    _s{idx}(copy, _g{idx}(obj))")
        body.append("    return copy")
        src = f"def _clone_exact(obj, {', '.join(defaults)}):\n" + "\n".join(body)
        exec(src, ns)
        clone_exact = ns["_clone_exact"]

        def clone(obj, **changes):
            if changes:
                if not known.issuperset(changes):
                    raise TypeError(
                        f"{cls.__name__} clone got unexpected field names: "
                        + ", ".join(sorted(set(changes) - known))
                    )
                copy = clone_exact(obj)
                for name, value in changes.items():
                    slot_setters[name](copy, value)
                return copy
            return clone_exact(obj)

        clone._exact = clone_exact  # type: ignore[attr-defined]
        clone._slot_setters = slot_setters  # type: ignore[attr-defined]
        return clone

    def clone_dict_exact(obj):
        state = obj.__dict__
        copy = new_instance(cls)
        if type(obj) is cls and state.keys() == known:
            set_attribute(copy, "__dict__", state.copy())
        else:
            copy.__dict__.update(zip(names, getter(obj)))
        return copy

    def clone(obj, **changes):
        if changes and not known.issuperset(changes):
            raise TypeError(
                f"{cls.__name__} clone got unexpected field names: "
                + ", ".join(sorted(set(changes) - known))
            )
        copy = clone_dict_exact(obj)
        if changes:
            copy.__dict__.update(changes)
        return copy

    clone._exact = clone_dict_exact  # type: ignore[attr-defined]
    return clone


_clone_revision = _shallow_cloner(SourceRevisionRecord)
_clone_snapshot = _shallow_cloner(ProducerSnapshotRecord)
_clone_observation = _shallow_cloner(SourceObservationRecord)
_clone_result = _shallow_cloner(SourceObservationAuthorityResult)

_clone_revision_exact = _clone_revision._exact
_clone_snapshot_exact = _clone_snapshot._exact
_clone_observation_exact = _clone_observation._exact
_clone_result_exact = _clone_result._exact
_obs_set_snapshot_id = _clone_observation._slot_setters["snapshot_id"]
_obs_set_producer_generation = _clone_observation._slot_setters["producer_generation"]
_res_set_source_revision = _clone_result._slot_setters["source_revision"]
_res_set_snapshot = _clone_result._slot_setters["snapshot"]
_res_set_observation = _clone_result._slot_setters["observation"]


def _clone_result_bound(
    base: SourceObservationAuthorityResult,
    source_revision: SourceRevisionRecord,
    snapshot: ProducerSnapshotRecord,
    observation: SourceObservationRecord,
) -> SourceObservationAuthorityResult:
    copy = _clone_result_exact(base)
    _res_set_source_revision(copy, source_revision)
    _res_set_snapshot(copy, snapshot)
    _res_set_observation(copy, observation)
    return copy


def _bind_record_to_snapshot(
    record: SourceObservationRecord, snapshot: ProducerSnapshotRecord
) -> SourceObservationRecord:
    """Fresh copy of a stored record bound to the snapshot being read.

    Stored records may be shared by several snapshot generations, so the
    snapshot id and generation that consumers see are taken from the snapshot
    they resolved against, exactly as when each generation held its own clone.
    """

    copy = _clone_observation_exact(record)
    if (
        record.snapshot_id != snapshot.snapshot_id
        or record.producer_generation != snapshot.producer_generation
    ):
        _obs_set_snapshot_id(copy, snapshot.snapshot_id)
        _obs_set_producer_generation(copy, snapshot.producer_generation)
    return copy


def _validated_clip_pt(
    clip_pt: Optional[Sequence[float]],
) -> Optional[tuple[float, float, float, float]]:
    """Validate an optional render clip; reject (never clamp) anything invalid."""

    if clip_pt is None:
        return None
    try:
        values = tuple(clip_pt)
    except TypeError as exc:
        raise ValueError(f"{INVALID_RENDER_CLIP}: clip must be four numbers") from exc
    if len(values) != 4:
        raise ValueError(f"{INVALID_RENDER_CLIP}: clip must be four numbers")
    numbers: list[float] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{INVALID_RENDER_CLIP}: clip coordinates must be numeric")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"{INVALID_RENDER_CLIP}: clip coordinates must be finite")
        numbers.append(number)
    x0, y0, x1, y1 = numbers
    if not (x1 > x0 and y1 > y0):
        raise ValueError(f"{INVALID_RENDER_CLIP}: clip must have positive width and height")
    return (x0, y0, x1, y1)


class SourceObservationProducer:
    """Trusted writer. Ordinary consumers should receive only ``authority()``."""

    def __init__(self, *, producer_method: str, producer_version: str) -> None:
        self._producer_method = _nonempty(producer_method, "producer_method")
        self._producer_version = _nonempty(producer_version, "producer_version")
        self._store = _SourceObservationStore()
        self._native_page_count_cache: "OrderedDict[str, int]" = OrderedDict()
        self._native_page_decode_cache: (
            "OrderedDict[tuple[str, int], _NativePageDecodeCacheEntry]"
        ) = OrderedDict()
        self._native_image_scope_cache: "OrderedDict[tuple[str, str, str, int], tuple]" = OrderedDict()
        self._native_clip_display_lists: "OrderedDict[tuple[str, int], fitz.DisplayList]" = OrderedDict()
        self._native_image_only_png_cache: "OrderedDict[tuple[str, int, float], bytes]" = OrderedDict()
        self._native_clip_png_cache: OrderedDict[tuple, bytes] = OrderedDict()
        self._native_render_stats: dict[str, int] = {
            "clip_png_hits": 0,
            "clip_calls": 0,
            "display_list_hits": 0,
            "display_list_misses": 0,
            "display_list_evictions": 0,
            "display_list_oom_fallbacks": 0,
        }
        # One immutable native-decode scope per revision on this producer.
        # None means the complete source document; a tuple means an explicit
        # page subset. Replaying a revision at a different scope fails closed.
        self._ingest_scope_by_revision: dict[str, tuple[int, ...] | None] = {}

    def native_render_stats(self) -> dict[str, int]:
        """Return a snapshot of producer-owned native render/cache counters."""
        return dict(self._native_render_stats)

    def _cached_page_count(self, source_sha256: str) -> Optional[int]:
        key = str(source_sha256)
        value = self._native_page_count_cache.get(key)
        if value is not None:
            self._native_page_count_cache.move_to_end(key)
        return value

    def _remember_page_count(self, source_sha256: str, page_count: int) -> None:
        key = str(source_sha256)
        self._native_page_count_cache[key] = int(page_count)
        self._native_page_count_cache.move_to_end(key)
        while len(self._native_page_count_cache) > _NATIVE_PAGE_COUNT_CACHE_MAX_DOCUMENTS:
            self._native_page_count_cache.popitem(last=False)

    def _cached_native_page(
        self, source_sha256: str, page_number: int
    ) -> Optional[_NativePageDecodeCacheEntry]:
        key = (str(source_sha256), int(page_number))
        value = self._native_page_decode_cache.get(key)
        if value is not None:
            self._native_page_decode_cache.move_to_end(key)
        return value

    def _remember_native_page(
        self,
        source_sha256: str,
        page_number: int,
        entry: _NativePageDecodeCacheEntry,
    ) -> None:
        key = (str(source_sha256), int(page_number))
        self._native_page_decode_cache[key] = entry
        self._native_page_decode_cache.move_to_end(key)
        while (
            len(self._native_page_decode_cache) > _NATIVE_PAGE_DECODE_CACHE_MAX_PAGES
            or sum(len(cached.pending_items) for cached in self._native_page_decode_cache.values())
            > _NATIVE_PAGE_DECODE_CACHE_MAX_ITEMS
        ):
            self._native_page_decode_cache.popitem(last=False)

    def _decode_producer_page(self, pdf: fitz.Document, page_number: int, digest: str) -> _NativePageDecodeCacheEntry:
        ready = ready_value(("page", page_number), ("decoded", digest, page_number))
        if ready is not MISSING:
            return ready
        # Only the original live physical producer may consume the opt-in
        # local raw page cache. Independent source coverage still decodes PDFs.
        if self._producer_method == "live-physical-net-wall":
            return _decode_native_page_for_cache(pdf, page_number, checkpoint_source_sha256=digest)
        return _decode_native_page_for_cache(pdf, page_number)

    def _native_page_for_read(
        self, revision_id: str, source_sha256: str, page_number: int
    ) -> Optional[_NativePageDecodeCacheEntry]:
        """The cached native decode, or one fresh decode of the stored source bytes.

        Visibility publication releases its page decodes once the records are
        stored, so a later reader decodes the exact retained bytes again. The
        fresh decode is not cached (the release is the memory bound). Missing or
        mismatched source bytes return None; callers treat that as no decode.
        """

        cached = self._cached_native_page(source_sha256, page_number)
        if cached is not None:
            return cached
        source_bytes = self._store.source_bytes_by_revision.get(str(revision_id))
        if source_bytes is None:
            return None
        if not self._store.source_bytes_match_revision(
            str(revision_id), source_bytes, str(source_sha256)
        ):
            return None
        try:
            pdf = fitz.open(stream=source_bytes, filetype="pdf")
        except Exception:
            return None
        try:
            if not 1 <= int(page_number) <= int(pdf.page_count):
                return None
            return self._decode_producer_page(pdf, int(page_number), source_sha256)
        finally:
            pdf.close()

    def _retained_source_pdf(self, source_bytes: bytes) -> fitz.Document:
        """Reuse one open document for these exact source bytes.

        A different bytes object closes the previous document. Callers still
        render and read text from that document; they do not keep a second copy.
        """

        cached = getattr(self, "_source_pdf_document", None)
        if cached is not None and cached[0] is source_bytes:
            return cached[1]
        if cached is not None:
            self._native_clip_display_lists.clear()
            self._native_image_only_png_cache.clear()
            self._native_clip_png_cache.clear()
            try:
                cached[1].close()
            except Exception:
                pass
            self._source_pdf_document = None
            self._source_page_text_facts = None
        pdf = fitz.open(stream=source_bytes, filetype="pdf")
        self._source_pdf_document = (source_bytes, pdf)
        self._source_page_text_facts = None
        return pdf

    def page_text_facts(self, source_bytes: bytes, page_number: int):
        """Return one page's rawdict, text trace, and rotation, read once.

        The tuple is owned by this producer. A later page replaces it. The
        bytes object must be the ingested source; a replacement misses.
        """

        page_number = int(page_number)
        cached = getattr(self, "_source_page_text_facts", None)
        if (
            cached is not None
            and cached[0] is source_bytes
            and cached[1] == page_number
        ):
            return cached[2]
        # Native text extraction can mark a PDF dirty through library
        # bookkeeping. Keep that temporary document separate from the retained
        # exact-source renderer, whose dirty-document cache guard stays intact.
        # Retain the existing byte-identity lifetime and one-page facts cache.
        self._retained_source_pdf(source_bytes)
        with fitz.open(stream=source_bytes, filetype="pdf") as pdf:
            if page_number < 1 or page_number > int(pdf.page_count):
                return None
            page = pdf.load_page(page_number - 1)
            rawdict = page.get_text("rawdict", flags=fitz.TEXTFLAGS_WORDS) or {}
            traces = tuple(page.get_texttrace() or ())
            matrix = page.rotation_matrix
            rotation = fitz.Matrix(
                matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f
            )
        facts = (rawdict, traces, rotation)
        self._source_page_text_facts = (source_bytes, page_number, facts)
        return facts

    def _native_page_parent_records(self, snapshot, page_id: str) -> list:
        """Find native page parents once per unchanged snapshot flat view."""

        observations = self._store.observations
        snaps = getattr(observations, "_snaps", None)
        if snaps is None:
            by_page: dict[str, list] = {}
            for observation_id in snapshot.observation_ids:
                record = observations.get((snapshot.snapshot_id, observation_id))
                if (
                    record is not None
                    and record.observation_kind == "native_pdf_page"
                    and record.origin_kind == "native"
                    and not record.derivation_parent_ids
                ):
                    by_page.setdefault(record.page_id, []).append(record)
            return list(by_page.get(str(page_id), ()))
        snap = snaps.get(snapshot.snapshot_id)
        flat = None if snap is None else snap.flat
        cached = getattr(self, "_native_page_parent_index", None)
        if (
            cached is not None
            and cached[0] is snapshot
            and cached[1] is flat
            and flat is not None
        ):
            return list(cached[2].get(str(page_id), ()))
        by_page: dict[str, list] = {}
        flat_now = (
            self._store.observations.ensure_flat(snapshot.snapshot_id) if snap is not None else {}
        )
        for observation_id in snapshot.observation_ids:
            record = flat_now.get(observation_id)
            if (
                record is not None
                and record.observation_kind == "native_pdf_page"
                and record.origin_kind == "native"
                and not record.derivation_parent_ids
            ):
                by_page.setdefault(record.page_id, []).append(record)
        self._native_page_parent_index = (
            snapshot,
            flat_now,
            {key: tuple(value) for key, value in by_page.items()},
        )
        return list(by_page.get(str(page_id), ()))

    def authority(self) -> "SourceObservationAuthority":
        return SourceObservationAuthority(self._store)

    def current_revision_id(self, document_id: str) -> Optional[str]:
        return self._store.current_revision_by_document.get(str(document_id))

    def render_native_page_png(
        self,
        *,
        document_id: str,
        revision_id: str,
        source_sha256: str,
        snapshot_id: str,
        page_id: str,
        dpi: float = 300.0,
        clip_pt: Optional[Sequence[float]] = None,
        include_native_frame: bool = False,
        images_only: bool = False,
    ):
        """Render one page from the exact immutable PDF bytes this producer ingested.

        ``clip_pt`` is optional. ``None`` renders the whole page exactly as
        before. Otherwise it is a native PDF user-space
        ``(x0, y0, x1, y1)`` region -- the same unrotated coordinate space
        used by native word/vector observations. The clip is validated against
        the producer-owned native page frame, then transformed into display
        coordinates only when required by the page's authenticated rotation
        before being passed to the renderer. The page is never rendered whole
        and cropped afterwards. Anything outside the native page frame is
        rejected with ``INVALID_RENDER_CLIP``, never clamped. The clip is a
        rendering request, not an authority claim: page-parent lineage and every
        lineage check are unchanged.

        This is the producer-owned raster boundary for downstream OCR and
        source-only raster perception. Callers address the page by immutable lineage
        only; they cannot supply page pixels, a page-parent observation id, or a
        source partition id. The native page parent and partition are resolved
        internally from snapshot_id and the producer's own observation store.

        images_only=True removes text, vector line art and annotations from an
        in-memory page copy while retaining embedded raster images. It is intended
        only for source-owned raster primitive extraction. It cannot be combined
        with clip_pt because the redaction copy is page-scoped.

        By default returns (png_bytes, native_pdf_page_observation). When
        include_native_frame=True it also returns the producer-derived
        NativePageFrame as a third value. This metadata cannot alter rendering,
        lineage or source authority. The returned observation is a defensive
        copy scoped to the requested snapshot.
        """

        document_id = _nonempty(document_id, "document_id")
        revision_id = _nonempty(revision_id, "revision_id")
        source_sha256 = _nonempty(source_sha256, "source_sha256")
        snapshot_id = _nonempty(snapshot_id, "snapshot_id")
        page_id = _nonempty(page_id, "page_id")
        dpi_value = float(dpi)
        if not math.isfinite(dpi_value) or dpi_value <= 0.0:
            raise ValueError("dpi must be a positive finite number")
        clip_rect = _validated_clip_pt(clip_pt)
        if images_only and clip_rect is not None:
            raise ValueError("images_only render cannot be combined with clip_pt")

        current = self._store.current_revision_by_document.get(document_id)
        if current is None:
            raise ValueError(SOURCE_UNAVAILABLE)
        if current != revision_id:
            raise ValueError(f"{STALE_REVISION}: revision is not current")

        revision = self._store.revisions.get(revision_id)
        source_bytes = self._store.source_bytes_by_revision.get(revision_id)
        if revision is None or source_bytes is None:
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: source lineage unavailable"
            )
        if not self._store.source_bytes_match_revision(
            revision_id,
            source_bytes,
            revision.source_sha256,
        ):
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: immutable source hash changed"
            )
        if source_sha256 != revision.source_sha256:
            raise ValueError(SOURCE_HASH_MISMATCH)

        snapshot = self._store.snapshots.get(snapshot_id)
        if (
            snapshot is None
            or snapshot.document_id != document_id
            or snapshot.revision_id != revision_id
            or snapshot.source_sha256 != source_sha256
        ):
            raise ValueError(SNAPSHOT_MISMATCH)

        page_parents = self._native_page_parent_records(snapshot, page_id)

        if len(page_parents) != 1:
            raise ValueError(
                f"{LINEAGE_UNAVAILABLE}: expected exactly one native_pdf_page "
                f"parent for page {page_id}, found {len(page_parents)}"
            )
        page_parent = page_parents[0]
        if page_parent.source_partition_id not in revision.partition_ids:
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: native page partition not in revision"
            )

        coverage = self._store.coverage_by_revision.get(revision_id)
        try:
            page_number = int(page_id)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{SOURCE_UNAVAILABLE}: invalid page id {page_id!r}") from exc
        if str(page_number) != page_id or page_number < 1:
            raise ValueError(f"{SOURCE_UNAVAILABLE}: invalid page id {page_id!r}")
        if coverage is None or page_number not in coverage.decoded_pages:
            raise ValueError(f"{SOURCE_UNAVAILABLE}: page {page_id} was not decoded")

        try:
            pdf = self._retained_source_pdf(source_bytes)
        except Exception as exc:
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: stored PDF no longer decodes"
            ) from exc
        try:
            if page_number > int(pdf.page_count):
                raise ValueError(f"{SOURCE_UNAVAILABLE}: page {page_id} out of range")
            page = pdf.load_page(page_number - 1)
            native_frame = native_page_frame(page) if include_native_frame else None
            scale = dpi_value / 72.0
            # Source SHA, revision, snapshot, unique native page parent and
            # decoded-page coverage are rechecked above for every call. Only
            # immutable full-page PNG bytes are cached, never authorization receipts.
            image_cache_ok = (
                clip_rect is None and not pdf.is_dirty
                and fitz.Page.get_pixmap is _NATIVE_RENDER_METHODS[0]
                and fitz.Page.get_displaylist is _NATIVE_RENDER_METHODS[1]
            )
            image_cache_key = (source_sha256, page_number, dpi_value, bool(images_only))
            cached_image = (
                self._native_image_only_png_cache.get(image_cache_key)
                if image_cache_ok else None
            )
            scratch = None
            render_page = page
            if cached_image is not None:
                self._native_image_only_png_cache.move_to_end(image_cache_key)
                png_bytes = cached_image
            else:
                if images_only:
                    scratch = fitz.open()
                    scratch.insert_pdf(
                        pdf,
                        from_page=page_number - 1,
                        to_page=page_number - 1,
                    )
                    render_page = scratch.load_page(0)
                    render_page.add_redact_annot(render_page.rect, fill=False)
                    render_page.apply_redactions(
                        images=fitz.PDF_REDACT_IMAGE_NONE,
                        graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
                        text=fitz.PDF_REDACT_TEXT_REMOVE,
                    )
                ready_png = (
                    MISSING if images_only or clip_rect is not None
                    else ready_value(("page", page_number), ("render", source_sha256, page_number, dpi_value))
                )
                if ready_png is not MISSING:
                    pix = None
                elif clip_rect is None:
                    pix = render_page.get_pixmap(
                        matrix=fitz.Matrix(scale, scale),
                        alpha=False,
                        annots=False,
                    )
                else:
                    try:
                        frame = native_page_frame(page)
                    except NativePageFrameUnresolved as exc:
                        raise ValueError(
                            f"{INVALID_RENDER_CLIP}: native page frame unresolved"
                        ) from exc

                    if not (
                        clip_rect[0] >= 0.0
                        and clip_rect[1] >= 0.0
                        and clip_rect[2] <= float(frame.native_width)
                        and clip_rect[3] <= float(frame.native_height)
                    ):
                        raise ValueError(
                            f"{INVALID_RENDER_CLIP}: clip lies outside the native page frame"
                        )

                    render_clip = fitz.Rect(*clip_rect)
                    if frame.rotation != 0:
                        render_clip = render_clip * page.rotation_matrix

                    page_rect = page.rect
                    tolerance = 1e-6
                    if not (
                        float(render_clip.x0) >= float(page_rect.x0) - tolerance
                        and float(render_clip.y0) >= float(page_rect.y0) - tolerance
                        and float(render_clip.x1) <= float(page_rect.x1) + tolerance
                        and float(render_clip.y1) <= float(page_rect.y1) + tolerance
                        and float(render_clip.x1) > float(render_clip.x0)
                        and float(render_clip.y1) > float(render_clip.y0)
                    ):
                        raise ValueError(
                            f"{INVALID_RENDER_CLIP}: transformed clip lies outside the display page"
                        )

                    # PyMuPDF's ordinary get_pixmap builds this same display list
                    # on every crop. Retain at most two immutable source pages;
                    # each DPI still renders its own exact validated clip. Evict
                    # BEFORE allocating a new display list so MAX+1 huge pages
                    # are never simultaneously resident, and fall back to direct
                    # clipped get_pixmap(annots=True) on MuPDF C-heap OOM.
                    self._native_render_stats["clip_calls"] += 1
                    clip_png_key = (source_sha256, page_number, dpi_value, clip_rect)
                    clip_cache_ok = (
                        not pdf.is_dirty
                        and fitz.Page.get_pixmap is _NATIVE_RENDER_METHODS[0]
                        and fitz.Page.get_displaylist is _NATIVE_RENDER_METHODS[1]
                    )
                    cached_clip = self._native_clip_png_cache.get(clip_png_key) if clip_cache_ok else None
                    if cached_clip is not None:
                        # A pixel hit is also a page access. Preserve the
                        # display-list LRU order for subsequent uncached crops.
                        display_key = (source_sha256, page_number)
                        if display_key in self._native_clip_display_lists:
                            self._native_clip_display_lists.move_to_end(display_key)
                        self._native_clip_png_cache.move_to_end(clip_png_key)
                        self._native_render_stats["clip_png_hits"] += 1
                        if include_native_frame:
                            return cached_clip, replace(page_parent), native_frame
                        return cached_clip, replace(page_parent)
                    if (
                        not pdf.is_dirty
                        and fitz.Page.get_pixmap is _NATIVE_RENDER_METHODS[0]
                        and fitz.Page.get_displaylist is _NATIVE_RENDER_METHODS[1]
                    ):
                        cache_key = (source_sha256, page_number)
                        display_list = self._native_clip_display_lists.get(cache_key)
                        try:
                            if display_list is None:
                                self._native_render_stats["display_list_misses"] += 1
                                evicted = 0
                                max_keep = max(0, _NATIVE_CLIP_DISPLAY_LIST_CACHE_MAX_PAGES - 1)
                                while len(self._native_clip_display_lists) > max_keep:
                                    evicted_key, _ = self._native_clip_display_lists.popitem(last=False)
                                    # Keep pixel-cache lifetime within the existing page LRU.
                                    for key in tuple(self._native_clip_png_cache):
                                        if key[:2] == evicted_key:
                                            self._native_clip_png_cache.pop(key, None)
                                    evicted += 1
                                if evicted:
                                    self._native_render_stats["display_list_evictions"] += evicted
                                    gc.collect()
                                    try:
                                        fitz.TOOLS.store_shrink(100)
                                    except Exception:
                                        pass
                                display_list = page.get_displaylist(annots=True)
                                if _NATIVE_CLIP_DISPLAY_LIST_CACHE_MAX_PAGES > 0:
                                    self._native_clip_display_lists[cache_key] = display_list
                                    self._native_clip_display_lists.move_to_end(cache_key)
                            else:
                                self._native_render_stats["display_list_hits"] += 1
                                self._native_clip_display_lists.move_to_end(cache_key)
                            pix = display_list.get_pixmap(
                                matrix=fitz.Matrix(scale, scale),
                                clip=render_clip,
                                alpha=False,
                            )
                        except _NATIVE_DISPLAY_LIST_OOM_ERRORS:
                            self._native_render_stats["display_list_oom_fallbacks"] += 1
                            if self._native_clip_display_lists:
                                self._native_render_stats["display_list_evictions"] += len(
                                    self._native_clip_display_lists
                                )
                                self._native_clip_display_lists.clear()
                            self._native_image_only_png_cache.clear()
                            self._native_clip_png_cache.clear()
                            clip_cache_ok = False
                            display_list = None
                            gc.collect()
                            try:
                                fitz.TOOLS.store_shrink(100)
                            except Exception:
                                pass
                            pix = page.get_pixmap(
                                matrix=fitz.Matrix(scale, scale),
                                clip=render_clip,
                                alpha=False,
                                annots=True,
                            )
                    else:
                        pix = page.get_pixmap(
                            matrix=fitz.Matrix(scale, scale),
                            clip=render_clip,
                            alpha=False,
                            annots=True,
                        )
                png_bytes = pix.tobytes("png") if ready_png is MISSING else ready_png
                # Bound the separate crop cache to 64 x 64 KiB (4 MiB).
                # Never reuse a different clip or DPI, including the two
                # independent resolutions required by raster corroboration.
                if clip_rect is not None and clip_cache_ok and len(png_bytes) <= 65536:
                    self._native_clip_png_cache[clip_png_key] = png_bytes
                    self._native_clip_png_cache.move_to_end(clip_png_key)
                    while len(self._native_clip_png_cache) > 64:
                        self._native_clip_png_cache.popitem(last=False)
                if image_cache_ok and len(png_bytes) <= _NATIVE_IMAGE_ONLY_PNG_CACHE_MAX_BYTES:
                    cache = self._native_image_only_png_cache
                    cache[image_cache_key] = png_bytes
                    cache.move_to_end(image_cache_key)
                    while len(cache) > _NATIVE_IMAGE_ONLY_PNG_CACHE_MAX_ENTRIES:
                        cache.popitem(last=False)
        finally:
            if "pix" in locals() and pix is not None:
                del pix
            if "display_list" in locals() and display_list is not None:
                del display_list
            if "page" in locals() and page is not None:
                del page
            if "render_page" in locals() and render_page is not None:
                del render_page
            if "scratch" in locals() and scratch is not None:
                scratch.close()
            try:
                fitz.TOOLS.store_shrink(100)
            except Exception:
                pass

        if include_native_frame:
            assert native_frame is not None
            return png_bytes, replace(page_parent), native_frame
        return png_bytes, replace(page_parent)

    def native_page_image_regions(
        self,
        *,
        document_id: str,
        revision_id: str,
        source_sha256: str,
        snapshot_id: str,
        page_id: str,
        include_native_frame: bool = False,
    ):
        """Return producer-derived embedded-image regions for one source page.

        Callers address immutable source lineage only. Image inventory and
        placement geometry are decoded from the exact stored PDF bytes.
        """

        document_id = _nonempty(document_id, "document_id")
        revision_id = _nonempty(revision_id, "revision_id")
        source_sha256 = _nonempty(source_sha256, "source_sha256")
        snapshot_id = _nonempty(snapshot_id, "snapshot_id")
        page_id = _nonempty(page_id, "page_id")

        current = self._store.current_revision_by_document.get(document_id)
        if current is None:
            raise ValueError(SOURCE_UNAVAILABLE)
        if current != revision_id:
            raise ValueError(f"{STALE_REVISION}: revision is not current")

        revision = self._store.revisions.get(revision_id)
        source_bytes = self._store.source_bytes_by_revision.get(revision_id)
        if revision is None or source_bytes is None:
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: source lineage unavailable"
            )
        if not self._store.source_bytes_match_revision(
            revision_id,
            source_bytes,
            revision.source_sha256,
        ):
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: immutable source hash changed"
            )
        if source_sha256 != revision.source_sha256:
            raise ValueError(SOURCE_HASH_MISMATCH)

        snapshot = self._store.snapshots.get(snapshot_id)
        if (
            snapshot is None
            or snapshot.document_id != document_id
            or snapshot.revision_id != revision_id
            or snapshot.source_sha256 != source_sha256
        ):
            raise ValueError(SNAPSHOT_MISMATCH)

        try:
            page_number = int(page_id)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{SOURCE_UNAVAILABLE}: invalid page id {page_id!r}") from exc
        if str(page_number) != page_id or page_number < 1:
            raise ValueError(f"{SOURCE_UNAVAILABLE}: invalid page id {page_id!r}")

        coverage = self._store.coverage_by_revision.get(revision_id)
        if coverage is None or page_number not in coverage.decoded_pages:
            raise ValueError(f"{SOURCE_UNAVAILABLE}: page {page_id} was not decoded")
        key = (revision_id, source_sha256, snapshot_id, page_number)
        cached = self._native_image_scope_cache.get(key)
        if cached is not None and (not include_native_frame or not cached[0] or cached[2] is not None):
            self._native_image_scope_cache.move_to_end(key)
            return (cached[0], cached[2]) if include_native_frame else cached[0]

        try:
            pdf = fitz.open(stream=source_bytes, filetype="pdf")
        except Exception as exc:
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: stored PDF no longer decodes"
            ) from exc
        try:
            if page_number > int(pdf.page_count):
                raise ValueError(f"{SOURCE_UNAVAILABLE}: page {page_id} out of range")
            page = pdf.load_page(page_number - 1)
            regions: set[tuple[float, float, float, float]] = set()
            placements: set[NativePageImagePlacement] = set()
            rects_by_xref: dict[int, tuple] = {}
            for image in page.get_images(full=True) or ():
                if not image:
                    continue
                try:
                    xref = int(image[0])
                except (TypeError, ValueError):
                    continue
                rects = rects_by_xref.get(xref)
                if rects is None:
                    try:
                        rects = tuple(page.get_image_rects(xref) or ())
                    except Exception:
                        continue
                    rects_by_xref[xref] = rects
                for rect in rects:
                    geometry = (
                        float(rect.x0),
                        float(rect.y0),
                        float(rect.x1),
                        float(rect.y1),
                    )
                    if not all(math.isfinite(value) for value in geometry):
                        continue
                    if geometry[2] <= geometry[0] or geometry[3] <= geometry[1]:
                        continue
                    regions.add(tuple(round(value, 4) for value in geometry))
                    if len(image) >= 4:
                        try:
                            width, height = int(image[2]), int(image[3])
                        except (TypeError, ValueError):
                            continue
                        if width > 0 and height > 0:
                            placements.add(NativePageImagePlacement(
                                bbox_pt=tuple(round(value, 6) for value in geometry),
                                pixel_width=width, pixel_height=height,
                            ))
            output = tuple(sorted(regions))
            ordered = tuple(sorted(placements, key=lambda item: (
                item.bbox_pt, item.pixel_width, item.pixel_height,
            )))
            frame = None
            if output:
                try:
                    frame = native_page_frame(page)
                except NativePageFrameUnresolved:
                    if include_native_frame:
                        raise
            self._native_image_scope_cache[key] = (output, ordered, frame)
            self._native_image_scope_cache.move_to_end(key)
            while len(self._native_image_scope_cache) > _NATIVE_IMAGE_PLACEMENT_CACHE_MAX_PAGES:
                self._native_image_scope_cache.popitem(last=False)
            return (output, frame) if include_native_frame else output
        finally:
            pdf.close()

    def native_page_image_placements(
        self,
        *,
        document_id: str,
        revision_id: str,
        source_sha256: str,
        snapshot_id: str,
        page_id: str,
    ) -> tuple[NativePageImagePlacement, ...]:
        """Return producer-derived image placement + intrinsic pixel geometry.

        This is source registration evidence only. Callers address immutable
        lineage and cannot supply image sizes, transforms, crops, or geometry.
        """

        self.native_page_image_regions(
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            snapshot_id=snapshot_id,
            page_id=page_id,
        )

        # The region read above rechecks source SHA, current revision,
        # snapshot and coverage on every call. It records all original image
        # XObject rectangles and intrinsic sizes from the SAME verified pass.
        key = (revision_id, source_sha256, snapshot_id, int(page_id))
        record = self._native_image_scope_cache.get(key)
        if record is None:
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: original image placement scope missing"
            )
        self._native_image_scope_cache.move_to_end(key)
        return record[1]

    def ingest_native_pdf_bytes(
        self,
        *,
        document_id: str,
        source_bytes: bytes | bytearray | memoryview,
        source_locator: str,
        page_ids: Optional[Sequence[str]] = None,
    ) -> PublishedSourceSnapshot:
        """Hash the full immutable PDF and decode a fixed producer-owned page scope.

        page_ids is addressing only. The document revision, source SHA-256,
        total page inventory, and partition inventory always describe the exact
        original PDF bytes. When a strict page subset is requested, only those
        source pages produce native observations and decode coverage is marked
        partial. Full-document ingestion preserves the historical snapshot
        identity.

        A producer instance may ingest a given revision at exactly one decode
        scope. Replaying the same scope is idempotent; attempting to re-ingest
        the same revision at a different scope fails closed.
        """

        document_id = _nonempty(document_id, "document_id")
        source_locator = _nonempty(source_locator, "source_locator")
        if not isinstance(source_bytes, (bytes, bytearray, memoryview)):
            raise TypeError("source_bytes must be bytes-like")
        immutable_bytes = bytes(source_bytes)
        if not immutable_bytes:
            raise ValueError(f"{SOURCE_UNAVAILABLE}: empty source bytes")

        digest = hashlib.sha256(immutable_bytes).hexdigest()
        revision_id = stable_contract_id(
            "source_revision",
            {"document_id": document_id, "source_sha256": digest},
            digest_chars=32,
        )

        # Retain native immutable tuples, not redundant per-primitive dictionaries.
        # Final records and source identities below remain unchanged.
        pending: list[tuple[str, str, str, str, str, tuple[float, ...]]] = []
        decoded_pages: list[int] = []
        failed_pages: list[int] = []
        pdf: Optional[fitz.Document] = None
        try:
            total_pages = self._cached_page_count(digest)
            if total_pages is None:
                try:
                    pdf = fitz.open(stream=immutable_bytes, filetype="pdf")
                except Exception as exc:
                    raise ValueError(f"{SOURCE_UNAVAILABLE}: PDF decode failed") from exc
                total_pages = int(pdf.page_count)
                self._remember_page_count(digest, total_pages)

            all_pages = tuple(range(1, total_pages + 1))
            if page_ids is None:
                requested_pages = all_pages
            else:
                normalized_pages: set[int] = set()
                for raw_page_id in page_ids:
                    raw = str(raw_page_id).strip()
                    try:
                        page_number = int(raw)
                    except (TypeError, ValueError) as exc:
                        raise ValueError(
                            f"{SOURCE_UNAVAILABLE}: invalid page id {raw_page_id!r}"
                        ) from exc
                    if (
                        str(page_number) != raw
                        or page_number < 1
                        or page_number > total_pages
                    ):
                        raise ValueError(
                            f"{SOURCE_UNAVAILABLE}: invalid page id {raw_page_id!r}"
                        )
                    normalized_pages.add(page_number)
                if not normalized_pages:
                    raise ValueError(
                        f"{SOURCE_UNAVAILABLE}: page_ids must select at least one page"
                    )
                requested_pages = tuple(sorted(normalized_pages))

            scope_marker: tuple[int, ...] | None = (
                None if requested_pages == all_pages else requested_pages
            )

            existing_snapshot_id = self._store.source_snapshot_by_revision.get(
                revision_id
            )
            if existing_snapshot_id is not None:
                prior_scope = self._ingest_scope_by_revision.get(revision_id)
                if prior_scope != scope_marker:
                    raise ValueError(
                        f"{SNAPSHOT_MISMATCH}: native decode scope changed for revision"
                    )
                return PublishedSourceSnapshot(
                    revision=replace(self._store.revisions[revision_id]),
                    coverage=replace(self._store.coverage_by_revision[revision_id]),
                    snapshot=replace(self._store.snapshots[existing_snapshot_id]),
                )

            partition_ids = tuple(f"page:{i + 1}" for i in range(total_pages))
            for page_number in requested_pages:
                cached_page = self._cached_native_page(digest, page_number)
                if cached_page is None:
                    if pdf is None:
                        try:
                            pdf = fitz.open(stream=immutable_bytes, filetype="pdf")
                        except Exception as exc:
                            raise ValueError(
                                f"{SOURCE_UNAVAILABLE}: PDF decode failed"
                            ) from exc
                    cached_page = self._decode_producer_page(pdf, page_number, digest)
                    self._remember_native_page(digest, page_number, cached_page)
                pending.extend(cached_page.pending_items)
                if cached_page.failed:
                    failed_pages.append(page_number)
                else:
                    decoded_pages.append(page_number)
        finally:
            if pdf is not None:
                pdf.close()

        previous_revision = self._store.current_revision_by_document.get(document_id)
        generation = self._store.next_generation()
        revision = SourceRevisionRecord(
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=digest,
            source_locator=source_locator,
            partition_ids=partition_ids,
            producer_method=self._producer_method,
            producer_version=self._producer_version,
            producer_generation=generation,
            supersedes_revision_id=previous_revision,
        )
        coverage = SourceDecodeCoverageRecord(
            document_id=document_id,
            revision_id=revision_id,
            total_pages=total_pages,
            decoded_pages=tuple(decoded_pages),
            failed_pages=tuple(failed_pages),
            state=(
                "complete"
                if scope_marker is None and not failed_pages
                else "partial"
            ),
        )
        snapshot_payload: dict[str, object] = {
            "document_id": document_id,
            "revision_id": revision_id,
            "source_sha256": digest,
            "producer_method": self._producer_method,
            "producer_version": self._producer_version,
            "kind": "native_pdf_ingestion",
        }
        if scope_marker is not None:
            snapshot_payload.update(
                {
                    "kind": "native_pdf_ingestion_scoped",
                    "requested_pages": requested_pages,
                }
            )
        snapshot_id = stable_contract_id(
            "source_snapshot",
            snapshot_payload,
            digest_chars=32,
        )

        records: list[SourceObservationRecord] = []
        hasher = _NativeRecordHasher(document_id, revision_id, digest, self._producer_method, self._producer_version)
        for (
            page_id,
            partition_id,
            kind,
            primitive_ref,
            raw_text,
            geometry,
        ) in pending:
            # These pending fields are normalized by the native decoder, not
            # supplied by consumers. Validate geometry once, then serialize the
            # fixed primitive-only schema directly with the same canonical JSON
            # settings. Avoid a redundant recursive type walk and frozen clone.
            geometry = _finite_tuple(geometry)
            observation_id, payload_hash = hasher.hashes(
                page_id, partition_id, kind, primitive_ref, raw_text, geometry,
            )
            payload = {
                "observation_id": observation_id,
                "document_id": document_id,
                "revision_id": revision_id,
                "source_sha256": digest,
                "source_partition_id": str(partition_id),
                "page_id": str(page_id),
                "viewport_id": None,
                "observation_kind": str(kind),
                "source_primitive_ref": str(primitive_ref),
                "raw_text": str(raw_text),
                "geometry": geometry,
                "origin_kind": "native",
                "derivation_parent_ids": (),
                "producer_method": self._producer_method,
                "producer_version": self._producer_version,
            }
            record = SourceObservationRecord(
                **payload,
                producer_generation=generation,
                snapshot_id=snapshot_id,
                observation_payload_sha256=payload_hash,
            )
            records.append(record)

        observation_ids = tuple(sorted(r.observation_id for r in records))
        snapshot = ProducerSnapshotRecord(
            snapshot_id=snapshot_id,
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=digest,
            observation_ids=observation_ids,
            producer_method=self._producer_method,
            producer_version=self._producer_version,
            producer_generation=generation,
        )
        self._commit(
            revision=revision,
            coverage=coverage,
            snapshot=snapshot,
            records=records,
            source_bytes=immutable_bytes,
            mark_source_snapshot=True,
        )
        self._ingest_scope_by_revision[revision_id] = scope_marker
        return PublishedSourceSnapshot(
            revision=replace(revision),
            coverage=replace(coverage),
            snapshot=replace(snapshot),
        )

    def _fresh_derived_records(
        self,
        base_snapshot_id: str,
        derived_records: Sequence[SourceObservationRecord],
    ) -> list[SourceObservationRecord]:
        """Records this generation actually adds.

        An id already stored on the base snapshot with the same payload stays
        the base object. A different payload is a producer integrity failure.
        """

        fresh: list[SourceObservationRecord] = []
        for record in derived_records:
            key = (base_snapshot_id, record.observation_id)
            if key not in self._store.observations:
                fresh.append(record)
                continue
            prior = self._store.observations[key]
            if prior is record:
                continue
            if _record_payload(prior) != _record_payload(record):
                raise ProducerIntegrityError(
                    f"{PRODUCER_INTEGRITY_FAILURE}: duplicate observation id differs"
                )
        return fresh

    def publish_derived_observation(
        self,
        *,
        document_id: str,
        revision_id: str,
        base_snapshot_id: str,
        page_id: str,
        source_partition_id: str,
        observation_kind: str,
        source_primitive_ref: str,
        origin_kind: str,
        parent_observation_ids: Sequence[str],
        raw_text: str = "",
        geometry: Sequence[float] = (),
        viewport_id: Optional[str] = None,
        observation_id: Optional[str] = None,
    ) -> ProducerSnapshotRecord:
        """Trusted writer for derived evidence; parent lineage must be in base snapshot."""

        current = self._store.current_revision_by_document.get(document_id)
        if current != revision_id:
            raise ValueError(f"{STALE_REVISION}: revision is not current")
        base = self._store.snapshots.get(base_snapshot_id)
        if base is None or base.revision_id != revision_id or base.document_id != document_id:
            raise ValueError(f"{SNAPSHOT_MISMATCH}: base snapshot mismatch")
        parents = tuple(str(p) for p in parent_observation_ids)
        if not parents:
            raise ValueError(f"{LINEAGE_UNAVAILABLE}: derived observation needs parent")
        for parent_id in parents:
            if (base_snapshot_id, parent_id) not in self._store.observations:
                raise ValueError(f"{LINEAGE_UNAVAILABLE}: parent not in base snapshot")

        revision = self._store.revisions[revision_id]
        coverage = self._store.coverage_by_revision[revision_id]
        generation = self._store.next_generation()
        payload = {
            "document_id": document_id,
            "revision_id": revision_id,
            "page_id": page_id,
            "partition_id": source_partition_id,
            "kind": observation_kind,
            "primitive_ref": source_primitive_ref,
            "origin_kind": origin_kind,
            "parents": parents,
            "raw_text": raw_text,
            "geometry": _finite_tuple(geometry),
        }
        derived_id = observation_id or stable_contract_id(
            "source_observation", payload, digest_chars=32
        )
        snapshot_id = stable_contract_id(
            "source_snapshot",
            {
                "revision_id": revision_id,
                "base_snapshot_id": base_snapshot_id,
                "derived_observation_id": derived_id,
                "generation": generation,
            },
            digest_chars=32,
        )
        # The base snapshot's records stay where they were committed. This
        # generation stores only the new record. Reads re-bind the shared
        # object to the snapshot being resolved.
        derived = SourceObservationRecord(
            observation_id=derived_id,
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=revision.source_sha256,
            source_partition_id=_nonempty(source_partition_id, "source_partition_id"),
            page_id=_nonempty(page_id, "page_id"),
            viewport_id=str(viewport_id) if viewport_id is not None else None,
            observation_kind=_nonempty(observation_kind, "observation_kind"),
            source_primitive_ref=_nonempty(source_primitive_ref, "source_primitive_ref"),
            raw_text=str(raw_text or ""),
            geometry=_finite_tuple(geometry),
            origin_kind=_nonempty(origin_kind, "origin_kind"),
            derivation_parent_ids=parents,
            producer_method=self._producer_method,
            producer_version=self._producer_version,
            producer_generation=generation,
            snapshot_id=snapshot_id,
            observation_payload_sha256="",
        )
        derived = _clone_observation(
            derived, observation_payload_sha256=_content_sha256(_record_payload(derived))
        )
        fresh = self._fresh_derived_records(base_snapshot_id, (derived,))
        snapshot = ProducerSnapshotRecord(
            snapshot_id=snapshot_id,
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=revision.source_sha256,
            observation_ids=_observation_ids_with_derived(
                base.observation_ids, (derived.observation_id,)
            ),
            producer_method=self._producer_method,
            producer_version=self._producer_version,
            producer_generation=generation,
            parent_snapshot_id=base_snapshot_id,
        )
        self._commit(
            revision=revision,
            coverage=coverage,
            snapshot=snapshot,
            records=fresh,
            source_bytes=self._store.source_bytes_by_revision[revision_id],
            mark_source_snapshot=False,
        )
        return replace(snapshot)

    def fork_derived_snapshot(
        self,
        *,
        document_id: str,
        revision_id: str,
        base_snapshot_id: str,
        derived_observation_ids: Sequence[str],
    ) -> ProducerSnapshotRecord:
        """Open one child snapshot that stores no new records.

        A native visible line keeps the native segment's stored geometry.
        The child snapshot is the visibility generation; it does not copy
        that line. The snapshot id hashes the derived (visible) observation ids
        exactly as publish_derived_observations does for the same ids, so every
        id issued from this snapshot (host bindings, quantities, run
        fingerprints) is unchanged. The snapshot itself keeps the base
        observation id set because the visible lines are read views of native
        records, not stored records.
        """

        current = self._store.current_revision_by_document.get(document_id)
        if current != revision_id:
            raise ValueError(f"{STALE_REVISION}: revision is not current")
        base = self._store.snapshots.get(base_snapshot_id)
        if (
            base is None
            or base.revision_id != revision_id
            or base.document_id != document_id
        ):
            raise ValueError(f"{SNAPSHOT_MISMATCH}: base snapshot mismatch")
        derived_ids = [str(observation_id) for observation_id in derived_observation_ids]
        if not derived_ids:
            raise ValueError("derived_observation_ids must be non-empty")
        if len(derived_ids) != len(set(derived_ids)):
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: duplicate batch observation id"
            )
        revision = self._store.revisions[revision_id]
        coverage = self._store.coverage_by_revision[revision_id]
        generation = self._store.next_generation()
        snapshot_id = stable_contract_id(
            "source_snapshot",
            {
                "revision_id": revision_id,
                "base_snapshot_id": base_snapshot_id,
                "derived_observation_ids": tuple(sorted(derived_ids)),
                "generation": generation,
            },
            digest_chars=32,
        )
        snapshot = ProducerSnapshotRecord(
            snapshot_id=snapshot_id,
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=revision.source_sha256,
            observation_ids=base.observation_ids,
            producer_method=self._producer_method,
            producer_version=self._producer_version,
            producer_generation=generation,
            parent_snapshot_id=base_snapshot_id,
        )
        self._commit(
            revision=revision,
            coverage=coverage,
            snapshot=snapshot,
            records=(),
            source_bytes=self._store.source_bytes_by_revision[revision_id],
            mark_source_snapshot=False,
        )
        return replace(snapshot)

    def publish_derived_observations(
        self,
        *,
        document_id: str,
        revision_id: str,
        base_snapshot_id: str,
        observations: Sequence[Mapping[str, Any]],
    ) -> ProducerSnapshotRecord:
        """Publish one producer-owned batch of derived observations.

        Every observation's parents must already exist in base_snapshot_id.
        The batch is committed as one immutable snapshot, avoiding repeated
        whole-snapshot cloning when a trusted producer derives many siblings
        from the same source evidence.
        """

        current = self._store.current_revision_by_document.get(document_id)
        if current != revision_id:
            raise ValueError(f"{STALE_REVISION}: revision is not current")
        base = self._store.snapshots.get(base_snapshot_id)
        if (
            base is None
            or base.revision_id != revision_id
            or base.document_id != document_id
        ):
            raise ValueError(f"{SNAPSHOT_MISMATCH}: base snapshot mismatch")
        if not observations:
            raise ValueError("observations must be non-empty")

        revision = self._store.revisions[revision_id]
        coverage = self._store.coverage_by_revision[revision_id]
        generation = self._store.next_generation()

        prepared: list[dict[str, Any]] = []
        derived_ids: list[str] = []
        for raw in observations:
            page_id = _nonempty(str(raw.get("page_id") or ""), "page_id")
            source_partition_id = _nonempty(
                str(raw.get("source_partition_id") or ""),
                "source_partition_id",
            )
            observation_kind = _nonempty(
                str(raw.get("observation_kind") or ""),
                "observation_kind",
            )
            source_primitive_ref = _nonempty(
                str(raw.get("source_primitive_ref") or ""),
                "source_primitive_ref",
            )
            origin_kind = _nonempty(
                str(raw.get("origin_kind") or ""),
                "origin_kind",
            )
            parents = tuple(
                str(parent)
                for parent in (raw.get("parent_observation_ids") or ())
            )
            if not parents:
                raise ValueError(
                    f"{LINEAGE_UNAVAILABLE}: derived observation needs parent"
                )
            for parent_id in parents:
                if (base_snapshot_id, parent_id) not in self._store.observations:
                    raise ValueError(
                        f"{LINEAGE_UNAVAILABLE}: parent not in base snapshot"
                    )
            raw_text = str(raw.get("raw_text") or "")
            geometry = _finite_tuple(raw.get("geometry") or ())
            viewport_value = raw.get("viewport_id")
            viewport_id = (
                str(viewport_value) if viewport_value is not None else None
            )
            payload = {
                "document_id": document_id,
                "revision_id": revision_id,
                "page_id": page_id,
                "partition_id": source_partition_id,
                "kind": observation_kind,
                "primitive_ref": source_primitive_ref,
                "origin_kind": origin_kind,
                "parents": parents,
                "raw_text": raw_text,
                "geometry": geometry,
            }
            supplied_id = raw.get("observation_id")
            derived_id = (
                str(supplied_id)
                if supplied_id is not None
                else stable_contract_id(
                    "source_observation",
                    payload,
                    digest_chars=32,
                )
            )
            if not derived_id:
                raise ValueError("observation_id must be non-empty")
            prepared.append(
                {
                    "observation_id": derived_id,
                    "page_id": page_id,
                    "source_partition_id": source_partition_id,
                    "observation_kind": observation_kind,
                    "source_primitive_ref": source_primitive_ref,
                    "origin_kind": origin_kind,
                    "parents": parents,
                    "raw_text": raw_text,
                    "geometry": geometry,
                    "viewport_id": viewport_id,
                }
            )
            derived_ids.append(derived_id)

        if len(derived_ids) != len(set(derived_ids)):
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: duplicate batch observation id"
            )

        snapshot_id = stable_contract_id(
            "source_snapshot",
            {
                "revision_id": revision_id,
                "base_snapshot_id": base_snapshot_id,
                "derived_observation_ids": tuple(sorted(derived_ids)),
                "generation": generation,
            },
            digest_chars=32,
        )

        # The base snapshot's records stay where they were committed. This
        # generation stores only records it actually adds. Reads re-bind a
        # shared object to the snapshot being resolved.
        derived_records: list[SourceObservationRecord] = []
        for item in prepared:
            record = SourceObservationRecord(
                observation_id=item["observation_id"],
                document_id=document_id,
                revision_id=revision_id,
                source_sha256=revision.source_sha256,
                source_partition_id=item["source_partition_id"],
                page_id=item["page_id"],
                viewport_id=item["viewport_id"],
                observation_kind=item["observation_kind"],
                source_primitive_ref=item["source_primitive_ref"],
                raw_text=item["raw_text"],
                geometry=item["geometry"],
                origin_kind=item["origin_kind"],
                derivation_parent_ids=item["parents"],
                producer_method=self._producer_method,
                producer_version=self._producer_version,
                producer_generation=generation,
                snapshot_id=snapshot_id,
                observation_payload_sha256="",
            )
            record = _clone_observation(
                record,
                observation_payload_sha256=_content_sha256(
                    _record_payload(record)
                ),
            )
            derived_records.append(record)

        fresh = self._fresh_derived_records(base_snapshot_id, derived_records)
        snapshot = ProducerSnapshotRecord(
            snapshot_id=snapshot_id,
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=revision.source_sha256,
            observation_ids=_observation_ids_with_derived(
                base.observation_ids, derived_ids
            ),
            producer_method=self._producer_method,
            producer_version=self._producer_version,
            producer_generation=generation,
            parent_snapshot_id=base_snapshot_id,
        )
        self._commit(
            revision=revision,
            coverage=coverage,
            snapshot=snapshot,
            records=fresh,
            source_bytes=self._store.source_bytes_by_revision[revision_id],
            mark_source_snapshot=False,
        )
        return replace(snapshot)

    def _commit(
        self,
        *,
        revision: SourceRevisionRecord,
        coverage: SourceDecodeCoverageRecord,
        snapshot: ProducerSnapshotRecord,
        records: Sequence[SourceObservationRecord],
        source_bytes: bytes,
        mark_source_snapshot: bool,
    ) -> None:
        staged: dict[tuple[str, str], SourceObservationRecord] = {}
        parent_id = snapshot.parent_snapshot_id
        for record in records:
            key = (snapshot.snapshot_id, record.observation_id)
            prior = staged.get(key)
            if prior is not None and _record_payload(prior) != _record_payload(record):
                raise ProducerIntegrityError(
                    f"{PRODUCER_INTEGRITY_FAILURE}: duplicate observation id differs"
                )
            if parent_id is not None:
                inherited = self._store.observations.get((parent_id, record.observation_id))
                if inherited is not None:
                    if (
                        inherited is not record
                        and _record_payload(inherited) != _record_payload(record)
                    ):
                        raise ProducerIntegrityError(
                            f"{PRODUCER_INTEGRITY_FAILURE}: duplicate observation id differs"
                        )
                    continue
            staged[key] = record
        if parent_id is not None and (
            not self._store.observations.has_snapshot(parent_id)
            or not self._store.record_fingerprints.has_snapshot(parent_id)
        ):
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: base snapshot records are missing"
            )
        self._store.revisions[revision.revision_id] = revision
        self._store.current_revision_by_document[revision.document_id] = revision.revision_id
        existing_source_bytes = self._store.source_bytes_by_revision.get(
            revision.revision_id
        )
        # bytes is immutable. Republishing the object already stored for this
        # revision must not allocate or rehash a second copy of the PDF.
        # A bytearray or a different object is still copied before the hash check.
        if (
            isinstance(source_bytes, bytes)
            and existing_source_bytes is source_bytes
        ):
            stored_source_bytes = source_bytes
        else:
            stored_source_bytes = bytes(source_bytes)
        if not self._store.source_bytes_match_revision(
            revision.revision_id,
            stored_source_bytes,
            revision.source_sha256,
        ):
            raise ProducerIntegrityError(
                f"{PRODUCER_INTEGRITY_FAILURE}: immutable source hash changed"
            )
        self._store.source_bytes_by_revision[revision.revision_id] = stored_source_bytes
        self._store.coverage_by_revision[revision.revision_id] = coverage
        self._store.snapshots[snapshot.snapshot_id] = snapshot
        self._store.cache_snapshot_membership(snapshot)
        _REGISTERED_STORES_BY_SNAPSHOT[snapshot.snapshot_id] = self._store
        _REGISTERED_STORES_BY_SNAPSHOT[revision.revision_id] = self._store
        if parent_id is not None:
            self._store.observations.fork(snapshot.snapshot_id, parent_id)
            self._store.record_fingerprints.fork(snapshot.snapshot_id, parent_id)
        else:
            self._store.observations.open_snapshot(snapshot.snapshot_id)
            self._store.record_fingerprints.open_snapshot(snapshot.snapshot_id)
        for key, record in staged.items():
            self._store.observations[key] = record
            self._store.record_fingerprints[key] = record.observation_payload_sha256
            self._store.committed_record_ids.add(id(record))

        # Seed the verified-read cache only for records this snapshot writes.
        # Inherited records stay on the base snapshot. A later read trusts the
        # committed object while its identity is unchanged, and hashes again
        # when that object is replaced. Any later record/revision/snapshot
        # replacement changes object identity, misses this cache, and triggers
        # the normal full integrity revalidation path in
        # SourceObservationAuthority.resolve.
        # Revision and snapshot values are frozen and identical for every
        # record in this atomic commit. Clone each once instead of repeating
        # the same dataclass copy for every observation in large CAD pages.
        cached_revision = replace(revision)
        cached_snapshot = replace(snapshot)
        for key, record in staged.items():
            result = SourceObservationAuthorityResult(
                status=EvidenceResolutionStatus.CORROBORATED,
                proposition=SOURCE_OBSERVATION_EXISTS,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=("producer_owned_source_observation_resolved",),
                source_revision=cached_revision,
                snapshot=cached_snapshot,
                # Internal verified-cache state may retain the producer-owned
                # frozen record directly. SourceObservationAuthority.resolve()
                # always returns a fresh defensive copy at the public boundary.
                observation=record,
                semantic_enumeration_complete=None,
                decision_scope_complete=None,
            )
            self._store.verified_resolution_cache[key] = (
                revision,
                snapshot,
                record,
                record.observation_payload_sha256,
                result,
            )
        # Verified-result cache entries are disposable acceleration hints, not
        # source truth. Keep the immutable source snapshot, the just-published
        # snapshot, and its immediate parent hot. When many historic derived
        # snapshots accumulate, evict *only* older verified-read hints, never
        # any observation, snapshot, fingerprint, source bytes, or lineage.
        # Older selectors still resolve by independently hashing the retained
        # immutable record and proving its exact snapshot membership.
        if len(self._store.verified_resolution_cache) > _HISTORIC_VERIFIED_CACHE_TARGET:
            keep_snapshot_ids = {
                snapshot.snapshot_id,
                snapshot.parent_snapshot_id,
                self._store.source_snapshot_by_revision.get(revision.revision_id),
            }
            for historic_key in tuple(self._store.verified_resolution_cache):
                if historic_key[0] not in keep_snapshot_ids:
                    self._store.verified_resolution_cache.pop(historic_key, None)
        keep_snapshot_ids = {
            snapshot.snapshot_id,
            self._store.source_snapshot_by_revision.get(revision.revision_id),
        }
        if snapshot.parent_snapshot_id:
            keep_snapshot_ids.add(snapshot.parent_snapshot_id)
        self._store.observations.retain_flats(keep_snapshot_ids)
        self._store.record_fingerprints.retain_flats(keep_snapshot_ids)
        if mark_source_snapshot:
            self._store.source_snapshot_by_revision[revision.revision_id] = snapshot.snapshot_id


class SourceObservationAuthority:
    """Read-only consumer view over producer-owned records."""

    def __init__(self, store: _SourceObservationStore) -> None:
        self._store = store

    def _blocked(self, reason: str) -> SourceObservationAuthorityResult:
        return SourceObservationAuthorityResult(
            status=EvidenceResolutionStatus.ABSTAINED,
            proposition=None,
            physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
            reason_codes=(reason,),
        )

    def _integrity_failure(self) -> SourceObservationAuthorityResult:
        return SourceObservationAuthorityResult(
            status=EvidenceResolutionStatus.CONFLICT,
            proposition=None,
            physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
            reason_codes=(PRODUCER_INTEGRITY_FAILURE,),
        )

    def resolve(self, selector: ObservationSelector) -> SourceObservationAuthorityResult:
        if type(selector) is not ObservationSelector and not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")
        store = self._store
        rev_id = selector.revision_id
        current = store.current_revision_by_document.get(selector.document_id)
        if current is None:
            return self._blocked(SOURCE_UNAVAILABLE)
        if current != rev_id:
            return self._blocked(STALE_REVISION)
        revision = store.revisions.get(rev_id)
        source_bytes = store.source_bytes_by_revision.get(rev_id)
        if revision is None or source_bytes is None:
            return self._integrity_failure()
        rev_sha = revision.source_sha256
        cached_sig = store.verified_source_integrity_by_revision.get(rev_id)
        if (
            cached_sig is None
            or cached_sig[0] is not source_bytes
            or cached_sig[1] != rev_sha
        ):
            if not store.source_bytes_match_revision(rev_id, source_bytes, rev_sha):
                return self._integrity_failure()
        if selector.source_sha256 != rev_sha:
            return self._blocked(SOURCE_HASH_MISMATCH)
        snap_id = selector.snapshot_id
        snapshot = store.snapshots.get(snap_id)
        if (
            snapshot is None
            or snapshot.document_id != selector.document_id
            or snapshot.revision_id != rev_id
            or snapshot.source_sha256 != selector.source_sha256
        ):
            return self._blocked(SNAPSHOT_MISMATCH)
        obs_id = selector.observation_id
        observations = store.observations
        record = observations.get((snap_id, obs_id))
        if record is None:
            return self._blocked(OBSERVATION_UNAVAILABLE)
        if not store.snapshot_contains_observation(snapshot, obs_id):
            return self._integrity_failure()
        key = (snap_id, obs_id)
        expected = store.record_fingerprints.get((snap_id, obs_id))
        cached = store.verified_resolution_cache.get(key)
        if (
            expected is not None
            and cached is not None
            and cached[0] is revision
            and cached[1] is snapshot
            and cached[2] is record
            and cached[3] == expected
            and (
                not record.derivation_parent_ids
                or all(
                    (snap_id, parent_id) in observations
                    for parent_id in record.derivation_parent_ids
                )
            )
        ):
            # The cached object is internal validation state. Return fresh
            # defensive copies so even object.__setattr__ on a frozen value
            # cannot poison subsequent authority reads.
            return _clone_result_bound(
                cached[4],
                _clone_revision_exact(revision),
                _clone_snapshot_exact(snapshot),
                _bind_record_to_snapshot(record, snapshot),
            )

        if not committed_record_is_trusted(
            store, snap_id, record, expected
        ):
            actual = _content_sha256(_record_payload(record))
            if expected is None or expected != actual or record.observation_payload_sha256 != actual:
                store.verified_resolution_cache.pop(key, None)
                return self._integrity_failure()
            for parent_id in record.derivation_parent_ids:
                if (snap_id, parent_id) not in observations:
                    store.verified_resolution_cache.pop(key, None)
                    return self._blocked(LINEAGE_UNAVAILABLE)
        result = SourceObservationAuthorityResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            proposition=SOURCE_OBSERVATION_EXISTS,
            physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
            reason_codes=("producer_owned_source_observation_resolved",),
            source_revision=_clone_revision_exact(revision),
            snapshot=_clone_snapshot_exact(snapshot),
            observation=_bind_record_to_snapshot(record, snapshot),
            semantic_enumeration_complete=None,
            decision_scope_complete=None,
        )
        store.verified_resolution_cache[key] = (
            revision,
            snapshot,
            record,
            expected,
            result,
        )
        return _clone_result_bound(
            result,
            _clone_revision_exact(revision),
            _clone_snapshot_exact(snapshot),
            _bind_record_to_snapshot(record, snapshot),
        )

    def coverage(
        self, *, document_id: str, revision_id: str
    ) -> Optional[SourceDecodeCoverageRecord]:
        coverage = self._store.coverage_by_revision.get(revision_id)
        if coverage is None or coverage.document_id != document_id:
            return None
        return replace(coverage)


__all__ = [
    "get_source_observation_store_for_snapshot",
    "LINEAGE_UNAVAILABLE",
    "NativePageImagePlacement",
    "OBSERVATION_UNAVAILABLE",
    "PHYSICAL_OPENING_EXISTENCE_UNRESOLVED",
    "PRODUCER_INTEGRITY_FAILURE",
    "SNAPSHOT_MISMATCH",
    "SOURCE_HASH_MISMATCH",
    "SOURCE_OBSERVATION_EXISTS",
    "SOURCE_UNAVAILABLE",
    "STALE_REVISION",
    "ObservationSelector",
    "ProducerIntegrityError",
    "ProducerSnapshotRecord",
    "PublishedSourceSnapshot",
    "SourceDecodeCoverageRecord",
    "SourceObservationAuthority",
    "SourceObservationAuthorityResult",
    "SourceObservationProducer",
    "SourceObservationRecord",
    "SourceRevisionRecord",
]
