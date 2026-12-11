"""Producer-owned PDF text decoding and render-eligibility authority.

This module is deliberately upstream of semantic consumers. It answers only:
"is this producer-owned native PDF word safe to expose as trusted visible
text?" It does not decide whether text is a dimension, bind text to an
opening, or unlock any commercial quantity.

Instances of :class:`PdfTextIntegrityAuthority` are minted by the trusted
``SourceVisibilityProducer`` composition root. Ordinary callers provide only
``ObservationSelector`` values.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import math
import re
import unicodedata
from typing import Mapping, Optional, Sequence

import fitz

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_pdf_exact_fill_geometry import (
    EXACT_FILL_GEOMETRY_RESOLVED,
    exact_disjoint_rectangle_fill_coverage,
    index_drawings_by_seqno,
)
from pb_source_observation_authority import (
    PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
    ObservationSelector,
    SourceObservationAuthority,
)


PDF_TEXT_INTEGRITY_SCHEMA_VERSION = "1.2.0"
PDF_TEXT_GEOMETRY_TOLERANCE_PT = 0.5
PDF_TEXT_MAJORITY_OVERLAP_RATIO = 0.5
TRUSTED_PDF_TEXT = "trusted_pdf_text"
TEXT_INTEGRITY_RECEIPT_UNAVAILABLE = "text_integrity_receipt_unavailable"
TEXT_INTEGRITY_RECEIPT_MISMATCH = "text_integrity_receipt_mismatch"
TEXT_TRACE_UNAVAILABLE = "text_trace_unavailable"
TEXT_TRACE_AMBIGUOUS = "text_trace_ambiguous"
TEXT_FONT_BINDING_AMBIGUOUS = "text_font_binding_ambiguous"
TEXT_TYPE3_FONT_UNTRUSTED = "text_type3_font_untrusted"
TEXT_RENDER_MODE_UNTRUSTED = "text_render_mode_untrusted"
TEXT_OPACITY_UNTRUSTED = "text_opacity_untrusted"
TEXT_OPTIONAL_CONTENT_UNRESOLVED = "text_optional_content_unresolved"
TEXT_OPTIONAL_CONTENT_OFF = "text_optional_content_off"
TEXT_LOW_CONTRAST_DEFAULT_PAGE = "text_low_contrast_default_page"
TEXT_OCCLUDED_BY_LATER_PAINT = "text_occluded_by_later_paint"
TEXT_CLIP_STATE_UNRESOLVED = "text_clip_state_unresolved"
TEXT_CLIPPED_BY_CLIP_REGION = "text_clipped_by_clip_region"
TEXT_UNICODE_UNTRUSTED = "text_unicode_untrusted"
TEXT_DECODE_MISMATCH = "text_decode_mismatch"
TEXT_TOUNICODE_MALFORMED = "text_tounicode_malformed"
TEXT_TOUNICODE_OR_KNOWN_ENCODING_REQUIRED = "text_tounicode_or_known_encoding_required"
TEXT_STANDARD_ENCODING_NON_ASCII_UNTRUSTED = "text_standard_encoding_non_ascii_untrusted"
TEXT_GLYPH_UNICODE_MISMATCH = "text_glyph_unicode_mismatch"
TEXT_GLYPH_MAPPING_UNVERIFIED = "text_glyph_mapping_unverified"

# Imported by SourceVisibilityProducer only. This is a structural construction
# seal, consistent with the existing visibility authority pattern; it is not a
# security boundary against equal-privilege Python code.
_PDF_TEXT_AUTHORITY_SEAL = object()

_BASE14_SIMPLE_FONTS = {
    "courier",
    "courier-bold",
    "courier-oblique",
    "courier-boldoblique",
    "helvetica",
    "helvetica-bold",
    "helvetica-oblique",
    "helvetica-boldoblique",
    "times-roman",
    "times-bold",
    "times-italic",
    "times-bolditalic",
}
_KNOWN_SIMPLE_ENCODINGS = {"", "WinAnsiEncoding", "StandardEncoding", "MacRomanEncoding"}
_CMAP_ALLOWED_WORDS = {
    "begincmap",
    "endcmap",
    "def",
    "dict",
    "begin",
    "end",
    "begincodespacerange",
    "endcodespacerange",
    "beginbfchar",
    "endbfchar",
    "beginbfrange",
    "endbfrange",
    "begincidchar",
    "endcidchar",
    "begincidrange",
    "endcidrange",
    "findresource",
    "currentdict",
    "defineresource",
    "pop",
    "usecmap",
    "cmapname",
}


@dataclass(frozen=True)
class NativeTextIntegrityDecision:
    trusted: bool
    raw_text: str
    decode_status: str
    visibility_status: str
    reason_codes: tuple[str, ...]
    font_xref: Optional[int] = None
    font_subtype: str = ""
    font_name: str = ""
    sequence_number: Optional[int] = None
    trace_sequence_numbers: tuple[int, ...] = ()


@dataclass(frozen=True)
class PdfTextIntegrityReceipt:
    receipt_id: str
    parent_observation_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    source_partition_id: str
    raw_text: str
    geometry: tuple[float, ...]
    trusted: bool
    decode_status: str
    visibility_status: str
    reason_codes: tuple[str, ...]
    font_xref: Optional[int] = None
    font_subtype: str = ""
    font_name: str = ""
    sequence_number: Optional[int] = None
    trace_sequence_numbers: tuple[int, ...] = ()
    block_no: Optional[int] = None
    line_no: Optional[int] = None
    word_no: Optional[int] = None
    schema_version: str = PDF_TEXT_INTEGRITY_SCHEMA_VERSION


@dataclass(frozen=True)
class PdfTextIntegrityResult:
    status: EvidenceResolutionStatus
    proposition: Optional[str]
    trusted_text: Optional[str]
    reason_codes: tuple[str, ...]
    receipt: Optional[PdfTextIntegrityReceipt] = None
    physical_opening_existence: str = PHYSICAL_OPENING_EXISTENCE_UNRESOLVED


def _ordered_unique(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(str(value) for value in values if str(value)))


def _rect_tuple(value: Sequence[object]) -> tuple[float, float, float, float]:
    if len(value) < 4:
        raise ValueError("text geometry requires four bbox coordinates")
    out = (float(value[0]), float(value[1]), float(value[2]), float(value[3]))
    if not (math.isfinite(out[0]) and math.isfinite(out[1])
            and math.isfinite(out[2]) and math.isfinite(out[3])):
        raise ValueError("text geometry must be finite")
    return out  # type: ignore[return-value]


# Native word bboxes are slightly taller than text-trace paint bboxes in
# PyMuPDF. Adjacent baselines can therefore overlap by a hairline even though
# they are distinct source text rows. Require meaningful geometric ownership
# before a trace span becomes a competing candidate. This is an inclusion gate,
# never a ranking rule: multiple substantial candidates still fail closed.
PDF_TEXT_TRACE_OWNERSHIP_MIN_OVERLAP = 0.10


def _intersection_ratio(
    subject: Sequence[object], other: Sequence[object]
) -> float:
    try:
        ax0, ay0, ax1, ay1 = _rect_tuple(subject)
        bx0, by0, bx1, by1 = _rect_tuple(other)
    except (TypeError, ValueError):
        return 0.0
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    area = max(1e-9, abs(ax1 - ax0) * abs(ay1 - ay0))
    return inter / area


def _trace_text(span: Mapping[str, object]) -> str:
    chars = span.get("chars") or ()
    text: list[str] = []
    for char in chars:  # type: ignore[assignment]
        try:
            text.append(chr(int(char[0])))  # type: ignore[index]
        except (IndexError, TypeError, ValueError, OverflowError):
            continue
    return "".join(text)


def _unicode_is_untrusted(text: str) -> bool:
    for char in str(text):
        codepoint = ord(char)
        category = unicodedata.category(char)
        if codepoint == 0xFFFD:
            return True
        if category in {"Cs", "Co"}:
            return True
        if category == "Cc" and char not in "\t\r\n":
            return True
    return False


def _normalise_font_name(value: object) -> str:
    name = str(value or "").strip().lstrip("/")
    if "+" in name:
        prefix, rest = name.split("+", 1)
        if len(prefix) == 6 and prefix.isalnum():
            name = rest
    return name.lower()


def _known_standard_simple_font(font: Sequence[object], raw_text: str) -> bool:
    if len(font) < 6:
        return False
    subtype = str(font[2] or "")
    base_font = _normalise_font_name(font[3])
    encoding = str(font[5] or "")
    if subtype != "Type1" or base_font not in _BASE14_SIMPLE_FONTS:
        return False
    if encoding not in _KNOWN_SIMPLE_ENCODINGS:
        return False
    # Without a ToUnicode map, keep the safe exception deliberately narrow:
    # printable ASCII in the standard Base14 encodings only.
    return all(0x20 <= ord(char) <= 0x7E for char in str(raw_text))


def _valid_tounicode_cmap(stream: bytes | bytearray | memoryview | None) -> bool:
    if not stream:
        return False
    try:
        text = bytes(stream).decode("latin1")
    except UnicodeDecodeError:
        return False
    lower = text.lower()
    required = (
        "begincmap",
        "endcmap",
        "/cmaptype",
        "begincodespacerange",
        "endcodespacerange",
    )
    if not all(token in lower for token in required):
        return False
    if not ("beginbfchar" in lower or "beginbfrange" in lower):
        return False

    block_specs = (
        (
            "beginbfchar",
            "endbfchar",
            r"<[0-9A-Fa-f]+>\s*<[0-9A-Fa-f]+>",
        ),
        (
            "beginbfrange",
            "endbfrange",
            r"<[0-9A-Fa-f]+>\s*<[0-9A-Fa-f]+>\s*(?:<[0-9A-Fa-f]+>|\[)",
        ),
    )
    for begin, end, mapping_pattern in block_specs:
        pattern = rf"(\d+)\s+{begin}\b(.*?){end}\b"
        for match in re.finditer(pattern, text, re.IGNORECASE | re.DOTALL):
            expected = int(match.group(1))
            found = len(re.findall(mapping_pattern, match.group(2)))
            if found != expected:
                return False

    # Fail closed on unknown bare CMap operators. Names, hex strings, literal
    # strings and numeric operands are removed before checking operators.
    #
    # The only stack operator admitted beyond the allow-list is ``dup``, and
    # only in the exact structural idiom ``<integer> dict dup begin`` (the
    # standard way a CMap opens its /CIDSystemInfo dictionary: allocate a
    # dictionary, duplicate the reference so it can be both opened and later
    # stored by ``def``). It is consumed here, before operator scrubbing, so a
    # ``dup`` anywhere else -- or any other stack operator such as ``exch`` --
    # still leaves an unknown operator and fails the validator.
    text = re.sub(
        r"(?<![\w/.+-])\d+\s+dict\s+dup\s+begin\b",
        "dict begin",
        text,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(r"%[^\r\n]*", " ", text)
    scrubbed = re.sub(r"\([^)]*\)", " ", scrubbed)
    scrubbed = re.sub(r"<[0-9A-Fa-f\s]*>", " ", scrubbed)
    scrubbed = re.sub(r"/[A-Za-z0-9_.+-]+", " ", scrubbed)
    scrubbed = re.sub(r"\b\d+\b", " ", scrubbed)
    scrubbed = (
        scrubbed.replace("<<", " ")
        .replace(">>", " ")
        .replace("[", " ")
        .replace("]", " ")
    )
    operators = {
        word.lower()
        for word in re.findall(r"[A-Za-z][A-Za-z0-9_-]*", scrubbed)
    }
    return not (operators - _CMAP_ALLOWED_WORDS)


def _page_runtime_cache(page: object) -> dict[str, object]:
    """Return an ephemeral cache owned by one live PyMuPDF page object."""
    name = "_planreader_text_integrity_runtime_cache"
    try:
        cached = getattr(page, name, None)
        if isinstance(cached, dict):
            return cached
        cached = {}
        setattr(page, name, cached)
        return cached
    except Exception:
        # Cache availability is never authority. Fall back to uncached replay.
        return {}


def _font_binding(page: object, span: Mapping[str, object]) -> tuple[Optional[Sequence[object]], tuple[str, ...]]:
    cache = _page_runtime_cache(page)
    target = _normalise_font_name(span.get("font"))
    binding_cache = cache.setdefault("font_binding_by_name", {})
    if isinstance(binding_cache, dict) and target in binding_cache:
        return binding_cache[target]  # type: ignore[return-value]
    try:
        fonts = cache.get("fonts_full")
        if fonts is None:
            fonts = tuple(page.get_fonts(full=True) or ())  # type: ignore[attr-defined]
            cache["fonts_full"] = fonts
    except Exception:
        result = (None, (TEXT_FONT_BINDING_AMBIGUOUS,))
        if isinstance(binding_cache, dict):
            binding_cache[target] = result
        return result
    matches: dict[int, Sequence[object]] = {}
    for font in fonts:
        try:
            xref = int(font[0])
            aliases = {_normalise_font_name(font[3]), _normalise_font_name(font[4])}
        except (IndexError, TypeError, ValueError):
            continue
        if target and target in aliases:
            matches[xref] = font
    if len(matches) != 1:
        result = (None, (TEXT_FONT_BINDING_AMBIGUOUS,))
    else:
        result = (next(iter(matches.values())), ())
    if isinstance(binding_cache, dict):
        binding_cache[target] = result
    return result


def _font_for_glyph_validation(page: object, font: Sequence[object]):
    """Return a no-fallback font view suitable for glyph-id verification.

    ``get_texttrace()`` exposes both decoded Unicode and the actual glyph id.
    A structurally valid ToUnicode CMap is therefore insufficient by itself:
    the decoded code point must also resolve to the glyph that was rendered.
    If the font cannot be reconstructed independently, callers must fail closed.
    """

    try:
        xref = int(font[0])
    except (IndexError, TypeError, ValueError):
        return None

    cache = _page_runtime_cache(page)
    font_view_cache = cache.setdefault("font_view_by_xref", {})
    if isinstance(font_view_cache, dict) and xref in font_view_cache:
        return font_view_cache[xref]

    result = None
    try:
        extracted = page.parent.extract_font(xref)  # type: ignore[attr-defined]
        font_buffer = extracted[3] if len(extracted) >= 4 else b""
    except Exception:
        font_buffer = b""
    if font_buffer:
        try:
            result = fitz.Font(fontbuffer=font_buffer)
        except Exception:
            result = None
    else:
        try:
            base_font = str(font[3] or "")
        except (IndexError, TypeError):
            base_font = ""
        if _normalise_font_name(base_font) in _BASE14_SIMPLE_FONTS:
            try:
                result = fitz.Font(fontname=base_font)
            except Exception:
                result = None
    if isinstance(font_view_cache, dict):
        font_view_cache[xref] = result
    return result


def _source_embedded_symbol_byte_glyph_reasons(
    page: object,
    span: Mapping[str, object],
    font: Sequence[object],
) -> tuple[str, ...]:
    """Fail-closed original source-byte→Unicode→embedded-symbol-GID proof.

    Validated ToUnicode cannot independently prove source glyph identity.
    For a genuine embedded TrueType symbol font, use the original PDF font
    object, its exact one-byte ToUnicode source and both original Macintosh
    and Windows symbol subtables. Both must agree on one positive glyph ID
    per independently recovered character byte and match the renderer trace.
    Never treat a Unicode-only match or replacement font as glyph authority.
    This source pathway is opt-in and does not change clip/paint checks.
    """
    if len(font) < 3 or str(font[2] or "") != "TrueType":
        return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
    try:
        xref = int(font[0])
        document = page.parent
        if xref <= 0 or document is None:
            return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
    except (TypeError, ValueError, IndexError, AttributeError):
        return (TEXT_GLYPH_MAPPING_UNVERIFIED,)

    source_cache = _page_runtime_cache(page).setdefault(
        "original_source_symbol_font_tables_by_xref", {},
    )
    if not isinstance(source_cache, dict):
        return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
    if xref not in source_cache:
        try:
            # Helpers are independent original-source readers, not a font
            # replacement/normalization. The fontTools dependency is optional:
            # an unavailable or malformed program must always abstain.
            from pb_pdf_source_symbol_font_authority import (
                _source_truetype_symbol_subtables,
                _unique_source_tounicode,
            )
            tounicode, to_status = _unique_source_tounicode(document, xref)
            embedded = document.extract_font(xref)
            program = embedded[3] if len(embedded) >= 4 else b""
            symbols, symbol_status = _source_truetype_symbol_subtables(program)
            if (to_status == "parsed_one_byte_bfrange_candidates"
                    and symbol_status == "unique_symbol_gid_candidates"
                    and tounicode and symbols):
                unique_byte_by_cp: dict[int, Optional[int]] = {}
                for code, reported in tounicode.items():
                    if reported in unique_byte_by_cp:
                        unique_byte_by_cp[reported] = None
                    else:
                        unique_byte_by_cp[reported] = code
                source_cache[xref] = (unique_byte_by_cp, symbols)
            else:
                source_cache[xref] = None
        except Exception:
            source_cache[xref] = None

    tables = source_cache[xref]
    if tables is None:
        return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
    unique_byte_by_cp, glyph_by_byte = tables
    chars = span.get("chars") or ()
    if not chars:
        return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
    for char in chars:
        try:
            cp, gid = int(char[0]), int(char[1])
        except (TypeError, ValueError, IndexError, OverflowError):
            return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
        # Continuation/ligature mappings cannot be independently tied to
        # a single unambiguous source byte by this limited source reader.
        if gid <= 0:
            return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
        matched_byte = unique_byte_by_cp.get(cp)
        if matched_byte is None:
            return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
        expected = glyph_by_byte.get(matched_byte)
        if expected is None or expected <= 0:
            return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
        if expected != gid:
            return (TEXT_GLYPH_UNICODE_MISMATCH,)
    return ()


def _glyph_unicode_consistency_reasons(
    page: object,
    span: Mapping[str, object],
    font: Sequence[object],
    *,
    source_symbol_font_chain_shadow: bool = False,
) -> tuple[str, ...]:
    """Verify trace Unicode against the glyph ids actually rendered.

    PyMuPDF text traces expose each character as ``(unicode, glyph_id, ...)``.
    The glyph id is font dependent and remains independent of a malicious or
    incorrect ToUnicode remapping.  Compare it with the no-fallback glyph for
    the decoded Unicode.  Unknown mappings abstain rather than guessing.
    """

    if source_symbol_font_chain_shadow:
        # The source chain EXTENDS the default proof; it never replaces it. A
        # font whose own embedded Unicode cmap already verifies every rendered
        # glyph stays verified, and a contradiction from that cmap stays a
        # contradiction. Only a glyph the default proof cannot decide at all
        # (no embedded Unicode cmap, as in subset CAD fonts) is handed to the
        # independent source-byte -> ToUnicode -> symbol-GID chain.
        default_reasons = _glyph_unicode_consistency_reasons(page, span, font)
        if not default_reasons or TEXT_GLYPH_UNICODE_MISMATCH in default_reasons:
            return default_reasons
        return _source_embedded_symbol_byte_glyph_reasons(page, span, font)
    font_view = _font_for_glyph_validation(page, font)
    if font_view is None:
        return (TEXT_GLYPH_MAPPING_UNVERIFIED,)

    chars = span.get("chars") or ()
    checked = 0
    for char in chars:  # type: ignore[assignment]
        try:
            unicode_codepoint = int(char[0])  # type: ignore[index]
            actual_glyph_id = int(char[1])  # type: ignore[index]
        except (IndexError, TypeError, ValueError):
            return (TEXT_GLYPH_MAPPING_UNVERIFIED,)

        # PyMuPDF uses -1 for continuation components of some ligatures.  The
        # leading component still carries the real glyph and is checked.
        if actual_glyph_id < 0:
            continue
        try:
            expected_glyph_id = int(
                font_view.has_glyph(unicode_codepoint, fallback=0)
            )
        except Exception:
            return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
        if expected_glyph_id <= 0:
            return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
        checked += 1
        if actual_glyph_id != expected_glyph_id:
            return (TEXT_GLYPH_UNICODE_MISMATCH,)

    if checked == 0:
        return (TEXT_GLYPH_MAPPING_UNVERIFIED,)
    return ()


def _decode_status(
    page: object,
    span: Mapping[str, object],
    raw_text: str,
    *,
    source_symbol_font_chain_shadow: bool = False,
) -> tuple[str, tuple[str, ...], Optional[int], str, str]:
    font, reasons = _font_binding(page, span)
    if font is None:
        return "unresolved", reasons, None, "", ""
    xref = int(font[0])
    subtype = str(font[2] or "")
    base_font = str(font[3] or "")
    if subtype == "Type3":
        return (
            "blocked_type3",
            (TEXT_TYPE3_FONT_UNTRUSTED,),
            xref,
            subtype,
            base_font,
        )
    cache = _page_runtime_cache(page)
    tounicode_cache = cache.setdefault("tounicode_status_by_xref", {})
    cached_tounicode = (
        tounicode_cache.get(xref)
        if isinstance(tounicode_cache, dict)
        else None
    )
    if cached_tounicode is None:
        try:
            kind, value = page.parent.xref_get_key(xref, "ToUnicode")  # type: ignore[attr-defined]
        except Exception:
            kind, value = "null", "null"
        cmap_valid = None
        if kind == "xref":
            try:
                cmap_xref = int(str(value).split()[0])
                cmap = page.parent.xref_stream(cmap_xref)  # type: ignore[attr-defined]
            except Exception:
                cmap = None
            cmap_valid = _valid_tounicode_cmap(cmap)
        cached_tounicode = (kind, value, cmap_valid)
        if isinstance(tounicode_cache, dict):
            tounicode_cache[xref] = cached_tounicode
    kind, value, cmap_valid = cached_tounicode
    if kind == "xref":
        if not cmap_valid:
            return (
                "malformed_tounicode",
                (TEXT_TOUNICODE_MALFORMED,),
                xref,
                subtype,
                base_font,
            )
        glyph_reasons = _glyph_unicode_consistency_reasons(
            page, span, font,
            source_symbol_font_chain_shadow=source_symbol_font_chain_shadow,
        )
        if glyph_reasons:
            decode_status = (
                "tounicode_glyph_mismatch"
                if TEXT_GLYPH_UNICODE_MISMATCH in glyph_reasons
                else "tounicode_glyph_unverified"
            )
            return decode_status, glyph_reasons, xref, subtype, base_font
        return "validated_tounicode", (), xref, subtype, base_font
    if _known_standard_simple_font(font, raw_text):
        return "known_standard_encoding", (), xref, subtype, base_font
    # A simple TrueType font with an explicit WinAnsi encoding can prove
    # printable ASCII without a /ToUnicode map only when the embedded font
    # independently maps every decoded Unicode codepoint to the exact glyph id
    # that the PDF renderer used. This is deliberately narrower than trusting
    # TrueType or WinAnsi generically: non-ASCII, missing/unreconstructable
    # embedded fonts, and any glyph mismatch remain fail-closed.
    if (
        len(font) >= 6
        and subtype == "TrueType"
        and str(font[5] or "") == "WinAnsiEncoding"
        and str(raw_text)
        and all(0x20 <= ord(char) <= 0x7E for char in str(raw_text))
    ):
        glyph_reasons = _glyph_unicode_consistency_reasons(page, span, font)
        if glyph_reasons:
            decode_status = (
                "truetype_winansi_glyph_mismatch"
                if TEXT_GLYPH_UNICODE_MISMATCH in glyph_reasons
                else "truetype_winansi_glyph_unverified"
            )
            return decode_status, glyph_reasons, xref, subtype, base_font
        return (
            "validated_truetype_winansi_glyph_mapping",
            (),
            xref,
            subtype,
            base_font,
        )
    if len(font) >= 6 and str(font[2] or "") == "Type1" and _normalise_font_name(font[3]) in _BASE14_SIMPLE_FONTS:
        return (
            "standard_encoding_non_ascii_untrusted",
            (TEXT_STANDARD_ENCODING_NON_ASCII_UNTRUSTED,),
            xref,
            subtype,
            base_font,
        )
    return (
        "unresolved_encoding",
        (TEXT_TOUNICODE_OR_KNOWN_ENCODING_REQUIRED,),
        xref,
        subtype,
        base_font,
    )


_PAGE_CACHE_ATTR = "_pb_text_integrity_page_cache"


def _page_cache(page: object) -> dict:
    """Per-page memo of read-only PDF state (never shared across pages)."""
    cache = getattr(page, _PAGE_CACHE_ATTR, None)
    if cache is None:
        cache = {}
        try:
            setattr(page, _PAGE_CACHE_ATTR, cache)
        except Exception:
            return {}
    return cache


def _page_content_key(page: object) -> tuple[str, tuple]:
    """Digest of the page's decoded content stream, and the form objects it can draw."""
    return hashlib.sha256(bytes(page.read_contents() or b"")).hexdigest(), tuple(page.get_xobjects() or ())


@contextmanager
def held_page_content(page: object):
    """Read the page's content once for all the words classified inside the block.

    Decoding the whole content stream again for every word is most of the cost of reading a large sheet. The content
    is read before the first word that needs it and again at the end; if it changed in between, nothing classified
    inside the block is returned."""
    cache = _page_cache(page)
    if "held_content_key" in cache:
        yield
        return
    cache["held_content_key"] = None
    try:
        yield
        held = cache["held_content_key"]
        if held is not None and _page_content_key(page) != held:
            raise RuntimeError("page content changed while its text was being classified")
    finally:
        del cache["held_content_key"]


def _texttrace_spans(page: object) -> Optional[list]:
    cache = _page_cache(page)
    if "texttrace" not in cache:
        try:
            cache["texttrace"] = list(page.get_texttrace() or [])  # type: ignore[attr-defined]
        except Exception:
            cache["texttrace"] = None
    return cache["texttrace"]



_TEXTTRACE_SPATIAL_BIN_PT = 32.0


def _texttrace_spans_near_bbox(
    page: object,
    bbox: Sequence[object],
) -> Optional[tuple[Mapping[str, object], ...]]:
    """Return a lossless spatial superset of trace spans touching the bbox.

    The exact overlap/text tests remain in _matching_trace_spans. This cache
    only avoids rescanning every text-trace span for every native word.
    """
    spans = _texttrace_spans(page)
    if spans is None:
        return None
    try:
        x0, y0, x1, y1 = _rect_tuple(bbox)
    except (TypeError, ValueError):
        return tuple(span for span in spans if isinstance(span, Mapping))

    cache = _page_cache(page)
    key = "texttrace_spatial_index_v1"
    indexed = cache.get(key)
    if indexed is None:
        grid: dict[tuple[int, int], list[tuple[int, Mapping[str, object]]]] = {}
        unindexed: list[tuple[int, Mapping[str, object]]] = []
        for position, span in enumerate(spans):
            if not isinstance(span, Mapping):
                continue
            try:
                sx0, sy0, sx1, sy1 = _rect_tuple(span.get("bbox") or ())
            except (TypeError, ValueError):
                unindexed.append((position, span))
                continue
            ix0 = int(math.floor(sx0 / _TEXTTRACE_SPATIAL_BIN_PT))
            ix1 = int(math.floor(sx1 / _TEXTTRACE_SPATIAL_BIN_PT))
            iy0 = int(math.floor(sy0 / _TEXTTRACE_SPATIAL_BIN_PT))
            iy1 = int(math.floor(sy1 / _TEXTTRACE_SPATIAL_BIN_PT))
            for ix in range(ix0, ix1 + 1):
                for iy in range(iy0, iy1 + 1):
                    grid.setdefault((ix, iy), []).append((position, span))
        indexed = (grid, tuple(unindexed))
        cache[key] = indexed

    grid, unindexed = indexed
    qx0 = int(math.floor(x0 / _TEXTTRACE_SPATIAL_BIN_PT))
    qx1 = int(math.floor(x1 / _TEXTTRACE_SPATIAL_BIN_PT))
    qy0 = int(math.floor(y0 / _TEXTTRACE_SPATIAL_BIN_PT))
    qy1 = int(math.floor(y1 / _TEXTTRACE_SPATIAL_BIN_PT))
    found: dict[int, Mapping[str, object]] = {
        position: span for position, span in unindexed
    }
    for ix in range(qx0, qx1 + 1):
        for iy in range(qy0, qy1 + 1):
            for position, span in grid.get((ix, iy), ()):
                found[position] = span
    return tuple(found[position] for position in sorted(found))

def _span_seqno(span: Mapping[str, object]) -> Optional[int]:
    try:
        return int(span.get("seqno"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _trace_chars(span: Mapping[str, object]) -> list[tuple[str, tuple[float, float, float, float]]]:
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    for char in span.get("chars") or ():  # type: ignore[assignment]
        try:
            glyph_text = chr(int(char[0]))  # type: ignore[index]
            char_bbox = _rect_tuple(char[3])  # type: ignore[index]
        except (IndexError, TypeError, ValueError, OverflowError):
            return []
        out.append((glyph_text, char_bbox))
    return out


def _owned_span_chain(
    spans: Sequence[Mapping[str, object]],
    raw_text: str,
    bbox: Sequence[object],
) -> tuple[Optional[tuple[Mapping[str, object], ...]], tuple[str, ...]]:
    """Prove that a native word is one contiguous character run across spans.

    Used only when no single trace span contains the word (the producer split
    it across text-showing operations, or a word begins/ends mid-span).
    Ownership is a structural proof, not a geometric preference:

    * the word's characters are a contiguous run of trace characters drawn by
      spans with consecutive sequence numbers, so nothing else was painted
      between them;
    * the run's text is exactly the word, and every matched character's own
      box lies inside the word's box (the string match is tied to geometry);
    * exactly one such run exists in the whole trace, and no other trace
      character substantially overlaps the word box (otherwise the word could
      be a blend of separate paints).

    Anything else abstains; the nearest or best-overlapping span is never
    chosen. Every span contributing a character is returned so that each one
    is verified independently.
    """

    involved = [
        span
        for span in spans
        if isinstance(span, Mapping)
        and _span_seqno(span) is not None
        and _intersection_ratio(bbox, span.get("bbox") or ()) > 0.0
    ]
    involved.sort(key=lambda span: _span_seqno(span))  # type: ignore[arg-type]

    runs: list[list[Mapping[str, object]]] = []
    for span in involved:
        if runs and _span_seqno(span) == _span_seqno(runs[-1][-1]) + 1:  # type: ignore[operator]
            runs[-1].append(span)
        else:
            runs.append([span])

    hits: list[tuple[Mapping[str, object], ...]] = []
    matched_char_ids: set[tuple[int, int]] = set()
    for run in runs:
        flat: list[tuple[str, tuple[float, float, float, float], int, int]] = []
        for span_index, span in enumerate(run):
            chars = _trace_chars(span)
            for char_index, (glyph_text, char_bbox) in enumerate(chars):
                flat.append((glyph_text, char_bbox, span_index, char_index))
        text = "".join(item[0] for item in flat)
        width = len(raw_text)
        position = text.find(raw_text)
        while position != -1 and width:
            window = flat[position : position + width]
            if all(_intersection_ratio(item[1], bbox) >= 0.99 for item in window):
                ordered_indices = sorted({item[2] for item in window})
                hits.append(tuple(run[index] for index in ordered_indices))
                for item in window:
                    matched_char_ids.add((id(run[item[2]]), item[3]))
            position = text.find(raw_text, position + 1)
    if not hits:
        return None, (TEXT_TRACE_UNAVAILABLE,)
    if len(hits) > 1:
        return None, (TEXT_TRACE_AMBIGUOUS,)

    for span in spans:
        if not isinstance(span, Mapping):
            continue
        for char_index, (_glyph, char_bbox) in enumerate(_trace_chars(span)):
            if (id(span), char_index) in matched_char_ids:
                continue
            if _intersection_ratio(char_bbox, bbox) >= PDF_TEXT_MAJORITY_OVERLAP_RATIO:
                return None, (TEXT_TRACE_AMBIGUOUS,)
    return hits[0], ()


def _trace_char_identity_signature(
    span: Mapping[str, object],
) -> Optional[tuple[tuple[object, ...], ...]]:
    """Return complete source-owned character identity for exact overprint proof."""

    out: list[tuple[object, ...]] = []
    for char in span.get("chars") or ():  # type: ignore[assignment]
        try:
            codepoint = int(char[0])  # type: ignore[index]
            glyph_id = int(char[1])  # type: ignore[index]
            origin = char[2]  # type: ignore[index]
            if hasattr(origin, "x") and hasattr(origin, "y"):
                origin_xy = (float(origin.x), float(origin.y))
            else:
                origin_xy = (float(origin[0]), float(origin[1]))
            char_bbox = _rect_tuple(char[3])  # type: ignore[index]
        except (IndexError, TypeError, ValueError, AttributeError):
            return None
        if not all(math.isfinite(v) for v in (*origin_xy, *char_bbox)):
            return None
        out.append((codepoint, glyph_id, origin_xy, char_bbox))
    return tuple(out) if out else None


def _owned_word_run_in_span(
    span: Mapping[str, object],
    raw_text: str,
    word_bbox: Sequence[object],
) -> Optional[tuple[int, int]]:
    """Return the unique character run geometrically owned by one native word."""

    chars = span.get("chars") or ()
    trace_text = _trace_text(span)
    if not raw_text or not chars or raw_text not in trace_text:
        return None
    if len(chars) != len(trace_text):
        return None

    hits: list[tuple[int, int]] = []
    start = trace_text.find(raw_text)
    while start >= 0:
        end = start + len(raw_text)
        window = chars[start:end]
        if len(window) == len(raw_text):
            contained = True
            for char in window:
                try:
                    char_bbox = char[3]  # type: ignore[index]
                except (IndexError, TypeError):
                    contained = False
                    break
                if _intersection_ratio(char_bbox, word_bbox) < 0.99:
                    contained = False
                    break
            if contained:
                hits.append((start, end))
        start = trace_text.find(raw_text, start + 1)

    return hits[0] if len(hits) == 1 else None


def _exact_fill_stroke_overprint_pair(
    page: object,
    word: Mapping[str, object],
    candidates: Sequence[Mapping[str, object]],
) -> Optional[tuple[Mapping[str, object], Mapping[str, object]]]:
    """Prove two ambiguous traces are one exact complementary overprint.

    This removes only trace ownership ambiguity. Decode, Unicode, clipping,
    optional-content, render eligibility, occlusion and every other visibility
    check are still applied independently to both returned spans by
    classify_native_word_integrity().
    """

    if len(candidates) != 2:
        return None
    raw_text = str(word.get("text") or "")
    word_bbox = word.get("bbox") or ()

    first, second = candidates
    seq_first = _span_seqno(first)
    seq_second = _span_seqno(second)
    if seq_first is None or seq_second is None or seq_first == seq_second:
        return None

    ordered = sorted(
        ((seq_first, first), (seq_second, second)),
        key=lambda item: item[0],
    )
    if ordered[1][0] != ordered[0][0] + 1:
        return None
    spans = (ordered[0][1], ordered[1][1])

    try:
        left_bbox = _rect_tuple(spans[0].get("bbox") or ())
        right_bbox = _rect_tuple(spans[1].get("bbox") or ())
    except (TypeError, ValueError):
        return None
    if any(abs(a - b) > 1e-6 for a, b in zip(left_bbox, right_bbox)):
        return None

    trace_texts = (_trace_text(spans[0]), _trace_text(spans[1]))
    if not trace_texts[0] or trace_texts[0] != trace_texts[1]:
        return None

    runs = (
        _owned_word_run_in_span(spans[0], raw_text, word_bbox),
        _owned_word_run_in_span(spans[1], raw_text, word_bbox),
    )
    if runs[0] is None or runs[0] != runs[1]:
        return None

    signatures = (
        _trace_char_identity_signature(spans[0]),
        _trace_char_identity_signature(spans[1]),
    )
    if signatures[0] is None or signatures[0] != signatures[1]:
        return None

    font_names = tuple(str(span.get("font") or "") for span in spans)
    if not font_names[0] or font_names[0] != font_names[1]:
        return None
    if str(spans[0].get("layer") or "") != str(spans[1].get("layer") or ""):
        return None
    try:
        opacity_left = float(spans[0].get("opacity", 1.0))
        opacity_right = float(spans[1].get("opacity", 1.0))
    except (TypeError, ValueError):
        return None
    if (
        not math.isfinite(opacity_left)
        or not math.isfinite(opacity_right)
        or abs(opacity_left - opacity_right) > 1e-9
    ):
        return None

    try:
        render_modes = tuple(int(span.get("type")) for span in spans)
    except (TypeError, ValueError):
        return None
    if set(render_modes) != {0, 1}:
        return None

    try:
        bboxlog = _cached_bboxlog(page)
    except Exception:
        return None
    sequence_numbers = (ordered[0][0], ordered[1][0])
    if any(seqno < 0 or seqno >= len(bboxlog) for seqno in sequence_numbers):
        return None
    try:
        bboxlog_kinds = tuple(str(bboxlog[seqno][0]) for seqno in sequence_numbers)
    except (IndexError, TypeError):
        return None
    if set(bboxlog_kinds) != {"fill-text", "stroke-text"}:
        return None

    for render_mode, kind in zip(render_modes, bboxlog_kinds):
        expected = "fill-text" if render_mode == 0 else "stroke-text"
        if kind != expected:
            return None

    return spans




def _exact_interleaved_fragmented_overprint_word(
    page: object,
    word: Mapping[str, object],
    spans: Sequence[Mapping[str, object]],
) -> Optional[tuple[Mapping[str, object], ...]]:
    """Reconstruct one native word from complete source fill/stroke fragments.

    This is only trace-identity proof. All individual text paint, decoding,
    glyph, clipping, layer and occlusion checks still run in the ordinary
    classifier. Only exact paired paints separated by independently verified
    opaque white source rectangles are allowed; no skipped unknown path or
    arbitrary substring selection can construct a word.
    """
    raw_text = word.get("text")
    if type(raw_text) is not str or len(raw_text) < 2:
        return None
    try:
        word_bbox = _rect_tuple(word["bbox"])
    except (KeyError, TypeError, ValueError):
        return None
    owned: list[Mapping[str, object]] = []
    for span in spans:
        if not isinstance(span, Mapping):
            continue
        if _intersection_ratio(word_bbox, span.get("bbox") or ()) < 0.05:
            continue
        seq = _span_seqno(span)
        chars = _trace_chars(span)
        if (seq is None or not chars
                or any(
                    _intersection_ratio(char_box, word_bbox) < 0.99
                    for _char, char_box in chars
                )):
            # A substantial competing native source text run must not be
            # ignored simply because a cleaner subset can spell the word.
            return None
        owned.append(span)
    if len(owned) < 4 or len(owned) > 16 or len(owned) % 2:
        return None
    ordered = sorted(owned, key=lambda item: _span_seqno(item))
    seqnos = [_span_seqno(span) for span in ordered]
    if any(seq is None for seq in seqnos) or len(set(seqnos)) != len(seqnos):
        return None
    try:
        bboxlog = _cached_bboxlog(page)
    except Exception:
        return None
    if any(seq < 0 or seq >= len(bboxlog) for seq in seqnos):
        return None

    pieces: list[str] = []
    anchors: list[tuple[int, int]] = []
    shared_font = ""
    shared_layer = ""
    shared_opacity: Optional[float] = None
    for index in range(0, len(ordered), 2):
        first, second = ordered[index:index + 2]
        left_seq, right_seq = seqnos[index:index + 2]
        if right_seq != left_seq + 1:
            return None
        first_text, second_text = _trace_text(first), _trace_text(second)
        if not first_text or first_text != second_text:
            return None
        if (
            _trace_char_identity_signature(first) is None
            or _trace_char_identity_signature(first)
            != _trace_char_identity_signature(second)
        ):
            return None
        try:
            bboxes = tuple(_rect_tuple(item.get("bbox") or ()) for item in (first, second))
            modes = tuple(int(item["type"]) for item in (first, second))
            kinds = tuple(str(bboxlog[seq][0]) for seq in (left_seq, right_seq))
            opacity = tuple(float(item.get("opacity", 1.0)) for item in (first, second))
        except (TypeError, ValueError, KeyError, IndexError):
            return None
        if (
            any(abs(a - b) > 1e-6 for a, b in zip(*bboxes))
            or modes != (0, 1)
            or kinds != ("fill-text", "stroke-text")
            or any(not math.isfinite(x) or x < 0.95 for x in opacity)
            or opacity[0] != opacity[1]
        ):
            return None
        font = str(first.get("font") or "")
        layer = str(first.get("layer") or "")
        if (
            not font or font != str(second.get("font") or "")
            or layer != str(second.get("layer") or "")
            or (shared_font and font != shared_font)
            or (shared_opacity is not None and opacity[0] != shared_opacity)
            or (index and layer != shared_layer)
        ):
            return None
        shared_font, shared_layer, shared_opacity = font, layer, opacity[0]
        pieces.append(first_text)
        anchors.append((left_seq, right_seq))
    if "".join(pieces) != raw_text:
        return None

    # The one gap between independent text-fragment pairs must be a real
    # opaque WHITE source rectangle, not a hidden text, layer, annotation,
    # unknown path or a source trace chosen by proximity.
    try:
        path_by_seq: dict[int, list[Mapping[str, object]]] = {}
        for drawing in page.get_drawings():  # type: ignore[attr-defined]
            seq = drawing.get("seqno")
            if type(seq) is int:
                path_by_seq.setdefault(seq, []).append(drawing)
    except (AttributeError, ValueError, TypeError):
        return None
    for previous, following in zip(anchors, anchors[1:]):
        gap_seq = previous[1] + 1
        if following[0] != gap_seq + 1 or gap_seq >= len(bboxlog):
            return None
        if str(bboxlog[gap_seq][0]) != "fill-path":
            return None
        draws = path_by_seq.get(gap_seq, ())
        if len(draws) != 1:
            return None
        draw = draws[0]
        try:
            fill = tuple(float(value) for value in draw.get("fill") or ())
            opacity = float(draw.get("fill_opacity"))
            items = draw.get("items") or ()
            op_rect = _rect_tuple(draw["rect"])
            log_rect = _rect_tuple(bboxlog[gap_seq][1])
        except (TypeError, ValueError, KeyError, OverflowError):
            return None
        if (
            draw.get("type") != "f"
            or len(fill) != 3 or any(v < 0.999 or v > 1.0 for v in fill)
            or not math.isfinite(opacity) or opacity < 0.999
            or len(items) != 1 or items[0][0] != "re"
            or any(abs(a - b) > 1e-6 for a, b in zip(op_rect, log_rect))
            or op_rect[2] <= op_rect[0] or op_rect[3] <= op_rect[1]
        ):
            return None
    return tuple(ordered)


def _matching_trace_spans(
    page: object,
    word: Mapping[str, object],
) -> tuple[tuple[Mapping[str, object], ...], str, tuple[str, ...]]:
    raw_text = str(word.get("text") or "")
    bbox = word.get("bbox") or ()
    spans = _texttrace_spans_near_bbox(page, bbox)
    if spans is None:
        return (), "", (TEXT_TRACE_UNAVAILABLE,)
    candidates: list[tuple[Mapping[str, object], str]] = []
    for span in spans:
        if not isinstance(span, Mapping):
            continue
        text = _trace_text(span)
        overlap = _intersection_ratio(bbox, span.get("bbox") or ())
        if (
            overlap < PDF_TEXT_TRACE_OWNERSHIP_MIN_OVERLAP
            or raw_text not in text
        ):
            continue
        candidates.append((span, text))
    if len(candidates) == 1:
        return (candidates[0][0],), candidates[0][1], ()
    if len(candidates) > 1:
        # Multiple source trace spans are normally ambiguous. The sole
        # exception is an exact complementary fill/stroke overprint whose
        # complete source identity proves both paints are the same logical
        # word. This is not a ranking or geometric preference.
        pair = _exact_fill_stroke_overprint_pair(
            page,
            word,
            tuple(span for span, _text in candidates),
        )
        if pair is not None:
            return pair, _trace_text(pair[0]), ()
        return (), "", (TEXT_TRACE_AMBIGUOUS,)

    chain, reasons = _owned_span_chain(spans, raw_text, bbox)
    if chain is None:
        # Native PDF word extraction may join one vertical CAD label that was
        # painted as several fill/stroke fragment pairs. Only a completely
        # source-verified pair chain plus intervening original white paths
        # can corroborate that word. No candidate ordering or gap snap.
        fragments = _exact_interleaved_fragmented_overprint_word(
            page, word, spans,
        )
        if fragments is not None:
            return fragments, raw_text, ()
        return (), "", reasons
    return chain, "".join(_trace_text(span) for span in chain), ()


def _near_white(span: Mapping[str, object]) -> bool:
    color = span.get("color")
    if not isinstance(color, (tuple, list)) or not color:
        return False
    try:
        values = [float(value) for value in color]
    except (TypeError, ValueError):
        return False
    return bool(values) and min(values) >= 0.97


# ---------------------------------------------------------------------------
# Per-text clip ownership
# ---------------------------------------------------------------------------
#
# The former rule vetoed every text on any page containing a ``W`` operator.
# Extended drawings expose each clip's exact ``scissor``, every entry's
# graphics hierarchy ``level``, and painted paths' ``seqno``; text spans share
# the same sequence counter. PyMuPDF's level is the full hierarchy depth
# (groups and clips), not a count of active clips. A clip at level L governs
# following descendants whose level is greater than L until the hierarchy
# returns to L or above. That is enough to prove, for a given text, which clips
# *may* apply and which *must* apply -- but only where the PDF's own structure
# proves it:
#
# * the clips that may be active at a text are those on the stack at the path
#   painted immediately before it, those on the stack at the path painted
#   immediately after it, and any clip pushed between those two paths;
# * when both neighbours sit at the same level with no clip pushed between
#   them the stack is provably unchanged, so the text's active clips are
#   exactly that stack;
# * a text is proven unclipped when every relevant clip is either an exact
#   axis-aligned rectangle that contains the text, or a MAY-only exact
#   rectangle proven wholly disjoint from an independently extracted native
#   word. Partial overlap stays unresolved. A provably active clip that does
#   not contain the text clips it, and a non-rectangular clip is never treated
#   as its bounding box.
#
# Anything the model cannot reconcile (malformed hierarchy levels, rotated
# pages, clips reported without extended drawings) fails closed.

_CLIP_TOLERANCE_PT = PDF_TEXT_GEOMETRY_TOLERANCE_PT


@dataclass(frozen=True)
class _ClipRecord:
    scissor: tuple[float, float, float, float]
    exact_rectangle: bool


@dataclass(frozen=True)
class _ClipModel:
    consistent: bool
    clips: tuple[_ClipRecord, ...]
    # (seqno, level, clip ids on the stack, position in the extended-drawing list)
    paths: tuple[tuple[int, int, tuple[int, ...], int], ...]
    # (position in the extended-drawing list, clip id)
    pushes: tuple[tuple[int, int], ...]


def _points_are_axis_aligned_rectangle(points: Sequence[tuple[float, float]]) -> bool:
    unique = {(round(x, 4), round(y, 4)) for x, y in points}
    if len(unique) != 4:
        return False
    xs = {x for x, _y in unique}
    ys = {y for _x, y in unique}
    return len(xs) == 2 and len(ys) == 2


def _clip_is_exact_rectangle(entry: Mapping[str, object], scissor: fitz.Rect) -> bool:
    items = entry.get("items") or []
    if not items or scissor.is_empty:
        return False
    if len(items) == 1:
        item = items[0]
        kind = item[0]
        if kind == "re":
            return True
        if kind == "qu":
            quad = item[1]
            try:
                corners = [quad.ul, quad.ur, quad.lr, quad.ll]
                area = 0.0
                for index in range(4):
                    x0, y0 = corners[index]
                    x1, y1 = corners[(index + 1) % 4]
                    area += x0 * y1 - x1 * y0
                area = abs(area) / 2.0
            except Exception:
                return False
            return abs(area - scissor.width * scissor.height) <= 1e-6 * max(1.0, area)
        return False
    if len(items) == 4 and all(item[0] == "l" for item in items):
        points: list[tuple[float, float]] = []
        for item in items:
            for point in (item[1], item[2]):
                points.append((float(point.x), float(point.y)))
        for item in items:
            p0, p1 = item[1], item[2]
            if abs(float(p0.x) - float(p1.x)) > 1e-4 and abs(float(p0.y) - float(p1.y)) > 1e-4:
                return False
        return _points_are_axis_aligned_rectangle(points)
    return False


def _build_clip_model(page: object) -> Optional[_ClipModel]:
    try:
        drawings = page.get_drawings(extended=True) or []  # type: ignore[attr-defined]
    except Exception:
        return None
    clips: list[_ClipRecord] = []
    pushes: list[tuple[int, int]] = []
    paths: list[tuple[int, int, tuple[int, ...], int]] = []
    # (hierarchy level, clip id). PyMuPDF levels include non-clip group nodes,
    # so clip-stack length is never a valid substitute for hierarchy depth.
    stack: list[tuple[int, int]] = []
    consistent = True
    for position, entry in enumerate(drawings):
        kind = entry.get("type")
        seqno = entry.get("seqno")
        raw_level = entry.get("level")
        if raw_level is None:
            if kind == "clip" or seqno is not None:
                consistent = False
            continue
        try:
            level = int(raw_level)
        except (TypeError, ValueError):
            consistent = False
            continue
        if level < 0:
            consistent = False
            continue

        # Every extended-drawing entry participates in one hierarchy. Returning
        # to the same or a shallower level closes clips opened at that level or
        # deeper, including when the boundary is a non-clip ``group`` entry.
        while stack and stack[-1][0] >= level:
            stack.pop()

        if kind == "clip":
            try:
                scissor = fitz.Rect(entry.get("scissor"))
            except (TypeError, ValueError):
                consistent = False
                continue
            clip_id = len(clips)
            clips.append(
                _ClipRecord(
                    scissor=(
                        float(scissor.x0),
                        float(scissor.y0),
                        float(scissor.x1),
                        float(scissor.y1),
                    ),
                    exact_rectangle=_clip_is_exact_rectangle(entry, scissor),
                )
            )
            stack.append((level, clip_id))
            pushes.append((position, clip_id))
            continue

        if seqno is None:
            continue
        try:
            seq = int(seqno)
        except (TypeError, ValueError):
            consistent = False
            continue
        paths.append(
            (
                seq,
                level,
                tuple(clip_id for _clip_level, clip_id in stack),
                position,
            )
        )
    paths.sort(key=lambda item: item[0])
    return _ClipModel(
        consistent=consistent,
        clips=tuple(clips),
        paths=tuple(paths),
        pushes=tuple(pushes),
    )


def _clip_model(page: object) -> Optional[_ClipModel]:
    cache = _page_cache(page)
    if "clip_model" not in cache:
        cache["clip_model"] = _build_clip_model(page)
    return cache["clip_model"]


def _page_content_has_clip_operator(page: object) -> Optional[bool]:
    cache = _page_cache(page)
    if "content_has_clip_operator" not in cache:
        try:
            content = bytes(page.read_contents() or b"")  # type: ignore[attr-defined]
        except Exception:
            cache["content_has_clip_operator"] = None
        else:
            cache["content_has_clip_operator"] = (
                re.search(rb"(?<!\S)W\*?(?!\S)", content) is not None
            )
    return cache["content_has_clip_operator"]


def _rect_contains(
    outer: Sequence[float], inner: Sequence[float], tolerance: float = _CLIP_TOLERANCE_PT
) -> bool:
    return (
        float(inner[0]) >= float(outer[0]) - tolerance
        and float(inner[1]) >= float(outer[1]) - tolerance
        and float(inner[2]) <= float(outer[2]) + tolerance
        and float(inner[3]) <= float(outer[3]) + tolerance
    )


def _rects_provably_disjoint(
    left: Sequence[float],
    right: Sequence[float],
    tolerance: float = _CLIP_TOLERANCE_PT,
) -> bool:
    """Return True only when two boxes have a positive gap beyond tolerance."""

    return (
        float(left[2]) < float(right[0]) - tolerance
        or float(right[2]) < float(left[0]) - tolerance
        or float(left[3]) < float(right[1]) - tolerance
        or float(right[3]) < float(left[1]) - tolerance
    )


def _native_word_is_present(
    page: object,
    native_word: Optional[Mapping[str, object]],
) -> bool:
    """Independently prove that the candidate is a renderer-extracted word.

    Caller-supplied text is never enough. Text and all four bbox coordinates
    must exactly match one word from this same page's native extraction.
    """

    if not native_word:
        return False
    raw_text = str(native_word.get("text") or "")
    if not raw_text:
        return False
    try:
        bbox = _rect_tuple(native_word.get("bbox") or ())
    except (TypeError, ValueError):
        return False

    cache = _page_cache(page)
    if "native_word_bboxes_by_text" not in cache:
        try:
            words = list(page.get_text("words") or [])
        except Exception:
            cache["native_word_bboxes_by_text"] = None
        else:
            indexed: dict[str, list[tuple[float, float, float, float]]] = {}
            for row in words:
                try:
                    text = str(row[4])
                    row_bbox = _rect_tuple(row[:4])
                except (IndexError, TypeError, ValueError):
                    continue
                indexed.setdefault(text, []).append(row_bbox)
            cache["native_word_bboxes_by_text"] = indexed
    indexed = cache.get("native_word_bboxes_by_text")
    if indexed is None:
        return False

    for row_bbox in indexed.get(raw_text, ()):
        if all(abs(left - right) <= 1e-6 for left, right in zip(row_bbox, bbox)):
            return True
    return False


def _text_clip_reasons(
    page: object,
    subject_bbox: Sequence[object],
    seqno: Optional[int],
    *,
    native_word: Optional[Mapping[str, object]] = None,
    source_raw_no_active_text_clip_shadow: bool = False,
) -> tuple[str, ...]:
    # Opt-in original /Rotate source text only: test the actual PDF source
    # operator ancestry BEFORE materializing an expensive 27k-path clip
    # graph. When the direct source proof does not pass, retain ABSTAIN.
    # The legacy/default and non-rotated paths remain unchanged.
    if source_raw_no_active_text_clip_shadow and int(getattr(page, "rotation", 0) or 0) != 0:
        if _native_word_is_present(page, native_word):
            cache = _page_cache(page)
            immutable_key = None
            if (
                fitz is not None
                and isinstance(page, fitz.Page)
                and getattr(page, "parent", None) is not None
                and not getattr(page.parent, "is_dirty", True)
                and isinstance(getattr(page, "xref", None), int)
            ):
                immutable_key = (
                    "original_raw_unclipped_text_v2_immutable",
                    int(page.xref),
                    int(getattr(page, "rotation", 0) or 0),
                )
                cached_unclipped = cache.get(immutable_key)
                if cached_unclipped is not None:
                    return () if cached_unclipped else (TEXT_CLIP_STATE_UNRESOLVED,)
            from tools.diag_original_pdf_active_clip_operator_authority import (
                source_page_all_native_text_unclipped,
            )
            try:
                content_key = cache.get("held_content_key") or _page_content_key(page)
                if "held_content_key" in cache:
                    cache["held_content_key"] = content_key
                digest, xobjects = content_key
                key = ("original_raw_unclipped_text_v2", digest, xobjects)
                if key not in cache:
                    cache[key] = bool(source_page_all_native_text_unclipped(page))
                if immutable_key is not None:
                    cache[immutable_key] = cache[key]
                if cache[key]:
                    return ()
            except (TypeError, ValueError, AttributeError, RuntimeError):
                pass
        return (TEXT_CLIP_STATE_UNRESOLVED,)

    model = _clip_model(page)
    has_clip_operator = _page_content_has_clip_operator(page)
    if model is None or has_clip_operator is None:
        return (TEXT_CLIP_STATE_UNRESOLVED,)
    if not model.clips:
        # No clip reported by the extended device. A clip operator in the page
        # content that the device did not surface is unexplained: fail closed.
        return (TEXT_CLIP_STATE_UNRESOLVED,) if has_clip_operator else ()
    if not model.consistent or seqno is None:
        return (TEXT_CLIP_STATE_UNRESOLVED,)
    try:
        if int(getattr(page, "rotation", 0) or 0) != 0:
            return (TEXT_CLIP_STATE_UNRESOLVED,)
        bbox = _rect_tuple(subject_bbox)
    except (TypeError, ValueError):
        return (TEXT_CLIP_STATE_UNRESOLVED,)

    # ``model.paths`` and ``model.pushes`` are producer-built in monotonic
    # sequence / drawing order. Index them once per page instead of rescanning
    # the complete clip history for every native word.
    page_cache = _page_cache(page)
    path_seqnos = page_cache.get("clip_model_path_seqnos")
    if path_seqnos is None:
        path_seqnos = tuple(path[0] for path in model.paths)
        page_cache["clip_model_path_seqnos"] = path_seqnos
    push_positions = page_cache.get("clip_model_push_positions")
    if push_positions is None:
        push_positions = tuple(position for position, _clip_id in model.pushes)
        page_cache["clip_model_push_positions"] = push_positions

    before_index = bisect_left(path_seqnos, seqno) - 1
    after_index = bisect_right(path_seqnos, seqno)
    before = model.paths[before_index] if before_index >= 0 else None
    after = model.paths[after_index] if after_index < len(model.paths) else None
    lo_position = before[3] if before is not None else -1
    hi_position = after[3] if after is not None else None
    stack_before = set(before[2]) if before is not None else set()
    stack_after = set(after[2]) if after is not None else None
    push_start = bisect_right(push_positions, lo_position)
    push_end = (
        len(model.pushes)
        if hi_position is None
        else bisect_left(push_positions, hi_position)
    )
    between = {
        model.pushes[index][1]
        for index in range(push_start, push_end)
    }

    if before is not None and after is not None and not between and before[1] == after[1]:
        if before[2] != after[2]:
            return (TEXT_CLIP_STATE_UNRESOLVED,)
        may_apply = set(before[2])
        must_apply = set(before[2])
    else:
        may_apply = stack_before | between | (stack_after or set())
        must_apply = (stack_before & stack_after) if stack_after is not None else set()

    native_word_present = _native_word_is_present(page, native_word)
    reasons: list[str] = []
    for clip_id in sorted(may_apply):
        clip = model.clips[clip_id]
        contained = _rect_contains(clip.scissor, bbox)
        if contained and clip.exact_rectangle:
            continue
        if not contained and clip_id in must_apply:
            reasons.append(TEXT_CLIPPED_BY_CLIP_REGION)
            continue
        # A MAY-only sibling clip cannot govern this text when the renderer
        # independently exposes this exact native word and the clip is an exact
        # rectangle with a positive geometric gap from the subject. Partial
        # overlap remains unresolved, and this exception is unavailable to
        # caller-supplied or non-native words.
        if (
            native_word_present
            and clip.exact_rectangle
            and _rects_provably_disjoint(clip.scissor, bbox)
        ):
            continue
        reasons.append(TEXT_CLIP_STATE_UNRESOLVED)
    return _ordered_unique(reasons)


# ---------------------------------------------------------------------------
# Optional content (layer) visibility
# ---------------------------------------------------------------------------
#
# A trace span's ``layer`` is only a name. Positive authority needs proof that
# the optional-content group is ON in the default viewing configuration:
# a registered OCG, resolved BaseState/ON/OFF arrays and no /AS auto-state.
# (PyMuPDF's ``get_ocgs()['on']`` is deliberately NOT used as a cross-check: it
# ignores /OFF and BaseState, so it is a name/intent source only. MuPDF's own
# behaviour is the independent reading -- text in a hidden layer never reaches
# ``get_texttrace()`` at all.) Because
# the marked-content ancestry of a given text is not recovered, the proof is
# also required for every optional-content object the page can reference: an
# OFF (or unresolvable) group anywhere on the page could be an ancestor, so
# none of the page's layered text is vouched for in that case.

_OC_MAX_DEPTH = 8
_REF_PATTERN = re.compile(r"(\d+)\s+\d+\s+R")


def _extract_value(obj_text: str, key: str) -> Optional[str]:
    """Return the raw value following ``/key`` in a PDF dictionary text."""
    match = re.search(rf"/{re.escape(key)}(?![A-Za-z0-9_.+-])\s*", obj_text)
    if match is None:
        return None
    rest = obj_text[match.end():]
    if rest.startswith("<<"):
        depth = 0
        index = 0
        while index < len(rest) - 1:
            pair = rest[index : index + 2]
            if pair == "<<":
                depth += 1
                index += 2
                continue
            if pair == ">>":
                depth -= 1
                index += 2
                if depth == 0:
                    return rest[:index]
                continue
            index += 1
        return None
    if rest.startswith("["):
        end = rest.find("]")
        return rest[: end + 1] if end >= 0 else None
    ref = re.match(r"\d+\s+\d+\s+R", rest)
    if ref:
        return ref.group(0)
    name = re.match(r"/[^\s/<>\[\]()]+", rest)
    if name:
        return name.group(0)
    return None


def _resolve_dict_text(doc: object, value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    ref = re.fullmatch(r"(\d+)\s+\d+\s+R", value.strip())
    if ref:
        try:
            return str(doc.xref_object(int(ref.group(1)), compressed=False))  # type: ignore[attr-defined]
        except Exception:
            return None
    return value


def _refs_in(text: Optional[str]) -> list[int]:
    return [int(m.group(1)) for m in _REF_PATTERN.finditer(text or "")]


@dataclass(frozen=True)
class _OcgConfig:
    resolvable: bool
    base_state: str
    on_xrefs: frozenset[int]
    off_xrefs: frozenset[int]
    has_auto_state: bool
    names: Mapping[int, str]
    intents: Mapping[int, tuple[str, ...]]

    def is_on(self, xref: int) -> Optional[bool]:
        if not self.resolvable or self.has_auto_state:
            return None
        if xref not in self.names:
            return None
        if self.intents.get(xref):
            return None
        if self.base_state == "ON":
            state = xref not in self.off_xrefs
        elif self.base_state == "OFF":
            state = xref in self.on_xrefs
        else:
            return None
        return state


def _load_ocg_config(doc: object) -> _OcgConfig:
    unresolved = _OcgConfig(False, "", frozenset(), frozenset(), False, {}, {})
    try:
        catalog = doc.xref_object(doc.pdf_catalog(), compressed=False)  # type: ignore[attr-defined]
    except Exception:
        return unresolved
    props = _resolve_dict_text(doc, _extract_value(catalog, "OCProperties"))
    if props is None:
        return unresolved
    default = _resolve_dict_text(doc, _extract_value(props, "D"))
    if default is None:
        return unresolved
    base_match = re.search(r"/BaseState\s*/(\w+)", default)
    base_state = base_match.group(1).upper() if base_match else "ON"
    on_xrefs = frozenset(_refs_in(_extract_value(default, "ON")))
    off_xrefs = frozenset(_refs_in(_extract_value(default, "OFF")))
    has_auto_state = re.search(r"/AS(?![A-Za-z0-9_.+-])", default) is not None
    registered = set(_refs_in(_extract_value(props, "OCGs")))
    try:
        reader = doc.get_ocgs() or {}  # type: ignore[attr-defined]
    except Exception:
        return unresolved
    names: dict[int, str] = {}
    intents: dict[int, tuple[str, ...]] = {}
    for xref, info in reader.items():
        if int(xref) not in registered:
            continue
        names[int(xref)] = str(info.get("name", ""))
        intents[int(xref)] = tuple(str(v) for v in (info.get("intent") or ()))
    return _OcgConfig(
        resolvable=True,
        base_state=base_state,
        on_xrefs=on_xrefs,
        off_xrefs=off_xrefs,
        has_auto_state=has_auto_state,
        names=names,
        intents=intents,
    )


def _doc_cache(doc: object) -> dict:
    cache = getattr(doc, "_pb_text_integrity_doc_cache", None)
    if cache is None:
        cache = {}
        try:
            setattr(doc, "_pb_text_integrity_doc_cache", cache)
        except Exception:
            return {}
    return cache


def _ocg_config(doc: object) -> _OcgConfig:
    cache = _doc_cache(doc)
    if "ocg_config" not in cache:
        cache["ocg_config"] = _load_ocg_config(doc)
    return cache["ocg_config"]


def _walk_resources(
    doc: object,
    resources_text: Optional[str],
    found: set[int],
    problems: list[str],
    visited: set[int],
    depth: int,
) -> None:
    if resources_text is None:
        return
    if depth > _OC_MAX_DEPTH:
        problems.append("depth")
        return
    properties = _resolve_dict_text(doc, _extract_value(resources_text, "Properties"))
    if properties is not None:
        if "<<" in properties[2:]:
            problems.append("inline_property")
        for ref in _refs_in(properties):
            found.add(ref)
    xobjects = _resolve_dict_text(doc, _extract_value(resources_text, "XObject"))
    if xobjects is None:
        return
    for xref in _refs_in(xobjects):
        if xref in visited:
            continue
        visited.add(xref)
        try:
            obj = str(doc.xref_object(xref, compressed=False))  # type: ignore[attr-defined]
        except Exception:
            problems.append("xobject")
            continue
        oc_value = _extract_value(obj, "OC")
        if oc_value is not None:
            found.update(_refs_in(oc_value))
        if re.search(r"/Subtype\s*/Form\b", obj):
            _walk_resources(
                doc,
                _resolve_dict_text(doc, _extract_value(obj, "Resources")),
                found,
                problems,
                visited,
                depth + 1,
            )


def _page_resources_text(doc: object, page: object) -> Optional[str]:
    try:
        xref = int(page.xref)  # type: ignore[attr-defined]
    except (AttributeError, TypeError, ValueError):
        return None
    for _hop in range(_OC_MAX_DEPTH):
        try:
            obj = str(doc.xref_object(xref, compressed=False))  # type: ignore[attr-defined]
        except Exception:
            return None
        value = _extract_value(obj, "Resources")
        if value is not None:
            return _resolve_dict_text(doc, value)
        refs = _refs_in(_extract_value(obj, "Parent"))
        if not refs:
            return None
        xref = refs[0]
    return None


def _page_optional_content_objects(page: object) -> tuple[frozenset[int], bool]:
    """Every optional-content object the page can reference, and a problem flag."""
    doc = page.parent  # type: ignore[attr-defined]
    cache = _page_cache(page)
    if "oc_objects" in cache:
        return cache["oc_objects"]
    found: set[int] = set()
    problems: list[str] = []
    resources = _page_resources_text(doc, page)
    if resources is None:
        problems.append("resources")
    else:
        _walk_resources(doc, resources, found, problems, set(), 0)
    result = (frozenset(found), bool(problems))
    cache["oc_objects"] = result
    return result


def _optional_content_reasons(page: object, span: Mapping[str, object]) -> tuple[str, ...]:
    layer = str(span.get("layer") or "")
    if not layer.strip():
        return ()
    try:
        doc = page.parent  # type: ignore[attr-defined]
        config = _ocg_config(doc)
        page_objects, problem = _page_optional_content_objects(page)
    except Exception:
        return (TEXT_OPTIONAL_CONTENT_UNRESOLVED,)
    if not config.resolvable or problem:
        return (TEXT_OPTIONAL_CONTENT_UNRESOLVED,)

    named = [xref for xref, name in config.names.items() if name == layer]
    if not named:
        named = [xref for xref, name in config.names.items() if name.strip() == layer.strip()]
    if not named:
        return (TEXT_OPTIONAL_CONTENT_UNRESOLVED,)
    states = [config.is_on(xref) for xref in named]
    if any(state is None for state in states):
        return (TEXT_OPTIONAL_CONTENT_UNRESOLVED,)
    if all(state is False for state in states):
        return (TEXT_OPTIONAL_CONTENT_OFF,)
    if not all(states):
        return (TEXT_OPTIONAL_CONTENT_UNRESOLVED,)

    for xref in page_objects:
        if config.is_on(xref) is not True:
            # OFF, unregistered, an OCMD, or otherwise unresolvable: it may be
            # an ancestor of this text's marked content, so it is not proven.
            return (TEXT_OPTIONAL_CONTENT_UNRESOLVED,)
    return ()


def _cached_bboxlog(page: object) -> list:
    cache = _page_cache(page)
    if "bboxlog" not in cache:
        cache["bboxlog"] = list(page.get_bboxlog() or [])  # type: ignore[attr-defined]
    return cache["bboxlog"]


def _cached_extended_drawings_by_seqno(
    page: object,
) -> Optional[dict[int, tuple[Mapping[str, object], ...]]]:
    cache = _page_cache(page)
    if "extended_drawings_by_seqno" not in cache:
        try:
            drawings = list(  # type: ignore[attr-defined]
                page.get_drawings(extended=True) or ()
            )
        except Exception:
            cache["extended_drawings_by_seqno"] = None
        else:
            cache["extended_drawings_by_seqno"] = (
                index_drawings_by_seqno(drawings)
            )
    return cache["extended_drawings_by_seqno"]


def _exact_fill_path_coverage(
    page: object,
    subject_bbox: Sequence[object],
    paint_sequence_number: int,
) -> Optional[float]:
    by_seqno = _cached_extended_drawings_by_seqno(page)
    if by_seqno is None:
        return None
    owned = by_seqno.get(int(paint_sequence_number), ())
    if len(owned) != 1:
        return None
    result = exact_disjoint_rectangle_fill_coverage(
        owned[0],
        subject_bbox,
    )
    if (
        result.status != EXACT_FILL_GEOMETRY_RESOLVED
        or result.coverage_ratio is None
    ):
        return None
    return float(result.coverage_ratio)

def _axis_aligned_rectangle_union_area(
    rectangles: Sequence[tuple[float, float, float, float]],
) -> float:
    """Exact union area for a small set of axis-aligned rectangles."""

    valid = [
        (float(x0), float(y0), float(x1), float(y1))
        for x0, y0, x1, y1 in rectangles
        if (
            math.isfinite(float(x0))
            and math.isfinite(float(y0))
            and math.isfinite(float(x1))
            and math.isfinite(float(y1))
            and float(x1) > float(x0)
            and float(y1) > float(y0)
        )
    ]
    if not valid:
        return 0.0

    x_edges = sorted({value for rect in valid for value in (rect[0], rect[2])})
    area = 0.0
    for left, right in zip(x_edges, x_edges[1:]):
        if right <= left:
            continue
        intervals = sorted(
            (y0, y1)
            for x0, y0, x1, y1 in valid
            if x0 < right and x1 > left
        )
        if not intervals:
            continue
        covered = 0.0
        cur_lo, cur_hi = intervals[0]
        for lo, hi in intervals[1:]:
            if lo <= cur_hi:
                cur_hi = max(cur_hi, hi)
            else:
                covered += cur_hi - cur_lo
                cur_lo, cur_hi = lo, hi
        covered += cur_hi - cur_lo
        area += (right - left) * covered
    return area


def _fill_text_char_bbox_coverage_upper_bound(
    page: object,
    subject_bbox: Sequence[object],
    paint_sequence_number: int,
) -> Optional[float]:
    """Upper-bound later fill-text coverage using source texttrace characters.

    Bboxlog may collapse several disjoint text spans sharing one sequence
    number into a single coarse bounding box. Character bounding boxes are
    conservative because rendered glyph pixels cannot extend beyond them.
    A character-box union below the occlusion threshold therefore proves the
    actual later text cannot cover enough of the subject.

    Missing, malformed or mixed trace data returns None so callers preserve
    the historical fail-closed occlusion.
    """

    try:
        subject = _rect_tuple(subject_bbox)
    except (TypeError, ValueError):
        return None
    sx0, sy0, sx1, sy1 = subject
    subject_area = (sx1 - sx0) * (sy1 - sy0)
    if subject_area <= 0.0:
        return None

    spans = _texttrace_spans(page)
    if spans is None:
        return None
    owned = [
        span
        for span in spans
        if (
            isinstance(span, Mapping)
            and _span_seqno(span) == int(paint_sequence_number)
        )
    ]
    if not owned:
        return None

    clipped: list[tuple[float, float, float, float]] = []
    for span in owned:
        try:
            render_type = int(span.get("type", -1))
        except (TypeError, ValueError):
            return None
        # PyMuPDF texttrace type 0 is fill-text. Mixed or unknown paint at
        # the same sequence number is not safe to clear.
        if render_type != 0:
            return None
        chars = span.get("chars") or ()
        if not chars:
            return None
        for char in chars:
            try:
                cx0, cy0, cx1, cy1 = _rect_tuple(char[3])
            except (IndexError, TypeError, ValueError):
                return None
            ix0, iy0 = max(sx0, cx0), max(sy0, cy0)
            ix1, iy1 = min(sx1, cx1), min(sy1, cy1)
            if ix1 > ix0 and iy1 > iy0:
                clipped.append((ix0, iy0, ix1, iy1))

    return _axis_aligned_rectangle_union_area(clipped) / subject_area


_LATER_PAINT_KINDS = frozenset({
    "fill-path",
    "fill-image",
    "fill-shade",
    "fill-text",
})
_LATER_PAINT_SPATIAL_BIN_PT = 64.0
_LATER_PAINT_SPATIAL_MAX_CELLS = 4096


def _later_paint_spatial_candidates(
    page: object,
    subject_bbox: Sequence[object],
    text_sequence_number: int,
    bboxlog: Sequence[object],
) -> Optional[tuple[int, ...]]:
    """Lossless broad phase for later-paint occlusion checks.

    The authority predicate remains `_intersection_ratio` plus the exact fill
    coverage gate below. This index only removes later paint records whose
    axis-aligned bounding boxes cannot intersect the text subject at all.
    Candidate sequence numbers are returned in original paint order so the
    historical first-qualifying-occluder behavior is unchanged.
    """
    try:
        sx0, sy0, sx1, sy1 = _rect_tuple(subject_bbox)
    except (TypeError, ValueError):
        return None
    if sx1 <= sx0 or sy1 <= sy0:
        return None

    cache = _page_cache(page)
    cache_key = "later_paint_spatial_index_v1"
    indexed = cache.get(cache_key)
    if indexed is None or indexed[0] is not bboxlog:
        grid: dict[tuple[int, int], list[int]] = {}
        broad: list[int] = []
        bin_size = _LATER_PAINT_SPATIAL_BIN_PT
        for paint_seqno, item in enumerate(bboxlog):
            try:
                paint_kind, paint_bbox = str(item[0]), item[1]  # type: ignore[index]
            except (IndexError, TypeError):
                continue
            if paint_kind not in _LATER_PAINT_KINDS:
                continue
            try:
                x0, y0, x1, y1 = _rect_tuple(paint_bbox)
            except (TypeError, ValueError):
                # The legacy exact predicate returns zero overlap for malformed
                # boxes, so they cannot become positive occlusion authority.
                continue
            if x1 <= x0 or y1 <= y0:
                continue
            ix0 = int(math.floor(x0 / bin_size))
            ix1 = int(math.floor(x1 / bin_size))
            iy0 = int(math.floor(y0 / bin_size))
            iy1 = int(math.floor(y1 / bin_size))
            cell_count = (ix1 - ix0 + 1) * (iy1 - iy0 + 1)
            if cell_count > _LATER_PAINT_SPATIAL_MAX_CELLS:
                broad.append(paint_seqno)
                continue
            for ix in range(ix0, ix1 + 1):
                for iy in range(iy0, iy1 + 1):
                    grid.setdefault((ix, iy), []).append(paint_seqno)
        indexed = (bboxlog, grid, tuple(broad))
        cache[cache_key] = indexed

    _same_bboxlog, grid, broad = indexed
    bin_size = _LATER_PAINT_SPATIAL_BIN_PT
    ix0 = int(math.floor(sx0 / bin_size))
    ix1 = int(math.floor(sx1 / bin_size))
    iy0 = int(math.floor(sy0 / bin_size))
    iy1 = int(math.floor(sy1 / bin_size))
    query_cell_count = (ix1 - ix0 + 1) * (iy1 - iy0 + 1)
    if query_cell_count > _LATER_PAINT_SPATIAL_MAX_CELLS:
        return None

    candidates = {
        seqno
        for seqno in broad
        if seqno > text_sequence_number
    }
    for ix in range(ix0, ix1 + 1):
        for iy in range(iy0, iy1 + 1):
            candidates.update(
                seqno
                for seqno in grid.get((ix, iy), ())
                if seqno > text_sequence_number
            )
    return tuple(sorted(candidates))


def _later_paint_occlusion_reasons(
    page: object,
    subject_bbox: Sequence[object],
    text_sequence_number: int,
    bboxlog: Sequence[object],
    *,
    threshold: float = 0.65,
) -> tuple[str, ...]:
    candidate_seqnos = _later_paint_spatial_candidates(
        page,
        subject_bbox,
        text_sequence_number,
        bboxlog,
    )
    if candidate_seqnos is None:
        candidate_seqnos = tuple(range(text_sequence_number + 1, len(bboxlog)))

    for paint_seqno in candidate_seqnos:
        try:
            item = bboxlog[paint_seqno]
            paint_kind, paint_bbox = str(item[0]), item[1]  # type: ignore[index]
        except (IndexError, TypeError):
            continue
        if paint_kind not in _LATER_PAINT_KINDS:
            continue
        if _intersection_ratio(subject_bbox, paint_bbox) < threshold:
            continue

        if paint_kind == "fill-path":
            exact_coverage = _exact_fill_path_coverage(
                page,
                subject_bbox,
                paint_seqno,
            )
            if (
                exact_coverage is not None
                and exact_coverage < threshold
            ):
                continue
        elif paint_kind == "fill-text":
            text_coverage_upper_bound = _fill_text_char_bbox_coverage_upper_bound(
                page,
                subject_bbox,
                paint_seqno,
            )
            if (
                text_coverage_upper_bound is not None
                and text_coverage_upper_bound < threshold
            ):
                continue

        return (TEXT_OCCLUDED_BY_LATER_PAINT,)
    return ()


def _visibility_status(
    page: object,
    subject_bbox: Sequence[object],
    span: Mapping[str, object],
    *,
    native_word: Optional[Mapping[str, object]] = None,
    source_raw_no_active_text_clip_shadow: bool = False,
) -> tuple[str, tuple[str, ...], Optional[int]]:
    reasons: list[str] = []
    try:
        render_mode = int(span.get("type", 0) or 0)
    except (TypeError, ValueError):
        render_mode = 99
    if render_mode > 1:
        reasons.append(TEXT_RENDER_MODE_UNTRUSTED)
    try:
        opacity = float(span.get("opacity", 1.0))
    except (TypeError, ValueError):
        opacity = 0.0
    if not math.isfinite(opacity) or opacity < 0.95:
        reasons.append(TEXT_OPACITY_UNTRUSTED)
    reasons.extend(_optional_content_reasons(page, span))
    if _near_white(span):
        reasons.append(TEXT_LOW_CONTRAST_DEFAULT_PAGE)

    try:
        seqno = int(span.get("seqno"))
    except (TypeError, ValueError):
        seqno = None
    reasons.extend(
        _text_clip_reasons(
            page,
            span.get("bbox") or subject_bbox,
            seqno,
            native_word=native_word,
            **({"source_raw_no_active_text_clip_shadow": True}
               if source_raw_no_active_text_clip_shadow else {}),
        )
    )
    try:
        bboxlog = _cached_bboxlog(page)
    except Exception:
        bboxlog = []
        reasons.append(TEXT_TRACE_UNAVAILABLE)
    if seqno is None or not (0 <= seqno < len(bboxlog)):
        reasons.append(TEXT_TRACE_UNAVAILABLE)
    else:
        current_kind = str(bboxlog[seqno][0])
        if current_kind == "ignore-text":
            reasons.append(TEXT_RENDER_MODE_UNTRUSTED)
        elif current_kind not in {"fill-text", "stroke-text"}:
            reasons.append(TEXT_TRACE_UNAVAILABLE)
        reasons.extend(
            _later_paint_occlusion_reasons(
                page,
                subject_bbox,
                seqno,
                bboxlog,
            )
        )

    unique = _ordered_unique(reasons)
    return ("proven_visible" if not unique else "unresolved_or_blocked"), unique, seqno


def classify_native_word_integrity(
    page: object,
    word: Mapping[str, object],
    *,
    source_symbol_font_chain_shadow: bool = False,
    source_raw_no_active_text_clip_shadow: bool = False,
) -> NativeTextIntegrityDecision:
    """Classify one raw native word using producer-owned PDF state.

    The classifier is intentionally conservative. Unknown font binding,
    clipping, optional-content state, suspicious Unicode, or later paint all
    block positive text authority rather than being guessed through. A word
    split across consecutive whole trace spans is trusted only if every owned
    span independently passes every check.
    """

    if type(source_symbol_font_chain_shadow) is not bool:
        raise ValueError("symbol_source_glyph_shadow_requires_explicit_bool")
    if type(source_raw_no_active_text_clip_shadow) is not bool:
        raise ValueError("source_raw_clip_shadow_requires_explicit_bool")
    raw_text = str(word.get("text") or "")
    reasons: list[str] = []
    spans, trace_text, trace_reasons = _matching_trace_spans(page, word)
    reasons.extend(trace_reasons)
    if not spans:
        return NativeTextIntegrityDecision(
            trusted=False,
            raw_text=raw_text,
            decode_status="unresolved",
            visibility_status="unresolved_or_blocked",
            reason_codes=_ordered_unique(reasons or (TEXT_TRACE_UNAVAILABLE,)),
        )

    if _unicode_is_untrusted(raw_text) or _unicode_is_untrusted(trace_text):
        reasons.append(TEXT_UNICODE_UNTRUSTED)
    if raw_text not in trace_text:
        reasons.append(TEXT_DECODE_MISMATCH)

    chain = len(spans) > 1
    word_bbox = word.get("bbox") or ()
    first_decode = ""
    blocked_decode: Optional[str] = None
    font_xref: Optional[int] = None
    font_subtype = ""
    font_name = ""
    visibility_status = "proven_visible"
    sequence_numbers: list[int] = []
    first_seqno: Optional[int] = None
    for index, span in enumerate(spans):
        span_text = _trace_text(span) if chain else raw_text
        span_decode, decode_reasons, xref, subtype, base_font = _decode_status(
            page, span, span_text,
            **({"source_symbol_font_chain_shadow": True}
               if source_symbol_font_chain_shadow else {}),
        )
        reasons.extend(decode_reasons)
        subject = (span.get("bbox") or word_bbox) if chain else word_bbox
        _span_visibility, visibility_reasons, seqno = _visibility_status(
            page,
            subject,
            span,
            native_word=word,
            source_raw_no_active_text_clip_shadow=source_raw_no_active_text_clip_shadow,
        )
        reasons.extend(visibility_reasons)
        if index == 0:
            first_decode, font_xref, font_subtype, font_name = span_decode, xref, subtype, base_font
            first_seqno = seqno
        if decode_reasons and blocked_decode is None:
            blocked_decode = span_decode
        if visibility_reasons:
            visibility_status = "unresolved_or_blocked"
        if seqno is not None:
            sequence_numbers.append(seqno)
    decode_status = blocked_decode or first_decode
    unique = _ordered_unique(reasons)
    return NativeTextIntegrityDecision(
        trusted=not unique,
        raw_text=raw_text,
        decode_status=decode_status,
        visibility_status=visibility_status,
        reason_codes=unique,
        font_xref=font_xref,
        font_subtype=font_subtype,
        font_name=font_name,
        sequence_number=first_seqno,
        trace_sequence_numbers=tuple(sequence_numbers) if chain else (),
    )


def build_pdf_text_integrity_receipt(
    *,
    parent_observation_id: str,
    document_id: str,
    revision_id: str,
    source_sha256: str,
    page_id: str,
    source_partition_id: str,
    geometry: Sequence[object],
    decision: NativeTextIntegrityDecision,
    block_no: Optional[int] = None,
    line_no: Optional[int] = None,
    word_no: Optional[int] = None,
) -> PdfTextIntegrityReceipt:
    bbox = _rect_tuple(geometry)
    payload = {
        "parent_observation_id": parent_observation_id,
        "document_id": document_id,
        "revision_id": revision_id,
        "source_sha256": source_sha256,
        "page_id": page_id,
        "source_partition_id": source_partition_id,
        "raw_text": decision.raw_text,
        "geometry": bbox,
        "trusted": decision.trusted,
        "decode_status": decision.decode_status,
        "visibility_status": decision.visibility_status,
        "reason_codes": decision.reason_codes,
        "font_xref": decision.font_xref,
        "font_subtype": decision.font_subtype,
        "font_name": decision.font_name,
        "sequence_number": decision.sequence_number,
        "trace_sequence_numbers": tuple(decision.trace_sequence_numbers),
        "block_no": None if block_no is None else int(block_no),
        "line_no": None if line_no is None else int(line_no),
        "word_no": None if word_no is None else int(word_no),
    }
    receipt_id = stable_contract_id("pdf_text_integrity", payload, digest_chars=32)
    return PdfTextIntegrityReceipt(receipt_id=receipt_id, **payload)


class PdfTextIntegrityAuthority:
    """Read-only trusted-text resolver minted by SourceVisibilityProducer."""

    def __init__(
        self,
        source_authority: SourceObservationAuthority,
        receipts: Mapping[tuple[str, str], PdfTextIntegrityReceipt],
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _PDF_TEXT_AUTHORITY_SEAL:
            raise TypeError(
                "PdfTextIntegrityAuthority must be obtained from "
                "SourceVisibilityProducer.text_integrity_authority()"
            )
        self._source_authority = source_authority
        self._receipts = receipts

    def observation_ids_for_snapshot(self, snapshot_id: str) -> frozenset[str]:
        """Return receipt-backed text ids for addressing only."""
        snapshot_id = str(snapshot_id)
        return frozenset(
            str(observation_id)
            for receipt_snapshot_id, observation_id in self._receipts
            if receipt_snapshot_id == snapshot_id
        )

    def observation_ids_with_receipt_page(
        self,
        snapshot_id: str,
        observation_ids: Sequence[str],
        page_id: str,
    ) -> tuple[str, ...]:
        """Ids (in the given order) whose producer-owned text receipt is on ``page_id``.

        Addressing only: a pure filter over the receipt table that authenticates
        nothing and grants no trust. A caller that needs a word's text must still
        resolve every kept id with resolve_text. resolve_text reports the very
        receipt looked up here, so an id dropped by this filter could only ever
        have been rejected afterwards for a missing receipt or a receipt on
        another page; callers that discard such words anyway can skip resolving
        them instead of re-authenticating every word of every other page.
        """
        snapshot_id = str(snapshot_id)
        page = str(page_id)
        receipts = self._receipts
        # A table that counts its own writes is filtered once per page and id list until the next write.
        changes = getattr(receipts, "changes", None)
        filed = None if changes is None or type(observation_ids) is not tuple else receipts.page_filters
        if filed is not None:
            held = filed.get((snapshot_id, page))
            if held is not None and held[0] == changes and held[1] == observation_ids:
                return held[2]
        kept = []
        for observation_id in observation_ids:
            receipt = receipts.get((snapshot_id, observation_id))
            if receipt is not None and str(receipt.page_id) == page:
                kept.append(observation_id)
        result = tuple(kept)
        if filed is not None:
            filed[(snapshot_id, page)] = (changes, observation_ids, result)
        return result

    def receipt_objects(self, snapshot_id: str, observation_ids: Sequence[str]) -> tuple:
        """The receipt object (or None) filed for each id, in order.

        Addressing only, for a caller that reuses its own earlier resolve_text results: it must compare these by identity and
        resolve again when any changed. Grants no text authority.
        """
        receipts = self._receipts
        snapshot_id = str(snapshot_id)
        return tuple(receipts.get((snapshot_id, observation_id)) for observation_id in observation_ids)

    def observation_ids_for_page(
        self,
        snapshot_id: str,
        page_id: str,
    ) -> frozenset[str]:
        """Return receipt-backed text ids addressable to one source page.

        This grants no text authority; callers must still call resolve_text().
        """
        snapshot_id = str(snapshot_id)
        page_id = str(page_id)
        return frozenset(
            str(observation_id)
            for (receipt_snapshot_id, observation_id), receipt in self._receipts.items()
            if (
                receipt_snapshot_id == snapshot_id
                and str(receipt.page_id) == page_id
            )
        )

    def resolve_text(self, selector: ObservationSelector) -> PdfTextIntegrityResult:
        receipt = self._receipts.get((selector.snapshot_id, selector.observation_id))
        if receipt is None:
            return PdfTextIntegrityResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                proposition=None,
                trusted_text=None,
                reason_codes=(TEXT_INTEGRITY_RECEIPT_UNAVAILABLE,),
            )

        source_result = self._source_authority.resolve(selector)
        observation = source_result.observation
        if observation is None or source_result.status != EvidenceResolutionStatus.CORROBORATED:
            return PdfTextIntegrityResult(
                status=source_result.status,
                proposition=None,
                trusted_text=None,
                reason_codes=tuple(source_result.reason_codes),
                receipt=receipt,
            )

        if (
            observation.observation_kind != "native_pdf_word"
            or observation.origin_kind != "native"
            or observation.viewport_id is not None
            or observation.observation_id != receipt.parent_observation_id
            or observation.document_id != receipt.document_id
            or observation.revision_id != receipt.revision_id
            or observation.source_sha256 != receipt.source_sha256
            or observation.page_id != receipt.page_id
            or observation.source_partition_id != receipt.source_partition_id
            or observation.raw_text != receipt.raw_text
            or tuple(observation.geometry) != tuple(receipt.geometry)
        ):
            return PdfTextIntegrityResult(
                status=EvidenceResolutionStatus.CONFLICT,
                proposition=None,
                trusted_text=None,
                reason_codes=(TEXT_INTEGRITY_RECEIPT_MISMATCH,),
                receipt=receipt,
            )

        if not receipt.trusted:
            return PdfTextIntegrityResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                proposition=None,
                trusted_text=None,
                reason_codes=receipt.reason_codes,
                receipt=receipt,
            )

        return PdfTextIntegrityResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            proposition=TRUSTED_PDF_TEXT,
            trusted_text=receipt.raw_text,
            reason_codes=("producer_owned_pdf_text_integrity_resolved",),
            receipt=receipt,
        )



def classify_original_rotated_words_with_parity_source(
    original_source_pdf_bytes: bytes,
    *,
    expected_original_source_sha256: str,
    original_page_number: int,
    original_native_word_addresses: tuple[tuple[int, int, int], ...],
    source_symbol_font_chain_shadow: bool = False,
) -> tuple[tuple[tuple[int, int, int], NativeTextIntegrityDecision], ...]:
    """Default-unwired strict native-rotation parity classification.

    The original PDF /Rotate presentation is not content-stream clipping.
    Only if TWO separately opened handles from exactly the caller's verified
    source bytes have identical *entire-page* native drawing/clip records,
    words, glyph traces, bboxlog paint ancestry, font bindings, content stream
    and optional content may a zero-rotation handle call the EXISTING clip
    classifier. No clip rule is weakened. This method is source text-integrity
    evidence only, not a producer-issued SourceVisibility receipt or any
    physical floor/material/quantity authority.

    Source word addresses are native PyMuPDF (block,line,word) identifiers,
    never inferred by label proximity. No document/source bytes are changed.
    Every mismatch raises, leaving no partial positive decision.
    """
    import hashlib

    if type(original_source_pdf_bytes) is not bytes:
        raise TypeError("original_source_pdf_bytes_required")
    if (type(expected_original_source_sha256) is not str
            or hashlib.sha256(original_source_pdf_bytes).hexdigest()
            != expected_original_source_sha256):
        raise ValueError("original_source_sha_mismatch")
    if type(original_page_number) is not int or original_page_number < 1:
        raise ValueError("valid_original_one_based_page_required")
    if type(source_symbol_font_chain_shadow) is not bool:
        raise ValueError("explicit_symbol_source_shadow_bool_required")
    if (type(original_native_word_addresses) is not tuple
            or not original_native_word_addresses
            or len(original_native_word_addresses) > 64
            or len(set(original_native_word_addresses))
               != len(original_native_word_addresses)
            or any(type(a) is not tuple or len(a) != 3
                   or any(type(v) is not int or v < 0 for v in a)
                   for a in original_native_word_addresses)):
        raise ValueError("exact_native_word_addresses_required")

    # Separate page objects and document handles guarantee that the clip,
    # font and renderer caches cannot alias across the two interpretations.
    with fitz.open(stream=original_source_pdf_bytes, filetype="pdf") as source:
        with fitz.open(stream=original_source_pdf_bytes, filetype="pdf") as normalized:
            if (original_page_number > len(source)
                    or original_page_number > len(normalized)):
                raise ValueError("original_source_page_out_of_range")
            page = source[original_page_number-1]
            zero = normalized[original_page_number-1]
            native_rotation = int(page.rotation)
            if native_rotation not in (90, 180, 270):
                raise ValueError("original_nonzero_native_rotation_required")
            zero.set_rotation(0)
            if int(zero.rotation) != 0 or int(page.rotation) != native_rotation:
                raise ValueError("source_rotation_scope_inconsistent")

            # Complete native-page source equality, including original
            # *active clip ancestry*, not merely a cropped glyph/word box.
            # The caps fail closed and are independent of the 20k raster
            # opening primitive safety cap.
            def paired_native(method, *, limit):
                a = method(page)
                b = method(zero)
                if (len(a) > limit or len(b) > limit or a != b):
                    raise ValueError("native_rotation_source_parity_unresolved")
                return a

            paired_native(lambda p: p.get_drawings(extended=True), limit=120000)
            words = paired_native(lambda p: p.get_text("words"), limit=100000)
            paired_native(lambda p: p.get_texttrace(), limit=100000)
            paired_native(lambda p: p.get_bboxlog(), limit=200000)
            paired_native(lambda p: p.get_fonts(full=True), limit=10000)
            if (bytes(page.read_contents() or b"")
                    != bytes(zero.read_contents() or b"")):
                raise ValueError("native_rotation_content_stream_conflict")
            if source.get_ocgs() != normalized.get_ocgs():
                raise ValueError("native_rotation_ocg_source_conflict")

            indexed: dict[tuple[int, int, int], list[object]] = {}
            for w in words:
                if len(w) < 8:
                    continue
                try:
                    address = (int(w[5]), int(w[6]), int(w[7]))
                except (TypeError, ValueError, OverflowError):
                    continue
                indexed.setdefault(address, []).append(w)
            out: list[tuple[tuple[int,int,int], NativeTextIntegrityDecision]] = []
            for address in original_native_word_addresses:
                candidates = indexed.get(address, ())
                if len(candidates) != 1:
                    raise ValueError("original_native_word_missing_or_ambiguous")
                w = candidates[0]
                record = {
                    "text": str(w[4]),
                    "bbox": tuple(float(n) for n in w[:4]),
                    "block_no": address[0],
                    "line_no": address[1],
                    "word_no": address[2],
                }
                opt = (
                    {"source_symbol_font_chain_shadow": True}
                    if source_symbol_font_chain_shadow else {}
                )
                original_decision = classify_native_word_integrity(
                    page, record, **opt,
                )
                candidate = classify_native_word_integrity(
                    zero, record, **opt,
                )
                # Native representation parity across two handles of the
                # SAME PDF is not independent source visibility proof. It can
                # diagnose the remaining gate, but MUST NOT turn originally
                # unresolved rotation/clip evidence into TRUSTED_PDF_TEXT.
                # Retain original source decision unmodified on both positive
                # and negative candidates. Never let zero-rotation only paint
                # state become a consumer-authority bypass.
                out.append((address, original_decision))
            return tuple(out)



__all__ = [
    "PDF_TEXT_INTEGRITY_SCHEMA_VERSION",
    "TRUSTED_PDF_TEXT",
    "TEXT_CLIPPED_BY_CLIP_REGION",
    "TEXT_CLIP_STATE_UNRESOLVED",
    "TEXT_DECODE_MISMATCH",
    "TEXT_FONT_BINDING_AMBIGUOUS",
    "TEXT_GLYPH_MAPPING_UNVERIFIED",
    "TEXT_GLYPH_UNICODE_MISMATCH",
    "TEXT_INTEGRITY_RECEIPT_MISMATCH",
    "TEXT_INTEGRITY_RECEIPT_UNAVAILABLE",
    "TEXT_LOW_CONTRAST_DEFAULT_PAGE",
    "TEXT_OCCLUDED_BY_LATER_PAINT",
    "TEXT_OPACITY_UNTRUSTED",
    "TEXT_OPTIONAL_CONTENT_OFF",
    "TEXT_OPTIONAL_CONTENT_UNRESOLVED",
    "TEXT_RENDER_MODE_UNTRUSTED",
    "TEXT_STANDARD_ENCODING_NON_ASCII_UNTRUSTED",
    "TEXT_TOUNICODE_MALFORMED",
    "TEXT_TOUNICODE_OR_KNOWN_ENCODING_REQUIRED",
    "TEXT_TRACE_AMBIGUOUS",
    "TEXT_TRACE_UNAVAILABLE",
    "TEXT_TYPE3_FONT_UNTRUSTED",
    "TEXT_UNICODE_UNTRUSTED",
    "NativeTextIntegrityDecision",
    "PdfTextIntegrityAuthority",
    "PdfTextIntegrityReceipt",
    "PdfTextIntegrityResult",
    "build_pdf_text_integrity_receipt",
    "classify_native_word_integrity",
    "classify_original_rotated_words_with_parity_source",
]
