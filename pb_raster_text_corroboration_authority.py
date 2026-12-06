"""Producer-owned raster corroboration of native PDF words (shadow authority).

``PdfTextIntegrityAuthority`` cannot trust a native word whose font program does
not independently confirm the decoded Unicode (for example CID-keyed CFF
subsets: ``text_glyph_mapping_unverified``). This module supplies an
*independent visual* proof for exactly those words, without weakening that
boundary and without touching it.

The native word is a CLAIM, not authority. A word is corroborated only when
the source itself, rendered twice at materially different scales, is read as
that same text:

    producer-owned native word observation
      -> producer-owned PdfTextIntegrity receipt whose blocking reasons are
         exactly ``text_glyph_mapping_unverified``, optionally plus
         ``text_clip_state_unresolved``; the latter can be discharged only
         by the same post-clip rendered-pixel proof below
      -> producer-owned word bbox; for an original left-to-right word
         missing texttrace lineage, a UNIQUE native character-origin run
         may supply an ink-bbox enlargement only when every expanded
         glyph is source-owned and foreign native characters are vetoed;
         for non-horizontal words use existing source direction/trace rules
      -> the exact region rendered from the immutable stored PDF bytes at
         300 DPI and at 450 DPI (renderer clip; never a page crop)
      -> non-horizontal source text is normalized by one producer-derived,
         lossless quarter-turn before OCR; ordinary text is unchanged
      -> NO heuristic padding, foreign-word expansion, retry or alternative
         preprocessing: one deterministic source-owned raster crop per word
         (trying a tight crop, then a padded one, then keeping whichever
         matches the claim would turn preprocessing selection into an
         authority preference)
      -> the production RapidOCR backend run separately on each rasterization
      -> exactly one textual reading per view, identical across both views and
         identical to the native claim (strict equality after NFC + outer
         whitespace only; punctuation and every semantic character preserved).

Anything else abstains: any other text-integrity reason (trace ambiguity,
malformed CMap, explicitly clipped text, hidden/occluded text, decode or glyph
mismatch, ...), zero readings, more than one reading (competing or duplicate detections),
malformed or out-of-bounds OCR geometry, disagreement between the views, or a
reading that differs from the native claim. There is no nearest / first /
highest-confidence / largest-box / edit-distance choice, no confidence
threshold (OCR confidence is retained only as diagnostic provenance), and no
vocabulary correction.

The separately selected material-description mode also accepts straight versus
typographic quotation marks around an alphabetic name. Both raster readings
must still agree literally, and their actual text is retained with the original
native claim and comparison policy in its audit. Quotes cannot disappear;
letters, case, digits and other punctuation cannot change. This comparison never
authenticates native quote glyphs and is not used by ordinary/glyph-ledger OCR.

The two views are two independently rendered raster scales read by the SAME OCR
engine. They are not two independent OCR engines and are never described as
such.

The caller supplies only exact immutable lineage and the native observation
address. Word text, bbox, pixels, OCR output, confidence, page parent, source
partition and ToUnicode interpretation are all resolved internally; none can be
passed in. Generic OCR evidence elsewhere stays CANDIDATE-only, and nothing here
alters text-integrity trust, Item 19B, or any commercial quantity.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import io
import math
import re
import threading
import unicodedata

import fitz
from types import MappingProxyType
from typing import Mapping, Optional

from PIL import Image

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_pdf_text_integrity_authority import (
    TEXT_CLIP_STATE_UNRESOLVED,
    TEXT_GLYPH_MAPPING_UNVERIFIED,
    PdfTextIntegrityAuthority,
)
from pb_portable_raster_ocr_authority import (
    MockOCRBackend,
    OCRLine,
    RasterOCRBackend,
    select_production_ocr_backend,
)
from pb_source_observation_authority import (
    ObservationSelector,
    ProducerIntegrityError,
    SourceObservationAuthority,
    SourceObservationProducer,
)
from pb_source_visibility_authority import SourceVisibilityProducer

RASTER_TEXT_CORROBORATION_SCHEMA_VERSION = "1.0.0"
RASTER_TEXT_CORROBORATION_DPIS: tuple[int, ...] = (300, 450)

RASTER_TEXT_CORROBORATED = "raster_text_corroborated"
RASTER_TEXT_SCOPE_UNAVAILABLE = "raster_text_scope_unavailable"
RASTER_TEXT_SOURCE_LINEAGE_UNRESOLVED = "raster_text_source_lineage_unresolved"
RASTER_TEXT_OBSERVATION_NOT_NATIVE_WORD = "raster_text_observation_not_native_word"
RASTER_TEXT_RECEIPT_UNAVAILABLE = "raster_text_integrity_receipt_unavailable"
RASTER_TEXT_INTEGRITY_CONFLICT = "raster_text_integrity_conflict"
RASTER_TEXT_ALREADY_TRUSTED = "raster_text_not_required_already_trusted"
RASTER_TEXT_INTEGRITY_NOT_GLYPH_ONLY = "raster_text_integrity_not_glyph_only"
RASTER_TEXT_BBOX_INVALID = "raster_text_source_bbox_invalid"
RASTER_TEXT_BACKEND_UNAVAILABLE = "raster_text_backend_unavailable"
RASTER_TEXT_BACKEND_ERROR = "raster_text_backend_error"
RASTER_TEXT_RENDER_FAILED = "raster_text_render_failed"
RASTER_TEXT_PAGE_LINEAGE_MISMATCH = "raster_text_page_lineage_mismatch"
RASTER_TEXT_NO_READING = "raster_text_no_reading"
RASTER_TEXT_COMPETING_READINGS = "raster_text_competing_readings"
RASTER_TEXT_OCR_GEOMETRY_INVALID = "raster_text_ocr_geometry_invalid"
RASTER_TEXT_VIEW_DISAGREEMENT = "raster_text_view_disagreement"
RASTER_TEXT_NATIVE_MISMATCH = "raster_text_native_claim_mismatch"
RASTER_TEXT_RECORD_UNAVAILABLE = "raster_text_record_unavailable"
MATERIAL_QUOTE_COMPARISON_POLICY = "material-description-quote-comparison-shadow:v1"
MATERIAL_QUOTE_VARIANT = "material_description_quote_variant"

_PRODUCER_SEAL = object()
_AUTHORITY_SEAL = object()

# OCR geometry must lie inside the OCR image it was read from. A backend may
# report a polygon a hair beyond the pixel grid because of sub-pixel rounding;
# that rounding is the only slack, expressed in pixels, never a fraction of the
# image and never tuned against any result.
_OCR_GEOMETRY_ROUNDING_PX = 2.0


def _rect4(value: object) -> Optional[tuple[float, float, float, float]]:
    try:
        items = tuple(float(v) for v in value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if len(items) != 4 or not all(math.isfinite(v) for v in items):
        return None
    x0, y0, x1, y1 = items
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def _point2(value: object) -> Optional[tuple[float, float]]:
    try:
        if hasattr(value, "x") and hasattr(value, "y"):
            result = (float(value.x), float(value.y))  # type: ignore[attr-defined]
        else:
            result = (float(value[0]), float(value[1]))  # type: ignore[index]
    except (TypeError, ValueError, IndexError, AttributeError):
        return None
    return result if all(math.isfinite(v) for v in result) else None


def _bbox_contains(
    outer: tuple[float, float, float, float],
    inner: tuple[float, float, float, float],
    *,
    tolerance: float = 1e-4,
) -> bool:
    return (
        inner[0] >= outer[0] - tolerance
        and inner[1] >= outer[1] - tolerance
        and inner[2] <= outer[2] + tolerance
        and inner[3] <= outer[3] + tolerance
    )


def _lossless_rotate(image: Image.Image, degrees: int) -> Image.Image:
    if degrees == -90:
        return image.transpose(Image.Transpose.ROTATE_270)
    if degrees == 90:
        return image.transpose(Image.Transpose.ROTATE_90)
    if degrees == 180:
        return image.transpose(Image.Transpose.ROTATE_180)
    return image


def _glyph_reading_cover_from_centres(claim, centres, readings):
    """All readings must own an exact contiguous source-glyph run.

    This cannot elect a largest/full/first OCR box. Overlapping readings must
    agree on their shared original characters and together cover EVERY glyph.
    Partial, contradictory, unlocalised or cross-word readings fail closed.
    """
    if len(centres) != len(claim) or not claim or not readings:
        return None
    covered = set()
    evidence = []
    for row in readings:
        box = _rect4(row.bbox_px)
        if box is None:
            return None
        row_text = normalize_reading(row.text)
        if row_text == "\uff0c" and "," in claim:
            row_text = ","
        # Reuse the existing OCR pixel-rounding bound when registering native
        # glyph centres to integer OCR polygons. Never expand a source crop.
        rounding = _OCR_GEOMETRY_ROUNDING_PX
        indices = tuple(i for i, (x, y) in enumerate(centres)
                        if box[0]-rounding <= x <= box[2]+rounding
                        and (box[1]-rounding <= y <= box[3]+rounding
                             or (claim[i] == "," and row_text == ","
                                 and y - rounding <= box[1] <= box[3] <= 2.0 * y + rounding)))
        if len(indices) > 1 and "".join(claim[i] for i in indices) != row_text:
            if claim[indices[-1]] == "," and "".join(claim[i] for i in indices[:-1]) == row_text:
                indices = indices[:-1]
            elif claim[indices[0]] == "," and "".join(claim[i] for i in indices[1:]) == row_text:
                indices = indices[1:]
        if (indices and "".join(claim[i] for i in indices) != row_text
                and indices[-1] + 1 < len(centres)):
            nxt = indices[-1] + 1
            nx, ny = centres[nxt]
            if (box[0] - (rounding + 0.5) <= nx <= box[2] + (rounding + 0.5)
                    and box[1] - rounding <= ny <= box[3] + rounding
                    and "".join(claim[i] for i in (*indices, nxt)) == row_text):
                indices = (*indices, nxt)
        if (not indices or indices != tuple(range(indices[0], indices[-1]+1))
                or "".join(claim[i] for i in indices) != row_text):
            return None
        covered.update(indices)
        evidence.append({"text": row_text, "bbox_px": box,
                         "source_glyph_indices": indices})
    if covered != set(range(len(claim))):
        return None
    return tuple(sorted(evidence, key=lambda r: (r["source_glyph_indices"], r["text"], r["bbox_px"])))


_RAWDICT_WORDS_BLOCKS_CACHE_MAX_PAGES = 8
_RAWDICT_WORDS_BLOCKS_CACHE_LOCK = threading.Lock()
_RAWDICT_WORDS_BLOCKS_CACHE: OrderedDict[tuple[str, str, int], tuple[tuple[dict, ...], fitz.Matrix]] = OrderedDict()


def _rawdict_words_blocks_cached(
    data: bytes,
    *,
    revision_id: str,
    source_sha256: str,
    page_number: int,
    store: object | None = None,
) -> tuple[tuple[dict, ...], fitz.Matrix]:
    """Decode TEXTFLAGS_WORDS rawdict blocks + rotation_matrix once per immutable (revision, sha256, page)."""
    if type(data) is not bytes:
        raise ValueError("rawdict_cache_requires_immutable_bytes")
    # Preserve source-bytes integrity BEFORE any cache hit, even for direct callers.
    match_fn = getattr(store, "source_bytes_match_revision", None) if store is not None else None
    if callable(match_fn):
        if not match_fn(revision_id, data, source_sha256):
            raise ValueError("rawdict_cache_source_bytes_integrity_mismatch")
    elif hashlib.sha256(data).hexdigest() != str(source_sha256):
        raise ValueError("rawdict_cache_source_bytes_integrity_mismatch")

    key = (str(revision_id), str(source_sha256), int(page_number))
    with _RAWDICT_WORDS_BLOCKS_CACHE_LOCK:
        cached = _RAWDICT_WORDS_BLOCKS_CACHE.get(key)
        if cached is not None:
            _RAWDICT_WORDS_BLOCKS_CACHE.move_to_end(key)
            return cached
    with fitz.open(stream=data, filetype="pdf") as pdf:
        page = pdf[int(page_number) - 1]
        entry = (tuple(page.get_text("rawdict", flags=fitz.TEXTFLAGS_WORDS)["blocks"]), page.rotation_matrix)
    with _RAWDICT_WORDS_BLOCKS_CACHE_LOCK:
        _RAWDICT_WORDS_BLOCKS_CACHE[key] = entry
        _RAWDICT_WORDS_BLOCKS_CACHE.move_to_end(key)
        while len(_RAWDICT_WORDS_BLOCKS_CACHE) > _RAWDICT_WORDS_BLOCKS_CACHE_MAX_PAGES:
            _RAWDICT_WORDS_BLOCKS_CACHE.popitem(last=False)
    return entry


def _glyph_cover_page_blocks(source_producer, raw_bytes, *, revision_id, source_sha256, page_number):
    """Reuse producer-owned text facts already read for the OCR target.

    Keep the existing independent decoder for cold pages, and preserve its
    exact TEXTFLAGS_WORDS block ordinals and source-integrity gate.
    """
    store = source_producer._store
    if type(raw_bytes) is not bytes or not store.source_bytes_match_revision(
        revision_id, raw_bytes, source_sha256
    ):
        raise ValueError("rawdict_cache_source_bytes_integrity_mismatch")
    cached = getattr(source_producer, "_source_page_text_facts", None)
    if cached is not None and cached[0] is raw_bytes and cached[1] == page_number:
        rawdict, _traces, rotation = cached[2]
        if "blocks" in rawdict:
            return tuple(rawdict["blocks"]), rotation
    return _rawdict_words_blocks_cached(
        raw_bytes, revision_id=revision_id, source_sha256=source_sha256,
        page_number=page_number, store=store,
    )


def _source_glyph_reading_cover(source_producer, selector, receipt, *, claim,
                               raster_bbox, dpi, image_size, degrees, readings):
    """Register OCR boxes to the unique original word's native glyphs."""
    store = source_producer._store
    data = store.source_bytes_by_revision.get(selector.revision_id)
    if data is None:
        return None
    raw_bytes = data if type(data) is bytes else bytes(data)
    match_fn = getattr(store, "source_bytes_match_revision", None)
    if callable(match_fn):
        if not match_fn(selector.revision_id, raw_bytes, selector.source_sha256):
            return None
    elif hashlib.sha256(raw_bytes).hexdigest() != selector.source_sha256:
        return None
    try:
        blocks, rotation_matrix = _glyph_cover_page_blocks(
            source_producer, raw_bytes, revision_id=selector.revision_id,
            source_sha256=selector.source_sha256, page_number=int(receipt.page_id),
        )
        # Native word ordinals belong to TEXTFLAGS_WORDS. The default
        # rawdict profile can regroup blocks and includes image blocks;
        # borrowing those ordinals would point at a different source run.
        line = blocks[receipt.block_no]["lines"][receipt.line_no]
        characters = [c for span in line["spans"] for c in span["chars"]]
        runs = []
        for start in range(len(characters)-len(claim)+1):
            run = characters[start:start+len(claim)]
            if "".join(c["c"] for c in run) != claim:
                continue
            origins = [_point2(c.get("origin")) for c in run]
            if all(o is not None and _bbox_contains(receipt.geometry, (*o, *o)) for o in origins):
                runs.append(run)
        if len(runs) != 1:
            return None
        run = runs[0]
        if any(c.get("synthetic", False) or _rect4(c.get("bbox")) is None for c in run):
            return None
        visual_clip = fitz.Rect(raster_bbox) * rotation_matrix
        scale = dpi/72.
        offset = (math.floor(visual_clip.x0*scale), math.floor(visual_clip.y0*scale))
        centres = []
        for c in run:
            x0,y0,x1,y1 = c["bbox"]
            point = fitz.Point((x0+x1)/2, (y0+y1)/2) * rotation_matrix
            x,y = point.x*scale-offset[0], point.y*scale-offset[1]
            # Inverse dimensions of the already losslessly rotated image.
            w,h = image_size[::-1] if degrees in (-90,90) else image_size
            if degrees == -90: x,y = h-y,x
            elif degrees == 90: x,y = y,w-x
            elif degrees == 180: x,y = w-x,h-y
            centres.append((x,y))
        proof = _glyph_reading_cover_from_centres(claim, centres, readings)
        if proof is None:
            return None
        return {"source_observation_id": selector.observation_id, "dpi": dpi,
                "source_native_character_bboxes": tuple(tuple(c["bbox"]) for c in run),
                "source_glyph_centres_px": tuple(centres), "ocr_readings": proof}
    except (ValueError, IndexError, KeyError, TypeError, RuntimeError):
        return None


def _exact_native_word_origin_run(
    line: object,
    *,
    word_bbox: tuple[float, float, float, float],
    raw_text: str,
) -> bool:
    """Prove a unique source-text run by native characters AND word origins.

    Glyph *ink* may protrude outside a PyMuPDF word bbox for rotated text.
    Native text origin is an independent original-source location. This
    verifier neither crops the glyph nor trusts text OCR: it permits only
    retention of the already source-owned line direction and original bbox.
    Each character must itself have a valid finite glyph bbox and origin,
    and the entire unique source character run must be anchored inside the
    producer-owned native word bbox. A mere substring elsewhere is rejected.
    """
    if (
        not isinstance(line, dict)
        or _rect4(word_bbox) is None
        or type(raw_text) is not str
        or not raw_text
    ):
        return False
    chars = []
    for span in line.get("spans") or ():
        if not isinstance(span, dict):
            return False
        for char in span.get("chars") or ():
            if not isinstance(char, dict):
                return False
            token = char.get("c")
            origin = _point2(char.get("origin"))
            bbox = _rect4(char.get("bbox"))
            if type(token) is not str or len(token) != 1 or origin is None or bbox is None:
                return False
            chars.append((token, origin))
    length = len(raw_text)
    if length == 0 or length > len(chars):
        return False
    matches = 0
    for index in range(len(chars) - length + 1):
        window = chars[index:index + length]
        if "".join(char[0] for char in window) != raw_text:
            continue
        if all(
            word_bbox[0] - 1e-4 <= origin[0] <= word_bbox[2] + 1e-4
            and word_bbox[1] - 1e-4 <= origin[1] <= word_bbox[3] + 1e-4
            for _, origin in window
        ):
            matches += 1
            if matches > 1:
                return False
    return matches == 1



def _unique_native_word_source_ink_crop(
    line: object,
    *,
    word_bbox: tuple[float, float, float, float],
    raw_text: str,
) -> Optional[tuple[float, float, float, float]]:
    """Derive a single source-native glyph-ink crop for a rotated word.

    The original native word box, not OCR or a nearby text block, determines
    which source glyph origins can participate. The exact contiguous native
    character sequence must be UNIQUE, and every glyph bbox must be finite.
    The crop is the union of that original bbox and its native glyph bboxes.
    Refuse any expansion enclosing another source character's origin.
    This returns geometry only; it never makes native text trusted. Final
    independently registered 300/450-DPI OCR still must exactly corroborate.
    """
    if not isinstance(line, dict) or _rect4(word_bbox) is None:
        return None
    if type(raw_text) is not str or not raw_text:
        return None
    chars: list[
        tuple[str, tuple[float, float], tuple[float, float, float, float]]
    ] = []
    for span in line.get("spans") or ():
        if not isinstance(span, dict):
            return None
        for char in span.get("chars") or ():
            if not isinstance(char, dict):
                return None
            token = char.get("c")
            origin = _point2(char.get("origin"))
            glyph_box = _rect4(char.get("bbox"))
            if (type(token) is not str or len(token) != 1
                    or origin is None or glyph_box is None):
                return None
            chars.append((token, origin, glyph_box))
    count = len(raw_text)
    matches = []
    for start in range(len(chars) - count + 1):
        window = chars[start:start + count]
        if "".join(char[0] for char in window) != raw_text:
            continue
        if all(
            word_bbox[0] - 1e-4 <= char[1][0] <= word_bbox[2] + 1e-4
            and word_bbox[1] - 1e-4 <= char[1][1] <= word_bbox[3] + 1e-4
            for char in window
        ):
            matches.append(start)
            if len(matches) > 1:
                return None
    if len(matches) != 1:
        return None
    start = matches[0]
    word_chars = chars[start:start + count]
    crop = (
        min([word_bbox[0], *(char[2][0] for char in word_chars)]),
        min([word_bbox[1], *(char[2][1] for char in word_chars)]),
        max([word_bbox[2], *(char[2][2] for char in word_chars)]),
        max([word_bbox[3], *(char[2][3] for char in word_chars)]),
    )
    if _rect4(crop) is None:
        return None
    # Ink protrusion is not an excuse to take a neighbouring source word.
    for index, (_text, origin, _box) in enumerate(chars):
        if start <= index < start + count:
            continue
        if crop[0] <= origin[0] <= crop[2] and crop[1] <= origin[1] <= crop[3]:
            return None
    return crop


def _source_ink_crop_avoids_other_lines(
    rawdict: object,
    *,
    selected_line: object,
    crop: tuple[float, float, float, float],
) -> bool:
    """Reject a native glyph expansion that also encloses foreign-line ink."""
    if not isinstance(rawdict, dict) or _rect4(crop) is None:
        return False
    for block in rawdict.get("blocks") or ():
        if not isinstance(block, dict):
            return False
        for line in block.get("lines") or ():
            if line is selected_line:
                continue
            if not isinstance(line, dict):
                return False
            for span in line.get("spans") or ():
                if not isinstance(span, dict):
                    return False
                for char in span.get("chars") or ():
                    if not isinstance(char, dict):
                        return False
                    origin = _point2(char.get("origin"))
                    if origin is None:
                        return False
                    if (crop[0] <= origin[0] <= crop[2]
                            and crop[1] <= origin[1] <= crop[3]):
                        return False
    return True


def _producer_owned_ocr_target(
    source_producer: SourceObservationProducer,
    *,
    revision_id: str,
    source_sha256: str,
    page_id: str,
    receipt: object,
    word_bbox: tuple[float, float, float, float],
    raw_text: str,
) -> tuple[tuple[float, float, float, float], int]:
    """Resolve one source-owned raster target for non-horizontal native text.

    The historical word bbox remains the fallback for left-to-right text.
    When its trace IDs are unavailable, only a uniquely anchored native
    glyph-origin run with verified foreign-ink exclusion may extend it.
    For text whose authenticated source line direction renders vertical
    or reversed, PyMuPDF's native word bbox can clip glyph ink even though its
    text identity is correct. In that case this helper uses exact source
    character identity (codepoint + origin) to bind the word to one unique
    texttrace character run, takes that run's glyph bboxes as the raster clip,
    and returns one lossless quarter-turn that normalizes its source direction
    to left-to-right before OCR. Any missing or ambiguous source fact falls
    back to the historical word-bbox / zero-rotation path.
    """

    block_no = getattr(receipt, "block_no", None)
    line_no = getattr(receipt, "line_no", None)
    sequence_number = getattr(receipt, "sequence_number", None)
    trace_sequence_numbers = tuple(
        int(value)
        for value in (getattr(receipt, "trace_sequence_numbers", ()) or ())
    )
    if sequence_number is not None:
        sequence_ids = (int(sequence_number),)
    else:
        sequence_ids = trace_sequence_numbers
    if block_no is None or line_no is None:
        return word_bbox, 0

    source_bytes = source_producer._store.source_bytes_by_revision.get(str(revision_id))
    if (
        source_bytes is None
        or not source_producer._store.source_bytes_match_revision(
            str(revision_id), source_bytes, str(source_sha256)
        )
    ):
        return word_bbox, 0
    try:
        page_number = int(page_id)
    except (TypeError, ValueError):
        return word_bbox, 0
    if page_number < 1:
        return word_bbox, 0

    try:
        facts = source_producer.page_text_facts(source_bytes, page_number)
        if facts is None:
            return word_bbox, 0
        rawdict, traces, rotation_matrix = facts
        try:
            blocks = rawdict.get("blocks", [])
            text_blocks = [b for b in blocks if b.get("type", 0) == 0]
            target_blocks = text_blocks if len(text_blocks) != len(blocks) else blocks
            line = target_blocks[int(block_no)]["lines"][int(line_no)]
            native_direction = _point2(line.get("dir"))
            if native_direction is None:
                return word_bbox, 0

            origin = fitz.Point(0.0, 0.0) * rotation_matrix
            endpoint = fitz.Point(*native_direction) * rotation_matrix
            display_dx = float(endpoint.x - origin.x)
            display_dy = float(endpoint.y - origin.y)
            magnitude = math.hypot(display_dx, display_dy)
            if magnitude <= 0.0 or not math.isfinite(magnitude):
                return word_bbox, 0
            display_dx /= magnitude
            display_dy /= magnitude
            axis_tol = 1e-6
            if abs(display_dy) <= axis_tol and display_dx > 0.0:
                # Native LTR ink can protrude outside the word's PDF bbox,
                # including punctuation or very small schedule tokens.
                # Allow precisely ONE source-owned crop, never an OCR retry:
                # only when texttrace linkage is absent, the entire native
                # character run matches exactly once by original glyph
                # origins, and no neighbouring native line or character
                # contributes pixels to the expanded bbox. This does not
                # authenticate the word; both DPI OCR readings still must
                # exactly match the claimed native text.
                if not sequence_ids:
                    ink_crop = _unique_native_word_source_ink_crop(
                        line, word_bbox=word_bbox, raw_text=raw_text
                    )
                    if (ink_crop is not None and (
                            ink_crop[0] < word_bbox[0] - 1e-4
                            or ink_crop[1] < word_bbox[1] - 1e-4
                            or ink_crop[2] > word_bbox[2] + 1e-4
                            or ink_crop[3] > word_bbox[3] + 1e-4
                        ) and _source_ink_crop_avoids_other_lines(
                            rawdict, selected_line=line, crop=ink_crop
                        )):
                        return ink_crop, 0
                return word_bbox, 0
            if abs(display_dy) <= axis_tol and display_dx < 0.0:
                rotation_degrees = 180
            elif abs(display_dx) <= axis_tol and display_dy < 0.0:
                rotation_degrees = -90
            elif abs(display_dx) <= axis_tol and display_dy > 0.0:
                rotation_degrees = 90
            else:
                return word_bbox, 0

            # Rotation is source-owned line geometry and does not require
            # texttrace character identity. When trace sequence ids are absent,
            # keep the conservative native word bbox but still normalize the
            # exact native line direction before OCR. Trace evidence remains
            # required only for bbox refinement.
            if not sequence_ids:
                # A trace-less source word still has original native glyph ink
                # geometry. Use it only with a unique exact source character
                # run, excluding every other native line from the crop.
                native_crop = _unique_native_word_source_ink_crop(
                    line, word_bbox=word_bbox, raw_text=raw_text
                )
                if (native_crop is not None
                        and _source_ink_crop_avoids_other_lines(
                            rawdict, selected_line=line, crop=native_crop
                        )):
                    return native_crop, rotation_degrees
                return word_bbox, rotation_degrees

            native_chars: list[
                tuple[
                    str,
                    tuple[float, float],
                    tuple[float, float, float, float],
                ]
            ] = []
            for span in line.get("spans") or ():
                for char in span.get("chars") or ():
                    char_bbox = _rect4(char.get("bbox"))
                    char_origin = _point2(char.get("origin"))
                    char_text = str(char.get("c") or "")
                    if (
                        char_bbox is not None
                        and char_origin is not None
                        and char_text
                        and _bbox_contains(word_bbox, char_bbox)
                    ):
                        native_chars.append((char_text, char_origin, char_bbox))
            if "".join(item[0] for item in native_chars) != str(raw_text):
                # A word whose valid glyph INK protrudes beyond its original
                # word bbox can still have source-owned glyph ORIGINS inside
                # that bbox. Keep its original crop and proven orientation
                # ONLY for one exact native character run at those origins.
                # This does not bless the OCR reading, pick trace glyphs or
                # create any trusted text/material evidence by itself.
                if _exact_native_word_origin_run(
                    line, word_bbox=word_bbox, raw_text=raw_text
                ):
                    native_crop = _unique_native_word_source_ink_crop(
                        line, word_bbox=word_bbox, raw_text=raw_text
                    )
                    if (native_crop is not None
                            and _source_ink_crop_avoids_other_lines(
                                rawdict, selected_line=line, crop=native_crop
                            )):
                        return native_crop, rotation_degrees
                    return word_bbox, rotation_degrees
                return word_bbox, 0

            trace_chars: list[
                tuple[
                    str,
                    tuple[float, float],
                    tuple[float, float, float, float],
                ]
            ] = []
            sequence_set = set(sequence_ids)
            for span in traces:
                try:
                    seqno = int(span.get("seqno"))
                except (TypeError, ValueError, AttributeError):
                    continue
                if seqno not in sequence_set:
                    continue
                for char in span.get("chars") or ():
                    try:
                        char_text = chr(int(char[0]))
                        char_origin = _point2(char[2])
                        char_bbox = _rect4(char[3])
                    except (IndexError, TypeError, ValueError, OverflowError):
                        continue
                    if char_origin is not None and char_bbox is not None:
                        trace_chars.append((char_text, char_origin, char_bbox))

            run_len = len(native_chars)
            if run_len <= 0 or len(trace_chars) < run_len:
                # The independent native line-direction receipt is still
                # source-owned even when glyph-trace refinement is unavailable.
                # Keep the original native word crop; OCR still has to prove
                # the exact same reading at both registered DPIs.
                return word_bbox, rotation_degrees
            hits: list[
                tuple[
                    tuple[
                        str,
                        tuple[float, float],
                        tuple[float, float, float, float],
                    ],
                    ...,
                ]
            ] = []
            for start in range(0, len(trace_chars) - run_len + 1):
                window = tuple(trace_chars[start : start + run_len])
                matched = True
                for expected, observed in zip(native_chars, window):
                    if expected[0] != observed[0] or any(
                        abs(left - right) > 1e-4
                        for left, right in zip(expected[1], observed[1])
                    ):
                        matched = False
                        break
                if matched:
                    hits.append(window)
            if len(hits) != 1:
                # A missing/competing trace must never choose a glyph bbox,
                # but it also cannot erase independently proven orientation.
                return word_bbox, rotation_degrees

            boxes = tuple(item[2] for item in hits[0])
            trace_bbox = (
                min(box[0] for box in boxes),
                min(box[1] for box in boxes),
                max(box[2] for box in boxes),
                max(box[3] for box in boxes),
            )
            if _rect4(trace_bbox) is None:
                return word_bbox, 0
            return trace_bbox, rotation_degrees
        finally:
            pass
    except Exception:
        return word_bbox, 0


@dataclass(frozen=True)
class RasterTextCorroborationSelector:
    """Consumer address of one native word. Carries lineage and identity only."""

    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    observation_id: str

    def __post_init__(self) -> None:
        for name in ("document_id", "revision_id", "source_sha256", "snapshot_id", "observation_id"):
            if not str(getattr(self, name) or "").strip():
                raise ValueError(f"{name} must be a non-empty string")

    @property
    def key(self) -> tuple[str, str, str, str, str]:
        return (
            self.document_id,
            self.revision_id,
            self.source_sha256,
            self.snapshot_id,
            self.observation_id,
        )


@dataclass(frozen=True)
class RasterTextView:
    """One independently rendered raster view of the exact word region."""

    dpi: int
    clip_pt: tuple[float, float, float, float]
    image_size_px: tuple[int, int]
    image_png_sha256: str
    line_count: int
    ocr_reading: Optional[str]
    # Diagnostic provenance only. Never compared with a threshold, never used
    # to choose between readings, never part of the record identity.
    ocr_confidence: Optional[float] = None
    # Lossless, source-owned orientation normalization applied exactly once
    # before OCR. Zero preserves the historical exact-render path.
    ocr_rotation_degrees: int = 0


@dataclass(frozen=True)
class RasterTextCorroborationRecord:
    record_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    native_observation_id: str
    text_integrity_receipt_id: str
    native_text_integrity_reason_codes: tuple[str, ...]
    source_bbox: tuple[float, float, float, float]
    page_parent_observation_id: str
    source_partition_id: str
    render_dpis: tuple[int, ...]
    backend_name: str
    backend_version: str
    views: tuple[RasterTextView, ...]
    corroborated_text: str
    schema_version: str = RASTER_TEXT_CORROBORATION_SCHEMA_VERSION


@dataclass(frozen=True)
class RasterTextCorroborationResult:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    corroborated_text: Optional[str] = None
    record: Optional[RasterTextCorroborationRecord] = None
    schema_version: str = RASTER_TEXT_CORROBORATION_SCHEMA_VERSION


def _outcome(
    status: EvidenceResolutionStatus, reason: str, *extra: str
) -> RasterTextCorroborationResult:
    return RasterTextCorroborationResult(
        status=status,
        reason_codes=tuple(dict.fromkeys([reason, *(str(r) for r in extra if str(r))])),
    )


def _abstain(reason: str, *extra: str) -> RasterTextCorroborationResult:
    return _outcome(EvidenceResolutionStatus.ABSTAINED, reason, *extra)


def _conflict(reason: str, *extra: str) -> RasterTextCorroborationResult:
    return _outcome(EvidenceResolutionStatus.CONFLICT, reason, *extra)


def normalize_reading(text: Optional[str]) -> str:
    """Deterministic Unicode normalization and outer whitespace only.

    Punctuation, case, digits and internal characters are preserved exactly.
    """

    return unicodedata.normalize("NFC", str(text or "")).strip()


def _material_description_quote_variant(native: str, reading: str) -> bool:
    """Compare quote typography around an alphabetic material name only.

    The actual raster reading is retained. Quotes cannot disappear or change
    from single to double; letters, case and punctuation stay literal. Code,
    numeric, dimension and compound tokens never enter this comparison.
    This does not authenticate the native Unicode claim or its quote glyphs.
    """
    if not any(char in native for char in "“”‘’"):
        return False
    if re.fullmatch(r'(?:[“”]?[A-Za-z]+[“”]?|[‘’]?[A-Za-z]+[‘’]?)[.,;:]?', native) is None:
        return False
    return native.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})) == reading


def _geometry_valid(line: OCRLine, size_px: tuple[int, int]) -> bool:
    try:
        x0, y0, x1, y1 = (float(v) for v in line.bbox_px)
    except (TypeError, ValueError):
        return False
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return False
    if not (x1 > x0 and y1 > y0):
        return False
    slack = _OCR_GEOMETRY_ROUNDING_PX
    width, height = size_px
    return x0 >= -slack and y0 >= -slack and x1 <= width + slack and y1 <= height + slack


class RasterTextCorroborationAuthority:
    """Read-only lookup of producer-published corroboration outcomes."""

    def __init__(
        self,
        results: Mapping[tuple[str, str, str, str, str], RasterTextCorroborationResult],
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _AUTHORITY_SEAL:
            raise TypeError(
                "RasterTextCorroborationAuthority must be obtained from "
                "RasterTextCorroborationProducer.authority()"
            )
        self._results = MappingProxyType(dict(results))

    def resolve(self, selector: RasterTextCorroborationSelector) -> RasterTextCorroborationResult:
        if type(selector) is not RasterTextCorroborationSelector:
            raise TypeError("selector must be RasterTextCorroborationSelector")
        return self._results.get(selector.key, _abstain(RASTER_TEXT_RECORD_UNAVAILABLE))


class RasterTextCorroborationProducer:
    """Trusted writer of raster-text corroboration records.

    Built only from a producer-owned ``SourceVisibilityProducer``; nothing the
    caller can pass to ``publish`` influences pixels, bbox, claim or reading.
    """

    def __init__(
        self,
        source_visibility_producer: SourceVisibilityProducer,
        backend: RasterOCRBackend,
        *,
        _seal: object = None,
        _allow_clip_only_shadow: bool = False,
        _recognize_native_words_shadow: bool = False,
        _material_quote_comparison_shadow: bool = False,
    ) -> None:
        if _seal is not _PRODUCER_SEAL:
            raise TypeError(
                "RasterTextCorroborationProducer must be obtained from "
                "from_source_visibility_producer()"
            )
        self._source: SourceVisibilityProducer = source_visibility_producer
        self._source_producer: SourceObservationProducer = source_visibility_producer._producer
        self._source_authority: SourceObservationAuthority = self._source_producer.authority()
        self._text_authority: PdfTextIntegrityAuthority = source_visibility_producer.text_integrity_authority()
        self._backend = backend
        self._allow_clip_only_shadow = _allow_clip_only_shadow
        if type(_recognize_native_words_shadow) is not bool:
            raise ValueError("native_word_recognition_shadow_requires_explicit_bool")
        self._recognize_native_words_shadow = _recognize_native_words_shadow
        if type(_material_quote_comparison_shadow) is not bool:
            raise ValueError("material_quote_comparison_shadow_requires_explicit_bool")
        if _material_quote_comparison_shadow and (
            not _recognize_native_words_shadow or _allow_clip_only_shadow
        ):
            raise ValueError("material_quote_comparison_requires_glyph_only_word_mode")
        self._material_quote_comparison_shadow = _material_quote_comparison_shadow
        self._material_quote_proofs = {}
        self._glyph_cover_proofs = {}
        self._results: dict[tuple[str, str, str, str, str], RasterTextCorroborationResult] = {}

    @classmethod
    def from_source_visibility_producer(
        cls, source_visibility_producer: SourceVisibilityProducer,
    ) -> "RasterTextCorroborationProducer":
        """Production entry with deterministic availability-only OCR selection.

        Backend choice is resolved once before any claim is evaluated using the
        shared production preference order. A failed/no-text result is never
        retried on another engine.
        """

        if type(source_visibility_producer) is not SourceVisibilityProducer:
            raise TypeError("source_visibility_producer must be producer-owned")
        backend, _selection_reason = select_production_ocr_backend()
        return cls(source_visibility_producer, backend, _seal=_PRODUCER_SEAL)

    @classmethod
    def for_native_word_recognition_shadow(
        cls, source_visibility_producer: SourceVisibilityProducer,
    ) -> "RasterTextCorroborationProducer":
        """Recognize an owned native word without admitting clip-only receipts.

        This opt-in changes only RapidOCR crop inference configuration. The
        ordinary glyph-integrity and all two-view source gates still apply.
        """
        if type(source_visibility_producer) is not SourceVisibilityProducer:
            raise TypeError("source_visibility_producer must be producer-owned")
        backend, _selection_reason = select_production_ocr_backend()
        return cls(source_visibility_producer, backend, _seal=_PRODUCER_SEAL,
                   _recognize_native_words_shadow=True)

    @classmethod
    def for_physical_plan_view_shadow(
        cls, source_visibility_producer: SourceVisibilityProducer,
    ) -> "RasterTextCorroborationProducer":
        """Isolated view-role proof for a decoded word with unresolved clipping.

        Only a sole unresolved-clip reason is additionally admissible. Both
        original post-clip renders must still exactly reproduce the native
        claim. This never changes native receipts or ordinary consumers.
        """
        if type(source_visibility_producer) is not SourceVisibilityProducer:
            raise TypeError("source_visibility_producer must be producer-owned")
        backend, _selection_reason = select_production_ocr_backend()
        return cls(source_visibility_producer, backend, _seal=_PRODUCER_SEAL,
                   _allow_clip_only_shadow=True)

    @classmethod
    def for_material_description_word_shadow(
        cls, source_visibility_producer: SourceVisibilityProducer,
    ) -> "RasterTextCorroborationProducer":
        """Material-only raster reading; ordinary native/glyph trust is unchanged."""
        if type(source_visibility_producer) is not SourceVisibilityProducer:
            raise TypeError("source_visibility_producer must be producer-owned")
        backend, _selection_reason = select_production_ocr_backend()
        return cls(source_visibility_producer, backend, _seal=_PRODUCER_SEAL,
                   _recognize_native_words_shadow=True,
                   _material_quote_comparison_shadow=True)

    @classmethod
    def from_source_visibility_producer_for_tests(
        cls,
        source_visibility_producer: SourceVisibilityProducer,
        backend: MockOCRBackend,
    ) -> "RasterTextCorroborationProducer":
        """Test-only entry; the exact MockOCRBackend type is the only alternative."""

        if type(source_visibility_producer) is not SourceVisibilityProducer:
            raise TypeError("source_visibility_producer must be producer-owned")
        if type(backend) is not MockOCRBackend:
            raise TypeError("from_source_visibility_producer_for_tests requires exact MockOCRBackend")
        return cls(source_visibility_producer, backend, _seal=_PRODUCER_SEAL)

    @classmethod
    def for_physical_plan_view_shadow_for_tests(
        cls, source_visibility_producer: SourceVisibilityProducer, backend: MockOCRBackend,
    ) -> "RasterTextCorroborationProducer":
        """Exact mock test seam for the isolated view-role clip proof."""
        if type(source_visibility_producer) is not SourceVisibilityProducer:
            raise TypeError("source_visibility_producer must be producer-owned")
        if type(backend) is not MockOCRBackend:
            raise TypeError("exact MockOCRBackend required")
        return cls(source_visibility_producer, backend, _seal=_PRODUCER_SEAL,
                   _allow_clip_only_shadow=True)

    def authority(self) -> RasterTextCorroborationAuthority:
        return RasterTextCorroborationAuthority(self._results, _seal=_AUTHORITY_SEAL)

    def glyph_reading_cover_proofs(self, selector: RasterTextCorroborationSelector):
        """Read-only audit of already corroborated view-shadow glyph ownership."""
        from copy import deepcopy
        result = self.publish(selector)
        if result.status is not EvidenceResolutionStatus.CORROBORATED:
            return ()
        return deepcopy(self._glyph_cover_proofs.get(selector.key, ()))

    def material_quote_comparison_proof(self, selector: RasterTextCorroborationSelector):
        """Source-revalidated audit of the native claim and actual raster text."""
        from copy import deepcopy
        result = self.publish(selector)
        if result.status is not EvidenceResolutionStatus.CORROBORATED:
            return None
        return deepcopy(self._material_quote_proofs.get(selector.key))

    def _store(
        self, selector: RasterTextCorroborationSelector, result: RasterTextCorroborationResult
    ) -> RasterTextCorroborationResult:
        self._results[selector.key] = result
        return result

    # ------------------------------------------------------------------
    def publish(self, selector: RasterTextCorroborationSelector) -> RasterTextCorroborationResult:
        if type(selector) is not RasterTextCorroborationSelector:
            raise TypeError("selector must be RasterTextCorroborationSelector")
        # A producer owns one immutable source revision and one OCR backend.
        # Repeated consumers of the *exact same native observation* must
        # replay its complete source-backed outcome, rather than re-rendering
        # and re-reading both DPI clips. The selector key includes the source
        # SHA, snapshot, revision and observation ID. Cache both positive and
        # fail-closed outcomes, never a result under another source selector.
        # A first evaluation still performs every lineage/text-integrity check
        # and the two independent DPI corroboration readings.
        cached = self._results.get(selector.key)
        if cached is not None:
            # Recheck the producer-owned immutable source envelope on replay.
            # The source store memoizes an already hash-verified byte identity,
            # so ordinary reuse is O(1); replacing/missing bytes invalidates
            # rather than replaying a formerly positive source claim.
            store = self._source_producer._store
            source_bytes = store.source_bytes_by_revision.get(selector.revision_id)
            if (
                not isinstance(source_bytes, bytes)
                or not store.source_bytes_match_revision(
                    selector.revision_id, source_bytes, selector.source_sha256
                )
            ):
                self._results.pop(selector.key, None)
                return _conflict(RASTER_TEXT_SOURCE_LINEAGE_UNRESOLVED)
            return cached
        return self._store(selector, self._evaluate(selector))

    def _evaluate(self, selector: RasterTextCorroborationSelector) -> RasterTextCorroborationResult:
        observation_selector = ObservationSelector(
            document_id=selector.document_id,
            revision_id=selector.revision_id,
            source_sha256=selector.source_sha256,
            snapshot_id=selector.snapshot_id,
            observation_id=selector.observation_id,
        )

        # 1. Exact lineage, resolved by the source authority itself.
        source_result = self._source_authority.resolve(observation_selector)
        observation = source_result.observation
        if source_result.status != EvidenceResolutionStatus.CORROBORATED or observation is None:
            return _outcome(
                source_result.status
                if source_result.status != EvidenceResolutionStatus.CORROBORATED
                else EvidenceResolutionStatus.ABSTAINED,
                RASTER_TEXT_SOURCE_LINEAGE_UNRESOLVED,
                *source_result.reason_codes,
            )
        if (
            observation.observation_kind != "native_pdf_word"
            or observation.origin_kind != "native"
            or observation.viewport_id is not None
        ):
            return _abstain(RASTER_TEXT_OBSERVATION_NOT_NATIVE_WORD)

        # 2. The word must have cleared every text-integrity condition except
        #    the independent glyph mapping and, optionally, unresolved clip
        #    ownership. The latter is eligible only because the proof below is
        #    performed on the renderer's final post-clip pixels. Explicitly
        #    proven clipping and every other integrity failure remain hard vetoes
        #    before OCR.
        text_result = self._text_authority.resolve_text(observation_selector)
        receipt = text_result.receipt
        if receipt is None:
            return _abstain(RASTER_TEXT_RECEIPT_UNAVAILABLE, *text_result.reason_codes)
        if text_result.status == EvidenceResolutionStatus.CONFLICT:
            return _conflict(RASTER_TEXT_INTEGRITY_CONFLICT, *text_result.reason_codes)
        if text_result.status == EvidenceResolutionStatus.CORROBORATED:
            return _abstain(RASTER_TEXT_ALREADY_TRUSTED)

        receipt_reasons = tuple(receipt.reason_codes)
        receipt_reason_set = set(receipt_reasons)
        raster_admissible_reasons = {
            TEXT_GLYPH_MAPPING_UNVERIFIED,
            TEXT_CLIP_STATE_UNRESOLVED,
        }
        if (
            text_result.status != EvidenceResolutionStatus.ABSTAINED
            or receipt.trusted
            or (TEXT_GLYPH_MAPPING_UNVERIFIED not in receipt_reason_set
                and not (self._allow_clip_only_shadow
                         and receipt_reason_set == {TEXT_CLIP_STATE_UNRESOLVED}))
            or not receipt_reason_set.issubset(raster_admissible_reasons)
            or tuple(text_result.reason_codes) != receipt_reasons
        ):
            return _abstain(RASTER_TEXT_INTEGRITY_NOT_GLYPH_ONLY, *receipt_reasons)

        # 3. The producer-owned word bbox is the only raster target.
        try:
            bbox = tuple(float(v) for v in observation.geometry[:4])
        except (TypeError, ValueError):
            return _abstain(RASTER_TEXT_BBOX_INVALID)
        if (
            len(bbox) != 4
            or not all(math.isfinite(v) for v in bbox)
            or not (bbox[2] > bbox[0] and bbox[3] > bbox[1])
            or tuple(observation.geometry) != tuple(receipt.geometry)
        ):
            return _abstain(RASTER_TEXT_BBOX_INVALID)

        if not self._backend.is_available():
            return _abstain(RASTER_TEXT_BACKEND_UNAVAILABLE)

        native_claim = normalize_reading(observation.raw_text)
        if not native_claim:
            return _abstain(RASTER_TEXT_NATIVE_MISMATCH, "native_claim_empty")

        # 4. Resolve the single producer-owned raster target once, before OCR.
        # Ordinary left-to-right words preserve the historical exact word bbox.
        # Non-horizontal words may use a uniquely source-bound texttrace glyph
        # run plus one lossless quarter-turn; there is still exactly one raster
        # pipeline per DPI and never a retry/preprocessing preference.
        raster_bbox, ocr_rotation_degrees = _producer_owned_ocr_target(
            self._source_producer,
            revision_id=selector.revision_id,
            source_sha256=selector.source_sha256,
            page_id=observation.page_id,
            receipt=receipt,
            word_bbox=bbox,
            raw_text=str(observation.raw_text),
        )

        # 5. Two independent renderings of that exact producer-owned region.
        views: list[RasterTextView] = []
        glyph_covers = []
        parent_ids: set[tuple[str, str, str]] = set()
        for dpi in RASTER_TEXT_CORROBORATION_DPIS:
            try:
                png_bytes, page_parent = self._source_producer.render_native_page_png(
                    document_id=selector.document_id,
                    revision_id=selector.revision_id,
                    source_sha256=selector.source_sha256,
                    snapshot_id=selector.snapshot_id,
                    page_id=observation.page_id,
                    dpi=float(dpi),
                    clip_pt=raster_bbox,
                )
            except (ValueError, ProducerIntegrityError) as exc:
                return _abstain(RASTER_TEXT_RENDER_FAILED, str(exc).split(":")[0].strip())
            if (
                page_parent.page_id != observation.page_id
                or page_parent.source_partition_id != observation.source_partition_id
                or page_parent.document_id != observation.document_id
                or page_parent.revision_id != observation.revision_id
                or page_parent.source_sha256 != observation.source_sha256
            ):
                return _conflict(RASTER_TEXT_PAGE_LINEAGE_MISMATCH)
            parent_ids.add(
                (page_parent.observation_id, page_parent.source_partition_id, page_parent.page_id)
            )
            try:
                rendered = Image.open(io.BytesIO(png_bytes)).convert("RGB")
                cropped = _lossless_rotate(rendered, ocr_rotation_degrees)
            except Exception:
                return _abstain(RASTER_TEXT_RENDER_FAILED, "render_png_undecodable")
            try:
                # This explicitly opt-in path already owns one native word
                # crop. RapidOCR's page detector can reject that tight crop;
                # use its existing recognition-only seam without retrying a
                # failed reading or changing the ordinary production path.
                # Legend word recognition is independent of clip admissibility.
                from pb_portable_raster_ocr_authority import RapidOCRBackend
                isolated_word_shadow = (
                    (self._allow_clip_only_shadow or self._recognize_native_words_shadow)
                    and type(self._backend) is RapidOCRBackend
                )
                if isolated_word_shadow:
                    lines = tuple(self._backend.extract_lines(
                        cropped, dpi=int(dpi), detect=False,
                    ))
                else:
                    lines = tuple(self._backend.extract_lines(cropped, dpi=int(dpi)))
            except Exception:
                return _abstain(RASTER_TEXT_BACKEND_ERROR)

            readable = [line for line in lines if normalize_reading(getattr(line, "text", ""))]
            if any(not _geometry_valid(line, (cropped.width, cropped.height)) for line in readable):
                return _abstain(RASTER_TEXT_OCR_GEOMETRY_INVALID)
            exact_matches = [
                l for l in readable
                if normalize_reading(getattr(l, "text", "")) == native_claim
            ]
            if len(exact_matches) == 1 and len(readable) > 1:
                exact_line = exact_matches[0]
                if all(
                    other is exact_line
                    or normalize_reading(getattr(other, "text", "")) in native_claim
                    for other in readable
                ):
                    readable = exact_matches
            reading: Optional[str] = None
            confidence: Optional[float] = None
            if len(readable) == 1:
                reading = normalize_reading(readable[0].text)
                confidence = readable[0].confidence
            elif len(readable) > 1 and self._allow_clip_only_shadow:
                cover = _source_glyph_reading_cover(
                    self._source_producer, selector, receipt, claim=native_claim,
                    raster_bbox=raster_bbox, dpi=int(dpi), image_size=cropped.size,
                    degrees=ocr_rotation_degrees, readings=readable)
                if cover is not None:
                    glyph_covers.append(cover)
                    reading = native_claim
            if ocr_rotation_degrees == 0:
                ocr_image_png_sha256 = hashlib.sha256(png_bytes).hexdigest()
            else:
                ocr_png = io.BytesIO()
                cropped.save(ocr_png, format="PNG")
                ocr_image_png_sha256 = hashlib.sha256(
                    ocr_png.getvalue()
                ).hexdigest()
            views.append(
                RasterTextView(
                    dpi=int(dpi),
                    clip_pt=raster_bbox,
                    image_size_px=(cropped.width, cropped.height),
                    image_png_sha256=ocr_image_png_sha256,
                    line_count=len(readable),
                    ocr_reading=reading,
                    ocr_confidence=confidence,
                    ocr_rotation_degrees=ocr_rotation_degrees,
                )
            )

        if len(parent_ids) != 1:
            return _conflict(RASTER_TEXT_PAGE_LINEAGE_MISMATCH)
        (parent_observation_id, partition_id, _page) = next(iter(parent_ids))

        # 6. Strict per-view acceptance, then strict agreement.
        if any(view.line_count == 0 for view in views):
            return _abstain(RASTER_TEXT_NO_READING)
        if any(view.line_count > 1 and view.ocr_reading is None for view in views):
            return _abstain(RASTER_TEXT_COMPETING_READINGS)
        readings = [view.ocr_reading for view in views]
        if len(set(readings)) != 1:
            return _abstain(RASTER_TEXT_VIEW_DISAGREEMENT)
        quote_variant = readings[0] != native_claim
        if quote_variant and not (
            self._material_quote_comparison_shadow
            and _material_description_quote_variant(native_claim, readings[0])
        ):
            return _abstain(RASTER_TEXT_NATIVE_MISMATCH)
        corroborated_text = readings[0] if quote_variant else native_claim
        if glyph_covers:
            self._glyph_cover_proofs[selector.key] = tuple(glyph_covers)

        backend_version = self._backend.version
        if isolated_word_shadow:
            backend_version += ";native-word-recognition-shadow:detect=False"
        if self._material_quote_comparison_shadow:
            backend_version += ";" + MATERIAL_QUOTE_COMPARISON_POLICY
        payload = {
            "document_id": selector.document_id,
            "revision_id": selector.revision_id,
            "source_sha256": selector.source_sha256,
            "snapshot_id": selector.snapshot_id,
            "page_id": observation.page_id,
            "native_observation_id": observation.observation_id,
            "text_integrity_receipt_id": receipt.receipt_id,
            "native_text_integrity_reason_codes": tuple(receipt.reason_codes),
            "source_bbox": bbox,
            "page_parent_observation_id": parent_observation_id,
            "source_partition_id": partition_id,
            "render_dpis": tuple(RASTER_TEXT_CORROBORATION_DPIS),
            "backend_name": self._backend.name,
            "backend_version": backend_version,
            "views": tuple(
                (v.dpi, v.image_size_px, v.image_png_sha256, v.ocr_reading)
                for v in views
            ),
            "corroborated_text": corroborated_text,
        }
        if self._material_quote_comparison_shadow:
            payload["material_description_comparison"] = {
                "policy_id": MATERIAL_QUOTE_COMPARISON_POLICY,
                "native_claim": native_claim,
            }
        if ocr_rotation_degrees != 0 or raster_bbox != bbox:
            payload["source_owned_ocr_target"] = {
                "clip_pt": raster_bbox,
                "rotation_degrees": ocr_rotation_degrees,
            }

        record = RasterTextCorroborationRecord(
            record_id=stable_contract_id("raster_text_corroboration", payload, digest_chars=32),
            document_id=selector.document_id,
            revision_id=selector.revision_id,
            source_sha256=selector.source_sha256,
            snapshot_id=selector.snapshot_id,
            page_id=observation.page_id,
            native_observation_id=observation.observation_id,
            text_integrity_receipt_id=receipt.receipt_id,
            native_text_integrity_reason_codes=tuple(receipt.reason_codes),
            source_bbox=bbox,  # type: ignore[arg-type]
            page_parent_observation_id=parent_observation_id,
            source_partition_id=partition_id,
            render_dpis=tuple(RASTER_TEXT_CORROBORATION_DPIS),
            backend_name=self._backend.name,
            backend_version=backend_version,
            views=tuple(views),
            corroborated_text=corroborated_text,
        )
        if quote_variant:
            self._material_quote_proofs[selector.key] = {
                "policy_id": MATERIAL_QUOTE_COMPARISON_POLICY,
                "native_claim": native_claim,
                "raster_reading": corroborated_text,
                "record_id": record.record_id,
            }
        return RasterTextCorroborationResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            reason_codes=((RASTER_TEXT_CORROBORATED, MATERIAL_QUOTE_VARIANT)
                          if quote_variant else (RASTER_TEXT_CORROBORATED,)),
            corroborated_text=corroborated_text,
            record=record,
        )


__all__ = [
    "RASTER_TEXT_ALREADY_TRUSTED",
    "RASTER_TEXT_BACKEND_ERROR",
    "RASTER_TEXT_BACKEND_UNAVAILABLE",
    "RASTER_TEXT_BBOX_INVALID",
    "RASTER_TEXT_COMPETING_READINGS",
    "RASTER_TEXT_CORROBORATED",
    "RASTER_TEXT_CORROBORATION_DPIS",
    "RASTER_TEXT_CORROBORATION_SCHEMA_VERSION",
    "RASTER_TEXT_INTEGRITY_CONFLICT",
    "RASTER_TEXT_INTEGRITY_NOT_GLYPH_ONLY",
    "RASTER_TEXT_NATIVE_MISMATCH",
    "RASTER_TEXT_NO_READING",
    "RASTER_TEXT_OBSERVATION_NOT_NATIVE_WORD",
    "RASTER_TEXT_OCR_GEOMETRY_INVALID",
    "RASTER_TEXT_PAGE_LINEAGE_MISMATCH",
    "RASTER_TEXT_RECEIPT_UNAVAILABLE",
    "RASTER_TEXT_RECORD_UNAVAILABLE",
    "RASTER_TEXT_RENDER_FAILED",
    "RASTER_TEXT_SCOPE_UNAVAILABLE",
    "RASTER_TEXT_SOURCE_LINEAGE_UNRESOLVED",
    "RASTER_TEXT_VIEW_DISAGREEMENT",
    "RasterTextCorroborationAuthority",
    "RasterTextCorroborationProducer",
    "RasterTextCorroborationRecord",
    "RasterTextCorroborationResult",
    "RasterTextCorroborationSelector",
    "RasterTextView",
    "normalize_reading",
]
