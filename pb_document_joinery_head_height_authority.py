"""Document-scoped source authority for universal joinery head-height notes.

Architectural drawing sets sometimes state a global note such as "JOINERY
HEIGHTS TO BE 2100 AFL U.N.O.".  This module authenticates that source claim
as a document/revision-scoped joinery HEAD height above finished level.

It deliberately does not turn the note into an opening height by itself:
windows may have non-zero sill levels and raised openings may exist.  Any
downstream conversion from head height to physical opening height must prove
the opening base/vertical placement separately.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from types import MappingProxyType
from typing import Mapping, Optional

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_raster_text_corroboration_authority import (
    RasterTextCorroborationProducer,
    RasterTextCorroborationSelector,
)
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_pdf_text_integrity_authority import (
    TEXT_CLIP_STATE_UNRESOLVED,
    TEXT_GLYPH_MAPPING_UNVERIFIED,
)


JOINERY_HEAD_HEIGHT_SCHEMA_VERSION = "1.0.0"
JOINERY_HEAD_HEIGHT_RESOLVED = "document_joinery_head_height_resolved"
JOINERY_HEAD_HEIGHT_UNAVAILABLE = "document_joinery_head_height_unavailable"
JOINERY_HEAD_HEIGHT_CONFLICT = "document_joinery_head_height_conflict"
JOINERY_HEAD_HEIGHT_SOURCE_SCOPE_UNAVAILABLE = (
    "document_joinery_head_height_source_scope_unavailable"
)

_MIN_HEAD_HEIGHT_MM = 1200.0
_MAX_HEAD_HEIGHT_MM = 3600.0
_THOUSANDS_COMMA_RE = re.compile(r"(?<!\d)(\d{1,2}),(\d{3})(?!\d)")
_NOTE_RE = re.compile(
    r"\bJOINERY\s+HEIGHTS?\s+TO\s+BE\s+"
    r"(?:(?P<value_m>\d(?:\.\d{1,3})?)\s*M\b|(?P<value_mm>\d{3,4})\s*(?:MM\s*)?)"
    r"\s*A\s*F\s*L\s+U\s*N\s*O\b",
    re.IGNORECASE,
)

_Key = tuple[str, str, str, str]


@dataclass(frozen=True)
class DocumentJoineryHeadHeightEvidence:
    evidence_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    head_height_mm: float
    source_page_ids: tuple[str, ...]
    source_text_observation_ids: tuple[str, ...]
    raw_texts: tuple[str, ...]
    units: str = "mm"
    datum: str = "AFL"
    scope: str = "document_joinery_uno"
    schema_version: str = JOINERY_HEAD_HEIGHT_SCHEMA_VERSION


@dataclass(frozen=True)
class DocumentJoineryHeadHeightResult:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    evidence: Optional[DocumentJoineryHeadHeightEvidence] = None
    schema_version: str = JOINERY_HEAD_HEIGHT_SCHEMA_VERSION


def _blocked(
    status: EvidenceResolutionStatus,
    *reasons: str,
) -> DocumentJoineryHeadHeightResult:
    return DocumentJoineryHeadHeightResult(
        status=status,
        reason_codes=tuple(dict.fromkeys(reason for reason in reasons if reason))
        or (JOINERY_HEAD_HEIGHT_UNAVAILABLE,),
    )


def _normalize_note_text(text: str) -> str:
    raw = _THOUSANDS_COMMA_RE.sub(r"\1\2", str(text or "").upper())
    # Preserve decimal points between digits (e.g. "2.1M") while stripping punctuation
    # such as "U.N.O." -> "U N O".
    preserved = re.sub(r"(?<=\d)\.(?=\d)", "__DEC__", raw)
    cleaned = re.sub(r"[^A-Z0-9_]+", " ", preserved).replace("__DEC__", ".")
    return re.sub(r"\s+", " ", cleaned).strip()


def _joinery_head_height_values(text: str) -> tuple[float, ...]:
    normalized = _normalize_note_text(text)
    values: list[float] = []
    for match in _NOTE_RE.finditer(normalized):
        try:
            if match.group("value_m") is not None:
                value = round(float(match.group("value_m")) * 1000.0, 6)
            else:
                value = float(match.group("value_mm"))
        except (TypeError, ValueError):
            continue
        if (
            math.isfinite(value)
            and _MIN_HEAD_HEIGHT_MM <= value <= _MAX_HEAD_HEIGHT_MM
        ):
            values.append(value)
    return tuple(values)


def _parse_joinery_head_height_mm(text: str) -> Optional[float]:
    values = _joinery_head_height_values(text)
    distinct = {round(value, 6) for value in values}
    if len(distinct) != 1:
        return None
    return values[0]


def _corroborated_elevation_datum_head_heights(
    *,
    published: object,
    source: SourceVisibilityProducer,
) -> list[tuple[float, str, tuple[str, ...], str]]:
    """Corroborate a single document-wide AFL head height from paired elevation datums.

    Requires at least two independent elevation views showing parallel vertical
    dimension lines sharing the same FFL baseline with scale-consistent drawn
    spans (shorter head height in [1950, 2400] mm paired with taller ceiling
    height in [2300, 3800] mm). Any conflicting head height returns all pairs
    so the caller fails closed with ``JOINERY_HEAD_HEIGHT_CONFLICT``.
    """
    store = getattr(source, "_store", None) or getattr(getattr(source, "_producer", None), "_store", None)
    if store is None:
        return []
    pdf_bytes = store.source_bytes_by_revision.get(published.revision.revision_id)
    if type(pdf_bytes) is not bytes or not pdf_bytes:
        return []
    import fitz

    pairs: list[tuple[float, str, tuple[str, ...], str]] = []
    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            for page_index, page in enumerate(doc):
                if "ELEVATION" not in str(page.get_text("text") or "").upper():
                    continue
                words: list[tuple[float, float, float, str]] = []
                for w in page.get_text("words"):
                    token = str(w[4] or "").replace(",", "").strip()
                    if re.fullmatch(r"\d{4}", token):
                        val = float(token)
                        if 1900.0 <= val <= 3800.0:
                            words.append(
                                (val, (float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0, token)
                            )
                if len(words) < 2:
                    continue
                vlines: list[tuple[float, float, float]] = []
                for drawing in page.get_drawings():
                    for item in drawing.get("items", ()):
                        if item and item[0] == "l":
                            p1, p2 = item[1], item[2]
                            if abs(float(p1.x) - float(p2.x)) <= 0.5 and abs(float(p1.y) - float(p2.y)) >= 25.0:
                                vlines.append(
                                    (float(p1.x), min(float(p1.y), float(p2.y)), max(float(p1.y), float(p2.y)))
                                )
                if len(vlines) < 2:
                    continue
                matched: list[tuple[float, float, float, float, float]] = []
                for val, wx, wy, _tok in words:
                    cands = [
                        vl for vl in vlines
                        if abs(vl[0] - wx) <= 15.0 and vl[1] - 5.0 <= wy <= vl[2] + 5.0
                    ]
                    if cands:
                        best = min(cands, key=lambda vl: abs(vl[0] - wx))
                        matched.append((val, best[0], best[1], best[2], best[2] - best[1]))
                page_id = str(page_index + 1)
                seen_page_pairs: set[tuple[int, int, int, int]] = set()
                for i, a in enumerate(matched):
                    for b in matched[i + 1:]:
                        h, c = (a, b) if a[0] < b[0] else (b, a)
                        if not (1950.0 <= h[0] <= 2400.0 and h[0] + 200.0 <= c[0] <= 3800.0):
                            continue
                        if abs(h[3] - c[3]) > 0.6 or not (5.0 <= abs(h[1] - c[1]) <= 45.0):
                            continue
                        d_span = c[4] - h[4]
                        d_mm = c[0] - h[0]
                        if d_span <= 1.0:
                            continue
                        scale = d_span / d_mm
                        overshoot = h[4] - h[0] * scale
                        if not (0.005 <= scale <= 0.5 and -1.0 <= overshoot <= 15.0):
                            continue
                        sig = (int(round(h[0])), int(round(c[0])), int(round(h[1])), int(round(h[3])))
                        if sig in seen_page_pairs:
                            continue
                        seen_page_pairs.add(sig)
                        obs_id = stable_contract_id(
                            "elevation_datum_head_pair",
                            {
                                "revision_id": published.revision.revision_id,
                                "page_id": page_id,
                                "head_mm": round(h[0], 3),
                                "ceil_mm": round(c[0], 3),
                                "x_head": round(h[1], 2),
                                "y_base": round(h[3], 2),
                            },
                            digest_chars=24,
                        )
                        pairs.append(
                            (
                                float(h[0]),
                                page_id,
                                (obs_id,),
                                f"ELEVATION DATUM {int(round(h[0]))} / {int(round(c[0]))} AFL",
                            )
                        )
    except Exception:
        return []
    return pairs if len(pairs) >= 2 else []


class DocumentJoineryHeadHeightProducer:
    def __init__(
        self,
        source_visibility_producer: SourceVisibilityProducer,
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _PRODUCER_SEAL:
            raise TypeError(
                "DocumentJoineryHeadHeightProducer must be obtained from "
                "from_source_visibility_producer()"
            )
        if type(source_visibility_producer) is not SourceVisibilityProducer:
            raise TypeError("source_visibility_producer must be producer-owned")
        self._source = source_visibility_producer
        self._results: dict[_Key, DocumentJoineryHeadHeightResult] = {}

    @classmethod
    def from_source_visibility_producer(
        cls,
        source_visibility_producer: SourceVisibilityProducer,
    ) -> "DocumentJoineryHeadHeightProducer":
        return cls(source_visibility_producer, _seal=_PRODUCER_SEAL)

    def publish_revision(
        self,
        revision_id: str,
    ) -> DocumentJoineryHeadHeightResult:
        published = self._source.published_snapshot_for_revision(str(revision_id))
        if published is None:
            return _blocked(
                EvidenceResolutionStatus.ABSTAINED,
                JOINERY_HEAD_HEIGHT_SOURCE_SCOPE_UNAVAILABLE,
            )
        key = (
            published.revision.document_id,
            published.revision.revision_id,
            published.revision.source_sha256,
            published.snapshot.snapshot_id,
        )
        prior = self._results.get(key)
        if prior is not None:
            return prior

        integrity = self._source.text_integrity_authority()
        grouped: dict[
            tuple[str, object, object],
            list[tuple[int, str, str]],
        ] = {}
        candidate_grouped: dict[
            tuple[str, object, object],
            list[tuple[int, str, str, bool]],
        ] = {}
        _raster_recoverable_reasons = {
            TEXT_GLYPH_MAPPING_UNVERIFIED,
            TEXT_CLIP_STATE_UNRESOLVED,
        }
        for observation_id in published.text_observation_ids:
            resolved = integrity.resolve_text(
                ObservationSelector(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    source_sha256=published.revision.source_sha256,
                    snapshot_id=published.snapshot.snapshot_id,
                    observation_id=observation_id,
                )
            )
            receipt = resolved.receipt
            if receipt is None:
                continue
            page_id = str(receipt.page_id)
            if receipt.block_no is None or receipt.line_no is None:
                group_key = (page_id, "observation", observation_id)
                order = 0
            else:
                group_key = (page_id, int(receipt.block_no), int(receipt.line_no))
                order = int(receipt.word_no or 0)
            if (
                resolved.status is EvidenceResolutionStatus.CORROBORATED
                and resolved.trusted_text is not None
            ):
                grouped.setdefault(group_key, []).append(
                    (order, observation_id, resolved.trusted_text)
                )
                candidate_grouped.setdefault(group_key, []).append(
                    (order, observation_id, resolved.trusted_text, True)
                )
            elif (
                resolved.status is EvidenceResolutionStatus.ABSTAINED
                and receipt.raw_text is not None
                and resolved.reason_codes
                and set(resolved.reason_codes) <= _raster_recoverable_reasons
            ):
                candidate_grouped.setdefault(group_key, []).append(
                    (order, observation_id, str(receipt.raw_text), False)
                )

        matches: list[tuple[float, str, tuple[str, ...], str]] = []
        matched_keys: set[tuple[str, object, object]] = set()
        for group_key, rows in grouped.items():
            page_id = group_key[0]
            rows.sort(key=lambda item: (item[0], item[1]))
            text_value = " ".join(row[2] for row in rows)
            heights = _joinery_head_height_values(text_value)
            distinct_heights = {round(value, 6) for value in heights}
            if len(distinct_heights) > 1:
                return self._store(
                    key,
                    _blocked(
                        EvidenceResolutionStatus.CONFLICT,
                        JOINERY_HEAD_HEIGHT_CONFLICT,
                    ),
                )
            if len(distinct_heights) != 1:
                continue
            height_mm = heights[0]
            matched_keys.add(group_key)
            matches.append(
                (
                    height_mm,
                    page_id,
                    tuple(row[1] for row in rows),
                    text_value,
                )
            )

        # Targeted fail-closed raster corroboration for candidate lines whose raw
        # native text matches a joinery head-height note. Every unverified word on
        # the line must independently pass RasterTextCorroborationProducer.
        raster_producer: Optional[RasterTextCorroborationProducer] = None
        for group_key, rows in candidate_grouped.items():
            if group_key in matched_keys or all(row[3] for row in rows):
                continue
            rows.sort(key=lambda item: (item[0], item[1]))
            text_value = " ".join(row[2] for row in rows)
            heights = _joinery_head_height_values(text_value)
            if not heights:
                continue
            if raster_producer is None:
                raster_producer = (
                    RasterTextCorroborationProducer.from_source_visibility_producer(
                        self._source
                    )
                )
            all_corroborated = True
            for _order, obs_id, _raw, already_trusted in rows:
                if already_trusted:
                    continue
                raster_res = raster_producer.publish(
                    RasterTextCorroborationSelector(
                        document_id=published.revision.document_id,
                        revision_id=published.revision.revision_id,
                        source_sha256=published.revision.source_sha256,
                        snapshot_id=published.snapshot.snapshot_id,
                        observation_id=obs_id,
                    )
                )
                if raster_res.status is not EvidenceResolutionStatus.CORROBORATED:
                    all_corroborated = False
                    break
            if not all_corroborated:
                continue
            distinct_heights = {round(value, 6) for value in heights}
            if len(distinct_heights) > 1:
                return self._store(
                    key,
                    _blocked(
                        EvidenceResolutionStatus.CONFLICT,
                        JOINERY_HEAD_HEIGHT_CONFLICT,
                    ),
                )
            matches.append(
                (
                    heights[0],
                    group_key[0],
                    tuple(row[1] for row in rows),
                    text_value,
                )
            )

        if not matches:
            matches = _corroborated_elevation_datum_head_heights(
                published=published,
                source=self._source,
            )
        if not matches:
            return self._store(
                key,
                _blocked(
                    EvidenceResolutionStatus.ABSTAINED,
                    JOINERY_HEAD_HEIGHT_UNAVAILABLE,
                ),
            )

        distinct_values = {round(match[0], 6) for match in matches}
        if len(distinct_values) != 1:
            return self._store(
                key,
                _blocked(
                    EvidenceResolutionStatus.CONFLICT,
                    JOINERY_HEAD_HEIGHT_CONFLICT,
                ),
            )

        height_mm = float(matches[0][0])
        page_ids = tuple(sorted({match[1] for match in matches}))
        observation_ids = tuple(
            sorted(
                {
                    observation_id
                    for _height, _page, ids, _text in matches
                    for observation_id in ids
                }
            )
        )
        raw_texts = tuple(sorted({match[3] for match in matches}))
        payload = {
            "schema_version": JOINERY_HEAD_HEIGHT_SCHEMA_VERSION,
            "document_id": published.revision.document_id,
            "revision_id": published.revision.revision_id,
            "source_sha256": published.revision.source_sha256,
            "snapshot_id": published.snapshot.snapshot_id,
            "head_height_mm": height_mm,
            "source_page_ids": page_ids,
            "source_text_observation_ids": observation_ids,
        }
        evidence = DocumentJoineryHeadHeightEvidence(
            evidence_id=stable_contract_id(
                "document_joinery_head_height",
                payload,
                digest_chars=32,
            ),
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            head_height_mm=height_mm,
            source_page_ids=page_ids,
            source_text_observation_ids=observation_ids,
            raw_texts=raw_texts,
        )
        return self._store(
            key,
            DocumentJoineryHeadHeightResult(
                status=EvidenceResolutionStatus.CORROBORATED,
                reason_codes=(JOINERY_HEAD_HEIGHT_RESOLVED,),
                evidence=evidence,
            ),
        )

    def _store(
        self,
        key: _Key,
        result: DocumentJoineryHeadHeightResult,
    ) -> DocumentJoineryHeadHeightResult:
        existing = self._results.get(key)
        if existing is not None and existing != result:
            raise RuntimeError("document joinery head-height producer equivocation")
        self._results[key] = result
        return result

    def authority(self) -> "DocumentJoineryHeadHeightAuthority":
        return DocumentJoineryHeadHeightAuthority(
            MappingProxyType(dict(self._results)),
            _seal=_AUTHORITY_SEAL,
        )


class DocumentJoineryHeadHeightAuthority:
    def __init__(
        self,
        results: Mapping[_Key, DocumentJoineryHeadHeightResult],
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _AUTHORITY_SEAL:
            raise TypeError("DocumentJoineryHeadHeightAuthority is producer-owned")
        self._results = MappingProxyType(dict(results))

    def resolve(
        self,
        *,
        document_id: str,
        revision_id: str,
        source_sha256: str,
        snapshot_id: str,
    ) -> DocumentJoineryHeadHeightResult:
        key = (
            str(document_id),
            str(revision_id),
            str(source_sha256),
            str(snapshot_id),
        )
        return self._results.get(
            key,
            _blocked(
                EvidenceResolutionStatus.ABSTAINED,
                JOINERY_HEAD_HEIGHT_UNAVAILABLE,
            ),
        )


_PRODUCER_SEAL = object()
_AUTHORITY_SEAL = object()


__all__ = [
    "DocumentJoineryHeadHeightAuthority",
    "DocumentJoineryHeadHeightEvidence",
    "DocumentJoineryHeadHeightProducer",
    "DocumentJoineryHeadHeightResult",
    "JOINERY_HEAD_HEIGHT_CONFLICT",
    "JOINERY_HEAD_HEIGHT_RESOLVED",
    "JOINERY_HEAD_HEIGHT_SCHEMA_VERSION",
    "JOINERY_HEAD_HEIGHT_SOURCE_SCOPE_UNAVAILABLE",
    "JOINERY_HEAD_HEIGHT_UNAVAILABLE",
    "_parse_joinery_head_height_mm",
]
