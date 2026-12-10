"""Production-reachable Cursor CU01–CU30 raster source recognition.

Compiles existing raster primitives (wall-band faces/ends, thin annotation
strokes, line runs) into typed review receipts for perimeter, thickness,
junctions, openings and room-gap diagnosis. Never invents connecting
geometry, never resolves competing candidates by nearest/first/smallest,
and never issues FIRM, customer or frozen120 authority.

CU30 attaches a sidecar to the MAX canonical tracer
(``pb_canonical_source_trace_runtime``) without mutating wall, opening or
room candidate content.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pb_migration_contracts import stable_contract_id
from pb_raster_opening_source_primitives import (
    BAND_MAX_THICKNESS_PT,
    BAND_MIN_ASPECT,
    BAND_MIN_RUN_PT,
    LINE_THRESHOLD,
    MASS_THRESHOLD,
    MAX_PRIMITIVES,
    POCHE_MIN_PT,
    RASTER_LINE_RUN,
    RASTER_OPENING_PRIMITIVE_DETECTOR_VERSION,
    RASTER_OPENING_PRIMITIVE_SCHEMA_VERSION,
    RASTER_THIN_INK_RUN,
    RASTER_WALL_BAND_END,
    RASTER_WALL_BAND_FACE,
    THIN_RUN_MAX_THICKNESS_PT,
    THIN_RUN_MIN_PT,
    RasterOpeningSourcePrimitive,
    detect_raster_opening_source_primitives,
)

CURSOR_RASTER_RUNTIME_SCHEMA_VERSION = "1.0.0"
CURSOR_RASTER_PRODUCER = "pb_cursor_raster_source_recognition_runtime"
TASK_IDS = tuple(f"CU{i:02d}" for i in range(1, 31))

# Paper-space geometry only. Not a project, scale or BOQ value.
# Collinear / overlap floors recover existing detector constants; 2.5 pt snap
# remains a W2 join cap and is never used here to close a gap.
_COLLINEAR_PT = float(THIN_RUN_MAX_THICKNESS_PT)
_GAP_MIN_PT = float(BAND_MIN_RUN_PT)
_GAP_MAX_PT = 48.0
_SHORT_RETURN_MAX_PT = float(BAND_MAX_THICKNESS_PT) * float(BAND_MIN_ASPECT)
_PIER_MAX_PT = float(BAND_MAX_THICKNESS_PT) + float(POCHE_MIN_PT)
_GAP_ENDPOINT_PT = float(BAND_MAX_THICKNESS_PT)
_OVERLAP_PT = float(POCHE_MIN_PT)
_SKEW_RATIO = 0.35
# W2 join cap from the agent contract. Never used to close a raster gap.
_SOURCE_SNAP_PT = 2.5


@dataclass(frozen=True)
class RasterTaskReceipt:
    task_id: str
    status: str
    reason: str
    observation_count: int = 0
    competing_candidate_count: int = 0
    geometries_pdf_pts: tuple[tuple[float, float, float, float], ...] = ()
    invented_geometry: bool = False
    measurement_authorized: bool = False
    commercial_publishable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "reason": self.reason,
            "observation_count": self.observation_count,
            "competing_candidate_count": self.competing_candidate_count,
            "geometries_pdf_pts": [list(g) for g in self.geometries_pdf_pts],
            "invented_geometry": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }


def _finite_seg(geom: Sequence[float]) -> tuple[float, float, float, float] | None:
    try:
        x0, y0, x1, y1 = (float(v) for v in geom[:4])
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return None
    if math.hypot(x1 - x0, y1 - y0) <= 1e-9:
        return None
    if (x1, y1) < (x0, y0):
        x0, y0, x1, y1 = x1, y1, x0, y0
    return x0, y0, x1, y1


def _length(seg: tuple[float, float, float, float]) -> float:
    return math.hypot(seg[2] - seg[0], seg[3] - seg[1])


def _axis(seg: tuple[float, float, float, float]) -> str | None:
    dx = abs(seg[2] - seg[0])
    dy = abs(seg[3] - seg[1])
    if dx <= _COLLINEAR_PT and dy > _COLLINEAR_PT:
        return "vertical"
    if dy <= _COLLINEAR_PT and dx > _COLLINEAR_PT:
        return "horizontal"
    return None


def _of_kind(
    primitives: Sequence[RasterOpeningSourcePrimitive], kind: str,
) -> tuple[tuple[float, float, float, float], ...]:
    out: list[tuple[float, float, float, float]] = []
    for prim in primitives:
        if prim.primitive_kind != kind:
            continue
        seg = _finite_seg(prim.geometry_pt)
        if seg is not None:
            out.append(seg)
    return tuple(sorted(out))


def _collinear_gap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> tuple[float, float, float, float] | None:
    """Report the open interval between two collinear faces. Never a wall."""
    axis_a, axis_b = _axis(a), _axis(b)
    if axis_a is None or axis_a != axis_b:
        return None
    if axis_a == "horizontal":
        if abs(a[1] - b[1]) > _COLLINEAR_PT:
            return None
        left = a if a[0] <= b[0] else b
        right = b if left is a else a
        gap = right[0] - left[2]
        if _GAP_MIN_PT <= gap <= _GAP_MAX_PT:
            y = (left[1] + right[1]) / 2.0
            return (left[2], y, right[0], y)
        return None
    if abs(a[0] - b[0]) > _COLLINEAR_PT:
        return None
    top = a if a[1] <= b[1] else b
    bottom = b if top is a else a
    gap = bottom[1] - top[3]
    if _GAP_MIN_PT <= gap <= _GAP_MAX_PT:
        x = (top[0] + bottom[0]) / 2.0
        return (x, top[3], x, bottom[1])
    return None


def _gap_occupied_by_face(
    gap: tuple[float, float, float, float],
    faces: Sequence[tuple[float, float, float, float]],
) -> bool:
    """True when another collinear face occupies the open interruption interval."""
    axis = _axis(gap)
    if axis is None:
        return False
    gx0, gy0, gx1, gy1 = gap
    for face in faces:
        if _axis(face) != axis:
            continue
        if axis == "horizontal":
            if abs(face[1] - gy0) > _COLLINEAR_PT:
                continue
            lo = max(min(face[0], face[2]), min(gx0, gx1))
            hi = min(max(face[0], face[2]), max(gx0, gx1))
        else:
            if abs(face[0] - gx0) > _COLLINEAR_PT:
                continue
            lo = max(min(face[1], face[3]), min(gy0, gy1))
            hi = min(max(face[1], face[3]), max(gy0, gy1))
        if hi - lo > _COLLINEAR_PT:
            return True
    return False


def _point_on_seg(
    px: float, py: float, seg: tuple[float, float, float, float], *, tol: float,
) -> bool:
    x0, y0, x1, y1 = seg
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length <= 1e-9:
        return False
    t = ((px - x0) * dx + (py - y0) * dy) / (length * length)
    if t < -1e-6 or t > 1.0 + 1e-6:
        return False
    qx, qy = x0 + t * dx, y0 + t * dy
    return math.hypot(px - qx, py - qy) <= tol


def _hex_sha(value: Any) -> str:
    return str(value or "").strip().lower()


def _as_page_index(value: Any) -> int | None:
    if type(value) is bool:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _resolved_page_index(page: Any, page_index: Any = None) -> int:
    """Prefer an explicit index; else fitz ``page.number`` (0-based)."""
    idx = _as_page_index(page_index)
    if idx is not None:
        return idx
    idx = _as_page_index(getattr(page, "number", None))
    return 0 if idx is None else idx


def _canonical_page_tag(value: Any) -> int | None:
    raw = value
    if type(raw) is str:
        token = raw.strip()
        if token.lower().startswith("page:"):
            token = token.split(":", 1)[-1]
        raw = token
    return _as_page_index(raw)


def _word_belongs_to_page(row: Any, page_index: int) -> bool:
    """Keep untagged words. Ignore explicitly foreign-page tags.

    Extractor ``page_index`` is 0-based. Canonical ``page_id`` is 1-based.
    A tagged ``page_index`` must match exactly; a tagged ``page_id`` may be
    either the 0-based index or that index plus one.
    """
    src = _as_page_index(page_index)
    if src is None:
        return False
    if not isinstance(row, Mapping):
        return True
    if row.get("page_index") is not None:
        tagged = _as_page_index(row.get("page_index"))
        return tagged == src
    raw = row.get("page_id")
    if raw is None:
        raw = row.get("source_partition_id")
    if raw is None or raw is False:
        return True
    tagged = _canonical_page_tag(raw)
    if tagged is None:
        return True
    return tagged == src or tagged == src + 1


def _source_material_or_opening_code(
    text: Any,
    extra_codes: Sequence[str] | None = None,
) -> str | None:
    """Source finish/opening code token. Not a quantity or BOQ value."""
    token = str(text or "").strip().upper()
    if not token or any(ch.isspace() for ch in token):
        return None
    extra = {
        str(code).strip().upper()
        for code in (extra_codes or ())
        if str(code or "").strip()
    }
    if token in extra:
        return token
    if token == "EPX":
        return token
    for prefix in ("FT", "WA", "CL"):
        rest = token[len(prefix):]
        if token.startswith(prefix) and rest.isdigit() and rest:
            return token
    if token.startswith("D") and token[1:].isdigit() and 2 <= len(token) <= 4:
        return token
    return None


def _code_prefix(code: str) -> str:
    token = str(code or "").strip().upper()
    if token == "EPX":
        return "EPX"
    for prefix in ("FT", "WA", "CL"):
        if token.startswith(prefix):
            return prefix
    if token.startswith("D") and token[1:].isdigit():
        return "D"
    return token


def _word_text_box_line(
    row: Any,
) -> tuple[str, tuple[float, float, float, float], tuple[Any, Any] | None] | None:
    box = None
    text = ""
    line_key: tuple[Any, Any] | None = None
    if isinstance(row, Mapping):
        box = _row_aabb(row, "bbox") or _row_aabb(row, "bounds_pdf_pts")
        text = str(row.get("text") or row.get("word") or row.get("code") or "")
        if row.get("line_no") is not None or row.get("block_no") is not None:
            line_key = (row.get("block_no"), row.get("line_no"))
    elif isinstance(row, Sequence) and not isinstance(row, (str, bytes)):
        try:
            x0, y0, x1, y1 = (float(v) for v in row[:4])
        except (TypeError, ValueError, IndexError):
            return None
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
            return None
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        box = (x0, y0, x1, y1)
        if len(row) > 4:
            text = str(row[4] or "")
        if len(row) > 6:
            line_key = (row[5], row[6])
    if box is None:
        return None
    x0, y0, x1, y1 = box
    if x1 - x0 <= 1e-9 and y1 - y0 <= 1e-9:
        return None
    return text, (x0, y0, x1, y1), line_key


def _row_aabb(row: Mapping[str, Any], bounds_key: str) -> tuple[float, float, float, float] | None:
    """Recover an axis-aligned box from canonical bounds or polygon. No invented geometry."""
    bounds = row.get(bounds_key) if isinstance(row, Mapping) else None
    try:
        x0, y0, x1, y1 = (float(v) for v in (bounds or ())[:4])
    except (TypeError, ValueError, IndexError):
        x0 = y0 = x1 = y1 = None
    if x0 is None:
        xs: list[float] = []
        ys: list[float] = []
        for point in (row.get("polygon_pdf_pts") or ()) if isinstance(row, Mapping) else ():
            try:
                xs.append(float(point[0]))
                ys.append(float(point[1]))
            except (TypeError, ValueError, IndexError):
                continue
        if len(xs) < 2 or len(ys) < 2:
            return None
        return (min(xs), min(ys), max(xs), max(ys))
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return None
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    return (x0, y0, x1, y1)


def _unique_or_abstain_bind(
    geom: tuple[float, float, float, float],
    candidates: Sequence[Mapping[str, Any]],
    *,
    id_key: str,
    bounds_key: str = "bounds_pdf_pts",
) -> str | None:
    """Unique overlap bind. Two hits retain both and return None (ABSTAIN)."""
    mx = (geom[0] + geom[2]) / 2.0
    my = (geom[1] + geom[3]) / 2.0
    hits: list[str] = []
    for row in candidates:
        if not isinstance(row, Mapping):
            continue
        ident = str(row.get(id_key) or "")
        box = _row_aabb(row, bounds_key)
        if box is None or not ident:
            continue
        x0, y0, x1, y1 = box
        if x0 <= mx <= x1 and y0 <= my <= y1:
            hits.append(ident)
    hits = sorted(set(hits))
    if len(hits) == 1:
        return hits[0]
    return None


def _aabb_overlap_count(
    geom: tuple[float, float, float, float],
    candidates: Sequence[Any],
    *,
    bounds_key: str = "bounds_pdf_pts",
) -> int:
    mx = (geom[0] + geom[2]) / 2.0
    my = (geom[1] + geom[3]) / 2.0
    n = 0
    for row in candidates:
        if not isinstance(row, Mapping):
            continue
        box = _row_aabb(row, bounds_key)
        if box is None:
            continue
        x0, y0, x1, y1 = box
        if x0 <= mx <= x1 and y0 <= my <= y1:
            n += 1
    return n


def authenticate_raster_vector_registration(
    *,
    dpi: int | None,
    source_image_sha256: str,
    matrix_abcd: Sequence[float] | None = None,
) -> RasterTaskReceipt:
    """CU09/CU10: axis-aligned authenticated registration or ABSTAIN."""
    digest = str(source_image_sha256 or "").strip()
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest.lower()):
        return RasterTaskReceipt(
            task_id="CU09",
            status="ABSTAINED",
            reason="raster_source_image_sha256_unauthenticated",
        )
    if type(dpi) is not int or dpi <= 0:
        return RasterTaskReceipt(
            task_id="CU09",
            status="ABSTAINED",
            reason="raster_decode_dpi_unauthenticated",
        )
    if matrix_abcd is None:
        return RasterTaskReceipt(
            task_id="CU09",
            status="CANDIDATE",
            reason="raster_page_decode_dpi_identity_scale",
            observation_count=1,
        )
    try:
        a, b, c, d = (float(v) for v in matrix_abcd[:4])
    except (TypeError, ValueError, IndexError):
        return RasterTaskReceipt(
            task_id="CU09",
            status="ABSTAINED",
            reason="raster_to_vector_matrix_unreadable",
        )
    if not all(math.isfinite(v) for v in (a, b, c, d)):
        return RasterTaskReceipt(
            task_id="CU09",
            status="ABSTAINED",
            reason="raster_to_vector_matrix_non_finite",
        )
    if abs(b) > 1e-5 or abs(c) > 1e-5 or a <= 0.0 or d <= 0.0:
        return RasterTaskReceipt(
            task_id="CU10",
            status="ABSTAINED",
            reason="rotated_or_skewed_raster_registration_not_axis_aligned",
        )
    if abs(a - d) > 1e-5:
        return RasterTaskReceipt(
            task_id="CU10",
            status="ABSTAINED",
            reason="anisotropic_raster_registration_not_uniform",
        )
    return RasterTaskReceipt(
        task_id="CU09",
        status="CANDIDATE",
        reason="authenticated_axis_aligned_raster_to_vector_registration",
        observation_count=1,
    )


def registration_scale_from_authenticated_matrix(
    dpi: int,
    matrix_abcd: Sequence[float] | None,
) -> tuple[float, float] | None:
    """Map an authenticated pixmap matrix onto the existing primitive detector.

    When ``dpi`` already encodes the pixmap scale (``a == dpi/72``), the extra
    detector scale is identity. Skewed or anisotropic matrices return None.
    """
    if type(dpi) is not int or dpi <= 0:
        return None
    if matrix_abcd is None:
        return (1.0, 1.0)
    try:
        a, b, c, d = (float(v) for v in matrix_abcd[:4])
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in (a, b, c, d)):
        return None
    if abs(b) > 1e-5 or abs(c) > 1e-5 or a <= 0.0 or d <= 0.0 or abs(a - d) > 1e-5:
        return None
    px_per_pt = float(dpi) / 72.0
    if px_per_pt <= 0.0:
        return None
    sx, sy = a / px_per_pt, d / px_per_pt
    if not all(math.isfinite(v) and v > 0.0 for v in (sx, sy)):
        return None
    return (sx, sy)


def _task(
    task_id: str, status: str, reason: str, *, n: int = 0, competing: int = 0,
    geoms: tuple[tuple[float, float, float, float], ...] = (),
) -> RasterTaskReceipt:
    return RasterTaskReceipt(
        task_id=task_id,
        status=status,
        reason=reason,
        observation_count=n,
        competing_candidate_count=competing,
        geometries_pdf_pts=geoms,
    )


def compile_cursor_raster_recognition(
    primitives: Sequence[RasterOpeningSourcePrimitive],
    *,
    source_sha256: str,
    page_index: int,
    native_vector_segments: Sequence[Mapping[str, Any]] | Sequence[Sequence[float]] = (),
    native_vector_openings: Sequence[Mapping[str, Any]] = (),
    registration: RasterTaskReceipt | None = None,
    canonical_model: Mapping[str, Any] | None = None,
    max_inside_face_candidate: Mapping[str, Any] | None = None,
    max_raster_axis_segments: Sequence[Any] = (),
    source_words: Sequence[Any] = (),
    extra_codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Compile CU01–CU30 receipts from already-detected primitives.

    Detection is not measurement authority. Gaps are reported, never filled.
    """
    faces = _of_kind(primitives, RASTER_WALL_BAND_FACE)
    ends = _of_kind(primitives, RASTER_WALL_BAND_END)
    thin = _of_kind(primitives, RASTER_THIN_INK_RUN)
    lines = _of_kind(primitives, RASTER_LINE_RUN)
    vector_segs = _native_vector_segments(native_vector_segments)[:MAX_PRIMITIVES]
    max_axis = _native_vector_segments(max_raster_axis_segments)[:MAX_PRIMITIVES]
    word_boxes = _word_bboxes(source_words, page_index=page_index)
    finish_mark_typed_negatives = cursor_schedule_or_legend_code_typed_negatives(
        source_words, page_index=page_index, extra_codes=extra_codes,
    )
    native_vector_openings = tuple(
        row for row in native_vector_openings if isinstance(row, Mapping)
    )[:MAX_PRIMITIVES]
    tasks: dict[str, RasterTaskReceipt] = {}

    # CU03 — wall thickness vs annotation strokes.
    if faces and thin:
        tasks["CU03"] = _task(
            "CU03", "CANDIDATE",
            "wall_band_faces_distinct_from_thin_annotation_strokes",
            n=len(faces), geoms=faces[:8],
        )
    elif faces and not thin:
        tasks["CU03"] = _task(
            "CU03", "CANDIDATE",
            "wall_band_faces_present_no_annotation_strokes",
            n=len(faces), geoms=faces[:8],
        )
    else:
        tasks["CU03"] = _task(
            "CU03", "ABSTAINED", "insufficient_wall_band_vs_annotation_evidence",
        )

    # CU15 — double-line walls vs single-line drafting.
    paired_geoms: list[tuple[float, float, float, float]] = []
    singles_geoms: list[tuple[float, float, float, float]] = []
    for face in faces:
        axis = _axis(face)
        partner = False
        for other in faces:
            if other is face:
                continue
            if axis == "horizontal" and _axis(other) == "horizontal":
                if abs(other[1] - face[1]) <= BAND_PAIR_PT() and _overlap_1d(
                    face[0], face[2], other[0], other[2],
                ):
                    partner = True
                    break
            if axis == "vertical" and _axis(other) == "vertical":
                if abs(other[0] - face[0]) <= BAND_PAIR_PT() and _overlap_1d(
                    face[1], face[3], other[1], other[3],
                ):
                    partner = True
                    break
        if partner:
            paired_geoms.append(face)
        else:
            singles_geoms.append(face)
    paired = len(paired_geoms)
    singles = len(singles_geoms)
    if paired and singles:
        tasks["CU15"] = _task(
            "CU15", "CANDIDATE",
            "double_line_wall_bands_and_single_line_symbols_retained_separately",
            n=paired, competing=singles, geoms=tuple(paired_geoms[:12]),
        )
    elif paired:
        tasks["CU15"] = _task(
            "CU15", "CANDIDATE", "double_line_wall_bands_only",
            n=paired, geoms=tuple(paired_geoms[:12]),
        )
    else:
        tasks["CU15"] = _task(
            "CU15", "ABSTAINED", "no_paired_wall_faces_for_double_line_classification",
        )

    # CU05 / CU21 / CU25 / CU27 — interrupted faces; genuine gaps; topology only.
    gaps: list[tuple[float, float, float, float]] = []
    for i, a in enumerate(faces):
        for b in faces[i + 1:]:
            gap = _collinear_gap(a, b)
            if gap is not None and not _gap_occupied_by_face(gap, faces):
                gaps.append(gap)
    gaps = sorted(set(gaps))
    vector_opening_hits = 0
    for gap in gaps:
        mx, my = (gap[0] + gap[2]) / 2.0, (gap[1] + gap[3]) / 2.0
        for opening in native_vector_openings:
            if not isinstance(opening, Mapping):
                continue
            box = _row_aabb(opening, "bounds_pdf_pts")
            if box is None:
                continue
            x0, y0, x1, y1 = box
            if x0 <= mx <= x1 and y0 <= my <= y1:
                vector_opening_hits += 1
                break
    damaged = [
        g for g in gaps
        if not any(
            _point_on_seg(g[0], g[1], ln, tol=_COLLINEAR_PT)
            or _point_on_seg(g[2], g[3], ln, tol=_COLLINEAR_PT)
            for ln in lines + thin
        )
    ]
    genuine = [g for g in gaps if g not in damaged]
    tasks["CU05"] = (
        _task(
            "CU05", "CANDIDATE",
            "interrupted_raster_faces_reported_without_invented_connectors",
            n=len(gaps), geoms=tuple(gaps[:12]),
        )
        if gaps else
        _task("CU05", "ABSTAINED", "no_collinear_raster_face_interruptions")
    )
    tasks["CU21"] = (
        _task(
            "CU21", "CANDIDATE", "raster_doorway_interruptions_topology_only",
            n=len(genuine), geoms=tuple(genuine[:12]),
        )
        if genuine else
        _task("CU21", "ABSTAINED", "no_source_backed_raster_doorway_interruptions")
    )
    tasks["CU25"] = (
        _task(
            "CU25", "CANDIDATE",
            "damaged_or_incomplete_raster_ink_retained_not_promoted_to_opening",
            n=len(damaged), geoms=tuple(damaged[:8]),
        )
        if damaged else
        _task(
            "CU25", "CANDIDATE",
            "no_damaged_raster_ink_masquerading_as_openings", n=0,
        )
    )
    tasks["CU27"] = (
        _task(
            "CU27", "CANDIDATE",
            "authenticated_raster_doorway_evidence_for_topology_only_closures",
            n=len(genuine), geoms=tuple(genuine[:12]),
        )
        if genuine else
        _task("CU27", "ABSTAINED", "no_topology_only_raster_doorway_evidence")
    )

    # CU08 — native vector openings/segments win over raster background.
    segment_gap_hits = 0
    for gap in gaps:
        if any(_overlap_gap(vseg, gap) for vseg in vector_segs):
            segment_gap_hits += 1
    overlay_hits = vector_opening_hits + segment_gap_hits
    if overlay_hits:
        tasks["CU08"] = _task(
            "CU08", "CANDIDATE",
            "native_vector_opening_evidence_preserved_over_raster_background",
            n=overlay_hits,
        )
    elif native_vector_openings or vector_segs:
        tasks["CU08"] = _task(
            "CU08", "CANDIDATE",
            "native_vector_overlay_present_without_raster_gap_overlap",
            n=len(native_vector_openings) + len(vector_segs),
        )
    else:
        tasks["CU08"] = _task(
            "CU08", "ABSTAINED", "no_native_vector_opening_evidence_on_page",
        )
    overlay_geoms: list[tuple[float, float, float, float]] = []
    for gap in gaps:
        mx, my = (gap[0] + gap[2]) / 2.0, (gap[1] + gap[3]) / 2.0
        opening_hit = False
        for opening in native_vector_openings:
            box = _row_aabb(opening, "bounds_pdf_pts")
            if box is None:
                continue
            x0, y0, x1, y1 = box
            if x0 <= mx <= x1 and y0 <= my <= y1:
                opening_hit = True
                break
        if opening_hit or any(_overlap_gap(vseg, gap) for vseg in vector_segs):
            overlay_geoms.append(gap)
    if not overlay_geoms:
        overlay_geoms = list(vector_segs[:512])

    # CU01 / CU18 — perimeter *evidence* only. MAX owns selection
    # (``trace_source_raster_inside_face_candidate``). Cursor never picks a ring.
    perimeter_faces = tuple(f for f in faces if _length(f) >= 20.0)
    rings = _bounding_ring_candidates(perimeter_faces)
    max_face = max_inside_face_candidate if isinstance(max_inside_face_candidate, Mapping) else None
    max_status = str((max_face or {}).get("status") or "")
    max_reason = str((max_face or {}).get("reason") or "")
    max_poly = (
        _closed_polygon_edges((max_face or {}).get("polygon_pdf_pts"))
        if max_face else ()
    )
    max_identity_ok = _max_inside_face_identity_matches(
        max_face, source_sha256=source_sha256, page_index=page_index,
    )
    if len(rings) > 1:
        tasks["CU18"] = _task(
            "CU18", "ABSTAINED",
            "competing_raster_perimeters_retained_for_max_not_resolved_by_nearest",
            competing=len(rings),
        )
    elif len(rings) == 1:
        tasks["CU18"] = _task(
            "CU18", "CANDIDATE",
            "single_raster_perimeter_evidence_cluster_not_a_selection",
            n=1, geoms=rings[0],
        )
    else:
        tasks["CU18"] = _task(
            "CU18", "ABSTAINED", "no_independent_perimeter_evidence_cluster",
        )
    if max_face and not max_identity_ok:
        tasks["CU01"] = _task(
            "CU01", "ABSTAINED",
            "max_inside_face_boundary_evidence_identity_mismatch",
        )
    elif max_face and max_status.upper() in {"CANDIDATE", "UNVERIFIED"} and len(rings) <= 1:
        tasks["CU01"] = _task(
            "CU01", "CANDIDATE",
            "max_inside_face_corroborated_as_raster_evidence_not_selection",
            n=len(perimeter_faces),
            geoms=rings[0] if rings else max_poly,
        )
    elif max_face and "compet" in max_reason.lower():
        tasks["CU01"] = _task(
            "CU01", "ABSTAINED",
            "max_inside_face_competing_regions_cursor_does_not_select",
            competing=int(max_face.get("competing_candidate_count") or 0),
        )
    elif max_face:
        tasks["CU01"] = _task(
            "CU01", "ABSTAINED",
            f"max_inside_face_not_unique:{max_reason or max_status}",
        )
    else:
        tasks["CU01"] = _task(
            "CU01", "ABSTAINED",
            "perimeter_selection_owned_by_max_no_candidate_supplied",
            n=len(perimeter_faces), competing=len(rings),
        )

    # CU02 / CU11 — wall-face recognition / missing internals.
    if faces and max_axis:
        tasks["CU02"] = _task(
            "CU02", "CANDIDATE",
            "max_raster_axis_segments_corroborated_as_face_evidence_not_wall_authority",
            n=len(faces), geoms=faces[:12],
        )
    elif faces:
        tasks["CU02"] = _task(
            "CU02", "CANDIDATE", "raster_wall_band_faces_recognised",
            n=len(faces), geoms=faces[:12],
        )
    else:
        tasks["CU02"] = _task("CU02", "ABSTAINED", "no_raster_wall_band_faces")
    internal_short = tuple(
        f for f in faces if _SHORT_RETURN_MAX_PT < _length(f) < 80.0
    )
    tasks["CU11"] = (
        _task(
            "CU11", "CANDIDATE",
            "internal_raster_wall_segments_retained_as_candidates",
            n=len(internal_short), geoms=internal_short[:12],
        )
        if internal_short else
        _task("CU11", "ABSTAINED", "no_internal_raster_wall_segments")
    )

    # CU04 / CU16 — short returns and isolated piers (band ends, not invented).
    short_returns = tuple(f for f in faces if _length(f) <= _SHORT_RETURN_MAX_PT)
    piers = tuple(e for e in ends if _length(e) <= _PIER_MAX_PT)
    tasks["CU04"] = (
        _task(
            "CU04", "CANDIDATE", "short_structural_wall_returns_recognised",
            n=len(short_returns), geoms=short_returns[:12],
        )
        if short_returns else
        _task("CU04", "ABSTAINED", "no_short_raster_wall_returns")
    )
    tasks["CU16"] = (
        _task(
            "CU16", "CANDIDATE", "isolated_raster_piers_from_band_ends",
            n=len(piers), geoms=piers[:12],
        )
        if piers else
        _task("CU16", "ABSTAINED", "no_isolated_raster_piers")
    )

    # CU06 — compression artefacts and text-overlapping thin ink: typed negatives.
    short_artefacts = tuple(t for t in thin if _length(t) < THIN_RUN_MIN_PT)
    text_artefacts = tuple(
        t for t in thin if any(_midpoint_in_bbox(t, box) for box in word_boxes)
    )
    artefact_like = tuple(sorted(set(short_artefacts + text_artefacts)))
    if text_artefacts:
        tasks["CU06"] = _task(
            "CU06", "CANDIDATE",
            "thin_runs_overlapping_source_words_held_as_annotation_not_walls",
            n=len(artefact_like), geoms=artefact_like[:8],
        )
    elif short_artefacts:
        tasks["CU06"] = _task(
            "CU06", "CANDIDATE",
            "short_thin_runs_held_as_possible_compression_artefacts_not_walls",
            n=len(short_artefacts), geoms=short_artefacts[:8],
        )
    else:
        tasks["CU06"] = _task(
            "CU06", "CANDIDATE",
            "no_short_thin_runs_confused_with_structural_ink", n=0,
        )

    # CU07 — overlapping raster tiles: coincident faces with distinct geometry.
    overlaps = _coincident_face_pairs(faces)
    tasks["CU07"] = (
        _task(
            "CU07", "CANDIDATE",
            "overlapping_raster_tile_faces_retained_without_silent_merge",
            n=len(overlaps), competing=len(overlaps),
        )
        if overlaps else
        _task("CU07", "ABSTAINED", "no_overlapping_raster_tile_faces")
    )

    # CU09 / CU10 — registration.
    reg = registration or _task(
        "CU09", "ABSTAINED", "raster_to_vector_registration_not_supplied",
    )
    tasks["CU09"] = (
        reg if reg.task_id == "CU09"
        else _task("CU09", "ABSTAINED", "registration_receipt_not_cu09")
    )
    if reg.task_id == "CU10":
        tasks["CU10"] = reg
    elif reg.status == "CANDIDATE":
        tasks["CU10"] = _task(
            "CU10", "CANDIDATE", "axis_aligned_registration_no_skew_detected",
        )
    else:
        tasks["CU10"] = _task(
            "CU10", "ABSTAINED", "rotated_or_skewed_drawings_not_authenticated",
        )

    # CU12 / CU13 — T-junctions and corners from actual intersecting faces.
    t_hits, corners = _junctions(faces)
    tasks["CU12"] = (
        _task(
            "CU12", "CANDIDATE",
            "t_junctions_from_intersecting_internal_and_external_faces",
            n=len(t_hits), geoms=tuple(t_hits[:12]),
        )
        if t_hits else
        _task("CU12", "ABSTAINED", "no_source_t_junctions_from_raster_faces")
    )
    tasks["CU13"] = (
        _task(
            "CU13", "CANDIDATE",
            "corner_junctions_from_actual_intersecting_wall_faces",
            n=len(corners), geoms=tuple(corners[:12]),
        )
        if corners else
        _task("CU13", "ABSTAINED", "no_source_corner_junctions")
    )

    # CU14 — thickness change: paired-face spacing steps.
    spacings = _pair_spacings(faces)
    distinct = {round(s, 1) for s in spacings}
    tasks["CU14"] = (
        _task(
            "CU14", "CANDIDATE",
            "structural_wall_thickness_steps_from_paired_faces",
            n=len(distinct), competing=len(distinct),
        )
        if len(distinct) >= 2 else
        _task("CU14", "ABSTAINED", "no_authenticated_thickness_step")
    )

    # CU17 — irregular/angled: non-axis faces abstain rather than orthogonalise.
    angled = tuple(f for f in faces if _axis(f) is None)
    tasks["CU17"] = (
        _task(
            "CU17", "CANDIDATE",
            "angled_raster_wall_boundaries_retained_not_orthogonalised",
            n=len(angled), geoms=angled[:8],
        )
        if angled else
        _task(
            "CU17", "ABSTAINED",
            "no_angled_raster_faces_axis_aligned_only",
        )
    )

    # CU19 / CU20 / CU28 — discontinuities and unresolved segments.
    unresolved = tuple(
        f for f in faces
        if not any(_collinear_gap(f, o) or o is f for o in faces)
        and _length(f) < 40.0
    )
    tasks["CU19"] = (
        _task(
            "CU19", "CANDIDATE", "raster_structural_coverage_discontinuities",
            n=len(gaps) + len(unresolved),
            geoms=tuple(unresolved[:8]) + tuple(gaps[:8]),
        )
        if gaps or unresolved else
        _task("CU19", "ABSTAINED", "no_raster_coverage_discontinuity")
    )
    tasks["CU20"] = _task(
        "CU20", "CANDIDATE" if (unresolved or gaps) else "ABSTAINED",
        "source_backed_unresolved_raster_wall_segment_report",
        n=len(unresolved) + len(gaps),
        geoms=tuple(unresolved[:8]) + tuple(gaps[:8]),
    )
    tasks["CU28"] = (
        _task(
            "CU28", "CANDIDATE", "unresolved_raster_room_perimeter_gaps",
            n=len(gaps), geoms=tuple(gaps[:12]),
        )
        if gaps else
        _task("CU28", "ABSTAINED", "no_raster_room_perimeter_gaps")
    )

    # CU22 — window frames: thin/line runs crossing a wall band without a doorway gap.
    window_like = tuple(
        ln for ln in lines + thin
        if any(
            _point_on_seg(
                (ln[0] + ln[2]) / 2.0, (ln[1] + ln[3]) / 2.0, face, tol=_COLLINEAR_PT * 2,
            )
            for face in faces
        )
        and not any(_overlap_gap(ln, g) for g in genuine)
        and not any(_midpoint_in_bbox(ln, box) for box in word_boxes)
    )
    tasks["CU22"] = (
        _task(
            "CU22", "CANDIDATE",
            "window_frame_linework_within_raster_structural_walls",
            n=len(window_like), geoms=window_like[:8],
        )
        if window_like else
        _task("CU22", "ABSTAINED", "no_window_frame_linework_in_raster_walls")
    )

    # CU23 — door-leaf / swing-arc: thin runs that actually meet a gap endpoint.
    swing = tuple(
        t for t in thin
        if any(_near_gap_endpoint(t, g) for g in genuine)
        and not any(_overlap_gap(t, g) for g in genuine)
        and not any(_midpoint_in_bbox(t, box) for box in word_boxes)
    )
    tasks["CU23"] = (
        _task(
            "CU23", "CANDIDATE",
            "raster_door_leaf_or_swing_arc_thin_ink_near_gaps",
            n=len(swing), geoms=swing[:8],
        )
        if swing else
        _task("CU23", "ABSTAINED", "no_raster_swing_or_leaf_evidence")
    )

    # CU24 — sliding tracks / cavity pockets: parallel thin runs beside a gap.
    sliders = tuple(
        run for run in _slider_tracks(thin + lines, genuine)
        if not any(_midpoint_in_bbox(run, box) for box in word_boxes)
    )
    tasks["CU24"] = (
        _task(
            "CU24", "CANDIDATE",
            "sliding_door_tracks_or_cavity_pockets_from_parallel_thin_runs",
            n=len(sliders), geoms=tuple(sliders[:8]),
        )
        if sliders else
        _task("CU24", "ABSTAINED", "no_slider_track_or_pocket_evidence")
    )

    # CU26 — adjacent openings around shared piers.
    shared = _gaps_sharing_pier(genuine, piers)
    tasks["CU26"] = (
        _task(
            "CU26", "CANDIDATE",
            "adjacent_opening_evidence_around_shared_structural_piers",
            n=len(shared), geoms=tuple(shared[:8]),
        )
        if shared else
        _task("CU26", "ABSTAINED", "no_shared_pier_adjacent_openings")
    )

    # CU29 — retention across styles: both poche faces and line-run styles kept.
    styles = sum(1 for group in (faces, thin, lines) if group)
    tasks["CU29"] = (
        _task(
            "CU29", "CANDIDATE",
            "raster_wall_and_opening_evidence_retained_across_drawing_styles",
            n=styles,
        )
        if styles >= 2 else
        _task("CU29", "ABSTAINED", "single_raster_style_only")
    )

    plan_sheet_finish_marks = [
        dict(row)
        for row in cursor_plan_sheet_material_code_occurrences(
            source_words, finish_mark_typed_negatives, extra_codes=extra_codes,
        )
    ]
    plan_sheet_finish_code_counts = cursor_plan_sheet_finish_code_counts(
        plan_sheet_finish_marks,
    )

    # CU30 — MAX canonical tracer sidecar; never mutates candidate content.
    handoff = _max_canonical_handoff(
        tasks, canonical_model=canonical_model, faces=faces, gaps=tuple(gaps),
        source_sha256=source_sha256, page_index=page_index,
        thin=thin, lines=lines,
        thickness_spacings_pt=tuple(sorted({round(s, 1) for s in spacings})),
        max_inside_face_candidate=max_face,
        single_line_symbol_pdf_pts=tuple(singles_geoms[:12]),
        finish_mark_typed_negatives=finish_mark_typed_negatives,
        plan_sheet_finish_marks=plan_sheet_finish_marks,
        registration=registration,
    )
    strips = cursor_title_strip_room_name_receipts(
        source_words, negatives=finish_mark_typed_negatives,
    )
    section = dict(handoff.get("open_plan_section_evidence") or {})
    section["title_strip_room_name_receipts"] = [dict(row) for row in strips]
    section["title_strip_room_names"] = sorted({
        str(row.get("text") or "")
        for row in strips
        if str(row.get("text") or "").strip()
    })
    labels = cursor_plan_sheet_room_label_receipts(
        source_words, negatives=finish_mark_typed_negatives,
    )
    section["label_rows"] = [dict(row) for row in labels]
    mm_tokens = cursor_plan_sheet_mm_dimension_tokens(
        source_words, negatives=finish_mark_typed_negatives,
    )
    section["plan_sheet_mm_dimension_tokens"] = [dict(row) for row in mm_tokens]
    same_block = cursor_same_native_block_dimension_tokens(
        source_words, labels, negatives=finish_mark_typed_negatives,
    )
    section["same_native_block_dimension_tokens"] = [dict(row) for row in same_block]
    false_walls = cursor_false_internal_wall_assumption_faces(
        singles_geoms, labels, paired_faces=paired_geoms,
    )
    section["false_internal_wall_assumption_faces"] = [
        dict(row) for row in false_walls
    ]
    section["implies_partition_wall"] = False
    gap_rows = cursor_section_transition_gaps_are_not_walls(gaps)
    section["section_transition_gaps_pdf_pts"] = list(
        gap_rows.get("section_transition_gaps_pdf_pts") or ()
    )
    section["splits_parent_room"] = False
    parent_box = cursor_parent_box_from_open_plan_section_labels(labels)
    section["label_parent_box_pages"] = [
        dict(row) for row in (parent_box.get("pages") or ())
        if isinstance(row, Mapping)
    ]
    section["parent_box_is_wall"] = False
    label_tokens = [
        str(row.get("text") or "").strip()
        for row in labels
        if str(row.get("text") or "").strip()
    ]
    section["same_native_block_label_code_pairs"] = [
        dict(row)
        for row in cursor_same_native_block_room_label_and_code_pairs(
            source_words,
            finish_mark_typed_negatives,
            room_label_tokens=label_tokens,
        )
    ]
    section["annotation_thin_runs_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "annotation_thin_run",
            "wall_authority": False,
            "implies_partition_wall": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in artefact_like[:512]
    ]
    section["overlapping_raster_tile_faces_pdf_pts"] = [
        {
            "bbox_a": list(pair[0]),
            "bbox_b": list(pair[1]),
            "merged": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for pair in overlaps[:256]
    ]
    section["native_vector_overlay_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "native_vector_overlay",
            "raster_background_filled": False,
            "filled": False,
            "wall_authority": False,
            "kind_authorized": False,
            "implies_partition_wall": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in overlay_geoms[:512]
    ]
    rec = dict(reg.to_dict()) if hasattr(reg, "to_dict") else {}
    rec["scale_authority"] = False
    rec["skip_unique_bind"] = False
    rec["unique_floor_mark_bind_allowed"] = False
    rec["wall_authority"] = False
    rec["page_scale_calibration"] = False
    rec["measurement_authorized"] = False
    rec["commercial_publishable"] = False
    section["raster_vector_registration_receipts"] = [rec]
    section["section_registration_handoffs"] = [
        {
            "support_page_index": _as_page_index(page_index),
            "target_page_index": None,
            "registration": rec,
            "mutates_canonical_walls_openings_rooms": False,
            "section_polygon_invented": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "page_scale_calibration": False,
            "scale_authority": False,
            "wall_authority": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["max_inside_face_candidates"] = (
        [
            {
                **dict(max_face),
                "skip_unique_bind": False,
                "unique_floor_mark_bind_allowed": False,
                "pick_winner": False,
                "use_figured_box_as_room_polygon": False,
                "section_polygon_invented": False,
                "wall_authority": False,
                "mutates_canonical_walls_openings_rooms": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        ]
        if isinstance(max_face, Mapping)
        else []
    )
    section["raster_wall_band_faces_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_wall_band_face",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in faces[:256]
    ] + [
        {
            "bbox": list(geom),
            "kind": "max_raster_axis_segment",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in max_axis[:256]
    ]
    section["wall_vs_annotation_receipts"] = [
        {
            "wall_band_present": bool(faces),
            "annotation_stroke_present": bool(thin),
            "distinct_stroke_classes": bool(faces and thin),
            "thickness_authority": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_short_returns_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_short_return",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "invented_connector": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in short_returns[:256]
    ]
    section["raster_interrupted_faces_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_interrupted_face",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "invented_connector": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in gaps[:256]
    ]
    section["raster_genuine_wall_gaps_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_genuine_wall_gap",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "invented_connector": False,
            "filled": False,
            "kind_authorized": False,
            "opening_authorized": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in genuine[:256]
    ]
    _primitive_count = len(faces) + len(ends) + len(thin) + len(lines)
    _budget_exceeded = _primitive_count >= MAX_PRIMITIVES
    section["raster_budget_receipts"] = [
        {
            "kind": "raster_primitive_budget",
            "primitive_count": min(_primitive_count, MAX_PRIMITIVES),
            "exceeded": _budget_exceeded,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["protected_quantity_retention_receipts"] = [
        {
            "kind": "protected_quantity_retention",
            "mutates_signed_customer": False,
            "mutates_protected_quantities": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_max_handoff_receipts"] = [
        {
            "kind": "raster_max_handoff",
            "merge_authorized": False,
            "mutates_canonical_walls_openings_rooms": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_colour_receipts"] = [
        {
            "kind": "raster_poche_colour" if faces else "raster_fill_colour",
            "finish_authority": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "issue_section_quantity_from_hatch": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_snap_receipts"] = [
        {
            "kind": "raster_source_snap",
            "used_as_join": False,
            "invented_connector": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_non_wall_loop_receipts"] = [
        {
            "kind": "raster_non_wall_enclosed_loop",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "pick_winner": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_one_hop_receipts"] = [
        {
            "kind": "raster_one_hop_connectivity",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "invented_connector": False,
            "used_as_join": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_ranking_receipts"] = [
        {
            "kind": "raster_evidence_ranking",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "pick_winner": False,
            "hosted_opening_authorized": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_opening_host_receipts"] = [
        {
            "kind": "raster_opening_host_candidate",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "ambiguous_host": True,
            "hosted_opening_authorized": False,
            "pick_winner": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_assumed_receipts"] = [
        {
            "kind": "raster_assumed_or_empty_detector",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "pick_winner": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_title_block_scale_receipts"] = [
        {
            "kind": "raster_title_block_scale_text",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "page_scale_calibration": False,
            "scale_authority": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_competing_scale_receipts"] = [
        {
            "kind": "raster_competing_scale_resolver",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "page_scale_calibration": False,
            "scale_authority": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_hosted_opening_receipts"] = [
        {
            "kind": "raster_hosted_opening_geometry",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "hosted_opening_authorized": False,
            "diagnostic_only": True,
            "unwired": True,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_canonical_translation_receipts"] = [
        {
            "kind": "raster_canonical_translation",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "takeoff_eligible": False,
            "deduction_authority": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_gold_receipts"] = [
        {
            "kind": "raster_gold_or_expected",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "prediction_input": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_tie_break_receipts"] = [
        {
            "kind": "raster_nearest_first_smallest_tie",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "pick_winner": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_wall_candidate_status_receipts"] = [
        {
            "kind": "raster_wall_candidate_status",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_filename_receipts"] = [
        {
            "kind": "raster_filename_or_project_name",
            "prediction_input": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_detection_receipts"] = [
        {
            "kind": "raster_detection_not_authority",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_ai_output_receipts"] = [
        {
            "kind": "raster_ai_output",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_abstain_receipts"] = [
        {
            "kind": "raster_unknown_or_ambiguous",
            "abstain": True,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_room_face_receipts"] = [
        {
            "kind": "raster_room_face_candidate",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_shadow_topology_receipts"] = [
        {
            "kind": "raster_shadow_topology",
            "shadow_only": True,
            "takeoff_eligible": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_second_vocabulary_receipts"] = [
        {
            "kind": "raster_second_vocabulary",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_retained_candidate_receipts"] = [
        {
            "kind": "raster_retained_candidate",
            "pick_winner": False,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_second_schema_receipts"] = [
        {
            "kind": "raster_second_quantity_schema",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_evidence_contract_receipts"] = [
        {
            "kind": "raster_evidence_contract",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_second_graph_receipts"] = [
        {
            "kind": "raster_second_canonical_graph",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_source_identity_receipts"] = [
        {
            "kind": "raster_source_identity",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_wall_over_opening_receipts"] = [
        {
            "kind": "raster_wall_over_opening",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "full_height_void": False,
            "full_height_wall": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_primitive_provenance_receipts"] = [
        {
            "kind": "raster_primitive_provenance",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_endpoint_id_receipts"] = [
        {
            "kind": "raster_endpoint_only_id",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_negative_retention_receipts"] = [
        {
            "kind": "raster_negative_retention",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_proximity_bind_receipts"] = [
        {
            "kind": "raster_proximity_envelope_bind",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "hosted_opening_authorized": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_typical_default_receipts"] = [
        {
            "kind": "raster_typical_or_default",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "scale_authority": False,
            "height_authority": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_gap_arc_tag_receipts"] = [
        {
            "kind": "raster_gap_arc_or_tag",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "hosted_opening_authorized": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_threshold_tune_receipts"] = [
        {
            "kind": "raster_threshold_tune",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_commercial_row_receipts"] = [
        {
            "kind": "raster_commercial_row",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "takeoff_eligible": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_live_prediction_receipts"] = [
        {
            "kind": "raster_live_prediction",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "live_prediction_changed": False,
        }
    ]
    section["raster_furniture_loop_receipts"] = [
        {
            "kind": "raster_furniture_loop",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
        }
    ]
    section["raster_extract_pdf_receipts"] = [
        {
            "kind": "raster_extract_pdf",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "takeoff_eligible": False,
            "commercial_publishable": False,
        }
    ]
    section["raster_table_role_receipts"] = [
        {
            "kind": "raster_table_role",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
        }
    ]
    section["raster_grid_role_receipts"] = [
        {
            "kind": "raster_grid_role",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
        }
    ]
    section["raster_glazing_role_receipts"] = [
        {
            "kind": "raster_glazing_role",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
        }
    ]
    section["raster_gap_width_receipts"] = [
        {
            "kind": "raster_geometric_gap_width",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "scale_authority": False,
            "hosted_opening_authorized": False,
        }
    ]
    section["raster_dimension_role_receipts"] = [
        {
            "kind": "raster_dimension_role",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "scale_authority": False,
        }
    ]
    section["raster_hatch_tick_receipts"] = [
        {
            "kind": "raster_hatch_tick",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "issue_section_quantity_from_hatch": False,
        }
    ]
    section["raster_count_area_default_receipts"] = [
        {
            "kind": "raster_count_area_default",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_one_number_callout_receipts"] = [
        {
            "kind": "raster_one_number_callout",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "hosted_opening_authorized": False,
            "takeoff_eligible": False,
            "two_axis_opening": False,
        }
    ]
    section["raster_user_approved_height_receipts"] = [
        {
            "kind": "raster_user_approved_assumed_height",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "height_authority": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_signed_output_receipts"] = [
        {
            "kind": "raster_signed_output_bytes",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "mutates_signed_customer": False,
            "signed_bytes_identical": True,
            "takeoff_eligible": False,
        }
    ]
    section["raster_truth_separation_receipts"] = [
        {
            "kind": "raster_truth_separation",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "mutates_protected_quantities": False,
            "benchmark_defining_in_same_change": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unnamed_default_height_receipts"] = [
        {
            "kind": "raster_unnamed_default_height",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "height_authority": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_scorer_tolerance_receipts"] = [
        {
            "kind": "raster_scorer_tolerance",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_development_score_receipts"] = [
        {
            "kind": "raster_development_score",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_benchmark_mapping_receipts"] = [
        {
            "kind": "raster_benchmark_mapping",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_shared_segment_receipts"] = [
        {
            "kind": "raster_shared_source_segments",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_length_discard_receipts"] = [
        {
            "kind": "raster_length_not_discard",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_owned_height_receipts"] = [
        {
            "kind": "raster_owned_height_required",
            "wall_authority": False,
            "height_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_one_sided_host_receipts"] = [
        {
            "kind": "raster_one_sided_adjacency",
            "wall_authority": False,
            "hosted_opening_authorized": False,
            "ambiguous_host": True,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_orientation_conflict_receipts"] = [
        {
            "kind": "raster_orientation_conflict",
            "wall_authority": False,
            "hosted_opening_authorized": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_missing_jamb_receipts"] = [
        {
            "kind": "raster_missing_jamb",
            "wall_authority": False,
            "hosted_opening_authorized": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_invalid_centerline_receipts"] = [
        {
            "kind": "raster_invalid_centerline",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_identity_mismatch_receipts"] = [
        {
            "kind": "raster_identity_mismatch",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_measurement_input_abstain_receipts"] = [
        {
            "kind": "raster_measurement_input_abstain",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_physical_existence_atom_receipts"] = [
        {
            "kind": "raster_physical_existence_atom",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_tiny_loop_receipts"] = [
        {
            "kind": "raster_tiny_or_untraceable_loop",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unsafe_viewport_receipts"] = [
        {
            "kind": "raster_unsafe_viewport",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_junction_review_receipts"] = [
        {
            "kind": "raster_junction_review",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_dashed_layer_receipts"] = [
        {
            "kind": "raster_dashed_or_layer_metadata",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_scale_binding_receipts"] = [
        {
            "kind": "raster_scale_binding_unfirm",
            "wall_authority": False,
            "existence_authority": False,
            "scale_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_dangling_end_receipts"] = [
        {
            "kind": "raster_unpaired_dangling_end",
            "wall_authority": False,
            "existence_authority": False,
            "hosted_opening_authorized": False,
            "ambiguous_host": True,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_stale_conflict_receipts"] = [
        {
            "kind": "raster_stale_or_conflicting",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_typical_door_width_receipts"] = [
        {
            "kind": "raster_typical_door_width",
            "wall_authority": False,
            "existence_authority": False,
            "scale_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_generic_figured_dimension_receipts"] = [
        {
            "kind": "raster_generic_figured_dimension",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_l_corner_endpoint_receipts"] = [
        {
            "kind": "raster_l_corner_or_endpoint",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_two_wall_host_receipts"] = [
        {
            "kind": "raster_two_wall_host",
            "wall_authority": False,
            "existence_authority": False,
            "hosted_opening_authorized": False,
            "ambiguous_host": True,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_graphic_scale_bar_receipts"] = [
        {
            "kind": "raster_graphic_scale_bar",
            "wall_authority": False,
            "existence_authority": False,
            "scale_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_cid_decoded_label_receipts"] = [
        {
            "kind": "raster_cid_decoded_label",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_derived_viewport_receipts"] = [
        {
            "kind": "raster_derived_viewport",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_non_representative_wall_receipts"] = [
        {
            "kind": "raster_non_representative_wall",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_entity_status_disagreement_receipts"] = [
        {
            "kind": "raster_entity_status_disagreement",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_shadow_graph_receipts"] = [
        {
            "kind": "raster_shadow_graph",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_rejected_crossing_receipts"] = [
        {
            "kind": "raster_rejected_crossing",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unresolved_junction_receipts"] = [
        {
            "kind": "raster_unresolved_junction",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_default_ceiling_height_receipts"] = [
        {
            "kind": "raster_default_ceiling_height",
            "wall_authority": False,
            "existence_authority": False,
            "height_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_jobhub_blocked_row_receipts"] = [
        {
            "kind": "raster_jobhub_blocked_row",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_text_frame_receipts"] = [
        {
            "kind": "raster_text_frame",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_cross_project_authority_receipts"] = [
        {
            "kind": "raster_cross_project_authority",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_stale_signed_receipts"] = [
        {
            "kind": "raster_stale_signed_receipt",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "mutates_signed_customer": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_silent_identity_conflict_receipts"] = [
        {
            "kind": "raster_silent_identity_conflict",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_partial_opening_universe_receipts"] = [
        {
            "kind": "raster_partial_opening_universe",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "count_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_commit_receipt_bypass_receipts"] = [
        {
            "kind": "raster_commit_receipt_bypass",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "verification_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_duplicated_nested_json_receipts"] = [
        {
            "kind": "raster_duplicated_nested_json",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "parse_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_hosted_opening_wall_binding_receipts"] = [
        {
            "kind": "raster_hosted_opening_wall_binding",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "host_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_ranking_corroborated_receipts"] = [
        {
            "kind": "raster_ranking_corroborated",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "ranking_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_default_two_point_eight_receipts"] = [
        {
            "kind": "raster_default_two_point_eight",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "height_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w10_takeoff_eligible_receipts"] = [
        {
            "kind": "raster_w10_takeoff_eligible",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "deduction_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unproven_opening_kind_receipts"] = [
        {
            "kind": "raster_unproven_opening_kind",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "kind_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unpublished_source_room_face_receipts"] = [
        {
            "kind": "raster_unpublished_source_room_face",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "finish_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_missing_host_receipts"] = [
        {
            "kind": "raster_missing_host",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "host_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unproven_frame_receipts"] = [
        {
            "kind": "raster_unproven_frame",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "frame_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_elevation_frame_area_receipts"] = [
        {
            "kind": "raster_elevation_frame_area",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "area_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_diagnostic_substage_receipts"] = [
        {
            "kind": "raster_diagnostic_substage",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "score_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unpublished_room_outline_receipts"] = [
        {
            "kind": "raster_unpublished_room_outline",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "finish_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_assumed_external_door_height_receipts"] = [
        {
            "kind": "raster_assumed_external_door_height",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "height_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_candidate_topology_receipts"] = [
        {
            "kind": "raster_candidate_topology",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "topology_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unpublished_finish_definition_receipts"] = [
        {
            "kind": "raster_unpublished_finish_definition",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "occurrence_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_incomplete_schedule_receipts"] = [
        {
            "kind": "raster_incomplete_schedule",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "count_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_undocumented_raked_pitch_receipts"] = [
        {
            "kind": "raster_undocumented_raked_pitch",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "pitch_authority": False,
            "height_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_ceiling_without_independent_frame_receipts"] = [
        {
            "kind": "raster_ceiling_without_independent_frame",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "independent_frame_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_fill_without_void_receipts"] = [
        {
            "kind": "raster_fill_without_void",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "fill_authority": False,
            "void_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_schedule_type_without_opening_receipts"] = [
        {
            "kind": "raster_schedule_type_without_opening",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "type_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_competing_cross_sheet_registration_receipts"] = [
        {
            "kind": "raster_competing_cross_sheet_registration",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "registration_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unordered_width_height_receipts"] = [
        {
            "kind": "raster_unordered_width_height",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "axis_order_authority": False,
            "two_axis_opening": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_plain_floor_area_receipts"] = [
        {
            "kind": "raster_plain_floor_area",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "finish_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w5_floor_area_receipts"] = [
        {
            "kind": "raster_w5_floor_area",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "area_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_figured_area_receipts"] = [
        {
            "kind": "raster_figured_area",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "host_authority": False,
            "frame_authority": False,
            "void_authority": False,
            "count_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w10_deduction_authority_receipts"] = [
        {
            "kind": "raster_w10_deduction_authority",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "deduction_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w9_topology_receipts"] = [
        {
            "kind": "raster_w9_topology",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "mutates_topology": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w4_length_receipts"] = [
        {
            "kind": "raster_w4_length",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "length_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w4_thickness_receipts"] = [
        {
            "kind": "raster_w4_thickness",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "thickness_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_finish_under_wall_receipts"] = [
        {
            "kind": "raster_finish_under_wall",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "finish_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w10_height_receipts"] = [
        {
            "kind": "raster_w10_height",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "height_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w10_openings_receipts"] = [
        {
            "kind": "raster_w10_openings",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_multiple_snapshot_receipts"] = [
        {
            "kind": "raster_multiple_snapshot",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "snapshot_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_w7_host_receipts"] = [
        {
            "kind": "raster_w7_host",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_duplicate_wall_id_receipts"] = [
        {
            "kind": "raster_duplicate_wall_id",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_overlapping_source_segment_receipts"] = [
        {
            "kind": "raster_overlapping_source_segment",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_bare_viewport_level_receipts"] = [
        {
            "kind": "raster_bare_viewport_level",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_physical_identities_receipts"] = [
        {
            "kind": "raster_physical_identities",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_legacy_default_receipts"] = [
        {
            "kind": "raster_legacy_default",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "height_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_scale_binding_universe_receipts"] = [
        {
            "kind": "raster_scale_binding_universe",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "scale_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_default_collector_receipts"] = [
        {
            "kind": "raster_default_collector",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_historical_body_receipts"] = [
        {
            "kind": "raster_historical_body",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_published_count_receipts"] = [
        {
            "kind": "raster_published_count",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_append_only_area_receipts"] = [
        {
            "kind": "raster_append_only_area",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_non_floor_plan_page_receipts"] = [
        {
            "kind": "raster_non_floor_plan_page",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_published_net_wall_receipts"] = [
        {
            "kind": "raster_published_net_wall",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_shadow_hosted_span_receipts"] = [
        {
            "kind": "raster_shadow_hosted_span",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unsupported_opening_area_receipts"] = [
        {
            "kind": "raster_unsupported_opening_area",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_hosted_evidence_found_receipts"] = [
        {
            "kind": "raster_hosted_evidence_found",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_hosted_evidence_abstained_receipts"] = [
        {
            "kind": "raster_hosted_evidence_abstained",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_opening_provenance_shadow_receipts"] = [
        {
            "kind": "raster_opening_provenance_shadow",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_opening_deduction_readiness_receipts"] = [
        {
            "kind": "raster_opening_deduction_readiness",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["raster_unwired_wall_net_area_receipts"] = [
        {
            "kind": "raster_unwired_wall_net_area",
            "wall_authority": False,
            "existence_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "skip_unique_bind": False,
            "unique_floor_mark_bind_allowed": False,
            "measurement_authorized": False,
            "opening_authority": False,
            "prediction_input": False,
            "takeoff_eligible": False,
        }
    ]
    section["internal_raster_wall_segments_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "internal_raster_wall_segment",
            "wall_authority": False,
            "implies_partition_wall": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in internal_short[:512]
    ]
    section["raster_t_junctions_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_t_junction",
            "wall_authority": False,
            "implies_partition_wall": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in t_hits[:512]
    ]
    section["raster_corner_junctions_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_corner_junction",
            "wall_authority": False,
            "implies_partition_wall": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in corners[:512]
    ]
    section["raster_thickness_steps_pt"] = [
        {
            "spacing_pt": round(float(spacing), 1),
            "kind": "paired_face_thickness_step",
            "wall_authority": False,
            "height_authority": False,
            "implies_partition_wall": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for spacing in sorted(distinct)[:64]
    ]
    section["double_line_vs_drafting_faces_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": kind,
            "wall_authority": False,
            "implies_partition_wall": False,
            "pick_winner": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for kind, geoms in (
            ("double_line_wall_band", paired_geoms),
            ("single_line_drafting", singles_geoms),
        )
        for geom in geoms[:256]
    ]
    section["isolated_raster_piers_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "isolated_raster_pier",
            "wall_authority": False,
            "implies_partition_wall": False,
            "section_polygon_invented": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in piers[:256]
    ]
    section["angled_raster_boundaries_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "angled_raster_boundary",
            "wall_authority": False,
            "implies_partition_wall": False,
            "orthogonalised": False,
            "section_polygon_invented": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in angled[:256]
    ]
    competing_rows: list[dict[str, Any]] = []
    for cluster_index, cluster in enumerate(rings):
        for geom in cluster:
            competing_rows.append(
                {
                    "bbox": list(geom),
                    "cluster_index": int(cluster_index),
                    "kind": "competing_raster_perimeter",
                    "wall_authority": False,
                    "implies_partition_wall": False,
                    "pick_winner": False,
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                }
            )
            if len(competing_rows) >= 256:
                break
        if len(competing_rows) >= 256:
            break
    section["competing_raster_perimeter_clusters"] = competing_rows
    section["raster_coverage_discontinuities_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": kind,
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for kind, geoms in (
            ("unresolved_short_face", unresolved),
            ("coverage_gap", gaps),
        )
        for geom in geoms[:128]
    ]
    section["unresolved_raster_wall_segment_receipts"] = [
        {
            "bbox": list(geom),
            "kind": kind,
            "wall_authority": False,
            "implies_partition_wall": False,
            "pick_winner": False,
            "section_polygon_invented": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for kind, geoms in (
            ("unresolved_short_face", unresolved),
            ("unresolved_coverage_gap", gaps),
        )
        for geom in geoms[:128]
    ]
    section["raster_doorway_interruptions_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_doorway_interruption",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "kind_authorized": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in genuine[:256]
    ]
    section["raster_window_frame_linework_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_window_frame",
            "wall_authority": False,
            "implies_partition_wall": False,
            "kind_authorized": False,
            "height_authority": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in window_like[:256]
    ]
    section["raster_door_leaf_or_swing_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_door_leaf_or_swing",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "kind_authorized": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in swing[:256]
    ]
    section["raster_slider_tracks_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_slider_track",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "kind_authorized": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in sliders[:256]
    ]
    section["raster_damaged_ink_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_damaged_ink",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "kind_authorized": False,
            "opening_authorized": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in damaged[:256]
    ]
    section["raster_shared_pier_adjacent_openings_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_shared_pier_adjacent_opening",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "kind_authorized": False,
            "merged": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in shared[:256]
    ]
    section["raster_topology_only_doorway_closures_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_topology_only_doorway_closure",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "full_height_wall": False,
            "height_authority": False,
            "kind_authorized": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in genuine[:256]
    ]
    section["raster_room_perimeter_gaps_pdf_pts"] = [
        {
            "bbox": list(geom),
            "kind": "raster_room_perimeter_gap",
            "wall_authority": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "pick_winner": False,
            "kind_authorized": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for geom in gaps[:256]
    ]
    section["raster_styles_retained"] = [
        {
            "kind": kind,
            "wall_authority": False,
            "implies_partition_wall": False,
            "silent_merge": False,
            "pick_winner": False,
            "kind_authorized": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        for kind, group in (
            ("raster_poche_face", faces),
            ("raster_thin_ink_run", thin),
            ("raster_line_run", lines),
        )
        if group
    ]
    section["use_figured_box_as_room_polygon"] = False
    section["use_corroborated_figured_area_as_section"] = False
    section["drop_occurrence_after_skip"] = False
    handoff["open_plan_section_evidence"] = section
    tasks["CU30"] = _task(
        "CU30",
        "CANDIDATE" if handoff["status"] == "CANDIDATE" else "ABSTAINED",
        handoff["reason"],
        n=int(handoff.get("bound_wall_count") or 0)
        + int(handoff.get("bound_opening_count") or 0)
        + int(handoff.get("bound_room_count") or 0),
    )

    payload = {
        "schema_version": CURSOR_RASTER_RUNTIME_SCHEMA_VERSION,
        "producer": CURSOR_RASTER_PRODUCER,
        "source_sha256": str(source_sha256 or ""),
        "page_index": int(page_index),
        "status": (
            "CANDIDATE"
            if any(t.status == "CANDIDATE" for t in tasks.values())
            else "ABSTAINED"
        ),
        "reason": "cursor_cu01_cu30_raster_recognition_review_only",
        "tasks": {tid: tasks[tid].to_dict() for tid in TASK_IDS if tid in tasks},
        "max_canonical_handoff": handoff,
        "primitive_counts": {
            "wall_band_face": len(faces),
            "wall_band_end": len(ends),
            "thin_ink_run": len(thin),
            "line_run": len(lines),
        },
        "invented_geometry": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "official_frozen120_score_change": 0,
        "raster_primitive_schema_version": RASTER_OPENING_PRIMITIVE_SCHEMA_VERSION,
        "raster_primitive_detector_version": RASTER_OPENING_PRIMITIVE_DETECTOR_VERSION,
        "raster_primitive_detector_constants": _detector_constant_lineage(),
        "evidence_geometries": [
            {"kind": kind, "geometry_pt": [float(v) for v in geom]}
            for kind, group in (
                (RASTER_WALL_BAND_FACE, faces),
                (RASTER_WALL_BAND_END, ends),
                (RASTER_THIN_INK_RUN, thin),
                (RASTER_LINE_RUN, lines),
            )
            for geom in group
        ],
        "native_vector_segments": [list(seg) for seg in vector_segs],
        "source_word_bboxes_pdf_pts": [list(box) for box in word_boxes],
        "finish_mark_typed_negatives": [dict(row) for row in finish_mark_typed_negatives],
        "plan_sheet_finish_marks": plan_sheet_finish_marks,
        "plan_sheet_finish_code_counts": plan_sheet_finish_code_counts,
        "plan_sheet_finish_unique": False,
    }
    payload["receipt_id"] = stable_contract_id(
        "cursor_raster_recognition",
        {
            "source_sha256": payload["source_sha256"],
            "page_index": payload["page_index"],
            "schema_version": payload["schema_version"],
            "primitive_counts": payload["primitive_counts"],
            "raster_primitive_detector_version": payload[
                "raster_primitive_detector_version"
            ],
        },
        digest_chars=32,
    )
    return payload


def _word_bboxes(
    rows: Sequence[Any] | None,
    *,
    page_index: int,
) -> tuple[tuple[float, float, float, float], ...]:
    """Recover existing page-word boxes. Geometry only; text is not a quantity."""
    out: list[tuple[float, float, float, float]] = []
    for row in rows or ():
        if not _word_belongs_to_page(row, page_index):
            continue
        parsed = _word_text_box_line(row)
        if parsed is None:
            continue
        _text, box, _line = parsed
        out.append(box)
        if len(out) >= MAX_PRIMITIVES:
            break
    return tuple(out)


def _quantize_pt(value: float) -> float:
    return round(value / _COLLINEAR_PT) * _COLLINEAR_PT


def _code_item(
    *,
    code: str,
    box: tuple[float, float, float, float],
    page_index: int,
) -> dict[str, Any]:
    return {
        "code": code,
        "bbox_pdf_pts": [float(v) for v in box],
        "page_index": int(page_index),
        "unique_plan_occurrence": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "kind": "",
        "reason": (
            "schedule_or_legend_codes_held_as_typed_negatives_not_unique_plan_occurrences"
        ),
    }


def cursor_schedule_or_legend_code_typed_negatives(
    source_words: Sequence[Any] | None,
    *,
    page_index: int,
    extra_codes: Sequence[str] | None = None,
) -> tuple[dict[str, Any], ...]:
    """CU06 extras: schedule/legend code rows are typed negatives, not unique marks.

    Two or more finish/opening codes on one source line, three or more of the
    same prefix in one vertical code column, or three or more packed codes on
    one paper-Y (CAD often gives each legend code its own block/line) cannot
    uniquely own a plan-room occurrence. Mixed FT/WA marks stacked in aligned
    rooms are not a schedule column. Same-Y room marks spaced farther than the
    existing gap cap stay as candidates. A lone code is retained for AG to
    bind. Extra-page tagged words are ignored. This is not measurement
    authority.
    """
    by_line: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    by_x: dict[float, list[dict[str, Any]]] = {}
    items: list[dict[str, Any]] = []
    for row in source_words or ():
        if not _word_belongs_to_page(row, page_index):
            continue
        parsed = _word_text_box_line(row)
        if parsed is None:
            continue
        text, box, line_key = parsed
        code = _source_material_or_opening_code(text, extra_codes)
        if code is None:
            continue
        if line_key is None:
            y_mid = _quantize_pt((box[1] + box[3]) / 2.0)
            line_key = ("y", y_mid)
        item = _code_item(code=code, box=box, page_index=page_index)
        items.append(item)
        by_line.setdefault(tuple(line_key), []).append(item)
        x_mid = _quantize_pt((box[0] + box[2]) / 2.0)
        by_x.setdefault(x_mid, []).append(item)
        if len(items) >= MAX_PRIMITIVES:
            break
    keyed: dict[tuple[Any, ...], dict[str, Any]] = {}
    _kind_rank = {
        "schedule_line": 2,
        "schedule_column": 2,
        "packed_legend_row": 1,
    }

    def _keep(group: Sequence[Mapping[str, Any]], *, kind: str) -> None:
        for row in group:
            key = (row["code"], tuple(row["bbox_pdf_pts"]), row.get("page_index"))
            item = dict(row)
            item["kind"] = kind
            existing = keyed.get(key)
            if existing is not None:
                if _kind_rank.get(str(existing.get("kind") or ""), 0) >= _kind_rank.get(kind, 0):
                    continue
            keyed[key] = item

    for key in sorted(by_line, key=lambda item: (str(item[0]), str(item[1]) if len(item) > 1 else "")):
        group = by_line[key]
        if len(group) >= 2:
            _keep(group, kind="schedule_line")
    for x_key in sorted(by_x):
        group = by_x[x_key]
        by_prefix: dict[str, list[dict[str, Any]]] = {}
        for row in group:
            by_prefix.setdefault(_code_prefix(str(row.get("code") or "")), []).append(row)
        for prefix_group in by_prefix.values():
            ys = {
                _quantize_pt(
                    (float(row["bbox_pdf_pts"][1]) + float(row["bbox_pdf_pts"][3])) / 2.0
                )
                for row in prefix_group
            }
            if len(ys) >= 3:
                _keep(prefix_group, kind="schedule_column")
    by_y = sorted(
        items,
        key=lambda row: (
            float(row["bbox_pdf_pts"][1]) + float(row["bbox_pdf_pts"][3])
        )
        / 2.0,
    )
    y_groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    prev_y: float | None = None
    for row in by_y:
        y_mid = (
            float(row["bbox_pdf_pts"][1]) + float(row["bbox_pdf_pts"][3])
        ) / 2.0
        if prev_y is not None and abs(y_mid - prev_y) > _GAP_MIN_PT:
            if current:
                y_groups.append(current)
            current = []
        current.append(row)
        prev_y = y_mid
    if current:
        y_groups.append(current)
    for group in y_groups:
        ordered = sorted(
            group,
            key=lambda row: (
                float(row["bbox_pdf_pts"][0]) + float(row["bbox_pdf_pts"][2])
            )
            / 2.0,
        )
        run: list[dict[str, Any]] = []
        prev_x: float | None = None
        for row in ordered:
            x_mid = (
                float(row["bbox_pdf_pts"][0]) + float(row["bbox_pdf_pts"][2])
            ) / 2.0
            if prev_x is not None and (x_mid - prev_x) > _GAP_MAX_PT:
                if len(run) >= 3:
                    _keep(run, kind="packed_legend_row")
                run = []
            run.append(row)
            prev_x = x_mid
        if len(run) >= 3:
            _keep(run, kind="packed_legend_row")
    out = sorted(keyed.values(), key=lambda row: (row["code"], row["bbox_pdf_pts"]))
    return tuple(out[:MAX_PRIMITIVES])


def cursor_exclude_packed_legend_material_candidates(
    candidates: Sequence[Any] | None,
    negatives: Sequence[Mapping[str, Any]] | None,
) -> tuple[Any, ...]:
    """Drop cluster definition candidates that are packed-legend marks only.

    A CAD schedule column may share its bottom glyph with the packed legend.
    Those mixed blocks stay. A one-glyph legend mark is dropped. Never picks a
    remaining winner. Not measurement authority.
    """
    legend = tuple(
        row
        for row in (negatives or ())
        if isinstance(row, Mapping) and row.get("kind") == "packed_legend_row"
    )
    if not legend:
        return tuple(candidates or ())
    kept: list[Any] = []
    for row in candidates or ():
        words = ()
        if isinstance(row, Mapping):
            words = tuple(row.get("words") or row.get("block_words") or ())
        elif isinstance(row, Sequence) and not isinstance(row, (str, bytes)) and len(row) >= 3:
            words = tuple(row[2] or ())
        code_hits = 0
        code_misses = 0
        other = 0
        for word in words:
            if isinstance(word, Mapping):
                bbox = word.get("bbox_pdf_pts") or word.get("bbox")
                page = word.get("page_index")
                if page is None:
                    page = _canonical_page_tag(word.get("page_id"))
                text = word.get("text") or word.get("code")
            else:
                bbox = getattr(word, "bbox_pdf_pts", None) or getattr(word, "bbox", None)
                page = getattr(word, "page_index", None)
                if page is None:
                    page = _canonical_page_tag(getattr(word, "page_id", None))
                text = getattr(word, "text", None)
            if _source_material_or_opening_code(text) is None:
                other += 1
                continue
            if bbox_hits_cursor_schedule_or_legend_code_negative(
                bbox, legend, page_index=_as_page_index(page),
            ):
                code_hits += 1
            else:
                code_misses += 1
        # CAD often stores a schedule column as one block whose bottom glyph
        # sits in the packed legend. Drop only a code-only legend mark.
        if code_hits and not code_misses and other == 0:
            continue
        kept.append(row)
    return tuple(kept)


_DASH_TOKEN = re.compile(r"^[-–—−]+$")
_SIZE_TOKEN = re.compile(r"^\d{2,5}\s*[xX×]\s*\d{2,5}$")
_MM_DIM_TOKEN = re.compile(r"^\d{3,5}$")
_QUOTE_CHARS = "“”‘’\"'"


def cursor_schedule_untrusted_token_is_typography_only(text: Any) -> bool:
    """Dash, WxH size, or quote-wrapped letters. Not description authority."""
    token = str(text or "").strip()
    if not token:
        return False
    if _DASH_TOKEN.fullmatch(token) or _SIZE_TOKEN.fullmatch(token):
        return True
    stripped = token.translate({ord(ch): None for ch in _QUOTE_CHARS}).rstrip(".,;:")
    return bool(stripped) and stripped.isalpha() and stripped != token


def cursor_recovered_schedule_block_untrusted_is_typography_only(
    words: Sequence[Any] | None,
    *,
    extra_codes: Sequence[str] | None = None,
) -> bool:
    """True when untrusted leftovers are typography/size only.

    Requires a trusted material/opening code and at least one other trusted
    letter token. AG can use this instead of failing the whole column with
    ``any(not word.trusted)``. Not measurement authority.
    """
    trusted_code = False
    trusted_letters = False
    untrusted: list[str] = []
    for word in words or ():
        if isinstance(word, Mapping):
            text = str(word.get("text") or word.get("code") or "")
            trusted = word.get("trusted") is True
        else:
            text = str(getattr(word, "text", "") or "")
            trusted = getattr(word, "trusted", None) is True
        token = text.strip()
        if trusted:
            if _source_material_or_opening_code(token, extra_codes=extra_codes):
                trusted_code = True
            elif any(ch.isalpha() for ch in token):
                trusted_letters = True
            continue
        untrusted.append(token)
    if not trusted_code or not trusted_letters or not untrusted:
        return bool(trusted_code and trusted_letters and not untrusted)
    return all(cursor_schedule_untrusted_token_is_typography_only(token) for token in untrusted)


def cursor_admit_recovered_schedule_block(
    words: Sequence[Any] | None,
    *,
    extra_codes: Sequence[str] | None = None,
) -> bool:
    """One-call AG drop-in for cluster ``any(not word.trusted)``.

    Admits a recovered code+description column when leftover untrusted tokens
    are typography/size only. Empty or mixed-semantic leftovers stay blocked.
    Not measurement authority.
    """
    if not words:
        return False
    if not any(
        (word.get("trusted") is not True)
        if isinstance(word, Mapping)
        else (getattr(word, "trusted", None) is not True)
        for word in words
    ):
        return True
    return cursor_recovered_schedule_block_untrusted_is_typography_only(
        words, extra_codes=extra_codes,
    )


def cursor_extractor_finish_scope_placeholder() -> dict[str, Any]:
    """Extractor live-dict seed. Keys stay in this module, not the extractor class."""
    return {
        "status": "abstained",
        "pages": [],
        "finish_mark_typed_negatives": [],
        "plan_sheet_finish_marks": [],
        "plan_sheet_finish_code_counts": {
            "counts": {},
            "competing_codes": [],
            "unique_plan_occurrence": False,
            "pick_winner": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        "use_section_label_as_floor_polygon_target": False,
        "section_label_is_not_exclusive_room": True,
        "unique_floor_mark_bind_allowed": False,
        "page_roles": [],
        "foreign_decoded_page_ids": [],
        "measurement_authorized": False,
        "commercial_publishable": False,
        "official_frozen120_score_change": 0,
    }


def stamp_cursor_extractor_finish_scope_live(
    extractor: Any,
    doc: Any,
    page_role_rows: Mapping[Any, Mapping[str, Any]] | None = None,
    extra_codes: Sequence[str] | None = None,
) -> None:
    """Fill extractor live finish-scope fields from the already-open PDF."""
    live = dict(getattr(extractor, "cursor_raster_recognition_live", None) or {})
    try:
        words_by_page: dict[int, tuple] = {}
        page_count = int(getattr(doc, "page_count", 0) or 0)
        if 0 < page_count <= 64:
            for page_index in range(page_count):
                words_by_page[page_index] = cursor_native_words_from_fitz_page(
                    doc[page_index], page_index=page_index,
                )
        document_negatives = cursor_document_schedule_or_legend_code_typed_negatives(
            words_by_page,
            extra_codes=extra_codes,
        )
        roles = tuple(
            dict(page_role_rows[index])
            for index in sorted(page_role_rows or ())
            if isinstance((page_role_rows or {}).get(index), Mapping)
        ) or cursor_page_roles_from_native_words(words_by_page)
        live["finish_mark_typed_negatives"] = [dict(row) for row in document_negatives]
        live["finish_mark_unique_plan_occurrence"] = False
        live["plan_sheet_finish_marks"] = [
            dict(row)
            for page_index, words in sorted(words_by_page.items())
            for row in cursor_plan_sheet_material_code_occurrences(
                words, document_negatives, extra_codes=extra_codes,
            )
        ]
        live["plan_sheet_finish_code_counts"] = cursor_plan_sheet_finish_code_counts(
            live["plan_sheet_finish_marks"],
        )
        live["plan_sheet_finish_unique"] = False
        live["use_section_label_as_floor_polygon_target"] = False
        live["section_label_is_not_exclusive_room"] = True
        live["unique_floor_mark_bind_allowed"] = False
        live["tgt_in_floor_unique_bind_forbidden"] = True
        live["target_box_used_as_room_polygon"] = False
        live["use_floor_in_tgt_only"] = True
        live["min_parent_cover"] = 0.95
        live["min_box_cover"] = 0.15
        live["skip_half_cover_unique_bind"] = True
        live["section_boundary_ambiguous"] = True
        live["exclusive_hatch_for_one_section"] = False
        live["independent_section_quantity_allowed"] = False
        live["issue_section_quantity_from_hatch"] = False
        live["use_figured_box_as_room_polygon"] = False
        live["use_corroborated_figured_area_as_section"] = False
        live["drop_occurrence_after_skip"] = False
        strip_rows = [
            dict(row)
            for _page_index, words in sorted(words_by_page.items())
            for row in cursor_title_strip_room_name_receipts(
                words, negatives=document_negatives,
            )
        ]
        live["title_strip_room_name_receipts"] = strip_rows
        live["title_strip_room_names"] = sorted({
            str(row.get("text") or "")
            for row in strip_rows
            if str(row.get("text") or "").strip()
        })
        label_rows = [
            dict(row)
            for _page_index, words in sorted(words_by_page.items())
            for row in cursor_plan_sheet_room_label_receipts(
                words, negatives=document_negatives,
            )
        ]
        live["label_rows"] = label_rows
        live["plan_sheet_room_label_receipts"] = label_rows
        parent_box = cursor_parent_box_from_open_plan_section_labels(label_rows)
        live["label_parent_box_pages"] = [
            dict(row) for row in (parent_box.get("pages") or ())
            if isinstance(row, Mapping)
        ]
        live["parent_box_is_wall"] = False
        mm_tokens = [
            dict(row)
            for _page_index, words in sorted(words_by_page.items())
            for row in cursor_plan_sheet_mm_dimension_tokens(
                words, negatives=document_negatives,
            )
        ]
        if len(mm_tokens) > 2048:
            live["plan_sheet_mm_dimension_tokens"] = []
            live["plan_sheet_mm_dimension_tokens_exceed_safety_bound"] = True
        else:
            live["plan_sheet_mm_dimension_tokens"] = mm_tokens
            live["plan_sheet_mm_dimension_tokens_exceed_safety_bound"] = False
        all_words = [
            word
            for _page_index, words in sorted(words_by_page.items())
            for word in words
        ]
        same_block = [
            dict(row)
            for row in cursor_same_native_block_dimension_tokens(
                all_words,
                label_rows,
                negatives=document_negatives,
            )
        ]
        if len(same_block) > 2048:
            live["same_native_block_dimension_tokens"] = []
            live["same_native_block_dimension_tokens_exceed_safety_bound"] = True
        else:
            live["same_native_block_dimension_tokens"] = same_block
            live["same_native_block_dimension_tokens_exceed_safety_bound"] = False
        label_tokens = [
            str(row.get("text") or "").strip()
            for row in label_rows
            if str(row.get("text") or "").strip()
        ]
        live["same_native_block_label_code_pairs"] = [
            dict(row)
            for row in cursor_same_native_block_room_label_and_code_pairs(
                all_words,
                document_negatives,
                room_label_tokens=label_tokens,
            )
        ][:512]
        hatch_ticks: list[dict[str, Any]] = []
        white_fills: list[dict[str, Any]] = []
        for page_index in sorted(words_by_page):
            try:
                page = doc[page_index]
            except Exception:
                continue
            hatch_ticks.extend(
                dict(row)
                for row in cursor_extract_plan_sheet_hatch_tick_regions(
                    page, page_index=page_index,
                )
            )
            white_fills.extend(
                dict(row)
                for row in cursor_white_background_fill_receipts(
                    page, page_index=page_index,
                )
            )
        hatch_cap = 512
        if len(hatch_ticks) > hatch_cap:
            live["hatch_tick_regions"] = []
            live["hatch_tick_regions_exceed_safety_bound"] = True
        else:
            live["hatch_tick_regions"] = hatch_ticks
            live["hatch_tick_regions_exceed_safety_bound"] = False
        if len(white_fills) > hatch_cap:
            live["white_background_fill_receipts"] = []
            live["white_background_fill_exceed_safety_bound"] = True
        else:
            live["white_background_fill_receipts"] = white_fills
            live["white_background_fill_exceed_safety_bound"] = False
        live["page_roles"] = [dict(row) for row in roles]
        live["foreign_decoded_page_ids"] = list(cursor_foreign_decoded_page_ids(roles))
        live["extra_codes"] = [str(code).strip().upper() for code in (extra_codes or ()) if str(code or "").strip()]
        live["measurement_authorized"] = False
        live["commercial_publishable"] = False
        stamped_pages = []
        for stage in live.get("pages") or ():
            if not isinstance(stage, dict):
                stamped_pages.append(stage)
                continue
            row = dict(stage)
            row.setdefault(
                "finish_mark_typed_negatives",
                live["finish_mark_typed_negatives"],
            )
            row["page_roles"] = live["page_roles"]
            row["foreign_decoded_page_ids"] = live["foreign_decoded_page_ids"]
            row["extra_codes"] = list(extra_codes or ())
            stamped_pages.append(row)
        live["pages"] = stamped_pages
    except Exception:
        live.setdefault("finish_mark_typed_negatives", [])
        live.setdefault("plan_sheet_finish_marks", [])
        live.setdefault("plan_sheet_finish_code_counts", {
            "counts": {},
            "competing_codes": [],
            "unique_plan_occurrence": False,
            "pick_winner": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        })
        live.setdefault("plan_sheet_finish_unique", False)
        live.setdefault("use_section_label_as_floor_polygon_target", False)
        live.setdefault("section_label_is_not_exclusive_room", True)
        live.setdefault("unique_floor_mark_bind_allowed", False)
        live.setdefault("tgt_in_floor_unique_bind_forbidden", True)
        live.setdefault("target_box_used_as_room_polygon", False)
        live.setdefault("use_floor_in_tgt_only", True)
        live.setdefault("min_parent_cover", 0.95)
        live.setdefault("min_box_cover", 0.15)
        live.setdefault("skip_half_cover_unique_bind", True)
        live.setdefault("section_boundary_ambiguous", True)
        live.setdefault("exclusive_hatch_for_one_section", False)
        live.setdefault("independent_section_quantity_allowed", False)
        live.setdefault("issue_section_quantity_from_hatch", False)
        live.setdefault("use_figured_box_as_room_polygon", False)
        live.setdefault("use_corroborated_figured_area_as_section", False)
        live.setdefault("drop_occurrence_after_skip", False)
        live.setdefault("plan_sheet_mm_dimension_tokens", [])
        live.setdefault("plan_sheet_mm_dimension_tokens_exceed_safety_bound", False)
        live.setdefault("same_native_block_dimension_tokens", [])
        live.setdefault("same_native_block_dimension_tokens_exceed_safety_bound", False)
        live.setdefault("false_internal_wall_assumption_faces", [])
        live.setdefault("section_transition_gaps_pdf_pts", [])
        live.setdefault("label_parent_box_pages", [])
        live.setdefault("parent_box_is_wall", False)
        live.setdefault("same_native_block_label_code_pairs", [])
        live.setdefault("annotation_thin_runs_pdf_pts", [])
        live.setdefault("overlapping_raster_tile_faces_pdf_pts", [])
        live.setdefault("native_vector_overlay_pdf_pts", [])
        live.setdefault("raster_vector_registration_receipts", [])
        live.setdefault("internal_raster_wall_segments_pdf_pts", [])
        live.setdefault("raster_t_junctions_pdf_pts", [])
        live.setdefault("raster_corner_junctions_pdf_pts", [])
        live.setdefault("raster_thickness_steps_pt", [])
        live.setdefault("double_line_vs_drafting_faces_pdf_pts", [])
        live.setdefault("isolated_raster_piers_pdf_pts", [])
        live.setdefault("angled_raster_boundaries_pdf_pts", [])
        live.setdefault("competing_raster_perimeter_clusters", [])
        live.setdefault("raster_coverage_discontinuities_pdf_pts", [])
        live.setdefault("unresolved_raster_wall_segment_receipts", [])
        live.setdefault("raster_doorway_interruptions_pdf_pts", [])
        live.setdefault("raster_window_frame_linework_pdf_pts", [])
        live.setdefault("raster_door_leaf_or_swing_pdf_pts", [])
        live.setdefault("raster_slider_tracks_pdf_pts", [])
        live.setdefault("raster_damaged_ink_pdf_pts", [])
        live.setdefault("raster_shared_pier_adjacent_openings_pdf_pts", [])
        live.setdefault("raster_topology_only_doorway_closures_pdf_pts", [])
        live.setdefault("raster_room_perimeter_gaps_pdf_pts", [])
        live.setdefault("raster_styles_retained", [])
        live.setdefault("section_registration_handoffs", [])
        live.setdefault("max_inside_face_candidates", [])
        live.setdefault("raster_wall_band_faces_pdf_pts", [])
        live.setdefault("wall_vs_annotation_receipts", [])
        live.setdefault("raster_short_returns_pdf_pts", [])
        live.setdefault("raster_interrupted_faces_pdf_pts", [])
        live.setdefault("raster_genuine_wall_gaps_pdf_pts", [])
        live.setdefault("raster_budget_receipts", [])
        live.setdefault("protected_quantity_retention_receipts", [])
        live.setdefault("raster_max_handoff_receipts", [])
        live.setdefault("raster_colour_receipts", [])
        live.setdefault("raster_snap_receipts", [])
        live.setdefault("raster_non_wall_loop_receipts", [])
        live.setdefault("raster_one_hop_receipts", [])
        live.setdefault("raster_ranking_receipts", [])
        live.setdefault("raster_opening_host_receipts", [])
        live.setdefault("raster_assumed_receipts", [])
        live.setdefault("raster_title_block_scale_receipts", [])
        live.setdefault("raster_competing_scale_receipts", [])
        live.setdefault("raster_hosted_opening_receipts", [])
        live.setdefault("raster_canonical_translation_receipts", [])
        live.setdefault("raster_gold_receipts", [])
        live.setdefault("raster_tie_break_receipts", [])
        live.setdefault("raster_wall_candidate_status_receipts", [])
        live.setdefault("raster_filename_receipts", [])
        live.setdefault("raster_detection_receipts", [])
        live.setdefault("raster_ai_output_receipts", [])
        live.setdefault("raster_abstain_receipts", [])
        live.setdefault("raster_room_face_receipts", [])
        live.setdefault("raster_shadow_topology_receipts", [])
        live.setdefault("raster_second_vocabulary_receipts", [])
        live.setdefault("raster_retained_candidate_receipts", [])
        live.setdefault("raster_second_schema_receipts", [])
        live.setdefault("raster_evidence_contract_receipts", [])
        live.setdefault("raster_second_graph_receipts", [])
        live.setdefault("raster_source_identity_receipts", [])
        live.setdefault("raster_wall_over_opening_receipts", [])
        live.setdefault("raster_primitive_provenance_receipts", [])
        live.setdefault("raster_endpoint_id_receipts", [])
        live.setdefault("raster_negative_retention_receipts", [])
        live.setdefault("raster_proximity_bind_receipts", [])
        live.setdefault("raster_typical_default_receipts", [])
        live.setdefault("raster_gap_arc_tag_receipts", [])
        live.setdefault("raster_threshold_tune_receipts", [])
        live.setdefault("raster_commercial_row_receipts", [])
        live.setdefault("raster_live_prediction_receipts", [])
        live.setdefault("raster_furniture_loop_receipts", [])
        live.setdefault("raster_extract_pdf_receipts", [])
        live.setdefault("raster_table_role_receipts", [])
        live.setdefault("raster_grid_role_receipts", [])
        live.setdefault("raster_glazing_role_receipts", [])
        live.setdefault("raster_gap_width_receipts", [])
        live.setdefault("raster_dimension_role_receipts", [])
        live.setdefault("raster_hatch_tick_receipts", [])
        live.setdefault("raster_count_area_default_receipts", [])
        live.setdefault("raster_one_number_callout_receipts", [])
        live.setdefault("raster_user_approved_height_receipts", [])
        live.setdefault("raster_signed_output_receipts", [])
        live.setdefault("raster_truth_separation_receipts", [])
        live.setdefault("raster_unnamed_default_height_receipts", [])
        live.setdefault("raster_scorer_tolerance_receipts", [])
        live.setdefault("raster_development_score_receipts", [])
        live.setdefault("raster_benchmark_mapping_receipts", [])
        live.setdefault("raster_shared_segment_receipts", [])
        live.setdefault("raster_length_discard_receipts", [])
        live.setdefault("raster_owned_height_receipts", [])
        live.setdefault("raster_one_sided_host_receipts", [])
        live.setdefault("raster_orientation_conflict_receipts", [])
        live.setdefault("raster_missing_jamb_receipts", [])
        live.setdefault("raster_invalid_centerline_receipts", [])
        live.setdefault("raster_identity_mismatch_receipts", [])
        live.setdefault("raster_measurement_input_abstain_receipts", [])
        live.setdefault("raster_physical_existence_atom_receipts", [])
        live.setdefault("raster_tiny_loop_receipts", [])
        live.setdefault("raster_unsafe_viewport_receipts", [])
        live.setdefault("raster_junction_review_receipts", [])
        live.setdefault("raster_dashed_layer_receipts", [])
        live.setdefault("raster_scale_binding_receipts", [])
        live.setdefault("raster_dangling_end_receipts", [])
        live.setdefault("raster_stale_conflict_receipts", [])
        live.setdefault("raster_typical_door_width_receipts", [])
        live.setdefault("raster_generic_figured_dimension_receipts", [])
        live.setdefault("raster_l_corner_endpoint_receipts", [])
        live.setdefault("raster_two_wall_host_receipts", [])
        live.setdefault("raster_graphic_scale_bar_receipts", [])
        live.setdefault("raster_cid_decoded_label_receipts", [])
        live.setdefault("raster_derived_viewport_receipts", [])
        live.setdefault("raster_non_representative_wall_receipts", [])
        live.setdefault("raster_entity_status_disagreement_receipts", [])
        live.setdefault("raster_shadow_graph_receipts", [])
        live.setdefault("raster_rejected_crossing_receipts", [])
        live.setdefault("raster_unresolved_junction_receipts", [])
        live.setdefault("raster_default_ceiling_height_receipts", [])
        live.setdefault("raster_jobhub_blocked_row_receipts", [])
        live.setdefault("raster_text_frame_receipts", [])
        live.setdefault("raster_cross_project_authority_receipts", [])
        live.setdefault("raster_stale_signed_receipts", [])
        live.setdefault("raster_silent_identity_conflict_receipts", [])
        live.setdefault("raster_partial_opening_universe_receipts", [])
        live.setdefault("raster_commit_receipt_bypass_receipts", [])
        live.setdefault("raster_duplicated_nested_json_receipts", [])
        live.setdefault("raster_hosted_opening_wall_binding_receipts", [])
        live.setdefault("raster_ranking_corroborated_receipts", [])
        live.setdefault("raster_default_two_point_eight_receipts", [])
        live.setdefault("raster_w10_takeoff_eligible_receipts", [])
        live.setdefault("raster_unproven_opening_kind_receipts", [])
        live.setdefault("raster_unpublished_source_room_face_receipts", [])
        live.setdefault("raster_missing_host_receipts", [])
        live.setdefault("raster_unproven_frame_receipts", [])
        live.setdefault("raster_elevation_frame_area_receipts", [])
        live.setdefault("raster_diagnostic_substage_receipts", [])
        live.setdefault("raster_unpublished_room_outline_receipts", [])
        live.setdefault("raster_assumed_external_door_height_receipts", [])
        live.setdefault("raster_candidate_topology_receipts", [])
        live.setdefault("raster_unpublished_finish_definition_receipts", [])
        live.setdefault("raster_incomplete_schedule_receipts", [])
        live.setdefault("raster_undocumented_raked_pitch_receipts", [])
        live.setdefault("raster_ceiling_without_independent_frame_receipts", [])
        live.setdefault("raster_fill_without_void_receipts", [])
        live.setdefault("raster_schedule_type_without_opening_receipts", [])
        live.setdefault("raster_competing_cross_sheet_registration_receipts", [])
        live.setdefault("raster_unordered_width_height_receipts", [])
        live.setdefault("raster_plain_floor_area_receipts", [])
        live.setdefault("raster_w5_floor_area_receipts", [])
        live.setdefault("raster_figured_area_receipts", [])
        live.setdefault("raster_w10_deduction_authority_receipts", [])
        live.setdefault("raster_w9_topology_receipts", [])
        live.setdefault("raster_w4_length_receipts", [])
        live.setdefault("raster_w4_thickness_receipts", [])
        live.setdefault("raster_finish_under_wall_receipts", [])
        live.setdefault("raster_w10_height_receipts", [])
        live.setdefault("raster_w10_openings_receipts", [])
        live.setdefault("raster_multiple_snapshot_receipts", [])
        live.setdefault("raster_w7_host_receipts", [])
        live.setdefault("raster_duplicate_wall_id_receipts", [])
        live.setdefault("raster_overlapping_source_segment_receipts", [])
        live.setdefault("raster_bare_viewport_level_receipts", [])
        live.setdefault("raster_physical_identities_receipts", [])
        live.setdefault("raster_legacy_default_receipts", [])
        live.setdefault("raster_scale_binding_universe_receipts", [])
        live.setdefault("raster_default_collector_receipts", [])
        live.setdefault("raster_historical_body_receipts", [])
        live.setdefault("raster_published_count_receipts", [])
        live.setdefault("raster_append_only_area_receipts", [])
        live.setdefault("raster_non_floor_plan_page_receipts", [])
        live.setdefault("raster_published_net_wall_receipts", [])
        live.setdefault("raster_shadow_hosted_span_receipts", [])
        live.setdefault("raster_unsupported_opening_area_receipts", [])
        live.setdefault("raster_hosted_evidence_found_receipts", [])
        live.setdefault("raster_hosted_evidence_abstained_receipts", [])
        live.setdefault("raster_opening_provenance_shadow_receipts", [])
        live.setdefault("raster_opening_deduction_readiness_receipts", [])
        live.setdefault("raster_unwired_wall_net_area_receipts", [])
        live.setdefault("title_strip_room_name_receipts", [])
        live.setdefault("title_strip_room_names", [])
        live.setdefault("label_rows", [])
        live.setdefault("plan_sheet_room_label_receipts", [])
        live.setdefault("hatch_tick_regions", [])
        live.setdefault("hatch_tick_regions_exceed_safety_bound", False)
        live.setdefault("white_background_fill_receipts", [])
        live.setdefault("white_background_fill_exceed_safety_bound", False)
        live.setdefault("page_roles", [])
        live.setdefault("foreign_decoded_page_ids", [])
        live["measurement_authorized"] = False
        live["commercial_publishable"] = False
    setattr(extractor, "cursor_raster_recognition_live", live)


def cursor_finish_scope_packet_from_extractor(extractor: Any) -> dict[str, Any]:
    """One-call AG/MAX packet from extractor live state already stamped.

    Merges ``cursor_raster_recognition_live`` with CU30 sidecars. Does not
    mutate walls, unique-bind a finish, or authorize measurement.
    """
    if extractor is None:
        live = {}
        handoff = {}
    else:
        live = getattr(extractor, "cursor_raster_recognition_live", None) or {}
        handoff = getattr(extractor, "cursor_raster_canonical_handoff_live", None) or {}
    if not isinstance(live, Mapping):
        live = {}
    if not isinstance(handoff, Mapping):
        handoff = {}
    names: list[str] = []
    for raw in live.get("title_strip_room_names") or ():
        token = str(raw or "").strip().upper()
        if token:
            names.append(token)
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for raw in section.get("title_strip_room_names") or ():
            token = str(raw or "").strip().upper()
            if token:
                names.append(token)
    counts = live.get("plan_sheet_finish_code_counts")
    false_walls: list[dict[str, Any]] = [
        dict(row)
        for row in (live.get("false_internal_wall_assumption_faces") or ())
        if isinstance(row, Mapping)
    ]
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("false_internal_wall_assumption_faces") or ():
            if isinstance(row, Mapping):
                false_walls.append(dict(row))
            if len(false_walls) >= 512:
                break
        if len(false_walls) >= 512:
            break
    transition_gaps: list[Any] = list(
        live.get("section_transition_gaps_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("section_transition_gaps_pdf_pts") or ():
            transition_gaps.append(row)
            if len(transition_gaps) >= 512:
                break
        if len(transition_gaps) >= 512:
            break
    gap_packet = cursor_section_transition_gaps_are_not_walls(transition_gaps)
    parent_pages: list[Any] = [
        dict(row)
        for row in (live.get("label_parent_box_pages") or ())
        if isinstance(row, Mapping)
    ]
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("label_parent_box_pages") or ():
            if isinstance(row, Mapping):
                parent_pages.append(dict(row))
            if len(parent_pages) >= 64:
                break
        if len(parent_pages) >= 64:
            break
    parent_packet = cursor_label_parent_box_is_not_room_or_wall(pages=parent_pages)
    pair_rows: list[Any] = [
        dict(row)
        for row in (live.get("same_native_block_label_code_pairs") or ())
        if isinstance(row, Mapping)
    ]
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("same_native_block_label_code_pairs") or ():
            if isinstance(row, Mapping):
                pair_rows.append(dict(row))
            if len(pair_rows) >= 512:
                break
        if len(pair_rows) >= 512:
            break
    pair_packet = cursor_same_block_label_code_pairs_are_not_unique_bind(pair_rows)
    annotation_runs: list[Any] = list(
        live.get("annotation_thin_runs_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("annotation_thin_runs_pdf_pts") or ():
            annotation_runs.append(row)
            if len(annotation_runs) >= 512:
                break
        if len(annotation_runs) >= 512:
            break
    annotation_packet = cursor_annotation_thin_runs_are_not_walls(annotation_runs)
    overlap_rows: list[Any] = list(
        live.get("overlapping_raster_tile_faces_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("overlapping_raster_tile_faces_pdf_pts") or ():
            overlap_rows.append(row)
            if len(overlap_rows) >= 256:
                break
        if len(overlap_rows) >= 256:
            break
    overlap_packet = cursor_overlapping_raster_tiles_are_not_merged_walls(
        overlap_rows,
    )
    overlay_rows: list[Any] = list(
        live.get("native_vector_overlay_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("native_vector_overlay_pdf_pts") or ():
            overlay_rows.append(row)
            if len(overlay_rows) >= 512:
                break
        if len(overlay_rows) >= 512:
            break
    overlay_packet = cursor_native_vector_overlay_wins_over_raster(overlay_rows)
    registration_rows: list[Any] = [
        dict(row)
        for row in (live.get("raster_vector_registration_receipts") or ())
        if isinstance(row, Mapping)
    ]
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_vector_registration_receipts") or ():
            if isinstance(row, Mapping):
                registration_rows.append(dict(row))
            if len(registration_rows) >= 32:
                break
        if len(registration_rows) >= 32:
            break
    registration_packet = cursor_raster_vector_registration_is_not_scale_or_bind(
        registration_rows,
    )
    internal_rows: list[Any] = list(
        live.get("internal_raster_wall_segments_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("internal_raster_wall_segments_pdf_pts") or ():
            internal_rows.append(row)
            if len(internal_rows) >= 512:
                break
        if len(internal_rows) >= 512:
            break
    internal_packet = cursor_internal_raster_segments_are_not_walls(internal_rows)
    t_rows: list[Any] = list(live.get("raster_t_junctions_pdf_pts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_t_junctions_pdf_pts") or ():
            t_rows.append(row)
            if len(t_rows) >= 512:
                break
        if len(t_rows) >= 512:
            break
    t_packet = cursor_raster_t_junctions_are_not_walls(t_rows)
    corner_rows: list[Any] = list(live.get("raster_corner_junctions_pdf_pts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_corner_junctions_pdf_pts") or ():
            corner_rows.append(row)
            if len(corner_rows) >= 512:
                break
        if len(corner_rows) >= 512:
            break
    corner_packet = cursor_raster_corner_junctions_are_not_walls(corner_rows)
    thickness_rows: list[Any] = list(live.get("raster_thickness_steps_pt") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_thickness_steps_pt") or ():
            thickness_rows.append(row)
            if len(thickness_rows) >= 64:
                break
        if len(thickness_rows) >= 64:
            break
    thickness_packet = cursor_raster_thickness_steps_are_not_wall_authority(
        thickness_rows,
    )
    drafting_rows: list[Any] = list(live.get("double_line_vs_drafting_faces_pdf_pts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("double_line_vs_drafting_faces_pdf_pts") or ():
            drafting_rows.append(row)
            if len(drafting_rows) >= 512:
                break
        if len(drafting_rows) >= 512:
            break
    drafting_packet = cursor_double_line_drafting_is_not_wall_authority(
        drafting_rows,
    )
    pier_rows: list[Any] = list(live.get("isolated_raster_piers_pdf_pts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("isolated_raster_piers_pdf_pts") or ():
            pier_rows.append(row)
            if len(pier_rows) >= 256:
                break
        if len(pier_rows) >= 256:
            break
    pier_packet = cursor_isolated_raster_piers_are_not_walls(pier_rows)
    angled_rows: list[Any] = list(live.get("angled_raster_boundaries_pdf_pts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("angled_raster_boundaries_pdf_pts") or ():
            angled_rows.append(row)
            if len(angled_rows) >= 256:
                break
        if len(angled_rows) >= 256:
            break
    angled_packet = cursor_angled_raster_boundaries_are_not_walls(angled_rows)
    perimeter_rows: list[Any] = list(
        live.get("competing_raster_perimeter_clusters") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("competing_raster_perimeter_clusters") or ():
            perimeter_rows.append(row)
            if len(perimeter_rows) >= 256:
                break
        if len(perimeter_rows) >= 256:
            break
    perimeter_packet = cursor_competing_raster_perimeters_are_not_a_selection(
        perimeter_rows,
    )
    discontinuity_rows: list[Any] = list(
        live.get("raster_coverage_discontinuities_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_coverage_discontinuities_pdf_pts") or ():
            discontinuity_rows.append(row)
            if len(discontinuity_rows) >= 256:
                break
        if len(discontinuity_rows) >= 256:
            break
    discontinuity_packet = cursor_raster_coverage_discontinuities_are_not_walls(
        discontinuity_rows,
    )
    unresolved_rows: list[Any] = list(
        live.get("unresolved_raster_wall_segment_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("unresolved_raster_wall_segment_receipts") or ():
            unresolved_rows.append(row)
            if len(unresolved_rows) >= 256:
                break
        if len(unresolved_rows) >= 256:
            break
    unresolved_packet = cursor_unresolved_raster_segment_receipts_are_not_walls(
        unresolved_rows,
    )
    doorway_rows: list[Any] = list(
        live.get("raster_doorway_interruptions_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_doorway_interruptions_pdf_pts") or ():
            doorway_rows.append(row)
            if len(doorway_rows) >= 256:
                break
        if len(doorway_rows) >= 256:
            break
    doorway_packet = cursor_raster_doorway_interruptions_are_topology_only(
        doorway_rows,
    )
    window_rows: list[Any] = list(
        live.get("raster_window_frame_linework_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_window_frame_linework_pdf_pts") or ():
            window_rows.append(row)
            if len(window_rows) >= 256:
                break
        if len(window_rows) >= 256:
            break
    window_packet = cursor_raster_window_frames_are_not_walls(window_rows)
    swing_rows: list[Any] = list(
        live.get("raster_door_leaf_or_swing_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_door_leaf_or_swing_pdf_pts") or ():
            swing_rows.append(row)
            if len(swing_rows) >= 256:
                break
        if len(swing_rows) >= 256:
            break
    swing_packet = cursor_raster_door_leaves_are_not_walls(swing_rows)
    slider_rows: list[Any] = list(
        live.get("raster_slider_tracks_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_slider_tracks_pdf_pts") or ():
            slider_rows.append(row)
            if len(slider_rows) >= 256:
                break
        if len(slider_rows) >= 256:
            break
    slider_packet = cursor_raster_slider_tracks_are_not_walls(slider_rows)
    damaged_rows: list[Any] = list(
        live.get("raster_damaged_ink_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_damaged_ink_pdf_pts") or ():
            damaged_rows.append(row)
            if len(damaged_rows) >= 256:
                break
        if len(damaged_rows) >= 256:
            break
    damaged_packet = cursor_raster_damaged_ink_is_not_an_opening(damaged_rows)
    shared_rows: list[Any] = list(
        live.get("raster_shared_pier_adjacent_openings_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_shared_pier_adjacent_openings_pdf_pts") or ():
            shared_rows.append(row)
            if len(shared_rows) >= 256:
                break
        if len(shared_rows) >= 256:
            break
    shared_packet = cursor_shared_pier_adjacent_openings_are_not_merged(
        shared_rows,
    )
    closure_rows: list[Any] = list(
        live.get("raster_topology_only_doorway_closures_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_topology_only_doorway_closures_pdf_pts") or ():
            closure_rows.append(row)
            if len(closure_rows) >= 256:
                break
        if len(closure_rows) >= 256:
            break
    closure_packet = cursor_raster_doorway_closures_are_topology_only(
        closure_rows,
    )
    room_gap_rows: list[Any] = list(
        live.get("raster_room_perimeter_gaps_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_room_perimeter_gaps_pdf_pts") or ():
            room_gap_rows.append(row)
            if len(room_gap_rows) >= 256:
                break
        if len(room_gap_rows) >= 256:
            break
    room_gap_packet = cursor_raster_room_perimeter_gaps_are_not_walls(
        room_gap_rows,
    )
    style_rows: list[Any] = list(live.get("raster_styles_retained") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_styles_retained") or ():
            style_rows.append(row)
            if len(style_rows) >= 16:
                break
        if len(style_rows) >= 16:
            break
    style_packet = cursor_raster_styles_are_retained_not_merged(style_rows)
    section_reg_rows: list[Any] = [
        dict(row)
        for row in (live.get("section_registration_handoffs") or ())
        if isinstance(row, Mapping)
    ]
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("section_registration_handoffs") or ():
            if isinstance(row, Mapping):
                section_reg_rows.append(dict(row))
            if len(section_reg_rows) >= 32:
                break
        if len(section_reg_rows) >= 32:
            break
    section_reg_packet = cursor_section_registration_is_not_scale_or_bind(
        section_reg_rows,
    )
    max_face_rows: list[Any] = [
        dict(row)
        for row in (live.get("max_inside_face_candidates") or ())
        if isinstance(row, Mapping)
    ]
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("max_inside_face_candidates") or ():
            if isinstance(row, Mapping):
                max_face_rows.append(dict(row))
            if len(max_face_rows) >= 8:
                break
        if len(max_face_rows) >= 8:
            break
    max_face_packet = cursor_max_inside_face_is_not_section_or_bind(max_face_rows)
    wall_band_rows: list[Any] = list(
        live.get("raster_wall_band_faces_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_wall_band_faces_pdf_pts") or ():
            wall_band_rows.append(row)
            if len(wall_band_rows) >= 512:
                break
        if len(wall_band_rows) >= 512:
            break
    wall_band_packet = cursor_wall_band_faces_are_not_wall_authority(wall_band_rows)
    wall_vs_rows: list[Any] = [
        dict(row)
        for row in (live.get("wall_vs_annotation_receipts") or ())
        if isinstance(row, Mapping)
    ]
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("wall_vs_annotation_receipts") or ():
            if isinstance(row, Mapping):
                wall_vs_rows.append(dict(row))
            if len(wall_vs_rows) >= 8:
                break
        if len(wall_vs_rows) >= 8:
            break
    wall_vs_packet = cursor_wall_vs_annotation_is_not_thickness_authority(
        wall_vs_rows,
    )
    short_return_rows: list[Any] = list(
        live.get("raster_short_returns_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_short_returns_pdf_pts") or ():
            short_return_rows.append(row)
            if len(short_return_rows) >= 256:
                break
        if len(short_return_rows) >= 256:
            break
    short_return_packet = cursor_short_returns_are_not_walls(short_return_rows)
    interrupted_rows: list[Any] = list(
        live.get("raster_interrupted_faces_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_interrupted_faces_pdf_pts") or ():
            interrupted_rows.append(row)
            if len(interrupted_rows) >= 256:
                break
        if len(interrupted_rows) >= 256:
            break
    interrupted_packet = cursor_interrupted_faces_are_not_connectors(
        interrupted_rows,
    )
    genuine_gap_rows: list[Any] = list(
        live.get("raster_genuine_wall_gaps_pdf_pts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_genuine_wall_gaps_pdf_pts") or ():
            genuine_gap_rows.append(row)
            if len(genuine_gap_rows) >= 256:
                break
        if len(genuine_gap_rows) >= 256:
            break
    genuine_gap_packet = cursor_genuine_wall_gaps_are_not_bind_or_openings(
        genuine_gap_rows,
    )
    budget_rows: list[Any] = list(live.get("raster_budget_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_budget_receipts") or ():
            budget_rows.append(row)
            if len(budget_rows) >= 8:
                break
        if len(budget_rows) >= 8:
            break
    budget_packet = cursor_raster_budget_is_not_unique_bind(budget_rows)
    retention_rows: list[Any] = list(
        live.get("protected_quantity_retention_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("protected_quantity_retention_receipts") or ():
            retention_rows.append(row)
            if len(retention_rows) >= 8:
                break
        if len(retention_rows) >= 8:
            break
    retention_packet = cursor_protected_quantities_are_retained(retention_rows)
    handoff_rows: list[Any] = list(live.get("raster_max_handoff_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_max_handoff_receipts") or ():
            handoff_rows.append(row)
            if len(handoff_rows) >= 8:
                break
        if len(handoff_rows) >= 8:
            break
    max_handoff_packet = cursor_raster_handoff_is_not_a_merge(handoff_rows)
    colour_rows: list[Any] = list(live.get("raster_colour_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_colour_receipts") or ():
            colour_rows.append(row)
            if len(colour_rows) >= 8:
                break
        if len(colour_rows) >= 8:
            break
    colour_packet = cursor_raster_colour_is_not_finish_authority(colour_rows)
    snap_rows: list[Any] = list(live.get("raster_snap_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_snap_receipts") or ():
            snap_rows.append(row)
            if len(snap_rows) >= 8:
                break
        if len(snap_rows) >= 8:
            break
    snap_packet = cursor_source_snap_is_not_a_join(snap_rows)
    loop_rows: list[Any] = list(live.get("raster_non_wall_loop_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_non_wall_loop_receipts") or ():
            loop_rows.append(row)
            if len(loop_rows) >= 8:
                break
        if len(loop_rows) >= 8:
            break
    loop_packet = cursor_non_wall_enclosed_loops_are_not_walls(loop_rows)
    one_hop_rows: list[Any] = list(live.get("raster_one_hop_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_one_hop_receipts") or ():
            one_hop_rows.append(row)
            if len(one_hop_rows) >= 8:
                break
        if len(one_hop_rows) >= 8:
            break
    one_hop_packet = cursor_one_hop_connectivity_is_not_wall_authority(
        one_hop_rows,
    )
    ranking_rows: list[Any] = list(live.get("raster_ranking_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_ranking_receipts") or ():
            ranking_rows.append(row)
            if len(ranking_rows) >= 8:
                break
        if len(ranking_rows) >= 8:
            break
    ranking_packet = cursor_evidence_ranking_is_not_wall_authority(
        ranking_rows,
    )
    host_rows: list[Any] = list(live.get("raster_opening_host_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_opening_host_receipts") or ():
            host_rows.append(row)
            if len(host_rows) >= 8:
                break
        if len(host_rows) >= 8:
            break
    host_packet = cursor_opening_host_candidates_are_ambiguous(host_rows)
    assumed_rows: list[Any] = list(live.get("raster_assumed_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_assumed_receipts") or ():
            assumed_rows.append(row)
            if len(assumed_rows) >= 8:
                break
        if len(assumed_rows) >= 8:
            break
    assumed_packet = cursor_assumed_or_empty_detector_is_not_firm(assumed_rows)
    title_scale_rows: list[Any] = list(
        live.get("raster_title_block_scale_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_title_block_scale_receipts") or ():
            title_scale_rows.append(row)
            if len(title_scale_rows) >= 8:
                break
        if len(title_scale_rows) >= 8:
            break
    title_scale_packet = cursor_title_block_scale_is_not_page_scale(
        title_scale_rows,
    )
    competing_scale_rows: list[Any] = list(
        live.get("raster_competing_scale_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_competing_scale_receipts") or ():
            competing_scale_rows.append(row)
            if len(competing_scale_rows) >= 8:
                break
        if len(competing_scale_rows) >= 8:
            break
    competing_scale_packet = cursor_competing_scale_resolver_is_not_authority(
        competing_scale_rows,
    )
    hosted_rows: list[Any] = list(
        live.get("raster_hosted_opening_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_hosted_opening_receipts") or ():
            hosted_rows.append(row)
            if len(hosted_rows) >= 8:
                break
        if len(hosted_rows) >= 8:
            break
    hosted_packet = cursor_hosted_opening_geometry_is_diagnostic(hosted_rows)
    translation_rows: list[Any] = list(
        live.get("raster_canonical_translation_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_canonical_translation_receipts") or ():
            translation_rows.append(row)
            if len(translation_rows) >= 8:
                break
        if len(translation_rows) >= 8:
            break
    translation_packet = cursor_canonical_translation_is_not_takeoff(
        translation_rows,
    )
    gold_rows: list[Any] = list(live.get("raster_gold_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_gold_receipts") or ():
            gold_rows.append(row)
            if len(gold_rows) >= 8:
                break
        if len(gold_rows) >= 8:
            break
    gold_packet = cursor_gold_or_expected_is_not_authority(gold_rows)
    tie_rows: list[Any] = list(live.get("raster_tie_break_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_tie_break_receipts") or ():
            tie_rows.append(row)
            if len(tie_rows) >= 8:
                break
        if len(tie_rows) >= 8:
            break
    tie_packet = cursor_tie_break_is_not_authority(tie_rows)
    status_rows: list[Any] = list(live.get("raster_wall_candidate_status_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_wall_candidate_status_receipts") or ():
            status_rows.append(row)
            if len(status_rows) >= 8:
                break
        if len(status_rows) >= 8:
            break
    status_packet = cursor_wall_candidate_status_is_not_existence(status_rows)
    filename_rows: list[Any] = list(live.get("raster_filename_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_filename_receipts") or ():
            filename_rows.append(row)
            if len(filename_rows) >= 8:
                break
        if len(filename_rows) >= 8:
            break
    filename_packet = cursor_filename_or_project_name_is_not_prediction(
        filename_rows,
    )
    detection_rows: list[Any] = list(live.get("raster_detection_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_detection_receipts") or ():
            detection_rows.append(row)
            if len(detection_rows) >= 8:
                break
        if len(detection_rows) >= 8:
            break
    detection_packet = cursor_detection_is_not_measurement_authority(
        detection_rows,
    )
    ai_rows: list[Any] = list(live.get("raster_ai_output_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_ai_output_receipts") or ():
            ai_rows.append(row)
            if len(ai_rows) >= 8:
                break
        if len(ai_rows) >= 8:
            break
    ai_packet = cursor_ai_output_is_not_firm(ai_rows)
    abstain_rows: list[Any] = list(live.get("raster_abstain_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_abstain_receipts") or ():
            abstain_rows.append(row)
            if len(abstain_rows) >= 8:
                break
        if len(abstain_rows) >= 8:
            break
    abstain_packet = cursor_unknown_or_ambiguous_must_abstain(abstain_rows)
    face_rows: list[Any] = list(live.get("raster_room_face_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_room_face_receipts") or ():
            face_rows.append(row)
            if len(face_rows) >= 8:
                break
        if len(face_rows) >= 8:
            break
    face_packet = cursor_room_face_candidates_are_not_walls(face_rows)
    shadow_rows: list[Any] = list(live.get("raster_shadow_topology_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_shadow_topology_receipts") or ():
            shadow_rows.append(row)
            if len(shadow_rows) >= 8:
                break
        if len(shadow_rows) >= 8:
            break
    shadow_packet = cursor_new_topology_stays_in_shadow(shadow_rows)
    vocab_rows: list[Any] = list(live.get("raster_second_vocabulary_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_second_vocabulary_receipts") or ():
            vocab_rows.append(row)
            if len(vocab_rows) >= 8:
                break
        if len(vocab_rows) >= 8:
            break
    vocab_packet = cursor_second_vocabulary_is_not_authority(vocab_rows)
    retain_rows: list[Any] = list(live.get("raster_retained_candidate_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_retained_candidate_receipts") or ():
            retain_rows.append(row)
            if len(retain_rows) >= 8:
                break
        if len(retain_rows) >= 8:
            break
    retain_packet = cursor_retain_all_plausible_candidates(retain_rows)
    schema_rows: list[Any] = list(live.get("raster_second_schema_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_second_schema_receipts") or ():
            schema_rows.append(row)
            if len(schema_rows) >= 8:
                break
        if len(schema_rows) >= 8:
            break
    schema_packet = cursor_second_quantity_schema_is_not_authority(schema_rows)
    contract_rows: list[Any] = list(live.get("raster_evidence_contract_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_evidence_contract_receipts") or ():
            contract_rows.append(row)
            if len(contract_rows) >= 8:
                break
        if len(contract_rows) >= 8:
            break
    contract_packet = cursor_existing_evidence_contracts_are_required(
        contract_rows,
    )
    graph_rows: list[Any] = list(live.get("raster_second_graph_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_second_graph_receipts") or ():
            graph_rows.append(row)
            if len(graph_rows) >= 8:
                break
        if len(graph_rows) >= 8:
            break
    graph_packet = cursor_second_canonical_graph_is_not_authority(graph_rows)
    identity_rows: list[Any] = list(live.get("raster_source_identity_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_source_identity_receipts") or ():
            identity_rows.append(row)
            if len(identity_rows) >= 8:
                break
        if len(identity_rows) >= 8:
            break
    identity_packet = cursor_source_identity_ownership_is_required(identity_rows)
    over_rows: list[Any] = list(live.get("raster_wall_over_opening_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_wall_over_opening_receipts") or ():
            over_rows.append(row)
            if len(over_rows) >= 8:
                break
        if len(over_rows) >= 8:
            break
    over_packet = cursor_authenticated_opening_is_not_full_height_void(over_rows)
    provenance_rows: list[Any] = list(
        live.get("raster_primitive_provenance_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_primitive_provenance_receipts") or ():
            provenance_rows.append(row)
            if len(provenance_rows) >= 8:
                break
        if len(provenance_rows) >= 8:
            break
    provenance_packet = cursor_primitive_provenance_must_be_retained(
        provenance_rows,
    )
    endpoint_rows: list[Any] = list(live.get("raster_endpoint_id_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_endpoint_id_receipts") or ():
            endpoint_rows.append(row)
            if len(endpoint_rows) >= 8:
                break
        if len(endpoint_rows) >= 8:
            break
    endpoint_packet = cursor_endpoint_only_id_is_not_wall_identity(endpoint_rows)
    negative_rows: list[Any] = list(
        live.get("raster_negative_retention_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_negative_retention_receipts") or ():
            negative_rows.append(row)
            if len(negative_rows) >= 8:
                break
        if len(negative_rows) >= 8:
            break
    negative_packet = cursor_typed_negatives_do_not_delete_candidates(
        negative_rows,
    )
    proximity_rows: list[Any] = list(live.get("raster_proximity_bind_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_proximity_bind_receipts") or ():
            proximity_rows.append(row)
            if len(proximity_rows) >= 8:
                break
        if len(proximity_rows) >= 8:
            break
    proximity_packet = cursor_proximity_or_envelope_bind_is_not_host(
        proximity_rows,
    )
    typical_rows: list[Any] = list(live.get("raster_typical_default_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_typical_default_receipts") or ():
            typical_rows.append(row)
            if len(typical_rows) >= 8:
                break
        if len(typical_rows) >= 8:
            break
    typical_packet = cursor_typical_or_default_is_not_scale_or_height(typical_rows)
    gap_arc_rows: list[Any] = list(live.get("raster_gap_arc_tag_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_gap_arc_tag_receipts") or ():
            gap_arc_rows.append(row)
            if len(gap_arc_rows) >= 8:
                break
        if len(gap_arc_rows) >= 8:
            break
    gap_arc_packet = cursor_gap_arc_or_tag_does_not_fabricate_opening(gap_arc_rows)
    tune_rows: list[Any] = list(live.get("raster_threshold_tune_receipts") or ())
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_threshold_tune_receipts") or ():
            tune_rows.append(row)
            if len(tune_rows) >= 8:
                break
        if len(tune_rows) >= 8:
            break
    tune_packet = cursor_threshold_tuning_is_not_authority(tune_rows)
    commercial_rows: list[Any] = list(
        live.get("raster_commercial_row_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_commercial_row_receipts") or ():
            commercial_rows.append(row)
            if len(commercial_rows) >= 8:
                break
        if len(commercial_rows) >= 8:
            break
    commercial_packet = cursor_commercial_rows_stay_unpublished(commercial_rows)
    live_pred_rows: list[Any] = list(
        live.get("raster_live_prediction_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_live_prediction_receipts") or ():
            live_pred_rows.append(row)
            if len(live_pred_rows) >= 8:
                break
        if len(live_pred_rows) >= 8:
            break
    live_pred_packet = cursor_live_predictions_stay_unchanged(live_pred_rows)
    furniture_rows: list[Any] = list(
        live.get("raster_furniture_loop_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_furniture_loop_receipts") or ():
            furniture_rows.append(row)
            if len(furniture_rows) >= 8:
                break
        if len(furniture_rows) >= 8:
            break
    furniture_packet = cursor_furniture_loops_are_not_walls(furniture_rows)
    extract_pdf_rows: list[Any] = list(
        live.get("raster_extract_pdf_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_extract_pdf_receipts") or ():
            extract_pdf_rows.append(row)
            if len(extract_pdf_rows) >= 8:
                break
        if len(extract_pdf_rows) >= 8:
            break
    extract_pdf_packet = cursor_extract_from_pdf_is_not_raster_authority(
        extract_pdf_rows
    )
    table_role_rows: list[Any] = list(
        live.get("raster_table_role_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_table_role_receipts") or ():
            table_role_rows.append(row)
            if len(table_role_rows) >= 8:
                break
        if len(table_role_rows) >= 8:
            break
    table_role_packet = cursor_table_roles_are_not_walls(table_role_rows)
    grid_role_rows: list[Any] = list(
        live.get("raster_grid_role_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_grid_role_receipts") or ():
            grid_role_rows.append(row)
            if len(grid_role_rows) >= 8:
                break
        if len(grid_role_rows) >= 8:
            break
    grid_role_packet = cursor_grid_roles_are_not_walls(grid_role_rows)
    glazing_role_rows: list[Any] = list(
        live.get("raster_glazing_role_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_glazing_role_receipts") or ():
            glazing_role_rows.append(row)
            if len(glazing_role_rows) >= 8:
                break
        if len(glazing_role_rows) >= 8:
            break
    glazing_role_packet = cursor_glazing_roles_are_not_walls(glazing_role_rows)
    gap_width_rows: list[Any] = list(
        live.get("raster_gap_width_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_gap_width_receipts") or ():
            gap_width_rows.append(row)
            if len(gap_width_rows) >= 8:
                break
        if len(gap_width_rows) >= 8:
            break
    gap_width_packet = cursor_geometric_gap_width_is_not_authority(gap_width_rows)
    dim_role_rows: list[Any] = list(
        live.get("raster_dimension_role_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_dimension_role_receipts") or ():
            dim_role_rows.append(row)
            if len(dim_role_rows) >= 8:
                break
        if len(dim_role_rows) >= 8:
            break
    dim_role_packet = cursor_dimension_roles_are_not_walls(dim_role_rows)
    hatch_auth_rows: list[Any] = list(
        live.get("raster_hatch_tick_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_hatch_tick_receipts") or ():
            hatch_auth_rows.append(row)
            if len(hatch_auth_rows) >= 8:
                break
        if len(hatch_auth_rows) >= 8:
            break
    hatch_auth_packet = cursor_hatch_ticks_are_not_authority(hatch_auth_rows)
    count_area_rows: list[Any] = list(
        live.get("raster_count_area_default_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_count_area_default_receipts") or ():
            count_area_rows.append(row)
            if len(count_area_rows) >= 8:
                break
        if len(count_area_rows) >= 8:
            break
    count_area_packet = cursor_count_or_area_default_is_not_authority(
        count_area_rows
    )
    callout_rows: list[Any] = list(
        live.get("raster_one_number_callout_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_one_number_callout_receipts") or ():
            callout_rows.append(row)
            if len(callout_rows) >= 8:
                break
        if len(callout_rows) >= 8:
            break
    callout_packet = cursor_one_number_callout_is_not_two_axis(callout_rows)
    approved_ht_rows: list[Any] = list(
        live.get("raster_user_approved_height_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_user_approved_height_receipts") or ():
            approved_ht_rows.append(row)
            if len(approved_ht_rows) >= 8:
                break
        if len(approved_ht_rows) >= 8:
            break
    approved_ht_packet = cursor_user_approved_assumed_height_is_not_firm(
        approved_ht_rows
    )
    signed_out_rows: list[Any] = list(
        live.get("raster_signed_output_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_signed_output_receipts") or ():
            signed_out_rows.append(row)
            if len(signed_out_rows) >= 8:
                break
        if len(signed_out_rows) >= 8:
            break
    signed_out_packet = cursor_signed_output_bytes_stay_identical(signed_out_rows)
    truth_sep_rows: list[Any] = list(
        live.get("raster_truth_separation_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_truth_separation_receipts") or ():
            truth_sep_rows.append(row)
            if len(truth_sep_rows) >= 8:
                break
        if len(truth_sep_rows) >= 8:
            break
    truth_sep_packet = cursor_production_and_benchmark_stay_separated(
        truth_sep_rows
    )
    unnamed_ht_rows: list[Any] = list(
        live.get("raster_unnamed_default_height_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unnamed_default_height_receipts") or ():
            unnamed_ht_rows.append(row)
            if len(unnamed_ht_rows) >= 8:
                break
        if len(unnamed_ht_rows) >= 8:
            break
    unnamed_ht_packet = cursor_unnamed_default_height_is_not_firm(unnamed_ht_rows)
    scorer_tol_rows: list[Any] = list(
        live.get("raster_scorer_tolerance_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_scorer_tolerance_receipts") or ():
            scorer_tol_rows.append(row)
            if len(scorer_tol_rows) >= 8:
                break
        if len(scorer_tol_rows) >= 8:
            break
    scorer_tol_packet = cursor_scorer_tolerance_is_not_authority(scorer_tol_rows)
    dev_score_rows: list[Any] = list(
        live.get("raster_development_score_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_development_score_receipts") or ():
            dev_score_rows.append(row)
            if len(dev_score_rows) >= 8:
                break
        if len(dev_score_rows) >= 8:
            break
    dev_score_packet = cursor_development_score_is_not_authority(dev_score_rows)
    bench_map_rows: list[Any] = list(
        live.get("raster_benchmark_mapping_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_benchmark_mapping_receipts") or ():
            bench_map_rows.append(row)
            if len(bench_map_rows) >= 8:
                break
        if len(bench_map_rows) >= 8:
            break
    bench_map_packet = cursor_benchmark_mapping_is_not_prediction(bench_map_rows)
    share_seg_rows: list[Any] = list(
        live.get("raster_shared_segment_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_shared_segment_receipts") or ():
            share_seg_rows.append(row)
            if len(share_seg_rows) >= 8:
                break
        if len(share_seg_rows) >= 8:
            break
    share_seg_packet = cursor_shared_source_segments_are_not_two_walls(
        share_seg_rows
    )
    len_disc_rows: list[Any] = list(
        live.get("raster_length_discard_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_length_discard_receipts") or ():
            len_disc_rows.append(row)
            if len(len_disc_rows) >= 8:
                break
        if len(len_disc_rows) >= 8:
            break
    len_disc_packet = cursor_length_is_not_a_discard_reason(len_disc_rows)
    owned_ht_rows: list[Any] = list(
        live.get("raster_owned_height_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_owned_height_receipts") or ():
            owned_ht_rows.append(row)
            if len(owned_ht_rows) >= 8:
                break
        if len(owned_ht_rows) >= 8:
            break
    owned_ht_packet = cursor_owned_height_evidence_is_required(owned_ht_rows)
    one_side_rows: list[Any] = list(
        live.get("raster_one_sided_host_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_one_sided_host_receipts") or ():
            one_side_rows.append(row)
            if len(one_side_rows) >= 8:
                break
        if len(one_side_rows) >= 8:
            break
    one_side_packet = cursor_one_sided_adjacency_is_not_host(one_side_rows)
    orient_rows: list[Any] = list(
        live.get("raster_orientation_conflict_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_orientation_conflict_receipts") or ():
            orient_rows.append(row)
            if len(orient_rows) >= 8:
                break
        if len(orient_rows) >= 8:
            break
    orient_packet = cursor_orientation_conflict_is_not_hosted_span(orient_rows)
    miss_jamb_rows: list[Any] = list(
        live.get("raster_missing_jamb_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_missing_jamb_receipts") or ():
            miss_jamb_rows.append(row)
            if len(miss_jamb_rows) >= 8:
                break
        if len(miss_jamb_rows) >= 8:
            break
    miss_jamb_packet = cursor_missing_jamb_is_not_hosted_span(miss_jamb_rows)
    inv_cent_rows: list[Any] = list(
        live.get("raster_invalid_centerline_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_invalid_centerline_receipts") or ():
            inv_cent_rows.append(row)
            if len(inv_cent_rows) >= 8:
                break
        if len(inv_cent_rows) >= 8:
            break
    inv_cent_packet = cursor_invalid_centerline_is_not_length(inv_cent_rows)
    id_mis_rows: list[Any] = list(
        live.get("raster_identity_mismatch_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_identity_mismatch_receipts") or ():
            id_mis_rows.append(row)
            if len(id_mis_rows) >= 8:
                break
        if len(id_mis_rows) >= 8:
            break
    id_mis_packet = cursor_identity_mismatch_is_not_length(id_mis_rows)
    meas_abs_rows: list[Any] = list(
        live.get("raster_measurement_input_abstain_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_measurement_input_abstain_receipts") or ():
            meas_abs_rows.append(row)
            if len(meas_abs_rows) >= 8:
                break
        if len(meas_abs_rows) >= 8:
            break
    meas_abs_packet = cursor_measurement_input_abstain_is_not_length(meas_abs_rows)
    phys_ex_rows: list[Any] = list(
        live.get("raster_physical_existence_atom_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_physical_existence_atom_receipts") or ():
            phys_ex_rows.append(row)
            if len(phys_ex_rows) >= 8:
                break
        if len(phys_ex_rows) >= 8:
            break
    phys_ex_packet = cursor_physical_existence_atom_is_required(phys_ex_rows)
    tiny_lp_rows: list[Any] = list(
        live.get("raster_tiny_loop_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_tiny_loop_receipts") or ():
            tiny_lp_rows.append(row)
            if len(tiny_lp_rows) >= 8:
                break
        if len(tiny_lp_rows) >= 8:
            break
    tiny_lp_packet = cursor_tiny_or_untraceable_loop_is_not_room(tiny_lp_rows)
    uns_vp_rows: list[Any] = list(
        live.get("raster_unsafe_viewport_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unsafe_viewport_receipts") or ():
            uns_vp_rows.append(row)
            if len(uns_vp_rows) >= 8:
                break
        if len(uns_vp_rows) >= 8:
            break
    uns_vp_packet = cursor_unsafe_viewport_is_not_topology(uns_vp_rows)
    junc_rv_rows: list[Any] = list(
        live.get("raster_junction_review_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_junction_review_receipts") or ():
            junc_rv_rows.append(row)
            if len(junc_rv_rows) >= 8:
                break
        if len(junc_rv_rows) >= 8:
            break
    junc_rv_packet = cursor_junction_review_is_not_chain(junc_rv_rows)
    dash_ly_rows: list[Any] = list(
        live.get("raster_dashed_layer_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_dashed_layer_receipts") or ():
            dash_ly_rows.append(row)
            if len(dash_ly_rows) >= 8:
                break
        if len(dash_ly_rows) >= 8:
            break
    dash_ly_packet = cursor_dashed_or_layer_metadata_is_not_discard(dash_ly_rows)
    sc_bind_rows: list[Any] = list(
        live.get("raster_scale_binding_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_scale_binding_receipts") or ():
            sc_bind_rows.append(row)
            if len(sc_bind_rows) >= 8:
                break
        if len(sc_bind_rows) >= 8:
            break
    sc_bind_packet = cursor_scale_binding_requires_firm_measurement(sc_bind_rows)
    unp_dang_rows: list[Any] = list(
        live.get("raster_dangling_end_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_dangling_end_receipts") or ():
            unp_dang_rows.append(row)
            if len(unp_dang_rows) >= 8:
                break
        if len(unp_dang_rows) >= 8:
            break
    unp_dang_packet = cursor_unpaired_dangling_end_is_not_host(unp_dang_rows)
    st_conf_rows: list[Any] = list(
        live.get("raster_stale_conflict_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_stale_conflict_receipts") or ():
            st_conf_rows.append(row)
            if len(st_conf_rows) >= 8:
                break
        if len(st_conf_rows) >= 8:
            break
    st_conf_packet = cursor_stale_or_conflicting_must_abstain(st_conf_rows)
    typ_dw_rows: list[Any] = list(
        live.get("raster_typical_door_width_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_typical_door_width_receipts") or ():
            typ_dw_rows.append(row)
            if len(typ_dw_rows) >= 8:
                break
        if len(typ_dw_rows) >= 8:
            break
    typ_dw_packet = cursor_typical_door_width_is_not_scale(typ_dw_rows)
    gen_fig_rows: list[Any] = list(
        live.get("raster_generic_figured_dimension_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_generic_figured_dimension_receipts") or ():
            gen_fig_rows.append(row)
            if len(gen_fig_rows) >= 8:
                break
        if len(gen_fig_rows) >= 8:
            break
    gen_fig_packet = cursor_generic_figured_dimension_is_not_firm(gen_fig_rows)
    l_corn_rows: list[Any] = list(
        live.get("raster_l_corner_endpoint_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_l_corner_endpoint_receipts") or ():
            l_corn_rows.append(row)
            if len(l_corn_rows) >= 8:
                break
        if len(l_corn_rows) >= 8:
            break
    l_corn_packet = cursor_l_corner_or_endpoint_is_not_chain(l_corn_rows)
    two_wh_rows: list[Any] = list(
        live.get("raster_two_wall_host_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_two_wall_host_receipts") or ():
            two_wh_rows.append(row)
            if len(two_wh_rows) >= 8:
                break
        if len(two_wh_rows) >= 8:
            break
    two_wh_packet = cursor_two_wall_host_is_ambiguous(two_wh_rows)
    g_bar_rows: list[Any] = list(
        live.get("raster_graphic_scale_bar_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_graphic_scale_bar_receipts") or ():
            g_bar_rows.append(row)
            if len(g_bar_rows) >= 8:
                break
        if len(g_bar_rows) >= 8:
            break
    g_bar_packet = cursor_graphic_scale_bar_is_not_page_scale(g_bar_rows)
    cid_lb_rows: list[Any] = list(
        live.get("raster_cid_decoded_label_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_cid_decoded_label_receipts") or ():
            cid_lb_rows.append(row)
            if len(cid_lb_rows) >= 8:
                break
        if len(cid_lb_rows) >= 8:
            break
    cid_lb_packet = cursor_cid_decoded_label_is_not_firm(cid_lb_rows)
    der_vp_rows: list[Any] = list(
        live.get("raster_derived_viewport_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_derived_viewport_receipts") or ():
            der_vp_rows.append(row)
            if len(der_vp_rows) >= 8:
                break
        if len(der_vp_rows) >= 8:
            break
    der_vp_packet = cursor_derived_viewport_is_not_firm(der_vp_rows)
    non_rw_rows: list[Any] = list(
        live.get("raster_non_representative_wall_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_non_representative_wall_receipts") or ():
            non_rw_rows.append(row)
            if len(non_rw_rows) >= 8:
                break
        if len(non_rw_rows) >= 8:
            break
    non_rw_packet = cursor_non_representative_wall_must_not_publish(non_rw_rows)
    ent_st_rows: list[Any] = list(
        live.get("raster_entity_status_disagreement_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_entity_status_disagreement_receipts") or ():
            ent_st_rows.append(row)
            if len(ent_st_rows) >= 8:
                break
        if len(ent_st_rows) >= 8:
            break
    ent_st_packet = cursor_entity_status_disagreement_is_rejected(ent_st_rows)
    sh_gr_rows: list[Any] = list(
        live.get("raster_shadow_graph_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_shadow_graph_receipts") or ():
            sh_gr_rows.append(row)
            if len(sh_gr_rows) >= 8:
                break
        if len(sh_gr_rows) >= 8:
            break
    sh_gr_packet = cursor_shadow_graph_is_not_firm(sh_gr_rows)
    rej_cr_rows: list[Any] = list(
        live.get("raster_rejected_crossing_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_rejected_crossing_receipts") or ():
            rej_cr_rows.append(row)
            if len(rej_cr_rows) >= 8:
                break
        if len(rej_cr_rows) >= 8:
            break
    rej_cr_packet = cursor_rejected_crossing_is_not_chain(rej_cr_rows)
    un_jnc_rows: list[Any] = list(
        live.get("raster_unresolved_junction_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unresolved_junction_receipts") or ():
            un_jnc_rows.append(row)
            if len(un_jnc_rows) >= 8:
                break
        if len(un_jnc_rows) >= 8:
            break
    un_jnc_packet = cursor_unresolved_junction_is_not_chain(un_jnc_rows)
    def_ht_rows: list[Any] = list(
        live.get("raster_default_ceiling_height_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_default_ceiling_height_receipts") or ():
            def_ht_rows.append(row)
            if len(def_ht_rows) >= 8:
                break
        if len(def_ht_rows) >= 8:
            break
    def_ht_packet = cursor_default_ceiling_height_is_not_firm(def_ht_rows)
    jh_blk_rows: list[Any] = list(
        live.get("raster_jobhub_blocked_row_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_jobhub_blocked_row_receipts") or ():
            jh_blk_rows.append(row)
            if len(jh_blk_rows) >= 8:
                break
        if len(jh_blk_rows) >= 8:
            break
    jh_blk_packet = cursor_jobhub_blocked_row_is_refused(jh_blk_rows)
    txt_fr_rows: list[Any] = list(
        live.get("raster_text_frame_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_text_frame_receipts") or ():
            txt_fr_rows.append(row)
            if len(txt_fr_rows) >= 8:
                break
        if len(txt_fr_rows) >= 8:
            break
    txt_fr_packet = cursor_text_frame_is_not_a_discard(txt_fr_rows)
    xp_auth_rows: list[Any] = list(
        live.get("raster_cross_project_authority_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_cross_project_authority_receipts") or ():
            xp_auth_rows.append(row)
            if len(xp_auth_rows) >= 8:
                break
        if len(xp_auth_rows) >= 8:
            break
    xp_auth_packet = cursor_cross_project_authority_is_rejected(xp_auth_rows)
    st_sgn_rows: list[Any] = list(
        live.get("raster_stale_signed_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_stale_signed_receipts") or ():
            st_sgn_rows.append(row)
            if len(st_sgn_rows) >= 8:
                break
        if len(st_sgn_rows) >= 8:
            break
    st_sgn_packet = cursor_stale_signed_receipt_is_not_authority(st_sgn_rows)
    sil_id_rows: list[Any] = list(
        live.get("raster_silent_identity_conflict_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_silent_identity_conflict_receipts") or ():
            sil_id_rows.append(row)
            if len(sil_id_rows) >= 8:
                break
        if len(sil_id_rows) >= 8:
            break
    sil_id_packet = cursor_silent_identity_conflict_must_abstain(sil_id_rows)
    op_uni_rows: list[Any] = list(
        live.get("raster_partial_opening_universe_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_partial_opening_universe_receipts") or ():
            op_uni_rows.append(row)
            if len(op_uni_rows) >= 8:
                break
        if len(op_uni_rows) >= 8:
            break
    op_uni_packet = cursor_partial_opening_universe_is_not_count(op_uni_rows)
    cm_rcp_rows: list[Any] = list(
        live.get("raster_commit_receipt_bypass_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_commit_receipt_bypass_receipts") or ():
            cm_rcp_rows.append(row)
            if len(cm_rcp_rows) >= 8:
                break
        if len(cm_rcp_rows) >= 8:
            break
    cm_rcp_packet = cursor_commit_receipt_bypass_is_rejected(cm_rcp_rows)
    nest_js_rows: list[Any] = list(
        live.get("raster_duplicated_nested_json_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_duplicated_nested_json_receipts") or ():
            nest_js_rows.append(row)
            if len(nest_js_rows) >= 8:
                break
        if len(nest_js_rows) >= 8:
            break
    nest_js_packet = cursor_duplicated_nested_json_must_abstain(nest_js_rows)
    howb_rows: list[Any] = list(
        live.get("raster_hosted_opening_wall_binding_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_hosted_opening_wall_binding_receipts") or ():
            howb_rows.append(row)
            if len(howb_rows) >= 8:
                break
        if len(howb_rows) >= 8:
            break
    howb_packet = cursor_hosted_opening_wall_binding_is_diagnostic(howb_rows)
    rk_cor_rows: list[Any] = list(
        live.get("raster_ranking_corroborated_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_ranking_corroborated_receipts") or ():
            rk_cor_rows.append(row)
            if len(rk_cor_rows) >= 8:
                break
        if len(rk_cor_rows) >= 8:
            break
    rk_cor_packet = cursor_ranking_corroborated_is_not_host(rk_cor_rows)
    def_28_rows: list[Any] = list(
        live.get("raster_default_two_point_eight_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_default_two_point_eight_receipts") or ():
            def_28_rows.append(row)
            if len(def_28_rows) >= 8:
                break
        if len(def_28_rows) >= 8:
            break
    def_28_packet = cursor_default_two_point_eight_is_not_firm(def_28_rows)
    w10_tk_rows: list[Any] = list(
        live.get("raster_w10_takeoff_eligible_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w10_takeoff_eligible_receipts") or ():
            w10_tk_rows.append(row)
            if len(w10_tk_rows) >= 8:
                break
        if len(w10_tk_rows) >= 8:
            break
    w10_tk_packet = cursor_w10_takeoff_eligible_stays_false(w10_tk_rows)
    op_knd_rows: list[Any] = list(
        live.get("raster_unproven_opening_kind_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unproven_opening_kind_receipts") or ():
            op_knd_rows.append(row)
            if len(op_knd_rows) >= 8:
                break
        if len(op_knd_rows) >= 8:
            break
    op_knd_packet = cursor_unproven_opening_kind_is_not_firm(op_knd_rows)
    sr_fac_rows: list[Any] = list(
        live.get("raster_unpublished_source_room_face_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unpublished_source_room_face_receipts") or ():
            sr_fac_rows.append(row)
            if len(sr_fac_rows) >= 8:
                break
        if len(sr_fac_rows) >= 8:
            break
    sr_fac_packet = cursor_unpublished_source_room_face_is_not_finish(sr_fac_rows)
    ms_hst_rows: list[Any] = list(
        live.get("raster_missing_host_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_missing_host_receipts") or ():
            ms_hst_rows.append(row)
            if len(ms_hst_rows) >= 8:
                break
        if len(ms_hst_rows) >= 8:
            break
    ms_hst_packet = cursor_missing_host_is_not_opening(ms_hst_rows)
    un_frm_rows: list[Any] = list(
        live.get("raster_unproven_frame_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unproven_frame_receipts") or ():
            un_frm_rows.append(row)
            if len(un_frm_rows) >= 8:
                break
        if len(un_frm_rows) >= 8:
            break
    un_frm_packet = cursor_unproven_frame_is_not_opening(un_frm_rows)
    el_frm_rows: list[Any] = list(
        live.get("raster_elevation_frame_area_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_elevation_frame_area_receipts") or ():
            el_frm_rows.append(row)
            if len(el_frm_rows) >= 8:
                break
        if len(el_frm_rows) >= 8:
            break
    el_frm_packet = cursor_elevation_frame_area_is_not_firm(el_frm_rows)
    dg_sub_rows: list[Any] = list(
        live.get("raster_diagnostic_substage_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_diagnostic_substage_receipts") or ():
            dg_sub_rows.append(row)
            if len(dg_sub_rows) >= 8:
                break
        if len(dg_sub_rows) >= 8:
            break
    dg_sub_packet = cursor_diagnostic_substage_is_not_score(dg_sub_rows)
    rm_out_rows: list[Any] = list(
        live.get("raster_unpublished_room_outline_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unpublished_room_outline_receipts") or ():
            rm_out_rows.append(row)
            if len(rm_out_rows) >= 8:
                break
        if len(rm_out_rows) >= 8:
            break
    rm_out_packet = cursor_unpublished_room_outline_is_not_finish(rm_out_rows)
    as_edh_rows: list[Any] = list(
        live.get("raster_assumed_external_door_height_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_assumed_external_door_height_receipts") or ():
            as_edh_rows.append(row)
            if len(as_edh_rows) >= 8:
                break
        if len(as_edh_rows) >= 8:
            break
    as_edh_packet = cursor_assumed_external_door_height_is_not_firm(as_edh_rows)
    cd_top_rows: list[Any] = list(
        live.get("raster_candidate_topology_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_candidate_topology_receipts") or ():
            cd_top_rows.append(row)
            if len(cd_top_rows) >= 8:
                break
        if len(cd_top_rows) >= 8:
            break
    cd_top_packet = cursor_candidate_topology_is_not_firm(cd_top_rows)
    fn_def_rows: list[Any] = list(
        live.get("raster_unpublished_finish_definition_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unpublished_finish_definition_receipts") or ():
            fn_def_rows.append(row)
            if len(fn_def_rows) >= 8:
                break
        if len(fn_def_rows) >= 8:
            break
    fn_def_packet = cursor_unpublished_finish_definition_is_not_occurrence(fn_def_rows)
    in_sch_rows: list[Any] = list(
        live.get("raster_incomplete_schedule_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_incomplete_schedule_receipts") or ():
            in_sch_rows.append(row)
            if len(in_sch_rows) >= 8:
                break
        if len(in_sch_rows) >= 8:
            break
    in_sch_packet = cursor_incomplete_schedule_is_not_count(in_sch_rows)
    ud_rpk_rows: list[Any] = list(
        live.get("raster_undocumented_raked_pitch_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_undocumented_raked_pitch_receipts") or ():
            ud_rpk_rows.append(row)
            if len(ud_rpk_rows) >= 8:
                break
        if len(ud_rpk_rows) >= 8:
            break
    ud_rpk_packet = cursor_undocumented_raked_pitch_is_not_firm(ud_rpk_rows)
    cl_ifr_rows: list[Any] = list(
        live.get("raster_ceiling_without_independent_frame_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_ceiling_without_independent_frame_receipts") or ():
            cl_ifr_rows.append(row)
            if len(cl_ifr_rows) >= 8:
                break
        if len(cl_ifr_rows) >= 8:
            break
    cl_ifr_packet = cursor_ceiling_plan_without_independent_frame_is_not_firm(cl_ifr_rows)
    fl_vod_rows: list[Any] = list(
        live.get("raster_fill_without_void_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_fill_without_void_receipts") or ():
            fl_vod_rows.append(row)
            if len(fl_vod_rows) >= 8:
                break
        if len(fl_vod_rows) >= 8:
            break
    fl_vod_packet = cursor_fill_without_void_is_not_opening(fl_vod_rows)
    sch_ty_rows: list[Any] = list(
        live.get("raster_schedule_type_without_opening_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_schedule_type_without_opening_receipts") or ():
            sch_ty_rows.append(row)
            if len(sch_ty_rows) >= 8:
                break
        if len(sch_ty_rows) >= 8:
            break
    sch_ty_packet = cursor_schedule_type_is_not_opening(sch_ty_rows)
    cs_reg_rows: list[Any] = list(
        live.get("raster_competing_cross_sheet_registration_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_competing_cross_sheet_registration_receipts") or ():
            cs_reg_rows.append(row)
            if len(cs_reg_rows) >= 8:
                break
        if len(cs_reg_rows) >= 8:
            break
    cs_reg_packet = cursor_competing_cross_sheet_registration_is_not_firm(cs_reg_rows)
    wh_ord_rows: list[Any] = list(
        live.get("raster_unordered_width_height_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unordered_width_height_receipts") or ():
            wh_ord_rows.append(row)
            if len(wh_ord_rows) >= 8:
                break
        if len(wh_ord_rows) >= 8:
            break
    wh_ord_packet = cursor_unordered_width_height_is_not_two_axis(wh_ord_rows)
    pl_flr_rows: list[Any] = list(
        live.get("raster_plain_floor_area_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_plain_floor_area_receipts") or ():
            pl_flr_rows.append(row)
            if len(pl_flr_rows) >= 8:
                break
        if len(pl_flr_rows) >= 8:
            break
    pl_flr_packet = cursor_plain_floor_area_is_not_finish(pl_flr_rows)
    w5_far_rows: list[Any] = list(
        live.get("raster_w5_floor_area_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w5_floor_area_receipts") or ():
            w5_far_rows.append(row)
            if len(w5_far_rows) >= 8:
                break
        if len(w5_far_rows) >= 8:
            break
    w5_far_packet = cursor_w5_floor_area_is_not_quantity(w5_far_rows)
    fg_are_rows: list[Any] = list(
        live.get("raster_figured_area_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_figured_area_receipts") or ():
            fg_are_rows.append(row)
            if len(fg_are_rows) >= 8:
                break
        if len(fg_are_rows) >= 8:
            break
    fg_are_packet = cursor_figured_area_is_not_opening(fg_are_rows)
    w10_dd_rows: list[Any] = list(
        live.get("raster_w10_deduction_authority_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w10_deduction_authority_receipts") or ():
            w10_dd_rows.append(row)
            if len(w10_dd_rows) >= 8:
                break
        if len(w10_dd_rows) >= 8:
            break
    w10_dd_packet = cursor_w10_deduction_authority_stays_false(w10_dd_rows)
    w9_mut_rows: list[Any] = list(
        live.get("raster_w9_topology_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w9_topology_receipts") or ():
            w9_mut_rows.append(row)
            if len(w9_mut_rows) >= 8:
                break
        if len(w9_mut_rows) >= 8:
            break
    w9_mut_packet = cursor_w9_does_not_mutate_topology(w9_mut_rows)
    w4_len_rows: list[Any] = list(
        live.get("raster_w4_length_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w4_length_receipts") or ():
            w4_len_rows.append(row)
            if len(w4_len_rows) >= 8:
                break
        if len(w4_len_rows) >= 8:
            break
    w4_len_packet = cursor_w4_length_is_not_quantity(w4_len_rows)
    w4_thk_rows: list[Any] = list(
        live.get("raster_w4_thickness_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w4_thickness_receipts") or ():
            w4_thk_rows.append(row)
            if len(w4_thk_rows) >= 8:
                break
        if len(w4_thk_rows) >= 8:
            break
    w4_thk_packet = cursor_w4_thickness_is_not_authority(w4_thk_rows)
    fn_wal_rows: list[Any] = list(
        live.get("raster_finish_under_wall_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_finish_under_wall_receipts") or ():
            fn_wal_rows.append(row)
            if len(fn_wal_rows) >= 8:
                break
        if len(fn_wal_rows) >= 8:
            break
    fn_wal_packet = cursor_finish_under_wall_is_not_finish(fn_wal_rows)
    w10_ht_rows: list[Any] = list(
        live.get("raster_w10_height_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w10_height_receipts") or ():
            w10_ht_rows.append(row)
            if len(w10_ht_rows) >= 8:
                break
        if len(w10_ht_rows) >= 8:
            break
    w10_ht_packet = cursor_w10_height_is_not_quantity(w10_ht_rows)
    w10_opn_rows: list[Any] = list(
        live.get("raster_w10_openings_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w10_openings_receipts") or ():
            w10_opn_rows.append(row)
            if len(w10_opn_rows) >= 8:
                break
        if len(w10_opn_rows) >= 8:
            break
    w10_opn_packet = cursor_w10_openings_are_not_universe(w10_opn_rows)
    ms_snp_rows: list[Any] = list(
        live.get("raster_multiple_snapshot_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_multiple_snapshot_receipts") or ():
            ms_snp_rows.append(row)
            if len(ms_snp_rows) >= 8:
                break
        if len(ms_snp_rows) >= 8:
            break
    ms_snp_packet = cursor_multiple_snapshots_are_never_aliased(ms_snp_rows)
    w7_hst_rows: list[Any] = list(
        live.get("raster_w7_host_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_w7_host_receipts") or ():
            w7_hst_rows.append(row)
            if len(w7_hst_rows) >= 8:
                break
        if len(w7_hst_rows) >= 8:
            break
    w7_hst_packet = cursor_w7_host_is_not_opening(w7_hst_rows)
    dp_wid_rows: list[Any] = list(
        live.get("raster_duplicate_wall_id_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_duplicate_wall_id_receipts") or ():
            dp_wid_rows.append(row)
            if len(dp_wid_rows) >= 8:
                break
        if len(dp_wid_rows) >= 8:
            break
    dp_wid_packet = cursor_duplicate_wall_ids_must_abstain(dp_wid_rows)
    ov_seg_rows: list[Any] = list(
        live.get("raster_overlapping_source_segment_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_overlapping_source_segment_receipts") or ():
            ov_seg_rows.append(row)
            if len(ov_seg_rows) >= 8:
                break
        if len(ov_seg_rows) >= 8:
            break
    ov_seg_packet = cursor_overlapping_source_segments_must_abstain(ov_seg_rows)
    vp_lvl_rows: list[Any] = list(
        live.get("raster_bare_viewport_level_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_bare_viewport_level_receipts") or ():
            vp_lvl_rows.append(row)
            if len(vp_lvl_rows) >= 8:
                break
        if len(vp_lvl_rows) >= 8:
            break
    vp_lvl_packet = cursor_bare_viewport_or_level_is_not_distinct(vp_lvl_rows)
    ph_ids_rows: list[Any] = list(
        live.get("raster_physical_identities_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_physical_identities_receipts") or ():
            ph_ids_rows.append(row)
            if len(ph_ids_rows) >= 8:
                break
        if len(ph_ids_rows) >= 8:
            break
    ph_ids_packet = cursor_physical_identities_are_required(ph_ids_rows)
    lg_def_rows: list[Any] = list(
        live.get("raster_legacy_default_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_legacy_default_receipts") or ():
            lg_def_rows.append(row)
            if len(lg_def_rows) >= 8:
                break
        if len(lg_def_rows) >= 8:
            break
    lg_def_packet = cursor_legacy_default_is_not_firm(lg_def_rows)
    sc_uni_rows: list[Any] = list(
        live.get("raster_scale_binding_universe_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_scale_binding_universe_receipts") or ():
            sc_uni_rows.append(row)
            if len(sc_uni_rows) >= 8:
                break
        if len(sc_uni_rows) >= 8:
            break
    sc_uni_packet = cursor_scale_binding_universe_must_be_complete(sc_uni_rows)
    df_col_rows: list[Any] = list(
        live.get("raster_default_collector_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_default_collector_receipts") or ():
            df_col_rows.append(row)
            if len(df_col_rows) >= 8:
                break
        if len(df_col_rows) >= 8:
            break
    df_col_packet = cursor_default_collector_keeps_behavior(df_col_rows)
    hs_bdy_rows: list[Any] = list(
        live.get("raster_historical_body_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_historical_body_receipts") or ():
            hs_bdy_rows.append(row)
            if len(hs_bdy_rows) >= 8:
                break
        if len(hs_bdy_rows) >= 8:
            break
    hs_bdy_packet = cursor_historical_bodies_are_retained(hs_bdy_rows)
    pb_cnt_rows: list[Any] = list(
        live.get("raster_published_count_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_published_count_receipts") or ():
            pb_cnt_rows.append(row)
            if len(pb_cnt_rows) >= 8:
                break
        if len(pb_cnt_rows) >= 8:
            break
    pb_cnt_packet = cursor_published_count_is_not_new_recovery(pb_cnt_rows)
    ap_are_rows: list[Any] = list(
        live.get("raster_append_only_area_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_append_only_area_receipts") or ():
            ap_are_rows.append(row)
            if len(ap_are_rows) >= 8:
                break
        if len(ap_are_rows) >= 8:
            break
    ap_are_packet = cursor_append_only_area_is_not_new_count(ap_are_rows)
    nf_pg_rows: list[Any] = list(
        live.get("raster_non_floor_plan_page_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_non_floor_plan_page_receipts") or ():
            nf_pg_rows.append(row)
            if len(nf_pg_rows) >= 8:
                break
        if len(nf_pg_rows) >= 8:
            break
    nf_pg_packet = cursor_non_floor_plan_page_is_not_recovery(nf_pg_rows)
    nw_tot_rows: list[Any] = list(
        live.get("raster_published_net_wall_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_published_net_wall_receipts") or ():
            nw_tot_rows.append(row)
            if len(nw_tot_rows) >= 8:
                break
        if len(nw_tot_rows) >= 8:
            break
    nw_tot_packet = cursor_published_net_wall_is_not_new_recovery(nw_tot_rows)
    sh_spn_rows: list[Any] = list(
        live.get("raster_shadow_hosted_span_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_shadow_hosted_span_receipts") or ():
            sh_spn_rows.append(row)
            if len(sh_spn_rows) >= 8:
                break
        if len(sh_spn_rows) >= 8:
            break
    sh_spn_packet = cursor_shadow_hosted_span_is_not_firm(sh_spn_rows)
    un_opn_rows: list[Any] = list(
        live.get("raster_unsupported_opening_area_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unsupported_opening_area_receipts") or ():
            un_opn_rows.append(row)
            if len(un_opn_rows) >= 8:
                break
        if len(un_opn_rows) >= 8:
            break
    un_opn_packet = cursor_unsupported_opening_area_is_not_recovery(un_opn_rows)
    he_fnd_rows: list[Any] = list(
        live.get("raster_hosted_evidence_found_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_hosted_evidence_found_receipts") or ():
            he_fnd_rows.append(row)
            if len(he_fnd_rows) >= 8:
                break
        if len(he_fnd_rows) >= 8:
            break
    he_fnd_packet = cursor_hosted_opening_evidence_found_is_not_firm(he_fnd_rows)
    he_abs_rows: list[Any] = list(
        live.get("raster_hosted_evidence_abstained_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_hosted_evidence_abstained_receipts") or ():
            he_abs_rows.append(row)
            if len(he_abs_rows) >= 8:
                break
        if len(he_abs_rows) >= 8:
            break
    he_abs_packet = cursor_hosted_opening_evidence_abstained_is_not_firm(he_abs_rows)
    op_shd_rows: list[Any] = list(
        live.get("raster_opening_provenance_shadow_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_opening_provenance_shadow_receipts") or ():
            op_shd_rows.append(row)
            if len(op_shd_rows) >= 8:
                break
        if len(op_shd_rows) >= 8:
            break
    op_shd_packet = cursor_opening_provenance_shadow_is_not_firm(op_shd_rows)
    od_rdy_rows: list[Any] = list(
        live.get("raster_opening_deduction_readiness_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_opening_deduction_readiness_receipts") or ():
            od_rdy_rows.append(row)
            if len(od_rdy_rows) >= 8:
                break
        if len(od_rdy_rows) >= 8:
            break
    od_rdy_packet = cursor_opening_deduction_readiness_is_not_firm(od_rdy_rows)
    nw_unw_rows: list[Any] = list(
        live.get("raster_unwired_wall_net_area_receipts") or ()
    )
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence") or {}
        if not isinstance(section, Mapping):
            continue
        for row in section.get("raster_unwired_wall_net_area_receipts") or ():
            nw_unw_rows.append(row)
            if len(nw_unw_rows) >= 8:
                break
        if len(nw_unw_rows) >= 8:
            break
    nw_unw_packet = cursor_unwired_wall_net_area_is_not_firm(nw_unw_rows)
    return {
        "page_roles": [
            dict(row) for row in (live.get("page_roles") or ())
            if isinstance(row, Mapping)
        ],
        "foreign_decoded_page_ids": list(live.get("foreign_decoded_page_ids") or ()),
        "finish_mark_typed_negatives": [
            dict(row) for row in (live.get("finish_mark_typed_negatives") or ())
            if isinstance(row, Mapping)
        ],
        "plan_sheet_finish_marks": [
            dict(row) for row in (live.get("plan_sheet_finish_marks") or ())
            if isinstance(row, Mapping)
        ],
        "plan_sheet_finish_code_counts": dict(counts) if isinstance(counts, Mapping) else {},
        "title_strip_room_names": sorted(set(names)),
        "label_rows": [
            dict(row) for row in (live.get("label_rows") or live.get("plan_sheet_room_label_receipts") or ())
            if isinstance(row, Mapping)
        ],
        "plan_sheet_mm_dimension_tokens": [
            dict(row) for row in (live.get("plan_sheet_mm_dimension_tokens") or ())
            if isinstance(row, Mapping)
        ],
        "plan_sheet_mm_dimension_tokens_exceed_safety_bound": bool(
            live.get("plan_sheet_mm_dimension_tokens_exceed_safety_bound")
        ),
        "same_native_block_dimension_tokens": [
            dict(row)
            for row in (live.get("same_native_block_dimension_tokens") or ())
            if isinstance(row, Mapping)
        ],
        "same_native_block_dimension_tokens_exceed_safety_bound": bool(
            live.get("same_native_block_dimension_tokens_exceed_safety_bound")
        ),
        "false_internal_wall_assumption_faces": false_walls[:512],
        "section_transition_gaps_pdf_pts": list(
            gap_packet.get("section_transition_gaps_pdf_pts") or ()
        )[:512],
        "label_parent_box_pages": list(
            parent_packet.get("label_parent_box_pages") or ()
        )[:64],
        "parent_box_is_wall": False,
        "parent_box_used_as_room_polygon": False,
        "same_native_block_label_code_pairs": list(
            pair_packet.get("same_native_block_label_code_pairs") or ()
        )[:512],
        "unique_pair": False,
        "unique_section_finish": False,
        "annotation_thin_runs_pdf_pts": list(
            annotation_packet.get("annotation_thin_runs_pdf_pts") or ()
        )[:512],
        "overlapping_raster_tile_faces_pdf_pts": list(
            overlap_packet.get("overlapping_raster_tile_faces_pdf_pts") or ()
        )[:256],
        "native_vector_overlay_pdf_pts": list(
            overlay_packet.get("native_vector_overlay_pdf_pts") or ()
        )[:512],
        "raster_vector_registration_receipts": list(
            registration_packet.get("raster_vector_registration_receipts") or ()
        )[:32],
        "internal_raster_wall_segments_pdf_pts": list(
            internal_packet.get("internal_raster_wall_segments_pdf_pts") or ()
        )[:512],
        "raster_t_junctions_pdf_pts": list(
            t_packet.get("raster_t_junctions_pdf_pts") or ()
        )[:512],
        "raster_corner_junctions_pdf_pts": list(
            corner_packet.get("raster_corner_junctions_pdf_pts") or ()
        )[:512],
        "raster_thickness_steps_pt": list(
            thickness_packet.get("raster_thickness_steps_pt") or ()
        )[:64],
        "double_line_vs_drafting_faces_pdf_pts": list(
            drafting_packet.get("double_line_vs_drafting_faces_pdf_pts") or ()
        )[:512],
        "isolated_raster_piers_pdf_pts": list(
            pier_packet.get("isolated_raster_piers_pdf_pts") or ()
        )[:256],
        "angled_raster_boundaries_pdf_pts": list(
            angled_packet.get("angled_raster_boundaries_pdf_pts") or ()
        )[:256],
        "competing_raster_perimeter_clusters": list(
            perimeter_packet.get("competing_raster_perimeter_clusters") or ()
        )[:256],
        "raster_coverage_discontinuities_pdf_pts": list(
            discontinuity_packet.get("raster_coverage_discontinuities_pdf_pts") or ()
        )[:256],
        "unresolved_raster_wall_segment_receipts": list(
            unresolved_packet.get("unresolved_raster_wall_segment_receipts") or ()
        )[:256],
        "raster_doorway_interruptions_pdf_pts": list(
            doorway_packet.get("raster_doorway_interruptions_pdf_pts") or ()
        )[:256],
        "raster_window_frame_linework_pdf_pts": list(
            window_packet.get("raster_window_frame_linework_pdf_pts") or ()
        )[:256],
        "raster_door_leaf_or_swing_pdf_pts": list(
            swing_packet.get("raster_door_leaf_or_swing_pdf_pts") or ()
        )[:256],
        "raster_slider_tracks_pdf_pts": list(
            slider_packet.get("raster_slider_tracks_pdf_pts") or ()
        )[:256],
        "raster_damaged_ink_pdf_pts": list(
            damaged_packet.get("raster_damaged_ink_pdf_pts") or ()
        )[:256],
        "raster_shared_pier_adjacent_openings_pdf_pts": list(
            shared_packet.get("raster_shared_pier_adjacent_openings_pdf_pts")
            or ()
        )[:256],
        "raster_topology_only_doorway_closures_pdf_pts": list(
            closure_packet.get("raster_topology_only_doorway_closures_pdf_pts")
            or ()
        )[:256],
        "raster_room_perimeter_gaps_pdf_pts": list(
            room_gap_packet.get("raster_room_perimeter_gaps_pdf_pts") or ()
        )[:256],
        "raster_styles_retained": list(
            style_packet.get("raster_styles_retained") or ()
        )[:16],
        "section_registration_handoffs": list(
            section_reg_packet.get("section_registration_handoffs") or ()
        )[:32],
        "max_inside_face_candidates": list(
            max_face_packet.get("max_inside_face_candidates") or ()
        )[:8],
        "raster_wall_band_faces_pdf_pts": list(
            wall_band_packet.get("raster_wall_band_faces_pdf_pts") or ()
        )[:512],
        "wall_vs_annotation_receipts": list(
            wall_vs_packet.get("wall_vs_annotation_receipts") or ()
        )[:8],
        "raster_short_returns_pdf_pts": list(
            short_return_packet.get("raster_short_returns_pdf_pts") or ()
        )[:256],
        "raster_interrupted_faces_pdf_pts": list(
            interrupted_packet.get("raster_interrupted_faces_pdf_pts") or ()
        )[:256],
        "raster_genuine_wall_gaps_pdf_pts": list(
            genuine_gap_packet.get("raster_genuine_wall_gaps_pdf_pts") or ()
        )[:256],
        "raster_budget_receipts": list(
            budget_packet.get("raster_budget_receipts") or ()
        )[:8],
        "protected_quantity_retention_receipts": list(
            retention_packet.get("protected_quantity_retention_receipts") or ()
        )[:8],
        "raster_max_handoff_receipts": list(
            max_handoff_packet.get("raster_max_handoff_receipts") or ()
        )[:8],
        "raster_colour_receipts": list(
            colour_packet.get("raster_colour_receipts") or ()
        )[:8],
        "raster_snap_receipts": list(
            snap_packet.get("raster_snap_receipts") or ()
        )[:8],
        "raster_non_wall_loop_receipts": list(
            loop_packet.get("raster_non_wall_loop_receipts") or ()
        )[:8],
        "raster_one_hop_receipts": list(
            one_hop_packet.get("raster_one_hop_receipts") or ()
        )[:8],
        "raster_ranking_receipts": list(
            ranking_packet.get("raster_ranking_receipts") or ()
        )[:8],
        "raster_opening_host_receipts": list(
            host_packet.get("raster_opening_host_receipts") or ()
        )[:8],
        "raster_assumed_receipts": list(
            assumed_packet.get("raster_assumed_receipts") or ()
        )[:8],
        "raster_title_block_scale_receipts": list(
            title_scale_packet.get("raster_title_block_scale_receipts") or ()
        )[:8],
        "raster_competing_scale_receipts": list(
            competing_scale_packet.get("raster_competing_scale_receipts") or ()
        )[:8],
        "raster_hosted_opening_receipts": list(
            hosted_packet.get("raster_hosted_opening_receipts") or ()
        )[:8],
        "raster_canonical_translation_receipts": list(
            translation_packet.get("raster_canonical_translation_receipts") or ()
        )[:8],
        "raster_gold_receipts": list(
            gold_packet.get("raster_gold_receipts") or ()
        )[:8],
        "raster_tie_break_receipts": list(
            tie_packet.get("raster_tie_break_receipts") or ()
        )[:8],
        "raster_wall_candidate_status_receipts": list(
            status_packet.get("raster_wall_candidate_status_receipts") or ()
        )[:8],
        "raster_filename_receipts": list(
            filename_packet.get("raster_filename_receipts") or ()
        )[:8],
        "raster_detection_receipts": list(
            detection_packet.get("raster_detection_receipts") or ()
        )[:8],
        "raster_ai_output_receipts": list(
            ai_packet.get("raster_ai_output_receipts") or ()
        )[:8],
        "raster_abstain_receipts": list(
            abstain_packet.get("raster_abstain_receipts") or ()
        )[:8],
        "raster_room_face_receipts": list(
            face_packet.get("raster_room_face_receipts") or ()
        )[:8],
        "raster_shadow_topology_receipts": list(
            shadow_packet.get("raster_shadow_topology_receipts") or ()
        )[:8],
        "raster_second_vocabulary_receipts": list(
            vocab_packet.get("raster_second_vocabulary_receipts") or ()
        )[:8],
        "raster_retained_candidate_receipts": list(
            retain_packet.get("raster_retained_candidate_receipts") or ()
        )[:8],
        "raster_second_schema_receipts": list(
            schema_packet.get("raster_second_schema_receipts") or ()
        )[:8],
        "raster_evidence_contract_receipts": list(
            contract_packet.get("raster_evidence_contract_receipts") or ()
        )[:8],
        "raster_second_graph_receipts": list(
            graph_packet.get("raster_second_graph_receipts") or ()
        )[:8],
        "raster_source_identity_receipts": list(
            identity_packet.get("raster_source_identity_receipts") or ()
        )[:8],
        "raster_wall_over_opening_receipts": list(
            over_packet.get("raster_wall_over_opening_receipts") or ()
        )[:8],
        "raster_primitive_provenance_receipts": list(
            provenance_packet.get("raster_primitive_provenance_receipts") or ()
        )[:8],
        "raster_endpoint_id_receipts": list(
            endpoint_packet.get("raster_endpoint_id_receipts") or ()
        )[:8],
        "raster_negative_retention_receipts": list(
            negative_packet.get("raster_negative_retention_receipts") or ()
        )[:8],
        "raster_proximity_bind_receipts": list(
            proximity_packet.get("raster_proximity_bind_receipts") or ()
        )[:8],
        "raster_typical_default_receipts": list(
            typical_packet.get("raster_typical_default_receipts") or ()
        )[:8],
        "raster_gap_arc_tag_receipts": list(
            gap_arc_packet.get("raster_gap_arc_tag_receipts") or ()
        )[:8],
        "raster_threshold_tune_receipts": list(
            tune_packet.get("raster_threshold_tune_receipts") or ()
        )[:8],
        "raster_commercial_row_receipts": list(
            commercial_packet.get("raster_commercial_row_receipts") or ()
        )[:8],
        "raster_live_prediction_receipts": list(
            live_pred_packet.get("raster_live_prediction_receipts") or ()
        )[:8],
        "raster_furniture_loop_receipts": list(
            furniture_packet.get("raster_furniture_loop_receipts") or ()
        )[:8],
        "raster_extract_pdf_receipts": list(
            extract_pdf_packet.get("raster_extract_pdf_receipts") or ()
        )[:8],
        "raster_table_role_receipts": list(
            table_role_packet.get("raster_table_role_receipts") or ()
        )[:8],
        "raster_grid_role_receipts": list(
            grid_role_packet.get("raster_grid_role_receipts") or ()
        )[:8],
        "raster_glazing_role_receipts": list(
            glazing_role_packet.get("raster_glazing_role_receipts") or ()
        )[:8],
        "raster_gap_width_receipts": list(
            gap_width_packet.get("raster_gap_width_receipts") or ()
        )[:8],
        "raster_dimension_role_receipts": list(
            dim_role_packet.get("raster_dimension_role_receipts") or ()
        )[:8],
        "raster_hatch_tick_receipts": list(
            hatch_auth_packet.get("raster_hatch_tick_receipts") or ()
        )[:8],
        "raster_count_area_default_receipts": list(
            count_area_packet.get("raster_count_area_default_receipts") or ()
        )[:8],
        "raster_one_number_callout_receipts": list(
            callout_packet.get("raster_one_number_callout_receipts") or ()
        )[:8],
        "raster_user_approved_height_receipts": list(
            approved_ht_packet.get("raster_user_approved_height_receipts") or ()
        )[:8],
        "raster_signed_output_receipts": list(
            signed_out_packet.get("raster_signed_output_receipts") or ()
        )[:8],
        "raster_truth_separation_receipts": list(
            truth_sep_packet.get("raster_truth_separation_receipts") or ()
        )[:8],
        "raster_unnamed_default_height_receipts": list(
            unnamed_ht_packet.get("raster_unnamed_default_height_receipts") or ()
        )[:8],
        "raster_scorer_tolerance_receipts": list(
            scorer_tol_packet.get("raster_scorer_tolerance_receipts") or ()
        )[:8],
        "raster_development_score_receipts": list(
            dev_score_packet.get("raster_development_score_receipts") or ()
        )[:8],
        "raster_benchmark_mapping_receipts": list(
            bench_map_packet.get("raster_benchmark_mapping_receipts") or ()
        )[:8],
        "raster_shared_segment_receipts": list(
            share_seg_packet.get("raster_shared_segment_receipts") or ()
        )[:8],
        "raster_length_discard_receipts": list(
            len_disc_packet.get("raster_length_discard_receipts") or ()
        )[:8],
        "raster_owned_height_receipts": list(
            owned_ht_packet.get("raster_owned_height_receipts") or ()
        )[:8],
        "raster_one_sided_host_receipts": list(
            one_side_packet.get("raster_one_sided_host_receipts") or ()
        )[:8],
        "raster_orientation_conflict_receipts": list(
            orient_packet.get("raster_orientation_conflict_receipts") or ()
        )[:8],
        "raster_missing_jamb_receipts": list(
            miss_jamb_packet.get("raster_missing_jamb_receipts") or ()
        )[:8],
        "raster_invalid_centerline_receipts": list(
            inv_cent_packet.get("raster_invalid_centerline_receipts") or ()
        )[:8],
        "raster_identity_mismatch_receipts": list(
            id_mis_packet.get("raster_identity_mismatch_receipts") or ()
        )[:8],
        "raster_measurement_input_abstain_receipts": list(
            meas_abs_packet.get("raster_measurement_input_abstain_receipts") or ()
        )[:8],
        "raster_physical_existence_atom_receipts": list(
            phys_ex_packet.get("raster_physical_existence_atom_receipts") or ()
        )[:8],
        "raster_tiny_loop_receipts": list(
            tiny_lp_packet.get("raster_tiny_loop_receipts") or ()
        )[:8],
        "raster_unsafe_viewport_receipts": list(
            uns_vp_packet.get("raster_unsafe_viewport_receipts") or ()
        )[:8],
        "raster_junction_review_receipts": list(
            junc_rv_packet.get("raster_junction_review_receipts") or ()
        )[:8],
        "raster_dashed_layer_receipts": list(
            dash_ly_packet.get("raster_dashed_layer_receipts") or ()
        )[:8],
        "raster_scale_binding_receipts": list(
            sc_bind_packet.get("raster_scale_binding_receipts") or ()
        )[:8],
        "raster_dangling_end_receipts": list(
            unp_dang_packet.get("raster_dangling_end_receipts") or ()
        )[:8],
        "raster_stale_conflict_receipts": list(
            st_conf_packet.get("raster_stale_conflict_receipts") or ()
        )[:8],
        "raster_typical_door_width_receipts": list(
            typ_dw_packet.get("raster_typical_door_width_receipts") or ()
        )[:8],
        "raster_generic_figured_dimension_receipts": list(
            gen_fig_packet.get("raster_generic_figured_dimension_receipts") or ()
        )[:8],
        "raster_l_corner_endpoint_receipts": list(
            l_corn_packet.get("raster_l_corner_endpoint_receipts") or ()
        )[:8],
        "raster_two_wall_host_receipts": list(
            two_wh_packet.get("raster_two_wall_host_receipts") or ()
        )[:8],
        "raster_graphic_scale_bar_receipts": list(
            g_bar_packet.get("raster_graphic_scale_bar_receipts") or ()
        )[:8],
        "raster_cid_decoded_label_receipts": list(
            cid_lb_packet.get("raster_cid_decoded_label_receipts") or ()
        )[:8],
        "raster_derived_viewport_receipts": list(
            der_vp_packet.get("raster_derived_viewport_receipts") or ()
        )[:8],
        "raster_non_representative_wall_receipts": list(
            non_rw_packet.get("raster_non_representative_wall_receipts") or ()
        )[:8],
        "raster_entity_status_disagreement_receipts": list(
            ent_st_packet.get("raster_entity_status_disagreement_receipts") or ()
        )[:8],
        "raster_shadow_graph_receipts": list(
            sh_gr_packet.get("raster_shadow_graph_receipts") or ()
        )[:8],
        "raster_rejected_crossing_receipts": list(
            rej_cr_packet.get("raster_rejected_crossing_receipts") or ()
        )[:8],
        "raster_unresolved_junction_receipts": list(
            un_jnc_packet.get("raster_unresolved_junction_receipts") or ()
        )[:8],
        "raster_default_ceiling_height_receipts": list(
            def_ht_packet.get("raster_default_ceiling_height_receipts") or ()
        )[:8],
        "raster_jobhub_blocked_row_receipts": list(
            jh_blk_packet.get("raster_jobhub_blocked_row_receipts") or ()
        )[:8],
        "raster_text_frame_receipts": list(
            txt_fr_packet.get("raster_text_frame_receipts") or ()
        )[:8],
        "raster_cross_project_authority_receipts": list(
            xp_auth_packet.get("raster_cross_project_authority_receipts") or ()
        )[:8],
        "raster_stale_signed_receipts": list(
            st_sgn_packet.get("raster_stale_signed_receipts") or ()
        )[:8],
        "raster_silent_identity_conflict_receipts": list(
            sil_id_packet.get("raster_silent_identity_conflict_receipts") or ()
        )[:8],
        "raster_partial_opening_universe_receipts": list(
            op_uni_packet.get("raster_partial_opening_universe_receipts") or ()
        )[:8],
        "raster_commit_receipt_bypass_receipts": list(
            cm_rcp_packet.get("raster_commit_receipt_bypass_receipts") or ()
        )[:8],
        "raster_duplicated_nested_json_receipts": list(
            nest_js_packet.get("raster_duplicated_nested_json_receipts") or ()
        )[:8],
        "raster_hosted_opening_wall_binding_receipts": list(
            howb_packet.get("raster_hosted_opening_wall_binding_receipts") or ()
        )[:8],
        "raster_ranking_corroborated_receipts": list(
            rk_cor_packet.get("raster_ranking_corroborated_receipts") or ()
        )[:8],
        "raster_default_two_point_eight_receipts": list(
            def_28_packet.get("raster_default_two_point_eight_receipts") or ()
        )[:8],
        "raster_w10_takeoff_eligible_receipts": list(
            w10_tk_packet.get("raster_w10_takeoff_eligible_receipts") or ()
        )[:8],
        "raster_unproven_opening_kind_receipts": list(
            op_knd_packet.get("raster_unproven_opening_kind_receipts") or ()
        )[:8],
        "raster_unpublished_source_room_face_receipts": list(
            sr_fac_packet.get("raster_unpublished_source_room_face_receipts") or ()
        )[:8],
        "raster_missing_host_receipts": list(
            ms_hst_packet.get("raster_missing_host_receipts") or ()
        )[:8],
        "raster_unproven_frame_receipts": list(
            un_frm_packet.get("raster_unproven_frame_receipts") or ()
        )[:8],
        "raster_elevation_frame_area_receipts": list(
            el_frm_packet.get("raster_elevation_frame_area_receipts") or ()
        )[:8],
        "raster_diagnostic_substage_receipts": list(
            dg_sub_packet.get("raster_diagnostic_substage_receipts") or ()
        )[:8],
        "raster_unpublished_room_outline_receipts": list(
            rm_out_packet.get("raster_unpublished_room_outline_receipts") or ()
        )[:8],
        "raster_assumed_external_door_height_receipts": list(
            as_edh_packet.get("raster_assumed_external_door_height_receipts") or ()
        )[:8],
        "raster_candidate_topology_receipts": list(
            cd_top_packet.get("raster_candidate_topology_receipts") or ()
        )[:8],
        "raster_unpublished_finish_definition_receipts": list(
            fn_def_packet.get("raster_unpublished_finish_definition_receipts") or ()
        )[:8],
        "raster_incomplete_schedule_receipts": list(
            in_sch_packet.get("raster_incomplete_schedule_receipts") or ()
        )[:8],
        "raster_undocumented_raked_pitch_receipts": list(
            ud_rpk_packet.get("raster_undocumented_raked_pitch_receipts") or ()
        )[:8],
        "raster_ceiling_without_independent_frame_receipts": list(
            cl_ifr_packet.get("raster_ceiling_without_independent_frame_receipts") or ()
        )[:8],
        "raster_fill_without_void_receipts": list(
            fl_vod_packet.get("raster_fill_without_void_receipts") or ()
        )[:8],
        "raster_schedule_type_without_opening_receipts": list(
            sch_ty_packet.get("raster_schedule_type_without_opening_receipts") or ()
        )[:8],
        "raster_competing_cross_sheet_registration_receipts": list(
            cs_reg_packet.get("raster_competing_cross_sheet_registration_receipts") or ()
        )[:8],
        "raster_unordered_width_height_receipts": list(
            wh_ord_packet.get("raster_unordered_width_height_receipts") or ()
        )[:8],
        "raster_plain_floor_area_receipts": list(
            pl_flr_packet.get("raster_plain_floor_area_receipts") or ()
        )[:8],
        "raster_w5_floor_area_receipts": list(
            w5_far_packet.get("raster_w5_floor_area_receipts") or ()
        )[:8],
        "raster_figured_area_receipts": list(
            fg_are_packet.get("raster_figured_area_receipts") or ()
        )[:8],
        "raster_w10_deduction_authority_receipts": list(
            w10_dd_packet.get("raster_w10_deduction_authority_receipts") or ()
        )[:8],
        "raster_w9_topology_receipts": list(
            w9_mut_packet.get("raster_w9_topology_receipts") or ()
        )[:8],
        "raster_w4_length_receipts": list(
            w4_len_packet.get("raster_w4_length_receipts") or ()
        )[:8],
        "raster_w4_thickness_receipts": list(
            w4_thk_packet.get("raster_w4_thickness_receipts") or ()
        )[:8],
        "raster_finish_under_wall_receipts": list(
            fn_wal_packet.get("raster_finish_under_wall_receipts") or ()
        )[:8],
        "raster_w10_height_receipts": list(
            w10_ht_packet.get("raster_w10_height_receipts") or ()
        )[:8],
        "raster_w10_openings_receipts": list(
            w10_opn_packet.get("raster_w10_openings_receipts") or ()
        )[:8],
        "raster_multiple_snapshot_receipts": list(
            ms_snp_packet.get("raster_multiple_snapshot_receipts") or ()
        )[:8],
        "raster_w7_host_receipts": list(
            w7_hst_packet.get("raster_w7_host_receipts") or ()
        )[:8],
        "raster_duplicate_wall_id_receipts": list(
            dp_wid_packet.get("raster_duplicate_wall_id_receipts") or ()
        )[:8],
        "raster_overlapping_source_segment_receipts": list(
            ov_seg_packet.get("raster_overlapping_source_segment_receipts") or ()
        )[:8],
        "raster_bare_viewport_level_receipts": list(
            vp_lvl_packet.get("raster_bare_viewport_level_receipts") or ()
        )[:8],
        "raster_physical_identities_receipts": list(
            ph_ids_packet.get("raster_physical_identities_receipts") or ()
        )[:8],
        "raster_legacy_default_receipts": list(
            lg_def_packet.get("raster_legacy_default_receipts") or ()
        )[:8],
        "raster_scale_binding_universe_receipts": list(
            sc_uni_packet.get("raster_scale_binding_universe_receipts") or ()
        )[:8],
        "raster_default_collector_receipts": list(
            df_col_packet.get("raster_default_collector_receipts") or ()
        )[:8],
        "raster_historical_body_receipts": list(
            hs_bdy_packet.get("raster_historical_body_receipts") or ()
        )[:8],
        "raster_published_count_receipts": list(
            pb_cnt_packet.get("raster_published_count_receipts") or ()
        )[:8],
        "raster_append_only_area_receipts": list(
            ap_are_packet.get("raster_append_only_area_receipts") or ()
        )[:8],
        "raster_non_floor_plan_page_receipts": list(
            nf_pg_packet.get("raster_non_floor_plan_page_receipts") or ()
        )[:8],
        "raster_published_net_wall_receipts": list(
            nw_tot_packet.get("raster_published_net_wall_receipts") or ()
        )[:8],
        "raster_shadow_hosted_span_receipts": list(
            sh_spn_packet.get("raster_shadow_hosted_span_receipts") or ()
        )[:8],
        "raster_unsupported_opening_area_receipts": list(
            un_opn_packet.get("raster_unsupported_opening_area_receipts") or ()
        )[:8],
        "raster_hosted_evidence_found_receipts": list(
            he_fnd_packet.get("raster_hosted_evidence_found_receipts") or ()
        )[:8],
        "raster_hosted_evidence_abstained_receipts": list(
            he_abs_packet.get("raster_hosted_evidence_abstained_receipts") or ()
        )[:8],
        "raster_opening_provenance_shadow_receipts": list(
            op_shd_packet.get("raster_opening_provenance_shadow_receipts") or ()
        )[:8],
        "raster_opening_deduction_readiness_receipts": list(
            od_rdy_packet.get("raster_opening_deduction_readiness_receipts") or ()
        )[:8],
        "raster_unwired_wall_net_area_receipts": list(
            nw_unw_packet.get("raster_unwired_wall_net_area_receipts") or ()
        )[:8],
        "hatch_tick_regions": [
            dict(row) for row in (live.get("hatch_tick_regions") or ())
            if isinstance(row, Mapping)
        ],
        "hatch_tick_regions_exceed_safety_bound": bool(
            live.get("hatch_tick_regions_exceed_safety_bound")
        ),
        "white_background_fill_receipts": [
            dict(row) for row in (live.get("white_background_fill_receipts") or ())
            if isinstance(row, Mapping)
        ],
        "white_background_fill_exceed_safety_bound": bool(
            live.get("white_background_fill_exceed_safety_bound")
        ),
        "extra_codes": [
            str(code).strip().upper()
            for code in (live.get("extra_codes") or ())
            if str(code or "").strip()
        ],
        "use_section_label_as_floor_polygon_target": False,
        "section_label_is_not_exclusive_room": True,
        "unique_floor_mark_bind_allowed": False,
        "tgt_in_floor_unique_bind_forbidden": True,
        "target_box_used_as_room_polygon": False,
        "use_floor_in_tgt_only": True,
        "min_parent_cover": 0.95,
        "min_box_cover": 0.15,
        "skip_half_cover_unique_bind": True,
        "section_boundary_ambiguous": True,
        "exclusive_hatch_for_one_section": False,
        "independent_section_quantity_allowed": False,
        "issue_section_quantity_from_hatch": False,
        "use_figured_box_as_room_polygon": False,
        "use_corroborated_figured_area_as_section": False,
        "drop_occurrence_after_skip": False,
        "mutates_canonical_walls_openings_rooms": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


_CURSOR_FINISH_SCOPE_HOLDER_ATTR = "_cursor_finish_scope_holder"


def _cursor_attach_finish_scope_holder(source: Any, holder: Any) -> Any:
    """Sidecar the stamped packet holder. Never assigns ``source._extractor``."""
    if source is None:
        return holder
    try:
        object.__setattr__(source, _CURSOR_FINISH_SCOPE_HOLDER_ATTR, holder)
    except (AttributeError, TypeError):
        try:
            setattr(source, _CURSOR_FINISH_SCOPE_HOLDER_ATTR, holder)
        except Exception:
            return holder
    return holder


def _cursor_finish_scope_holder_from_source(source: Any) -> Any:
    if source is None:
        return None
    holder = getattr(source, _CURSOR_FINISH_SCOPE_HOLDER_ATTR, None)
    if holder is not None:
        return holder
    producer = getattr(source, "_producer", None)
    if producer is not None and producer is not source:
        return getattr(producer, _CURSOR_FINISH_SCOPE_HOLDER_ATTR, None)
    return None


def cursor_finish_scope_packet_from_pdf_bytes(
    source_bytes: Any,
    *,
    extra_codes: Sequence[str] | None = None,
    source: Any = None,
) -> dict[str, Any]:
    """Build the finish-scope packet from verified original PDF bytes.

    Used when ``source._extractor`` is not attached. Optionally stamps a
    Cursor holder onto ``source`` so later floors reuse the packet. Does not
    assign ``source._extractor``. Does not authorize measurement. Fails closed
    on missing or invalid bytes.
    """
    if type(source_bytes) is not bytes or not source_bytes:
        return cursor_finish_scope_packet_from_extractor(None)
    try:
        import fitz
    except ImportError:
        return cursor_finish_scope_packet_from_extractor(None)
    try:
        doc = fitz.open(stream=source_bytes, filetype="pdf")
    except Exception:
        return cursor_finish_scope_packet_from_extractor(None)
    try:
        holder = type("_CursorFinishScopeHolder", (), {})()
        stamp_cursor_extractor_finish_scope_live(
            holder, doc, {}, extra_codes=extra_codes,
        )
        _cursor_attach_finish_scope_holder(source, holder)
        return cursor_finish_scope_packet_from_extractor(holder)
    finally:
        doc.close()


def cursor_finish_scope_packet_from_source(
    source: Any = None,
    *,
    source_bytes: Any = None,
    extra_codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    """One packet per source: extractor, stamped holder, then PDF-bytes fallback.

    ``source._extractor`` is never assigned. Later floors reuse
    ``_cursor_finish_scope_holder``. Never FIRM.
    """
    extractor = getattr(source, "_extractor", None) or getattr(
        getattr(source, "_producer", None), "_extractor", None
    )
    holder = _cursor_finish_scope_holder_from_source(source)
    pkt = cursor_finish_scope_packet_from_extractor(
        extractor if extractor is not None else holder
    )
    if isinstance(pkt, Mapping) and pkt.get("label_rows"):
        return pkt
    return cursor_finish_scope_packet_from_pdf_bytes(
        source_bytes,
        extra_codes=extra_codes,
        source=source,
    )


def bbox_hits_cursor_schedule_or_legend_code_negative(
    bbox: Sequence[float] | None,
    negatives: Sequence[Mapping[str, Any]] | None,
    *,
    page_index: int | None = None,
) -> bool:
    """Read-only AG consumption seam. Containment only; never picks a winner."""
    if bbox is None:
        return False
    try:
        x0, y0, x1, y1 = (float(v) for v in bbox[:4])
    except (TypeError, ValueError, IndexError):
        return False
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return False
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    src = _as_page_index(page_index)
    for row in negatives or ():
        if not isinstance(row, Mapping):
            continue
        if src is not None:
            neg_index = _as_page_index(row.get("page_index"))
            neg_id = _canonical_page_tag(row.get("page_id"))
            if neg_index is not None or neg_id is not None:
                same_page = (
                    (neg_id is not None and neg_id == src)
                    or (
                        neg_index is not None
                        and (neg_index == src or neg_index + 1 == src)
                    )
                )
                if not same_page:
                    continue
        box = row.get("bbox_pdf_pts")
        try:
            nx0, ny0, nx1, ny1 = (float(v) for v in (box or ())[:4])
        except (TypeError, ValueError, IndexError):
            continue
        if nx1 < nx0:
            nx0, nx1 = nx1, nx0
        if ny1 < ny0:
            ny0, ny1 = ny1, ny0
        if nx0 <= mx <= nx1 and ny0 <= my <= ny1:
            return True
    return False


def cursor_document_schedule_or_legend_code_typed_negatives(
    source_words_by_page: Mapping[Any, Sequence[Any]] | None,
    *,
    extra_codes: Sequence[str] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Per-page schedule/legend negatives for a full document. Extra sheets stay extra."""
    if not isinstance(source_words_by_page, Mapping):
        return ()
    out: list[dict[str, Any]] = []
    keys = sorted(
        source_words_by_page,
        key=lambda key: (
            _as_page_index(key) is None,
            _as_page_index(key) if _as_page_index(key) is not None else 0,
            str(key),
        ),
    )
    for page_key in keys:
        idx = _as_page_index(page_key)
        if idx is None:
            continue
        for row in cursor_schedule_or_legend_code_typed_negatives(
            source_words_by_page.get(page_key) or (),
            page_index=idx,
            extra_codes=extra_codes,
        ):
            tagged = dict(row)
            tagged["page_index"] = idx
            out.append(tagged)
            if len(out) >= MAX_PRIMITIVES:
                return tuple(out)
    return tuple(out)


def cursor_native_words_from_fitz_page(page: Any, *, page_index: int) -> tuple[dict[str, Any], ...]:
    """Native page words with an explicit page tag. Does not rasterize."""
    try:
        words = page.get_text("words") or ()
    except Exception:
        return ()
    out: list[dict[str, Any]] = []
    for row in words:
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)) or len(row) < 5:
            continue
        try:
            x0, y0, x1, y1 = (float(v) for v in row[:4])
        except (TypeError, ValueError, IndexError):
            continue
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
            continue
        item: dict[str, Any] = {
            "bbox": [x0, y0, x1, y1],
            "text": str(row[4] or ""),
            "page_index": int(page_index),
        }
        if len(row) > 5:
            item["block_no"] = row[5]
        if len(row) > 6:
            item["line_no"] = row[6]
        out.append(item)
        if len(out) >= MAX_PRIMITIVES:
            break
    return tuple(out)


def cursor_exclude_schedule_or_legend_code_occurrences(
    occurrences: Sequence[Any] | None,
    negatives: Sequence[Mapping[str, Any]] | None,
) -> tuple[Any, ...]:
    """Drop occurrences whose mark hits a typed negative. Never pick a winner."""
    kept: list[Any] = []
    for occ in occurrences or ():
        bbox = None
        page = None
        if isinstance(occ, Mapping):
            bbox = occ.get("bbox_pdf_pts") or occ.get("bbox")
            page = occ.get("page_index")
            if page is None:
                page = _canonical_page_tag(occ.get("page_id"))
        else:
            bbox = getattr(occ, "bbox_pdf_pts", None)
            if bbox is None:
                bbox = getattr(occ, "bbox", None)
            page = getattr(occ, "page_index", None)
            if page is None:
                page = _canonical_page_tag(getattr(occ, "page_id", None))
        if bbox_hits_cursor_schedule_or_legend_code_negative(
                bbox, negatives, page_index=_as_page_index(page),
            ):
                continue
        kept.append(occ)
    return tuple(kept)


def _cursor_word_fields(word: Any) -> dict[str, Any] | None:
    if isinstance(word, Mapping):
        text = str(word.get("text") or word.get("code") or "")
        bbox = word.get("bbox_pdf_pts") or word.get("bbox")
        page = word.get("page_index")
        if page is None:
            page = _canonical_page_tag(word.get("page_id"))
        block = word.get("block_no")
        line = word.get("line_no")
    else:
        text = str(getattr(word, "text", "") or "")
        bbox = getattr(word, "bbox_pdf_pts", None) or getattr(word, "bbox", None)
        page = getattr(word, "page_index", None)
        if page is None:
            page = _canonical_page_tag(getattr(word, "page_id", None))
        block = getattr(word, "block_no", None)
        line = getattr(word, "line_no", None)
    token = text.strip()
    if not token:
        return None
    return {
        "text": token,
        "bbox": bbox,
        "page_index": _as_page_index(page),
        "block_no": block,
        "line_no": line,
    }


def cursor_plan_sheet_material_code_occurrences(
    words: Sequence[Any] | None,
    negatives: Sequence[Mapping[str, Any]] | None,
    *,
    extra_codes: Sequence[str] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Native material codes whose glyph is not a schedule or legend mark.

    Retains every remaining mark. Never picks a winner. Not measurement
    authority.
    """
    out: list[dict[str, Any]] = []
    for word in words or ():
        fields = _cursor_word_fields(word)
        if fields is None:
            continue
        code = _source_material_or_opening_code(fields["text"], extra_codes)
        if code is None:
            continue
        if bbox_hits_cursor_schedule_or_legend_code_negative(
            fields["bbox"], negatives, page_index=fields["page_index"],
        ):
            continue
        bbox = fields["bbox"]
        mid_x = mid_y = None
        try:
            x0, y0, x1, y1 = (float(v) for v in (bbox or ())[:4])
        except (TypeError, ValueError, IndexError):
            x0 = y0 = x1 = y1 = None
        if x0 is not None and all(math.isfinite(v) for v in (x0, y0, x1, y1)):
            mid_x = (x0 + x1) / 2.0
            mid_y = (y0 + y1) / 2.0
        out.append(
            {
                "code": code,
                "text": fields["text"],
                "bbox": bbox,
                "x": mid_x,
                "y": mid_y,
                "page_index": fields["page_index"],
                "block_no": fields["block_no"],
                "line_no": fields["line_no"],
                "unique_plan_occurrence": False,
            }
        )
    return tuple(out)


def cursor_plan_sheet_finish_code_counts(
    marks: Sequence[Mapping[str, Any]] | None,
) -> dict[str, Any]:
    """Count retained plan-sheet codes. Never picks a unique winner.

    A code with count > 1 cannot unique-bind. Not measurement authority.
    """
    counts: dict[str, int] = {}
    for row in marks or ():
        if not isinstance(row, Mapping):
            continue
        code = str(row.get("code") or "").strip().upper()
        if not code:
            continue
        counts[code] = counts.get(code, 0) + 1
    competing = tuple(sorted(code for code, n in counts.items() if n > 1))
    return {
        "counts": counts,
        "competing_codes": list(competing),
        "unique_plan_occurrence": False,
        "unique_floor_mark_bind_allowed": False if competing else None,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_merge_plan_sheet_finish_marks(
    *groups: Sequence[Mapping[str, Any]] | None,
) -> tuple[dict[str, Any], ...]:
    """Retain every mark from every group. Does not pick a winner.

    Packet plan-sheet marks must not hide occurrence marks (including
    schedule-authenticated extra codes). Dedup is exact code plus 0.01 pt.
    """
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, float, float]] = set()
    for group in groups:
        for row in group or ():
            if not isinstance(row, Mapping):
                continue
            code = str(row.get("code") or "").strip().upper()
            try:
                x, y = float(row.get("x")), float(row.get("y"))
            except (TypeError, ValueError):
                continue
            if not code or not (math.isfinite(x) and math.isfinite(y)):
                continue
            key = (code, round(x, 2), round(y, 2))
            if key in seen:
                continue
            seen.add(key)
            item = {
                "code": code,
                "x": x,
                "y": y,
                "registered_region": False,
            }
            if row.get("page_index") is not None:
                item["page_index"] = row.get("page_index")
            if row.get("page_id") is not None:
                item["page_id"] = row.get("page_id")
            out.append(item)
    return tuple(out)


def cursor_extract_plan_sheet_finish_marks(
    page: Any,
    page_index: int | None = None,
    *,
    negatives: Sequence[Mapping[str, Any]] | None = None,
    extra_codes: Sequence[str] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Generic plan-sheet finish marks from native words. No project literals.

    ``extra_codes`` are caller-supplied schedule-authenticated codes (not a
    named-plan allowlist). Schedule/legend glyphs are dropped. Remaining
    marks are retained; never a unique winner.
    """
    idx = _resolved_page_index(page, page_index)
    words = cursor_native_words_from_fitz_page(page, page_index=idx)
    if negatives is None:
        negatives = cursor_schedule_or_legend_code_typed_negatives(
            words, page_index=idx, extra_codes=extra_codes,
        )
    return cursor_plan_sheet_material_code_occurrences(
        words, negatives, extra_codes=extra_codes,
    )


def cursor_same_native_block_room_label_and_code_pairs(
    words: Sequence[Any] | None,
    negatives: Sequence[Mapping[str, Any]] | None,
    *,
    room_label_tokens: Sequence[str] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Pairs that share page and native block_no.

    Empty when CAD splits the room name and finish code. Does not invent a
    pair by nearest, first, or smallest. Not measurement authority.
    """
    labels = {
        str(token or "").strip().upper()
        for token in (room_label_tokens or ())
        if str(token or "").strip()
    }
    if not labels:
        return ()
    codes = cursor_plan_sheet_material_code_occurrences(words, negatives)
    if not codes:
        return ()
    label_rows: list[dict[str, Any]] = []
    for word in words or ():
        fields = _cursor_word_fields(word)
        if fields is None:
            continue
        if fields["text"].upper() not in labels:
            continue
        label_rows.append(fields)
    out: list[dict[str, Any]] = []
    for label in label_rows:
        for code in codes:
            if (
                label["page_index"] is None
                or code["page_index"] is None
                or label["page_index"] != code["page_index"]
                or label["block_no"] is None
                or code["block_no"] is None
                or label["block_no"] != code["block_no"]
            ):
                continue
            out.append(
                {
                    "label": label["text"],
                    "code": code["code"],
                    "page_index": label["page_index"],
                    "block_no": label["block_no"],
                    "label_bbox": label["bbox"],
                    "code_bbox": code["bbox"],
                    "unique_pair": False,
                }
            )
    return tuple(out)


def _midpoint_xy(bbox: Any) -> tuple[float, float] | None:
    try:
        x0, y0, x1, y1 = (float(v) for v in (bbox or ())[:4])
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return None
    return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)


def cursor_open_plan_section_label_receipts(
    words: Sequence[Any] | None,
    *,
    section_label_tokens: Sequence[str] | None = None,
    negatives: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Native tokens that can name a finish/functional section.

    Caller supplies labels from independently authenticated room-area records.
    Title-strip rows that share a native block with another room name and a
    millimetre figure are omitted so they cannot explode the parent AABB.
    Does not invent partition walls, split a parent room, or pick a unique
    section owner. Not measurement authority.
    """
    phrases: list[tuple[str, ...]] = []
    seen: set[tuple[str, ...]] = set()
    for raw in section_label_tokens or ():
        parts = tuple(
            part for part in str(raw or "").strip().upper().split() if part
        )
        if not parts or parts in seen:
            continue
        seen.add(parts)
        phrases.append(parts)
    if not phrases:
        return ()
    fields_by_block: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for word in words or ():
        fields = _cursor_word_fields(word)
        if fields is None:
            continue
        fields_by_block.setdefault(
            (fields["page_index"], fields["block_no"]),
            [],
        ).append(fields)
    out: list[dict[str, Any]] = []
    for (page_index, block_no), members in fields_by_block.items():
        present = {row["text"].upper() for row in members}
        for parts in phrases:
            if any(part not in present for part in parts):
                continue
            owned = [row for row in members if row["text"].upper() in set(parts)]
            boxes = [_seg4(row["bbox"]) for row in owned]
            boxes = [box for box in boxes if box is not None]
            if not boxes:
                continue
            bbox = (
                min(box[0] for box in boxes),
                min(box[1] for box in boxes),
                max(box[2] for box in boxes),
                max(box[3] for box in boxes),
            )
            mid = _midpoint_xy(bbox)
            if bbox_hits_cursor_schedule_or_legend_code_negative(
                bbox, negatives, page_index=page_index,
            ):
                continue
            other_names = False
            has_mm = False
            this_parts = set(parts)
            for row in members:
                token = row["text"].upper()
                if _MM_DIM_TOKEN.fullmatch(token.replace(" ", "")):
                    has_mm = True
                elif token not in this_parts and any(ch.isalpha() for ch in token):
                    other_names = True
            if has_mm and other_names:
                continue
            out.append(
                {
                    "text": " ".join(parts),
                    "bbox": list(bbox),
                    "x": None if mid is None else mid[0],
                    "y": None if mid is None else mid[1],
                    "page_index": page_index,
                    "block_no": block_no,
                    "implies_partition_wall": False,
                    "splits_parent_room": False,
                    "unique_section_owner": False,
                }
            )
    return tuple(out)


def cursor_title_strip_room_name_receipts(
    words: Sequence[Any] | None,
    *,
    negatives: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Room names sharing a native block with another name and a millimetre figure.

    Title-strip / dimension strings are not exclusive rooms and cannot
    unique-own a finish mark, including competing EPX. Not measurement
    authority.
    """
    fields_by_block: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for word in words or ():
        fields = _cursor_word_fields(word)
        if fields is None:
            continue
        fields_by_block.setdefault(
            (fields["page_index"], fields["block_no"]),
            [],
        ).append(fields)

    def _y_mid(row: Mapping[str, Any]) -> float | None:
        box = _seg4(row.get("bbox"))
        if box is None:
            return None
        return (box[1] + box[3]) / 2.0

    def _x0(row: Mapping[str, Any]) -> float:
        box = _seg4(row.get("bbox"))
        return 0.0 if box is None else box[0]

    out: list[dict[str, Any]] = []
    join_pt = max(_GAP_MIN_PT * 2.0, 8.0)
    mm_near_pt = 24.0
    stop = frozenset({
        "A", "AN", "AND", "THE", "TO", "OF", "IN", "FOR", "ALL", "BE", "OR",
        "WE", "AT", "AS", "BY", "ON", "IS", "ARE", "NOT", "NO", "WITH",
        "TABLE", "PART", "VOL", "BCA", "NCC", "REV", "MM", "AFL", "UNO",
        "DWG", "NTS", "NOTED",
    })
    for (page_index, block_no), members in fields_by_block.items():
        bands: list[list[dict[str, Any]]] = []
        for row in sorted(members, key=lambda item: (_y_mid(item) or 0.0, _x0(item))):
            y = _y_mid(row)
            if y is None:
                continue
            if bands:
                prev_y = _y_mid(bands[-1][0])
                if prev_y is not None and abs(y - prev_y) <= _GAP_MIN_PT:
                    bands[-1].append(row)
                    continue
            bands.append([row])
        mm_ys = [
            y
            for row in members
            if _MM_DIM_TOKEN.fullmatch(str(row.get("text") or "").replace(" ", ""))
            for y in (_y_mid(row),)
            if y is not None
        ]
        for band in bands:
            alpha_rows = [
                row for row in sorted(band, key=_x0)
                if str(row.get("text") or "").strip().isalpha()
            ]
            runs: list[list[dict[str, Any]]] = []
            current: list[dict[str, Any]] = []
            for row in alpha_rows:
                if current:
                    prev = _seg4(current[-1].get("bbox"))
                    box = _seg4(row.get("bbox"))
                    if prev is not None and box is not None and box[0] - prev[2] > join_pt:
                        runs.append(current)
                        current = []
                current.append(row)
            if current:
                runs.append(current)
            phrases = []
            for run in runs:
                tokens = [
                    str(row.get("text") or "").strip().upper() for row in run
                ]
                if not (2 <= len(tokens) <= 3):
                    continue
                if any(token in stop or len(token) < 3 for token in tokens):
                    continue
                if _cursor_phrase_is_drafting_not_room(tokens):
                    continue
                phrases.append(run)
            band_y = _y_mid(band[0])
            phrase_boxes = [
                box
                for run in phrases
                for box in (_seg4(row.get("bbox")) for row in run)
                if box is not None
            ]
            span_pt = (
                max(box[2] for box in phrase_boxes) - min(box[0] for box in phrase_boxes)
                if phrase_boxes else 0.0
            )
            mm_hits = sum(1 for mm_y in mm_ys if abs(band_y - mm_y) <= mm_near_pt) if band_y is not None else 0
            if (
                len(phrases) < 2
                or band_y is None
                or span_pt > 480.0
                or mm_hits < 2
            ):
                continue
            for run in phrases:
                boxes = [_seg4(row.get("bbox")) for row in run]
                boxes = [box for box in boxes if box is not None]
                if not boxes:
                    continue
                bbox = (
                    min(box[0] for box in boxes),
                    min(box[1] for box in boxes),
                    max(box[2] for box in boxes),
                    max(box[3] for box in boxes),
                )
                if bbox_hits_cursor_schedule_or_legend_code_negative(
                    bbox, negatives, page_index=page_index,
                ):
                    continue
                mid = _midpoint_xy(bbox)
                tokens = [
                    str(row.get("text") or "").strip().upper() for row in run
                ]
                texts = [" ".join(tokens)]
                if len(tokens) >= 2:
                    reversed_text = " ".join(reversed(tokens))
                    if reversed_text not in texts:
                        texts.append(reversed_text)
                for text in texts:
                    out.append(
                    {
                        "text": text,
                        "bbox": list(bbox),
                        "x": None if mid is None else mid[0],
                        "y": None if mid is None else mid[1],
                        "page_index": page_index,
                        "block_no": block_no,
                        "title_strip": True,
                        "exclusive_physical_room": False,
                        "unique_floor_mark_bind_allowed": False,
                        "implies_partition_wall": False,
                        "splits_parent_room": False,
                        "measurement_authorized": False,
                        "commercial_publishable": False,
                    }
                )
    return tuple(out)


_ROOM_NAME_STOP = frozenset({
    "A", "AN", "AND", "THE", "TO", "OF", "IN", "FOR", "ALL", "BE", "OR",
    "WE", "AT", "AS", "BY", "ON", "IS", "ARE", "NOT", "NO", "WITH",
    "TABLE", "PART", "VOL", "BCA", "NCC", "REV", "MM", "AFL", "UNO",
    "DWG", "NTS", "NOTED",
})
# Generic drafting/spec vocabulary. A phrase is not a room name when every
# token is in this set. Nouns that can name rooms (STORE, ROOM, PREP, WASH)
# stay out so DRY STORE / COLD ROOM / FOOD PREP / WASH UP still match.
_ROOM_NAME_DRAFTING = frozenset({
    "FLOOR", "FINISH", "TRANSITION", "WALL", "CEILING", "PLAN", "SECTION",
    "DRAWING", "SCHEDULE", "TITLE", "SHEET", "NOTE", "NOTES", "GRID", "SITE",
    "ROOF", "AREA", "THIS", "SHOWN", "DASHED", "DOOR", "DOORS", "SWING",
    "SLIDING", "SINGLE", "BUILDING", "OVERALL", "REFLECTED", "ARCHITECTURAL",
    "SETOUT", "DETAIL", "DETAILS", "TYPICAL", "REFER", "SEE", "VIEW",
    "ELEVATION", "ELEVATIONS", "NORTH", "SOUTH", "EAST", "WEST", "SCALE",
    "DATE", "PAGE", "PAGES", "DRAWN", "CHECKED", "APPROVED", "PROJECT",
    "ENGINEER", "ARCHITECT", "DOCUMENTATION", "INDICATES", "PRIOR",
    "DIMENSION", "DIMENSIONS", "ROOMS", "OPPOSING", "ASSUME", "ONLY",
    "RELATES", "CRITERIA", "DESIGN", "FITTINGS", "SECURE", "RESTRICT",
    "REQUIREMENTS", "COMPLYING", "LISTED", "STANDARD", "AUSTRALIAN",
    "PROTECTION", "SYSTEM", "TERMITE", "WARRANTY", "YEAR", "SHALL",
    "EGRESS", "EMERGENCY", "LIGHTING", "REVIEW", "UNDER", "RATES",
    "SCHEDULED", "SHOULD", "USED", "TIMBERS", "LINE", "LINES", "HATCH",
    "HATCHING", "LEGEND", "CODE", "CODES", "MATERIAL", "MATERIALS",
    "TYPE", "TYPES", "EXISTING", "NEW", "PROPOSED", "REMOVE", "DEMOLISH",
    "LAYOUT", "GENERAL", "REVISION", "ISSUE", "DRAWINGS",
})


def _cursor_phrase_is_drafting_not_room(tokens: Sequence[str] | None) -> bool:
    """True when every token is a drafting/spec word, not a room name."""
    words = [
        str(token or "").strip().upper()
        for token in (tokens or ())
        if str(token or "").strip()
    ]
    return bool(words) and all(token in _ROOM_NAME_DRAFTING for token in words)


def _cursor_room_name_phrase_receipts_from_run(
    run: Sequence[Mapping[str, Any]],
    *,
    negatives: Sequence[Mapping[str, Any]] | None,
    page_index: Any,
    block_no: Any,
    stacked: bool,
) -> tuple[dict[str, Any], ...]:
    tokens = [str(row.get("text") or "").strip().upper() for row in run]
    if not (2 <= len(tokens) <= 3):
        return ()
    if any(token in _ROOM_NAME_STOP or len(token) < 2 for token in tokens):
        return ()
    if not any(len(token) >= 3 for token in tokens):
        return ()
    if _cursor_phrase_is_drafting_not_room(tokens):
        return ()
    boxes = [_seg4(row.get("bbox")) for row in run]
    boxes = [box for box in boxes if box is not None]
    if not boxes:
        return ()
    bbox = (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )
    if (bbox[2] - bbox[0] > 480.0) or (bbox[3] - bbox[1] > 480.0):
        return ()
    if bbox_hits_cursor_schedule_or_legend_code_negative(
        bbox, negatives, page_index=page_index,
    ):
        return ()
    mid = _midpoint_xy(bbox)
    texts = [" ".join(tokens)]
    reversed_text = " ".join(reversed(tokens))
    if reversed_text not in texts:
        texts.append(reversed_text)
    out: list[dict[str, Any]] = []
    for text in texts:
        out.append(
            {
                "text": text,
                "bbox": list(bbox),
                "x": None if mid is None else mid[0],
                "y": None if mid is None else mid[1],
                "page_index": page_index,
                "block_no": block_no,
                "stacked": stacked,
                "title_strip": False,
                "exclusive_physical_room": False,
                "unique_floor_mark_bind_allowed": False,
                "implies_partition_wall": False,
                "splits_parent_room": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
    return tuple(out)


def cursor_plan_sheet_room_label_receipts(
    words: Sequence[Any] | None,
    *,
    negatives: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], ...]:
    """In-room 2–3 word names, including stacked CAD labels.

    Does not require a millimetre title-strip. One-word exclusive rooms are
    omitted. Not a physical_room_id list and not measurement authority.
    """
    fields_by_block: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for word in words or ():
        fields = _cursor_word_fields(word)
        if fields is None:
            continue
        token = str(fields.get("text") or "").strip()
        if not token.isalpha() or token.upper() in _ROOM_NAME_STOP or len(token) < 2:
            continue
        fields_by_block.setdefault(
            (fields["page_index"], fields["block_no"]),
            [],
        ).append(fields)
    join_pt = max(_GAP_MIN_PT * 2.0, 8.0)
    out: list[dict[str, Any]] = []
    seen: set[tuple[Any, str, tuple[float, float, float, float]]] = set()

    def _emit(run: Sequence[Mapping[str, Any]], *, stacked: bool) -> None:
        if not run:
            return
        page_index = run[0].get("page_index")
        block_no = run[0].get("block_no")
        for row in _cursor_room_name_phrase_receipts_from_run(
            run, negatives=negatives, page_index=page_index,
            block_no=block_no, stacked=stacked,
        ):
            box = tuple(row["bbox"])
            key = (row.get("page_index"), row["text"], box)
            if key in seen:
                continue
            seen.add(key)
            out.append(row)

    for (_page_index, _block_no), members in fields_by_block.items():
        horizontal: list[list[dict[str, Any]]] = []
        for row in sorted(
            members,
            key=lambda item: (
                ((_seg4(item.get("bbox")) or (0, 0, 0, 0))[1]
                 + (_seg4(item.get("bbox")) or (0, 0, 0, 0))[3]) / 2.0,
                (_seg4(item.get("bbox")) or (0, 0, 0, 0))[0],
            ),
        ):
            box = _seg4(row.get("bbox"))
            if box is None:
                continue
            y = (box[1] + box[3]) / 2.0
            if horizontal:
                prev = _seg4(horizontal[-1][-1].get("bbox"))
                prev_y = None if prev is None else (prev[1] + prev[3]) / 2.0
                prev_x1 = None if prev is None else prev[2]
                if (
                    prev_y is not None
                    and abs(y - prev_y) <= _GAP_MIN_PT
                    and prev_x1 is not None
                    and box[0] - prev_x1 <= join_pt
                ):
                    horizontal[-1].append(row)
                    continue
            horizontal.append([row])
        for run in horizontal:
            _emit(run, stacked=False)

        vertical: list[list[dict[str, Any]]] = []
        for row in sorted(
            members,
            key=lambda item: (
                ((_seg4(item.get("bbox")) or (0, 0, 0, 0))[0]
                 + (_seg4(item.get("bbox")) or (0, 0, 0, 0))[2]) / 2.0,
                (_seg4(item.get("bbox")) or (0, 0, 0, 0))[1],
            ),
        ):
            box = _seg4(row.get("bbox"))
            if box is None:
                continue
            x = (box[0] + box[2]) / 2.0
            if vertical:
                prev = _seg4(vertical[-1][-1].get("bbox"))
                prev_x = None if prev is None else (prev[0] + prev[2]) / 2.0
                prev_y1 = None if prev is None else prev[3]
                if (
                    prev_x is not None
                    and abs(x - prev_x) <= _GAP_MIN_PT
                    and prev_y1 is not None
                    and box[1] - prev_y1 <= join_pt
                ):
                    vertical[-1].append(row)
                    continue
            vertical.append([row])
        for run in vertical:
            _emit(run, stacked=True)
    return tuple(out)


def cursor_finish_marks_inside_box(
    marks: Sequence[Mapping[str, Any]] | None,
    box: Sequence[float] | None,
) -> tuple[dict[str, Any], ...]:
    """Retain every plan-sheet mark whose midpoint is inside ``box``.

    Never picks a remaining winner. Not measurement authority.
    """
    try:
        bx0, by0, bx1, by1 = (float(v) for v in (box or ())[:4])
    except (TypeError, ValueError, IndexError):
        return ()
    if not all(math.isfinite(v) for v in (bx0, by0, bx1, by1)):
        return ()
    if bx1 < bx0:
        bx0, bx1 = bx1, bx0
    if by1 < by0:
        by0, by1 = by1, by0
    out: list[dict[str, Any]] = []
    for mark in marks or ():
        if not isinstance(mark, Mapping):
            continue
        x, y = mark.get("x"), mark.get("y")
        if x is None or y is None:
            mid = _midpoint_xy(mark.get("bbox") or mark.get("bbox_pdf_pts"))
            if mid is None:
                continue
            x, y = mid
        try:
            px, py = float(x), float(y)
        except (TypeError, ValueError):
            continue
        if not (bx0 <= px <= bx1 and by0 <= py <= by1):
            continue
        row = dict(mark)
        row["unique_plan_occurrence"] = False
        out.append(row)
    return tuple(out)


def cursor_section_vs_parent_room_receipt(
    *,
    section_labels: Sequence[Mapping[str, Any]] | None = None,
    parent_room_box: Sequence[float] | None = None,
    finish_marks: Sequence[Mapping[str, Any]] | None = None,
    raster_gaps: Sequence[Sequence[float]] | None = None,
    single_line_faces: Sequence[Any] | None = None,
    paired_faces: Sequence[Any] | None = None,
    registration: Any = None,
    hatch_regions: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Distinguish a parent room box from finish-section evidence.

    Raster gaps are possible section transitions, never filled. A closed
    section polygon is not invented. Not measurement authority.
    """
    labels = tuple(row for row in (section_labels or ()) if isinstance(row, Mapping))
    marks = cursor_finish_marks_inside_box(finish_marks, parent_room_box)
    codes = tuple(
        dict.fromkeys(
            str(row.get("code") or "").strip().upper()
            for row in marks
            if str(row.get("code") or "").strip()
        )
    )
    gaps = []
    for gap in raster_gaps or ():
        try:
            gx0, gy0, gx1, gy1 = (float(v) for v in gap[:4])
        except (TypeError, ValueError, IndexError):
            continue
        if all(math.isfinite(v) for v in (gx0, gy0, gx1, gy1)):
            gaps.append((gx0, gy0, gx1, gy1))
    return {
        "parent_room_box": None if parent_room_box is None else list(parent_room_box),
        "section_label_count": len(labels),
        "section_labels": [dict(row) for row in labels],
        "finish_marks_in_parent": [dict(row) for row in marks],
        "distinct_finish_codes_in_parent": list(codes),
        "unique_section_finish": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "section_transition_gaps_pdf_pts": [list(g) for g in gaps[:MAX_PRIMITIVES]],
        "false_internal_wall_assumption_faces": [
            dict(row) for row in cursor_false_internal_wall_assumption_faces(
                single_line_faces,
                labels,
                paired_faces=paired_faces,
            )
        ],
        "registration_task_id": (
            getattr(registration, "task_id", None)
            if registration is not None else None
        ),
        "registration_status": (
            getattr(registration, "status", None)
            if registration is not None
            else (registration.get("status") if isinstance(registration, Mapping) else None)
        ),
        "hatch_regions_in_parent": [
            dict(row) for row in cursor_hatch_regions_inside_parent_box(
                hatch_regions, parent_room_box,
            )
        ],
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def _cursor_ring_contains_xy(
    ring: Sequence[Any] | None,
    x: float,
    y: float,
) -> bool:
    """Even-odd point-in-ring. Fail-closed on degenerate input."""
    pts: list[tuple[float, float]] = []
    for pt in ring or ():
        try:
            px, py = float(pt[0]), float(pt[1])
        except (TypeError, ValueError, IndexError):
            return False
        if not (math.isfinite(px) and math.isfinite(py)):
            return False
        pts.append((px, py))
    if len(pts) < 3:
        return False
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if (yi > y) != (yj > y):
            denom = yj - yi
            if denom == 0.0:
                continue
            if x < (xj - xi) * (y - yi) / denom + xi:
                inside = not inside
        j = i
    return inside


def _seg4(geom: Any) -> tuple[float, float, float, float] | None:
    try:
        x0, y0, x1, y1 = (float(v) for v in geom[:4])
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return None
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    return (x0, y0, x1, y1)


def cursor_false_internal_wall_assumption_faces(
    faces: Sequence[Any] | None,
    section_labels: Sequence[Mapping[str, Any]] | None,
    *,
    paired_faces: Sequence[Any] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Unpaired faces whose midpoint sits in the AABB of two or more section labels.

    Review-only. Does not delete faces, close gaps, or invent partition walls.
    Paired double-line bands are not listed. Not wall authority.
    """
    labels = [row for row in (section_labels or ()) if isinstance(row, Mapping)]
    if len(labels) < 2:
        return ()
    paired = {
        _seg4(row)
        for row in (paired_faces or ())
        if _seg4(row) is not None
    }
    by_page: dict[Any, list[tuple[float, float]]] = {}
    for row in labels:
        mid = _midpoint_xy(row.get("bbox") or row.get("label_bbox"))
        if mid is None and row.get("x") is not None and row.get("y") is not None:
            try:
                mid = (float(row["x"]), float(row["y"]))
            except (TypeError, ValueError):
                mid = None
        if mid is None:
            continue
        by_page.setdefault(row.get("page_index"), []).append(mid)
    out: list[dict[str, Any]] = []
    for face in faces or ():
        seg = _seg4(face)
        if seg is None or seg in paired:
            continue
        mx, my = (seg[0] + seg[2]) / 2.0, (seg[1] + seg[3]) / 2.0
        hit = False
        for mids in by_page.values():
            if len(mids) < 2:
                continue
            xs = [p[0] for p in mids]
            ys = [p[1] for p in mids]
            if min(xs) <= mx <= max(xs) and min(ys) <= my <= max(ys):
                hit = True
                break
        if not hit:
            continue
        out.append(
            {
                "bbox": list(seg),
                "false_internal_wall_assumption": True,
                "wall_authority": False,
                "implies_partition_wall": False,
                "measurement_authorized": False,
            }
        )
        if len(out) >= MAX_PRIMITIVES:
            break
    return tuple(out)


def _cursor_drawing_rect_pdf_pts(drawing: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(drawing, Mapping):
        return None
    rect = drawing.get("rect")
    if rect is None:
        return _seg4(drawing.get("bbox") or drawing.get("bbox_pdf_pts"))
    try:
        box = (
            float(rect.x0),
            float(rect.y0),
            float(rect.x1),
            float(rect.y1),
        )
    except (TypeError, ValueError, AttributeError):
        box = _seg4(rect)
    return _seg4(box)


def _cursor_fill_rgb(drawing: Any) -> tuple[float, float, float] | None:
    if not isinstance(drawing, Mapping):
        return None
    fill = drawing.get("fill")
    try:
        rgb = tuple(float(v) for v in (fill or ())[:3])
    except (TypeError, ValueError):
        return None
    if len(rgb) < 3 or not all(math.isfinite(v) for v in rgb):
        return None
    return rgb


def cursor_white_background_fill_receipts(
    page: Any,
    page_index: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Near-white filled native rects. Not walls and not hatch."""
    idx = _resolved_page_index(page, page_index)
    getter = getattr(page, "get_drawings", None)
    if not callable(getter):
        return ()
    try:
        rows = getter()
    except Exception:
        return ()
    out: list[dict[str, Any]] = []
    for drawing in rows or ():
        rgb = _cursor_fill_rgb(drawing)
        if rgb is None or min(rgb) < 0.95:
            continue
        box = _cursor_drawing_rect_pdf_pts(drawing)
        if box is None:
            continue
        out.append(
            {
                "bbox": list(box),
                "page_index": idx,
                "white_background_fill": True,
                "wall_authority": False,
                "unique_section_finish": False,
                "section_polygon_invented": False,
                "colour_not_authority": True,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
        if len(out) >= MAX_PRIMITIVES:
            break
    return tuple(out)


def cursor_white_fill_is_not_wall_or_room(
    *,
    white_background_fill_receipts: Sequence[Any] | None = None,
    target_box_pdf_pts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Near-white CAD fills are not walls, hatch, or room polygons.

    Does not skip exclusive-room unique-bind. Colour is not authority. Never FIRM.
    """
    fills = tuple(
        dict(row)
        for row in (white_background_fill_receipts or ())
        if isinstance(row, Mapping)
    )
    return {
        "white_background_fill_count": len(fills),
        "target_box_pdf_pts": (
            list(target_box_pdf_pts) if target_box_pdf_pts is not None else None
        ),
        "white_fill_is_wall": False,
        "white_fill_is_hatch": False,
        "white_fill_used_as_room_polygon": False,
        "unique_floor_mark_bind_allowed": False,
        "skip_unique_bind": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "white_background_fill_is_not_wall_or_room",
    }


def cursor_extract_plan_sheet_hatch_tick_regions(
    page: Any,
    page_index: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Repeating small unfilled native rects. Colour is not finish authority.

    Isolated boxes drop. Ticks are not unioned into a section polygon.
    """
    idx = _resolved_page_index(page, page_index)
    min_pt = float(POCHE_MIN_PT)
    max_pt = float(BAND_MAX_THICKNESS_PT)
    getter = getattr(page, "get_drawings", None)
    if not callable(getter):
        return ()
    try:
        rows = getter()
    except Exception:
        return ()
    candidates: list[tuple[tuple[float, float], tuple[float, float, float, float]]] = []
    for drawing in rows or ():
        if not isinstance(drawing, Mapping) or drawing.get("fill") is not None:
            continue
        box = _cursor_drawing_rect_pdf_pts(drawing)
        if box is None:
            continue
        width, height = box[2] - box[0], box[3] - box[1]
        if width < min_pt or height < min_pt or width > max_pt or height > max_pt:
            continue
        candidates.append(((round(width, 1), round(height, 1)), box))
    counts: dict[tuple[float, float], int] = {}
    for key, _box in candidates:
        counts[key] = counts.get(key, 0) + 1
    out: list[dict[str, Any]] = []
    for key, box in candidates:
        if counts.get(key, 0) < 3:
            continue
        out.append(
            {
                "bbox": list(box),
                "page_index": idx,
                "hatch_tick": True,
                "section_transition": True,
                "unique_section_finish": False,
                "section_polygon_invented": False,
                "colour_not_authority": True,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
        if len(out) >= MAX_PRIMITIVES:
            break
    return tuple(out)


def cursor_hatch_ticks_inside_parent_polygon(
    page: Any,
    parent_polygon_pdf_pts: Sequence[Any] | None,
    *,
    page_index: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Hatch ticks whose midpoint sits in the parent wall polygon.

    Does not union ticks into a section polygon. Colour is not authority.
    """
    ticks = cursor_extract_plan_sheet_hatch_tick_regions(page, page_index=page_index)
    kept: list[dict[str, Any]] = []
    for row in ticks:
        box = _seg4(row.get("bbox"))
        if box is None:
            continue
        cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
        if not _cursor_ring_contains_xy(parent_polygon_pdf_pts, cx, cy):
            continue
        kept.append(dict(row))
        if len(kept) >= MAX_PRIMITIVES:
            break
    return tuple(kept)


def cursor_hatch_regions_inside_parent_box(
    regions: Sequence[Any] | None,
    parent_room_box: Sequence[float] | None,
) -> tuple[dict[str, Any], ...]:
    """Retain hatch/fill region boxes inside the parent room box.

    Not an m2, not a unique finish, and not cold-room exclusion by colour.
    Does not invent a section polygon. Not measurement authority.
    """
    try:
        bx0, by0, bx1, by1 = (float(v) for v in (parent_room_box or ())[:4])
    except (TypeError, ValueError, IndexError):
        return ()
    if not all(math.isfinite(v) for v in (bx0, by0, bx1, by1)):
        return ()
    if bx1 < bx0:
        bx0, bx1 = bx1, bx0
    if by1 < by0:
        by0, by1 = by1, by0
    out: list[dict[str, Any]] = []
    for raw in regions or ():
        box = None
        if isinstance(raw, Mapping):
            box = raw.get("bbox") or raw.get("bbox_pdf_pts") or raw.get("bounds_pdf_pts")
        else:
            box = raw
        seg = _seg4(box)
        if seg is None:
            continue
        mx, my = (seg[0] + seg[2]) / 2.0, (seg[1] + seg[3]) / 2.0
        if not (bx0 <= mx <= bx1 and by0 <= my <= by1):
            continue
        out.append(
            {
                "bbox": list(seg),
                "section_transition": True,
                "unique_section_finish": False,
                "section_polygon_invented": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
        if len(out) >= MAX_PRIMITIVES:
            break
    return tuple(out)


def cursor_section_registration_handoff(
    *,
    dpi: int | None,
    source_image_sha256: str,
    matrix_abcd: Sequence[float] | None = None,
    support_page_index: int | None = None,
    target_page_index: int | None = None,
) -> dict[str, Any]:
    """CU-R07: existing CU09/CU10 registration for section correspondence.

    Does not invent a second scale resolver or mutate canonical walls.
    """
    receipt = authenticate_raster_vector_registration(
        dpi=dpi,
        source_image_sha256=source_image_sha256,
        matrix_abcd=matrix_abcd,
    )
    return {
        "support_page_index": _as_page_index(support_page_index),
        "target_page_index": _as_page_index(target_page_index),
        "registration": receipt.to_dict(),
        "mutates_canonical_walls_openings_rooms": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "page_scale_calibration": False,
        "scale_authority": False,
        "wall_authority": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_section_registration_is_not_scale_or_bind(
    handoffs: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R07: section correspondence registration is not a page scale.

    Existing CU09/CU10 receipts may travel with support/target page indices.
    They do not skip exclusive-room unique-bind, invent a second scale, or
    mutate canonical walls. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in handoffs or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        inner = rec.get("registration")
        if isinstance(inner, Mapping):
            inner = dict(inner)
            inner["scale_authority"] = False
            inner["page_scale_calibration"] = False
            inner["skip_unique_bind"] = False
            inner["unique_floor_mark_bind_allowed"] = False
            inner["wall_authority"] = False
            inner["measurement_authorized"] = False
            inner["commercial_publishable"] = False
            rec["registration"] = inner
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["page_scale_calibration"] = False
        rec["scale_authority"] = False
        rec["wall_authority"] = False
        rec["mutates_canonical_walls_openings_rooms"] = False
        rec["section_polygon_invented"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 32:
            break
    return {
        "section_registration_handoffs": rows,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "page_scale_calibration": False,
        "scale_authority": False,
        "wall_authority": False,
        "mutates_canonical_walls_openings_rooms": False,
        "section_polygon_invented": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "section_registration_is_not_scale_or_bind",
    }


def cursor_max_inside_face_is_not_section_or_bind(
    candidates: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R01: MAX inside-face candidate is not a section polygon or unique-bind.

    Cursor never picks a ring and never edits the MAX tracer. A MAX candidate
    does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in candidates or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["pick_winner"] = False
        rec["use_figured_box_as_room_polygon"] = False
        rec["section_polygon_invented"] = False
        rec["wall_authority"] = False
        rec["mutates_canonical_walls_openings_rooms"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "max_inside_face_candidates": rows,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "pick_winner": False,
        "use_figured_box_as_room_polygon": False,
        "section_polygon_invented": False,
        "wall_authority": False,
        "mutates_canonical_walls_openings_rooms": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "max_inside_face_is_not_section_or_bind",
    }


def cursor_wall_band_faces_are_not_wall_authority(
    faces: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R02: raster wall-band faces / MAX axis segments are not wall authority.

    Recognition is not measurement. Cursor does not skip exclusive-room
    unique-bind from these faces and does not invent connectors. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in faces or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(
            payload.get("kind") or "raster_wall_band_face"
        )
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["skip_unique_bind"] = False
        payload["unique_floor_mark_bind_allowed"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "raster_wall_band_faces_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "wall_band_faces_are_not_wall_authority",
    }


def cursor_wall_vs_annotation_is_not_thickness_authority(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R03: wall-band vs thin-annotation distinction is not thickness authority.

    Recognition of two stroke classes is not a measured wall thickness and
    does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        rec["thickness_authority"] = False
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "wall_vs_annotation_receipts": rows,
        "thickness_authority": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "wall_vs_annotation_is_not_thickness_authority",
    }


def cursor_short_returns_are_not_walls(
    returns: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R04: short structural wall returns stay candidates, invent no connectors.

    Recognition is not wall authority. Does not skip exclusive-room unique-bind.
    Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in returns or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_short_return")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["invented_connector"] = False
        payload["skip_unique_bind"] = False
        payload["unique_floor_mark_bind_allowed"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_short_returns_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "invented_connector": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "short_returns_are_not_walls",
    }


def cursor_interrupted_faces_are_not_connectors(
    interruptions: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R05: interrupted raster faces stay open; invent no connectors.

    Collinear face interruptions are reported, never filled. Not wall
    authority and not unique-bind skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in interruptions or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_interrupted_face")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["invented_connector"] = False
        payload["skip_unique_bind"] = False
        payload["unique_floor_mark_bind_allowed"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_interrupted_faces_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "invented_connector": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "interrupted_faces_are_not_connectors",
    }


def cursor_genuine_wall_gaps_are_not_bind_or_openings(
    gaps: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R06: genuine wall gaps stay evidence, not unique-bind or door-kind.

    Gap width is not measurement authority. Gaps are not filled as walls and
    do not skip exclusive-room unique-bind. Never FIRM. Door-kind stays with
    the issuer lane.
    """
    rows: list[dict[str, Any]] = []
    for row in gaps or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_genuine_wall_gap")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["invented_connector"] = False
        payload["filled"] = False
        payload["kind_authorized"] = False
        payload["opening_authorized"] = False
        payload["skip_unique_bind"] = False
        payload["unique_floor_mark_bind_allowed"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_genuine_wall_gaps_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "invented_connector": False,
        "filled": False,
        "kind_authorized": False,
        "opening_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "genuine_wall_gaps_are_not_bind_or_openings",
    }


def cursor_raster_budget_is_not_unique_bind(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R08: raster primitive/memory budget is fail-closed, not unique-bind.

    Hitting the existing primitive cap is ABSTAIN, not exclusive-room unique-bind
    skip and not FIRM.
    """
    rows: list[dict[str, Any]] = []
    exceeded = False
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_primitive_budget")
        rec["exceeded"] = bool(rec.get("exceeded"))
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        if rec["exceeded"]:
            exceeded = True
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_budget_receipts": rows,
        "raster_budget_exceeded": exceeded,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_budget_is_not_unique_bind",
    }


def cursor_protected_quantities_are_retained(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R09: raster recognition does not mutate protected quantities.

    Signed/customer rows and benchmark-defining files stay untouched. Does not
    skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "protected_quantity_retention")
        rec["mutates_signed_customer"] = False
        rec["mutates_protected_quantities"] = False
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "protected_quantity_retention_receipts": rows,
        "mutates_signed_customer": False,
        "mutates_protected_quantities": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "protected_quantities_are_retained",
    }


def cursor_raster_handoff_is_not_a_merge(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU-R10: raster MAX handoff is not a merge and not unique-bind skip.

    Sidecar evidence is review-only. Cursor does not authorize merging
    production code from this receipt. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_max_handoff")
        rec["merge_authorized"] = False
        rec["mutates_canonical_walls_openings_rooms"] = False
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_max_handoff_receipts": rows,
        "merge_authorized": False,
        "mutates_canonical_walls_openings_rooms": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_handoff_is_not_a_merge",
    }


def cursor_raster_colour_is_not_finish_authority(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Raster/poche colour is not finish authority and not unique-bind skip.

    Fill or stroke colour cannot unique-bind a finish code, invent a section
    polygon, or issue an independent hatch m². Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_poche_colour")
        rec["finish_authority"] = False
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["section_polygon_invented"] = False
        rec["issue_section_quantity_from_hatch"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_colour_receipts": rows,
        "finish_authority": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "issue_section_quantity_from_hatch": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_colour_is_not_finish_authority",
    }


def cursor_source_snap_is_not_a_join(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """The existing source snap cap is not a wall join or unique-bind skip.

    Snap is never used to close a raster gap, invent a connector, or skip
    exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_source_snap")
        rec["used_as_join"] = False
        rec["invented_connector"] = False
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_snap_receipts": rows,
        "used_as_join": False,
        "invented_connector": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "source_snap_is_not_a_join",
    }


def cursor_non_wall_enclosed_loops_are_not_walls(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Furniture / non-wall enclosed loops are not walls or unique-bind skip.

    Enclosed loops that are not authenticated wall bands stay candidates.
    They do not invent partitions and do not skip exclusive-room unique-bind.
    Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_non_wall_enclosed_loop")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["section_polygon_invented"] = False
        rec["pick_winner"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_non_wall_loop_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "pick_winner": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "non_wall_enclosed_loops_are_not_walls",
    }


def cursor_one_hop_connectivity_is_not_wall_authority(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """One-hop connectivity is not wall authority and not unique-bind skip.

    A single adjacency hop is not a physical wall, not a join, and does not
    skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_one_hop_connectivity")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["invented_connector"] = False
        rec["used_as_join"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_one_hop_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "invented_connector": False,
        "used_as_join": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "one_hop_connectivity_is_not_wall_authority",
    }


def cursor_evidence_ranking_is_not_wall_authority(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Evidence ranking tiers are not wall authority and not unique-bind skip.

    Ranking a candidate (including a corroborated or non-abstained tier) is
    not a physical wall, not a host, and does not skip exclusive-room
    unique-bind. Cursor never picks a ranking winner. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_evidence_ranking")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["pick_winner"] = False
        rec["hosted_opening_authorized"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_ranking_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "pick_winner": False,
        "hosted_opening_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "evidence_ranking_is_not_wall_authority",
    }


def cursor_opening_host_candidates_are_ambiguous(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Opening-host candidates stay ambiguous and are not unique-bind skip.

    A host candidate is not a physical wall, not a hosted opening, and does
    not skip exclusive-room unique-bind. Cursor never picks a host. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_opening_host_candidate")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["ambiguous_host"] = True
        rec["hosted_opening_authorized"] = False
        rec["pick_winner"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_opening_host_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "ambiguous_host": True,
        "hosted_opening_authorized": False,
        "pick_winner": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "opening_host_candidates_are_ambiguous",
    }


def cursor_assumed_or_empty_detector_is_not_firm(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Assumed, default, or empty-detector values are not FIRM.

    AI, assumed, default, or empty-detector results are not wall authority,
    not a hosted opening, and do not skip exclusive-room unique-bind.
    Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_assumed_or_empty_detector")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["pick_winner"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_assumed_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "pick_winner": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "assumed_or_empty_detector_is_not_firm",
    }


def cursor_title_block_scale_is_not_page_scale(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Title-block scale text is not page-scale authority and not unique-bind skip.

    Title-block scale wording is not a page scale, not wall authority, and
    does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_title_block_scale_text")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["page_scale_calibration"] = False
        rec["scale_authority"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_title_block_scale_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "page_scale_calibration": False,
        "scale_authority": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "title_block_scale_is_not_page_scale",
    }


def cursor_competing_scale_resolver_is_not_authority(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """A competing scale resolver is not page-scale authority.

    A second or legacy scale solve is not a page scale, not wall authority,
    and does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_competing_scale_resolver")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["page_scale_calibration"] = False
        rec["scale_authority"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_competing_scale_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "page_scale_calibration": False,
        "scale_authority": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "competing_scale_resolver_is_not_authority",
    }


def cursor_hosted_opening_geometry_is_diagnostic(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Hosted-opening geometry is diagnostic only and not unique-bind skip.

    Hosted-opening geometry and wall-binding remain unwired diagnostics.
    They are not a physical wall, not a hosted opening, and do not skip
    exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_hosted_opening_geometry")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["hosted_opening_authorized"] = False
        rec["diagnostic_only"] = True
        rec["unwired"] = True
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_hosted_opening_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "hosted_opening_authorized": False,
        "diagnostic_only": True,
        "unwired": True,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "hosted_opening_geometry_is_diagnostic",
    }


def cursor_canonical_translation_is_not_takeoff(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Canonical translation is not takeoff or deduction authority.

    A canonical-level translation stays ineligible for takeoff and
    deductions. It is not a wall and does not skip exclusive-room
    unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_canonical_translation")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["takeoff_eligible"] = False
        rec["deduction_authority"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_canonical_translation_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "takeoff_eligible": False,
        "deduction_authority": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "canonical_translation_is_not_takeoff",
    }


def cursor_gold_or_expected_is_not_authority(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Gold or expected values are not measurement authority.

    Expected quantities, gold mappings, and scorer tolerances are not wall
    authority and do not skip exclusive-room unique-bind. They are not
    prediction inputs. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_gold_or_expected")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["prediction_input"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_gold_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "prediction_input": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "gold_or_expected_is_not_authority",
    }


def cursor_tie_break_is_not_authority(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Nearest, first, or smallest is not a wall-authority tie-break.

    Competing candidates stay retained. Cursor never picks a winner by
    nearest, first, or smallest, and does not skip exclusive-room
    unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for raw in receipts or ():
        rec = dict(raw) if isinstance(raw, Mapping) else {}
        rec["kind"] = str(rec.get("kind") or "raster_nearest_first_smallest_tie")
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["pick_winner"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_tie_break_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "pick_winner": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "tie_break_is_not_authority",
    }


def cursor_wall_candidate_status_is_not_existence(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Candidate status is not physical existence authority.

    A detector status on a wall candidate is not existence, not unique-bind
    skip, and never FIRM. Competing candidates stay retained.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("status"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_wall_candidate_status"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_wall_candidate_status_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "wall_candidate_status_is_not_existence",
    }


def cursor_filename_or_project_name_is_not_prediction(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Filenames and project names are not prediction inputs.

    A source filename, project name, or benchmark identifier is not a
    measurement input, not unique-bind skip, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("token"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_filename_or_project_name"
        rec["prediction_input"] = False
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_filename_receipts": rows,
        "prediction_input": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "filename_or_project_name_is_not_prediction",
    }


def cursor_detection_is_not_measurement_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Detection is not measurement authority.

    A detector hit is not an authoritative measurement, not unique-bind
    skip, and never FIRM. A plausible value stays a candidate.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_detection_not_authority"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_detection_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "detection_is_not_measurement_authority",
    }


def cursor_ai_output_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """AI output is not FIRM measurement authority.

    Model or default AI output is not a measurement, not unique-bind skip,
    and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_ai_output"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_ai_output_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "ai_output_is_not_firm",
    }


def cursor_unknown_or_ambiguous_must_abstain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Unknown, conflicting, stale, or ambiguous evidence must abstain.

    That evidence is not a measurement, not unique-bind skip, and never FIRM.
    Competing candidates stay retained.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unknown_or_ambiguous"
        rec["abstain"] = True
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_abstain_receipts": rows,
        "abstain": True,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "unknown_or_ambiguous_must_abstain",
    }


def cursor_room_face_candidates_are_not_walls(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Room-face candidates are not wall authority.

    Recovered room faces are not walls, not unique-bind skip, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_room_face_candidate"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_room_face_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "room_face_candidates_are_not_walls",
    }


def cursor_new_topology_stays_in_shadow(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """New topology work stays in shadow.

    Unpromoted topology is not takeoff, not unique-bind skip, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_shadow_topology"
        rec["shadow_only"] = True
        rec["takeoff_eligible"] = False
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_shadow_topology_receipts": rows,
        "shadow_only": True,
        "takeoff_eligible": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "new_topology_stays_in_shadow",
    }


def cursor_second_vocabulary_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A second evidence vocabulary is not measurement authority.

    A competing schema, quantity vocabulary, or canonical graph is not a
    measurement, not unique-bind skip, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_second_vocabulary"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_second_vocabulary_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "second_vocabulary_is_not_authority",
    }


def cursor_retain_all_plausible_candidates(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Retain all plausible candidates.

    Competing candidates stay retained. Cursor never picks a winner, does
    not skip exclusive-room unique-bind, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_retained_candidate"
        rec["pick_winner"] = False
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_retained_candidate_receipts": rows,
        "pick_winner": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "retain_all_plausible_candidates",
    }


def cursor_second_quantity_schema_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A second quantity schema is not measurement authority.

    A competing quantity schema is not an issuer, not unique-bind skip, and
    never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_second_quantity_schema"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_second_schema_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "second_quantity_schema_is_not_authority",
    }


def cursor_existing_evidence_contracts_are_required(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Existing evidence contracts are required.

    A replacement evidence status, quantity evidence, or contract-id
    vocabulary is not a measurement, not unique-bind skip, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_evidence_contract"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_evidence_contract_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "existing_evidence_contracts_are_required",
    }


def cursor_second_canonical_graph_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A second canonical graph is not measurement authority.

    A competing canonical graph is not a measurement, not unique-bind skip,
    and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_second_canonical_graph"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_second_graph_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "second_canonical_graph_is_not_authority",
    }


def cursor_source_identity_ownership_is_required(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Document, hash, revision, page, viewport, and entity ownership stay required.

    Dropping or substituting that identity is not a measurement, not unique-bind
    skip, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_source_identity"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_source_identity_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "source_identity_ownership_is_required",
    }


def cursor_authenticated_opening_is_not_full_height_void(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An authenticated opening is not a full-height void.

    Raster or topology evidence must not remove the wall above an
    authenticated frame head. That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_wall_over_opening"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["full_height_void"] = False
        rec["full_height_wall"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_wall_over_opening_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "full_height_void": False,
        "full_height_wall": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "authenticated_opening_is_not_full_height_void",
    }


def cursor_primitive_provenance_must_be_retained(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Path index, stroke, dash, layer, clip, and page coordinates stay retained.

    Dropping that provenance is not a measurement, not unique-bind skip, and
    never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_primitive_provenance"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_primitive_provenance_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "primitive_provenance_must_be_retained",
    }


def cursor_endpoint_only_id_is_not_wall_identity(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Endpoint-only wall-id collisions are not wall identity.

    Ghost candidates stay retained. That collision is not unique-bind skip
    and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_endpoint_only_id"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_endpoint_id_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "endpoint_only_id_is_not_wall_identity",
    }


def cursor_typed_negatives_do_not_delete_candidates(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Opposing typed-negative evidence stays on retained candidates.

    Noise is not deleted before topological assembly. That is not unique-bind
    skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_negative_retention"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_negative_retention_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "typed_negatives_do_not_delete_candidates",
    }


def cursor_proximity_or_envelope_bind_is_not_host(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Proximity, first-bbox, or single-envelope bind is not host ownership.

    That bind is not hosted-opening authority, not unique-bind skip, and
    never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_proximity_envelope_bind"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["hosted_opening_authorized"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_proximity_bind_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "hosted_opening_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "proximity_or_envelope_bind_is_not_host",
    }


def cursor_typical_or_default_is_not_scale_or_height(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Typical door width is not page scale; a default ceiling is not firm height.

    Those defaults are not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_typical_or_default"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["scale_authority"] = False
        rec["height_authority"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_typical_default_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "scale_authority": False,
        "height_authority": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "typical_or_default_is_not_scale_or_height",
    }


def cursor_gap_arc_or_tag_does_not_fabricate_opening(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A gap, arc, or tag does not fabricate host, void, fill, or schedule.

    Those marks stay unmerged. That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_gap_arc_or_tag"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["hosted_opening_authorized"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_gap_arc_tag_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "hosted_opening_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "gap_arc_or_tag_does_not_fabricate_opening",
    }


def cursor_threshold_tuning_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Score or threshold tuning is not measurement authority.

    Raster recognition does not retune gold or thresholds. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_threshold_tune"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_threshold_tune_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "threshold_tuning_is_not_authority",
    }


def cursor_commercial_rows_stay_unpublished(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Raster recognition does not publish commercial or JobHub rows.

    Those rows stay unpublished. That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("candidate_id"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_commercial_row"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["takeoff_eligible"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_commercial_row_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "takeoff_eligible": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "commercial_rows_stay_unpublished",
    }


def cursor_live_predictions_stay_unchanged(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Raster recognition does not change live predictions.

    Live predictions stay unchanged. That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_live_prediction"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["live_prediction_changed"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_live_prediction_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "live_prediction_changed": False,
        "reason": "live_predictions_stay_unchanged",
    }


def cursor_furniture_loops_are_not_walls(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Furniture loops are not walls.

    Recovered furniture loops are not walls, not unique-bind skip, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_furniture_loop"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_furniture_loop_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "reason": "furniture_loops_are_not_walls",
    }


def cursor_extract_from_pdf_is_not_raster_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Raster recognition does not publish through extract_from_pdf.

    extract_from_pdf is not raster authority. That is not unique-bind skip
    and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_extract_pdf"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["takeoff_eligible"] = False
        rec["commercial_publishable"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_extract_pdf_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "takeoff_eligible": False,
        "commercial_publishable": False,
        "reason": "extract_from_pdf_is_not_raster_authority",
    }


def cursor_table_roles_are_not_walls(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Table roles are not walls.

    Recovered table roles stay opposing evidence on retained candidates.
    That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_table_role"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_table_role_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "reason": "table_roles_are_not_walls",
    }


def cursor_grid_roles_are_not_walls(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Grid roles are not walls.

    Recovered grid roles stay opposing evidence on retained candidates.
    That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_grid_role"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_grid_role_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "reason": "grid_roles_are_not_walls",
    }


def cursor_glazing_roles_are_not_walls(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Glazing roles are not walls.

    Recovered glazing roles stay opposing evidence on retained candidates.
    That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_glazing_role"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_glazing_role_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "reason": "glazing_roles_are_not_walls",
    }


def cursor_geometric_gap_width_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Geometric gap width is not measurement authority.

    A recovered gap width is not a figured dimension, opening width, or
    scale. That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_geometric_gap_width"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["scale_authority"] = False
        rec["hosted_opening_authorized"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_gap_width_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "scale_authority": False,
        "hosted_opening_authorized": False,
        "reason": "geometric_gap_width_is_not_authority",
    }


def cursor_dimension_roles_are_not_walls(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Dimension roles are not walls.

    Recovered dimension roles stay opposing evidence on retained candidates.
    That is not unique-bind skip, not scale, and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_dimension_role"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["scale_authority"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_dimension_role_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "scale_authority": False,
        "reason": "dimension_roles_are_not_walls",
    }


def cursor_hatch_ticks_are_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Hatch ticks are not measurement authority.

    Recovered hatch ticks stay opposing evidence on retained candidates.
    That is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_hatch_tick"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["issue_section_quantity_from_hatch"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_hatch_tick_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "issue_section_quantity_from_hatch": False,
        "reason": "hatch_ticks_are_not_authority",
    }


def cursor_count_or_area_default_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A count or area default is not measurement authority.

    Recovered count or area defaults stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_count_area_default"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_count_area_default_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "takeoff_eligible": False,
        "reason": "count_or_area_default_is_not_authority",
    }


def cursor_one_number_callout_is_not_two_axis(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A one-number callout is not a two-axis opening.

    Recovered one-number callouts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_one_number_callout"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["hosted_opening_authorized"] = False
        rec["takeoff_eligible"] = False
        rec["two_axis_opening"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_one_number_callout_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "hosted_opening_authorized": False,
        "takeoff_eligible": False,
        "two_axis_opening": False,
        "reason": "one_number_callout_is_not_two_axis",
    }


def cursor_user_approved_assumed_height_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A USER_APPROVED assumed height is not source FIRM.

    Recovered assumed-height estimates stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_user_approved_assumed_height"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["height_authority"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_user_approved_height_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "height_authority": False,
        "takeoff_eligible": False,
        "reason": "user_approved_assumed_height_is_not_firm",
    }


def cursor_signed_output_bytes_stay_identical(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Unsigned raster work must keep signed customer bytes identical.

    Recovered signed-output mutations stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_signed_output_bytes"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["mutates_signed_customer"] = False
        rec["signed_bytes_identical"] = True
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_signed_output_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "mutates_signed_customer": False,
        "signed_bytes_identical": True,
        "takeoff_eligible": False,
        "reason": "signed_output_bytes_stay_identical",
    }


def cursor_production_and_benchmark_stay_separated(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Production code and benchmark-defining files stay separated.

    Raster recognition does not mix those trees. That is not unique-bind
    skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_truth_separation"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["mutates_protected_quantities"] = False
        rec["benchmark_defining_in_same_change"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_truth_separation_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "mutates_protected_quantities": False,
        "benchmark_defining_in_same_change": False,
        "takeoff_eligible": False,
        "reason": "production_and_benchmark_stay_separated",
    }


def cursor_unnamed_default_height_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An unnamed default wall height is not source FIRM.

    Recovered unnamed default heights stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unnamed_default_height"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["height_authority"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unnamed_default_height_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "height_authority": False,
        "takeoff_eligible": False,
        "reason": "unnamed_default_height_is_not_firm",
    }


def cursor_scorer_tolerance_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A scorer tolerance is not measurement authority.

    Recovered scorer tolerances stay unpublished. That is not unique-bind
    skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_scorer_tolerance"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_scorer_tolerance_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "scorer_tolerance_is_not_authority",
    }


def cursor_development_score_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A development score is not measurement authority.

    Recovered development scores stay unpublished. That is not unique-bind
    skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_development_score"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_development_score_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "development_score_is_not_authority",
    }


def cursor_benchmark_mapping_is_not_prediction(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A benchmark mapping is not a prediction input.

    Recovered benchmark mappings stay unpublished. That is not unique-bind
    skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_benchmark_mapping"
        rec["wall_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_benchmark_mapping_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "benchmark_mapping_is_not_prediction",
    }


def cursor_shared_source_segments_are_not_two_walls(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Shared source segments are not two walls.

    Recovered shared-segment receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_shared_source_segments"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_shared_segment_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "shared_source_segments_are_not_two_walls",
    }


def cursor_length_is_not_a_discard_reason(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Segment length is not a discard reason.

    Recovered length-discard receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_length_not_discard"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_length_discard_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "length_is_not_a_discard_reason",
    }


def cursor_owned_height_evidence_is_required(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Height abstains without owned explicit evidence.

    Recovered owned-height receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_owned_height_required"
        rec["wall_authority"] = False
        rec["height_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_owned_height_receipts": rows,
        "wall_authority": False,
        "height_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "owned_height_evidence_is_required",
    }


def cursor_one_sided_adjacency_is_not_host(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """One-sided adjacency is not host ownership.

    Recovered one-sided host receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_one_sided_adjacency"
        rec["wall_authority"] = False
        rec["hosted_opening_authorized"] = False
        rec["ambiguous_host"] = True
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_one_sided_host_receipts": rows,
        "wall_authority": False,
        "hosted_opening_authorized": False,
        "ambiguous_host": True,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "one_sided_adjacency_is_not_host",
    }


def cursor_orientation_conflict_is_not_hosted_span(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Orientation conflict is not a hosted span.

    Recovered orientation-conflict receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_orientation_conflict"
        rec["wall_authority"] = False
        rec["hosted_opening_authorized"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_orientation_conflict_receipts": rows,
        "wall_authority": False,
        "hosted_opening_authorized": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "orientation_conflict_is_not_hosted_span",
    }


def cursor_missing_jamb_is_not_hosted_span(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Missing jamb proof is not a hosted span.

    Recovered missing-jamb receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_missing_jamb"
        rec["wall_authority"] = False
        rec["hosted_opening_authorized"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_missing_jamb_receipts": rows,
        "wall_authority": False,
        "hosted_opening_authorized": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "missing_jamb_is_not_hosted_span",
    }


def cursor_invalid_centerline_is_not_length(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An invalid centerline is not a wall length.

    Recovered invalid-centerline receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_invalid_centerline"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_invalid_centerline_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "invalid_centerline_is_not_length",
    }


def cursor_identity_mismatch_is_not_length(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Mismatched identities are not a wall length.

    Recovered identity-mismatch receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_identity_mismatch"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_identity_mismatch_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "identity_mismatch_is_not_length",
    }


def cursor_measurement_input_abstain_is_not_length(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An abstained measurement input is not a wall length.

    Recovered measurement-input-abstain receipts stay unpublished. That
    is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_measurement_input_abstain"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_measurement_input_abstain_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "measurement_input_abstain_is_not_length",
    }


def cursor_physical_existence_atom_is_required(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A missing physical-wall existence atom is not a wall length.

    Recovered physical-existence-atom receipts stay unpublished. That is
    not unique-bind skip and never FIRM. Candidate status is not this
    atom.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_physical_existence_atom"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_physical_existence_atom_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "physical_existence_atom_is_required",
    }


def cursor_tiny_or_untraceable_loop_is_not_room(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A tiny or untraceable loop is not a room.

    Recovered tiny-or-untraceable-loop receipts stay unpublished. That
    is not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_tiny_or_untraceable_loop"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_tiny_loop_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "tiny_or_untraceable_loop_is_not_room",
    }


def cursor_unsafe_viewport_is_not_topology(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An unsafe viewport is not topology.

    Recovered unsafe-viewport receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unsafe_viewport"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unsafe_viewport_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unsafe_viewport_is_not_topology",
    }


def cursor_junction_review_is_not_chain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A junction-review receipt is not a wall chain.

    Recovered junction-review receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_junction_review"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_junction_review_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "junction_review_is_not_chain",
    }


def cursor_dashed_or_layer_metadata_is_not_discard(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Dashed or layer metadata is not a discard reason.

    Recovered dashed-or-layer-metadata receipts stay unpublished. That
    is not unique-bind skip and never FIRM. Candidates stay retained.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_dashed_or_layer_metadata"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_dashed_layer_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "dashed_or_layer_metadata_is_not_discard",
    }


def cursor_scale_binding_requires_firm_measurement(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Scale binding without firm measurement is not page scale.

    Recovered unfirm scale-binding receipts stay unpublished. That is
    not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_scale_binding_unfirm"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["scale_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_scale_binding_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "scale_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "scale_binding_requires_firm_measurement",
    }


def cursor_unpaired_dangling_end_is_not_host(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An unpaired dangling end is not a hosted opening.

    Recovered unpaired-dangling-end receipts stay unpublished. That is
    not unique-bind skip and never FIRM. Host stays ambiguous.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unpaired_dangling_end"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["hosted_opening_authorized"] = False
        rec["ambiguous_host"] = True
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_dangling_end_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "hosted_opening_authorized": False,
        "ambiguous_host": True,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unpaired_dangling_end_is_not_host",
    }


def cursor_stale_or_conflicting_must_abstain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Stale or conflicting evidence must abstain.

    Recovered stale-or-conflicting receipts stay unpublished. That is
    not unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_stale_or_conflicting"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_stale_conflict_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "stale_or_conflicting_must_abstain",
    }


def cursor_typical_door_width_is_not_scale(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A typical door width is not page scale.

    Recovered typical-door-width receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_typical_door_width"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["scale_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_typical_door_width_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "scale_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "typical_door_width_is_not_scale",
    }


def cursor_generic_figured_dimension_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A generic figured-dimension atom is not wall existence.

    Recovered generic figured-dimension receipts stay unpublished. That
    is not unique-bind skip and never FIRM. Span-identity evidence is
    still required before this atom can raise wall-length authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_generic_figured_dimension"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_generic_figured_dimension_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "generic_figured_dimension_is_not_firm",
    }


def cursor_l_corner_or_endpoint_is_not_chain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An L-corner, endpoint, or ambiguous junction is not a wall chain.

    Recovered L-corner / endpoint / ambiguous-junction receipts stay
    unpublished. That is not unique-bind skip and never FIRM. W4 does
    not chain across these junctions.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_l_corner_or_endpoint"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_l_corner_endpoint_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "l_corner_or_endpoint_is_not_chain",
    }


def cursor_two_wall_host_is_ambiguous(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Two candidate host walls are not hosted-opening ownership.

    Recovered two-wall-host receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Hosted binding abstains on two
    walls.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_two_wall_host"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["hosted_opening_authorized"] = False
        rec["ambiguous_host"] = True
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_two_wall_host_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "hosted_opening_authorized": False,
        "ambiguous_host": True,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "two_wall_host_is_ambiguous",
    }


def cursor_graphic_scale_bar_is_not_page_scale(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A graphic scale bar is not page-scale authority.

    Recovered graphic-scale-bar receipts stay unpublished. That is not
    unique-bind skip and never FIRM. A scale-bar match does not override
    a source restriction against obtaining dimensions by scaling.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_graphic_scale_bar"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["scale_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_graphic_scale_bar_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "scale_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "graphic_scale_bar_is_not_page_scale",
    }


def cursor_cid_decoded_label_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A CID-decoded label is not firm geometry authority.

    Recovered CID-decoded-label receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_cid_decoded_label"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_cid_decoded_label_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "cid_decoded_label_is_not_firm",
    }


def cursor_derived_viewport_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A DERIVED viewport is not firm geometry authority.

    Recovered derived-viewport receipts stay unpublished. That is not
    unique-bind skip and never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_derived_viewport"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_derived_viewport_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "derived_viewport_is_not_firm",
    }


def cursor_non_representative_wall_must_not_publish(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A non-representative wall is not publishable length.

    Recovered non-representative-wall receipts stay unpublished. That is
    not unique-bind skip and never FIRM. Only a wall in the physical
    equivalence representative set may publish.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_non_representative_wall"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_non_representative_wall_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "non_representative_wall_must_not_publish",
    }


def cursor_entity_status_disagreement_is_rejected(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A caller-supplied entity whose status disagrees is rejected.

    Existence is independently recomputed from evidence atoms. A disagreeing
    entity status is not unique-bind skip and never FIRM. Candidate status
    remains not existence authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("status"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_entity_status_disagreement"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_entity_status_disagreement_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "entity_status_disagreement_is_rejected",
    }


def cursor_shadow_graph_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A shadow graph is not firm geometry authority.

    Recovered shadow-graph receipts stay unpublished. That is not unique-bind
    skip and never FIRM. Shadow topology does not publish walls or rooms.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_shadow_graph"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_shadow_graph_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "shadow_graph_is_not_firm",
    }


def cursor_rejected_crossing_is_not_chain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A rejected crossing is not a wall chain.

    Recovered rejected-crossing receipts stay unpublished. That is not
    unique-bind skip and never FIRM. W3 rejected crossings abstain the
    junction; they do not invent a connector.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_rejected_crossing"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_rejected_crossing_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "rejected_crossing_is_not_chain",
    }


def cursor_unresolved_junction_is_not_chain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A W3 UNRESOLVED junction is not a wall chain.

    Recovered unresolved-junction receipts stay unpublished. That is not
    unique-bind skip and never FIRM. The junction abstains; it does not
    invent a connector.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unresolved_junction"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unresolved_junction_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unresolved_junction_is_not_chain",
    }


def cursor_default_ceiling_height_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A default ceiling height is not source FIRM.

    Recovered default-ceiling receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Height abstains without owned
    explicit evidence.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_default_ceiling_height"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["height_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_default_ceiling_height_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "height_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "default_ceiling_height_is_not_firm",
    }


def cursor_jobhub_blocked_row_is_refused(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """JobHub commercial mode refuses blocked rows.

    Recovered blocked-row receipts stay unpublished. That is not unique-bind
    skip and never FIRM. Commercial adapter drops abstained quantities.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_jobhub_blocked_row"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["commercial_publishable"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_jobhub_blocked_row_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "jobhub_blocked_row_is_refused",
    }


def cursor_text_frame_is_not_a_discard(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A text-frame segment is metadata only, not a discard reason.

    Recovered text-frame receipts stay unpublished. That is not unique-bind
    skip and never FIRM. Length is never a discard reason. Candidates stay
    retained.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_text_frame"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_text_frame_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "text_frame_is_not_a_discard",
    }


def cursor_cross_project_authority_is_rejected(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Cross-project authority is not measurement authority.

    Recovered cross-project receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Authority does not transfer across
    projects or revisions.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_cross_project_authority"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_cross_project_authority_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "cross_project_authority_is_rejected",
    }


def cursor_stale_signed_receipt_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A stale signed receipt is not measurement authority.

    Recovered stale-signed receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Signed customer bytes stay identical.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_stale_signed_receipt"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["mutates_signed_customer"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_stale_signed_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "mutates_signed_customer": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "stale_signed_receipt_is_not_authority",
    }


def cursor_silent_identity_conflict_must_abstain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A silent identity conflict must abstain.

    Recovered silent-identity-conflict receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Competing identities are not resolved by
    nearest, first, or smallest.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_silent_identity_conflict"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_silent_identity_conflict_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "silent_identity_conflict_must_abstain",
    }


def cursor_partial_opening_universe_is_not_count(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A partial opening universe is not a published count.

    Recovered partial-universe receipts stay unpublished. That is not
    unique-bind skip and never FIRM. An incomplete census cannot issue
    an opening count.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_partial_opening_universe"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["count_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_partial_opening_universe_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "count_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "partial_opening_universe_is_not_count",
    }


def cursor_commit_receipt_bypass_is_rejected(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Bypassing commit-receipt verification is rejected.

    Recovered bypass receipts stay unpublished. That is not unique-bind
    skip and never FIRM. Commit identity must be independently verified.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_commit_receipt_bypass"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["verification_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_commit_receipt_bypass_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "verification_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "commit_receipt_bypass_is_rejected",
    }


def cursor_duplicated_nested_json_must_abstain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Lossily parsed duplicated nested JSON keys must abstain.

    Recovered duplicated-key receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Competing nested keys are not
    resolved by first, last, or nearest.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_duplicated_nested_json"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["parse_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_duplicated_nested_json_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "parse_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "duplicated_nested_json_must_abstain",
    }


def cursor_hosted_opening_wall_binding_is_diagnostic(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Hosted-opening wall binding is diagnostic only.

    Recovered binding receipts stay unpublished. That is not unique-bind
    skip and never FIRM. The unwired wall-binding producer is not a host.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_hosted_opening_wall_binding"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["host_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_hosted_opening_wall_binding_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "host_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "hosted_opening_wall_binding_is_diagnostic",
    }


def cursor_ranking_corroborated_is_not_host(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A CORROBORATED ranking tier is not a hosted-opening host.

    Recovered ranking receipts stay unpublished. That is not unique-bind
    skip and never FIRM. Hosted-opening consumption of ranking remains
    blocked.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_ranking_corroborated"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["ranking_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_ranking_corroborated_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "ranking_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "ranking_corroborated_is_not_host",
    }


def cursor_default_two_point_eight_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A default two-point-eight metre height is not source FIRM.

    Recovered default-height receipts stay unpublished. That is not
    unique-bind skip and never FIRM. An assumed storey height is not
    owned height evidence.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_default_two_point_eight"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["height_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_default_two_point_eight_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "height_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "default_two_point_eight_is_not_firm",
    }


def cursor_w10_takeoff_eligible_stays_false(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """W10 canonical translation stays takeoff-ineligible.

    Recovered W10 receipts stay unpublished. That is not unique-bind skip
    and never FIRM. takeoff_eligible and deduction_authority stay False.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w10_takeoff_eligible"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["deduction_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w10_takeoff_eligible_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "deduction_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w10_takeoff_eligible_stays_false",
    }


def cursor_unproven_opening_kind_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An unproven door or window kind is not source FIRM.

    Recovered unproven-kind receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Kind is not inferred from a gap,
    swing, or schedule-absent detector.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unproven_opening_kind"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["kind_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unproven_opening_kind_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "kind_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unproven_opening_kind_is_not_firm",
    }


def cursor_unpublished_source_room_face_is_not_finish(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An unpublished SourceRoomFace is not finish authority.

    Recovered unpublished-face receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Finish cannot bind without a
    published source room face.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unpublished_source_room_face"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["finish_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unpublished_source_room_face_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "finish_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unpublished_source_room_face_is_not_finish",
    }


def cursor_missing_host_is_not_opening(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An opening without an authenticated host wall is not a quantity.

    Recovered missing-host receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Absence of a host is not an
    opening measurement.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_missing_host"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["host_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_missing_host_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "host_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "missing_host_is_not_opening",
    }


def cursor_unproven_frame_is_not_opening(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An opening without a proven frame is not a quantity.

    Recovered unproven-frame receipts stay unpublished. That is not
    unique-bind skip and never FIRM. A host without an authenticated
    frame is not opening measurement.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unproven_frame"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["frame_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unproven_frame_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "frame_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unproven_frame_is_not_opening",
    }


def cursor_elevation_frame_area_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A marked elevation frame area is not source FIRM.

    Recovered elevation-frame-area receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Gross frame area from an elevation
    mark is not an authenticated opening quantity.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_elevation_frame_area"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["area_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_elevation_frame_area_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "area_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "elevation_frame_area_is_not_firm",
    }


def cursor_diagnostic_substage_is_not_score(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A diagnostic substage is not an official score.

    Recovered diagnostic-substage receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Raster or inside-face diagnostics
    are not the source-native preview and not frozen scoring.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_diagnostic_substage"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["score_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_diagnostic_substage_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "score_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "diagnostic_substage_is_not_score",
    }


def cursor_unpublished_room_outline_is_not_finish(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An unpublished room outline is not finish authority.

    Recovered unpublished-outline receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Finish cannot bind without a
    published room outline.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unpublished_room_outline"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["finish_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unpublished_room_outline_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "finish_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unpublished_room_outline_is_not_finish",
    }


def cursor_assumed_external_door_height_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An assumed external-door height is not source FIRM.

    Recovered assumed-height receipts stay unpublished. That is not
    unique-bind skip and never FIRM. A provisional estimate labelled
    verify-on-site is not owned height evidence.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_assumed_external_door_height"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["height_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_assumed_external_door_height_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "height_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "assumed_external_door_height_is_not_firm",
    }


def cursor_candidate_topology_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Candidate topology is not source FIRM.

    Recovered candidate-topology receipts stay unpublished. That is not
    unique-bind skip and never FIRM. A CANDIDATE is unverified topology,
    not measurement authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_candidate_topology"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["topology_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_candidate_topology_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "topology_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "candidate_topology_is_not_firm",
    }


def cursor_unpublished_finish_definition_is_not_occurrence(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An unpublished finish definition is not an occurrence quantity.

    Recovered unpublished-definition receipts stay unpublished. That is not
    unique-bind skip and never FIRM. An abstained finish definition is not
    occurrence authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unpublished_finish_definition"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["occurrence_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unpublished_finish_definition_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "occurrence_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unpublished_finish_definition_is_not_occurrence",
    }


def cursor_incomplete_schedule_is_not_count(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Incomplete schedule parsing is not a published opening count.

    Recovered incomplete-schedule receipts stay unpublished. That is not
    unique-bind skip and never FIRM. An incomplete schedule parse is not
    count authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_incomplete_schedule"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["count_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_incomplete_schedule_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "count_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "incomplete_schedule_is_not_count",
    }


def cursor_undocumented_raked_pitch_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An undocumented raked pitch is not source FIRM.

    Recovered undocumented-pitch receipts stay unpublished. That is not
    unique-bind skip and never FIRM. A raked ceiling without owned pitch
    evidence is not pitch or height authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_undocumented_raked_pitch"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["pitch_authority"] = False
        rec["height_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_undocumented_raked_pitch_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "pitch_authority": False,
        "height_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "undocumented_raked_pitch_is_not_firm",
    }


def cursor_ceiling_plan_without_independent_frame_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A ceiling plan without an independent frame is not source FIRM.

    Recovered no-independent-frame receipts stay unpublished. That is not
    unique-bind skip and never FIRM. A ceiling plan lacking an independent
    frame is not frame or measurement authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_ceiling_without_independent_frame"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["independent_frame_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_ceiling_without_independent_frame_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "independent_frame_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "ceiling_plan_without_independent_frame_is_not_firm",
    }


def cursor_fill_without_void_is_not_opening(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A door or window filling without an authenticated void is not an opening.

    Recovered fill-without-void receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Fill, host, void, and schedule identity
    stay separate objects; fill alone is not opening authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_fill_without_void"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["fill_authority"] = False
        rec["void_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_fill_without_void_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "fill_authority": False,
        "void_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "fill_without_void_is_not_opening",
    }


def cursor_schedule_type_is_not_opening(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A schedule or type identity alone is not an opening quantity.

    Recovered schedule-type receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Host, void, fill, and schedule
    identity stay separate objects; type identity alone is not opening
    authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_schedule_type_without_opening"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["type_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_schedule_type_without_opening_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "type_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "schedule_type_is_not_opening",
    }


def cursor_competing_cross_sheet_registration_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Competing cross-sheet registrations stay candidate-tier, not FIRM.

    Recovered competing-registration receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Two plausible registrations are not
    join or measurement authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_competing_cross_sheet_registration"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["registration_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_competing_cross_sheet_registration_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "registration_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "competing_cross_sheet_registration_is_not_firm",
    }


def cursor_unordered_width_height_is_not_two_axis(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Unordered width/height axes are not a two-axis opening.

    Recovered unordered-axis receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Width and height without owned
    axis order are not two-axis opening authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unordered_width_height"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["axis_order_authority"] = False
        rec["two_axis_opening"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unordered_width_height_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "axis_order_authority": False,
        "two_axis_opening": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unordered_width_height_is_not_two_axis",
    }


def cursor_plain_floor_area_is_not_finish(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A plain floor area is not a finish quantity.

    Recovered plain-floor-area receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Floor area without a bound finish
    definition and occurrence is not finish authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_plain_floor_area"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["finish_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_plain_floor_area_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "finish_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "plain_floor_area_is_not_finish",
    }


def cursor_w5_floor_area_is_not_quantity(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A W5 RoomCandidate floor area is not a measured quantity.

    Recovered W5 floor-area receipts stay unpublished. That is not
    unique-bind skip and never FIRM. RoomCandidate.floor_area_m2 stays
    None and is not area authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w5_floor_area"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["area_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w5_floor_area_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "area_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w5_floor_area_is_not_quantity",
    }


def cursor_figured_area_is_not_opening(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A figured area is not a complete opening.

    Recovered figured-area receipts stay unpublished. That is not
    unique-bind skip and never FIRM. A figured area does not establish
    a host, frame, void, or published count.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_figured_area"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["host_authority"] = False
        rec["frame_authority"] = False
        rec["void_authority"] = False
        rec["count_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_figured_area_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "host_authority": False,
        "frame_authority": False,
        "void_authority": False,
        "count_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "figured_area_is_not_opening",
    }


def cursor_w10_deduction_authority_stays_false(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """W10 canonical translation stays deduction-ineligible.

    Recovered W10 deduction receipts stay unpublished. That is not
    unique-bind skip and never FIRM. deduction_authority stays False.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w10_deduction_authority"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["deduction_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w10_deduction_authority_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "deduction_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w10_deduction_authority_stays_false",
    }


def cursor_w9_does_not_mutate_topology(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """W9 does not mutate topology.

    Recovered W9 topology receipts stay unpublished. That is not
    unique-bind skip and never FIRM. W9 does not mutate walls,
    openings, or rooms.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w9_topology"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["mutates_topology"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w9_topology_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "mutates_topology": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w9_does_not_mutate_topology",
    }


def cursor_w4_length_is_not_quantity(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A W4 WallCandidate length is not a measured quantity.

    Recovered W4 length receipts stay unpublished. That is not
    unique-bind skip and never FIRM. WallCandidate.length_m stays
    None and is not length authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w4_length"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["length_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w4_length_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "length_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w4_length_is_not_quantity",
    }


def cursor_w4_thickness_is_not_authority(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A W4 WallCandidate thickness is not measurement authority.

    Recovered W4 thickness receipts stay unpublished. That is not
    unique-bind skip and never FIRM. WallCandidate.thickness_m stays
    None and thickness_authority stays provisional, not FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w4_thickness"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["thickness_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w4_thickness_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "thickness_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w4_thickness_is_not_authority",
    }


def cursor_finish_under_wall_is_not_finish(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Finish under a wall is not a finish quantity.

    Recovered finish-under-wall receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Finishes measure to the internal
    wall face; they do not tile under walls.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_finish_under_wall"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["finish_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_finish_under_wall_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "finish_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "finish_under_wall_is_not_finish",
    }


def cursor_w10_height_is_not_quantity(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """W10 canonical translation does not mint a height.

    Recovered W10 height receipts stay unpublished. That is not
    unique-bind skip and never FIRM. CanonicalWall.height_m stays
    None and is not height authority.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w10_height"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["height_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w10_height_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "height_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w10_height_is_not_quantity",
    }


def cursor_w10_openings_are_not_universe(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """W10 canonical translation does not mint openings.

    Recovered W10 openings receipts stay unpublished. That is not
    unique-bind skip and never FIRM. CanonicalWall.openings stays
    empty and is not an opening universe.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w10_openings"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w10_openings_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w10_openings_are_not_universe",
    }


def cursor_multiple_snapshots_are_never_aliased(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Multiple snapshots are never aliased.

    Recovered multiple-snapshot receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Historical objects keep their
    original bodies; snapshots are not merged.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_multiple_snapshot"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["snapshot_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_multiple_snapshot_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "snapshot_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "multiple_snapshots_are_never_aliased",
    }


def cursor_w7_host_is_not_opening(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """W7 always emits an ambiguous host.

    Recovered W7 host receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Ambiguous host status is
    not a hosted-opening quantity.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_w7_host"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_w7_host_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "w7_host_is_not_opening",
    }


def cursor_duplicate_wall_ids_must_abstain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Duplicate wall ids abstain in the batch builder.

    Recovered duplicate-wall-id receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Overlapping source segments also
    abstain and do not mint a length.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_duplicate_wall_id"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_duplicate_wall_id_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "duplicate_wall_ids_must_abstain",
    }


def cursor_overlapping_source_segments_must_abstain(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Overlapping source segments abstain in the batch builder.

    Recovered overlapping-source-segment receipts stay unpublished.
    That is not unique-bind skip and never FIRM. They do not mint a
    wall length.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_overlapping_source_segment"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_overlapping_source_segment_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "overlapping_source_segments_must_abstain",
    }


def cursor_bare_viewport_or_level_is_not_distinct(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A bare viewport or level id is not DISTINCT proof.

    Recovered bare-viewport/level receipts stay unpublished. That is
    not unique-bind skip and never FIRM. Only proven geometry plus
    provenance can classify a wall pair as DISTINCT.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_bare_viewport_level"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_bare_viewport_level_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "bare_viewport_or_level_is_not_distinct",
    }


def cursor_physical_identities_are_required(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Batch wall-length physical identities are required.

    Recovered physical-identities receipts stay unpublished. That is
    not unique-bind skip and never FIRM. physical_identities is not
    optional on the batch builder.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_physical_identities"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_physical_identities_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "physical_identities_are_required",
    }


def cursor_legacy_default_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A legacy_default height token is not FIRM.

    Recovered legacy-default receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Wall height accepts only owned
    explicit kinds or a corroborated datum pair.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_legacy_default"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["height_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_legacy_default_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "height_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "legacy_default_is_not_firm",
    }


def cursor_scale_binding_universe_must_be_complete(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An incomplete scale-binding universe is not FIRM.

    Recovered scale-binding-universe receipts stay unpublished. That
    is not unique-bind skip and never FIRM. An omitted sibling
    viewport does not complete the binding universe.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_scale_binding_universe"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["scale_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_scale_binding_universe_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "scale_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "scale_binding_universe_must_be_complete",
    }


def cursor_default_collector_keeps_behavior(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Default collector calls keep existing behavior.

    Recovered default-collector receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Strict explicit recovery also
    keeps its existing behavior and does not mint openings.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_default_collector"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_default_collector_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "default_collector_keeps_behavior",
    }


def cursor_historical_bodies_are_retained(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Historical objects retain their original bodies.

    Recovered historical-body receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Historical objects and quantities
    retain their original bodies and do not mint openings.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_historical_body"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_historical_body_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "historical_bodies_are_retained",
    }


def cursor_published_count_is_not_new_recovery(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A published opening count is not new recovery.

    Recovered published-count receipts stay unpublished. That is not
    unique-bind skip and never FIRM. An already published opening
    count or net-wall total is not a new recovery.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_published_count"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_published_count_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "published_count_is_not_new_recovery",
    }


def cursor_append_only_area_is_not_new_count(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An append-only area path is not a new count.

    Recovered append-only-area receipts stay unpublished. That is not
    unique-bind skip and never FIRM. The source-reproved append-only
    area path does not mint a new opening count.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_append_only_area"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_append_only_area_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "append_only_area_is_not_new_count",
    }


def cursor_non_floor_plan_page_is_not_recovery(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A non-floor-plan page is not recovery.

    Recovered non-floor-plan-page receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Recovery is limited to a
    source-classified floor-plan topology page.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_non_floor_plan_page"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_non_floor_plan_page_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "non_floor_plan_page_is_not_recovery",
    }


def cursor_published_net_wall_is_not_new_recovery(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A published net-wall total is not new recovery.

    Recovered published-net-wall receipts stay unpublished. That is not
    unique-bind skip and never FIRM. An already published net-wall
    total is not a new recovery and does not mint openings.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_published_net_wall"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_published_net_wall_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "published_net_wall_is_not_new_recovery",
    }


def cursor_shadow_hosted_span_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """A shadow-scoped hosted span is not FIRM.

    Recovered shadow-hosted-span receipts stay unpublished. That is not
    unique-bind skip and never FIRM. Live shadow-scoped hosted-opening
    spans do not mint openings.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_shadow_hosted_span"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_shadow_hosted_span_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "shadow_hosted_span_is_not_firm",
    }


def cursor_unsupported_opening_area_is_not_recovery(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """An unsupported opening area is not recovery.

    Recovered unsupported-opening-area receipts stay unpublished. That
    is not unique-bind skip and never FIRM. Recovery is limited to
    supported opening areas and does not mint openings.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unsupported_opening_area"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unsupported_opening_area_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unsupported_opening_area_is_not_recovery",
    }


def cursor_hosted_opening_evidence_found_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """HostedOpeningEvidence found is not FIRM.

    Recovered hosted-evidence-found receipts stay unpublished. That is
    not unique-bind skip and never FIRM. A found hosted-opening
    evidence status does not mint openings.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_hosted_evidence_found"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_hosted_evidence_found_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "hosted_opening_evidence_found_is_not_firm",
    }


def cursor_hosted_opening_evidence_abstained_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """HostedOpeningEvidence abstained is not FIRM.

    Recovered hosted-evidence-abstained receipts stay unpublished. That
    is not unique-bind skip and never FIRM. An abstained hosted-opening
    evidence status does not mint openings.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_hosted_evidence_abstained"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_hosted_evidence_abstained_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "hosted_opening_evidence_abstained_is_not_firm",
    }


def cursor_opening_provenance_shadow_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Opening provenance shadow is not FIRM.

    Recovered opening-provenance-shadow receipts stay unpublished. That
    is not unique-bind skip and never FIRM. Opening provenance shadow
    never mutates pred_dict or F.9.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_opening_provenance_shadow"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_opening_provenance_shadow_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "opening_provenance_shadow_is_not_firm",
    }


def cursor_opening_deduction_readiness_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Opening deduction readiness is not FIRM.

    Recovered opening-deduction-readiness receipts stay unpublished. That
    is not unique-bind skip and never FIRM. Development-only deduction
    readiness does not mint openings.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_opening_deduction_readiness"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_opening_deduction_readiness_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "opening_deduction_readiness_is_not_firm",
    }


def cursor_unwired_wall_net_area_is_not_firm(
    receipts: Sequence[Any] | None,
) -> dict[str, Any]:
    """Unwired wall-net-area quantity is not FIRM.

    Recovered unwired-wall-net-area receipts stay unpublished. That is
    not unique-bind skip and never FIRM. A development-only wall-net-area
    quantity has no live caller and does not mint net wall.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for raw in receipts or ():
        if not isinstance(raw, Mapping):
            continue
        rec = dict(raw)
        identity = (
            rec.get("kind"),
            rec.get("page_id"),
            rec.get("page_index"),
            rec.get("entity_id"),
            rec.get("bbox"),
        )
        if identity in seen:
            continue
        seen.add(identity)
        rec["kind"] = "raster_unwired_wall_net_area"
        rec["wall_authority"] = False
        rec["existence_authority"] = False
        rec["implies_partition_wall"] = False
        rec["splits_parent_room"] = False
        rec["skip_unique_bind"] = False
        rec["unique_floor_mark_bind_allowed"] = False
        rec["measurement_authorized"] = False
        rec["opening_authority"] = False
        rec["prediction_input"] = False
        rec["takeoff_eligible"] = False
        rows.append(rec)
        if len(rows) >= 8:
            break
    return {
        "raster_unwired_wall_net_area_receipts": rows,
        "wall_authority": False,
        "existence_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "opening_authority": False,
        "prediction_input": False,
        "takeoff_eligible": False,
        "reason": "unwired_wall_net_area_is_not_firm",
    }


def cursor_section_label_is_not_exclusive_room(
    proposed_room_label: str | None,
    section_labels: Sequence[Mapping[str, Any]] | None,
) -> dict[str, Any]:
    """A finish/functional section label is not an enclosed physical room.

    Caller supplies section receipts from ``cursor_open_plan_section_label_receipts``.
    Labels that are not among those receipts (for example an independent office)
    are left unchanged. Does not invent a parent polygon or split a room.
    """
    needle = " ".join(str(proposed_room_label or "").strip().upper().split())
    texts: list[str] = []
    for row in section_labels or ():
        if not isinstance(row, Mapping):
            continue
        text = " ".join(str(row.get("text") or "").strip().upper().split())
        if text:
            texts.append(text)
    distinct = tuple(dict.fromkeys(texts))
    is_section = bool(needle) and needle in distinct
    return {
        "proposed_room_label": needle or None,
        "matched_open_plan_section": is_section,
        "open_plan_section_count": len(distinct),
        "exclusive_physical_room": False if is_section else None,
        "use_as_floor_polygon_target": False if is_section else None,
        "skip_wall_bounded_unique_mark_registrar": True if is_section else None,
        "require_unique_plan_mark": False if is_section else None,
        "unique_floor_mark_bind_allowed": False if is_section else None,
        "retain_parent_room_identity": True if is_section else None,
        "splits_parent_room": False,
        "implies_partition_wall": False,
        "section_polygon_invented": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_parent_box_from_open_plan_section_labels(
    section_labels: Sequence[Mapping[str, Any]] | None,
) -> dict[str, Any]:
    """Axis-aligned box of native section labels on each page.

    Coverage hint only. Not a wall, not an invented section polygon, and
    not measurement authority.
    """
    by_page: dict[Any, list[tuple[float, float, float, float]]] = {}
    for row in section_labels or ():
        if not isinstance(row, Mapping):
            continue
        box = _seg4(row.get("bbox") or row.get("label_bbox"))
        if box is None:
            continue
        by_page.setdefault(row.get("page_index"), []).append(box)
    pages: list[dict[str, Any]] = []
    for page_index, boxes in by_page.items():
        parent = (
            min(box[0] for box in boxes),
            min(box[1] for box in boxes),
            max(box[2] for box in boxes),
            max(box[3] for box in boxes),
        )
        pages.append(
            {
                "page_index": page_index,
                "parent_room_box": list(parent),
                "section_label_count": len(boxes),
                "parent_box_is_wall": False,
                "section_polygon_invented": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
    return {
        "pages": pages,
        "parent_box_is_wall": False,
        "section_polygon_invented": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_open_plan_section_boundary_receipt(
    *,
    section_labels: Sequence[Mapping[str, Any]] | None = None,
    finish_marks: Sequence[Mapping[str, Any]] | None = None,
    hatch_regions: Sequence[Any] | None = None,
    parent_room_box: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Classify whether a section finish boundary is exclusive or ambiguous.

    Exclusive means one hatch contains exactly one section label and exactly
    one finish code, with no other labelled hatch. Cursor still does not
    authorize an independent section quantity or unique bind.
    """
    labels = [row for row in (section_labels or ()) if isinstance(row, Mapping)]
    parent = cursor_parent_box_from_open_plan_section_labels(labels)
    box = parent_room_box
    if box is None and parent["pages"]:
        box = parent["pages"][0]["parent_room_box"]
    marks = cursor_finish_marks_inside_box(finish_marks, box)
    hatches = cursor_hatch_regions_inside_parent_box(hatch_regions, box)
    codes = tuple(
        dict.fromkeys(
            str(row.get("code") or "").strip().upper()
            for row in marks
            if str(row.get("code") or "").strip()
        )
    )
    exclusive_rows: list[dict[str, Any]] = []
    for hatch in hatches:
        hatch_box = hatch.get("bbox")
        hatch_seg = _seg4(hatch_box)
        labels_in: list[Mapping[str, Any]] = []
        for row in labels:
            mid = _midpoint_xy(row.get("bbox") or row.get("label_bbox"))
            if hatch_seg is None or mid is None:
                continue
            if hatch_seg[0] <= mid[0] <= hatch_seg[2] and hatch_seg[1] <= mid[1] <= hatch_seg[3]:
                labels_in.append(row)
        marks_in = cursor_finish_marks_inside_box(marks, hatch_box)
        hatch_codes = tuple(
            dict.fromkeys(
                str(row.get("code") or "").strip().upper()
                for row in marks_in
                if str(row.get("code") or "").strip()
            )
        )
        if len(labels_in) == 1 and len(hatch_codes) == 1:
            exclusive_rows.append(
                {
                    "label": labels_in[0].get("text"),
                    "code": hatch_codes[0],
                    "hatch_bbox": list(hatch_box),
                }
            )
    exclusive = len(exclusive_rows) == 1 and len(hatches) >= 1
    return {
        "parent_room_box": None if box is None else list(box),
        "section_label_count": len(labels),
        "distinct_finish_codes_in_parent": list(codes),
        "hatch_count_in_parent": len(hatches),
        "exclusive_hatch_for_one_section": exclusive,
        "exclusive_hatch_rows": exclusive_rows if exclusive else [],
        "section_boundary_ambiguous": not exclusive,
        "independent_section_quantity_allowed": False,
        "issue_section_quantity_from_hatch": False,
        "unique_floor_mark_bind_allowed": False,
        "section_polygon_invented": False,
        "splits_parent_room": False,
        "implies_partition_wall": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_hatch_cannot_issue_section_quantity(
    *,
    exclusive_hatch_for_one_section: Any = None,
    hatch_tick_regions: Sequence[Any] | None = None,
    hatch_regions: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Hatch ticks/fills are section-transition evidence, never an m².

    Even an exclusive hatch classification cannot issue an independent
    section quantity, unique-bind a finish, or invent a section polygon.
    Colour is not authority. Never FIRM.
    """
    ticks = tuple(
        dict(row) for row in (hatch_tick_regions or ()) if isinstance(row, Mapping)
    )
    regions = tuple(
        dict(row) if isinstance(row, Mapping) else {"bbox": list(row)}
        for row in (hatch_regions or ())
        if isinstance(row, (Mapping, Sequence)) and not isinstance(row, (str, bytes))
    )
    return {
        "exclusive_hatch_for_one_section": bool(exclusive_hatch_for_one_section),
        "hatch_tick_count": len(ticks),
        "hatch_region_count": len(regions),
        "issue_section_quantity_from_hatch": False,
        "independent_section_quantity_allowed": False,
        "unique_floor_mark_bind_allowed": False,
        "section_polygon_invented": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "hatch_ticks_cannot_issue_section_quantity",
    }


def cursor_competing_same_code_plan_marks(
    marks: Sequence[Mapping[str, Any]] | None,
    *,
    claimed_x: Any = None,
    claimed_y: Any = None,
) -> dict[str, Any]:
    """Retain every mark that shares a code with a bbox containing ``(x, y)``.

    Containing-bbox identity is not a nearest/first/smallest winner. Remaining
    same-code marks stay competing. Not measurement authority.
    """
    try:
        px, py = float(claimed_x), float(claimed_y)
    except (TypeError, ValueError):
        return {
            "same_code_count": 0,
            "codes": [],
            "marks": [],
            "unique_plan_occurrence": False,
            "pick_winner": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    containing: list[dict[str, Any]] = []
    rows = [dict(row) for row in (marks or ()) if isinstance(row, Mapping)]
    identity_pt = float(_COLLINEAR_PT)
    for row in rows:
        box = _seg4(row.get("bbox") or row.get("bbox_pdf_pts"))
        hit = False
        if box is not None:
            if box[0] <= px <= box[2] and box[1] <= py <= box[3]:
                hit = True
            elif math.hypot(px - box[0], py - box[1]) <= identity_pt:
                hit = True
        if not hit:
            try:
                mx, my = float(row.get("x")), float(row.get("y"))
            except (TypeError, ValueError):
                mx = my = None
            if mx is not None and math.hypot(px - mx, py - my) <= identity_pt:
                hit = True
        if hit:
            containing.append(row)
    codes = tuple(
        dict.fromkeys(
            str(row.get("code") or "").strip().upper()
            for row in containing
            if str(row.get("code") or "").strip()
        )
    )
    if len(codes) == 1:
        competitors = [
            row for row in rows
            if str(row.get("code") or "").strip().upper() == codes[0]
        ]
    else:
        competitors = containing
    return {
        "same_code_count": len(competitors),
        "codes": list(codes),
        "marks": competitors,
        "unique_plan_occurrence": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_unique_floor_mark_bind_for_claimed_xy(
    *,
    proposed_room_label: str | None = None,
    section_labels: Sequence[Mapping[str, Any]] | None = None,
    marks: Sequence[Mapping[str, Any]] | None = None,
    claimed_x: Any = None,
    claimed_y: Any = None,
) -> dict[str, Any]:
    """A claimed plan mark is not a unique section owner.

    Open-plan section labels never unique-bind. Multiple same-code marks never
    unique-bind. Cursor never picks a remaining winner.
    """
    section = cursor_section_label_is_not_exclusive_room(
        proposed_room_label, section_labels,
    )
    competing = cursor_competing_same_code_plan_marks(
        marks, claimed_x=claimed_x, claimed_y=claimed_y,
    )
    in_label = False
    try:
        px, py = float(claimed_x), float(claimed_y)
    except (TypeError, ValueError):
        px = py = None
    if px is not None:
        for row in section_labels or ():
            if not isinstance(row, Mapping):
                continue
            box = _seg4(row.get("bbox") or row.get("label_bbox"))
            if box is None:
                continue
            if box[0] <= px <= box[2] and box[1] <= py <= box[3]:
                in_label = True
                break
    allowed = False if section["matched_open_plan_section"] else None
    if allowed is None and competing["same_code_count"] > 1:
        allowed = False
    return {
        **section,
        "claimed_inside_section_label": in_label,
        "same_code_count": competing["same_code_count"],
        "competing_codes": list(competing["codes"]),
        "unique_plan_occurrence": False,
        "unique_floor_mark_bind_allowed": allowed,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_skip_unique_floor_mark_registrar_for_support_box(
    *,
    proposed_room_label: str | None = None,
    section_label_tokens: Sequence[str] | None = None,
    title_strip_label_tokens: Sequence[str] | None = None,
    section_labels: Sequence[Mapping[str, Any]] | None = None,
    marks: Sequence[Mapping[str, Any]] | None = None,
    box: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Drop-in before wall-bounded ``mark_count == 1`` unique-bind.

    Caller supplies section names from authenticated area records. A matching
    open-plan section never unique-binds, even if one finish mark sits in the
    support box. Competing same-code marks in the box also skip. Cursor never
    authorizes the remaining exclusive-room case.
    """
    names = {
        " ".join(str(token or "").split()).upper()
        for token in (section_label_tokens or ())
        if str(token or "").strip()
    }
    strip_names = {
        " ".join(str(token or "").split()).upper()
        for token in (title_strip_label_tokens or ())
        if str(token or "").strip()
    }
    label = " ".join(str(proposed_room_label or "").split()).upper()
    section = cursor_section_label_is_not_exclusive_room(
        proposed_room_label, section_labels,
    )
    is_section = bool(section.get("matched_open_plan_section")) or (
        bool(label) and label in names
    )
    is_title_strip = bool(label) and label in strip_names
    box4 = _seg4(box)
    in_box: list[Mapping[str, Any]] = []
    for row in marks or ():
        if not isinstance(row, Mapping):
            continue
        try:
            px, py = float(row.get("x")), float(row.get("y"))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(px) and math.isfinite(py)):
            continue
        if box4 is not None and not (box4[0] <= px <= box4[2] and box4[1] <= py <= box4[3]):
            continue
        in_box.append(row)
    counts = cursor_plan_sheet_finish_code_counts(in_box)
    competing = bool(counts.get("competing_codes"))
    skip = True if is_section or is_title_strip or competing else False
    return {
        **section,
        "proposed_room_label": label or None,
        "matched_section_token": is_section,
        "matched_title_strip": is_title_strip,
        "skip_wall_bounded_unique_mark_registrar": skip,
        "unique_floor_mark_bind_allowed": False,
        "marks_in_box": [dict(row) for row in in_box],
        "code_counts": counts.get("counts"),
        "competing_codes": list(counts.get("competing_codes") or ()),
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_open_plan_section_cross_view_bind(
    *,
    proposed_room_label: str | None = None,
    section_label_tokens: Sequence[str] | None = None,
    title_strip_label_tokens: Sequence[str] | None = None,
    candidate_count: int | None = None,
) -> dict[str, Any]:
    """Drop-in before CrossView ``len(candidates) == 1`` unique floor bind.

    Caller supplies section names from authenticated area records. A matching
    open-plan section never unique-owns a finish mark, even when exactly one
    candidate sits in the dimension box or floor polygon. Cursor does not
    invent a section polygon or pick a remaining winner.
    """
    label = " ".join(str(proposed_room_label or "").split()).upper()
    names = {
        " ".join(str(token or "").split()).upper()
        for token in (section_label_tokens or ())
        if str(token or "").strip()
    }
    strip_names = {
        " ".join(str(token or "").split()).upper()
        for token in (title_strip_label_tokens or ())
        if str(token or "").strip()
    }
    is_section = bool(label) and label in names
    is_title_strip = bool(label) and label in strip_names
    try:
        count = 0 if candidate_count is None else int(candidate_count)
    except (TypeError, ValueError):
        count = -1
    skip = True if is_section or is_title_strip or count != 1 else False
    return {
        "proposed_room_label": label or None,
        "matched_open_plan_section": is_section,
        "matched_title_strip": is_title_strip,
        "candidate_count": count,
        "skip_unique_cross_view_bind": skip,
        "unique_floor_mark_bind_allowed": False,
        "use_section_label_as_floor_polygon_target": False,
        "retain_parent_room_identity": True if is_section else None,
        "section_polygon_invented": False,
        "section_boundary_ambiguous": True if is_section else None,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_tgt_in_floor_is_not_exclusive_room(
    *,
    floor_in_tgt: bool | None = None,
    tgt_in_floor: bool | None = None,
    proposed_room_label: str | None = None,
    section_label_tokens: Sequence[str] | None = None,
    title_strip_label_tokens: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Drop-in for registrar overlap that ORs ``tgt_in_floor`` with ``floor_in_tgt``.

    A support AABB inside a parent floor (tgt_in_floor, not floor_in_tgt) is a
    section box, not exclusive-room identity. Exclusive rooms still proceed
    when the parent polygon is covered by the support box (floor_in_tgt).
    Open-plan section or title-strip labels skip unique bind even if both
    overlap flags are true. Cursor never authorizes measurement.
    """
    label = " ".join(str(proposed_room_label or "").split()).upper()
    names = {
        " ".join(str(token or "").split()).upper()
        for token in (section_label_tokens or ())
        if str(token or "").strip()
    }
    strip_names = {
        " ".join(str(token or "").split()).upper()
        for token in (title_strip_label_tokens or ())
        if str(token or "").strip()
    }
    is_section = bool(label) and label in names
    is_title_strip = bool(label) and label in strip_names
    parent_covered = bool(floor_in_tgt)
    box_inside_parent = bool(tgt_in_floor)
    skip = True if is_section or is_title_strip or (box_inside_parent and not parent_covered) else False
    return {
        "proposed_room_label": label or None,
        "matched_open_plan_section": is_section,
        "matched_title_strip": is_title_strip,
        "floor_in_tgt": parent_covered,
        "tgt_in_floor": box_inside_parent,
        "skip_tgt_in_floor_unique_bind": skip,
        "tgt_in_floor_unique_bind_forbidden": True,
        "use_floor_in_tgt_only": True,
        "overlap_gate_allowed": bool(parent_covered and not skip),
        "unique_floor_mark_bind_allowed": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_parent_floor_covered_by_support_box(
    *,
    parent_intersection_area: Any = None,
    parent_area: Any = None,
    box_intersection_area: Any = None,
    box_area: Any = None,
) -> dict[str, Any]:
    """Drop-in for registrar parent-cover. Half-cover is not exclusive-room identity.

    The support AABB must cover the parent floor polygon (>= 0.95) and the
    floor must occupy a real fraction of the box (>= 0.15). A 0.50 parent
    cover lets a section box unique-bind. Cursor never authorizes measurement.
    """
    try:
        parent_hit = float(parent_intersection_area)
        parent = float(parent_area)
        box_hit = float(box_intersection_area)
        box = float(box_area)
    except (TypeError, ValueError):
        parent_hit = parent = box_hit = box = 0.0
    values = (parent_hit, parent, box_hit, box)
    finite = all(math.isfinite(v) and v > 0.0 for v in values)
    parent_cover = (parent_hit / parent) if finite else 0.0
    box_cover = (box_hit / box) if finite else 0.0
    allowed = bool(finite and parent_cover >= 0.95 and box_cover >= 0.15)
    return {
        "parent_cover": parent_cover if finite else None,
        "box_cover": box_cover if finite else None,
        "min_parent_cover": 0.95,
        "min_box_cover": 0.15,
        "overlap_gate_allowed": allowed,
        "skip_half_cover_unique_bind": not allowed,
        "tgt_in_floor_unique_bind_forbidden": True,
        "use_floor_in_tgt_only": True,
        "unique_floor_mark_bind_allowed": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_extra_codes_from_schedule_definitions(
    definitions: Mapping[str, Any] | Sequence[Any] | None = None,
    *,
    incomplete_definition_codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Caller-supplied schedule definition codes only. Incomplete rows drop the code.

    Does not harvest 3-letter legend tokens. Pass AG cluster ``raw_definitions``
    (code -> rows) or a sequence of ``{"code": ...}`` rows. Codes listed in
    ``incomplete_definition_codes`` are excluded. Never a named-plan allowlist.
    """
    blocked = {
        str(code or "").strip().upper()
        for code in (incomplete_definition_codes or ())
        if str(code or "").strip()
    }
    codes: set[str] = set()
    if isinstance(definitions, Mapping):
        for key, rows in definitions.items():
            code = str(key or "").strip().upper()
            if not code or code in blocked:
                continue
            if isinstance(rows, Sequence) and not isinstance(rows, (str, bytes, bytearray)):
                row_blocked = False
                for row in rows:
                    if not isinstance(row, Mapping):
                        continue
                    status = str(row.get("status") or row.get("resolution") or "").strip().upper()
                    if status in {"INCOMPLETE", "BLOCKED", "ABSTAIN", "CONFLICT"}:
                        row_blocked = True
                        break
                if row_blocked:
                    blocked.add(code)
                    continue
            codes.add(code)
    elif isinstance(definitions, Sequence) and not isinstance(definitions, (str, bytes, bytearray)):
        for row in definitions:
            if not isinstance(row, Mapping):
                continue
            code = str(row.get("code") or row.get("material_code") or "").strip().upper()
            if not code:
                continue
            status = str(row.get("status") or row.get("resolution") or "").strip().upper()
            if status in {"INCOMPLETE", "BLOCKED", "ABSTAIN", "CONFLICT"} or code in blocked:
                blocked.add(code)
                continue
            codes.add(code)
    codes -= blocked
    extra = tuple(sorted(codes))
    return {
        "extra_codes": extra,
        "incomplete_definition_codes": tuple(sorted(blocked)),
        "legend_harvest": False,
        "named_plan_allowlist": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_union_caller_extra_codes(*groups: Any) -> dict[str, Any]:
    """Union caller-supplied extra_codes. Never harvests legend tokens.

    Each group may be a sequence of codes or a mapping with ``extra_codes``.
    Incomplete/empty tokens drop. Not a named-plan allowlist.
    """
    extra: list[str] = []
    seen: set[str] = set()
    for group in groups:
        if isinstance(group, Mapping) and not isinstance(group, (str, bytes, bytearray)):
            group = group.get("extra_codes")
        if isinstance(group, (str, bytes, bytearray)) or not isinstance(group, Sequence):
            continue
        for raw in group:
            token = str(raw or "").strip().upper()
            if not token or token in seen:
                continue
            seen.add(token)
            extra.append(token)
    return {
        "extra_codes": tuple(extra),
        "legend_harvest": False,
        "named_plan_allowlist": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_extra_codes_from_source(source: Any = None) -> dict[str, Any]:
    """Read schedule-authenticated extra_codes already attached to source.

    Accepts ``cursor_extra_codes``, extractor live ``extra_codes``, and
    definition mappings via ``cursor_extra_codes_from_schedule_definitions``.
    Does not harvest legend tokens or named plans. Never FIRM.
    """
    if source is None:
        return cursor_union_caller_extra_codes()
    groups: list[Any] = [getattr(source, "cursor_extra_codes", None)]
    live = getattr(source, "cursor_raster_recognition_live", None)
    if isinstance(live, Mapping):
        groups.append(live.get("extra_codes"))
    extractor = getattr(source, "_extractor", None)
    if extractor is None:
        extractor = getattr(getattr(source, "_producer", None), "_extractor", None)
    if extractor is not None and extractor is not source:
        groups.append(getattr(extractor, "cursor_extra_codes", None))
        live2 = getattr(extractor, "cursor_raster_recognition_live", None)
        if isinstance(live2, Mapping):
            groups.append(live2.get("extra_codes"))
    for attr in ("raw_definitions", "material_definitions", "schedule_definitions"):
        defs = getattr(source, attr, None)
        if defs is not None:
            groups.append(cursor_extra_codes_from_schedule_definitions(defs))
    return cursor_union_caller_extra_codes(*groups)


def cursor_extra_codes_from_claim(claim: Any = None) -> dict[str, Any]:
    """Read stamped extra_codes after live copies the claim. Never FIRM.

    Live may drop ``section_source_runtime``. Extra_codes survive when stamped
    onto floor objects in ``canonical_floors``. Does not harvest legend.
    """
    groups: list[Any] = []
    walked: set[int] = set()

    def _walk(obj: Any, depth: int) -> None:
        if obj is None or depth > 4:
            return
        marker = id(obj)
        if marker in walked:
            return
        walked.add(marker)
        groups.append(cursor_extra_codes_from_source(obj))
        for attr in (
            "section_source_runtime",
            "section_geometry_source_runtime",
            "canonical_floors",
            "_source",
            "_producer",
        ):
            child = getattr(obj, attr, None)
            if child is not None and child is not obj:
                _walk(child, depth + 1)
        members = getattr(obj, "floors", None)
        if members is None and isinstance(obj, Sequence) and not isinstance(
            obj, (str, bytes, bytearray, Mapping)
        ):
            members = obj
        for floor in members or ():
            _walk(floor, depth + 1)

    _walk(claim, 0)
    packet = cursor_union_caller_extra_codes(*groups)
    packet["legend_harvest"] = False
    packet["named_plan_allowlist"] = False
    packet["unique_floor_mark_bind_allowed"] = False
    packet["measurement_authorized"] = False
    packet["commercial_publishable"] = False
    return packet


def cursor_extra_codes_for_finish_scope_packet(
    source: Any = None,
    occurrence_marks: Sequence[Any] | None = None,
) -> tuple[str, ...]:
    """Union source-authenticated extra_codes with occurrence mark codes.

    Same-sheet registrar marks may be empty; source extra_codes still apply.
    Never harvests legend. Never FIRM.
    """
    occ: list[str] = []
    for row in occurrence_marks or ():
        if not isinstance(row, Mapping):
            continue
        code = str(row.get("code") or "").strip().upper()
        if code:
            occ.append(code)
    packet = cursor_union_caller_extra_codes(
        occ,
        cursor_extra_codes_from_source(source),
    )
    return tuple(packet.get("extra_codes") or ())


def cursor_stamp_source_extra_codes(
    source: Any = None,
    *,
    extra_codes: Sequence[str] | None = None,
    definitions: Mapping[str, Any] | Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Attach corroborated extra_codes onto source for later packet fallback.

    Unions already-stamped source codes with caller extra_codes and schedule
    definitions. Does not harvest legend. Never FIRM.
    """
    packet = cursor_union_caller_extra_codes(
        cursor_extra_codes_from_source(source),
        extra_codes,
        cursor_extra_codes_from_schedule_definitions(definitions),
    )
    codes = tuple(packet.get("extra_codes") or ())
    stamped = False
    if source is not None:
        try:
            object.__setattr__(source, "cursor_extra_codes", codes)
            stamped = True
        except (AttributeError, TypeError):
            try:
                source.cursor_extra_codes = codes
                stamped = True
            except Exception:
                stamped = False
    return {
        **packet,
        "stamped": stamped,
        "legend_harvest": False,
        "named_plan_allowlist": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_register_cross_sheet_floor_finish_with_section_handoffs(
    **kwargs: Any,
) -> tuple[Any, tuple[dict[str, Any], ...]]:
    """Shadow/GPT drop-in: collect section handoffs without editing P1 shadow.

    Always passes ``section_handoffs_out`` into the registrar. Empty
    correspondence tuples still expose ``.open_plan_section_handoffs``.
    Never unique-bind, never FIRM.
    """
    from pb_source_floor_finish_correspondence_registrar import (
        register_cross_sheet_floor_finish_correspondences,
    )

    handed = kwargs.get("section_handoffs_out")
    if handed is None:
        handed = []
        kwargs["section_handoffs_out"] = handed
    records = register_cross_sheet_floor_finish_correspondences(**kwargs)
    rows = cursor_open_plan_section_handoffs_from_carrier(records)
    if not rows:
        rows = tuple(dict(row) for row in handed if isinstance(row, Mapping))
    return records, rows


def cursor_skip_rcp_unique_bind_for_open_plan_section(
    *,
    proposed_room_label: str | None = None,
    floors: Any = None,
    section_label_tokens: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Skip exclusive RCP unique-bind when the label is an open-plan section.

    Cursor-owned call sites use this instead of editing the RCP registrar.
    A parent exclusive room with no matching section label is left unchanged.
    Never FIRM.
    """
    tokens: list[str] = [
        str(tok or "").strip()
        for tok in (section_label_tokens or ())
        if str(tok or "").strip()
    ]
    for row in (
        *cursor_open_plan_section_recoveries_from_floors(floors),
        *cursor_open_plan_section_handoffs_from_carrier(floors),
    ):
        lab = str(row.get("proposed_room_label") or "").strip()
        if lab:
            tokens.append(lab)
    proposed = _cursor_room_name_identity(proposed_room_label)
    identities = tuple(
        dict.fromkeys(_cursor_room_name_identity(tok) for tok in tokens if tok)
    )
    identities = tuple(ident for ident in identities if ident)
    skip = bool(proposed) and proposed in identities
    return {
        "skip_register_rcp_with_target_box": skip,
        "skip_unique_bind": skip,
        "scope_kind": "open_plan_section" if skip else "exclusive_room_candidate",
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": (
            "open_plan_section_rcp_unique_bind_skipped"
            if skip
            else "exclusive_room_rcp_candidate"
        ),
    }


def cursor_target_box_is_not_room_polygon(
    *,
    wall_bounded_polygon_pdf_pts: Sequence[Any] | None = None,
    target_box_pdf_pts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Drop-in before using correspondence ``target_box_pdf_pts`` as a room ring.

    The translated support AABB is not a physical wall polygon. Callers must
    keep the authenticated wall-bounded room polygon or abstain.
    """
    ring = None
    if wall_bounded_polygon_pdf_pts:
        try:
            pts = tuple(
                (float(x), float(y))
                for x, y in (tuple(pt)[:2] for pt in wall_bounded_polygon_pdf_pts)
            )
        except (TypeError, ValueError, IndexError):
            pts = ()
        if len(pts) >= 3 and all(
            math.isfinite(x) and math.isfinite(y) for x, y in pts
        ):
            ring = [(x, y) for x, y in pts]
    return {
        "room_polygon_pdf_pts": ring,
        "target_box_pdf_pts": (
            list(target_box_pdf_pts) if target_box_pdf_pts is not None else None
        ),
        "target_box_used_as_room_polygon": False,
        "skip_register_rcp_with_target_box": True,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def _cursor_room_name_identity(text: Any) -> frozenset[str]:
    """Token set so reading-order and reverse aliases are one name."""
    return frozenset(
        token
        for token in str(text or "").upper().split()
        if token
    )


def _row_matches_parent_page(
    row: Any,
    *,
    parent_page_id: Any = None,
    parent_page_index: Any = None,
) -> bool:
    """Keep untagged synthetic rows. Drop labels from a different sheet.

    Extractor ``page_index`` is 0-based. Canonical ``page_id`` is 1-based.
    """
    want_id = _canonical_page_tag(parent_page_id)
    want_index = _as_page_index(parent_page_index)
    if want_id is None and want_index is None:
        return True
    if not isinstance(row, Mapping):
        return True
    tagged_index = _as_page_index(row.get("page_index"))
    tagged_id = _canonical_page_tag(row.get("page_id"))
    if tagged_index is None and tagged_id is None:
        return True
    if want_index is not None and tagged_index is not None and tagged_index == want_index:
        return True
    if want_id is not None:
        if tagged_id is not None and tagged_id == want_id:
            return True
        if tagged_index is not None and tagged_index + 1 == want_id:
            return True
    return False


def cursor_open_plan_section_names_inside_parent(
    *,
    proposed_room_label: str | None = None,
    label_rows: Sequence[Mapping[str, Any]] | None = None,
    parent_polygon_pdf_pts: Sequence[Any] | None = None,
    parent_page_id: Any = None,
    parent_page_index: Any = None,
) -> dict[str, Any]:
    """Section names whose label bbox sits inside the parent wall polygon.

    Does not use physical_room_id. Shared parent IDs are circular: unique-bind
    only happens when a section already has its own room id. Two or more
    distinct names inside the same wall-bounded parent are sections. A lone
    name (exclusive room) is not. Reverse-token aliases of one name are one
    identity, not two sections. Cursor never invents a section polygon.
    """
    label = " ".join(str(proposed_room_label or "").split()).upper()
    names: list[str] = []
    identities: list[frozenset[str]] = []
    for row in label_rows or ():
        if not isinstance(row, Mapping):
            continue
        if not _row_matches_parent_page(
            row,
            parent_page_id=parent_page_id,
            parent_page_index=parent_page_index,
        ):
            continue
        text = " ".join(
            str(row.get("text") or row.get("label") or row.get("room_label") or "").split()
        ).upper()
        if not text:
            continue
        if _cursor_phrase_is_drafting_not_room(text.split()):
            continue
        box = _seg4(row.get("bbox") or row.get("label_bbox") or row.get("bbox_pdf_pts"))
        if box is None:
            continue
        cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
        if not _cursor_ring_contains_xy(parent_polygon_pdf_pts, cx, cy):
            continue
        identity = _cursor_room_name_identity(text)
        if not identity:
            continue
        if text not in names:
            names.append(text)
        if identity not in identities:
            identities.append(identity)
    proposed_id = _cursor_room_name_identity(label)
    tokens = tuple(names) if len(identities) >= 2 else ()
    skip = bool(proposed_id and proposed_id in identities and len(identities) >= 2)
    return {
        "proposed_room_label": label or None,
        "names_inside_parent": tuple(names),
        "section_label_tokens": tokens,
        "distinct_name_count": len(identities),
        "physical_room_id_not_used": True,
        "skip_unique_bind": skip,
        "unique_floor_mark_bind_allowed": False,
        "section_polygon_invented": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_named_label_has_competing_sheet_finish(
    *,
    proposed_room_label: str | None = None,
    label_rows: Sequence[Mapping[str, Any]] | None = None,
    marks: Sequence[Mapping[str, Any]] | None = None,
    box: Sequence[float] | None = None,
    parent_page_id: Any = None,
    parent_page_index: Any = None,
    parent_polygon_pdf_pts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """A 2–3 word in-room name cannot unique-own a competing sheet finish.

    Competing means the same parent page has more of that code than the
    exclusive parent polygon (or the figured box when no parent ring is
    supplied). Schedule-page marks and extra copies inside the same exclusive
    room are not competing. One-word exclusive rooms are not in
    ``label_rows`` and are left unchanged. Cursor never picks a winner.
    """
    proposed_id = _cursor_room_name_identity(proposed_room_label)
    matched = False
    for row in label_rows or ():
        if not isinstance(row, Mapping):
            continue
        if not _row_matches_parent_page(
            row,
            parent_page_id=parent_page_id,
            parent_page_index=parent_page_index,
        ):
            continue
        text = " ".join(
            str(row.get("text") or row.get("label") or row.get("room_label") or "").split()
        ).upper()
        if proposed_id and proposed_id == _cursor_room_name_identity(text):
            matched = True
            break
    same_page = tuple(
        row
        for row in (marks or ())
        if isinstance(row, Mapping)
        and _row_matches_parent_page(
            row,
            parent_page_id=parent_page_id,
            parent_page_index=parent_page_index,
        )
    )
    box4 = _seg4(box)
    in_box: list[Mapping[str, Any]] = []
    owned: list[Mapping[str, Any]] = []
    has_parent = bool(parent_polygon_pdf_pts)
    for row in same_page:
        try:
            px, py = float(row.get("x")), float(row.get("y"))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(px) and math.isfinite(py)):
            continue
        if box4 is not None and box4[0] <= px <= box4[2] and box4[1] <= py <= box4[3]:
            in_box.append(row)
        if has_parent:
            if _cursor_ring_contains_xy(parent_polygon_pdf_pts, px, py):
                owned.append(row)
        elif box4 is not None and box4[0] <= px <= box4[2] and box4[1] <= py <= box4[3]:
            owned.append(row)
    sheet = cursor_plan_sheet_finish_code_counts(same_page)
    box_counts = cursor_plan_sheet_finish_code_counts(in_box)
    owned_counts = cursor_plan_sheet_finish_code_counts(owned)
    sheet_counts = sheet.get("counts") or {}
    owned_map = owned_counts.get("counts") or {}
    competing = [
        code
        for code, n in (box_counts.get("counts") or {}).items()
        if sheet_counts.get(code, 0) > owned_map.get(code, 0)
    ]
    skip = bool(matched and competing)
    return {
        "proposed_room_label": " ".join(str(proposed_room_label or "").split()).upper() or None,
        "matched_named_label": matched,
        "competing_sheet_codes_in_box": competing,
        "skip_unique_bind": skip,
        "unique_floor_mark_bind_allowed": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_mm_tokens_are_not_scale_or_section_box(
    tokens: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Native mm figures are review tokens only. Not a scale, not a box.

    Does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in tokens or ():
        if not isinstance(row, Mapping):
            continue
        payload = dict(row)
        payload["paired_section_box"] = False
        payload["scale_authority"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 2048:
            break
    return {
        "plan_sheet_mm_dimension_tokens": rows,
        "paired_section_box": False,
        "scale_authority": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "mm_tokens_are_not_scale_or_section_box",
    }


def cursor_false_internal_wall_faces_are_not_walls(
    faces: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Unpaired faces between section labels are not partition walls.

    Does not skip exclusive-room unique-bind. Does not delete faces. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in faces or ():
        if not isinstance(row, Mapping):
            continue
        payload = dict(row)
        payload["false_internal_wall_assumption"] = True
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "false_internal_wall_assumption_faces": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "false_internal_wall_assumption_is_not_a_wall",
    }


def cursor_section_transition_gaps_are_not_walls(
    gaps: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Raster gaps between named open-plan sections are not partition walls.

    Never filled. Does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for gap in gaps or ():
        payload: dict[str, Any] = dict(gap) if isinstance(gap, Mapping) else {}
        if isinstance(gap, Mapping):
            seg = _seg4(gap.get("bbox") or gap.get("bbox_pdf_pts") or gap)
        else:
            seg = _seg4(gap)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["filled"] = False
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "section_transition_gaps_pdf_pts": rows,
        "filled": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "section_transition_gap_is_not_a_wall",
    }


def cursor_label_parent_box_is_not_room_or_wall(
    parent_room_box: Sequence[float] | None = None,
    *,
    pages: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """AABB of named section labels is not a wall and not a room ring.

    Coverage hint only. Does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in pages or ():
        if not isinstance(row, Mapping):
            seg = _seg4(row)
            if seg is None:
                continue
            payload = {"parent_room_box": list(seg)}
        else:
            payload = dict(row)
            box = payload.get("parent_room_box")
            if box is None:
                box = payload.get("bbox")
            seg = _seg4(box)
            if seg is not None:
                payload["parent_room_box"] = list(seg)
        payload["parent_box_is_wall"] = False
        payload["parent_box_used_as_room_polygon"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 64:
            break
    if not rows:
        seg = _seg4(parent_room_box)
        if seg is not None:
            rows.append(
                {
                    "parent_room_box": list(seg),
                    "parent_box_is_wall": False,
                    "parent_box_used_as_room_polygon": False,
                    "section_polygon_invented": False,
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                }
            )
    return {
        "label_parent_box_pages": rows,
        "parent_box_is_wall": False,
        "parent_box_used_as_room_polygon": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "label_parent_box_is_not_room_or_wall",
    }


def cursor_same_block_label_code_pairs_are_not_unique_bind(
    pairs: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """A native block sharing a room label and finish code is not unique-bind.

    CAD-stacked label+code is review-only. Does not skip exclusive-room
    unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in pairs or ():
        if not isinstance(row, Mapping):
            continue
        payload = dict(row)
        payload["unique_pair"] = False
        payload["unique_section_finish"] = False
        payload["unique_floor_mark_bind_allowed"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "same_native_block_label_code_pairs": rows,
        "unique_pair": False,
        "unique_section_finish": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "same_block_label_code_is_not_unique_bind",
    }


def cursor_annotation_thin_runs_are_not_walls(
    runs: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU06 thin ink overlapping words is annotation, not a partition wall.

    Does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for run in runs or ():
        payload: dict[str, Any] = dict(run) if isinstance(run, Mapping) else {}
        if isinstance(run, Mapping):
            seg = _seg4(run.get("bbox") or run.get("bbox_pdf_pts") or run)
        else:
            seg = _seg4(run)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "annotation_thin_run")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "annotation_thin_runs_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "annotation_thin_run_is_not_a_wall",
    }


def cursor_overlapping_raster_tiles_are_not_merged_walls(
    pairs: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU07 overlapping raster tile faces are retained, never silently merged.

    Not a partition wall. Does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for pair in pairs or ():
        payload: dict[str, Any] = {}
        left = right = None
        if isinstance(pair, Mapping):
            payload = dict(pair)
            left = _seg4(pair.get("bbox_a") or pair.get("bbox") or pair)
            right = _seg4(pair.get("bbox_b"))
        elif isinstance(pair, Sequence) and not isinstance(pair, (str, bytes, bytearray)):
            if len(pair) >= 2 and not isinstance(pair[0], (int, float)):
                left = _seg4(pair[0])
                right = _seg4(pair[1])
            else:
                left = _seg4(pair)
                right = None
        if left is None:
            continue
        payload["bbox_a"] = list(left)
        if right is not None:
            payload["bbox_b"] = list(right)
        payload["merged"] = False
        payload["silent_merge"] = False
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "overlapping_raster_tile_faces_pdf_pts": rows,
        "merged": False,
        "silent_merge": False,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "overlapping_raster_tiles_are_not_merged_walls",
    }


def cursor_native_vector_overlay_wins_over_raster(
    overlays: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU08 native vector overlay wins; raster background is not a wall.

    Never filled. Not door-kind authority. Does not skip exclusive-room
    unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in overlays or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "native_vector_overlay")
        payload["raster_background_filled"] = False
        payload["filled"] = False
        payload["wall_authority"] = False
        payload["kind_authorized"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "native_vector_overlay_pdf_pts": rows,
        "raster_background_filled": False,
        "filled": False,
        "wall_authority": False,
        "kind_authorized": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "native_vector_overlay_wins_over_raster",
    }


def cursor_raster_vector_registration_is_not_scale_or_bind(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU09/CU10 raster-to-vector registration is not a page scale.

    Axis-aligned registration stays review-only. Not unique-bind skip, not
    wall authority, not a second scale resolver. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in receipts or ():
        if not isinstance(row, Mapping):
            continue
        payload = dict(row)
        payload["scale_authority"] = False
        payload["page_scale_calibration"] = False
        payload["skip_unique_bind"] = False
        payload["unique_floor_mark_bind_allowed"] = False
        payload["wall_authority"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 32:
            break
    return {
        "raster_vector_registration_receipts": rows,
        "scale_authority": False,
        "page_scale_calibration": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "wall_authority": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_vector_registration_is_not_scale_or_bind",
    }


def cursor_internal_raster_segments_are_not_walls(
    segments: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU11 internal raster segments stay candidates, not partition walls.

    Retained for MAX. Does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in segments or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "internal_raster_wall_segment")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "internal_raster_wall_segments_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "internal_raster_segments_are_not_walls",
    }


def cursor_raster_t_junctions_are_not_walls(
    junctions: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU12 T-junctions from intersecting faces are not partition walls.

    Retained for MAX. Does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in junctions or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_t_junction")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "raster_t_junctions_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_t_junctions_are_not_walls",
    }


def cursor_raster_corner_junctions_are_not_walls(
    junctions: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU13 corner junctions from intersecting faces are not partition walls.

    Retained for MAX. Does not skip exclusive-room unique-bind. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in junctions or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_corner_junction")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "raster_corner_junctions_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_corner_junctions_are_not_walls",
    }


def cursor_raster_thickness_steps_are_not_wall_authority(
    steps: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU14 paired-face spacing steps are not wall thickness authority.

    Competing spacings stay retained. Not unique-bind skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in steps or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        spacing = payload.get("spacing_pt") if isinstance(row, Mapping) else row
        try:
            value = round(float(spacing), 1)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value) or value <= 0.0:
            continue
        payload["spacing_pt"] = value
        payload["kind"] = str(payload.get("kind") or "paired_face_thickness_step")
        payload["wall_authority"] = False
        payload["height_authority"] = False
        payload["implies_partition_wall"] = False
        payload["pick_winner"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 64:
            break
    return {
        "raster_thickness_steps_pt": rows,
        "wall_authority": False,
        "height_authority": False,
        "implies_partition_wall": False,
        "pick_winner": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_thickness_steps_are_not_wall_authority",
    }


def cursor_double_line_drafting_is_not_wall_authority(
    faces: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU15 paired double-line bands and unpaired drafting stay candidates.

    Competing styles are retained separately. Not unique-bind skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in faces or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        kind = str(payload.get("kind") or "").strip() or "double_line_or_drafting"
        payload["kind"] = kind
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["pick_winner"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 512:
            break
    return {
        "double_line_vs_drafting_faces_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "pick_winner": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "double_line_drafting_is_not_wall_authority",
    }


def cursor_isolated_raster_piers_are_not_walls(
    piers: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU16 isolated band-end piers are not partition walls.

    Retained as candidates. Do not invent connecting geometry. Not unique-bind
    skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in piers or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "isolated_raster_pier")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "isolated_raster_piers_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "isolated_raster_piers_are_not_walls",
    }


def cursor_angled_raster_boundaries_are_not_walls(
    faces: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU17 irregular/angled raster faces stay as drawn, not orthogonalised.

    Competing angled boundaries are retained. Not unique-bind skip. Never FIRM.
    Do not invent axis-aligned partitions from them.
    """
    rows: list[dict[str, Any]] = []
    for row in faces or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "angled_raster_boundary")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["orthogonalised"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "angled_raster_boundaries_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "orthogonalised": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "angled_raster_boundaries_are_not_walls",
    }


def cursor_competing_raster_perimeters_are_not_a_selection(
    clusters: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU18 competing raster perimeters stay retained. Cursor never picks a ring.

    MAX owns selection. Not unique-bind skip. Never FIRM. Do not invent a
    single perimeter from competing clusters.
    """
    rows: list[dict[str, Any]] = []
    for row in clusters or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        try:
            payload["cluster_index"] = int(payload.get("cluster_index") or 0)
        except (TypeError, ValueError):
            payload["cluster_index"] = 0
        payload["kind"] = str(payload.get("kind") or "competing_raster_perimeter")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["pick_winner"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "competing_raster_perimeter_clusters": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "pick_winner": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "competing_raster_perimeters_are_not_a_selection",
    }


def cursor_raster_coverage_discontinuities_are_not_walls(
    gaps: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU19 coverage discontinuities stay open. Do not invent filling walls.

    Unresolved short faces and coverage gaps are retained. Not unique-bind
    skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in gaps or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "coverage_discontinuity")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_coverage_discontinuities_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_coverage_discontinuities_are_not_walls",
    }


def cursor_unresolved_raster_segment_receipts_are_not_walls(
    receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU20 unresolved raster segments stay receipts, not walls.

    Competing unresolved segments are retained. Do not pick nearest, first, or
    smallest. Not unique-bind skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in receipts or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "unresolved_raster_segment")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["pick_winner"] = False
        payload["section_polygon_invented"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "unresolved_raster_wall_segment_receipts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "pick_winner": False,
        "section_polygon_invented": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "unresolved_raster_segment_receipts_are_not_walls",
    }


def cursor_raster_doorway_interruptions_are_topology_only(
    interruptions: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU21 genuine doorway interruptions stay topology-only.

    Gaps are not filled as walls and are not unique-bind skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in interruptions or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_doorway_interruption")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["kind_authorized"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_doorway_interruptions_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "kind_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_doorway_interruptions_are_topology_only",
    }


def cursor_raster_window_frames_are_not_walls(
    frames: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU22 window-frame linework in wall bands is not a wall or opening.

    Frames stay review-only. Not unique-bind skip. Never FIRM. Not a
    full-height wall.
    """
    rows: list[dict[str, Any]] = []
    for row in frames or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_window_frame")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["kind_authorized"] = False
        payload["height_authority"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_window_frame_linework_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "kind_authorized": False,
        "height_authority": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_window_frames_are_not_walls",
    }


def cursor_raster_door_leaves_are_not_walls(
    leaves: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU23 door-leaf / swing-arc ink is not a wall or door-kind.

    Thin runs that meet a genuine gap endpoint stay review-only. Not
    unique-bind skip. Never FIRM. Not a filled doorway wall.
    """
    rows: list[dict[str, Any]] = []
    for row in leaves or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_door_leaf_or_swing")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["kind_authorized"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_door_leaf_or_swing_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "kind_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_door_leaves_are_not_walls",
    }


def cursor_raster_slider_tracks_are_not_walls(
    tracks: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU24 sliding tracks / cavity pockets are not walls or door-kind.

    Parallel thin runs beside a genuine gap stay review-only. Not
    unique-bind skip. Never FIRM. Not a filled doorway or partition.
    """
    rows: list[dict[str, Any]] = []
    for row in tracks or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_slider_track")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["kind_authorized"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_slider_tracks_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "kind_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_slider_tracks_are_not_walls",
    }


def cursor_raster_damaged_ink_is_not_an_opening(
    damaged: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU25 damaged raster ink is not an opening or a filled wall.

    Incomplete collinear gaps stay receipts. Not unique-bind skip. Never
    FIRM. Not door-kind and not a fabricated partition.
    """
    rows: list[dict[str, Any]] = []
    for row in damaged or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_damaged_ink")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["kind_authorized"] = False
        payload["opening_authorized"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_damaged_ink_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "kind_authorized": False,
        "opening_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_damaged_ink_is_not_an_opening",
    }


def cursor_shared_pier_adjacent_openings_are_not_merged(
    openings: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU26 adjacent openings around a shared pier stay separate.

    Gaps sharing a pier are not merged, not a connecting wall, not
    unique-bind skip, and never FIRM. Temporary closures stay topology-only.
    """
    rows: list[dict[str, Any]] = []
    for row in openings or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(
            payload.get("kind") or "raster_shared_pier_adjacent_opening"
        )
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["kind_authorized"] = False
        payload["merged"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_shared_pier_adjacent_openings_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "kind_authorized": False,
        "merged": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "shared_pier_adjacent_openings_are_not_merged",
    }


def cursor_raster_doorway_closures_are_topology_only(
    closures: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU27 doorway closures are topology-only, not full-height walls.

    Authenticated raster doorway evidence may close a ring for topology.
    The closure is not a physical wall, not unique-bind skip, never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in closures or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(
            payload.get("kind") or "raster_topology_only_doorway_closure"
        )
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["full_height_wall"] = False
        payload["height_authority"] = False
        payload["kind_authorized"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_topology_only_doorway_closures_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "full_height_wall": False,
        "height_authority": False,
        "kind_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_doorway_closures_are_topology_only",
    }


def cursor_raster_room_perimeter_gaps_are_not_walls(
    room_gaps: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU28 unresolved room-perimeter gaps stay open.

    Gaps are not filled as walls and do not pick a ring. Not unique-bind
    skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    for row in room_gaps or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        if isinstance(row, Mapping):
            seg = _seg4(row.get("bbox") or row.get("bbox_pdf_pts") or row)
        else:
            seg = _seg4(row)
        if seg is None:
            continue
        payload["bbox"] = list(seg)
        payload["kind"] = str(payload.get("kind") or "raster_room_perimeter_gap")
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["splits_parent_room"] = False
        payload["pick_winner"] = False
        payload["kind_authorized"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 256:
            break
    return {
        "raster_room_perimeter_gaps_pdf_pts": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "pick_winner": False,
        "kind_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_room_perimeter_gaps_are_not_walls",
    }


def cursor_raster_styles_are_retained_not_merged(
    styles: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """CU29 poche faces and line-run styles stay retained, not merged.

    Cursor never picks a style winner. Not unique-bind skip. Never FIRM.
    """
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in styles or ():
        payload: dict[str, Any] = dict(row) if isinstance(row, Mapping) else {}
        kind = str(
            payload.get("kind") or (row if not isinstance(row, Mapping) else "")
            or ""
        ).strip()
        if not kind or kind in seen:
            continue
        seen.add(kind)
        payload["kind"] = kind
        payload["wall_authority"] = False
        payload["implies_partition_wall"] = False
        payload["silent_merge"] = False
        payload["pick_winner"] = False
        payload["kind_authorized"] = False
        payload["measurement_authorized"] = False
        payload["commercial_publishable"] = False
        rows.append(payload)
        if len(rows) >= 16:
            break
    return {
        "raster_styles_retained": rows,
        "wall_authority": False,
        "implies_partition_wall": False,
        "silent_merge": False,
        "pick_winner": False,
        "kind_authorized": False,
        "skip_unique_bind": False,
        "unique_floor_mark_bind_allowed": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "raster_styles_are_retained_not_merged",
    }


def cursor_copy_review_dimension_tokens_onto_section_row(
    row: Mapping[str, Any] | None = None,
    *,
    plan_sheet_mm_dimension_tokens: Sequence[Any] | None = None,
    same_native_block_dimension_tokens: Sequence[Any] | None = None,
    false_internal_wall_assumption_faces: Sequence[Any] | None = None,
    section_transition_gaps_pdf_pts: Sequence[Any] | None = None,
    label_parent_box_pages: Sequence[Any] | None = None,
    same_native_block_label_code_pairs: Sequence[Any] | None = None,
    annotation_thin_runs_pdf_pts: Sequence[Any] | None = None,
    overlapping_raster_tile_faces_pdf_pts: Sequence[Any] | None = None,
    native_vector_overlay_pdf_pts: Sequence[Any] | None = None,
    raster_vector_registration_receipts: Sequence[Any] | None = None,
    internal_raster_wall_segments_pdf_pts: Sequence[Any] | None = None,
    raster_t_junctions_pdf_pts: Sequence[Any] | None = None,
    raster_corner_junctions_pdf_pts: Sequence[Any] | None = None,
    raster_thickness_steps_pt: Sequence[Any] | None = None,
    double_line_vs_drafting_faces_pdf_pts: Sequence[Any] | None = None,
    isolated_raster_piers_pdf_pts: Sequence[Any] | None = None,
    angled_raster_boundaries_pdf_pts: Sequence[Any] | None = None,
    competing_raster_perimeter_clusters: Sequence[Any] | None = None,
    raster_coverage_discontinuities_pdf_pts: Sequence[Any] | None = None,
    unresolved_raster_wall_segment_receipts: Sequence[Any] | None = None,
    raster_doorway_interruptions_pdf_pts: Sequence[Any] | None = None,
    raster_window_frame_linework_pdf_pts: Sequence[Any] | None = None,
    raster_door_leaf_or_swing_pdf_pts: Sequence[Any] | None = None,
    raster_slider_tracks_pdf_pts: Sequence[Any] | None = None,
    raster_damaged_ink_pdf_pts: Sequence[Any] | None = None,
    raster_shared_pier_adjacent_openings_pdf_pts: Sequence[Any] | None = None,
    raster_topology_only_doorway_closures_pdf_pts: Sequence[Any] | None = None,
    raster_room_perimeter_gaps_pdf_pts: Sequence[Any] | None = None,
    raster_styles_retained: Sequence[Any] | None = None,
    section_registration_handoffs: Sequence[Any] | None = None,
    max_inside_face_candidates: Sequence[Any] | None = None,
    raster_wall_band_faces_pdf_pts: Sequence[Any] | None = None,
    wall_vs_annotation_receipts: Sequence[Any] | None = None,
    raster_short_returns_pdf_pts: Sequence[Any] | None = None,
    raster_interrupted_faces_pdf_pts: Sequence[Any] | None = None,
    raster_genuine_wall_gaps_pdf_pts: Sequence[Any] | None = None,
    raster_budget_receipts: Sequence[Any] | None = None,
    protected_quantity_retention_receipts: Sequence[Any] | None = None,
    raster_max_handoff_receipts: Sequence[Any] | None = None,
    raster_colour_receipts: Sequence[Any] | None = None,
    raster_snap_receipts: Sequence[Any] | None = None,
    raster_non_wall_loop_receipts: Sequence[Any] | None = None,
    raster_one_hop_receipts: Sequence[Any] | None = None,
    raster_ranking_receipts: Sequence[Any] | None = None,
    raster_opening_host_receipts: Sequence[Any] | None = None,
    raster_assumed_receipts: Sequence[Any] | None = None,
    raster_title_block_scale_receipts: Sequence[Any] | None = None,
    raster_competing_scale_receipts: Sequence[Any] | None = None,
    raster_hosted_opening_receipts: Sequence[Any] | None = None,
    raster_canonical_translation_receipts: Sequence[Any] | None = None,
    raster_gold_receipts: Sequence[Any] | None = None,
    raster_tie_break_receipts: Sequence[Any] | None = None,
    raster_wall_candidate_status_receipts: Sequence[Any] | None = None,
    raster_filename_receipts: Sequence[Any] | None = None,
    raster_detection_receipts: Sequence[Any] | None = None,
    raster_ai_output_receipts: Sequence[Any] | None = None,
    raster_abstain_receipts: Sequence[Any] | None = None,
    raster_room_face_receipts: Sequence[Any] | None = None,
    raster_shadow_topology_receipts: Sequence[Any] | None = None,
    raster_second_vocabulary_receipts: Sequence[Any] | None = None,
    raster_retained_candidate_receipts: Sequence[Any] | None = None,
    raster_second_schema_receipts: Sequence[Any] | None = None,
    raster_evidence_contract_receipts: Sequence[Any] | None = None,
    raster_second_graph_receipts: Sequence[Any] | None = None,
    raster_source_identity_receipts: Sequence[Any] | None = None,
    raster_wall_over_opening_receipts: Sequence[Any] | None = None,
    raster_primitive_provenance_receipts: Sequence[Any] | None = None,
    raster_endpoint_id_receipts: Sequence[Any] | None = None,
    raster_negative_retention_receipts: Sequence[Any] | None = None,
    raster_proximity_bind_receipts: Sequence[Any] | None = None,
    raster_typical_default_receipts: Sequence[Any] | None = None,
    raster_gap_arc_tag_receipts: Sequence[Any] | None = None,
    raster_threshold_tune_receipts: Sequence[Any] | None = None,
    raster_commercial_row_receipts: Sequence[Any] | None = None,
    raster_live_prediction_receipts: Sequence[Any] | None = None,
    raster_furniture_loop_receipts: Sequence[Any] | None = None,
    raster_extract_pdf_receipts: Sequence[Any] | None = None,
    raster_table_role_receipts: Sequence[Any] | None = None,
    raster_grid_role_receipts: Sequence[Any] | None = None,
    raster_glazing_role_receipts: Sequence[Any] | None = None,
    raster_gap_width_receipts: Sequence[Any] | None = None,
    raster_dimension_role_receipts: Sequence[Any] | None = None,
    raster_hatch_tick_receipts: Sequence[Any] | None = None,
    raster_count_area_default_receipts: Sequence[Any] | None = None,
    raster_one_number_callout_receipts: Sequence[Any] | None = None,
    raster_user_approved_height_receipts: Sequence[Any] | None = None,
    raster_signed_output_receipts: Sequence[Any] | None = None,
    raster_truth_separation_receipts: Sequence[Any] | None = None,
    raster_unnamed_default_height_receipts: Sequence[Any] | None = None,
    raster_scorer_tolerance_receipts: Sequence[Any] | None = None,
    raster_development_score_receipts: Sequence[Any] | None = None,
    raster_benchmark_mapping_receipts: Sequence[Any] | None = None,
    raster_shared_segment_receipts: Sequence[Any] | None = None,
    raster_length_discard_receipts: Sequence[Any] | None = None,
    raster_owned_height_receipts: Sequence[Any] | None = None,
    raster_one_sided_host_receipts: Sequence[Any] | None = None,
    raster_orientation_conflict_receipts: Sequence[Any] | None = None,
    raster_missing_jamb_receipts: Sequence[Any] | None = None,
    raster_invalid_centerline_receipts: Sequence[Any] | None = None,
    raster_identity_mismatch_receipts: Sequence[Any] | None = None,
    raster_measurement_input_abstain_receipts: Sequence[Any] | None = None,
    raster_physical_existence_atom_receipts: Sequence[Any] | None = None,
    raster_tiny_loop_receipts: Sequence[Any] | None = None,
    raster_unsafe_viewport_receipts: Sequence[Any] | None = None,
    raster_junction_review_receipts: Sequence[Any] | None = None,
    raster_dashed_layer_receipts: Sequence[Any] | None = None,
    raster_scale_binding_receipts: Sequence[Any] | None = None,
    raster_dangling_end_receipts: Sequence[Any] | None = None,
    raster_stale_conflict_receipts: Sequence[Any] | None = None,
    raster_typical_door_width_receipts: Sequence[Any] | None = None,
    raster_generic_figured_dimension_receipts: Sequence[Any] | None = None,
    raster_l_corner_endpoint_receipts: Sequence[Any] | None = None,
    raster_two_wall_host_receipts: Sequence[Any] | None = None,
    raster_graphic_scale_bar_receipts: Sequence[Any] | None = None,
    raster_cid_decoded_label_receipts: Sequence[Any] | None = None,
    raster_derived_viewport_receipts: Sequence[Any] | None = None,
    raster_non_representative_wall_receipts: Sequence[Any] | None = None,
    raster_entity_status_disagreement_receipts: Sequence[Any] | None = None,
    raster_shadow_graph_receipts: Sequence[Any] | None = None,
    raster_rejected_crossing_receipts: Sequence[Any] | None = None,
    raster_unresolved_junction_receipts: Sequence[Any] | None = None,
    raster_default_ceiling_height_receipts: Sequence[Any] | None = None,
    raster_jobhub_blocked_row_receipts: Sequence[Any] | None = None,
    raster_text_frame_receipts: Sequence[Any] | None = None,
    raster_cross_project_authority_receipts: Sequence[Any] | None = None,
    raster_stale_signed_receipts: Sequence[Any] | None = None,
    raster_silent_identity_conflict_receipts: Sequence[Any] | None = None,
    raster_partial_opening_universe_receipts: Sequence[Any] | None = None,
    raster_commit_receipt_bypass_receipts: Sequence[Any] | None = None,
    raster_duplicated_nested_json_receipts: Sequence[Any] | None = None,
    raster_hosted_opening_wall_binding_receipts: Sequence[Any] | None = None,
    raster_ranking_corroborated_receipts: Sequence[Any] | None = None,
    raster_default_two_point_eight_receipts: Sequence[Any] | None = None,
    raster_w10_takeoff_eligible_receipts: Sequence[Any] | None = None,
    raster_unproven_opening_kind_receipts: Sequence[Any] | None = None,
    raster_unpublished_source_room_face_receipts: Sequence[Any] | None = None,
    raster_missing_host_receipts: Sequence[Any] | None = None,
    raster_unproven_frame_receipts: Sequence[Any] | None = None,
    raster_elevation_frame_area_receipts: Sequence[Any] | None = None,
    raster_diagnostic_substage_receipts: Sequence[Any] | None = None,
    raster_unpublished_room_outline_receipts: Sequence[Any] | None = None,
    raster_assumed_external_door_height_receipts: Sequence[Any] | None = None,
    raster_candidate_topology_receipts: Sequence[Any] | None = None,
    raster_unpublished_finish_definition_receipts: Sequence[Any] | None = None,
    raster_incomplete_schedule_receipts: Sequence[Any] | None = None,
    raster_undocumented_raked_pitch_receipts: Sequence[Any] | None = None,
    raster_ceiling_without_independent_frame_receipts: Sequence[Any] | None = None,
    raster_fill_without_void_receipts: Sequence[Any] | None = None,
    raster_schedule_type_without_opening_receipts: Sequence[Any] | None = None,
    raster_competing_cross_sheet_registration_receipts: Sequence[Any] | None = None,
    raster_unordered_width_height_receipts: Sequence[Any] | None = None,
    raster_plain_floor_area_receipts: Sequence[Any] | None = None,
    raster_w5_floor_area_receipts: Sequence[Any] | None = None,
    raster_figured_area_receipts: Sequence[Any] | None = None,
    raster_w10_deduction_authority_receipts: Sequence[Any] | None = None,
    raster_w9_topology_receipts: Sequence[Any] | None = None,
    raster_w4_length_receipts: Sequence[Any] | None = None,
    raster_w4_thickness_receipts: Sequence[Any] | None = None,
    raster_finish_under_wall_receipts: Sequence[Any] | None = None,
    raster_w10_height_receipts: Sequence[Any] | None = None,
    raster_w10_openings_receipts: Sequence[Any] | None = None,
    raster_multiple_snapshot_receipts: Sequence[Any] | None = None,
    raster_w7_host_receipts: Sequence[Any] | None = None,
    raster_duplicate_wall_id_receipts: Sequence[Any] | None = None,
    raster_overlapping_source_segment_receipts: Sequence[Any] | None = None,
    raster_bare_viewport_level_receipts: Sequence[Any] | None = None,
    raster_physical_identities_receipts: Sequence[Any] | None = None,
    raster_legacy_default_receipts: Sequence[Any] | None = None,
    raster_scale_binding_universe_receipts: Sequence[Any] | None = None,
    raster_default_collector_receipts: Sequence[Any] | None = None,
    raster_historical_body_receipts: Sequence[Any] | None = None,
    raster_published_count_receipts: Sequence[Any] | None = None,
    raster_append_only_area_receipts: Sequence[Any] | None = None,
    raster_non_floor_plan_page_receipts: Sequence[Any] | None = None,
    raster_published_net_wall_receipts: Sequence[Any] | None = None,
    raster_shadow_hosted_span_receipts: Sequence[Any] | None = None,
    raster_unsupported_opening_area_receipts: Sequence[Any] | None = None,
    raster_hosted_evidence_found_receipts: Sequence[Any] | None = None,
    raster_hosted_evidence_abstained_receipts: Sequence[Any] | None = None,
    raster_opening_provenance_shadow_receipts: Sequence[Any] | None = None,
    raster_opening_deduction_readiness_receipts: Sequence[Any] | None = None,
    raster_unwired_wall_net_area_receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Copy packet mm / same-block tokens onto a section row. Review only.

    Never a scale, never a section box, never skips exclusive-room unique-bind
    from these tokens, never FIRM. Does not overwrite skip_unique_bind.
    False-internal-wall faces, section-transition gaps, and label AABBs stay
    typed negatives, not partition walls or room rings.
    """
    payload = dict(row) if isinstance(row, Mapping) else {}
    mm_src = (
        plan_sheet_mm_dimension_tokens
        if plan_sheet_mm_dimension_tokens is not None
        else payload.get("plan_sheet_mm_dimension_tokens")
    )
    same_src = (
        same_native_block_dimension_tokens
        if same_native_block_dimension_tokens is not None
        else payload.get("same_native_block_dimension_tokens")
    )
    wall_src = (
        false_internal_wall_assumption_faces
        if false_internal_wall_assumption_faces is not None
        else payload.get("false_internal_wall_assumption_faces")
    )
    gap_src = (
        section_transition_gaps_pdf_pts
        if section_transition_gaps_pdf_pts is not None
        else payload.get("section_transition_gaps_pdf_pts")
    )
    parent_src = (
        label_parent_box_pages
        if label_parent_box_pages is not None
        else payload.get("label_parent_box_pages")
    )
    pair_src = (
        same_native_block_label_code_pairs
        if same_native_block_label_code_pairs is not None
        else payload.get("same_native_block_label_code_pairs")
    )
    annotation_src = (
        annotation_thin_runs_pdf_pts
        if annotation_thin_runs_pdf_pts is not None
        else payload.get("annotation_thin_runs_pdf_pts")
    )
    overlap_src = (
        overlapping_raster_tile_faces_pdf_pts
        if overlapping_raster_tile_faces_pdf_pts is not None
        else payload.get("overlapping_raster_tile_faces_pdf_pts")
    )
    overlay_src = (
        native_vector_overlay_pdf_pts
        if native_vector_overlay_pdf_pts is not None
        else payload.get("native_vector_overlay_pdf_pts")
    )
    registration_src = (
        raster_vector_registration_receipts
        if raster_vector_registration_receipts is not None
        else payload.get("raster_vector_registration_receipts")
    )
    internal_src = (
        internal_raster_wall_segments_pdf_pts
        if internal_raster_wall_segments_pdf_pts is not None
        else payload.get("internal_raster_wall_segments_pdf_pts")
    )
    t_src = (
        raster_t_junctions_pdf_pts
        if raster_t_junctions_pdf_pts is not None
        else payload.get("raster_t_junctions_pdf_pts")
    )
    corner_src = (
        raster_corner_junctions_pdf_pts
        if raster_corner_junctions_pdf_pts is not None
        else payload.get("raster_corner_junctions_pdf_pts")
    )
    thickness_src = (
        raster_thickness_steps_pt
        if raster_thickness_steps_pt is not None
        else payload.get("raster_thickness_steps_pt")
    )
    drafting_src = (
        double_line_vs_drafting_faces_pdf_pts
        if double_line_vs_drafting_faces_pdf_pts is not None
        else payload.get("double_line_vs_drafting_faces_pdf_pts")
    )
    pier_src = (
        isolated_raster_piers_pdf_pts
        if isolated_raster_piers_pdf_pts is not None
        else payload.get("isolated_raster_piers_pdf_pts")
    )
    angled_src = (
        angled_raster_boundaries_pdf_pts
        if angled_raster_boundaries_pdf_pts is not None
        else payload.get("angled_raster_boundaries_pdf_pts")
    )
    perimeter_src = (
        competing_raster_perimeter_clusters
        if competing_raster_perimeter_clusters is not None
        else payload.get("competing_raster_perimeter_clusters")
    )
    discontinuity_src = (
        raster_coverage_discontinuities_pdf_pts
        if raster_coverage_discontinuities_pdf_pts is not None
        else payload.get("raster_coverage_discontinuities_pdf_pts")
    )
    unresolved_src = (
        unresolved_raster_wall_segment_receipts
        if unresolved_raster_wall_segment_receipts is not None
        else payload.get("unresolved_raster_wall_segment_receipts")
    )
    doorway_src = (
        raster_doorway_interruptions_pdf_pts
        if raster_doorway_interruptions_pdf_pts is not None
        else payload.get("raster_doorway_interruptions_pdf_pts")
    )
    window_src = (
        raster_window_frame_linework_pdf_pts
        if raster_window_frame_linework_pdf_pts is not None
        else payload.get("raster_window_frame_linework_pdf_pts")
    )
    swing_src = (
        raster_door_leaf_or_swing_pdf_pts
        if raster_door_leaf_or_swing_pdf_pts is not None
        else payload.get("raster_door_leaf_or_swing_pdf_pts")
    )
    slider_src = (
        raster_slider_tracks_pdf_pts
        if raster_slider_tracks_pdf_pts is not None
        else payload.get("raster_slider_tracks_pdf_pts")
    )
    damaged_src = (
        raster_damaged_ink_pdf_pts
        if raster_damaged_ink_pdf_pts is not None
        else payload.get("raster_damaged_ink_pdf_pts")
    )
    shared_src = (
        raster_shared_pier_adjacent_openings_pdf_pts
        if raster_shared_pier_adjacent_openings_pdf_pts is not None
        else payload.get("raster_shared_pier_adjacent_openings_pdf_pts")
    )
    closure_src = (
        raster_topology_only_doorway_closures_pdf_pts
        if raster_topology_only_doorway_closures_pdf_pts is not None
        else payload.get("raster_topology_only_doorway_closures_pdf_pts")
    )
    room_gap_src = (
        raster_room_perimeter_gaps_pdf_pts
        if raster_room_perimeter_gaps_pdf_pts is not None
        else payload.get("raster_room_perimeter_gaps_pdf_pts")
    )
    style_src = (
        raster_styles_retained
        if raster_styles_retained is not None
        else payload.get("raster_styles_retained")
    )
    section_reg_src = (
        section_registration_handoffs
        if section_registration_handoffs is not None
        else payload.get("section_registration_handoffs")
    )
    max_face_src = (
        max_inside_face_candidates
        if max_inside_face_candidates is not None
        else payload.get("max_inside_face_candidates")
    )
    wall_band_src = (
        raster_wall_band_faces_pdf_pts
        if raster_wall_band_faces_pdf_pts is not None
        else payload.get("raster_wall_band_faces_pdf_pts")
    )
    wall_vs_src = (
        wall_vs_annotation_receipts
        if wall_vs_annotation_receipts is not None
        else payload.get("wall_vs_annotation_receipts")
    )
    short_return_src = (
        raster_short_returns_pdf_pts
        if raster_short_returns_pdf_pts is not None
        else payload.get("raster_short_returns_pdf_pts")
    )
    interrupted_src = (
        raster_interrupted_faces_pdf_pts
        if raster_interrupted_faces_pdf_pts is not None
        else payload.get("raster_interrupted_faces_pdf_pts")
    )
    genuine_gap_src = (
        raster_genuine_wall_gaps_pdf_pts
        if raster_genuine_wall_gaps_pdf_pts is not None
        else payload.get("raster_genuine_wall_gaps_pdf_pts")
    )
    budget_src = (
        raster_budget_receipts
        if raster_budget_receipts is not None
        else payload.get("raster_budget_receipts")
    )
    retention_src = (
        protected_quantity_retention_receipts
        if protected_quantity_retention_receipts is not None
        else payload.get("protected_quantity_retention_receipts")
    )
    max_handoff_src = (
        raster_max_handoff_receipts
        if raster_max_handoff_receipts is not None
        else payload.get("raster_max_handoff_receipts")
    )
    colour_src = (
        raster_colour_receipts
        if raster_colour_receipts is not None
        else payload.get("raster_colour_receipts")
    )
    snap_src = (
        raster_snap_receipts
        if raster_snap_receipts is not None
        else payload.get("raster_snap_receipts")
    )
    loop_src = (
        raster_non_wall_loop_receipts
        if raster_non_wall_loop_receipts is not None
        else payload.get("raster_non_wall_loop_receipts")
    )
    one_hop_src = (
        raster_one_hop_receipts
        if raster_one_hop_receipts is not None
        else payload.get("raster_one_hop_receipts")
    )
    ranking_src = (
        raster_ranking_receipts
        if raster_ranking_receipts is not None
        else payload.get("raster_ranking_receipts")
    )
    host_src = (
        raster_opening_host_receipts
        if raster_opening_host_receipts is not None
        else payload.get("raster_opening_host_receipts")
    )
    assumed_src = (
        raster_assumed_receipts
        if raster_assumed_receipts is not None
        else payload.get("raster_assumed_receipts")
    )
    title_scale_src = (
        raster_title_block_scale_receipts
        if raster_title_block_scale_receipts is not None
        else payload.get("raster_title_block_scale_receipts")
    )
    competing_scale_src = (
        raster_competing_scale_receipts
        if raster_competing_scale_receipts is not None
        else payload.get("raster_competing_scale_receipts")
    )
    hosted_src = (
        raster_hosted_opening_receipts
        if raster_hosted_opening_receipts is not None
        else payload.get("raster_hosted_opening_receipts")
    )
    translation_src = (
        raster_canonical_translation_receipts
        if raster_canonical_translation_receipts is not None
        else payload.get("raster_canonical_translation_receipts")
    )
    gold_src = (
        raster_gold_receipts
        if raster_gold_receipts is not None
        else payload.get("raster_gold_receipts")
    )
    tie_src = (
        raster_tie_break_receipts
        if raster_tie_break_receipts is not None
        else payload.get("raster_tie_break_receipts")
    )
    status_src = (
        raster_wall_candidate_status_receipts
        if raster_wall_candidate_status_receipts is not None
        else payload.get("raster_wall_candidate_status_receipts")
    )
    filename_src = (
        raster_filename_receipts
        if raster_filename_receipts is not None
        else payload.get("raster_filename_receipts")
    )
    detection_src = (
        raster_detection_receipts
        if raster_detection_receipts is not None
        else payload.get("raster_detection_receipts")
    )
    ai_src = (
        raster_ai_output_receipts
        if raster_ai_output_receipts is not None
        else payload.get("raster_ai_output_receipts")
    )
    abstain_src = (
        raster_abstain_receipts
        if raster_abstain_receipts is not None
        else payload.get("raster_abstain_receipts")
    )
    face_src = (
        raster_room_face_receipts
        if raster_room_face_receipts is not None
        else payload.get("raster_room_face_receipts")
    )
    shadow_src = (
        raster_shadow_topology_receipts
        if raster_shadow_topology_receipts is not None
        else payload.get("raster_shadow_topology_receipts")
    )
    vocab_src = (
        raster_second_vocabulary_receipts
        if raster_second_vocabulary_receipts is not None
        else payload.get("raster_second_vocabulary_receipts")
    )
    retain_src = (
        raster_retained_candidate_receipts
        if raster_retained_candidate_receipts is not None
        else payload.get("raster_retained_candidate_receipts")
    )
    schema_src = (
        raster_second_schema_receipts
        if raster_second_schema_receipts is not None
        else payload.get("raster_second_schema_receipts")
    )
    contract_src = (
        raster_evidence_contract_receipts
        if raster_evidence_contract_receipts is not None
        else payload.get("raster_evidence_contract_receipts")
    )
    graph_src = (
        raster_second_graph_receipts
        if raster_second_graph_receipts is not None
        else payload.get("raster_second_graph_receipts")
    )
    identity_src = (
        raster_source_identity_receipts
        if raster_source_identity_receipts is not None
        else payload.get("raster_source_identity_receipts")
    )
    over_src = (
        raster_wall_over_opening_receipts
        if raster_wall_over_opening_receipts is not None
        else payload.get("raster_wall_over_opening_receipts")
    )
    provenance_src = (
        raster_primitive_provenance_receipts
        if raster_primitive_provenance_receipts is not None
        else payload.get("raster_primitive_provenance_receipts")
    )
    endpoint_src = (
        raster_endpoint_id_receipts
        if raster_endpoint_id_receipts is not None
        else payload.get("raster_endpoint_id_receipts")
    )
    negative_src = (
        raster_negative_retention_receipts
        if raster_negative_retention_receipts is not None
        else payload.get("raster_negative_retention_receipts")
    )
    proximity_src = (
        raster_proximity_bind_receipts
        if raster_proximity_bind_receipts is not None
        else payload.get("raster_proximity_bind_receipts")
    )
    typical_src = (
        raster_typical_default_receipts
        if raster_typical_default_receipts is not None
        else payload.get("raster_typical_default_receipts")
    )
    gap_arc_src = (
        raster_gap_arc_tag_receipts
        if raster_gap_arc_tag_receipts is not None
        else payload.get("raster_gap_arc_tag_receipts")
    )
    tune_src = (
        raster_threshold_tune_receipts
        if raster_threshold_tune_receipts is not None
        else payload.get("raster_threshold_tune_receipts")
    )
    commercial_src = (
        raster_commercial_row_receipts
        if raster_commercial_row_receipts is not None
        else payload.get("raster_commercial_row_receipts")
    )
    live_pred_src = (
        raster_live_prediction_receipts
        if raster_live_prediction_receipts is not None
        else payload.get("raster_live_prediction_receipts")
    )
    furniture_src = (
        raster_furniture_loop_receipts
        if raster_furniture_loop_receipts is not None
        else payload.get("raster_furniture_loop_receipts")
    )
    extract_pdf_src = (
        raster_extract_pdf_receipts
        if raster_extract_pdf_receipts is not None
        else payload.get("raster_extract_pdf_receipts")
    )
    table_role_src = (
        raster_table_role_receipts
        if raster_table_role_receipts is not None
        else payload.get("raster_table_role_receipts")
    )
    grid_role_src = (
        raster_grid_role_receipts
        if raster_grid_role_receipts is not None
        else payload.get("raster_grid_role_receipts")
    )
    glazing_role_src = (
        raster_glazing_role_receipts
        if raster_glazing_role_receipts is not None
        else payload.get("raster_glazing_role_receipts")
    )
    gap_width_src = (
        raster_gap_width_receipts
        if raster_gap_width_receipts is not None
        else payload.get("raster_gap_width_receipts")
    )
    dim_role_src = (
        raster_dimension_role_receipts
        if raster_dimension_role_receipts is not None
        else payload.get("raster_dimension_role_receipts")
    )
    hatch_auth_src = (
        raster_hatch_tick_receipts
        if raster_hatch_tick_receipts is not None
        else payload.get("raster_hatch_tick_receipts")
    )
    count_area_src = (
        raster_count_area_default_receipts
        if raster_count_area_default_receipts is not None
        else payload.get("raster_count_area_default_receipts")
    )
    callout_src = (
        raster_one_number_callout_receipts
        if raster_one_number_callout_receipts is not None
        else payload.get("raster_one_number_callout_receipts")
    )
    approved_ht_src = (
        raster_user_approved_height_receipts
        if raster_user_approved_height_receipts is not None
        else payload.get("raster_user_approved_height_receipts")
    )
    signed_out_src = (
        raster_signed_output_receipts
        if raster_signed_output_receipts is not None
        else payload.get("raster_signed_output_receipts")
    )
    truth_sep_src = (
        raster_truth_separation_receipts
        if raster_truth_separation_receipts is not None
        else payload.get("raster_truth_separation_receipts")
    )
    unnamed_ht_src = (
        raster_unnamed_default_height_receipts
        if raster_unnamed_default_height_receipts is not None
        else payload.get("raster_unnamed_default_height_receipts")
    )
    scorer_tol_src = (
        raster_scorer_tolerance_receipts
        if raster_scorer_tolerance_receipts is not None
        else payload.get("raster_scorer_tolerance_receipts")
    )
    dev_score_src = (
        raster_development_score_receipts
        if raster_development_score_receipts is not None
        else payload.get("raster_development_score_receipts")
    )
    bench_map_src = (
        raster_benchmark_mapping_receipts
        if raster_benchmark_mapping_receipts is not None
        else payload.get("raster_benchmark_mapping_receipts")
    )
    share_seg_src = (
        raster_shared_segment_receipts
        if raster_shared_segment_receipts is not None
        else payload.get("raster_shared_segment_receipts")
    )
    len_disc_src = (
        raster_length_discard_receipts
        if raster_length_discard_receipts is not None
        else payload.get("raster_length_discard_receipts")
    )
    owned_ht_src = (
        raster_owned_height_receipts
        if raster_owned_height_receipts is not None
        else payload.get("raster_owned_height_receipts")
    )
    one_side_src = (
        raster_one_sided_host_receipts
        if raster_one_sided_host_receipts is not None
        else payload.get("raster_one_sided_host_receipts")
    )
    orient_src = (
        raster_orientation_conflict_receipts
        if raster_orientation_conflict_receipts is not None
        else payload.get("raster_orientation_conflict_receipts")
    )
    miss_jamb_src = (
        raster_missing_jamb_receipts
        if raster_missing_jamb_receipts is not None
        else payload.get("raster_missing_jamb_receipts")
    )
    inv_cent_src = (
        raster_invalid_centerline_receipts
        if raster_invalid_centerline_receipts is not None
        else payload.get("raster_invalid_centerline_receipts")
    )
    id_mis_src = (
        raster_identity_mismatch_receipts
        if raster_identity_mismatch_receipts is not None
        else payload.get("raster_identity_mismatch_receipts")
    )
    meas_abs_src = (
        raster_measurement_input_abstain_receipts
        if raster_measurement_input_abstain_receipts is not None
        else payload.get("raster_measurement_input_abstain_receipts")
    )
    phys_ex_src = (
        raster_physical_existence_atom_receipts
        if raster_physical_existence_atom_receipts is not None
        else payload.get("raster_physical_existence_atom_receipts")
    )
    tiny_lp_src = (
        raster_tiny_loop_receipts
        if raster_tiny_loop_receipts is not None
        else payload.get("raster_tiny_loop_receipts")
    )
    uns_vp_src = (
        raster_unsafe_viewport_receipts
        if raster_unsafe_viewport_receipts is not None
        else payload.get("raster_unsafe_viewport_receipts")
    )
    junc_rv_src = (
        raster_junction_review_receipts
        if raster_junction_review_receipts is not None
        else payload.get("raster_junction_review_receipts")
    )
    dash_ly_src = (
        raster_dashed_layer_receipts
        if raster_dashed_layer_receipts is not None
        else payload.get("raster_dashed_layer_receipts")
    )
    sc_bind_src = (
        raster_scale_binding_receipts
        if raster_scale_binding_receipts is not None
        else payload.get("raster_scale_binding_receipts")
    )
    unp_dang_src = (
        raster_dangling_end_receipts
        if raster_dangling_end_receipts is not None
        else payload.get("raster_dangling_end_receipts")
    )
    st_conf_src = (
        raster_stale_conflict_receipts
        if raster_stale_conflict_receipts is not None
        else payload.get("raster_stale_conflict_receipts")
    )
    typ_dw_src = (
        raster_typical_door_width_receipts
        if raster_typical_door_width_receipts is not None
        else payload.get("raster_typical_door_width_receipts")
    )
    gen_fig_src = (
        raster_generic_figured_dimension_receipts
        if raster_generic_figured_dimension_receipts is not None
        else payload.get("raster_generic_figured_dimension_receipts")
    )
    l_corn_src = (
        raster_l_corner_endpoint_receipts
        if raster_l_corner_endpoint_receipts is not None
        else payload.get("raster_l_corner_endpoint_receipts")
    )
    two_wh_src = (
        raster_two_wall_host_receipts
        if raster_two_wall_host_receipts is not None
        else payload.get("raster_two_wall_host_receipts")
    )
    g_bar_src = (
        raster_graphic_scale_bar_receipts
        if raster_graphic_scale_bar_receipts is not None
        else payload.get("raster_graphic_scale_bar_receipts")
    )
    cid_lb_src = (
        raster_cid_decoded_label_receipts
        if raster_cid_decoded_label_receipts is not None
        else payload.get("raster_cid_decoded_label_receipts")
    )
    der_vp_src = (
        raster_derived_viewport_receipts
        if raster_derived_viewport_receipts is not None
        else payload.get("raster_derived_viewport_receipts")
    )
    non_rw_src = (
        raster_non_representative_wall_receipts
        if raster_non_representative_wall_receipts is not None
        else payload.get("raster_non_representative_wall_receipts")
    )
    ent_st_src = (
        raster_entity_status_disagreement_receipts
        if raster_entity_status_disagreement_receipts is not None
        else payload.get("raster_entity_status_disagreement_receipts")
    )
    sh_gr_src = (
        raster_shadow_graph_receipts
        if raster_shadow_graph_receipts is not None
        else payload.get("raster_shadow_graph_receipts")
    )
    rej_cr_src = (
        raster_rejected_crossing_receipts
        if raster_rejected_crossing_receipts is not None
        else payload.get("raster_rejected_crossing_receipts")
    )
    un_jnc_src = (
        raster_unresolved_junction_receipts
        if raster_unresolved_junction_receipts is not None
        else payload.get("raster_unresolved_junction_receipts")
    )
    def_ht_src = (
        raster_default_ceiling_height_receipts
        if raster_default_ceiling_height_receipts is not None
        else payload.get("raster_default_ceiling_height_receipts")
    )
    jh_blk_src = (
        raster_jobhub_blocked_row_receipts
        if raster_jobhub_blocked_row_receipts is not None
        else payload.get("raster_jobhub_blocked_row_receipts")
    )
    txt_fr_src = (
        raster_text_frame_receipts
        if raster_text_frame_receipts is not None
        else payload.get("raster_text_frame_receipts")
    )
    xp_auth_src = (
        raster_cross_project_authority_receipts
        if raster_cross_project_authority_receipts is not None
        else payload.get("raster_cross_project_authority_receipts")
    )
    st_sgn_src = (
        raster_stale_signed_receipts
        if raster_stale_signed_receipts is not None
        else payload.get("raster_stale_signed_receipts")
    )
    sil_id_src = (
        raster_silent_identity_conflict_receipts
        if raster_silent_identity_conflict_receipts is not None
        else payload.get("raster_silent_identity_conflict_receipts")
    )
    op_uni_src = (
        raster_partial_opening_universe_receipts
        if raster_partial_opening_universe_receipts is not None
        else payload.get("raster_partial_opening_universe_receipts")
    )
    cm_rcp_src = (
        raster_commit_receipt_bypass_receipts
        if raster_commit_receipt_bypass_receipts is not None
        else payload.get("raster_commit_receipt_bypass_receipts")
    )
    nest_js_src = (
        raster_duplicated_nested_json_receipts
        if raster_duplicated_nested_json_receipts is not None
        else payload.get("raster_duplicated_nested_json_receipts")
    )
    howb_src = (
        raster_hosted_opening_wall_binding_receipts
        if raster_hosted_opening_wall_binding_receipts is not None
        else payload.get("raster_hosted_opening_wall_binding_receipts")
    )
    rk_cor_src = (
        raster_ranking_corroborated_receipts
        if raster_ranking_corroborated_receipts is not None
        else payload.get("raster_ranking_corroborated_receipts")
    )
    def_28_src = (
        raster_default_two_point_eight_receipts
        if raster_default_two_point_eight_receipts is not None
        else payload.get("raster_default_two_point_eight_receipts")
    )
    w10_tk_src = (
        raster_w10_takeoff_eligible_receipts
        if raster_w10_takeoff_eligible_receipts is not None
        else payload.get("raster_w10_takeoff_eligible_receipts")
    )
    op_knd_src = (
        raster_unproven_opening_kind_receipts
        if raster_unproven_opening_kind_receipts is not None
        else payload.get("raster_unproven_opening_kind_receipts")
    )
    sr_fac_src = (
        raster_unpublished_source_room_face_receipts
        if raster_unpublished_source_room_face_receipts is not None
        else payload.get("raster_unpublished_source_room_face_receipts")
    )
    ms_hst_src = (
        raster_missing_host_receipts
        if raster_missing_host_receipts is not None
        else payload.get("raster_missing_host_receipts")
    )
    un_frm_src = (
        raster_unproven_frame_receipts
        if raster_unproven_frame_receipts is not None
        else payload.get("raster_unproven_frame_receipts")
    )
    el_frm_src = (
        raster_elevation_frame_area_receipts
        if raster_elevation_frame_area_receipts is not None
        else payload.get("raster_elevation_frame_area_receipts")
    )
    dg_sub_src = (
        raster_diagnostic_substage_receipts
        if raster_diagnostic_substage_receipts is not None
        else payload.get("raster_diagnostic_substage_receipts")
    )
    rm_out_src = (
        raster_unpublished_room_outline_receipts
        if raster_unpublished_room_outline_receipts is not None
        else payload.get("raster_unpublished_room_outline_receipts")
    )
    as_edh_src = (
        raster_assumed_external_door_height_receipts
        if raster_assumed_external_door_height_receipts is not None
        else payload.get("raster_assumed_external_door_height_receipts")
    )
    cd_top_src = (
        raster_candidate_topology_receipts
        if raster_candidate_topology_receipts is not None
        else payload.get("raster_candidate_topology_receipts")
    )
    fn_def_src = (
        raster_unpublished_finish_definition_receipts
        if raster_unpublished_finish_definition_receipts is not None
        else payload.get("raster_unpublished_finish_definition_receipts")
    )
    in_sch_src = (
        raster_incomplete_schedule_receipts
        if raster_incomplete_schedule_receipts is not None
        else payload.get("raster_incomplete_schedule_receipts")
    )
    ud_rpk_src = (
        raster_undocumented_raked_pitch_receipts
        if raster_undocumented_raked_pitch_receipts is not None
        else payload.get("raster_undocumented_raked_pitch_receipts")
    )
    cl_ifr_src = (
        raster_ceiling_without_independent_frame_receipts
        if raster_ceiling_without_independent_frame_receipts is not None
        else payload.get("raster_ceiling_without_independent_frame_receipts")
    )
    fl_vod_src = (
        raster_fill_without_void_receipts
        if raster_fill_without_void_receipts is not None
        else payload.get("raster_fill_without_void_receipts")
    )
    sch_ty_src = (
        raster_schedule_type_without_opening_receipts
        if raster_schedule_type_without_opening_receipts is not None
        else payload.get("raster_schedule_type_without_opening_receipts")
    )
    cs_reg_src = (
        raster_competing_cross_sheet_registration_receipts
        if raster_competing_cross_sheet_registration_receipts is not None
        else payload.get("raster_competing_cross_sheet_registration_receipts")
    )
    wh_ord_src = (
        raster_unordered_width_height_receipts
        if raster_unordered_width_height_receipts is not None
        else payload.get("raster_unordered_width_height_receipts")
    )
    pl_flr_src = (
        raster_plain_floor_area_receipts
        if raster_plain_floor_area_receipts is not None
        else payload.get("raster_plain_floor_area_receipts")
    )
    w5_far_src = (
        raster_w5_floor_area_receipts
        if raster_w5_floor_area_receipts is not None
        else payload.get("raster_w5_floor_area_receipts")
    )
    fg_are_src = (
        raster_figured_area_receipts
        if raster_figured_area_receipts is not None
        else payload.get("raster_figured_area_receipts")
    )
    w10_dd_src = (
        raster_w10_deduction_authority_receipts
        if raster_w10_deduction_authority_receipts is not None
        else payload.get("raster_w10_deduction_authority_receipts")
    )
    w9_mut_src = (
        raster_w9_topology_receipts
        if raster_w9_topology_receipts is not None
        else payload.get("raster_w9_topology_receipts")
    )
    w4_len_src = (
        raster_w4_length_receipts
        if raster_w4_length_receipts is not None
        else payload.get("raster_w4_length_receipts")
    )
    w4_thk_src = (
        raster_w4_thickness_receipts
        if raster_w4_thickness_receipts is not None
        else payload.get("raster_w4_thickness_receipts")
    )
    fn_wal_src = (
        raster_finish_under_wall_receipts
        if raster_finish_under_wall_receipts is not None
        else payload.get("raster_finish_under_wall_receipts")
    )
    w10_ht_src = (
        raster_w10_height_receipts
        if raster_w10_height_receipts is not None
        else payload.get("raster_w10_height_receipts")
    )
    w10_opn_src = (
        raster_w10_openings_receipts
        if raster_w10_openings_receipts is not None
        else payload.get("raster_w10_openings_receipts")
    )
    ms_snp_src = (
        raster_multiple_snapshot_receipts
        if raster_multiple_snapshot_receipts is not None
        else payload.get("raster_multiple_snapshot_receipts")
    )
    w7_hst_src = (
        raster_w7_host_receipts
        if raster_w7_host_receipts is not None
        else payload.get("raster_w7_host_receipts")
    )
    dp_wid_src = (
        raster_duplicate_wall_id_receipts
        if raster_duplicate_wall_id_receipts is not None
        else payload.get("raster_duplicate_wall_id_receipts")
    )
    ov_seg_src = (
        raster_overlapping_source_segment_receipts
        if raster_overlapping_source_segment_receipts is not None
        else payload.get("raster_overlapping_source_segment_receipts")
    )
    vp_lvl_src = (
        raster_bare_viewport_level_receipts
        if raster_bare_viewport_level_receipts is not None
        else payload.get("raster_bare_viewport_level_receipts")
    )
    ph_ids_src = (
        raster_physical_identities_receipts
        if raster_physical_identities_receipts is not None
        else payload.get("raster_physical_identities_receipts")
    )
    lg_def_src = (
        raster_legacy_default_receipts
        if raster_legacy_default_receipts is not None
        else payload.get("raster_legacy_default_receipts")
    )
    sc_uni_src = (
        raster_scale_binding_universe_receipts
        if raster_scale_binding_universe_receipts is not None
        else payload.get("raster_scale_binding_universe_receipts")
    )
    df_col_src = (
        raster_default_collector_receipts
        if raster_default_collector_receipts is not None
        else payload.get("raster_default_collector_receipts")
    )
    hs_bdy_src = (
        raster_historical_body_receipts
        if raster_historical_body_receipts is not None
        else payload.get("raster_historical_body_receipts")
    )
    pb_cnt_src = (
        raster_published_count_receipts
        if raster_published_count_receipts is not None
        else payload.get("raster_published_count_receipts")
    )
    ap_are_src = (
        raster_append_only_area_receipts
        if raster_append_only_area_receipts is not None
        else payload.get("raster_append_only_area_receipts")
    )
    nf_pg_src = (
        raster_non_floor_plan_page_receipts
        if raster_non_floor_plan_page_receipts is not None
        else payload.get("raster_non_floor_plan_page_receipts")
    )
    nw_tot_src = (
        raster_published_net_wall_receipts
        if raster_published_net_wall_receipts is not None
        else payload.get("raster_published_net_wall_receipts")
    )
    sh_spn_src = (
        raster_shadow_hosted_span_receipts
        if raster_shadow_hosted_span_receipts is not None
        else payload.get("raster_shadow_hosted_span_receipts")
    )
    un_opn_src = (
        raster_unsupported_opening_area_receipts
        if raster_unsupported_opening_area_receipts is not None
        else payload.get("raster_unsupported_opening_area_receipts")
    )
    he_fnd_src = (
        raster_hosted_evidence_found_receipts
        if raster_hosted_evidence_found_receipts is not None
        else payload.get("raster_hosted_evidence_found_receipts")
    )
    he_abs_src = (
        raster_hosted_evidence_abstained_receipts
        if raster_hosted_evidence_abstained_receipts is not None
        else payload.get("raster_hosted_evidence_abstained_receipts")
    )
    op_shd_src = (
        raster_opening_provenance_shadow_receipts
        if raster_opening_provenance_shadow_receipts is not None
        else payload.get("raster_opening_provenance_shadow_receipts")
    )
    od_rdy_src = (
        raster_opening_deduction_readiness_receipts
        if raster_opening_deduction_readiness_receipts is not None
        else payload.get("raster_opening_deduction_readiness_receipts")
    )
    nw_unw_src = (
        raster_unwired_wall_net_area_receipts
        if raster_unwired_wall_net_area_receipts is not None
        else payload.get("raster_unwired_wall_net_area_receipts")
    )
    mm = cursor_mm_tokens_are_not_scale_or_section_box(mm_src)
    same = cursor_mm_tokens_are_not_scale_or_section_box(same_src)
    walls = cursor_false_internal_wall_faces_are_not_walls(wall_src)
    gaps = cursor_section_transition_gaps_are_not_walls(gap_src)
    parent = cursor_label_parent_box_is_not_room_or_wall(pages=parent_src)
    pairs = cursor_same_block_label_code_pairs_are_not_unique_bind(pair_src)
    annotations = cursor_annotation_thin_runs_are_not_walls(annotation_src)
    overlaps = cursor_overlapping_raster_tiles_are_not_merged_walls(overlap_src)
    overlay = cursor_native_vector_overlay_wins_over_raster(overlay_src)
    registration = cursor_raster_vector_registration_is_not_scale_or_bind(
        registration_src,
    )
    internals = cursor_internal_raster_segments_are_not_walls(internal_src)
    t_junctions = cursor_raster_t_junctions_are_not_walls(t_src)
    corner_junctions = cursor_raster_corner_junctions_are_not_walls(corner_src)
    thickness_steps = cursor_raster_thickness_steps_are_not_wall_authority(
        thickness_src,
    )
    drafting_faces = cursor_double_line_drafting_is_not_wall_authority(
        drafting_src,
    )
    isolated_piers = cursor_isolated_raster_piers_are_not_walls(pier_src)
    angled_faces = cursor_angled_raster_boundaries_are_not_walls(angled_src)
    competing_perimeters = cursor_competing_raster_perimeters_are_not_a_selection(
        perimeter_src,
    )
    discontinuities = cursor_raster_coverage_discontinuities_are_not_walls(
        discontinuity_src,
    )
    unresolved_receipts = cursor_unresolved_raster_segment_receipts_are_not_walls(
        unresolved_src,
    )
    doorway_interruptions = cursor_raster_doorway_interruptions_are_topology_only(
        doorway_src,
    )
    window_frames = cursor_raster_window_frames_are_not_walls(window_src)
    swing_leaves = cursor_raster_door_leaves_are_not_walls(swing_src)
    slider_tracks = cursor_raster_slider_tracks_are_not_walls(slider_src)
    damaged_ink = cursor_raster_damaged_ink_is_not_an_opening(damaged_src)
    shared_openings = cursor_shared_pier_adjacent_openings_are_not_merged(
        shared_src,
    )
    doorway_closures = cursor_raster_doorway_closures_are_topology_only(
        closure_src,
    )
    room_perimeter_gaps = cursor_raster_room_perimeter_gaps_are_not_walls(
        room_gap_src,
    )
    retained_styles = cursor_raster_styles_are_retained_not_merged(style_src)
    section_registration = cursor_section_registration_is_not_scale_or_bind(
        section_reg_src,
    )
    max_inside_face = cursor_max_inside_face_is_not_section_or_bind(max_face_src)
    wall_band_faces = cursor_wall_band_faces_are_not_wall_authority(wall_band_src)
    wall_vs_annotation = cursor_wall_vs_annotation_is_not_thickness_authority(
        wall_vs_src,
    )
    short_returns = cursor_short_returns_are_not_walls(short_return_src)
    interrupted_faces = cursor_interrupted_faces_are_not_connectors(
        interrupted_src,
    )
    genuine_gaps = cursor_genuine_wall_gaps_are_not_bind_or_openings(
        genuine_gap_src,
    )
    raster_budget = cursor_raster_budget_is_not_unique_bind(budget_src)
    protected_retention = cursor_protected_quantities_are_retained(retention_src)
    max_handoff = cursor_raster_handoff_is_not_a_merge(max_handoff_src)
    raster_colour = cursor_raster_colour_is_not_finish_authority(colour_src)
    raster_snap = cursor_source_snap_is_not_a_join(snap_src)
    non_wall_loops = cursor_non_wall_enclosed_loops_are_not_walls(loop_src)
    one_hop = cursor_one_hop_connectivity_is_not_wall_authority(one_hop_src)
    ranking = cursor_evidence_ranking_is_not_wall_authority(ranking_src)
    hosts = cursor_opening_host_candidates_are_ambiguous(host_src)
    assumed = cursor_assumed_or_empty_detector_is_not_firm(assumed_src)
    title_scale = cursor_title_block_scale_is_not_page_scale(title_scale_src)
    competing_scale = cursor_competing_scale_resolver_is_not_authority(
        competing_scale_src,
    )
    hosted = cursor_hosted_opening_geometry_is_diagnostic(hosted_src)
    translation = cursor_canonical_translation_is_not_takeoff(translation_src)
    gold = cursor_gold_or_expected_is_not_authority(gold_src)
    tie = cursor_tie_break_is_not_authority(tie_src)
    status = cursor_wall_candidate_status_is_not_existence(status_src)
    filename = cursor_filename_or_project_name_is_not_prediction(filename_src)
    detection = cursor_detection_is_not_measurement_authority(detection_src)
    ai = cursor_ai_output_is_not_firm(ai_src)
    abstain = cursor_unknown_or_ambiguous_must_abstain(abstain_src)
    faces = cursor_room_face_candidates_are_not_walls(face_src)
    shadow = cursor_new_topology_stays_in_shadow(shadow_src)
    vocab = cursor_second_vocabulary_is_not_authority(vocab_src)
    retain = cursor_retain_all_plausible_candidates(retain_src)
    schema = cursor_second_quantity_schema_is_not_authority(schema_src)
    contract = cursor_existing_evidence_contracts_are_required(contract_src)
    graph = cursor_second_canonical_graph_is_not_authority(graph_src)
    identity = cursor_source_identity_ownership_is_required(identity_src)
    over = cursor_authenticated_opening_is_not_full_height_void(over_src)
    provenance = cursor_primitive_provenance_must_be_retained(provenance_src)
    endpoint = cursor_endpoint_only_id_is_not_wall_identity(endpoint_src)
    negative = cursor_typed_negatives_do_not_delete_candidates(negative_src)
    proximity = cursor_proximity_or_envelope_bind_is_not_host(proximity_src)
    typical = cursor_typical_or_default_is_not_scale_or_height(typical_src)
    gap_arc = cursor_gap_arc_or_tag_does_not_fabricate_opening(gap_arc_src)
    tune = cursor_threshold_tuning_is_not_authority(tune_src)
    commercial = cursor_commercial_rows_stay_unpublished(commercial_src)
    live_pred = cursor_live_predictions_stay_unchanged(live_pred_src)
    furniture = cursor_furniture_loops_are_not_walls(furniture_src)
    extract_pdf = cursor_extract_from_pdf_is_not_raster_authority(extract_pdf_src)
    table_role = cursor_table_roles_are_not_walls(table_role_src)
    grid_role = cursor_grid_roles_are_not_walls(grid_role_src)
    glazing_role = cursor_glazing_roles_are_not_walls(glazing_role_src)
    gap_width = cursor_geometric_gap_width_is_not_authority(gap_width_src)
    dim_role = cursor_dimension_roles_are_not_walls(dim_role_src)
    hatch_auth = cursor_hatch_ticks_are_not_authority(hatch_auth_src)
    count_area = cursor_count_or_area_default_is_not_authority(count_area_src)
    callout = cursor_one_number_callout_is_not_two_axis(callout_src)
    approved_ht = cursor_user_approved_assumed_height_is_not_firm(approved_ht_src)
    signed_out = cursor_signed_output_bytes_stay_identical(signed_out_src)
    truth_sep = cursor_production_and_benchmark_stay_separated(truth_sep_src)
    unnamed_ht = cursor_unnamed_default_height_is_not_firm(unnamed_ht_src)
    scorer_tol = cursor_scorer_tolerance_is_not_authority(scorer_tol_src)
    dev_score = cursor_development_score_is_not_authority(dev_score_src)
    bench_map = cursor_benchmark_mapping_is_not_prediction(bench_map_src)
    share_seg = cursor_shared_source_segments_are_not_two_walls(share_seg_src)
    len_disc = cursor_length_is_not_a_discard_reason(len_disc_src)
    owned_ht = cursor_owned_height_evidence_is_required(owned_ht_src)
    one_side = cursor_one_sided_adjacency_is_not_host(one_side_src)
    orient = cursor_orientation_conflict_is_not_hosted_span(orient_src)
    miss_jamb = cursor_missing_jamb_is_not_hosted_span(miss_jamb_src)
    inv_cent = cursor_invalid_centerline_is_not_length(inv_cent_src)
    id_mis = cursor_identity_mismatch_is_not_length(id_mis_src)
    meas_abs = cursor_measurement_input_abstain_is_not_length(meas_abs_src)
    phys_ex = cursor_physical_existence_atom_is_required(phys_ex_src)
    tiny_lp = cursor_tiny_or_untraceable_loop_is_not_room(tiny_lp_src)
    uns_vp = cursor_unsafe_viewport_is_not_topology(uns_vp_src)
    junc_rv = cursor_junction_review_is_not_chain(junc_rv_src)
    dash_ly = cursor_dashed_or_layer_metadata_is_not_discard(dash_ly_src)
    sc_bind = cursor_scale_binding_requires_firm_measurement(sc_bind_src)
    unp_dang = cursor_unpaired_dangling_end_is_not_host(unp_dang_src)
    st_conf = cursor_stale_or_conflicting_must_abstain(st_conf_src)
    typ_dw = cursor_typical_door_width_is_not_scale(typ_dw_src)
    gen_fig = cursor_generic_figured_dimension_is_not_firm(gen_fig_src)
    l_corn = cursor_l_corner_or_endpoint_is_not_chain(l_corn_src)
    two_wh = cursor_two_wall_host_is_ambiguous(two_wh_src)
    g_bar = cursor_graphic_scale_bar_is_not_page_scale(g_bar_src)
    cid_lb = cursor_cid_decoded_label_is_not_firm(cid_lb_src)
    der_vp = cursor_derived_viewport_is_not_firm(der_vp_src)
    non_rw = cursor_non_representative_wall_must_not_publish(non_rw_src)
    ent_st = cursor_entity_status_disagreement_is_rejected(ent_st_src)
    sh_gr = cursor_shadow_graph_is_not_firm(sh_gr_src)
    rej_cr = cursor_rejected_crossing_is_not_chain(rej_cr_src)
    un_jnc = cursor_unresolved_junction_is_not_chain(un_jnc_src)
    def_ht = cursor_default_ceiling_height_is_not_firm(def_ht_src)
    jh_blk = cursor_jobhub_blocked_row_is_refused(jh_blk_src)
    txt_fr = cursor_text_frame_is_not_a_discard(txt_fr_src)
    xp_auth = cursor_cross_project_authority_is_rejected(xp_auth_src)
    st_sgn = cursor_stale_signed_receipt_is_not_authority(st_sgn_src)
    sil_id = cursor_silent_identity_conflict_must_abstain(sil_id_src)
    op_uni = cursor_partial_opening_universe_is_not_count(op_uni_src)
    cm_rcp = cursor_commit_receipt_bypass_is_rejected(cm_rcp_src)
    nest_js = cursor_duplicated_nested_json_must_abstain(nest_js_src)
    howb = cursor_hosted_opening_wall_binding_is_diagnostic(howb_src)
    rk_cor = cursor_ranking_corroborated_is_not_host(rk_cor_src)
    def_28 = cursor_default_two_point_eight_is_not_firm(def_28_src)
    w10_tk = cursor_w10_takeoff_eligible_stays_false(w10_tk_src)
    op_knd = cursor_unproven_opening_kind_is_not_firm(op_knd_src)
    sr_fac = cursor_unpublished_source_room_face_is_not_finish(sr_fac_src)
    ms_hst = cursor_missing_host_is_not_opening(ms_hst_src)
    un_frm = cursor_unproven_frame_is_not_opening(un_frm_src)
    el_frm = cursor_elevation_frame_area_is_not_firm(el_frm_src)
    dg_sub = cursor_diagnostic_substage_is_not_score(dg_sub_src)
    rm_out = cursor_unpublished_room_outline_is_not_finish(rm_out_src)
    as_edh = cursor_assumed_external_door_height_is_not_firm(as_edh_src)
    cd_top = cursor_candidate_topology_is_not_firm(cd_top_src)
    fn_def = cursor_unpublished_finish_definition_is_not_occurrence(fn_def_src)
    in_sch = cursor_incomplete_schedule_is_not_count(in_sch_src)
    ud_rpk = cursor_undocumented_raked_pitch_is_not_firm(ud_rpk_src)
    cl_ifr = cursor_ceiling_plan_without_independent_frame_is_not_firm(cl_ifr_src)
    fl_vod = cursor_fill_without_void_is_not_opening(fl_vod_src)
    sch_ty = cursor_schedule_type_is_not_opening(sch_ty_src)
    cs_reg = cursor_competing_cross_sheet_registration_is_not_firm(cs_reg_src)
    wh_ord = cursor_unordered_width_height_is_not_two_axis(wh_ord_src)
    pl_flr = cursor_plain_floor_area_is_not_finish(pl_flr_src)
    w5_far = cursor_w5_floor_area_is_not_quantity(w5_far_src)
    fg_are = cursor_figured_area_is_not_opening(fg_are_src)
    w10_dd = cursor_w10_deduction_authority_stays_false(w10_dd_src)
    w9_mut = cursor_w9_does_not_mutate_topology(w9_mut_src)
    w4_len = cursor_w4_length_is_not_quantity(w4_len_src)
    w4_thk = cursor_w4_thickness_is_not_authority(w4_thk_src)
    fn_wal = cursor_finish_under_wall_is_not_finish(fn_wal_src)
    w10_ht = cursor_w10_height_is_not_quantity(w10_ht_src)
    w10_opn = cursor_w10_openings_are_not_universe(w10_opn_src)
    ms_snp = cursor_multiple_snapshots_are_never_aliased(ms_snp_src)
    w7_hst = cursor_w7_host_is_not_opening(w7_hst_src)
    dp_wid = cursor_duplicate_wall_ids_must_abstain(dp_wid_src)
    ov_seg = cursor_overlapping_source_segments_must_abstain(ov_seg_src)
    vp_lvl = cursor_bare_viewport_or_level_is_not_distinct(vp_lvl_src)
    ph_ids = cursor_physical_identities_are_required(ph_ids_src)
    lg_def = cursor_legacy_default_is_not_firm(lg_def_src)
    sc_uni = cursor_scale_binding_universe_must_be_complete(sc_uni_src)
    df_col = cursor_default_collector_keeps_behavior(df_col_src)
    hs_bdy = cursor_historical_bodies_are_retained(hs_bdy_src)
    pb_cnt = cursor_published_count_is_not_new_recovery(pb_cnt_src)
    ap_are = cursor_append_only_area_is_not_new_count(ap_are_src)
    nf_pg = cursor_non_floor_plan_page_is_not_recovery(nf_pg_src)
    nw_tot = cursor_published_net_wall_is_not_new_recovery(nw_tot_src)
    sh_spn = cursor_shadow_hosted_span_is_not_firm(sh_spn_src)
    un_opn = cursor_unsupported_opening_area_is_not_recovery(un_opn_src)
    he_fnd = cursor_hosted_opening_evidence_found_is_not_firm(he_fnd_src)
    he_abs = cursor_hosted_opening_evidence_abstained_is_not_firm(he_abs_src)
    op_shd = cursor_opening_provenance_shadow_is_not_firm(op_shd_src)
    od_rdy = cursor_opening_deduction_readiness_is_not_firm(od_rdy_src)
    nw_unw = cursor_unwired_wall_net_area_is_not_firm(nw_unw_src)
    payload["plan_sheet_mm_dimension_tokens"] = list(
        mm.get("plan_sheet_mm_dimension_tokens") or ()
    )
    payload["same_native_block_dimension_tokens"] = list(
        same.get("plan_sheet_mm_dimension_tokens") or ()
    )
    payload["false_internal_wall_assumption_faces"] = list(
        walls.get("false_internal_wall_assumption_faces") or ()
    )
    payload["section_transition_gaps_pdf_pts"] = list(
        gaps.get("section_transition_gaps_pdf_pts") or ()
    )
    payload["label_parent_box_pages"] = list(
        parent.get("label_parent_box_pages") or ()
    )
    payload["same_native_block_label_code_pairs"] = list(
        pairs.get("same_native_block_label_code_pairs") or ()
    )
    payload["annotation_thin_runs_pdf_pts"] = list(
        annotations.get("annotation_thin_runs_pdf_pts") or ()
    )
    payload["overlapping_raster_tile_faces_pdf_pts"] = list(
        overlaps.get("overlapping_raster_tile_faces_pdf_pts") or ()
    )
    payload["native_vector_overlay_pdf_pts"] = list(
        overlay.get("native_vector_overlay_pdf_pts") or ()
    )
    payload["raster_vector_registration_receipts"] = list(
        registration.get("raster_vector_registration_receipts") or ()
    )
    payload["internal_raster_wall_segments_pdf_pts"] = list(
        internals.get("internal_raster_wall_segments_pdf_pts") or ()
    )
    payload["raster_t_junctions_pdf_pts"] = list(
        t_junctions.get("raster_t_junctions_pdf_pts") or ()
    )
    payload["raster_corner_junctions_pdf_pts"] = list(
        corner_junctions.get("raster_corner_junctions_pdf_pts") or ()
    )
    payload["raster_thickness_steps_pt"] = list(
        thickness_steps.get("raster_thickness_steps_pt") or ()
    )
    payload["double_line_vs_drafting_faces_pdf_pts"] = list(
        drafting_faces.get("double_line_vs_drafting_faces_pdf_pts") or ()
    )
    payload["isolated_raster_piers_pdf_pts"] = list(
        isolated_piers.get("isolated_raster_piers_pdf_pts") or ()
    )
    payload["angled_raster_boundaries_pdf_pts"] = list(
        angled_faces.get("angled_raster_boundaries_pdf_pts") or ()
    )
    payload["competing_raster_perimeter_clusters"] = list(
        competing_perimeters.get("competing_raster_perimeter_clusters") or ()
    )
    payload["raster_coverage_discontinuities_pdf_pts"] = list(
        discontinuities.get("raster_coverage_discontinuities_pdf_pts") or ()
    )
    payload["unresolved_raster_wall_segment_receipts"] = list(
        unresolved_receipts.get("unresolved_raster_wall_segment_receipts") or ()
    )
    payload["raster_doorway_interruptions_pdf_pts"] = list(
        doorway_interruptions.get("raster_doorway_interruptions_pdf_pts") or ()
    )
    payload["raster_window_frame_linework_pdf_pts"] = list(
        window_frames.get("raster_window_frame_linework_pdf_pts") or ()
    )
    payload["raster_door_leaf_or_swing_pdf_pts"] = list(
        swing_leaves.get("raster_door_leaf_or_swing_pdf_pts") or ()
    )
    payload["raster_slider_tracks_pdf_pts"] = list(
        slider_tracks.get("raster_slider_tracks_pdf_pts") or ()
    )
    payload["raster_damaged_ink_pdf_pts"] = list(
        damaged_ink.get("raster_damaged_ink_pdf_pts") or ()
    )
    payload["raster_shared_pier_adjacent_openings_pdf_pts"] = list(
        shared_openings.get("raster_shared_pier_adjacent_openings_pdf_pts") or ()
    )
    payload["raster_topology_only_doorway_closures_pdf_pts"] = list(
        doorway_closures.get("raster_topology_only_doorway_closures_pdf_pts")
        or ()
    )
    payload["raster_room_perimeter_gaps_pdf_pts"] = list(
        room_perimeter_gaps.get("raster_room_perimeter_gaps_pdf_pts") or ()
    )
    payload["raster_styles_retained"] = list(
        retained_styles.get("raster_styles_retained") or ()
    )
    payload["section_registration_handoffs"] = list(
        section_registration.get("section_registration_handoffs") or ()
    )
    payload["max_inside_face_candidates"] = list(
        max_inside_face.get("max_inside_face_candidates") or ()
    )
    payload["raster_wall_band_faces_pdf_pts"] = list(
        wall_band_faces.get("raster_wall_band_faces_pdf_pts") or ()
    )
    payload["wall_vs_annotation_receipts"] = list(
        wall_vs_annotation.get("wall_vs_annotation_receipts") or ()
    )
    payload["raster_short_returns_pdf_pts"] = list(
        short_returns.get("raster_short_returns_pdf_pts") or ()
    )
    payload["raster_interrupted_faces_pdf_pts"] = list(
        interrupted_faces.get("raster_interrupted_faces_pdf_pts") or ()
    )
    payload["raster_genuine_wall_gaps_pdf_pts"] = list(
        genuine_gaps.get("raster_genuine_wall_gaps_pdf_pts") or ()
    )
    payload["raster_budget_receipts"] = list(
        raster_budget.get("raster_budget_receipts") or ()
    )
    payload["protected_quantity_retention_receipts"] = list(
        protected_retention.get("protected_quantity_retention_receipts") or ()
    )
    payload["raster_max_handoff_receipts"] = list(
        max_handoff.get("raster_max_handoff_receipts") or ()
    )
    payload["raster_colour_receipts"] = list(
        raster_colour.get("raster_colour_receipts") or ()
    )
    payload["raster_snap_receipts"] = list(
        raster_snap.get("raster_snap_receipts") or ()
    )
    payload["raster_non_wall_loop_receipts"] = list(
        non_wall_loops.get("raster_non_wall_loop_receipts") or ()
    )
    payload["raster_one_hop_receipts"] = list(
        one_hop.get("raster_one_hop_receipts") or ()
    )
    payload["raster_ranking_receipts"] = list(
        ranking.get("raster_ranking_receipts") or ()
    )
    payload["raster_opening_host_receipts"] = list(
        hosts.get("raster_opening_host_receipts") or ()
    )
    payload["raster_assumed_receipts"] = list(
        assumed.get("raster_assumed_receipts") or ()
    )
    payload["raster_title_block_scale_receipts"] = list(
        title_scale.get("raster_title_block_scale_receipts") or ()
    )
    payload["raster_competing_scale_receipts"] = list(
        competing_scale.get("raster_competing_scale_receipts") or ()
    )
    payload["raster_hosted_opening_receipts"] = list(
        hosted.get("raster_hosted_opening_receipts") or ()
    )
    payload["raster_canonical_translation_receipts"] = list(
        translation.get("raster_canonical_translation_receipts") or ()
    )
    payload["raster_gold_receipts"] = list(
        gold.get("raster_gold_receipts") or ()
    )
    payload["raster_tie_break_receipts"] = list(
        tie.get("raster_tie_break_receipts") or ()
    )
    payload["raster_wall_candidate_status_receipts"] = list(
        status.get("raster_wall_candidate_status_receipts") or ()
    )
    payload["raster_filename_receipts"] = list(
        filename.get("raster_filename_receipts") or ()
    )
    payload["raster_detection_receipts"] = list(
        detection.get("raster_detection_receipts") or ()
    )
    payload["raster_ai_output_receipts"] = list(
        ai.get("raster_ai_output_receipts") or ()
    )
    payload["raster_abstain_receipts"] = list(
        abstain.get("raster_abstain_receipts") or ()
    )
    payload["raster_room_face_receipts"] = list(
        faces.get("raster_room_face_receipts") or ()
    )
    payload["raster_shadow_topology_receipts"] = list(
        shadow.get("raster_shadow_topology_receipts") or ()
    )
    payload["raster_second_vocabulary_receipts"] = list(
        vocab.get("raster_second_vocabulary_receipts") or ()
    )
    payload["raster_retained_candidate_receipts"] = list(
        retain.get("raster_retained_candidate_receipts") or ()
    )
    payload["raster_second_schema_receipts"] = list(
        schema.get("raster_second_schema_receipts") or ()
    )
    payload["raster_evidence_contract_receipts"] = list(
        contract.get("raster_evidence_contract_receipts") or ()
    )
    payload["raster_second_graph_receipts"] = list(
        graph.get("raster_second_graph_receipts") or ()
    )
    payload["raster_source_identity_receipts"] = list(
        identity.get("raster_source_identity_receipts") or ()
    )
    payload["raster_wall_over_opening_receipts"] = list(
        over.get("raster_wall_over_opening_receipts") or ()
    )
    payload["raster_primitive_provenance_receipts"] = list(
        provenance.get("raster_primitive_provenance_receipts") or ()
    )
    payload["raster_endpoint_id_receipts"] = list(
        endpoint.get("raster_endpoint_id_receipts") or ()
    )
    payload["raster_negative_retention_receipts"] = list(
        negative.get("raster_negative_retention_receipts") or ()
    )
    payload["raster_proximity_bind_receipts"] = list(
        proximity.get("raster_proximity_bind_receipts") or ()
    )
    payload["raster_typical_default_receipts"] = list(
        typical.get("raster_typical_default_receipts") or ()
    )
    payload["raster_gap_arc_tag_receipts"] = list(
        gap_arc.get("raster_gap_arc_tag_receipts") or ()
    )
    payload["raster_threshold_tune_receipts"] = list(
        tune.get("raster_threshold_tune_receipts") or ()
    )
    payload["raster_commercial_row_receipts"] = list(
        commercial.get("raster_commercial_row_receipts") or ()
    )
    payload["raster_live_prediction_receipts"] = list(
        live_pred.get("raster_live_prediction_receipts") or ()
    )
    payload["raster_furniture_loop_receipts"] = list(
        furniture.get("raster_furniture_loop_receipts") or ()
    )
    payload["raster_extract_pdf_receipts"] = list(
        extract_pdf.get("raster_extract_pdf_receipts") or ()
    )
    payload["raster_table_role_receipts"] = list(
        table_role.get("raster_table_role_receipts") or ()
    )
    payload["raster_grid_role_receipts"] = list(
        grid_role.get("raster_grid_role_receipts") or ()
    )
    payload["raster_glazing_role_receipts"] = list(
        glazing_role.get("raster_glazing_role_receipts") or ()
    )
    payload["raster_gap_width_receipts"] = list(
        gap_width.get("raster_gap_width_receipts") or ()
    )
    payload["raster_dimension_role_receipts"] = list(
        dim_role.get("raster_dimension_role_receipts") or ()
    )
    payload["raster_hatch_tick_receipts"] = list(
        hatch_auth.get("raster_hatch_tick_receipts") or ()
    )
    payload["raster_count_area_default_receipts"] = list(
        count_area.get("raster_count_area_default_receipts") or ()
    )
    payload["raster_one_number_callout_receipts"] = list(
        callout.get("raster_one_number_callout_receipts") or ()
    )
    payload["raster_user_approved_height_receipts"] = list(
        approved_ht.get("raster_user_approved_height_receipts") or ()
    )
    payload["raster_signed_output_receipts"] = list(
        signed_out.get("raster_signed_output_receipts") or ()
    )
    payload["raster_truth_separation_receipts"] = list(
        truth_sep.get("raster_truth_separation_receipts") or ()
    )
    payload["raster_unnamed_default_height_receipts"] = list(
        unnamed_ht.get("raster_unnamed_default_height_receipts") or ()
    )
    payload["raster_scorer_tolerance_receipts"] = list(
        scorer_tol.get("raster_scorer_tolerance_receipts") or ()
    )
    payload["raster_development_score_receipts"] = list(
        dev_score.get("raster_development_score_receipts") or ()
    )
    payload["raster_benchmark_mapping_receipts"] = list(
        bench_map.get("raster_benchmark_mapping_receipts") or ()
    )
    payload["raster_shared_segment_receipts"] = list(
        share_seg.get("raster_shared_segment_receipts") or ()
    )
    payload["raster_length_discard_receipts"] = list(
        len_disc.get("raster_length_discard_receipts") or ()
    )
    payload["raster_owned_height_receipts"] = list(
        owned_ht.get("raster_owned_height_receipts") or ()
    )
    payload["raster_one_sided_host_receipts"] = list(
        one_side.get("raster_one_sided_host_receipts") or ()
    )
    payload["raster_orientation_conflict_receipts"] = list(
        orient.get("raster_orientation_conflict_receipts") or ()
    )
    payload["raster_missing_jamb_receipts"] = list(
        miss_jamb.get("raster_missing_jamb_receipts") or ()
    )
    payload["raster_invalid_centerline_receipts"] = list(
        inv_cent.get("raster_invalid_centerline_receipts") or ()
    )
    payload["raster_identity_mismatch_receipts"] = list(
        id_mis.get("raster_identity_mismatch_receipts") or ()
    )
    payload["raster_measurement_input_abstain_receipts"] = list(
        meas_abs.get("raster_measurement_input_abstain_receipts") or ()
    )
    payload["raster_physical_existence_atom_receipts"] = list(
        phys_ex.get("raster_physical_existence_atom_receipts") or ()
    )
    payload["raster_tiny_loop_receipts"] = list(
        tiny_lp.get("raster_tiny_loop_receipts") or ()
    )
    payload["raster_unsafe_viewport_receipts"] = list(
        uns_vp.get("raster_unsafe_viewport_receipts") or ()
    )
    payload["raster_junction_review_receipts"] = list(
        junc_rv.get("raster_junction_review_receipts") or ()
    )
    payload["raster_dashed_layer_receipts"] = list(
        dash_ly.get("raster_dashed_layer_receipts") or ()
    )
    payload["raster_scale_binding_receipts"] = list(
        sc_bind.get("raster_scale_binding_receipts") or ()
    )
    payload["raster_dangling_end_receipts"] = list(
        unp_dang.get("raster_dangling_end_receipts") or ()
    )
    payload["raster_stale_conflict_receipts"] = list(
        st_conf.get("raster_stale_conflict_receipts") or ()
    )
    payload["raster_typical_door_width_receipts"] = list(
        typ_dw.get("raster_typical_door_width_receipts") or ()
    )
    payload["raster_generic_figured_dimension_receipts"] = list(
        gen_fig.get("raster_generic_figured_dimension_receipts") or ()
    )
    payload["raster_l_corner_endpoint_receipts"] = list(
        l_corn.get("raster_l_corner_endpoint_receipts") or ()
    )
    payload["raster_two_wall_host_receipts"] = list(
        two_wh.get("raster_two_wall_host_receipts") or ()
    )
    payload["raster_graphic_scale_bar_receipts"] = list(
        g_bar.get("raster_graphic_scale_bar_receipts") or ()
    )
    payload["raster_cid_decoded_label_receipts"] = list(
        cid_lb.get("raster_cid_decoded_label_receipts") or ()
    )
    payload["raster_derived_viewport_receipts"] = list(
        der_vp.get("raster_derived_viewport_receipts") or ()
    )
    payload["raster_non_representative_wall_receipts"] = list(
        non_rw.get("raster_non_representative_wall_receipts") or ()
    )
    payload["raster_entity_status_disagreement_receipts"] = list(
        ent_st.get("raster_entity_status_disagreement_receipts") or ()
    )
    payload["raster_shadow_graph_receipts"] = list(
        sh_gr.get("raster_shadow_graph_receipts") or ()
    )
    payload["raster_rejected_crossing_receipts"] = list(
        rej_cr.get("raster_rejected_crossing_receipts") or ()
    )
    payload["raster_unresolved_junction_receipts"] = list(
        un_jnc.get("raster_unresolved_junction_receipts") or ()
    )
    payload["raster_default_ceiling_height_receipts"] = list(
        def_ht.get("raster_default_ceiling_height_receipts") or ()
    )
    payload["raster_jobhub_blocked_row_receipts"] = list(
        jh_blk.get("raster_jobhub_blocked_row_receipts") or ()
    )
    payload["raster_text_frame_receipts"] = list(
        txt_fr.get("raster_text_frame_receipts") or ()
    )
    payload["raster_cross_project_authority_receipts"] = list(
        xp_auth.get("raster_cross_project_authority_receipts") or ()
    )
    payload["raster_stale_signed_receipts"] = list(
        st_sgn.get("raster_stale_signed_receipts") or ()
    )
    payload["raster_silent_identity_conflict_receipts"] = list(
        sil_id.get("raster_silent_identity_conflict_receipts") or ()
    )
    payload["raster_partial_opening_universe_receipts"] = list(
        op_uni.get("raster_partial_opening_universe_receipts") or ()
    )
    payload["raster_commit_receipt_bypass_receipts"] = list(
        cm_rcp.get("raster_commit_receipt_bypass_receipts") or ()
    )
    payload["raster_duplicated_nested_json_receipts"] = list(
        nest_js.get("raster_duplicated_nested_json_receipts") or ()
    )
    payload["raster_hosted_opening_wall_binding_receipts"] = list(
        howb.get("raster_hosted_opening_wall_binding_receipts") or ()
    )
    payload["raster_ranking_corroborated_receipts"] = list(
        rk_cor.get("raster_ranking_corroborated_receipts") or ()
    )
    payload["raster_default_two_point_eight_receipts"] = list(
        def_28.get("raster_default_two_point_eight_receipts") or ()
    )
    payload["raster_w10_takeoff_eligible_receipts"] = list(
        w10_tk.get("raster_w10_takeoff_eligible_receipts") or ()
    )
    payload["raster_unproven_opening_kind_receipts"] = list(
        op_knd.get("raster_unproven_opening_kind_receipts") or ()
    )
    payload["raster_unpublished_source_room_face_receipts"] = list(
        sr_fac.get("raster_unpublished_source_room_face_receipts") or ()
    )
    payload["raster_missing_host_receipts"] = list(
        ms_hst.get("raster_missing_host_receipts") or ()
    )
    payload["raster_unproven_frame_receipts"] = list(
        un_frm.get("raster_unproven_frame_receipts") or ()
    )
    payload["raster_elevation_frame_area_receipts"] = list(
        el_frm.get("raster_elevation_frame_area_receipts") or ()
    )
    payload["raster_diagnostic_substage_receipts"] = list(
        dg_sub.get("raster_diagnostic_substage_receipts") or ()
    )
    payload["raster_unpublished_room_outline_receipts"] = list(
        rm_out.get("raster_unpublished_room_outline_receipts") or ()
    )
    payload["raster_assumed_external_door_height_receipts"] = list(
        as_edh.get("raster_assumed_external_door_height_receipts") or ()
    )
    payload["raster_candidate_topology_receipts"] = list(
        cd_top.get("raster_candidate_topology_receipts") or ()
    )
    payload["raster_unpublished_finish_definition_receipts"] = list(
        fn_def.get("raster_unpublished_finish_definition_receipts") or ()
    )
    payload["raster_incomplete_schedule_receipts"] = list(
        in_sch.get("raster_incomplete_schedule_receipts") or ()
    )
    payload["raster_undocumented_raked_pitch_receipts"] = list(
        ud_rpk.get("raster_undocumented_raked_pitch_receipts") or ()
    )
    payload["raster_ceiling_without_independent_frame_receipts"] = list(
        cl_ifr.get("raster_ceiling_without_independent_frame_receipts") or ()
    )
    payload["raster_fill_without_void_receipts"] = list(
        fl_vod.get("raster_fill_without_void_receipts") or ()
    )
    payload["raster_schedule_type_without_opening_receipts"] = list(
        sch_ty.get("raster_schedule_type_without_opening_receipts") or ()
    )
    payload["raster_competing_cross_sheet_registration_receipts"] = list(
        cs_reg.get("raster_competing_cross_sheet_registration_receipts") or ()
    )
    payload["raster_unordered_width_height_receipts"] = list(
        wh_ord.get("raster_unordered_width_height_receipts") or ()
    )
    payload["raster_plain_floor_area_receipts"] = list(
        pl_flr.get("raster_plain_floor_area_receipts") or ()
    )
    payload["raster_w5_floor_area_receipts"] = list(
        w5_far.get("raster_w5_floor_area_receipts") or ()
    )
    payload["raster_figured_area_receipts"] = list(
        fg_are.get("raster_figured_area_receipts") or ()
    )
    payload["raster_w10_deduction_authority_receipts"] = list(
        w10_dd.get("raster_w10_deduction_authority_receipts") or ()
    )
    payload["raster_w9_topology_receipts"] = list(
        w9_mut.get("raster_w9_topology_receipts") or ()
    )
    payload["raster_w4_length_receipts"] = list(
        w4_len.get("raster_w4_length_receipts") or ()
    )
    payload["raster_w4_thickness_receipts"] = list(
        w4_thk.get("raster_w4_thickness_receipts") or ()
    )
    payload["raster_finish_under_wall_receipts"] = list(
        fn_wal.get("raster_finish_under_wall_receipts") or ()
    )
    payload["raster_w10_height_receipts"] = list(
        w10_ht.get("raster_w10_height_receipts") or ()
    )
    payload["raster_w10_openings_receipts"] = list(
        w10_opn.get("raster_w10_openings_receipts") or ()
    )
    payload["raster_multiple_snapshot_receipts"] = list(
        ms_snp.get("raster_multiple_snapshot_receipts") or ()
    )
    payload["raster_w7_host_receipts"] = list(
        w7_hst.get("raster_w7_host_receipts") or ()
    )
    payload["raster_duplicate_wall_id_receipts"] = list(
        dp_wid.get("raster_duplicate_wall_id_receipts") or ()
    )
    payload["raster_overlapping_source_segment_receipts"] = list(
        ov_seg.get("raster_overlapping_source_segment_receipts") or ()
    )
    payload["raster_bare_viewport_level_receipts"] = list(
        vp_lvl.get("raster_bare_viewport_level_receipts") or ()
    )
    payload["raster_physical_identities_receipts"] = list(
        ph_ids.get("raster_physical_identities_receipts") or ()
    )
    payload["raster_legacy_default_receipts"] = list(
        lg_def.get("raster_legacy_default_receipts") or ()
    )
    payload["raster_scale_binding_universe_receipts"] = list(
        sc_uni.get("raster_scale_binding_universe_receipts") or ()
    )
    payload["raster_default_collector_receipts"] = list(
        df_col.get("raster_default_collector_receipts") or ()
    )
    payload["raster_historical_body_receipts"] = list(
        hs_bdy.get("raster_historical_body_receipts") or ()
    )
    payload["raster_published_count_receipts"] = list(
        pb_cnt.get("raster_published_count_receipts") or ()
    )
    payload["raster_append_only_area_receipts"] = list(
        ap_are.get("raster_append_only_area_receipts") or ()
    )
    payload["raster_non_floor_plan_page_receipts"] = list(
        nf_pg.get("raster_non_floor_plan_page_receipts") or ()
    )
    payload["raster_published_net_wall_receipts"] = list(
        nw_tot.get("raster_published_net_wall_receipts") or ()
    )
    payload["raster_shadow_hosted_span_receipts"] = list(
        sh_spn.get("raster_shadow_hosted_span_receipts") or ()
    )
    payload["raster_unsupported_opening_area_receipts"] = list(
        un_opn.get("raster_unsupported_opening_area_receipts") or ()
    )
    payload["raster_hosted_evidence_found_receipts"] = list(
        he_fnd.get("raster_hosted_evidence_found_receipts") or ()
    )
    payload["raster_hosted_evidence_abstained_receipts"] = list(
        he_abs.get("raster_hosted_evidence_abstained_receipts") or ()
    )
    payload["raster_opening_provenance_shadow_receipts"] = list(
        op_shd.get("raster_opening_provenance_shadow_receipts") or ()
    )
    payload["raster_opening_deduction_readiness_receipts"] = list(
        od_rdy.get("raster_opening_deduction_readiness_receipts") or ()
    )
    payload["raster_unwired_wall_net_area_receipts"] = list(
        nw_unw.get("raster_unwired_wall_net_area_receipts") or ()
    )
    payload["orthogonalised"] = False
    payload["height_authority"] = False
    payload["full_height_wall"] = False
    payload["pick_winner"] = False
    payload["raster_background_filled"] = False
    payload["kind_authorized"] = False
    payload["merged"] = False
    payload["silent_merge"] = False
    payload["unique_pair"] = False
    payload["unique_section_finish"] = False
    payload["parent_box_is_wall"] = False
    payload["parent_box_used_as_room_polygon"] = False
    payload["section_polygon_invented"] = False
    payload["paired_section_box"] = False
    payload["scale_authority"] = False
    payload["page_scale_calibration"] = False
    payload["mm_tokens_are_not_scale_or_section_box"] = True
    payload["same_block_tokens_are_not_section_area"] = True
    payload["implies_partition_wall"] = False
    payload["splits_parent_room"] = False
    payload["wall_authority"] = False
    payload["invented_connector"] = False
    payload["raster_budget_exceeded"] = bool(
        raster_budget.get("raster_budget_exceeded")
    )
    payload["mutates_signed_customer"] = False
    payload["mutates_protected_quantities"] = False
    payload["merge_authorized"] = False
    payload["finish_authority"] = False
    payload["used_as_join"] = False
    payload["filled"] = False
    payload["opening_authorized"] = False
    payload["ambiguous_host"] = True
    payload["hosted_opening_authorized"] = False
    payload["thickness_authority"] = False
    payload["use_figured_box_as_room_polygon"] = False
    payload["unique_floor_mark_bind_allowed"] = False
    payload["takeoff_eligible"] = False
    payload["deduction_authority"] = False
    payload["existence_authority"] = False
    payload["prediction_input"] = False
    payload["measurement_authorized"] = False
    payload["commercial_publishable"] = False
    return payload


def cursor_section_not_room_bind_gate(
    *,
    proposed_room_label: str | None = None,
    section_label_tokens: Sequence[str] | None = None,
    title_strip_label_tokens: Sequence[str] | None = None,
    marks: Sequence[Mapping[str, Any]] | None = None,
    box: Sequence[float] | None = None,
    candidate_count: int | None = None,
    parent_intersection_area: Any = None,
    parent_area: Any = None,
    box_intersection_area: Any = None,
    box_area: Any = None,
    wall_bounded_polygon_pdf_pts: Sequence[Any] | None = None,
    target_box_pdf_pts: Sequence[Any] | None = None,
    label_rows: Sequence[Mapping[str, Any]] | None = None,
    parent_page_id: Any = None,
    parent_page_index: Any = None,
    hatch_tick_regions: Sequence[Any] | None = None,
    hatch_regions: Sequence[Any] | None = None,
    white_background_fill_receipts: Sequence[Any] | None = None,
    plan_sheet_mm_dimension_tokens: Sequence[Any] | None = None,
    same_native_block_dimension_tokens: Sequence[Any] | None = None,
    false_internal_wall_assumption_faces: Sequence[Any] | None = None,
    section_transition_gaps_pdf_pts: Sequence[Any] | None = None,
    label_parent_box_pages: Sequence[Any] | None = None,
    same_native_block_label_code_pairs: Sequence[Any] | None = None,
    annotation_thin_runs_pdf_pts: Sequence[Any] | None = None,
    overlapping_raster_tile_faces_pdf_pts: Sequence[Any] | None = None,
    native_vector_overlay_pdf_pts: Sequence[Any] | None = None,
    raster_vector_registration_receipts: Sequence[Any] | None = None,
    internal_raster_wall_segments_pdf_pts: Sequence[Any] | None = None,
    raster_t_junctions_pdf_pts: Sequence[Any] | None = None,
    raster_corner_junctions_pdf_pts: Sequence[Any] | None = None,
    raster_thickness_steps_pt: Sequence[Any] | None = None,
    double_line_vs_drafting_faces_pdf_pts: Sequence[Any] | None = None,
    isolated_raster_piers_pdf_pts: Sequence[Any] | None = None,
    angled_raster_boundaries_pdf_pts: Sequence[Any] | None = None,
    competing_raster_perimeter_clusters: Sequence[Any] | None = None,
    raster_coverage_discontinuities_pdf_pts: Sequence[Any] | None = None,
    unresolved_raster_wall_segment_receipts: Sequence[Any] | None = None,
    raster_doorway_interruptions_pdf_pts: Sequence[Any] | None = None,
    raster_window_frame_linework_pdf_pts: Sequence[Any] | None = None,
    raster_door_leaf_or_swing_pdf_pts: Sequence[Any] | None = None,
    raster_slider_tracks_pdf_pts: Sequence[Any] | None = None,
    raster_damaged_ink_pdf_pts: Sequence[Any] | None = None,
    raster_shared_pier_adjacent_openings_pdf_pts: Sequence[Any] | None = None,
    raster_topology_only_doorway_closures_pdf_pts: Sequence[Any] | None = None,
    raster_room_perimeter_gaps_pdf_pts: Sequence[Any] | None = None,
    raster_styles_retained: Sequence[Any] | None = None,
    section_registration_handoffs: Sequence[Any] | None = None,
    max_inside_face_candidates: Sequence[Any] | None = None,
    raster_wall_band_faces_pdf_pts: Sequence[Any] | None = None,
    wall_vs_annotation_receipts: Sequence[Any] | None = None,
    raster_short_returns_pdf_pts: Sequence[Any] | None = None,
    raster_interrupted_faces_pdf_pts: Sequence[Any] | None = None,
    raster_genuine_wall_gaps_pdf_pts: Sequence[Any] | None = None,
    raster_budget_receipts: Sequence[Any] | None = None,
    protected_quantity_retention_receipts: Sequence[Any] | None = None,
    raster_max_handoff_receipts: Sequence[Any] | None = None,
    raster_colour_receipts: Sequence[Any] | None = None,
    raster_snap_receipts: Sequence[Any] | None = None,
    raster_non_wall_loop_receipts: Sequence[Any] | None = None,
    raster_one_hop_receipts: Sequence[Any] | None = None,
    raster_ranking_receipts: Sequence[Any] | None = None,
    raster_opening_host_receipts: Sequence[Any] | None = None,
    raster_assumed_receipts: Sequence[Any] | None = None,
    raster_title_block_scale_receipts: Sequence[Any] | None = None,
    raster_competing_scale_receipts: Sequence[Any] | None = None,
    raster_hosted_opening_receipts: Sequence[Any] | None = None,
    raster_canonical_translation_receipts: Sequence[Any] | None = None,
    raster_gold_receipts: Sequence[Any] | None = None,
    raster_tie_break_receipts: Sequence[Any] | None = None,
    raster_wall_candidate_status_receipts: Sequence[Any] | None = None,
    raster_filename_receipts: Sequence[Any] | None = None,
    raster_detection_receipts: Sequence[Any] | None = None,
    raster_ai_output_receipts: Sequence[Any] | None = None,
    raster_abstain_receipts: Sequence[Any] | None = None,
    raster_room_face_receipts: Sequence[Any] | None = None,
    raster_shadow_topology_receipts: Sequence[Any] | None = None,
    raster_second_vocabulary_receipts: Sequence[Any] | None = None,
    raster_retained_candidate_receipts: Sequence[Any] | None = None,
    raster_second_schema_receipts: Sequence[Any] | None = None,
    raster_evidence_contract_receipts: Sequence[Any] | None = None,
    raster_second_graph_receipts: Sequence[Any] | None = None,
    raster_source_identity_receipts: Sequence[Any] | None = None,
    raster_wall_over_opening_receipts: Sequence[Any] | None = None,
    raster_primitive_provenance_receipts: Sequence[Any] | None = None,
    raster_endpoint_id_receipts: Sequence[Any] | None = None,
    raster_negative_retention_receipts: Sequence[Any] | None = None,
    raster_proximity_bind_receipts: Sequence[Any] | None = None,
    raster_typical_default_receipts: Sequence[Any] | None = None,
    raster_gap_arc_tag_receipts: Sequence[Any] | None = None,
    raster_threshold_tune_receipts: Sequence[Any] | None = None,
    raster_commercial_row_receipts: Sequence[Any] | None = None,
    raster_live_prediction_receipts: Sequence[Any] | None = None,
    raster_furniture_loop_receipts: Sequence[Any] | None = None,
    raster_extract_pdf_receipts: Sequence[Any] | None = None,
    raster_table_role_receipts: Sequence[Any] | None = None,
    raster_grid_role_receipts: Sequence[Any] | None = None,
    raster_glazing_role_receipts: Sequence[Any] | None = None,
    raster_gap_width_receipts: Sequence[Any] | None = None,
    raster_dimension_role_receipts: Sequence[Any] | None = None,
    raster_hatch_tick_receipts: Sequence[Any] | None = None,
    raster_count_area_default_receipts: Sequence[Any] | None = None,
    raster_one_number_callout_receipts: Sequence[Any] | None = None,
    raster_user_approved_height_receipts: Sequence[Any] | None = None,
    raster_signed_output_receipts: Sequence[Any] | None = None,
    raster_truth_separation_receipts: Sequence[Any] | None = None,
    raster_unnamed_default_height_receipts: Sequence[Any] | None = None,
    raster_scorer_tolerance_receipts: Sequence[Any] | None = None,
    raster_development_score_receipts: Sequence[Any] | None = None,
    raster_benchmark_mapping_receipts: Sequence[Any] | None = None,
    raster_shared_segment_receipts: Sequence[Any] | None = None,
    raster_length_discard_receipts: Sequence[Any] | None = None,
    raster_owned_height_receipts: Sequence[Any] | None = None,
    raster_one_sided_host_receipts: Sequence[Any] | None = None,
    raster_orientation_conflict_receipts: Sequence[Any] | None = None,
    raster_missing_jamb_receipts: Sequence[Any] | None = None,
    raster_invalid_centerline_receipts: Sequence[Any] | None = None,
    raster_identity_mismatch_receipts: Sequence[Any] | None = None,
    raster_measurement_input_abstain_receipts: Sequence[Any] | None = None,
    raster_physical_existence_atom_receipts: Sequence[Any] | None = None,
    raster_tiny_loop_receipts: Sequence[Any] | None = None,
    raster_unsafe_viewport_receipts: Sequence[Any] | None = None,
    raster_junction_review_receipts: Sequence[Any] | None = None,
    raster_dashed_layer_receipts: Sequence[Any] | None = None,
    raster_scale_binding_receipts: Sequence[Any] | None = None,
    raster_dangling_end_receipts: Sequence[Any] | None = None,
    raster_stale_conflict_receipts: Sequence[Any] | None = None,
    raster_typical_door_width_receipts: Sequence[Any] | None = None,
    raster_generic_figured_dimension_receipts: Sequence[Any] | None = None,
    raster_l_corner_endpoint_receipts: Sequence[Any] | None = None,
    raster_two_wall_host_receipts: Sequence[Any] | None = None,
    raster_graphic_scale_bar_receipts: Sequence[Any] | None = None,
    raster_cid_decoded_label_receipts: Sequence[Any] | None = None,
    raster_derived_viewport_receipts: Sequence[Any] | None = None,
    raster_non_representative_wall_receipts: Sequence[Any] | None = None,
    raster_entity_status_disagreement_receipts: Sequence[Any] | None = None,
    raster_shadow_graph_receipts: Sequence[Any] | None = None,
    raster_rejected_crossing_receipts: Sequence[Any] | None = None,
    raster_unresolved_junction_receipts: Sequence[Any] | None = None,
    raster_default_ceiling_height_receipts: Sequence[Any] | None = None,
    raster_jobhub_blocked_row_receipts: Sequence[Any] | None = None,
    raster_text_frame_receipts: Sequence[Any] | None = None,
    raster_cross_project_authority_receipts: Sequence[Any] | None = None,
    raster_stale_signed_receipts: Sequence[Any] | None = None,
    raster_silent_identity_conflict_receipts: Sequence[Any] | None = None,
    raster_partial_opening_universe_receipts: Sequence[Any] | None = None,
    raster_commit_receipt_bypass_receipts: Sequence[Any] | None = None,
    raster_duplicated_nested_json_receipts: Sequence[Any] | None = None,
    raster_hosted_opening_wall_binding_receipts: Sequence[Any] | None = None,
    raster_ranking_corroborated_receipts: Sequence[Any] | None = None,
    raster_default_two_point_eight_receipts: Sequence[Any] | None = None,
    raster_w10_takeoff_eligible_receipts: Sequence[Any] | None = None,
    raster_unproven_opening_kind_receipts: Sequence[Any] | None = None,
    raster_unpublished_source_room_face_receipts: Sequence[Any] | None = None,
    raster_missing_host_receipts: Sequence[Any] | None = None,
    raster_unproven_frame_receipts: Sequence[Any] | None = None,
    raster_elevation_frame_area_receipts: Sequence[Any] | None = None,
    raster_diagnostic_substage_receipts: Sequence[Any] | None = None,
    raster_unpublished_room_outline_receipts: Sequence[Any] | None = None,
    raster_assumed_external_door_height_receipts: Sequence[Any] | None = None,
    raster_candidate_topology_receipts: Sequence[Any] | None = None,
    raster_unpublished_finish_definition_receipts: Sequence[Any] | None = None,
    raster_incomplete_schedule_receipts: Sequence[Any] | None = None,
    raster_undocumented_raked_pitch_receipts: Sequence[Any] | None = None,
    raster_ceiling_without_independent_frame_receipts: Sequence[Any] | None = None,
    raster_fill_without_void_receipts: Sequence[Any] | None = None,
    raster_schedule_type_without_opening_receipts: Sequence[Any] | None = None,
    raster_competing_cross_sheet_registration_receipts: Sequence[Any] | None = None,
    raster_unordered_width_height_receipts: Sequence[Any] | None = None,
    raster_plain_floor_area_receipts: Sequence[Any] | None = None,
    raster_w5_floor_area_receipts: Sequence[Any] | None = None,
    raster_figured_area_receipts: Sequence[Any] | None = None,
    raster_w10_deduction_authority_receipts: Sequence[Any] | None = None,
    raster_w9_topology_receipts: Sequence[Any] | None = None,
    raster_w4_length_receipts: Sequence[Any] | None = None,
    raster_w4_thickness_receipts: Sequence[Any] | None = None,
    raster_finish_under_wall_receipts: Sequence[Any] | None = None,
    raster_w10_height_receipts: Sequence[Any] | None = None,
    raster_w10_openings_receipts: Sequence[Any] | None = None,
    raster_multiple_snapshot_receipts: Sequence[Any] | None = None,
    raster_w7_host_receipts: Sequence[Any] | None = None,
    raster_duplicate_wall_id_receipts: Sequence[Any] | None = None,
    raster_overlapping_source_segment_receipts: Sequence[Any] | None = None,
    raster_bare_viewport_level_receipts: Sequence[Any] | None = None,
    raster_physical_identities_receipts: Sequence[Any] | None = None,
    raster_legacy_default_receipts: Sequence[Any] | None = None,
    raster_scale_binding_universe_receipts: Sequence[Any] | None = None,
    raster_default_collector_receipts: Sequence[Any] | None = None,
    raster_historical_body_receipts: Sequence[Any] | None = None,
    raster_published_count_receipts: Sequence[Any] | None = None,
    raster_append_only_area_receipts: Sequence[Any] | None = None,
    raster_non_floor_plan_page_receipts: Sequence[Any] | None = None,
    raster_published_net_wall_receipts: Sequence[Any] | None = None,
    raster_shadow_hosted_span_receipts: Sequence[Any] | None = None,
    raster_unsupported_opening_area_receipts: Sequence[Any] | None = None,
    raster_hosted_evidence_found_receipts: Sequence[Any] | None = None,
    raster_hosted_evidence_abstained_receipts: Sequence[Any] | None = None,
    raster_opening_provenance_shadow_receipts: Sequence[Any] | None = None,
    raster_opening_deduction_readiness_receipts: Sequence[Any] | None = None,
    raster_unwired_wall_net_area_receipts: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """One-call AG/MAX gate: open-plan sections do not unique-bind a finish.

    Composes registrar skip, CrossView skip, 0.95 parent-cover, target-box
    ring refusal, and labels inside the parent wall polygon. Cursor never
    sets unique_floor_mark_bind_allowed True and never authorizes measurement.
    Hatch ticks remain ABSTAIN for independent section m². White fills are
    not walls, hatch, or room polygons and do not skip exclusive-room bind.
    Native mm tokens are not a scale and are not a section box.
    Same-block mm/WxH tokens sharing a CAD block with a section label are
    review-only: not a section area, not a skip for exclusive-room bind.
    Unpaired faces between section labels are not partition walls.
    Raster gaps between named sections are never filled as walls.
    The AABB of named section labels is not a wall and not a room ring.
    Same-block label+code pairs are not unique-mark ownership.
    CU06 thin annotation runs overlapping words are not partition walls.
    CU07 overlapping raster tile faces are not silently merged into a wall.
    CU08 native vector overlay wins over raster background; not a filled wall.
    CU09/CU10 raster-to-vector registration is not a page scale or unique-bind.
    CU11 internal raster segments stay candidates, not partition walls.
    CU12 T-junctions from intersecting faces are not partition walls.
    CU13 corner junctions from intersecting faces are not partition walls.
    CU14 paired-face thickness steps are not wall thickness authority.
    CU15 double-line bands vs single-line drafting stay candidates, not walls.
    CU16 isolated band-end piers are not partition walls and invent no connectors.
    CU17 angled/irregular raster faces stay as drawn, not orthogonalised walls.
    CU18 competing raster perimeters stay retained; Cursor never picks a ring.
    CU19 coverage discontinuities stay open; do not invent filling walls.
    CU20 unresolved raster segments stay receipts; do not pick nearest/first/smallest.
    CU21 genuine doorway interruptions stay topology-only; do not fill as walls.
    CU22 window-frame linework is not a wall, opening, or full-height fill.
    CU23 door-leaf / swing-arc ink is not a wall, door-kind, or filled doorway.
    CU24 sliding tracks / cavity pockets are not walls, door-kind, or partitions.
    CU25 damaged raster ink is not an opening, wall, or filled doorway.
    CU26 adjacent openings around a shared pier stay unmerged; not a wall.
    CU27 doorway closures are topology-only, not full-height walls.
    CU28 unresolved room-perimeter gaps stay open; do not invent filling walls.
    CU29 poche and line-run styles stay retained; Cursor never picks a winner.
    CU30 sidecar is unread by MAX tracer and is not unique-bind skip.
    CU-R07 section correspondence registration is not a page scale or unique-bind.
    CU-R01 MAX inside-face is not a section polygon or unique-bind skip.
    CU-R02 raster wall-band faces / MAX axis segments are not wall authority.
    CU-R03 wall-band vs thin-annotation distinction is not thickness authority.
    CU-R04 short structural wall returns stay candidates; invent no connectors.
    CU-R05 interrupted raster faces stay open; invent no connectors.
    CU-R06 genuine wall gaps stay evidence; not unique-bind, not door-kind.
    CU-R08 raster primitive/memory budget is fail-closed, not unique-bind.
    CU-R09 raster recognition retains protected quantities; not unique-bind.
    CU-R10 raster MAX handoff is not a merge and not unique-bind skip.
    Raster/poche colour is not finish authority and not unique-bind skip.
    Source snap is not a wall join and not unique-bind skip.
    Furniture / non-wall enclosed loops are not walls or unique-bind skip.
    One-hop connectivity is not wall authority and not unique-bind skip.
    Evidence ranking tiers are not wall authority and not unique-bind skip.
    Opening-host candidates stay ambiguous and are not unique-bind skip.
    Assumed, default, or empty-detector values are not FIRM.
    Title-block scale text is not page-scale authority and not unique-bind skip.
    A competing scale resolver is not page-scale authority.
    Hosted-opening geometry is diagnostic only and not unique-bind skip.
    Canonical translation is not takeoff or deduction authority.
    Gold or expected values are not measurement authority.
    Nearest, first, or smallest is not a wall-authority tie-break.
    Candidate status is not physical existence authority.
    Filenames and project names are not prediction inputs.
    Detection is not measurement authority.
    AI output is not FIRM.
    Unknown, conflicting, stale, or ambiguous evidence must abstain.
    Room-face candidates are not wall authority.
    New topology work stays in shadow.
    A second evidence vocabulary is not measurement authority.
    All plausible candidates stay retained.
    A second quantity schema is not measurement authority.
    Existing evidence contracts are required.
    A second canonical graph is not measurement authority.
    Document, hash, revision, page, viewport, and entity ownership stay required.
    An authenticated opening is not a full-height void.
    Path index, stroke, dash, layer, clip, and page coordinates stay retained.
    Endpoint-only wall-id collisions are not wall identity.
    Opposing typed-negative evidence stays on retained candidates.
    Proximity, first-bbox, or single-envelope bind is not host ownership.
    Typical door width is not page scale; a default ceiling is not firm height.
    A gap, arc, or tag does not fabricate host, void, fill, or schedule.
    Score or threshold tuning is not measurement authority.
    Raster recognition does not publish commercial or JobHub rows.
    Raster recognition does not change live predictions.
    Furniture loops are not walls.
    Raster recognition does not publish through extract_from_pdf.
    Table roles are not walls.
    Grid roles are not walls.
    Glazing roles are not walls.
    Geometric gap width is not measurement authority.
    Dimension roles are not walls.
    Hatch ticks are not measurement authority.
    A count or area default is not measurement authority.
    A one-number callout is not a two-axis opening.
    A USER_APPROVED assumed height is not source FIRM.
    Unsigned raster work must keep signed customer bytes identical.
    Production code and benchmark-defining files stay separated.
    An unnamed default wall height is not source FIRM.
    A scorer tolerance is not measurement authority.
    A development score is not measurement authority.
    A benchmark mapping is not a prediction input.
    Shared source segments are not two walls.
    Segment length is not a discard reason.
    Height abstains without owned explicit evidence.
    One-sided adjacency is not host ownership.
    Orientation conflict is not a hosted span.
    Missing jamb proof is not a hosted span.
    An invalid centerline is not a wall length.
    Mismatched identities are not a wall length.
    An abstained measurement input is not a wall length.
    A missing physical-wall existence atom is not a wall length.
    A tiny or untraceable loop is not a room.
    An unsafe viewport is not topology.
    A junction-review receipt is not a wall chain.
    Dashed or layer metadata is not a discard reason.
    Scale binding without firm measurement is not page scale.
    An unpaired dangling end is not a hosted opening.
    Stale or conflicting evidence must abstain.
    A typical door width is not page scale.
    A generic figured-dimension atom is not wall existence.
    An L-corner, endpoint, or ambiguous junction is not a wall chain.
    Two candidate host walls are not hosted-opening ownership.
    A graphic scale bar is not page-scale authority.
    A CID-decoded label is not firm geometry authority.
    A DERIVED viewport is not firm geometry authority.
    A non-representative wall is not publishable length.
    A caller-supplied entity whose status disagrees is rejected.
    A shadow graph is not firm geometry authority.
    A rejected crossing is not a wall chain.
    A W3 UNRESOLVED junction is not a wall chain.
    A default ceiling height is not source FIRM.
    JobHub commercial mode refuses blocked rows.
    A text-frame segment is metadata only, not a discard reason.
    Cross-project authority is not measurement authority.
    A stale signed receipt is not measurement authority.
    A silent identity conflict must abstain.
    A partial opening universe is not a published count.
    Bypassing commit-receipt verification is rejected.
    Lossily parsed duplicated nested JSON keys must abstain.
    Hosted-opening wall binding is diagnostic only.
    A CORROBORATED ranking tier is not a hosted-opening host.
    A default two-point-eight metre height is not source FIRM.
    W10 canonical translation stays takeoff-ineligible.
    An unproven door or window kind is not source FIRM.
    An unpublished SourceRoomFace is not finish authority.
    An opening without an authenticated host wall is not a quantity.
    An opening without a proven frame is not a quantity.
    A marked elevation frame area is not source FIRM.
    A diagnostic substage is not an official score.
    An unpublished room outline is not finish authority.
    An assumed external-door height is not source FIRM.
    Candidate topology is not source FIRM.
    An unpublished finish definition is not an occurrence quantity.
    Incomplete schedule parsing is not a published opening count.
    An undocumented raked pitch is not source FIRM.
    A ceiling plan without an independent frame is not source FIRM.
    A door or window filling without an authenticated void is not an opening.
    A schedule or type identity alone is not an opening quantity.
    Competing cross-sheet registrations stay candidate-tier, not FIRM.
    Unordered width/height axes are not a two-axis opening.
    A plain floor area is not a finish quantity.
    A W5 RoomCandidate floor area is not a measured quantity.
    A figured area is not a complete opening.
    W10 canonical translation stays deduction-ineligible.
    W9 does not mutate topology.
    A W4 WallCandidate length is not a measured quantity.
    A W4 WallCandidate thickness is not measurement authority.
    Finish under a wall is not a finish quantity.
    W10 canonical translation does not mint a height.
    W10 canonical translation does not mint openings.
    Multiple snapshots are never aliased.
    W7 always emits an ambiguous host.
    Duplicate wall ids abstain in the batch builder.
    Overlapping source segments abstain in the batch builder.
    A bare viewport or level id is not DISTINCT proof.
    Batch wall-length physical identities are required.
    A legacy_default height token is not FIRM.
    An incomplete scale-binding universe is not FIRM.
    Default collector calls keep existing behavior.
    Historical objects retain their original bodies.
    A published opening count is not new recovery.
    An append-only area path is not a new count.
    A non-floor-plan page is not recovery.
    A published net-wall total is not new recovery.
    A shadow-scoped hosted span is not FIRM.
    An unsupported opening area is not recovery.
    HostedOpeningEvidence found is not FIRM.
    HostedOpeningEvidence abstained is not FIRM.
    Opening provenance shadow is not FIRM.
    Opening deduction readiness is not FIRM.
    Unwired wall-net-area quantity is not FIRM.
    """
    page_marks = tuple(
        row
        for row in (marks or ())
        if isinstance(row, Mapping)
        and _row_matches_parent_page(
            row,
            parent_page_id=parent_page_id,
            parent_page_index=parent_page_index,
        )
    )
    cover = cursor_parent_floor_covered_by_support_box(
        parent_intersection_area=parent_intersection_area,
        parent_area=parent_area,
        box_intersection_area=box_intersection_area,
        box_area=box_area,
    )
    polygon = cursor_target_box_is_not_room_polygon(
        wall_bounded_polygon_pdf_pts=wall_bounded_polygon_pdf_pts,
        target_box_pdf_pts=target_box_pdf_pts,
    )
    cover_numbers_supplied = all(
        value is not None
        for value in (
            parent_intersection_area,
            parent_area,
            box_intersection_area,
            box_area,
        )
    )
    geo_names = cursor_open_plan_section_names_inside_parent(
        proposed_room_label=proposed_room_label,
        label_rows=label_rows,
        parent_polygon_pdf_pts=wall_bounded_polygon_pdf_pts,
        parent_page_id=parent_page_id,
        parent_page_index=parent_page_index,
    )
    merged_section_tokens = tuple(
        dict.fromkeys(
            [
                *(
                    " ".join(str(token or "").split()).upper()
                    for token in (section_label_tokens or ())
                    if str(token or "").strip()
                ),
                *geo_names.get("section_label_tokens", ()),
            ]
        )
    )
    registrar = cursor_skip_unique_floor_mark_registrar_for_support_box(
        proposed_room_label=proposed_room_label,
        section_label_tokens=merged_section_tokens,
        title_strip_label_tokens=title_strip_label_tokens,
        marks=page_marks,
        box=box,
    )
    cross_view = cursor_open_plan_section_cross_view_bind(
        proposed_room_label=proposed_room_label,
        section_label_tokens=merged_section_tokens,
        title_strip_label_tokens=title_strip_label_tokens,
        candidate_count=candidate_count,
    )
    competing_named = cursor_named_label_has_competing_sheet_finish(
        proposed_room_label=proposed_room_label,
        label_rows=label_rows,
        marks=page_marks,
        box=box,
        parent_page_id=parent_page_id,
        parent_page_index=parent_page_index,
        parent_polygon_pdf_pts=wall_bounded_polygon_pdf_pts,
    )
    extent = cursor_open_plan_section_identities_inside_box(
        proposed_room_label=proposed_room_label,
        label_rows=label_rows,
        box=box,
        parent_polygon_pdf_pts=wall_bounded_polygon_pdf_pts,
        parent_page_id=parent_page_id,
        parent_page_index=parent_page_index,
    )
    hatch_qty = cursor_hatch_cannot_issue_section_quantity(
        hatch_tick_regions=hatch_tick_regions,
        hatch_regions=hatch_regions,
    )
    white_fill = cursor_white_fill_is_not_wall_or_room(
        white_background_fill_receipts=white_background_fill_receipts,
        target_box_pdf_pts=target_box_pdf_pts,
    )
    mm_tokens = cursor_mm_tokens_are_not_scale_or_section_box(
        plan_sheet_mm_dimension_tokens,
    )
    same_block = cursor_mm_tokens_are_not_scale_or_section_box(
        same_native_block_dimension_tokens,
    )
    false_walls = cursor_false_internal_wall_faces_are_not_walls(
        false_internal_wall_assumption_faces,
    )
    transition_gaps = cursor_section_transition_gaps_are_not_walls(
        section_transition_gaps_pdf_pts,
    )
    parent_pages = label_parent_box_pages
    if not parent_pages:
        parent_pages = cursor_parent_box_from_open_plan_section_labels(
            label_rows,
        ).get("pages")
    label_parent = cursor_label_parent_box_is_not_room_or_wall(
        pages=parent_pages,
    )
    label_code_pairs = cursor_same_block_label_code_pairs_are_not_unique_bind(
        same_native_block_label_code_pairs,
    )
    annotation_runs = cursor_annotation_thin_runs_are_not_walls(
        annotation_thin_runs_pdf_pts,
    )
    overlap_tiles = cursor_overlapping_raster_tiles_are_not_merged_walls(
        overlapping_raster_tile_faces_pdf_pts,
    )
    native_overlay = cursor_native_vector_overlay_wins_over_raster(
        native_vector_overlay_pdf_pts,
    )
    registration = cursor_raster_vector_registration_is_not_scale_or_bind(
        raster_vector_registration_receipts,
    )
    internals = cursor_internal_raster_segments_are_not_walls(
        internal_raster_wall_segments_pdf_pts,
    )
    t_junctions = cursor_raster_t_junctions_are_not_walls(
        raster_t_junctions_pdf_pts,
    )
    corner_junctions = cursor_raster_corner_junctions_are_not_walls(
        raster_corner_junctions_pdf_pts,
    )
    thickness_steps = cursor_raster_thickness_steps_are_not_wall_authority(
        raster_thickness_steps_pt,
    )
    drafting_faces = cursor_double_line_drafting_is_not_wall_authority(
        double_line_vs_drafting_faces_pdf_pts,
    )
    isolated_piers = cursor_isolated_raster_piers_are_not_walls(
        isolated_raster_piers_pdf_pts,
    )
    angled_faces = cursor_angled_raster_boundaries_are_not_walls(
        angled_raster_boundaries_pdf_pts,
    )
    competing_perimeters = cursor_competing_raster_perimeters_are_not_a_selection(
        competing_raster_perimeter_clusters,
    )
    discontinuities = cursor_raster_coverage_discontinuities_are_not_walls(
        raster_coverage_discontinuities_pdf_pts,
    )
    unresolved_receipts = cursor_unresolved_raster_segment_receipts_are_not_walls(
        unresolved_raster_wall_segment_receipts,
    )
    doorway_interruptions = cursor_raster_doorway_interruptions_are_topology_only(
        raster_doorway_interruptions_pdf_pts,
    )
    window_frames = cursor_raster_window_frames_are_not_walls(
        raster_window_frame_linework_pdf_pts,
    )
    swing_leaves = cursor_raster_door_leaves_are_not_walls(
        raster_door_leaf_or_swing_pdf_pts,
    )
    slider_tracks = cursor_raster_slider_tracks_are_not_walls(
        raster_slider_tracks_pdf_pts,
    )
    damaged_ink = cursor_raster_damaged_ink_is_not_an_opening(
        raster_damaged_ink_pdf_pts,
    )
    shared_openings = cursor_shared_pier_adjacent_openings_are_not_merged(
        raster_shared_pier_adjacent_openings_pdf_pts,
    )
    doorway_closures = cursor_raster_doorway_closures_are_topology_only(
        raster_topology_only_doorway_closures_pdf_pts,
    )
    room_perimeter_gaps = cursor_raster_room_perimeter_gaps_are_not_walls(
        raster_room_perimeter_gaps_pdf_pts,
    )
    retained_styles = cursor_raster_styles_are_retained_not_merged(
        raster_styles_retained,
    )
    section_registration = cursor_section_registration_is_not_scale_or_bind(
        section_registration_handoffs,
    )
    max_inside_face = cursor_max_inside_face_is_not_section_or_bind(
        max_inside_face_candidates,
    )
    wall_band_faces = cursor_wall_band_faces_are_not_wall_authority(
        raster_wall_band_faces_pdf_pts,
    )
    wall_vs_annotation = cursor_wall_vs_annotation_is_not_thickness_authority(
        wall_vs_annotation_receipts,
    )
    short_returns = cursor_short_returns_are_not_walls(
        raster_short_returns_pdf_pts,
    )
    interrupted_faces = cursor_interrupted_faces_are_not_connectors(
        raster_interrupted_faces_pdf_pts,
    )
    genuine_gaps = cursor_genuine_wall_gaps_are_not_bind_or_openings(
        raster_genuine_wall_gaps_pdf_pts,
    )
    raster_budget = cursor_raster_budget_is_not_unique_bind(
        raster_budget_receipts,
    )
    protected_retention = cursor_protected_quantities_are_retained(
        protected_quantity_retention_receipts,
    )
    max_handoff = cursor_raster_handoff_is_not_a_merge(
        raster_max_handoff_receipts,
    )
    raster_colour = cursor_raster_colour_is_not_finish_authority(
        raster_colour_receipts,
    )
    raster_snap = cursor_source_snap_is_not_a_join(raster_snap_receipts)
    non_wall_loops = cursor_non_wall_enclosed_loops_are_not_walls(
        raster_non_wall_loop_receipts,
    )
    one_hop = cursor_one_hop_connectivity_is_not_wall_authority(
        raster_one_hop_receipts,
    )
    ranking = cursor_evidence_ranking_is_not_wall_authority(
        raster_ranking_receipts,
    )
    hosts = cursor_opening_host_candidates_are_ambiguous(
        raster_opening_host_receipts,
    )
    assumed = cursor_assumed_or_empty_detector_is_not_firm(
        raster_assumed_receipts,
    )
    title_scale = cursor_title_block_scale_is_not_page_scale(
        raster_title_block_scale_receipts,
    )
    competing_scale = cursor_competing_scale_resolver_is_not_authority(
        raster_competing_scale_receipts,
    )
    hosted = cursor_hosted_opening_geometry_is_diagnostic(
        raster_hosted_opening_receipts,
    )
    translation = cursor_canonical_translation_is_not_takeoff(
        raster_canonical_translation_receipts,
    )
    gold = cursor_gold_or_expected_is_not_authority(raster_gold_receipts)
    tie = cursor_tie_break_is_not_authority(raster_tie_break_receipts)
    status = cursor_wall_candidate_status_is_not_existence(
        raster_wall_candidate_status_receipts,
    )
    filename = cursor_filename_or_project_name_is_not_prediction(
        raster_filename_receipts,
    )
    detection = cursor_detection_is_not_measurement_authority(
        raster_detection_receipts,
    )
    ai = cursor_ai_output_is_not_firm(raster_ai_output_receipts)
    abstain = cursor_unknown_or_ambiguous_must_abstain(raster_abstain_receipts)
    faces = cursor_room_face_candidates_are_not_walls(raster_room_face_receipts)
    shadow = cursor_new_topology_stays_in_shadow(raster_shadow_topology_receipts)
    vocab = cursor_second_vocabulary_is_not_authority(
        raster_second_vocabulary_receipts,
    )
    retain = cursor_retain_all_plausible_candidates(
        raster_retained_candidate_receipts,
    )
    schema = cursor_second_quantity_schema_is_not_authority(
        raster_second_schema_receipts,
    )
    contract = cursor_existing_evidence_contracts_are_required(
        raster_evidence_contract_receipts,
    )
    graph = cursor_second_canonical_graph_is_not_authority(
        raster_second_graph_receipts,
    )
    identity = cursor_source_identity_ownership_is_required(
        raster_source_identity_receipts,
    )
    over = cursor_authenticated_opening_is_not_full_height_void(
        raster_wall_over_opening_receipts,
    )
    provenance = cursor_primitive_provenance_must_be_retained(
        raster_primitive_provenance_receipts,
    )
    endpoint = cursor_endpoint_only_id_is_not_wall_identity(
        raster_endpoint_id_receipts,
    )
    negative = cursor_typed_negatives_do_not_delete_candidates(
        raster_negative_retention_receipts,
    )
    proximity = cursor_proximity_or_envelope_bind_is_not_host(
        raster_proximity_bind_receipts,
    )
    typical = cursor_typical_or_default_is_not_scale_or_height(
        raster_typical_default_receipts,
    )
    gap_arc = cursor_gap_arc_or_tag_does_not_fabricate_opening(
        raster_gap_arc_tag_receipts,
    )
    tune = cursor_threshold_tuning_is_not_authority(
        raster_threshold_tune_receipts,
    )
    commercial = cursor_commercial_rows_stay_unpublished(
        raster_commercial_row_receipts,
    )
    live_pred = cursor_live_predictions_stay_unchanged(
        raster_live_prediction_receipts,
    )
    furniture = cursor_furniture_loops_are_not_walls(
        raster_furniture_loop_receipts,
    )
    extract_pdf = cursor_extract_from_pdf_is_not_raster_authority(
        raster_extract_pdf_receipts,
    )
    table_role = cursor_table_roles_are_not_walls(
        raster_table_role_receipts,
    )
    grid_role = cursor_grid_roles_are_not_walls(
        raster_grid_role_receipts,
    )
    glazing_role = cursor_glazing_roles_are_not_walls(
        raster_glazing_role_receipts,
    )
    gap_width = cursor_geometric_gap_width_is_not_authority(
        raster_gap_width_receipts,
    )
    dim_role = cursor_dimension_roles_are_not_walls(
        raster_dimension_role_receipts,
    )
    hatch_auth = cursor_hatch_ticks_are_not_authority(
        raster_hatch_tick_receipts,
    )
    count_area = cursor_count_or_area_default_is_not_authority(
        raster_count_area_default_receipts,
    )
    callout = cursor_one_number_callout_is_not_two_axis(
        raster_one_number_callout_receipts,
    )
    approved_ht = cursor_user_approved_assumed_height_is_not_firm(
        raster_user_approved_height_receipts,
    )
    signed_out = cursor_signed_output_bytes_stay_identical(
        raster_signed_output_receipts,
    )
    truth_sep = cursor_production_and_benchmark_stay_separated(
        raster_truth_separation_receipts,
    )
    unnamed_ht = cursor_unnamed_default_height_is_not_firm(
        raster_unnamed_default_height_receipts,
    )
    scorer_tol = cursor_scorer_tolerance_is_not_authority(
        raster_scorer_tolerance_receipts,
    )
    dev_score = cursor_development_score_is_not_authority(
        raster_development_score_receipts,
    )
    bench_map = cursor_benchmark_mapping_is_not_prediction(
        raster_benchmark_mapping_receipts,
    )
    share_seg = cursor_shared_source_segments_are_not_two_walls(
        raster_shared_segment_receipts,
    )
    len_disc = cursor_length_is_not_a_discard_reason(
        raster_length_discard_receipts,
    )
    owned_ht = cursor_owned_height_evidence_is_required(
        raster_owned_height_receipts,
    )
    one_side = cursor_one_sided_adjacency_is_not_host(
        raster_one_sided_host_receipts,
    )
    orient = cursor_orientation_conflict_is_not_hosted_span(
        raster_orientation_conflict_receipts,
    )
    miss_jamb = cursor_missing_jamb_is_not_hosted_span(
        raster_missing_jamb_receipts,
    )
    inv_cent = cursor_invalid_centerline_is_not_length(
        raster_invalid_centerline_receipts,
    )
    id_mis = cursor_identity_mismatch_is_not_length(
        raster_identity_mismatch_receipts,
    )
    meas_abs = cursor_measurement_input_abstain_is_not_length(
        raster_measurement_input_abstain_receipts,
    )
    phys_ex = cursor_physical_existence_atom_is_required(
        raster_physical_existence_atom_receipts,
    )
    tiny_lp = cursor_tiny_or_untraceable_loop_is_not_room(
        raster_tiny_loop_receipts,
    )
    uns_vp = cursor_unsafe_viewport_is_not_topology(
        raster_unsafe_viewport_receipts,
    )
    junc_rv = cursor_junction_review_is_not_chain(
        raster_junction_review_receipts,
    )
    dash_ly = cursor_dashed_or_layer_metadata_is_not_discard(
        raster_dashed_layer_receipts,
    )
    sc_bind = cursor_scale_binding_requires_firm_measurement(
        raster_scale_binding_receipts,
    )
    unp_dang = cursor_unpaired_dangling_end_is_not_host(
        raster_dangling_end_receipts,
    )
    st_conf = cursor_stale_or_conflicting_must_abstain(
        raster_stale_conflict_receipts,
    )
    typ_dw = cursor_typical_door_width_is_not_scale(
        raster_typical_door_width_receipts,
    )
    gen_fig = cursor_generic_figured_dimension_is_not_firm(
        raster_generic_figured_dimension_receipts,
    )
    l_corn = cursor_l_corner_or_endpoint_is_not_chain(
        raster_l_corner_endpoint_receipts,
    )
    two_wh = cursor_two_wall_host_is_ambiguous(
        raster_two_wall_host_receipts,
    )
    g_bar = cursor_graphic_scale_bar_is_not_page_scale(
        raster_graphic_scale_bar_receipts,
    )
    cid_lb = cursor_cid_decoded_label_is_not_firm(
        raster_cid_decoded_label_receipts,
    )
    der_vp = cursor_derived_viewport_is_not_firm(
        raster_derived_viewport_receipts,
    )
    non_rw = cursor_non_representative_wall_must_not_publish(
        raster_non_representative_wall_receipts,
    )
    ent_st = cursor_entity_status_disagreement_is_rejected(
        raster_entity_status_disagreement_receipts,
    )
    sh_gr = cursor_shadow_graph_is_not_firm(
        raster_shadow_graph_receipts,
    )
    rej_cr = cursor_rejected_crossing_is_not_chain(
        raster_rejected_crossing_receipts,
    )
    un_jnc = cursor_unresolved_junction_is_not_chain(
        raster_unresolved_junction_receipts,
    )
    def_ht = cursor_default_ceiling_height_is_not_firm(
        raster_default_ceiling_height_receipts,
    )
    jh_blk = cursor_jobhub_blocked_row_is_refused(
        raster_jobhub_blocked_row_receipts,
    )
    txt_fr = cursor_text_frame_is_not_a_discard(
        raster_text_frame_receipts,
    )
    xp_auth = cursor_cross_project_authority_is_rejected(
        raster_cross_project_authority_receipts,
    )
    st_sgn = cursor_stale_signed_receipt_is_not_authority(
        raster_stale_signed_receipts,
    )
    sil_id = cursor_silent_identity_conflict_must_abstain(
        raster_silent_identity_conflict_receipts,
    )
    op_uni = cursor_partial_opening_universe_is_not_count(
        raster_partial_opening_universe_receipts,
    )
    cm_rcp = cursor_commit_receipt_bypass_is_rejected(
        raster_commit_receipt_bypass_receipts,
    )
    nest_js = cursor_duplicated_nested_json_must_abstain(
        raster_duplicated_nested_json_receipts,
    )
    howb = cursor_hosted_opening_wall_binding_is_diagnostic(
        raster_hosted_opening_wall_binding_receipts,
    )
    rk_cor = cursor_ranking_corroborated_is_not_host(
        raster_ranking_corroborated_receipts,
    )
    def_28 = cursor_default_two_point_eight_is_not_firm(
        raster_default_two_point_eight_receipts,
    )
    w10_tk = cursor_w10_takeoff_eligible_stays_false(
        raster_w10_takeoff_eligible_receipts,
    )
    op_knd = cursor_unproven_opening_kind_is_not_firm(
        raster_unproven_opening_kind_receipts,
    )
    sr_fac = cursor_unpublished_source_room_face_is_not_finish(
        raster_unpublished_source_room_face_receipts,
    )
    ms_hst = cursor_missing_host_is_not_opening(
        raster_missing_host_receipts,
    )
    un_frm = cursor_unproven_frame_is_not_opening(
        raster_unproven_frame_receipts,
    )
    el_frm = cursor_elevation_frame_area_is_not_firm(
        raster_elevation_frame_area_receipts,
    )
    dg_sub = cursor_diagnostic_substage_is_not_score(
        raster_diagnostic_substage_receipts,
    )
    rm_out = cursor_unpublished_room_outline_is_not_finish(
        raster_unpublished_room_outline_receipts,
    )
    as_edh = cursor_assumed_external_door_height_is_not_firm(
        raster_assumed_external_door_height_receipts,
    )
    cd_top = cursor_candidate_topology_is_not_firm(
        raster_candidate_topology_receipts,
    )
    fn_def = cursor_unpublished_finish_definition_is_not_occurrence(
        raster_unpublished_finish_definition_receipts,
    )
    in_sch = cursor_incomplete_schedule_is_not_count(
        raster_incomplete_schedule_receipts,
    )
    ud_rpk = cursor_undocumented_raked_pitch_is_not_firm(
        raster_undocumented_raked_pitch_receipts,
    )
    cl_ifr = cursor_ceiling_plan_without_independent_frame_is_not_firm(
        raster_ceiling_without_independent_frame_receipts,
    )
    fl_vod = cursor_fill_without_void_is_not_opening(
        raster_fill_without_void_receipts,
    )
    sch_ty = cursor_schedule_type_is_not_opening(
        raster_schedule_type_without_opening_receipts,
    )
    cs_reg = cursor_competing_cross_sheet_registration_is_not_firm(
        raster_competing_cross_sheet_registration_receipts,
    )
    wh_ord = cursor_unordered_width_height_is_not_two_axis(
        raster_unordered_width_height_receipts,
    )
    pl_flr = cursor_plain_floor_area_is_not_finish(
        raster_plain_floor_area_receipts,
    )
    w5_far = cursor_w5_floor_area_is_not_quantity(
        raster_w5_floor_area_receipts,
    )
    fg_are = cursor_figured_area_is_not_opening(
        raster_figured_area_receipts,
    )
    w10_dd = cursor_w10_deduction_authority_stays_false(
        raster_w10_deduction_authority_receipts,
    )
    w9_mut = cursor_w9_does_not_mutate_topology(
        raster_w9_topology_receipts,
    )
    w4_len = cursor_w4_length_is_not_quantity(
        raster_w4_length_receipts,
    )
    w4_thk = cursor_w4_thickness_is_not_authority(
        raster_w4_thickness_receipts,
    )
    fn_wal = cursor_finish_under_wall_is_not_finish(
        raster_finish_under_wall_receipts,
    )
    w10_ht = cursor_w10_height_is_not_quantity(
        raster_w10_height_receipts,
    )
    w10_opn = cursor_w10_openings_are_not_universe(
        raster_w10_openings_receipts,
    )
    ms_snp = cursor_multiple_snapshots_are_never_aliased(
        raster_multiple_snapshot_receipts,
    )
    w7_hst = cursor_w7_host_is_not_opening(
        raster_w7_host_receipts,
    )
    dp_wid = cursor_duplicate_wall_ids_must_abstain(
        raster_duplicate_wall_id_receipts,
    )
    ov_seg = cursor_overlapping_source_segments_must_abstain(
        raster_overlapping_source_segment_receipts,
    )
    vp_lvl = cursor_bare_viewport_or_level_is_not_distinct(
        raster_bare_viewport_level_receipts,
    )
    ph_ids = cursor_physical_identities_are_required(
        raster_physical_identities_receipts,
    )
    lg_def = cursor_legacy_default_is_not_firm(
        raster_legacy_default_receipts,
    )
    sc_uni = cursor_scale_binding_universe_must_be_complete(
        raster_scale_binding_universe_receipts,
    )
    df_col = cursor_default_collector_keeps_behavior(
        raster_default_collector_receipts,
    )
    hs_bdy = cursor_historical_bodies_are_retained(
        raster_historical_body_receipts,
    )
    pb_cnt = cursor_published_count_is_not_new_recovery(
        raster_published_count_receipts,
    )
    ap_are = cursor_append_only_area_is_not_new_count(
        raster_append_only_area_receipts,
    )
    nf_pg = cursor_non_floor_plan_page_is_not_recovery(
        raster_non_floor_plan_page_receipts,
    )
    nw_tot = cursor_published_net_wall_is_not_new_recovery(
        raster_published_net_wall_receipts,
    )
    sh_spn = cursor_shadow_hosted_span_is_not_firm(
        raster_shadow_hosted_span_receipts,
    )
    un_opn = cursor_unsupported_opening_area_is_not_recovery(
        raster_unsupported_opening_area_receipts,
    )
    he_fnd = cursor_hosted_opening_evidence_found_is_not_firm(
        raster_hosted_evidence_found_receipts,
    )
    he_abs = cursor_hosted_opening_evidence_abstained_is_not_firm(
        raster_hosted_evidence_abstained_receipts,
    )
    op_shd = cursor_opening_provenance_shadow_is_not_firm(
        raster_opening_provenance_shadow_receipts,
    )
    od_rdy = cursor_opening_deduction_readiness_is_not_firm(
        raster_opening_deduction_readiness_receipts,
    )
    nw_unw = cursor_unwired_wall_net_area_is_not_firm(
        raster_unwired_wall_net_area_receipts,
    )
    skip = bool(
        registrar.get("skip_wall_bounded_unique_mark_registrar")
        or cross_view.get("matched_open_plan_section")
        or cross_view.get("matched_title_strip")
        or geo_names.get("skip_unique_bind")
        or competing_named.get("skip_unique_bind")
        or (cover_numbers_supplied and cover.get("skip_half_cover_unique_bind"))
    )
    return {
        "skip_unique_bind": skip,
        "skip_wall_bounded_unique_mark_registrar": bool(
            registrar.get("skip_wall_bounded_unique_mark_registrar")
        ),
        "skip_unique_cross_view_bind": bool(cross_view.get("skip_unique_cross_view_bind")),
        "skip_half_cover_unique_bind": bool(cover.get("skip_half_cover_unique_bind")),
        "skip_register_rcp_with_target_box": True,
        "overlap_gate_allowed": bool(cover.get("overlap_gate_allowed")),
        "min_parent_cover": 0.95,
        "min_box_cover": 0.15,
        "tgt_in_floor_unique_bind_forbidden": True,
        "target_box_used_as_room_polygon": False,
        "use_floor_in_tgt_only": True,
        "unique_floor_mark_bind_allowed": False,
        "room_polygon_pdf_pts": polygon.get("room_polygon_pdf_pts"),
        "matched_open_plan_section": bool(cross_view.get("matched_open_plan_section")),
        "matched_title_strip": bool(cross_view.get("matched_title_strip")),
        "section_label_tokens": merged_section_tokens,
        "names_inside_parent": list(geo_names.get("names_inside_parent") or ()),
        "physical_room_id_not_used": True,
        "matched_named_label": bool(competing_named.get("matched_named_label")),
        "competing_sheet_codes_in_box": list(
            competing_named.get("competing_sheet_codes_in_box") or ()
        ),
        "competing_codes": list(registrar.get("competing_codes") or ()),
        "exactly_one_open_plan_section_in_figured_box": bool(
            extent.get("exactly_one_open_plan_section_in_figured_box")
        ),
        "proposed_is_the_section_in_box": bool(
            extent.get("proposed_is_the_section_in_box")
        ),
        "use_corroborated_figured_area_as_section": bool(
            extent.get("proposed_is_the_section_in_box")
        ),
        "parent_section_count": int(extent.get("parent_section_count") or 0),
        "use_figured_box_as_room_polygon": False,
        "issue_section_quantity_from_hatch": bool(
            hatch_qty.get("issue_section_quantity_from_hatch")
        ),
        "independent_section_quantity_allowed": bool(
            hatch_qty.get("independent_section_quantity_allowed")
        ),
        "hatch_ticks_cannot_issue_section_quantity": True,
        "white_fill_is_wall": bool(white_fill.get("white_fill_is_wall")),
        "white_fill_is_hatch": bool(white_fill.get("white_fill_is_hatch")),
        "white_fill_used_as_room_polygon": bool(
            white_fill.get("white_fill_used_as_room_polygon")
        ),
        "plan_sheet_mm_dimension_tokens": list(
            mm_tokens.get("plan_sheet_mm_dimension_tokens") or ()
        ),
        "same_native_block_dimension_tokens": list(
            same_block.get("plan_sheet_mm_dimension_tokens") or ()
        ),
        "paired_section_box": False,
        "scale_authority": False,
        "mm_tokens_are_not_scale_or_section_box": True,
        "same_block_tokens_are_not_section_area": True,
        "false_internal_wall_assumption_faces": list(
            false_walls.get("false_internal_wall_assumption_faces") or ()
        ),
        "implies_partition_wall": False,
        "wall_authority": False,
        "false_internal_wall_assumption_is_not_a_wall": True,
        "section_transition_gaps_pdf_pts": list(
            transition_gaps.get("section_transition_gaps_pdf_pts") or ()
        ),
        "splits_parent_room": False,
        "section_transition_gap_is_not_a_wall": True,
        "label_parent_box_pages": list(
            label_parent.get("label_parent_box_pages") or ()
        ),
        "parent_box_is_wall": False,
        "parent_box_used_as_room_polygon": False,
        "section_polygon_invented": False,
        "same_native_block_label_code_pairs": list(
            label_code_pairs.get("same_native_block_label_code_pairs") or ()
        ),
        "unique_pair": False,
        "unique_section_finish": False,
        "same_block_label_code_is_not_unique_bind": True,
        "annotation_thin_runs_pdf_pts": list(
            annotation_runs.get("annotation_thin_runs_pdf_pts") or ()
        ),
        "annotation_thin_run_is_not_a_wall": True,
        "overlapping_raster_tile_faces_pdf_pts": list(
            overlap_tiles.get("overlapping_raster_tile_faces_pdf_pts") or ()
        ),
        "overlapping_raster_tiles_are_not_merged_walls": True,
        "merged": False,
        "silent_merge": False,
        "native_vector_overlay_pdf_pts": list(
            native_overlay.get("native_vector_overlay_pdf_pts") or ()
        ),
        "native_vector_overlay_wins_over_raster": True,
        "raster_background_filled": False,
        "kind_authorized": False,
        "raster_vector_registration_receipts": list(
            registration.get("raster_vector_registration_receipts") or ()
        ),
        "raster_vector_registration_is_not_scale_or_bind": True,
        "page_scale_calibration": False,
        "internal_raster_wall_segments_pdf_pts": list(
            internals.get("internal_raster_wall_segments_pdf_pts") or ()
        ),
        "internal_raster_segments_are_not_walls": True,
        "raster_t_junctions_pdf_pts": list(
            t_junctions.get("raster_t_junctions_pdf_pts") or ()
        ),
        "raster_t_junctions_are_not_walls": True,
        "raster_corner_junctions_pdf_pts": list(
            corner_junctions.get("raster_corner_junctions_pdf_pts") or ()
        ),
        "raster_corner_junctions_are_not_walls": True,
        "raster_thickness_steps_pt": list(
            thickness_steps.get("raster_thickness_steps_pt") or ()
        ),
        "raster_thickness_steps_are_not_wall_authority": True,
        "double_line_vs_drafting_faces_pdf_pts": list(
            drafting_faces.get("double_line_vs_drafting_faces_pdf_pts") or ()
        ),
        "double_line_drafting_is_not_wall_authority": True,
        "isolated_raster_piers_pdf_pts": list(
            isolated_piers.get("isolated_raster_piers_pdf_pts") or ()
        ),
        "isolated_raster_piers_are_not_walls": True,
        "angled_raster_boundaries_pdf_pts": list(
            angled_faces.get("angled_raster_boundaries_pdf_pts") or ()
        ),
        "angled_raster_boundaries_are_not_walls": True,
        "orthogonalised": False,
        "competing_raster_perimeter_clusters": list(
            competing_perimeters.get("competing_raster_perimeter_clusters") or ()
        ),
        "competing_raster_perimeters_are_not_a_selection": True,
        "raster_coverage_discontinuities_pdf_pts": list(
            discontinuities.get("raster_coverage_discontinuities_pdf_pts") or ()
        ),
        "raster_coverage_discontinuities_are_not_walls": True,
        "unresolved_raster_wall_segment_receipts": list(
            unresolved_receipts.get("unresolved_raster_wall_segment_receipts") or ()
        ),
        "unresolved_raster_segment_receipts_are_not_walls": True,
        "raster_doorway_interruptions_pdf_pts": list(
            doorway_interruptions.get("raster_doorway_interruptions_pdf_pts") or ()
        ),
        "raster_doorway_interruptions_are_topology_only": True,
        "raster_window_frame_linework_pdf_pts": list(
            window_frames.get("raster_window_frame_linework_pdf_pts") or ()
        ),
        "raster_window_frames_are_not_walls": True,
        "raster_door_leaf_or_swing_pdf_pts": list(
            swing_leaves.get("raster_door_leaf_or_swing_pdf_pts") or ()
        ),
        "raster_door_leaves_are_not_walls": True,
        "raster_slider_tracks_pdf_pts": list(
            slider_tracks.get("raster_slider_tracks_pdf_pts") or ()
        ),
        "raster_slider_tracks_are_not_walls": True,
        "raster_damaged_ink_pdf_pts": list(
            damaged_ink.get("raster_damaged_ink_pdf_pts") or ()
        ),
        "raster_damaged_ink_is_not_an_opening": True,
        "raster_shared_pier_adjacent_openings_pdf_pts": list(
            shared_openings.get("raster_shared_pier_adjacent_openings_pdf_pts")
            or ()
        ),
        "shared_pier_adjacent_openings_are_not_merged": True,
        "raster_topology_only_doorway_closures_pdf_pts": list(
            doorway_closures.get("raster_topology_only_doorway_closures_pdf_pts")
            or ()
        ),
        "raster_doorway_closures_are_topology_only": True,
        "raster_room_perimeter_gaps_pdf_pts": list(
            room_perimeter_gaps.get("raster_room_perimeter_gaps_pdf_pts") or ()
        ),
        "raster_room_perimeter_gaps_are_not_walls": True,
        "raster_styles_retained": list(
            retained_styles.get("raster_styles_retained") or ()
        ),
        "raster_styles_are_retained_not_merged": True,
        "section_registration_handoffs": list(
            section_registration.get("section_registration_handoffs") or ()
        ),
        "section_registration_is_not_scale_or_bind": True,
        "max_inside_face_candidates": list(
            max_inside_face.get("max_inside_face_candidates") or ()
        ),
        "max_inside_face_is_not_section_or_bind": True,
        "raster_wall_band_faces_pdf_pts": list(
            wall_band_faces.get("raster_wall_band_faces_pdf_pts") or ()
        ),
        "wall_band_faces_are_not_wall_authority": True,
        "wall_vs_annotation_receipts": list(
            wall_vs_annotation.get("wall_vs_annotation_receipts") or ()
        ),
        "wall_vs_annotation_is_not_thickness_authority": True,
        "raster_short_returns_pdf_pts": list(
            short_returns.get("raster_short_returns_pdf_pts") or ()
        ),
        "short_returns_are_not_walls": True,
        "raster_interrupted_faces_pdf_pts": list(
            interrupted_faces.get("raster_interrupted_faces_pdf_pts") or ()
        ),
        "interrupted_faces_are_not_connectors": True,
        "raster_genuine_wall_gaps_pdf_pts": list(
            genuine_gaps.get("raster_genuine_wall_gaps_pdf_pts") or ()
        ),
        "genuine_wall_gaps_are_not_bind_or_openings": True,
        "raster_budget_receipts": list(
            raster_budget.get("raster_budget_receipts") or ()
        ),
        "raster_budget_is_not_unique_bind": True,
        "protected_quantity_retention_receipts": list(
            protected_retention.get("protected_quantity_retention_receipts") or ()
        ),
        "protected_quantities_are_retained": True,
        "raster_max_handoff_receipts": list(
            max_handoff.get("raster_max_handoff_receipts") or ()
        ),
        "raster_handoff_is_not_a_merge": True,
        "merge_authorized": False,
        "raster_colour_receipts": list(
            raster_colour.get("raster_colour_receipts") or ()
        ),
        "raster_colour_is_not_finish_authority": True,
        "raster_snap_receipts": list(
            raster_snap.get("raster_snap_receipts") or ()
        ),
        "source_snap_is_not_a_join": True,
        "raster_non_wall_loop_receipts": list(
            non_wall_loops.get("raster_non_wall_loop_receipts") or ()
        ),
        "non_wall_enclosed_loops_are_not_walls": True,
        "raster_one_hop_receipts": list(
            one_hop.get("raster_one_hop_receipts") or ()
        ),
        "one_hop_connectivity_is_not_wall_authority": True,
        "raster_ranking_receipts": list(
            ranking.get("raster_ranking_receipts") or ()
        ),
        "evidence_ranking_is_not_wall_authority": True,
        "raster_opening_host_receipts": list(
            hosts.get("raster_opening_host_receipts") or ()
        ),
        "opening_host_candidates_are_ambiguous": True,
        "ambiguous_host": True,
        "hosted_opening_authorized": False,
        "raster_assumed_receipts": list(
            assumed.get("raster_assumed_receipts") or ()
        ),
        "assumed_or_empty_detector_is_not_firm": True,
        "raster_title_block_scale_receipts": list(
            title_scale.get("raster_title_block_scale_receipts") or ()
        ),
        "title_block_scale_is_not_page_scale": True,
        "raster_competing_scale_receipts": list(
            competing_scale.get("raster_competing_scale_receipts") or ()
        ),
        "competing_scale_resolver_is_not_authority": True,
        "raster_hosted_opening_receipts": list(
            hosted.get("raster_hosted_opening_receipts") or ()
        ),
        "hosted_opening_geometry_is_diagnostic": True,
        "diagnostic_only": True,
        "unwired": True,
        "raster_canonical_translation_receipts": list(
            translation.get("raster_canonical_translation_receipts") or ()
        ),
        "canonical_translation_is_not_takeoff": True,
        "takeoff_eligible": False,
        "deduction_authority": False,
        "raster_gold_receipts": list(gold.get("raster_gold_receipts") or ()),
        "gold_or_expected_is_not_authority": True,
        "prediction_input": False,
        "raster_tie_break_receipts": list(
            tie.get("raster_tie_break_receipts") or ()
        ),
        "tie_break_is_not_authority": True,
        "raster_wall_candidate_status_receipts": list(
            status.get("raster_wall_candidate_status_receipts") or ()
        ),
        "wall_candidate_status_is_not_existence": True,
        "existence_authority": False,
        "raster_filename_receipts": list(
            filename.get("raster_filename_receipts") or ()
        ),
        "filename_or_project_name_is_not_prediction": True,
        "raster_detection_receipts": list(
            detection.get("raster_detection_receipts") or ()
        ),
        "detection_is_not_measurement_authority": True,
        "raster_ai_output_receipts": list(
            ai.get("raster_ai_output_receipts") or ()
        ),
        "ai_output_is_not_firm": True,
        "raster_abstain_receipts": list(
            abstain.get("raster_abstain_receipts") or ()
        ),
        "unknown_or_ambiguous_must_abstain": True,
        "raster_room_face_receipts": list(
            faces.get("raster_room_face_receipts") or ()
        ),
        "room_face_candidates_are_not_walls": True,
        "raster_shadow_topology_receipts": list(
            shadow.get("raster_shadow_topology_receipts") or ()
        ),
        "new_topology_stays_in_shadow": True,
        "raster_second_vocabulary_receipts": list(
            vocab.get("raster_second_vocabulary_receipts") or ()
        ),
        "second_vocabulary_is_not_authority": True,
        "raster_retained_candidate_receipts": list(
            retain.get("raster_retained_candidate_receipts") or ()
        ),
        "retain_all_plausible_candidates": True,
        "raster_second_schema_receipts": list(
            schema.get("raster_second_schema_receipts") or ()
        ),
        "second_quantity_schema_is_not_authority": True,
        "raster_evidence_contract_receipts": list(
            contract.get("raster_evidence_contract_receipts") or ()
        ),
        "existing_evidence_contracts_are_required": True,
        "raster_second_graph_receipts": list(
            graph.get("raster_second_graph_receipts") or ()
        ),
        "second_canonical_graph_is_not_authority": True,
        "raster_source_identity_receipts": list(
            identity.get("raster_source_identity_receipts") or ()
        ),
        "source_identity_ownership_is_required": True,
        "raster_wall_over_opening_receipts": list(
            over.get("raster_wall_over_opening_receipts") or ()
        ),
        "authenticated_opening_is_not_full_height_void": True,
        "raster_primitive_provenance_receipts": list(
            provenance.get("raster_primitive_provenance_receipts") or ()
        ),
        "primitive_provenance_must_be_retained": True,
        "raster_endpoint_id_receipts": list(
            endpoint.get("raster_endpoint_id_receipts") or ()
        ),
        "endpoint_only_id_is_not_wall_identity": True,
        "raster_negative_retention_receipts": list(
            negative.get("raster_negative_retention_receipts") or ()
        ),
        "typed_negatives_do_not_delete_candidates": True,
        "raster_proximity_bind_receipts": list(
            proximity.get("raster_proximity_bind_receipts") or ()
        ),
        "proximity_or_envelope_bind_is_not_host": True,
        "raster_typical_default_receipts": list(
            typical.get("raster_typical_default_receipts") or ()
        ),
        "typical_or_default_is_not_scale_or_height": True,
        "raster_gap_arc_tag_receipts": list(
            gap_arc.get("raster_gap_arc_tag_receipts") or ()
        ),
        "gap_arc_or_tag_does_not_fabricate_opening": True,
        "raster_threshold_tune_receipts": list(
            tune.get("raster_threshold_tune_receipts") or ()
        ),
        "threshold_tuning_is_not_authority": True,
        "raster_commercial_row_receipts": list(
            commercial.get("raster_commercial_row_receipts") or ()
        ),
        "commercial_rows_stay_unpublished": True,
        "raster_live_prediction_receipts": list(
            live_pred.get("raster_live_prediction_receipts") or ()
        ),
        "live_predictions_stay_unchanged": True,
        "raster_furniture_loop_receipts": list(
            furniture.get("raster_furniture_loop_receipts") or ()
        ),
        "furniture_loops_are_not_walls": True,
        "raster_extract_pdf_receipts": list(
            extract_pdf.get("raster_extract_pdf_receipts") or ()
        ),
        "extract_from_pdf_is_not_raster_authority": True,
        "raster_table_role_receipts": list(
            table_role.get("raster_table_role_receipts") or ()
        ),
        "table_roles_are_not_walls": True,
        "raster_grid_role_receipts": list(
            grid_role.get("raster_grid_role_receipts") or ()
        ),
        "grid_roles_are_not_walls": True,
        "raster_glazing_role_receipts": list(
            glazing_role.get("raster_glazing_role_receipts") or ()
        ),
        "glazing_roles_are_not_walls": True,
        "raster_gap_width_receipts": list(
            gap_width.get("raster_gap_width_receipts") or ()
        ),
        "geometric_gap_width_is_not_authority": True,
        "raster_dimension_role_receipts": list(
            dim_role.get("raster_dimension_role_receipts") or ()
        ),
        "dimension_roles_are_not_walls": True,
        "raster_hatch_tick_receipts": list(
            hatch_auth.get("raster_hatch_tick_receipts") or ()
        ),
        "hatch_ticks_are_not_authority": True,
        "raster_count_area_default_receipts": list(
            count_area.get("raster_count_area_default_receipts") or ()
        ),
        "count_or_area_default_is_not_authority": True,
        "raster_one_number_callout_receipts": list(
            callout.get("raster_one_number_callout_receipts") or ()
        ),
        "one_number_callout_is_not_two_axis": True,
        "raster_user_approved_height_receipts": list(
            approved_ht.get("raster_user_approved_height_receipts") or ()
        ),
        "user_approved_assumed_height_is_not_firm": True,
        "raster_signed_output_receipts": list(
            signed_out.get("raster_signed_output_receipts") or ()
        ),
        "signed_output_bytes_stay_identical": True,
        "raster_truth_separation_receipts": list(
            truth_sep.get("raster_truth_separation_receipts") or ()
        ),
        "production_and_benchmark_stay_separated": True,
        "raster_unnamed_default_height_receipts": list(
            unnamed_ht.get("raster_unnamed_default_height_receipts") or ()
        ),
        "unnamed_default_height_is_not_firm": True,
        "raster_scorer_tolerance_receipts": list(
            scorer_tol.get("raster_scorer_tolerance_receipts") or ()
        ),
        "scorer_tolerance_is_not_authority": True,
        "raster_development_score_receipts": list(
            dev_score.get("raster_development_score_receipts") or ()
        ),
        "development_score_is_not_authority": True,
        "raster_benchmark_mapping_receipts": list(
            bench_map.get("raster_benchmark_mapping_receipts") or ()
        ),
        "benchmark_mapping_is_not_prediction": True,
        "raster_shared_segment_receipts": list(
            share_seg.get("raster_shared_segment_receipts") or ()
        ),
        "shared_source_segments_are_not_two_walls": True,
        "raster_length_discard_receipts": list(
            len_disc.get("raster_length_discard_receipts") or ()
        ),
        "length_is_not_a_discard_reason": True,
        "raster_owned_height_receipts": list(
            owned_ht.get("raster_owned_height_receipts") or ()
        ),
        "owned_height_evidence_is_required": True,
        "raster_one_sided_host_receipts": list(
            one_side.get("raster_one_sided_host_receipts") or ()
        ),
        "one_sided_adjacency_is_not_host": True,
        "raster_orientation_conflict_receipts": list(
            orient.get("raster_orientation_conflict_receipts") or ()
        ),
        "orientation_conflict_is_not_hosted_span": True,
        "raster_missing_jamb_receipts": list(
            miss_jamb.get("raster_missing_jamb_receipts") or ()
        ),
        "missing_jamb_is_not_hosted_span": True,
        "raster_invalid_centerline_receipts": list(
            inv_cent.get("raster_invalid_centerline_receipts") or ()
        ),
        "invalid_centerline_is_not_length": True,
        "raster_identity_mismatch_receipts": list(
            id_mis.get("raster_identity_mismatch_receipts") or ()
        ),
        "identity_mismatch_is_not_length": True,
        "raster_measurement_input_abstain_receipts": list(
            meas_abs.get("raster_measurement_input_abstain_receipts") or ()
        ),
        "measurement_input_abstain_is_not_length": True,
        "raster_physical_existence_atom_receipts": list(
            phys_ex.get("raster_physical_existence_atom_receipts") or ()
        ),
        "physical_existence_atom_is_required": True,
        "raster_tiny_loop_receipts": list(
            tiny_lp.get("raster_tiny_loop_receipts") or ()
        ),
        "tiny_or_untraceable_loop_is_not_room": True,
        "raster_unsafe_viewport_receipts": list(
            uns_vp.get("raster_unsafe_viewport_receipts") or ()
        ),
        "unsafe_viewport_is_not_topology": True,
        "raster_junction_review_receipts": list(
            junc_rv.get("raster_junction_review_receipts") or ()
        ),
        "junction_review_is_not_chain": True,
        "raster_dashed_layer_receipts": list(
            dash_ly.get("raster_dashed_layer_receipts") or ()
        ),
        "dashed_or_layer_metadata_is_not_discard": True,
        "raster_scale_binding_receipts": list(
            sc_bind.get("raster_scale_binding_receipts") or ()
        ),
        "scale_binding_requires_firm_measurement": True,
        "raster_dangling_end_receipts": list(
            unp_dang.get("raster_dangling_end_receipts") or ()
        ),
        "unpaired_dangling_end_is_not_host": True,
        "raster_stale_conflict_receipts": list(
            st_conf.get("raster_stale_conflict_receipts") or ()
        ),
        "stale_or_conflicting_must_abstain": True,
        "raster_typical_door_width_receipts": list(
            typ_dw.get("raster_typical_door_width_receipts") or ()
        ),
        "typical_door_width_is_not_scale": True,
        "raster_generic_figured_dimension_receipts": list(
            gen_fig.get("raster_generic_figured_dimension_receipts") or ()
        ),
        "generic_figured_dimension_is_not_firm": True,
        "raster_l_corner_endpoint_receipts": list(
            l_corn.get("raster_l_corner_endpoint_receipts") or ()
        ),
        "l_corner_or_endpoint_is_not_chain": True,
        "raster_two_wall_host_receipts": list(
            two_wh.get("raster_two_wall_host_receipts") or ()
        ),
        "two_wall_host_is_ambiguous": True,
        "raster_graphic_scale_bar_receipts": list(
            g_bar.get("raster_graphic_scale_bar_receipts") or ()
        ),
        "graphic_scale_bar_is_not_page_scale": True,
        "raster_cid_decoded_label_receipts": list(
            cid_lb.get("raster_cid_decoded_label_receipts") or ()
        ),
        "cid_decoded_label_is_not_firm": True,
        "raster_derived_viewport_receipts": list(
            der_vp.get("raster_derived_viewport_receipts") or ()
        ),
        "derived_viewport_is_not_firm": True,
        "raster_non_representative_wall_receipts": list(
            non_rw.get("raster_non_representative_wall_receipts") or ()
        ),
        "non_representative_wall_must_not_publish": True,
        "raster_entity_status_disagreement_receipts": list(
            ent_st.get("raster_entity_status_disagreement_receipts") or ()
        ),
        "entity_status_disagreement_is_rejected": True,
        "raster_shadow_graph_receipts": list(
            sh_gr.get("raster_shadow_graph_receipts") or ()
        ),
        "shadow_graph_is_not_firm": True,
        "raster_rejected_crossing_receipts": list(
            rej_cr.get("raster_rejected_crossing_receipts") or ()
        ),
        "rejected_crossing_is_not_chain": True,
        "raster_unresolved_junction_receipts": list(
            un_jnc.get("raster_unresolved_junction_receipts") or ()
        ),
        "unresolved_junction_is_not_chain": True,
        "raster_default_ceiling_height_receipts": list(
            def_ht.get("raster_default_ceiling_height_receipts") or ()
        ),
        "default_ceiling_height_is_not_firm": True,
        "raster_jobhub_blocked_row_receipts": list(
            jh_blk.get("raster_jobhub_blocked_row_receipts") or ()
        ),
        "jobhub_blocked_row_is_refused": True,
        "raster_text_frame_receipts": list(
            txt_fr.get("raster_text_frame_receipts") or ()
        ),
        "text_frame_is_not_a_discard": True,
        "raster_cross_project_authority_receipts": list(
            xp_auth.get("raster_cross_project_authority_receipts") or ()
        ),
        "cross_project_authority_is_rejected": True,
        "raster_stale_signed_receipts": list(
            st_sgn.get("raster_stale_signed_receipts") or ()
        ),
        "stale_signed_receipt_is_not_authority": True,
        "raster_silent_identity_conflict_receipts": list(
            sil_id.get("raster_silent_identity_conflict_receipts") or ()
        ),
        "silent_identity_conflict_must_abstain": True,
        "raster_partial_opening_universe_receipts": list(
            op_uni.get("raster_partial_opening_universe_receipts") or ()
        ),
        "partial_opening_universe_is_not_count": True,
        "raster_commit_receipt_bypass_receipts": list(
            cm_rcp.get("raster_commit_receipt_bypass_receipts") or ()
        ),
        "commit_receipt_bypass_is_rejected": True,
        "raster_duplicated_nested_json_receipts": list(
            nest_js.get("raster_duplicated_nested_json_receipts") or ()
        ),
        "duplicated_nested_json_must_abstain": True,
        "raster_hosted_opening_wall_binding_receipts": list(
            howb.get("raster_hosted_opening_wall_binding_receipts") or ()
        ),
        "hosted_opening_wall_binding_is_diagnostic": True,
        "raster_ranking_corroborated_receipts": list(
            rk_cor.get("raster_ranking_corroborated_receipts") or ()
        ),
        "ranking_corroborated_is_not_host": True,
        "raster_default_two_point_eight_receipts": list(
            def_28.get("raster_default_two_point_eight_receipts") or ()
        ),
        "default_two_point_eight_is_not_firm": True,
        "raster_w10_takeoff_eligible_receipts": list(
            w10_tk.get("raster_w10_takeoff_eligible_receipts") or ()
        ),
        "w10_takeoff_eligible_stays_false": True,
        "raster_unproven_opening_kind_receipts": list(
            op_knd.get("raster_unproven_opening_kind_receipts") or ()
        ),
        "unproven_opening_kind_is_not_firm": True,
        "raster_unpublished_source_room_face_receipts": list(
            sr_fac.get("raster_unpublished_source_room_face_receipts") or ()
        ),
        "unpublished_source_room_face_is_not_finish": True,
        "raster_missing_host_receipts": list(
            ms_hst.get("raster_missing_host_receipts") or ()
        ),
        "missing_host_is_not_opening": True,
        "raster_unproven_frame_receipts": list(
            un_frm.get("raster_unproven_frame_receipts") or ()
        ),
        "unproven_frame_is_not_opening": True,
        "raster_elevation_frame_area_receipts": list(
            el_frm.get("raster_elevation_frame_area_receipts") or ()
        ),
        "elevation_frame_area_is_not_firm": True,
        "raster_diagnostic_substage_receipts": list(
            dg_sub.get("raster_diagnostic_substage_receipts") or ()
        ),
        "diagnostic_substage_is_not_score": True,
        "raster_unpublished_room_outline_receipts": list(
            rm_out.get("raster_unpublished_room_outline_receipts") or ()
        ),
        "unpublished_room_outline_is_not_finish": True,
        "raster_assumed_external_door_height_receipts": list(
            as_edh.get("raster_assumed_external_door_height_receipts") or ()
        ),
        "assumed_external_door_height_is_not_firm": True,
        "raster_candidate_topology_receipts": list(
            cd_top.get("raster_candidate_topology_receipts") or ()
        ),
        "candidate_topology_is_not_firm": True,
        "raster_unpublished_finish_definition_receipts": list(
            fn_def.get("raster_unpublished_finish_definition_receipts") or ()
        ),
        "unpublished_finish_definition_is_not_occurrence": True,
        "raster_incomplete_schedule_receipts": list(
            in_sch.get("raster_incomplete_schedule_receipts") or ()
        ),
        "incomplete_schedule_is_not_count": True,
        "raster_undocumented_raked_pitch_receipts": list(
            ud_rpk.get("raster_undocumented_raked_pitch_receipts") or ()
        ),
        "undocumented_raked_pitch_is_not_firm": True,
        "raster_ceiling_without_independent_frame_receipts": list(
            cl_ifr.get("raster_ceiling_without_independent_frame_receipts") or ()
        ),
        "ceiling_plan_without_independent_frame_is_not_firm": True,
        "raster_fill_without_void_receipts": list(
            fl_vod.get("raster_fill_without_void_receipts") or ()
        ),
        "fill_without_void_is_not_opening": True,
        "raster_schedule_type_without_opening_receipts": list(
            sch_ty.get("raster_schedule_type_without_opening_receipts") or ()
        ),
        "schedule_type_is_not_opening": True,
        "raster_competing_cross_sheet_registration_receipts": list(
            cs_reg.get("raster_competing_cross_sheet_registration_receipts") or ()
        ),
        "competing_cross_sheet_registration_is_not_firm": True,
        "raster_unordered_width_height_receipts": list(
            wh_ord.get("raster_unordered_width_height_receipts") or ()
        ),
        "unordered_width_height_is_not_two_axis": True,
        "raster_plain_floor_area_receipts": list(
            pl_flr.get("raster_plain_floor_area_receipts") or ()
        ),
        "plain_floor_area_is_not_finish": True,
        "raster_w5_floor_area_receipts": list(
            w5_far.get("raster_w5_floor_area_receipts") or ()
        ),
        "w5_floor_area_is_not_quantity": True,
        "raster_figured_area_receipts": list(
            fg_are.get("raster_figured_area_receipts") or ()
        ),
        "figured_area_is_not_opening": True,
        "raster_w10_deduction_authority_receipts": list(
            w10_dd.get("raster_w10_deduction_authority_receipts") or ()
        ),
        "w10_deduction_authority_stays_false": True,
        "raster_w9_topology_receipts": list(
            w9_mut.get("raster_w9_topology_receipts") or ()
        ),
        "w9_does_not_mutate_topology": True,
        "raster_w4_length_receipts": list(
            w4_len.get("raster_w4_length_receipts") or ()
        ),
        "w4_length_is_not_quantity": True,
        "raster_w4_thickness_receipts": list(
            w4_thk.get("raster_w4_thickness_receipts") or ()
        ),
        "w4_thickness_is_not_authority": True,
        "raster_finish_under_wall_receipts": list(
            fn_wal.get("raster_finish_under_wall_receipts") or ()
        ),
        "finish_under_wall_is_not_finish": True,
        "raster_w10_height_receipts": list(
            w10_ht.get("raster_w10_height_receipts") or ()
        ),
        "w10_height_is_not_quantity": True,
        "raster_w10_openings_receipts": list(
            w10_opn.get("raster_w10_openings_receipts") or ()
        ),
        "w10_openings_are_not_universe": True,
        "raster_multiple_snapshot_receipts": list(
            ms_snp.get("raster_multiple_snapshot_receipts") or ()
        ),
        "multiple_snapshots_are_never_aliased": True,
        "raster_w7_host_receipts": list(
            w7_hst.get("raster_w7_host_receipts") or ()
        ),
        "w7_host_is_not_opening": True,
        "raster_duplicate_wall_id_receipts": list(
            dp_wid.get("raster_duplicate_wall_id_receipts") or ()
        ),
        "duplicate_wall_ids_must_abstain": True,
        "raster_overlapping_source_segment_receipts": list(
            ov_seg.get("raster_overlapping_source_segment_receipts") or ()
        ),
        "overlapping_source_segments_must_abstain": True,
        "raster_bare_viewport_level_receipts": list(
            vp_lvl.get("raster_bare_viewport_level_receipts") or ()
        ),
        "bare_viewport_or_level_is_not_distinct": True,
        "raster_physical_identities_receipts": list(
            ph_ids.get("raster_physical_identities_receipts") or ()
        ),
        "physical_identities_are_required": True,
        "raster_legacy_default_receipts": list(
            lg_def.get("raster_legacy_default_receipts") or ()
        ),
        "legacy_default_is_not_firm": True,
        "raster_scale_binding_universe_receipts": list(
            sc_uni.get("raster_scale_binding_universe_receipts") or ()
        ),
        "scale_binding_universe_must_be_complete": True,
        "raster_default_collector_receipts": list(
            df_col.get("raster_default_collector_receipts") or ()
        ),
        "default_collector_keeps_behavior": True,
        "raster_historical_body_receipts": list(
            hs_bdy.get("raster_historical_body_receipts") or ()
        ),
        "historical_bodies_are_retained": True,
        "raster_published_count_receipts": list(
            pb_cnt.get("raster_published_count_receipts") or ()
        ),
        "published_count_is_not_new_recovery": True,
        "raster_append_only_area_receipts": list(
            ap_are.get("raster_append_only_area_receipts") or ()
        ),
        "append_only_area_is_not_new_count": True,
        "raster_non_floor_plan_page_receipts": list(
            nf_pg.get("raster_non_floor_plan_page_receipts") or ()
        ),
        "non_floor_plan_page_is_not_recovery": True,
        "raster_published_net_wall_receipts": list(
            nw_tot.get("raster_published_net_wall_receipts") or ()
        ),
        "published_net_wall_is_not_new_recovery": True,
        "raster_shadow_hosted_span_receipts": list(
            sh_spn.get("raster_shadow_hosted_span_receipts") or ()
        ),
        "shadow_hosted_span_is_not_firm": True,
        "raster_unsupported_opening_area_receipts": list(
            un_opn.get("raster_unsupported_opening_area_receipts") or ()
        ),
        "unsupported_opening_area_is_not_recovery": True,
        "raster_hosted_evidence_found_receipts": list(
            he_fnd.get("raster_hosted_evidence_found_receipts") or ()
        ),
        "hosted_opening_evidence_found_is_not_firm": True,
        "raster_hosted_evidence_abstained_receipts": list(
            he_abs.get("raster_hosted_evidence_abstained_receipts") or ()
        ),
        "hosted_opening_evidence_abstained_is_not_firm": True,
        "raster_opening_provenance_shadow_receipts": list(
            op_shd.get("raster_opening_provenance_shadow_receipts") or ()
        ),
        "opening_provenance_shadow_is_not_firm": True,
        "raster_opening_deduction_readiness_receipts": list(
            od_rdy.get("raster_opening_deduction_readiness_receipts") or ()
        ),
        "opening_deduction_readiness_is_not_firm": True,
        "raster_unwired_wall_net_area_receipts": list(
            nw_unw.get("raster_unwired_wall_net_area_receipts") or ()
        ),
        "unwired_wall_net_area_is_not_firm": True,
        "page_scale_calibration": False,
        "scale_authority": False,
        "cu30_sidecar_is_not_unique_bind": True,
        "mutates_canonical_walls_openings_rooms": False,
        "height_authority": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_corroborated_figured_area_section_handoff(
    *,
    gate: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """AG consume after skip_unique_bind: figured area is a section, not a room.

    When the bind gate skipped unique-mark ownership AND the figured box
    contains exactly one parent-page open-plan section matching the proposed
    label, AntiGravity may issue an independently corroborated figured area
    as an open-plan SECTION quantity. Cursor still does not mint unique-mark
    correspondence, treat the box as a room polygon, or authorize FIRM.
    """
    payload = gate if isinstance(gate, Mapping) else {}
    skip = bool(payload.get("skip_unique_bind"))
    as_section = bool(
        payload.get("use_corroborated_figured_area_as_section")
        or payload.get("proposed_is_the_section_in_box")
    )
    reason = "unique_bind_not_skipped"
    if skip and as_section:
        reason = "figured_box_contains_exactly_one_parent_open_plan_section"
    elif skip:
        reason = "skip_unique_bind_without_single_section_extent"
    return {
        "skip_unique_bind": skip,
        "use_corroborated_figured_area_as_section": bool(skip and as_section),
        "proposed_is_the_section_in_box": bool(payload.get("proposed_is_the_section_in_box")),
        "issue_section_quantity_from_corroborated_figured_area": bool(skip and as_section),
        "scope_kind": (
            "open_plan_section"
            if skip and as_section
            else ("abstain" if skip else "exclusive_room_candidate")
        ),
        "mint_unique_mark_correspondence": False,
        "use_figured_box_as_room_polygon": False,
        "issue_section_quantity_from_hatch": False,
        "unique_floor_mark_bind_allowed": False,
        "drop_occurrence_after_skip": False,
        "plan_sheet_mm_dimension_tokens": list(
            payload.get("plan_sheet_mm_dimension_tokens") or ()
        ),
        "same_native_block_dimension_tokens": list(
            payload.get("same_native_block_dimension_tokens") or ()
        ),
        "paired_section_box": False,
        "scale_authority": False,
        "same_block_tokens_are_not_section_area": True,
        "false_internal_wall_assumption_faces": list(
            payload.get("false_internal_wall_assumption_faces") or ()
        ),
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "wall_authority": False,
        "section_transition_gaps_pdf_pts": list(
            payload.get("section_transition_gaps_pdf_pts") or ()
        ),
        "label_parent_box_pages": list(
            payload.get("label_parent_box_pages") or ()
        ),
        "parent_box_is_wall": False,
        "parent_box_used_as_room_polygon": False,
        "section_polygon_invented": False,
        "same_native_block_label_code_pairs": list(
            payload.get("same_native_block_label_code_pairs") or ()
        ),
        "unique_pair": False,
        "unique_section_finish": False,
        "annotation_thin_runs_pdf_pts": list(
            payload.get("annotation_thin_runs_pdf_pts") or ()
        ),
        "overlapping_raster_tile_faces_pdf_pts": list(
            payload.get("overlapping_raster_tile_faces_pdf_pts") or ()
        ),
        "merged": False,
        "silent_merge": False,
        "native_vector_overlay_pdf_pts": list(
            payload.get("native_vector_overlay_pdf_pts") or ()
        ),
        "raster_background_filled": False,
        "kind_authorized": False,
        "raster_vector_registration_receipts": list(
            payload.get("raster_vector_registration_receipts") or ()
        ),
        "page_scale_calibration": False,
        "internal_raster_wall_segments_pdf_pts": list(
            payload.get("internal_raster_wall_segments_pdf_pts") or ()
        ),
        "raster_t_junctions_pdf_pts": list(
            payload.get("raster_t_junctions_pdf_pts") or ()
        ),
        "raster_corner_junctions_pdf_pts": list(
            payload.get("raster_corner_junctions_pdf_pts") or ()
        ),
        "raster_thickness_steps_pt": list(
            payload.get("raster_thickness_steps_pt") or ()
        ),
        "double_line_vs_drafting_faces_pdf_pts": list(
            payload.get("double_line_vs_drafting_faces_pdf_pts") or ()
        ),
        "isolated_raster_piers_pdf_pts": list(
            payload.get("isolated_raster_piers_pdf_pts") or ()
        ),
        "angled_raster_boundaries_pdf_pts": list(
            payload.get("angled_raster_boundaries_pdf_pts") or ()
        ),
        "competing_raster_perimeter_clusters": list(
            payload.get("competing_raster_perimeter_clusters") or ()
        ),
        "raster_coverage_discontinuities_pdf_pts": list(
            payload.get("raster_coverage_discontinuities_pdf_pts") or ()
        ),
        "unresolved_raster_wall_segment_receipts": list(
            payload.get("unresolved_raster_wall_segment_receipts") or ()
        ),
        "raster_doorway_interruptions_pdf_pts": list(
            payload.get("raster_doorway_interruptions_pdf_pts") or ()
        ),
        "raster_window_frame_linework_pdf_pts": list(
            payload.get("raster_window_frame_linework_pdf_pts") or ()
        ),
        "raster_door_leaf_or_swing_pdf_pts": list(
            payload.get("raster_door_leaf_or_swing_pdf_pts") or ()
        ),
        "raster_slider_tracks_pdf_pts": list(
            payload.get("raster_slider_tracks_pdf_pts") or ()
        ),
        "raster_damaged_ink_pdf_pts": list(
            payload.get("raster_damaged_ink_pdf_pts") or ()
        ),
        "raster_shared_pier_adjacent_openings_pdf_pts": list(
            payload.get("raster_shared_pier_adjacent_openings_pdf_pts") or ()
        ),
        "raster_topology_only_doorway_closures_pdf_pts": list(
            payload.get("raster_topology_only_doorway_closures_pdf_pts") or ()
        ),
        "raster_room_perimeter_gaps_pdf_pts": list(
            payload.get("raster_room_perimeter_gaps_pdf_pts") or ()
        ),
        "raster_styles_retained": list(
            payload.get("raster_styles_retained") or ()
        ),
        "section_registration_handoffs": list(
            payload.get("section_registration_handoffs") or ()
        ),
        "max_inside_face_candidates": list(
            payload.get("max_inside_face_candidates") or ()
        ),
        "raster_wall_band_faces_pdf_pts": list(
            payload.get("raster_wall_band_faces_pdf_pts") or ()
        ),
        "wall_vs_annotation_receipts": list(
            payload.get("wall_vs_annotation_receipts") or ()
        ),
        "raster_short_returns_pdf_pts": list(
            payload.get("raster_short_returns_pdf_pts") or ()
        ),
        "raster_interrupted_faces_pdf_pts": list(
            payload.get("raster_interrupted_faces_pdf_pts") or ()
        ),
        "raster_genuine_wall_gaps_pdf_pts": list(
            payload.get("raster_genuine_wall_gaps_pdf_pts") or ()
        ),
        "raster_budget_receipts": list(
            payload.get("raster_budget_receipts") or ()
        ),
        "protected_quantity_retention_receipts": list(
            payload.get("protected_quantity_retention_receipts") or ()
        ),
        "raster_max_handoff_receipts": list(
            payload.get("raster_max_handoff_receipts") or ()
        ),
        "raster_colour_receipts": list(
            payload.get("raster_colour_receipts") or ()
        ),
        "raster_snap_receipts": list(
            payload.get("raster_snap_receipts") or ()
        ),
        "raster_non_wall_loop_receipts": list(
            payload.get("raster_non_wall_loop_receipts") or ()
        ),
        "raster_one_hop_receipts": list(
            payload.get("raster_one_hop_receipts") or ()
        ),
        "raster_ranking_receipts": list(
            payload.get("raster_ranking_receipts") or ()
        ),
        "raster_opening_host_receipts": list(
            payload.get("raster_opening_host_receipts") or ()
        ),
        "raster_assumed_receipts": list(
            payload.get("raster_assumed_receipts") or ()
        ),
        "raster_title_block_scale_receipts": list(
            payload.get("raster_title_block_scale_receipts") or ()
        ),
        "raster_competing_scale_receipts": list(
            payload.get("raster_competing_scale_receipts") or ()
        ),
        "raster_hosted_opening_receipts": list(
            payload.get("raster_hosted_opening_receipts") or ()
        ),
        "raster_canonical_translation_receipts": list(
            payload.get("raster_canonical_translation_receipts") or ()
        ),
        "raster_gold_receipts": list(
            payload.get("raster_gold_receipts") or ()
        ),
        "raster_tie_break_receipts": list(
            payload.get("raster_tie_break_receipts") or ()
        ),
        "raster_wall_candidate_status_receipts": list(
            payload.get("raster_wall_candidate_status_receipts") or ()
        ),
        "raster_filename_receipts": list(
            payload.get("raster_filename_receipts") or ()
        ),
        "raster_detection_receipts": list(
            payload.get("raster_detection_receipts") or ()
        ),
        "raster_ai_output_receipts": list(
            payload.get("raster_ai_output_receipts") or ()
        ),
        "raster_abstain_receipts": list(
            payload.get("raster_abstain_receipts") or ()
        ),
        "raster_room_face_receipts": list(
            payload.get("raster_room_face_receipts") or ()
        ),
        "raster_shadow_topology_receipts": list(
            payload.get("raster_shadow_topology_receipts") or ()
        ),
        "raster_second_vocabulary_receipts": list(
            payload.get("raster_second_vocabulary_receipts") or ()
        ),
        "raster_retained_candidate_receipts": list(
            payload.get("raster_retained_candidate_receipts") or ()
        ),
        "raster_second_schema_receipts": list(
            payload.get("raster_second_schema_receipts") or ()
        ),
        "raster_evidence_contract_receipts": list(
            payload.get("raster_evidence_contract_receipts") or ()
        ),
        "raster_second_graph_receipts": list(
            payload.get("raster_second_graph_receipts") or ()
        ),
        "raster_source_identity_receipts": list(
            payload.get("raster_source_identity_receipts") or ()
        ),
        "raster_wall_over_opening_receipts": list(
            payload.get("raster_wall_over_opening_receipts") or ()
        ),
        "raster_primitive_provenance_receipts": list(
            payload.get("raster_primitive_provenance_receipts") or ()
        ),
        "raster_endpoint_id_receipts": list(
            payload.get("raster_endpoint_id_receipts") or ()
        ),
        "raster_negative_retention_receipts": list(
            payload.get("raster_negative_retention_receipts") or ()
        ),
        "raster_proximity_bind_receipts": list(
            payload.get("raster_proximity_bind_receipts") or ()
        ),
        "raster_typical_default_receipts": list(
            payload.get("raster_typical_default_receipts") or ()
        ),
        "raster_gap_arc_tag_receipts": list(
            payload.get("raster_gap_arc_tag_receipts") or ()
        ),
        "raster_threshold_tune_receipts": list(
            payload.get("raster_threshold_tune_receipts") or ()
        ),
        "raster_commercial_row_receipts": list(
            payload.get("raster_commercial_row_receipts") or ()
        ),
        "raster_live_prediction_receipts": list(
            payload.get("raster_live_prediction_receipts") or ()
        ),
        "raster_furniture_loop_receipts": list(
            payload.get("raster_furniture_loop_receipts") or ()
        ),
        "raster_extract_pdf_receipts": list(
            payload.get("raster_extract_pdf_receipts") or ()
        ),
        "raster_table_role_receipts": list(
            payload.get("raster_table_role_receipts") or ()
        ),
        "raster_grid_role_receipts": list(
            payload.get("raster_grid_role_receipts") or ()
        ),
        "raster_glazing_role_receipts": list(
            payload.get("raster_glazing_role_receipts") or ()
        ),
        "raster_gap_width_receipts": list(
            payload.get("raster_gap_width_receipts") or ()
        ),
        "raster_dimension_role_receipts": list(
            payload.get("raster_dimension_role_receipts") or ()
        ),
        "raster_hatch_tick_receipts": list(
            payload.get("raster_hatch_tick_receipts") or ()
        ),
        "raster_count_area_default_receipts": list(
            payload.get("raster_count_area_default_receipts") or ()
        ),
        "raster_one_number_callout_receipts": list(
            payload.get("raster_one_number_callout_receipts") or ()
        ),
        "raster_user_approved_height_receipts": list(
            payload.get("raster_user_approved_height_receipts") or ()
        ),
        "raster_signed_output_receipts": list(
            payload.get("raster_signed_output_receipts") or ()
        ),
        "raster_truth_separation_receipts": list(
            payload.get("raster_truth_separation_receipts") or ()
        ),
        "raster_unnamed_default_height_receipts": list(
            payload.get("raster_unnamed_default_height_receipts") or ()
        ),
        "raster_scorer_tolerance_receipts": list(
            payload.get("raster_scorer_tolerance_receipts") or ()
        ),
        "raster_development_score_receipts": list(
            payload.get("raster_development_score_receipts") or ()
        ),
        "raster_benchmark_mapping_receipts": list(
            payload.get("raster_benchmark_mapping_receipts") or ()
        ),
        "raster_shared_segment_receipts": list(
            payload.get("raster_shared_segment_receipts") or ()
        ),
        "raster_length_discard_receipts": list(
            payload.get("raster_length_discard_receipts") or ()
        ),
        "raster_owned_height_receipts": list(
            payload.get("raster_owned_height_receipts") or ()
        ),
        "raster_one_sided_host_receipts": list(
            payload.get("raster_one_sided_host_receipts") or ()
        ),
        "raster_orientation_conflict_receipts": list(
            payload.get("raster_orientation_conflict_receipts") or ()
        ),
        "raster_missing_jamb_receipts": list(
            payload.get("raster_missing_jamb_receipts") or ()
        ),
        "raster_invalid_centerline_receipts": list(
            payload.get("raster_invalid_centerline_receipts") or ()
        ),
        "raster_identity_mismatch_receipts": list(
            payload.get("raster_identity_mismatch_receipts") or ()
        ),
        "raster_measurement_input_abstain_receipts": list(
            payload.get("raster_measurement_input_abstain_receipts") or ()
        ),
        "raster_physical_existence_atom_receipts": list(
            payload.get("raster_physical_existence_atom_receipts") or ()
        ),
        "raster_tiny_loop_receipts": list(
            payload.get("raster_tiny_loop_receipts") or ()
        ),
        "raster_unsafe_viewport_receipts": list(
            payload.get("raster_unsafe_viewport_receipts") or ()
        ),
        "raster_junction_review_receipts": list(
            payload.get("raster_junction_review_receipts") or ()
        ),
        "raster_dashed_layer_receipts": list(
            payload.get("raster_dashed_layer_receipts") or ()
        ),
        "raster_scale_binding_receipts": list(
            payload.get("raster_scale_binding_receipts") or ()
        ),
        "raster_dangling_end_receipts": list(
            payload.get("raster_dangling_end_receipts") or ()
        ),
        "raster_stale_conflict_receipts": list(
            payload.get("raster_stale_conflict_receipts") or ()
        ),
        "raster_typical_door_width_receipts": list(
            payload.get("raster_typical_door_width_receipts") or ()
        ),
        "raster_generic_figured_dimension_receipts": list(
            payload.get("raster_generic_figured_dimension_receipts") or ()
        ),
        "raster_l_corner_endpoint_receipts": list(
            payload.get("raster_l_corner_endpoint_receipts") or ()
        ),
        "raster_two_wall_host_receipts": list(
            payload.get("raster_two_wall_host_receipts") or ()
        ),
        "raster_graphic_scale_bar_receipts": list(
            payload.get("raster_graphic_scale_bar_receipts") or ()
        ),
        "raster_cid_decoded_label_receipts": list(
            payload.get("raster_cid_decoded_label_receipts") or ()
        ),
        "raster_derived_viewport_receipts": list(
            payload.get("raster_derived_viewport_receipts") or ()
        ),
        "raster_non_representative_wall_receipts": list(
            payload.get("raster_non_representative_wall_receipts") or ()
        ),
        "raster_entity_status_disagreement_receipts": list(
            payload.get("raster_entity_status_disagreement_receipts") or ()
        ),
        "raster_shadow_graph_receipts": list(
            payload.get("raster_shadow_graph_receipts") or ()
        ),
        "raster_rejected_crossing_receipts": list(
            payload.get("raster_rejected_crossing_receipts") or ()
        ),
        "raster_unresolved_junction_receipts": list(
            payload.get("raster_unresolved_junction_receipts") or ()
        ),
        "raster_default_ceiling_height_receipts": list(
            payload.get("raster_default_ceiling_height_receipts") or ()
        ),
        "raster_jobhub_blocked_row_receipts": list(
            payload.get("raster_jobhub_blocked_row_receipts") or ()
        ),
        "raster_text_frame_receipts": list(
            payload.get("raster_text_frame_receipts") or ()
        ),
        "raster_cross_project_authority_receipts": list(
            payload.get("raster_cross_project_authority_receipts") or ()
        ),
        "raster_stale_signed_receipts": list(
            payload.get("raster_stale_signed_receipts") or ()
        ),
        "raster_silent_identity_conflict_receipts": list(
            payload.get("raster_silent_identity_conflict_receipts") or ()
        ),
        "raster_partial_opening_universe_receipts": list(
            payload.get("raster_partial_opening_universe_receipts") or ()
        ),
        "raster_commit_receipt_bypass_receipts": list(
            payload.get("raster_commit_receipt_bypass_receipts") or ()
        ),
        "raster_duplicated_nested_json_receipts": list(
            payload.get("raster_duplicated_nested_json_receipts") or ()
        ),
        "raster_hosted_opening_wall_binding_receipts": list(
            payload.get("raster_hosted_opening_wall_binding_receipts") or ()
        ),
        "raster_ranking_corroborated_receipts": list(
            payload.get("raster_ranking_corroborated_receipts") or ()
        ),
        "raster_default_two_point_eight_receipts": list(
            payload.get("raster_default_two_point_eight_receipts") or ()
        ),
        "raster_w10_takeoff_eligible_receipts": list(
            payload.get("raster_w10_takeoff_eligible_receipts") or ()
        ),
        "raster_unproven_opening_kind_receipts": list(
            payload.get("raster_unproven_opening_kind_receipts") or ()
        ),
        "raster_unpublished_source_room_face_receipts": list(
            payload.get("raster_unpublished_source_room_face_receipts") or ()
        ),
        "raster_missing_host_receipts": list(
            payload.get("raster_missing_host_receipts") or ()
        ),
        "raster_unproven_frame_receipts": list(
            payload.get("raster_unproven_frame_receipts") or ()
        ),
        "raster_elevation_frame_area_receipts": list(
            payload.get("raster_elevation_frame_area_receipts") or ()
        ),
        "raster_diagnostic_substage_receipts": list(
            payload.get("raster_diagnostic_substage_receipts") or ()
        ),
        "raster_unpublished_room_outline_receipts": list(
            payload.get("raster_unpublished_room_outline_receipts") or ()
        ),
        "raster_assumed_external_door_height_receipts": list(
            payload.get("raster_assumed_external_door_height_receipts") or ()
        ),
        "raster_candidate_topology_receipts": list(
            payload.get("raster_candidate_topology_receipts") or ()
        ),
        "raster_unpublished_finish_definition_receipts": list(
            payload.get("raster_unpublished_finish_definition_receipts") or ()
        ),
        "raster_incomplete_schedule_receipts": list(
            payload.get("raster_incomplete_schedule_receipts") or ()
        ),
        "raster_undocumented_raked_pitch_receipts": list(
            payload.get("raster_undocumented_raked_pitch_receipts") or ()
        ),
        "raster_ceiling_without_independent_frame_receipts": list(
            payload.get("raster_ceiling_without_independent_frame_receipts") or ()
        ),
        "raster_fill_without_void_receipts": list(
            payload.get("raster_fill_without_void_receipts") or ()
        ),
        "raster_schedule_type_without_opening_receipts": list(
            payload.get("raster_schedule_type_without_opening_receipts") or ()
        ),
        "raster_competing_cross_sheet_registration_receipts": list(
            payload.get("raster_competing_cross_sheet_registration_receipts") or ()
        ),
        "raster_unordered_width_height_receipts": list(
            payload.get("raster_unordered_width_height_receipts") or ()
        ),
        "raster_plain_floor_area_receipts": list(
            payload.get("raster_plain_floor_area_receipts") or ()
        ),
        "raster_w5_floor_area_receipts": list(
            payload.get("raster_w5_floor_area_receipts") or ()
        ),
        "raster_figured_area_receipts": list(
            payload.get("raster_figured_area_receipts") or ()
        ),
        "raster_w10_deduction_authority_receipts": list(
            payload.get("raster_w10_deduction_authority_receipts") or ()
        ),
        "raster_w9_topology_receipts": list(
            payload.get("raster_w9_topology_receipts") or ()
        ),
        "raster_w4_length_receipts": list(
            payload.get("raster_w4_length_receipts") or ()
        ),
        "raster_w4_thickness_receipts": list(
            payload.get("raster_w4_thickness_receipts") or ()
        ),
        "raster_finish_under_wall_receipts": list(
            payload.get("raster_finish_under_wall_receipts") or ()
        ),
        "raster_w10_height_receipts": list(
            payload.get("raster_w10_height_receipts") or ()
        ),
        "raster_w10_openings_receipts": list(
            payload.get("raster_w10_openings_receipts") or ()
        ),
        "raster_multiple_snapshot_receipts": list(
            payload.get("raster_multiple_snapshot_receipts") or ()
        ),
        "raster_w7_host_receipts": list(
            payload.get("raster_w7_host_receipts") or ()
        ),
        "raster_duplicate_wall_id_receipts": list(
            payload.get("raster_duplicate_wall_id_receipts") or ()
        ),
        "raster_overlapping_source_segment_receipts": list(
            payload.get("raster_overlapping_source_segment_receipts") or ()
        ),
        "raster_bare_viewport_level_receipts": list(
            payload.get("raster_bare_viewport_level_receipts") or ()
        ),
        "raster_physical_identities_receipts": list(
            payload.get("raster_physical_identities_receipts") or ()
        ),
        "raster_legacy_default_receipts": list(
            payload.get("raster_legacy_default_receipts") or ()
        ),
        "raster_scale_binding_universe_receipts": list(
            payload.get("raster_scale_binding_universe_receipts") or ()
        ),
        "raster_default_collector_receipts": list(
            payload.get("raster_default_collector_receipts") or ()
        ),
        "raster_historical_body_receipts": list(
            payload.get("raster_historical_body_receipts") or ()
        ),
        "raster_published_count_receipts": list(
            payload.get("raster_published_count_receipts") or ()
        ),
        "raster_append_only_area_receipts": list(
            payload.get("raster_append_only_area_receipts") or ()
        ),
        "raster_non_floor_plan_page_receipts": list(
            payload.get("raster_non_floor_plan_page_receipts") or ()
        ),
        "raster_published_net_wall_receipts": list(
            payload.get("raster_published_net_wall_receipts") or ()
        ),
        "raster_shadow_hosted_span_receipts": list(
            payload.get("raster_shadow_hosted_span_receipts") or ()
        ),
        "raster_unsupported_opening_area_receipts": list(
            payload.get("raster_unsupported_opening_area_receipts") or ()
        ),
        "raster_hosted_evidence_found_receipts": list(
            payload.get("raster_hosted_evidence_found_receipts") or ()
        ),
        "raster_hosted_evidence_abstained_receipts": list(
            payload.get("raster_hosted_evidence_abstained_receipts") or ()
        ),
        "raster_opening_provenance_shadow_receipts": list(
            payload.get("raster_opening_provenance_shadow_receipts") or ()
        ),
        "raster_opening_deduction_readiness_receipts": list(
            payload.get("raster_opening_deduction_readiness_receipts") or ()
        ),
        "raster_unwired_wall_net_area_receipts": list(
            payload.get("raster_unwired_wall_net_area_receipts") or ()
        ),
        "height_authority": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": reason,
    }


def _cursor_section_area_key(payload: Mapping[str, Any]) -> Any:
    area = payload.get("area_record_normalized_m2")
    try:
        area_key: Any = float(area) if area is not None else None
        if area_key is not None and not math.isfinite(area_key):
            area_key = None
    except (TypeError, ValueError, OverflowError):
        area_key = None
    return area_key


def _cursor_section_row_key(payload: Mapping[str, Any]) -> tuple[Any, ...]:
    return (
        str(payload.get("canonical_floor_id") or "").strip(),
        frozenset(_cursor_room_name_identity(payload.get("proposed_room_label"))),
        _cursor_section_area_key(payload),
    )


def _cursor_collapse_section_rows(
    rows: Sequence[Any] | None,
) -> tuple[dict[str, Any], ...]:
    """One receipt per floor+identity+area. Reverse aliases are not two sections."""
    merged: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        payload = dict(row)
        key = _cursor_section_row_key(payload)
        if key in seen:
            continue
        seen.add(key)
        merged.append(payload)
    return tuple(merged)


def cursor_open_plan_section_quantity_from_finish_result(
    *,
    finish_result: Any = None,
    canonical_floor_id: str | None = None,
    proposed_room_label: str | None = None,
    corroborated_figured_area_m2: Any = None,
) -> dict[str, Any]:
    """AG recover after unique-mark skip: one matching section handoff, or abstain.

    Does not pick first/nearest among several floors. Does not mint unique-mark
    correspondence, treat the figured box as a room, or authorize FIRM. A
    caller-supplied corroborated figured area that disagrees with the CrossView
    area-record pass-through is CONFLICT, not a winner. Reverse-token aliases
    of one name are one identity.
    """
    blocked = {
        "issue_section_quantity_from_corroborated_figured_area": False,
        "scope_kind": "abstain",
        "mint_unique_mark_correspondence": False,
        "use_figured_box_as_room_polygon": False,
        "unique_floor_mark_bind_allowed": False,
        "drop_occurrence_after_skip": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }
    rows = list(
        _cursor_collapse_section_rows(
            getattr(finish_result, "open_plan_section_handoffs", None)
        )
    )
    floor_id = str(canonical_floor_id or "").strip()
    if floor_id:
        matched = [row for row in rows if str(row.get("canonical_floor_id") or "") == floor_id]
    else:
        matched = list(rows)
    proposed = str(proposed_room_label or "").strip()
    if proposed:
        proposed_id = _cursor_room_name_identity(proposed)
        matched = [
            row
            for row in matched
            if _cursor_room_name_identity(row.get("proposed_room_label")) == proposed_id
        ]
    matched = list(_cursor_collapse_section_rows(matched))
    if len(matched) != 1:
        return {
            **blocked,
            "reason": (
                "competing_open_plan_section_handoffs"
                if len(matched) > 1
                else "no_open_plan_section_handoff"
            ),
        }
    row = matched[0]
    if not row.get("issue_section_quantity_from_corroborated_figured_area"):
        return {
            **blocked,
            "reason": str(row.get("reason") or "skip_unique_bind_without_single_section_extent"),
        }
    try:
        caller_area = float(corroborated_figured_area_m2)
    except (TypeError, ValueError, OverflowError):
        caller_area = None
    if caller_area is None or not math.isfinite(caller_area) or caller_area <= 0.0:
        return {**blocked, "reason": "figured_area_unproven"}
    passed = row.get("area_record_normalized_m2")
    if passed is not None:
        try:
            passed_area = float(passed)
        except (TypeError, ValueError, OverflowError):
            passed_area = None
        if (
            passed_area is None
            or not math.isfinite(passed_area)
            or passed_area <= 0.0
            or passed_area != caller_area
        ):
            return {**blocked, "reason": "figured_area_conflict"}
    return {
        "issue_section_quantity_from_corroborated_figured_area": True,
        "scope_kind": "open_plan_section",
        "canonical_floor_id": row.get("canonical_floor_id"),
        "proposed_room_label": row.get("proposed_room_label"),
        "area_record_normalized_m2": caller_area,
        "mint_unique_mark_correspondence": False,
        "use_figured_box_as_room_polygon": False,
        "unique_floor_mark_bind_allowed": False,
        "drop_occurrence_after_skip": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": "figured_box_contains_exactly_one_parent_open_plan_section",
    }


def cursor_open_plan_section_quantity_from_handoffs(
    *,
    handoffs: Sequence[Mapping[str, Any]] | None = None,
    canonical_floor_id: str | None = None,
    proposed_room_label: str | None = None,
    corroborated_figured_area_m2: Any = None,
) -> dict[str, Any]:
    """AG recover after registrar skip: one matching section handoff, or abstain.

    Same fail-closed rules as ``cursor_open_plan_section_quantity_from_finish_result``.
    Does not mint unique-mark correspondence, treat the figured box as a room,
    pick first/nearest, or authorize FIRM.
    """

    class _Rows:
        open_plan_section_handoffs = tuple(
            dict(row) for row in (handoffs or ()) if isinstance(row, Mapping)
        )

    return cursor_open_plan_section_quantity_from_finish_result(
        finish_result=_Rows(),
        canonical_floor_id=canonical_floor_id,
        proposed_room_label=proposed_room_label,
        corroborated_figured_area_m2=corroborated_figured_area_m2,
    )


def cursor_open_plan_section_handoffs_from_carrier(
    carrier: Any = None,
) -> tuple[dict[str, Any], ...]:
    """Read skipped section handoffs from registrar records or enriched floors.

    Walks a composition, live's floor tuple, floor objects, and
    ``claim.canonical_floors``. Empty when the carrier has no sidecar. Never
    elects first/nearest and never authorizes FIRM or unique-mark correspondence.
    """
    collected: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    walked: set[int] = set()

    def _add(rows: Sequence[Any] | None) -> None:
        for row in rows or ():
            if not isinstance(row, Mapping):
                continue
            payload = dict(row)
            key = _cursor_section_row_key(payload)
            if key in seen:
                continue
            seen.add(key)
            collected.append(payload)

    def _walk(obj: Any, depth: int) -> None:
        if obj is None or depth > 4:
            return
        marker = id(obj)
        if marker in walked:
            return
        walked.add(marker)
        _add(getattr(obj, "open_plan_section_handoffs", None))
        nested = getattr(obj, "canonical_floors", None)
        if nested is not None and nested is not obj:
            _walk(nested, depth + 1)
        members = getattr(obj, "floors", None)
        if members is None and isinstance(obj, Sequence) and not isinstance(
            obj, (str, bytes, bytearray, Mapping)
        ):
            members = obj
        for floor in members or ():
            _walk(floor, depth + 1)

    _walk(carrier, 0)
    return tuple(collected)


def cursor_attach_open_plan_section_handoffs(
    target: Any = None,
    handoffs: Sequence[Mapping[str, Any]] | None = None,
) -> Any:
    """Sidecar skipped section handoffs onto an object live already forwards.

    Does not mint QuantityEvidence, unique-mark correspondence, or FIRM.
    Frozen dataclasses without this field still accept the sidecar via
    ``object.__setattr__``. Fail-closed: return the original target.
    """
    rows = tuple(
        dict(row) for row in (handoffs or ()) if isinstance(row, Mapping)
    )
    if target is None:
        return target
    try:
        object.__setattr__(target, "open_plan_section_handoffs", rows)
    except (AttributeError, TypeError):
        return target
    return target


def cursor_attach_open_plan_section_recoveries(
    target: Any = None,
    recoveries: Sequence[Mapping[str, Any]] | None = None,
) -> Any:
    """Sidecar consumed section recoveries onto floors live copies into the claim.

    Live copies ``canonical_floors.floors`` (the object tuple), not composition
    attributes. Attach matching recoveries onto those floor objects. Never FIRM.
    """
    rows = tuple(
        dict(row) for row in (recoveries or ()) if isinstance(row, Mapping)
    )
    if target is None:
        return target
    try:
        object.__setattr__(target, "open_plan_section_recoveries", rows)
    except (AttributeError, TypeError):
        return target
    return target


def cursor_open_plan_section_recoveries_from_floors(
    floors: Any = None,
) -> tuple[dict[str, Any], ...]:
    """Read recoveries from a composition, floor object, live tuple, or claim."""
    collected: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    walked: set[int] = set()

    def _add(rows: Sequence[Any] | None) -> None:
        for row in rows or ():
            if not isinstance(row, Mapping):
                continue
            payload = dict(row)
            key = _cursor_section_row_key(payload)
            if key in seen:
                continue
            seen.add(key)
            collected.append(payload)

    def _walk(obj: Any, depth: int) -> None:
        if obj is None or depth > 4:
            return
        marker = id(obj)
        if marker in walked:
            return
        walked.add(marker)
        _add(getattr(obj, "open_plan_section_recoveries", None))
        nested = getattr(obj, "canonical_floors", None)
        if nested is not None and nested is not obj:
            _walk(nested, depth + 1)
        members = getattr(obj, "floors", None)
        if members is None and isinstance(obj, Sequence) and not isinstance(
            obj, (str, bytes, bytearray, Mapping)
        ):
            members = obj
        for floor in members or ():
            _walk(floor, depth + 1)

    _walk(floors, 0)
    return tuple(collected)


def cursor_cu30_canonical_handoff_from_carrier(
    carrier: Any = None,
) -> dict[str, Any]:
    """Read CU30 sidecar that MAX tracer does not consume.

    Looks at extractor ``cursor_raster_canonical_handoff_live``, ``source._extractor``,
    floors composition, floor objects, and ``claim.canonical_floors``. Never
    mutates canonical walls. Never FIRM.
    """
    empty = {
        "status": "abstained",
        "sidecars": (),
        "reason": "cu30_sidecar_absent",
        "mutates_canonical_walls_openings_rooms": False,
        "unique_floor_mark_bind_allowed": False,
        "max_tracer_unread": True,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }
    seen: set[int] = set()

    def _walk(obj: Any, depth: int) -> Mapping[str, Any] | None:
        if obj is None or depth > 5:
            return None
        marker = id(obj)
        if marker in seen:
            return None
        seen.add(marker)
        if isinstance(obj, Mapping):
            if obj.get("sidecars") is not None or "handoff" in obj:
                return obj
            inner = obj.get("cursor_raster_canonical_handoff_live")
            found = _walk(inner, depth + 1)
            if found is not None:
                return found
        live = getattr(obj, "cursor_raster_canonical_handoff_live", None)
        if live is not None and live is not obj:
            found = _walk(live, depth + 1)
            if found is not None:
                return found
        for attr in ("_extractor", "_producer", "canonical_floors"):
            child = getattr(obj, attr, None)
            if child is not None and child is not obj:
                found = _walk(child, depth + 1)
                if found is not None:
                    return found
        members = getattr(obj, "floors", None)
        if members is None and isinstance(obj, Sequence) and not isinstance(
            obj, (str, bytes, bytearray, Mapping)
        ):
            members = obj
        for floor in members or ():
            found = _walk(floor, depth + 1)
            if found is not None:
                return found
        return None

    found = _walk(carrier, 0)
    if not isinstance(found, Mapping):
        return dict(empty)
    sidecars = tuple(
        dict(row) for row in (found.get("sidecars") or ()) if isinstance(row, Mapping)
    )
    if not sidecars and found.get("handoff") is None and found.get("status") is None:
        return dict(empty)
    return {
        "status": str(found.get("status") or "abstained"),
        "sidecars": sidecars,
        "reason": str(found.get("reason") or "cu30_sidecar_unread_by_max_tracer"),
        "mutates_canonical_walls_openings_rooms": False,
        "unique_floor_mark_bind_allowed": False,
        "max_tracer_unread": True,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_attach_cu30_canonical_handoff(
    target: Any = None,
    handoff: Any = None,
) -> Any:
    """Sidecar CU30 onto floors live copies into the claim. Never FIRM."""
    payload = cursor_cu30_canonical_handoff_from_carrier(
        handoff if handoff is not None else target
    )
    if target is None:
        return target
    try:
        object.__setattr__(target, "cursor_raster_canonical_handoff_live", payload)
    except (AttributeError, TypeError):
        return target
    return target


def cursor_cu30_mm_tokens_from_carrier(
    carrier: Any = None,
) -> tuple[dict[str, Any], ...]:
    """Native mm tokens from CU30 sidecar. Not a box, not a scale, never FIRM."""
    handoff = cursor_cu30_canonical_handoff_from_carrier(carrier)
    tokens: list[dict[str, Any]] = []
    for sidecar in handoff.get("sidecars") or ():
        if not isinstance(sidecar, Mapping):
            continue
        section = sidecar.get("open_plan_section_evidence")
        if not isinstance(section, Mapping):
            nested = sidecar.get("handoff")
            if isinstance(nested, Mapping):
                section = nested.get("open_plan_section_evidence") or nested
        if not isinstance(section, Mapping):
            continue
        for row in section.get("plan_sheet_mm_dimension_tokens") or ():
            if not isinstance(row, Mapping):
                continue
            payload = dict(row)
            payload["paired_section_box"] = False
            payload["scale_authority"] = False
            payload["measurement_authorized"] = False
            payload["commercial_publishable"] = False
            tokens.append(payload)
            if len(tokens) >= 2048:
                return tuple(tokens)
    return tuple(tokens)


def _cursor_open_plan_section_rows_from_carrier(
    carrier: Any = None,
) -> tuple[dict[str, Any], ...]:
    """Handoffs plus recoveries, including live's floor tuple and claim.

    A sequence of mapping rows is still a handoff list. Floor objects are not
    treated as rows. Never first/nearest, never FIRM.
    """
    if carrier is None:
        return ()
    if isinstance(carrier, Mapping):
        return _cursor_collapse_section_rows((carrier,))
    rows = _cursor_collapse_section_rows(
        (
            *cursor_open_plan_section_handoffs_from_carrier(carrier),
            *cursor_open_plan_section_recoveries_from_floors(carrier),
        )
    )
    if rows:
        return rows
    if isinstance(carrier, Sequence) and not isinstance(
        carrier, (str, bytes, bytearray)
    ):
        return _cursor_collapse_section_rows(carrier)
    return ()


def cursor_open_plan_section_quantity_from_floors(
    *,
    floors: Any = None,
    canonical_floor_id: str | None = None,
    proposed_room_label: str | None = None,
    corroborated_figured_area_m2: Any = None,
) -> dict[str, Any]:
    """GPT recover after live enrich: one matching floors sidecar or recovery.

    Live copies CrossView ``.quantities`` and discards result-level handoffs,
    then copies ``canonical_floors.floors`` (the object tuple) into the claim.
    Recoveries survive on those floor objects. Read them; do not unique-bind
    FT codes or treat the figured box as a room. Never FIRM.
    """
    return cursor_open_plan_section_quantity_from_handoffs(
        handoffs=_cursor_open_plan_section_rows_from_carrier(floors),
        canonical_floor_id=canonical_floor_id,
        proposed_room_label=proposed_room_label,
        corroborated_figured_area_m2=corroborated_figured_area_m2,
    )


def cursor_open_plan_section_quantity_from_claim(
    claim: Any = None,
    *,
    canonical_floor_id: str | None = None,
    proposed_room_label: str | None = None,
    corroborated_figured_area_m2: Any = None,
) -> dict[str, Any]:
    """GPT consume: ``claim.canonical_floors`` after live copies the floor tuple.

    Same fail-closed rules as ``cursor_open_plan_section_quantity_from_floors``.
    Never FIRM.
    """
    return cursor_open_plan_section_quantity_from_floors(
        floors=claim,
        canonical_floor_id=canonical_floor_id,
        proposed_room_label=proposed_room_label,
        corroborated_figured_area_m2=corroborated_figured_area_m2,
    )


def cursor_open_plan_section_consume_from_claim(
    claim: Any = None,
    *,
    canonical_floor_id: str | None = None,
    proposed_room_label: str | None = None,
    corroborated_figured_area_m2: Any = None,
) -> dict[str, Any]:
    """One-call GPT issuer consume after unique-bind skip.

    Bundles recoveries, extra_codes, CU30 sidecar, and section quantity from
    the live-copied claim. SECTION not unique-bind. Never FIRM. Does not
    mutate canonical walls or read MAX tracer.
    """
    quantity = cursor_open_plan_section_quantity_from_claim(
        claim,
        canonical_floor_id=canonical_floor_id,
        proposed_room_label=proposed_room_label,
        corroborated_figured_area_m2=corroborated_figured_area_m2,
    )
    extra = cursor_extra_codes_from_claim(claim)
    cu30 = cursor_cu30_canonical_handoff_from_carrier(claim)
    recoveries = cursor_open_plan_section_recoveries_from_floors(claim)
    issued = bool(quantity.get("issue_section_quantity_from_corroborated_figured_area"))
    skip_unique_bind = bool(issued or quantity.get("skip_unique_bind"))
    for row in recoveries:
        if row.get("skip_unique_bind"):
            skip_unique_bind = True
            break
    return {
        "issue_section_quantity_from_corroborated_figured_area": issued,
        "scope_kind": (
            quantity.get("scope_kind") if issued else "abstain"
        ),
        "quantity": dict(quantity),
        "recoveries": tuple(recoveries),
        "extra_codes": tuple(extra.get("extra_codes") or ()),
        "legend_harvest": False,
        "cu30": dict(cu30),
        "max_tracer_unread": True,
        "mutates_canonical_walls_openings_rooms": False,
        "mint_unique_mark_correspondence": False,
        "use_figured_box_as_room_polygon": False,
        "unique_floor_mark_bind_allowed": False,
        "skip_unique_bind": skip_unique_bind,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "reason": str(
            quantity.get("reason") or "cursor_open_plan_section_consume_from_claim"
        ),
    }


def cursor_merge_open_plan_section_handoffs(
    *carriers: Any,
) -> tuple[dict[str, Any], ...]:
    """Union handoffs and recoveries from floors sidecar and registrar records.

    Duplicate floor+identity+area rows (including reverse-alias labels) collapse
    to one receipt so GPT recover does not see a false competing pair. Distinct
    sibling sections stay distinct. Never first/nearest, never FIRM.
    """
    merged: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for carrier in carriers:
        for payload in _cursor_open_plan_section_rows_from_carrier(carrier):
            key = _cursor_section_row_key(payload)
            if key in seen:
                continue
            seen.add(key)
            merged.append(payload)
    return tuple(merged)


def cursor_open_plan_section_quantity_from_carriers(
    *carriers: Any,
    canonical_floor_id: str | None = None,
    proposed_room_label: str | None = None,
    corroborated_figured_area_m2: Any = None,
) -> dict[str, Any]:
    """GPT recover: one matching section after merging floors + registrar.

    Identical receipts from enrich sidecar and registrar collapse. Sibling
    sections on one parent still require proposed_room_label. Never FIRM.
    """
    return cursor_open_plan_section_quantity_from_handoffs(
        handoffs=cursor_merge_open_plan_section_handoffs(*carriers),
        canonical_floor_id=canonical_floor_id,
        proposed_room_label=proposed_room_label,
        corroborated_figured_area_m2=corroborated_figured_area_m2,
    )


def cursor_same_native_block_dimension_tokens(
    words: Sequence[Any] | None,
    section_labels: Sequence[Mapping[str, Any]] | None,
    *,
    negatives: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Native mm or WxH tokens that share a block with a section label.

    Not an m2, not a unique section owner, and not a second scale resolver.
    Schedule/legend hits are dropped. Empty when CAD splits the label and figure.
    """
    label_keys = {
        (row.get("page_index"), row.get("block_no"), str(row.get("text") or "").strip().upper())
        for row in (section_labels or ())
        if isinstance(row, Mapping) and row.get("block_no") is not None
    }
    if not label_keys:
        return ()
    out: list[dict[str, Any]] = []
    for word in words or ():
        fields = _cursor_word_fields(word)
        if fields is None:
            continue
        token = fields["text"].replace(" ", "")
        if not (_MM_DIM_TOKEN.fullmatch(token) or _SIZE_TOKEN.fullmatch(fields["text"])):
            continue
        if bbox_hits_cursor_schedule_or_legend_code_negative(
            fields["bbox"], negatives, page_index=fields["page_index"],
        ):
            continue
        names = [
            name for page_index, block_no, name in label_keys
            if page_index == fields["page_index"] and block_no == fields["block_no"]
        ]
        if not names:
            continue
        out.append(
            {
                "text": fields["text"],
                "bbox": fields["bbox"],
                "page_index": fields["page_index"],
                "block_no": fields["block_no"],
                "section_labels": names,
                "unique_section_owner": False,
                "section_polygon_invented": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
    return tuple(out)


def cursor_plan_sheet_mm_dimension_tokens(
    words: Sequence[Any] | None,
    *,
    negatives: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Native 3-5 digit mm tokens. Not a scale resolver and not an m2.

    Schedule/legend hits are dropped. Tokens are retained; Cursor never
    pairs them into a unique section box.
    """
    out: list[dict[str, Any]] = []
    for word in words or ():
        fields = _cursor_word_fields(word)
        if fields is None:
            continue
        token = fields["text"].replace(" ", "")
        if not _MM_DIM_TOKEN.fullmatch(token):
            continue
        if bbox_hits_cursor_schedule_or_legend_code_negative(
            fields["bbox"], negatives, page_index=fields["page_index"],
        ):
            continue
        out.append(
            {
                "text": fields["text"],
                "bbox": fields["bbox"],
                "page_index": fields["page_index"],
                "block_no": fields["block_no"],
                "paired_section_box": False,
                "unique_section_owner": False,
                "section_polygon_invented": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
    return tuple(out)


def cursor_open_plan_section_identities_inside_box(
    *,
    proposed_room_label: str | None = None,
    label_rows: Sequence[Mapping[str, Any]] | None = None,
    box: Sequence[float] | None = None,
    parent_polygon_pdf_pts: Sequence[Any] | None = None,
    parent_page_id: Any = None,
    parent_page_index: Any = None,
) -> dict[str, Any]:
    """Count parent-page section identities whose label sits in a figured box.

    Exactly one parent section in the box is a section-extent candidate, not
    a wall-bounded room and not unique-mark bind. Cursor does not publish.
    """
    box4 = _seg4(box)
    parent_ids: list[frozenset[str]] = []
    box_ids: list[frozenset[str]] = []
    for row in label_rows or ():
        if not isinstance(row, Mapping):
            continue
        if not _row_matches_parent_page(
            row,
            parent_page_id=parent_page_id,
            parent_page_index=parent_page_index,
        ):
            continue
        text = " ".join(
            str(row.get("text") or row.get("label") or row.get("room_label") or "").split()
        ).upper()
        if _cursor_phrase_is_drafting_not_room(text.split()):
            continue
        identity = _cursor_room_name_identity(text)
        if not identity:
            continue
        bbox = _seg4(row.get("bbox") or row.get("label_bbox") or row.get("bbox_pdf_pts"))
        if bbox is None:
            continue
        cx, cy = (bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0
        if parent_polygon_pdf_pts and not _cursor_ring_contains_xy(
            parent_polygon_pdf_pts, cx, cy,
        ):
            continue
        if identity not in parent_ids:
            parent_ids.append(identity)
        if (
            box4 is not None
            and box4[0] <= cx <= box4[2]
            and box4[1] <= cy <= box4[3]
            and identity not in box_ids
        ):
            box_ids.append(identity)
    proposed = _cursor_room_name_identity(proposed_room_label)
    exactly_one = len(parent_ids) >= 2 and len(box_ids) == 1
    return {
        "parent_section_count": len(parent_ids),
        "section_identities_in_box_count": len(box_ids),
        "exactly_one_open_plan_section_in_figured_box": exactly_one,
        "proposed_is_the_section_in_box": bool(exactly_one and proposed and proposed == box_ids[0]),
        "use_figured_box_as_room_polygon": False,
        "unique_floor_mark_bind_allowed": False,
        "independent_section_quantity_allowed": False,
        "section_polygon_invented": False,
        "pick_winner": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cursor_plan_sheet_finish_marks_for_registrar(
    page: Any,
    page_index: int | None = None,
    *,
    negatives: Sequence[Mapping[str, Any]] | None = None,
    extra_codes: Sequence[str] | None = None,
) -> tuple[dict[str, Any], ...]:
    """One-arg drop-in for job-literal ``_extract_marks_from_page``.

    Infers ``page.number`` when ``page_index`` is omitted. Returns
    ``{code, x, y}`` only. ``registered_region`` stays false: these marks
    are not uniqueness or correspondence authority.
    """
    out: list[dict[str, Any]] = []
    for row in cursor_extract_plan_sheet_finish_marks(
        page, page_index=page_index, negatives=negatives, extra_codes=extra_codes,
    ):
        code = str(row.get("code") or "").strip().upper()
        x, y = row.get("x"), row.get("y")
        if not code or x is None or y is None:
            continue
        try:
            px, py = float(x), float(y)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(px) and math.isfinite(py)):
            continue
        out.append(
            {
                "code": code,
                "x": px,
                "y": py,
                "registered_region": False,
            }
        )
    return tuple(out)


def cursor_open_plan_section_finish_handoff(
    words: Sequence[Any] | None,
    *,
    section_label_tokens: Sequence[str] | None = None,
    proposed_room_labels: Sequence[str] | None = None,
    finish_marks: Sequence[Mapping[str, Any]] | None = None,
    parent_room_box: Sequence[float] | None = None,
    hatch_regions: Sequence[Any] | None = None,
    raster_gaps: Sequence[Sequence[float]] | None = None,
    single_line_faces: Sequence[Any] | None = None,
    paired_faces: Sequence[Any] | None = None,
    registration: Any = None,
    claimed_x: Any = None,
    claimed_y: Any = None,
    finish_mark_typed_negatives: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """One AG consume packet: section labels are not wall-bounded rooms.

    Caller supplies section tokens from authenticated area records. Does not
    invent a section polygon, pick a unique finish, or mutate walls.
    """
    labels = cursor_open_plan_section_label_receipts(
        words,
        section_label_tokens=section_label_tokens,
        negatives=finish_mark_typed_negatives,
    )
    parent = cursor_parent_box_from_open_plan_section_labels(labels)
    box = parent_room_box
    if box is None and parent["pages"]:
        box = parent["pages"][0]["parent_room_box"]
    marks = finish_marks
    if marks is None:
        marks = cursor_plan_sheet_material_code_occurrences(words, ())
    receipt = cursor_section_vs_parent_room_receipt(
        section_labels=labels,
        parent_room_box=box,
        finish_marks=marks,
        raster_gaps=raster_gaps,
        single_line_faces=single_line_faces,
        paired_faces=paired_faces,
        registration=registration,
        hatch_regions=hatch_regions,
    )
    decisions = [
        cursor_section_label_is_not_exclusive_room(name, labels)
        for name in (proposed_room_labels or section_label_tokens or ())
    ]
    claimed = cursor_unique_floor_mark_bind_for_claimed_xy(
        proposed_room_label=(
            tuple(proposed_room_labels)[0] if proposed_room_labels else None
        ),
        section_labels=labels,
        marks=marks,
        claimed_x=claimed_x,
        claimed_y=claimed_y,
    )
    dimensions = cursor_same_native_block_dimension_tokens(
        words, labels, negatives=finish_mark_typed_negatives,
    )
    strips = cursor_title_strip_room_name_receipts(
        words, negatives=finish_mark_typed_negatives,
    )
    return {
        "section_labels": [dict(row) for row in labels],
        "label_parent_box": parent,
        "section_vs_parent": receipt,
        "room_label_decisions": decisions,
        "claimed_mark": claimed,
        "same_block_dimension_tokens": [dict(row) for row in dimensions],
        "skip_wall_bounded_unique_mark_registrar": any(
            row.get("skip_wall_bounded_unique_mark_registrar") is True
            for row in decisions
        ),
        "skip_unique_cross_view_bind": any(
            row.get("skip_wall_bounded_unique_mark_registrar") is True
            for row in decisions
        ),
        "section_boundary": cursor_open_plan_section_boundary_receipt(
            section_labels=labels,
            finish_marks=marks,
            hatch_regions=hatch_regions,
            parent_room_box=box,
        ),
        "parent_box_is_wall": False,
        "implies_partition_wall": False,
        "splits_parent_room": False,
        "section_polygon_invented": False,
        "unique_section_finish": False,
        "unique_floor_mark_bind_allowed": False,
        "title_strip_room_name_receipts": [dict(row) for row in strips],
        "title_strip_room_names": sorted({
            str(row.get("text") or "")
            for row in strips
            if str(row.get("text") or "").strip()
        }),
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


# Existing sheet-type labels from weighted_page_type. Not a second resolver.
_PLAN_FINISH_SCOPE_SHEET_TYPES = frozenset({
    "Floor Plan",
    "Finishes Schedule",
    "Door / Window Schedule",
    "Reflected Ceiling Plan",
})


def cursor_page_role_receipt(
    *,
    page_index: int,
    page_type: str,
    confidence: int,
    evidence: str = "",
) -> dict[str, Any]:
    """Wrap an existing sheet-type result. Filename is not an input."""
    src = _as_page_index(page_index)
    kind = str(page_type or "Other")
    try:
        score = int(confidence)
    except (TypeError, ValueError):
        score = 0
    unique = kind not in ("Other", "") and score > 0
    physical = kind == "Floor Plan" and score >= 64
    role = {
        "page_index": 0 if src is None else src,
        "page_id": "" if src is None else str(src + 1),
        "page_type": kind,
        "confidence": score,
        "evidence": str(evidence or ""),
        "unique": unique,
        "physical_floor_plan": physical,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "sheet_type_resolver": "pb_page_registration_v1225.weighted_page_type",
        "producer": CURSOR_RASTER_PRODUCER,
    }
    role["foreign_to_plan_finish_scope"] = cursor_decoded_page_is_foreign_to_plan_finish_scope(role)
    return role


def cursor_page_role_from_title_or_native_text(
    *,
    page_index: int,
    title: str = "",
    title_confidence: int = 0,
    native_text: str = "",
) -> dict[str, Any]:
    """Same sheet-type order as the extractor floor-plan gate. Filename unused."""
    from pb_page_registration_v1225 import weighted_page_type

    heading = str(title or "").strip()
    body = str(native_text or "")
    try:
        title_score = int(title_confidence or 0)
    except (TypeError, ValueError):
        title_score = 0
    if heading and title_score > 0:
        page_type, confidence, evidence = weighted_page_type("", "", heading)
    else:
        page_type, confidence, evidence = weighted_page_type(body, "", "")
    return cursor_page_role_receipt(
        page_index=page_index,
        page_type=str(page_type or "Other"),
        confidence=int(confidence or 0),
        evidence=str(evidence or ""),
    )


def cursor_decoded_page_is_foreign_to_plan_finish_scope(
    role: Mapping[str, Any] | None,
) -> bool:
    """True only when the existing sheet type uniquely excludes plan-finish scope.

    Unknown or tied pages stay in-scope so this cannot invent a skip.
    Floor plans, finish/door schedules and RCPs stay in-scope.
    """
    if not isinstance(role, Mapping):
        return False
    if role.get("unique") is not True:
        return False
    kind = str(role.get("page_type") or "")
    return kind not in _PLAN_FINISH_SCOPE_SHEET_TYPES


def cursor_foreign_decoded_page_ids(
    roles: Sequence[Mapping[str, Any]] | None,
) -> tuple[str, ...]:
    ids = []
    for role in roles or ():
        if not isinstance(role, Mapping):
            continue
        if not cursor_decoded_page_is_foreign_to_plan_finish_scope(role):
            continue
        page_id = str(role.get("page_id") or "")
        if page_id:
            ids.append(page_id)
    return tuple(dict.fromkeys(ids))


def _mapping_keys_are_one_based(keys: Sequence[Any]) -> bool:
    """AG #5199 keys native words by 1-based decoded page numbers.

    Extractor paths include page_index 0, so they stay 0-based.
    """
    nums: list[int] = []
    for key in keys:
        idx = _as_page_index(key)
        if idx is None:
            continue
        nums.append(idx)
    return bool(nums) and min(nums) >= 1


def _receipt_page_index_for_mapping_key(
    page_key: Any, *, one_based: bool,
) -> int | None:
    idx = _as_page_index(page_key)
    if idx is None:
        return None
    if one_based:
        return None if idx < 1 else idx - 1
    return None if idx < 0 else idx


def _native_word_spans_text_extent(
    source_words: Sequence[Any] | None,
) -> tuple[list[dict[str, Any]], str, float, float]:
    spans: list[dict[str, Any]] = []
    texts: list[str] = []
    max_x = 1.0
    max_y = 1.0
    for row in source_words or ():
        parsed = _word_text_box_line(row)
        if parsed is None:
            continue
        text, box, _line = parsed
        if text:
            texts.append(text)
        x0, y0, x1, y1 = box
        spans.append({
            "text": text,
            "bbox": [float(x0), float(y0), float(x1), float(y1)],
            "size": max(1.0, float(y1) - float(y0)),
        })
        max_x = max(max_x, float(x1))
        max_y = max(max_y, float(y1))
    return spans, " ".join(texts), max_x, max_y


def _titles_from_native_words_by_page(
    source_words_by_page: Mapping[Any, Sequence[Any]],
    keys: Sequence[Any],
    *,
    one_based: bool,
) -> dict[Any, tuple[str, int]]:
    """Existing page-title authority from native word boxes. Filename unused."""
    try:
        from pb_page_title_authority import (
            _cells_from_native_source_spans,
            analyse_cells,
            resolve_document,
        )
    except Exception:
        return {}
    analyses = []
    kept_keys: list[Any] = []
    for page_key in keys:
        idx = _receipt_page_index_for_mapping_key(page_key, one_based=one_based)
        if idx is None:
            continue
        spans, _text, width, height = _native_word_spans_text_extent(
            source_words_by_page.get(page_key) or (),
        )
        try:
            cells = _cells_from_native_source_spans(spans)
            analyses.append(
                analyse_cells(cells, width, height, idx + 1, "native")
            )
            kept_keys.append(page_key)
        except Exception:
            continue
    if not analyses:
        return {}
    try:
        resolved = resolve_document(analyses)
    except Exception:
        return {}
    out: dict[Any, tuple[str, int]] = {}
    for page_key, result in zip(kept_keys, resolved):
        try:
            out[page_key] = (
                str(getattr(result, "title", "") or ""),
                int(getattr(result, "confidence", 0) or 0),
            )
        except (TypeError, ValueError):
            continue
    return out


def cursor_page_roles_from_native_words(
    source_words_by_page: Mapping[Any, Sequence[Any]] | None,
) -> tuple[dict[str, Any], ...]:
    """Type each page for AG #5199 and the extractor.

    Mapping keys may be 0-based extractor ``page_index`` or 1-based decoded
    page numbers (AG material ``publish``). Title-authority sheet type wins
    when a drawing title binds; otherwise native-word ``weighted_page_type``.
    Filename is not an input.
    """
    if not isinstance(source_words_by_page, Mapping):
        return ()

    roles: list[dict[str, Any]] = []
    keys = sorted(
        source_words_by_page,
        key=lambda key: (
            _as_page_index(key) is None,
            _as_page_index(key) if _as_page_index(key) is not None else 0,
            str(key),
        ),
    )
    one_based = _mapping_keys_are_one_based(keys)
    titles = _titles_from_native_words_by_page(
        source_words_by_page, keys, one_based=one_based,
    )
    for page_key in keys:
        idx = _receipt_page_index_for_mapping_key(page_key, one_based=one_based)
        if idx is None:
            continue
        _spans, native, _w, _h = _native_word_spans_text_extent(
            source_words_by_page.get(page_key) or (),
        )
        heading, score = titles.get(page_key, ("", 0))
        roles.append(
            cursor_page_role_from_title_or_native_text(
                page_index=idx,
                title=heading,
                title_confidence=score,
                native_text=native,
            )
        )
        if len(roles) >= MAX_PRIMITIVES:
            break
    return tuple(roles)


def cursor_decoded_pages_for_plan_finish_scope(
    decoded_pages: Sequence[Any] | None,
    roles: Sequence[Mapping[str, Any]] | None,
) -> tuple[int, ...]:
    """Drop-in for ``sorted(decoded_pages)`` in the full-document finish loop.

    Coverage page numbers are 1-based. Unknown/tied roles never remove a page.
    """
    pages = []
    for raw in decoded_pages or ():
        idx = _as_page_index(raw)
        if idx is None or idx <= 0:
            continue
        pages.append(idx)
    pages = tuple(sorted(set(pages)))
    if not roles:
        return pages
    foreign = set(cursor_foreign_decoded_page_ids(roles))
    if not foreign:
        return pages
    return tuple(page for page in pages if str(page) not in foreign)


def cursor_page_roles_from_fitz_document(
    pdf: Any,
    *,
    decoded_pages: Sequence[Any] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Title-authority sheet types from the PDF material publish already opened.

    Filename is not an input. Unknown or tied pages stay in-scope. Fail-closed:
    a title-authority error falls back to native text, then to a non-unique
    Other role that cannot skip a page.
    """
    try:
        page_count = int(getattr(pdf, "page_count", 0) or 0)
    except (TypeError, ValueError):
        return ()
    if page_count <= 0:
        return ()
    pages: list[int] = []
    if decoded_pages is None:
        pages = list(range(1, min(page_count, 64) + 1))
    else:
        for raw in decoded_pages:
            idx = _as_page_index(raw)
            if idx is None or idx <= 0 or idx > page_count:
                continue
            pages.append(idx)
        pages = sorted(set(pages))[:64]
    if not pages:
        return ()

    titles: dict[int, tuple[str, int]] = {}
    try:
        from pb_page_title_authority import analyse_page, resolve_document

        analyses = [
            analyse_page(pdf[page_number - 1], page_number)
            for page_number in pages
        ]
        resolved = resolve_document(analyses)
        for page_number, result in zip(pages, resolved):
            titles[page_number] = (
                str(getattr(result, "title", "") or ""),
                int(getattr(result, "confidence", 0) or 0),
            )
    except Exception:
        titles = {}

    roles: list[dict[str, Any]] = []
    for page_number in pages:
        heading, score = titles.get(page_number, ("", 0))
        native = ""
        if not heading or score <= 0:
            try:
                native = str(pdf[page_number - 1].get_text("text") or "")
            except Exception:
                native = ""
        try:
            roles.append(
                cursor_page_role_from_title_or_native_text(
                    page_index=page_number - 1,
                    title=heading,
                    title_confidence=score,
                    native_text=native,
                )
            )
        except Exception:
            roles.append(
                cursor_page_role_receipt(
                    page_index=page_number - 1,
                    page_type="Other",
                    confidence=0,
                    evidence="page_role_unavailable",
                )
            )
        if len(roles) >= MAX_PRIMITIVES:
            break
    return tuple(roles)


def cursor_decoded_pages_for_plan_finish_scope_from_fitz(
    pdf: Any,
    decoded_pages: Sequence[Any] | None,
) -> tuple[int, ...]:
    """Drop-in for ``sorted(decoded_pages)`` in material ``publish()``.

    The producer already has ``pdf = fitz.open(stream=source_bytes)``. Unique
    foreign sheets (elevations, sections, roofs) are skipped. Floor plans,
    finish/door schedules, RCPs and unknown/tied sheets stay. Role failure
    keeps the original decoded page set.
    """
    pages = cursor_decoded_pages_for_plan_finish_scope(decoded_pages, ())
    if not pages:
        return pages
    try:
        roles = cursor_page_roles_from_fitz_document(pdf, decoded_pages=pages)
    except Exception:
        return pages
    if not roles:
        return pages
    return cursor_decoded_pages_for_plan_finish_scope(pages, roles)


def cursor_filter_material_occurrence_results(
    occurrence_results: Sequence[Any] | None,
    *,
    foreign_page_ids: Sequence[Any] = (),
    schedule_or_legend_negatives: Sequence[Mapping[str, Any]] = (),
) -> tuple[Any, ...]:
    """Drop extra-sheet and schedule-column marks. Never pick a remaining winner."""
    from dataclasses import replace

    foreign = {str(page) for page in foreign_page_ids if str(page or "").strip()}
    out: list[Any] = []
    for result in occurrence_results or ():
        if isinstance(result, Mapping):
            records = tuple(result.get("records") or ())
        else:
            records = tuple(getattr(result, "records", ()) or ())
        kept: list[Any] = []
        for rec in records:
            if isinstance(rec, Mapping):
                page_id = str(rec.get("page_id") or "")
                bbox = rec.get("bbox_pdf_pts")
            else:
                page_id = str(getattr(rec, "page_id", "") or "")
                bbox = getattr(rec, "bbox_pdf_pts", None)
            if page_id and page_id in foreign:
                continue
            if bbox_hits_cursor_schedule_or_legend_code_negative(
                bbox,
                schedule_or_legend_negatives,
                page_index=_canonical_page_tag(page_id),
            ):
                continue
            kept.append(rec)
        if isinstance(result, Mapping):
            updated = dict(result)
            updated["records"] = tuple(kept)
            out.append(updated)
            continue
        try:
            out.append(replace(result, records=tuple(kept)))
        except (TypeError, ValueError):
            out.append(result)
    return tuple(out)


def _midpoint_in_bbox(
    seg: tuple[float, float, float, float],
    bbox: tuple[float, float, float, float],
) -> bool:
    mx, my = (seg[0] + seg[2]) / 2.0, (seg[1] + seg[3]) / 2.0
    return bbox[0] <= mx <= bbox[2] and bbox[1] <= my <= bbox[3]


def _rect_edges(rect: Any) -> tuple[tuple[float, float, float, float], ...]:
    """Source rectangle edges only. Does not invent a closing connector."""
    try:
        if hasattr(rect, "x0"):
            x0, y0, x1, y1 = (
                float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1),
            )
        elif isinstance(rect, Sequence) and not isinstance(rect, (str, bytes)):
            x0, y0, x1, y1 = (float(v) for v in rect[:4])
        else:
            return ()
    except (TypeError, ValueError, IndexError):
        return ()
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return ()
    edges = (
        (x0, y0, x1, y0),
        (x1, y0, x1, y1),
        (x0, y1, x1, y1),
        (x0, y0, x0, y1),
    )
    return tuple(seg for seg in (_finite_seg(edge) for edge in edges) if seg is not None)


def _xy(point: Any) -> tuple[float, float] | None:
    if hasattr(point, "x") and hasattr(point, "y"):
        try:
            return (float(point.x), float(point.y))
        except (TypeError, ValueError):
            return None
    if isinstance(point, Sequence) and not isinstance(point, (str, bytes)):
        try:
            return (float(point[0]), float(point[1]))
        except (TypeError, ValueError, IndexError):
            return None
    return None


def _max_inside_face_identity_matches(
    max_face: Mapping[str, Any] | None,
    *,
    source_sha256: str,
    page_index: int,
) -> bool:
    """True when MAX boundary evidence does not contradict this page/source."""
    if not isinstance(max_face, Mapping):
        return True
    evidence = max_face.get("boundary_source_evidence")
    if not isinstance(evidence, Mapping):
        return True
    ev_page = _as_page_index(evidence.get("source_page_index"))
    src_page = _as_page_index(page_index)
    if ev_page is not None and src_page is not None and ev_page != src_page:
        return False
    ev_sha = evidence.get("source_sha256")
    if ev_sha and _hex_sha(ev_sha) != _hex_sha(source_sha256):
        return False
    return True


def _closed_polygon_edges(
    points: Sequence[Any] | None,
) -> tuple[tuple[float, float, float, float], ...]:
    """Recover a published closed ring, including the last-to-first source edge."""
    consec = _polygon_consecutive_edges(points)
    pts: list[tuple[float, float]] = []
    for point in points or ():
        xy = _xy(point)
        if xy is not None:
            pts.append(xy)
    if len(pts) < 3:
        return consec
    closer = _finite_seg((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1]))
    if closer is None or closer in consec:
        return consec
    return consec + (closer,)


def _polygon_consecutive_edges(
    points: Sequence[Any] | None,
) -> tuple[tuple[float, float, float, float], ...]:
    """Recover listed polygon edges only. Does not invent a missing closer."""
    pts: list[tuple[float, float]] = []
    for point in points or ():
        xy = _xy(point)
        if xy is None:
            continue
        pts.append(xy)
    out: list[tuple[float, float, float, float]] = []
    for i in range(len(pts) - 1):
        seg = _finite_seg((pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]))
        if seg is not None:
            out.append(seg)
    return tuple(out)


def _quad_edges(quad: Any) -> tuple[tuple[float, float, float, float], ...]:
    """Recover the four source edges of an existing PyMuPDF quad. No extra closer."""
    corners: list[tuple[float, float]] = []
    if hasattr(quad, "ul"):
        for attr in ("ul", "ur", "lr", "ll"):
            xy = _xy(getattr(quad, attr, None))
            if xy is None:
                return ()
            corners.append(xy)
    elif isinstance(quad, Sequence) and not isinstance(quad, (str, bytes)):
        if len(quad) >= 4 and all(
            isinstance(pt, Sequence) and not isinstance(pt, (str, bytes))
            for pt in quad[:4]
        ):
            for point in quad[:4]:
                xy = _xy(point)
                if xy is None:
                    return ()
                corners.append(xy)
        elif len(quad) >= 8:
            try:
                corners = [
                    (float(quad[0]), float(quad[1])),
                    (float(quad[2]), float(quad[3])),
                    (float(quad[4]), float(quad[5])),
                    (float(quad[6]), float(quad[7])),
                ]
            except (TypeError, ValueError, IndexError):
                return ()
        else:
            return ()
    else:
        return ()
    if len(corners) != 4:
        return ()
    ring = corners + corners[:1]
    out: list[tuple[float, float, float, float]] = []
    for i in range(4):
        seg = _finite_seg(
            (ring[i][0], ring[i][1], ring[i + 1][0], ring[i + 1][1])
        )
        if seg is not None:
            out.append(seg)
    return tuple(out)


def _native_vector_segments(
    rows: Sequence[Any] | None,
) -> tuple[tuple[float, float, float, float], ...]:
    out: list[tuple[float, float, float, float]] = []
    for row in rows or ():
        if isinstance(row, Mapping):
            seg = _finite_seg(
                row.get("bounds_pdf_pts")
                or row.get("geometry_pt")
                or row.get("segment")
                or ()
            )
            if seg is not None:
                out.append(seg)
            else:
                for edge in _polygon_consecutive_edges(row.get("polygon_pdf_pts")):
                    out.append(edge)
                    if len(out) >= MAX_PRIMITIVES:
                        return tuple(out)
        else:
            seg = _finite_seg(row)
            if seg is not None:
                out.append(seg)
        if len(out) >= MAX_PRIMITIVES:
            break
    return tuple(out)


def native_vector_segments_from_page_drawings(
    drawings: Sequence[Any],
    *,
    cap: int = MAX_PRIMITIVES,
) -> tuple[tuple[float, float, float, float], ...]:
    """Recover existing native line items. Perception only; no invented geometry."""
    out: list[tuple[float, float, float, float]] = []
    limit = cap if type(cap) is int and cap > 0 else MAX_PRIMITIVES
    for drawing in drawings or ():
        if not isinstance(drawing, Mapping):
            continue
        for item in drawing.get("items") or ():
            if not item:
                continue
            kind = str(item[0])
            if kind == "l" and len(item) >= 3:
                start, end = _xy(item[1]), _xy(item[2])
                if start is None or end is None:
                    continue
                seg = _finite_seg((start[0], start[1], end[0], end[1]))
                if seg is None:
                    continue
                out.append(seg)
            elif kind == "re" and len(item) >= 2:
                for seg in _rect_edges(item[1]):
                    out.append(seg)
                    if len(out) >= limit:
                        return tuple(out)
                continue
            elif kind == "qu" and len(item) >= 2:
                for seg in _quad_edges(item[1]):
                    out.append(seg)
                    if len(out) >= limit:
                        return tuple(out)
                continue
            else:
                continue
            if len(out) >= limit:
                return tuple(out)
    return tuple(out)


def BAND_PAIR_PT() -> float:
    return float(BAND_MAX_THICKNESS_PT)


def _overlap_1d(a0: float, a1: float, b0: float, b1: float) -> bool:
    lo = max(min(a0, a1), min(b0, b1))
    hi = min(max(a0, a1), max(b0, b1))
    return hi - lo >= _OVERLAP_PT


def _bounding_ring_candidates(
    faces: Sequence[tuple[float, float, float, float]],
) -> tuple[tuple[tuple[float, float, float, float], ...], ...]:
    if len(faces) < 4:
        return ()
    xs = [c for f in faces for c in (f[0], f[2])]
    ys = [c for f in faces for c in (f[1], f[3])]
    box = (min(xs), min(ys), max(xs), max(ys))
    outer = tuple(
        f for f in faces
        if abs(f[0] - box[0]) <= BAND_MIN_RUN_PT
        or abs(f[2] - box[2]) <= BAND_MIN_RUN_PT
        or abs(f[1] - box[1]) <= BAND_MIN_RUN_PT
        or abs(f[3] - box[3]) <= BAND_MIN_RUN_PT
    )
    if len(outer) < 4:
        return ()
    # A second inner cluster with its own min/max is a competing perimeter.
    inner = tuple(f for f in faces if f not in outer)
    rings = [outer]
    if len(inner) >= 4:
        ixs = [c for f in inner for c in (f[0], f[2])]
        iys = [c for f in inner for c in (f[1], f[3])]
        ibox = (min(ixs), min(iys), max(ixs), max(iys))
        if (ibox[2] - ibox[0]) >= 20.0 and (ibox[3] - ibox[1]) >= 20.0:
            rings.append(inner)
    return tuple(rings)


def _coincident_face_pairs(
    faces: Sequence[tuple[float, float, float, float]],
) -> tuple[tuple[tuple[float, float, float, float], tuple[float, float, float, float]], ...]:
    pairs = []
    for i, a in enumerate(faces):
        for b in faces[i + 1:]:
            if a == b:
                continue
            if _axis(a) == _axis(b) == "horizontal" and abs(a[1] - b[1]) <= 0.5:
                if _overlap_1d(a[0], a[2], b[0], b[2]) and abs(_length(a) - _length(b)) > 1.0:
                    pairs.append((a, b))
            if _axis(a) == _axis(b) == "vertical" and abs(a[0] - b[0]) <= 0.5:
                if _overlap_1d(a[1], a[3], b[1], b[3]) and abs(_length(a) - _length(b)) > 1.0:
                    pairs.append((a, b))
    return tuple(pairs)


def _junctions(
    faces: Sequence[tuple[float, float, float, float]],
) -> tuple[
    tuple[tuple[float, float, float, float], ...],
    tuple[tuple[float, float, float, float], ...],
]:
    tees: list[tuple[float, float, float, float]] = []
    corners: list[tuple[float, float, float, float]] = []
    for a in faces:
        for b in faces:
            if a is b or _axis(a) is None or _axis(a) == _axis(b):
                continue
            # Endpoint of a on span of b → T; both endpoints meet → corner.
            a_on_b = (
                _point_on_seg(a[0], a[1], b, tol=_COLLINEAR_PT)
                or _point_on_seg(a[2], a[3], b, tol=_COLLINEAR_PT)
            )
            b_on_a = (
                _point_on_seg(b[0], b[1], a, tol=_COLLINEAR_PT)
                or _point_on_seg(b[2], b[3], a, tol=_COLLINEAR_PT)
            )
            meet = (
                _point_on_seg(a[0], a[1], b, tol=_COLLINEAR_PT)
                and _point_on_seg(b[0], b[1], a, tol=_COLLINEAR_PT)
            ) or (
                _point_on_seg(a[2], a[3], b, tol=_COLLINEAR_PT)
                and _point_on_seg(b[2], b[3], a, tol=_COLLINEAR_PT)
            )
            if meet:
                corners.append(a)
            elif a_on_b and not b_on_a:
                tees.append(a)
    return tuple(sorted(set(tees))), tuple(sorted(set(corners)))


def _pair_spacings(
    faces: Sequence[tuple[float, float, float, float]],
) -> tuple[float, ...]:
    out: list[float] = []
    for i, a in enumerate(faces):
        for b in faces[i + 1:]:
            if _axis(a) == "horizontal" and _axis(b) == "horizontal":
                if _overlap_1d(a[0], a[2], b[0], b[2]):
                    gap = abs(a[1] - b[1])
                    if POCHE_MIN_PT <= gap <= BAND_PAIR_PT():
                        out.append(gap)
            if _axis(a) == "vertical" and _axis(b) == "vertical":
                if _overlap_1d(a[1], a[3], b[1], b[3]):
                    gap = abs(a[0] - b[0])
                    if POCHE_MIN_PT <= gap <= BAND_PAIR_PT():
                        out.append(gap)
    return tuple(out)


def _overlap_gap(
    ln: tuple[float, float, float, float],
    gap: tuple[float, float, float, float],
) -> bool:
    mx, my = (ln[0] + ln[2]) / 2.0, (ln[1] + ln[3]) / 2.0
    return _point_on_seg(mx, my, gap, tol=_COLLINEAR_PT * 2)


def _near_gap_endpoint(
    thin: tuple[float, float, float, float],
    gap: tuple[float, float, float, float],
) -> bool:
    for px, py in ((thin[0], thin[1]), (thin[2], thin[3])):
        if math.hypot(px - gap[0], py - gap[1]) <= _GAP_ENDPOINT_PT:
            return True
        if math.hypot(px - gap[2], py - gap[3]) <= _GAP_ENDPOINT_PT:
            return True
    return False


def _slider_tracks(
    thin: Sequence[tuple[float, float, float, float]],
    gaps: Sequence[tuple[float, float, float, float]],
) -> tuple[tuple[float, float, float, float], ...]:
    hits: list[tuple[float, float, float, float]] = []
    for gap in gaps:
        axis = _axis(gap)
        for run in thin:
            if _axis(run) != axis:
                continue
            if axis == "horizontal" and abs(run[1] - gap[1]) <= _GAP_ENDPOINT_PT:
                if _overlap_1d(run[0], run[2], gap[0], gap[2]):
                    hits.append(run)
            if axis == "vertical" and abs(run[0] - gap[0]) <= _GAP_ENDPOINT_PT:
                if _overlap_1d(run[1], run[3], gap[1], gap[3]):
                    hits.append(run)
    return tuple(sorted(set(hits)))


def _gaps_sharing_pier(
    gaps: Sequence[tuple[float, float, float, float]],
    piers: Sequence[tuple[float, float, float, float]],
) -> tuple[tuple[float, float, float, float], ...]:
    shared: list[tuple[float, float, float, float]] = []
    for pier in piers:
        nearby = [
            g for g in gaps
            if min(
                math.hypot(g[0] - pier[0], g[1] - pier[1]),
                math.hypot(g[2] - pier[2], g[3] - pier[3]),
                math.hypot(g[0] - pier[2], g[1] - pier[3]),
                math.hypot(g[2] - pier[0], g[3] - pier[1]),
            ) <= _GAP_ENDPOINT_PT
        ]
        if len(nearby) >= 2:
            shared.extend(nearby)
    return tuple(sorted(set(shared)))


def _max_canonical_handoff(
    tasks: Mapping[str, RasterTaskReceipt],
    *,
    canonical_model: Mapping[str, Any] | None,
    faces: Sequence[tuple[float, float, float, float]],
    gaps: Sequence[tuple[float, float, float, float]],
    source_sha256: str,
    page_index: int,
    thin: Sequence[tuple[float, float, float, float]] = (),
    lines: Sequence[tuple[float, float, float, float]] = (),
    thickness_spacings_pt: Sequence[float] = (),
    max_inside_face_candidate: Mapping[str, Any] | None = None,
    single_line_symbol_pdf_pts: Sequence[tuple[float, float, float, float]] = (),
    finish_mark_typed_negatives: Sequence[Mapping[str, Any]] = (),
    plan_sheet_finish_marks: Sequence[Mapping[str, Any]] = (),
    registration: Any = None,
) -> dict[str, Any]:
    def _kind_rows(tid: str) -> list[list[float]]:
        rec = tasks.get(tid)
        if rec is None:
            return []
        return [list(g) for g in rec.geometries_pdf_pts]

    opening_kind_evidence = {
        "window_frames_pdf_pts": _kind_rows("CU22"),
        "door_leaf_or_swing_pdf_pts": _kind_rows("CU23"),
        "slider_tracks_pdf_pts": _kind_rows("CU24"),
        "doorway_interruptions_pdf_pts": _kind_rows("CU21"),
        "topology_only_doorway_pdf_pts": _kind_rows("CU27"),
        "kind_authorized": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "shared_pier_adjacent_openings_pdf_pts": _kind_rows("CU26"),
    }
    structural_evidence = {
        "wall_band_faces_pdf_pts": _kind_rows("CU02"),
        "internal_wall_segments_pdf_pts": _kind_rows("CU11"),
        "angled_boundaries_pdf_pts": _kind_rows("CU17"),
        "interrupted_faces_pdf_pts": _kind_rows("CU05"),
        "coverage_discontinuities_pdf_pts": _kind_rows("CU19"),
        "t_junctions_pdf_pts": _kind_rows("CU12"),
        "corners_pdf_pts": _kind_rows("CU13"),
        "competing_perimeter_clusters": int(
            getattr(tasks.get("CU18"), "competing_candidate_count", 0) or 0
        ),
        "artefact_thin_run_count": int(
            getattr(tasks.get("CU06"), "observation_count", 0) or 0
        ),
        "short_returns_pdf_pts": _kind_rows("CU04"),
        "isolated_piers_pdf_pts": _kind_rows("CU16"),
        "wall_authority": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }
    thickness_evidence = {
        "wall_vs_annotation_reason": getattr(tasks.get("CU03"), "reason", ""),
        "double_line_vs_drafting_reason": getattr(tasks.get("CU15"), "reason", ""),
        "double_line_face_pdf_pts": _kind_rows("CU15"),
        "single_line_symbol_pdf_pts": [list(g) for g in single_line_symbol_pdf_pts],
        "thickness_step_count": int(
            getattr(tasks.get("CU14"), "competing_candidate_count", 0) or 0
        ),
        "thickness_step_resolved_by_nearest": False,
        "thickness_step_spacings_pt": [float(v) for v in thickness_spacings_pt],
        "wall_authority": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }
    coverage_evidence = {
        "unresolved_segments_pdf_pts": _kind_rows("CU20"),
        "room_perimeter_gaps_pdf_pts": _kind_rows("CU28"),
        "damaged_ink_pdf_pts": _kind_rows("CU25"),
        "overlapping_tile_face_pairs": int(
            getattr(tasks.get("CU07"), "competing_candidate_count", 0) or 0
        ),
        "styles_retained_count": int(
            getattr(tasks.get("CU29"), "observation_count", 0) or 0
        ),
        "style_kinds": [
            kind
            for kind, group in (
                (RASTER_WALL_BAND_FACE, faces),
                (RASTER_THIN_INK_RUN, thin),
                (RASTER_LINE_RUN, lines),
            )
            if group
        ],
        "silent_merge": False,
        "wall_authority": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }
    base = {
        "status": "ABSTAINED",
        "reason": "canonical_trace_model_not_supplied",
        "mutates_canonical_walls_openings_rooms": False,
        "bound_wall_count": 0,
        "bound_opening_count": 0,
        "bound_room_count": 0,
        "ambiguous_wall_binds": 0,
        "ambiguous_opening_binds": 0,
        "ambiguous_room_binds": 0,
        "wall_binds": [],
        "opening_binds": [],
        "room_binds": [],
        "opening_kind_evidence": opening_kind_evidence,
        "structural_evidence": structural_evidence,
        "thickness_evidence": thickness_evidence,
        "coverage_evidence": coverage_evidence,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "producer": CURSOR_RASTER_PRODUCER,
        "canonical_producer": "pb_canonical_source_trace_runtime",
        "unresolved_task_ids": sorted(
            tid for tid, rec in tasks.items() if rec.status == "ABSTAINED"
        ),
        "max_boundary_source_evidence_present": isinstance(
            (max_inside_face_candidate or {}).get("boundary_source_evidence"), Mapping
        ) if isinstance(max_inside_face_candidate, Mapping) else False,
        "physical_exterior_authenticated": False,
        "finish_mark_typed_negatives": {
            "schedule_or_legend_code_boxes_pdf_pts": [
                list(row.get("bbox_pdf_pts") or [])
                for row in finish_mark_typed_negatives
                if isinstance(row, Mapping)
            ],
            "codes": [
                str(row.get("code") or "")
                for row in finish_mark_typed_negatives
                if isinstance(row, Mapping) and row.get("code")
            ],
            "rows": [dict(row) for row in finish_mark_typed_negatives if isinstance(row, Mapping)],
            "unique_plan_occurrence": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
            "reason": (
                "schedule_or_legend_codes_held_as_typed_negatives_not_unique_plan_occurrences"
                if finish_mark_typed_negatives
                else "no_schedule_or_legend_code_row_on_page"
            ),
        },
        "open_plan_section_evidence": {
            "plan_sheet_finish_marks": [
                dict(row) for row in plan_sheet_finish_marks
                if isinstance(row, Mapping)
            ],
            "plan_sheet_finish_code_counts": cursor_plan_sheet_finish_code_counts(
                plan_sheet_finish_marks,
            ),
            "plan_sheet_finish_unique": False,
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "use_section_label_as_floor_polygon_target": False,
            "section_label_is_not_exclusive_room": True,
            "unique_floor_mark_bind_allowed": False,
            "tgt_in_floor_unique_bind_forbidden": True,
            "target_box_used_as_room_polygon": False,
            "use_floor_in_tgt_only": True,
            "min_parent_cover": 0.95,
            "min_box_cover": 0.15,
            "skip_half_cover_unique_bind": True,
            "section_boundary_ambiguous": True,
            "exclusive_hatch_for_one_section": False,
            "independent_section_quantity_allowed": False,
            "use_figured_box_as_room_polygon": False,
            "use_corroborated_figured_area_as_section": False,
            "drop_occurrence_after_skip": False,
            "title_strip_room_names": [],
            "title_strip_room_name_receipts": [],
            "label_rows": [],
            "unique_section_finish": False,
            "registration_task_id": getattr(registration, "task_id", None),
            "registration_status": getattr(registration, "status", None),
            "mutates_canonical_walls_openings_rooms": False,
            "wall_authority": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
    }
    if not isinstance(canonical_model, Mapping):
        return base
    if _hex_sha(canonical_model.get("source_sha256")) != _hex_sha(source_sha256):
        return {**base, "reason": "canonical_trace_source_mismatch"}
    model_page = _as_page_index(canonical_model.get("page_index"))
    src_page = _as_page_index(page_index)
    if model_page is None or src_page is None or model_page != src_page:
        return {**base, "reason": "canonical_trace_page_mismatch"}
    walls = canonical_model.get("walls") or []
    openings = canonical_model.get("openings") or []
    if not isinstance(walls, list) or not isinstance(openings, list):
        return {**base, "reason": "canonical_trace_rows_invalid"}
    wall_binds: list[dict[str, Any]] = []
    amb_w = 0
    for face in faces:
        ident = _unique_or_abstain_bind(face, walls, id_key="trace_wall_id")
        if ident:
            wall_binds.append({
                "raster_face_pdf_pts": list(face),
                "trace_wall_id": ident,
            })
        else:
            if _aabb_overlap_count(face, walls) >= 2:
                amb_w += 1
    opening_binds: list[dict[str, Any]] = []
    amb_o = 0
    for gap in gaps:
        ident = _unique_or_abstain_bind(gap, openings, id_key="trace_opening_id")
        if ident:
            opening_binds.append({
                "raster_gap_pdf_pts": list(gap),
                "trace_opening_id": ident,
            })
        else:
            if _aabb_overlap_count(gap, openings) >= 2:
                amb_o += 1
    rooms = canonical_model.get("rooms") or []
    if not isinstance(rooms, (list, tuple)):
        rooms = []
    room_binds: list[dict[str, Any]] = []
    amb_r = 0
    for gap in gaps:
        ident = _unique_or_abstain_bind(gap, rooms, id_key="trace_room_id")
        if ident:
            room_binds.append({
                "raster_gap_pdf_pts": list(gap),
                "trace_room_id": ident,
            })
        else:
            if _aabb_overlap_count(gap, rooms) >= 2:
                amb_r += 1
    wall_binds.sort(key=lambda row: (str(row.get("trace_wall_id") or ""), list(row.get("raster_face_pdf_pts") or [])))
    opening_binds.sort(key=lambda row: (str(row.get("trace_opening_id") or ""), list(row.get("raster_gap_pdf_pts") or [])))
    room_binds.sort(key=lambda row: (str(row.get("trace_room_id") or ""), list(row.get("raster_gap_pdf_pts") or [])))
    status = "CANDIDATE" if wall_binds or opening_binds or room_binds or faces or gaps else "ABSTAINED"
    return {
        **base,
        "status": status,
        "reason": (
            "raster_evidence_bound_to_canonical_ids_without_mutating_content"
            if status == "CANDIDATE"
            else "no_unique_raster_to_canonical_bind"
        ),
        "bound_wall_count": len(wall_binds),
        "bound_opening_count": len(opening_binds),
        "bound_room_count": len(room_binds),
        "ambiguous_wall_binds": amb_w,
        "ambiguous_opening_binds": amb_o,
        "ambiguous_room_binds": amb_r,
        "wall_binds": wall_binds,
        "opening_binds": opening_binds,
        "room_binds": room_binds,
    }


def _detector_constant_lineage() -> dict[str, Any]:
    return {
        "mass_threshold": MASS_THRESHOLD,
        "line_threshold": LINE_THRESHOLD,
        "poche_min_pt": POCHE_MIN_PT,
        "band_min_run_pt": BAND_MIN_RUN_PT,
        "band_max_thickness_pt": BAND_MAX_THICKNESS_PT,
        "band_min_aspect": BAND_MIN_ASPECT,
        "thin_run_min_pt": THIN_RUN_MIN_PT,
        "thin_run_max_thickness_pt": THIN_RUN_MAX_THICKNESS_PT,
        "max_primitives": MAX_PRIMITIVES,
        "source_snap_pt_unused_as_join": _SOURCE_SNAP_PT,
    }


def _fail_closed_stage(
    reason: str,
    *,
    source_sha256: str = "",
    page_index: int = 0,
) -> dict[str, Any]:
    idx = _as_page_index(page_index)
    return {
        "status": "ABSTAINED",
        "reason": reason,
        "tasks": {},
        "source_sha256": str(source_sha256 or ""),
        "page_index": 0 if idx is None else idx,
        "invented_geometry": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "official_frozen120_score_change": 0,
        "raster_primitive_schema_version": RASTER_OPENING_PRIMITIVE_SCHEMA_VERSION,
        "raster_primitive_detector_version": RASTER_OPENING_PRIMITIVE_DETECTOR_VERSION,
        "raster_primitive_detector_constants": _detector_constant_lineage(),
    }


def run_cursor_raster_recognition_stage(
    *,
    png_bytes: bytes | None = None,
    dpi: int | None = None,
    source_sha256: str,
    page_index: int,
    source_image_sha256: str = "",
    matrix_abcd: Sequence[float] | None = None,
    primitives: Sequence[RasterOpeningSourcePrimitive] | None = None,
    native_vector_segments: Sequence[Any] = (),
    native_vector_openings: Sequence[Mapping[str, Any]] = (),
    canonical_model: Mapping[str, Any] | None = None,
    max_inside_face_candidate: Mapping[str, Any] | None = None,
    max_raster_axis_segments: Sequence[Any] = (),
    source_words: Sequence[Any] = (),
) -> dict[str, Any]:
    """Extractor/canonical-tracer entry. Fail-closed; never FIRM."""
    registration = authenticate_raster_vector_registration(
        dpi=dpi,
        source_image_sha256=source_image_sha256 or source_sha256,
        matrix_abcd=matrix_abcd,
    )
    detected: tuple[RasterOpeningSourcePrimitive, ...]
    if primitives is not None:
        detected = tuple(primitives)
    elif png_bytes:
        if type(dpi) is not int or dpi <= 0:
            return _fail_closed_stage(
                "raster_png_without_authenticated_dpi",
                source_sha256=source_sha256,
                page_index=page_index,
            )
        if registration.status == "ABSTAINED":
            detected = ()
        else:
            scale = registration_scale_from_authenticated_matrix(dpi, matrix_abcd)
            if scale is None:
                detected = ()
            else:
                try:
                    detected = detect_raster_opening_source_primitives(
                        png_bytes, dpi=dpi, registration_scale=scale,
                    )
                except Exception as exc:
                    detail = str(exc)
                    reason = (
                        "raster_primitive_count_exceeds_safety_bound"
                        if isinstance(exc, ValueError)
                        and "exceeds safety bound" in detail
                        else (
                            "raster_primitive_detection_exception:"
                            f"{type(exc).__name__}"
                        )
                    )
                    return _fail_closed_stage(
                        reason,
                        source_sha256=source_sha256,
                        page_index=page_index,
                    )
    else:
        detected = ()
    return compile_cursor_raster_recognition(
        detected,
        source_sha256=source_sha256,
        page_index=page_index,
        native_vector_segments=native_vector_segments,
        native_vector_openings=native_vector_openings,
        registration=registration,
        canonical_model=canonical_model,
        max_inside_face_candidate=max_inside_face_candidate,
        max_raster_axis_segments=max_raster_axis_segments,
        source_words=source_words,
    )


def _primitives_from_evidence_geometries(
    rows: Sequence[Any] | None,
) -> tuple[RasterOpeningSourcePrimitive, ...]:
    out: list[RasterOpeningSourcePrimitive] = []
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        kind = str(row.get("kind") or "")
        geom = _finite_seg(
            row.get("geometry_pt")
            or row.get("geometry_pdf_pts")
            or row.get("pixel_geometry")
            or ()
        )
        if not kind or geom is None:
            continue
        out.append(
            RasterOpeningSourcePrimitive(
                primitive_kind=kind,
                pixel_geometry=geom,
                geometry_pt=geom,
            )
        )
        if len(out) >= MAX_PRIMITIVES:
            break
    return tuple(out)


def _registration_from_receipt(
    raster_receipt: Mapping[str, Any],
) -> RasterTaskReceipt | None:
    tasks = raster_receipt.get("tasks") if isinstance(raster_receipt, Mapping) else None
    if not isinstance(tasks, Mapping):
        return None
    cu10 = tasks.get("CU10") if isinstance(tasks.get("CU10"), Mapping) else {}
    cu10_reason = str(cu10.get("reason") or "")
    if str(cu10.get("status") or "") == "ABSTAINED" and cu10_reason:
        return RasterTaskReceipt(
            task_id="CU10",
            status="ABSTAINED",
            reason=cu10_reason,
        )
    cu09 = tasks.get("CU09") if isinstance(tasks.get("CU09"), Mapping) else {}
    if not cu09:
        return None
    return RasterTaskReceipt(
        task_id="CU09",
        status=str(cu09.get("status") or "ABSTAINED"),
        reason=str(cu09.get("reason") or ""),
        observation_count=int(cu09.get("observation_count") or 0),
    )


def _raster_trace_mapping(trace: Any) -> Mapping[str, Any] | None:
    """Read MAX raster-trace payload. Cursor never retraces the wall ring."""
    summary = getattr(trace, "summary", None)
    if isinstance(summary, Mapping):
        raster_trace = summary.get("raster_source_trace")
        if isinstance(raster_trace, Mapping):
            return raster_trace
        payload = _mapping_from_to_dict(raster_trace)
        if payload is not None:
            return payload
    raster_trace = getattr(trace, "raster_source_trace", None)
    if isinstance(raster_trace, Mapping):
        return raster_trace
    return _mapping_from_to_dict(raster_trace)


def _mapping_from_to_dict(row: Any) -> Mapping[str, Any] | None:
    to_dict = getattr(row, "to_dict", None)
    if not callable(to_dict):
        return None
    try:
        payload = to_dict()
    except Exception:
        return None
    return payload if isinstance(payload, Mapping) else None


def max_inside_face_from_canonical_trace(trace: Any) -> dict[str, Any] | None:
    """Read MAX's already-computed inside-face candidate. Cursor never traces it."""
    raster_trace = _raster_trace_mapping(trace)
    if raster_trace is None:
        return None
    candidate = raster_trace.get("inside_face_candidate")
    return dict(candidate) if isinstance(candidate, Mapping) else None


def max_raster_axis_segments_from_canonical_trace(
    trace: Any,
) -> tuple[tuple[float, float, float, float], ...]:
    """Read MAX's already-computed raster axis segments. Cursor never retraces them."""
    raster_trace = _raster_trace_mapping(trace)
    if raster_trace is None:
        return ()
    return _native_vector_segments(raster_trace.get("candidate_axis_segments_pdf_pts"))


def corroborate_max_inside_face_on_receipt(
    raster_receipt: Mapping[str, Any],
    max_inside_face_candidate: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Patch CU01 after MAX selection exists. Does not pick a perimeter."""
    updated = dict(raster_receipt)
    tasks = dict(updated.get("tasks") or {})
    cu01 = dict(tasks.get("CU01") or {})
    cu18 = dict(tasks.get("CU18") or {})
    competing = int(cu18.get("competing_candidate_count") or 0)
    max_face = max_inside_face_candidate if isinstance(max_inside_face_candidate, Mapping) else None
    if not max_face:
        tasks["CU01"] = cu01
        updated["tasks"] = tasks
        return updated
    max_status = str(max_face.get("status") or "")
    max_reason = str(max_face.get("reason") or "")
    if max_status.upper() in {"CANDIDATE", "UNVERIFIED"}:
        cu01["status"] = "CANDIDATE"
        cu01["reason"] = "max_inside_face_corroborated_as_raster_evidence_not_selection"
        if competing > 1:
            cu01["reason"] = (
                "max_inside_face_corroborated_with_competing_cursor_clusters_retained"
            )
            cu01["competing_candidate_count"] = competing
    elif "compet" in max_reason.lower():
        cu01["status"] = "ABSTAINED"
        cu01["reason"] = "max_inside_face_competing_regions_cursor_does_not_select"
        cu01["competing_candidate_count"] = int(
            max_face.get("competing_candidate_count") or competing
        )
    else:
        cu01["status"] = "ABSTAINED"
        cu01["reason"] = f"max_inside_face_not_unique:{max_reason or max_status}"
    cu01["measurement_authorized"] = False
    cu01["commercial_publishable"] = False
    cu01["invented_geometry"] = False
    tasks["CU01"] = cu01
    updated["tasks"] = tasks
    updated["max_inside_face_consumed"] = True
    updated["measurement_authorized"] = False
    updated["commercial_publishable"] = False
    return updated


def cursor_raster_handoff_live_status(sidecars: Sequence[Any]) -> str:
    """Extractor live flag. Sidecar presence is not CANDIDATE authority."""
    for row in sidecars or ():
        if not isinstance(row, Mapping):
            continue
        if row.get("mutates_canonical_walls_openings_rooms"):
            continue
        if row.get("measurement_authorized") or row.get("commercial_publishable"):
            continue
        handoff = row.get("handoff") if isinstance(row.get("handoff"), Mapping) else {}
        if str(handoff.get("status") or "") == "CANDIDATE":
            return "candidate"
    return "abstained"


def attach_cursor_raster_evidence_to_canonical_trace(
    trace: Any,
    raster_receipt: Mapping[str, Any],
) -> dict[str, Any]:
    """CU30 MAX interface: sidecar only. Canonical model bytes stay identical."""
    model = getattr(trace, "model", None) or {}
    max_face = max_inside_face_from_canonical_trace(trace)
    max_axis = max_raster_axis_segments_from_canonical_trace(trace)
    primitives = _primitives_from_evidence_geometries(
        raster_receipt.get("evidence_geometries") if isinstance(raster_receipt, Mapping) else None
    )
    if primitives:
        openings = ()
        if isinstance(model, Mapping):
            openings = tuple(
                row for row in (model.get("openings") or ())
                if isinstance(row, Mapping)
            )
        compiled = compile_cursor_raster_recognition(
            primitives,
            source_sha256=str(
                getattr(trace, "source_sha256", None)
                or raster_receipt.get("source_sha256")
                or ""
            ),
            page_index=int(
                getattr(trace, "page_index", None)
                if getattr(trace, "page_index", None) is not None
                else raster_receipt.get("page_index") or 0
            ),
            native_vector_openings=openings,
            native_vector_segments=_native_vector_segments(
                raster_receipt.get("native_vector_segments")
                if isinstance(raster_receipt, Mapping)
                else ()
            ),
            canonical_model=model if isinstance(model, Mapping) else None,
            registration=_registration_from_receipt(raster_receipt),
            max_inside_face_candidate=max_face,
            max_raster_axis_segments=max_axis,
            source_words=(
                raster_receipt.get("source_word_bboxes_pdf_pts")
                if isinstance(raster_receipt, Mapping)
                else ()
            ),
            extra_codes=(
                raster_receipt.get("extra_codes")
                if isinstance(raster_receipt, Mapping)
                else None
            ),
        )
        receipt = compiled
    else:
        receipt = corroborate_max_inside_face_on_receipt(raster_receipt, max_face)
    if isinstance(raster_receipt, dict):
        raster_receipt["tasks"] = receipt.get("tasks")
        raster_receipt["max_canonical_handoff"] = receipt.get("max_canonical_handoff")
        if max_face:
            raster_receipt["max_inside_face_consumed"] = True
    handoff = dict(receipt.get("max_canonical_handoff") or {})
    return {
        "schema_version": CURSOR_RASTER_RUNTIME_SCHEMA_VERSION,
        "canonical_trace_model_id": getattr(trace, "trace_model_id", None)
        or model.get("trace_model_id"),
        "source_sha256": getattr(trace, "source_sha256", None)
        or model.get("source_sha256"),
        "page_index": getattr(trace, "page_index", None)
        if getattr(trace, "page_index", None) is not None
        else model.get("page_index"),
        "mutates_canonical_walls_openings_rooms": False,
        "canonical_wall_count_unchanged": len(model.get("walls") or []),
        "canonical_opening_count_unchanged": len(model.get("openings") or []),
        "canonical_room_count_unchanged": len(model.get("rooms") or []),
        "raster_receipt_id": receipt.get("receipt_id"),
        "handoff": handoff,
        "cu01_reason": ((receipt.get("tasks") or {}).get("CU01") or {}).get("reason"),
        "max_inside_face_consumed": bool(max_face),
        "opening_kind_evidence": handoff.get("opening_kind_evidence") or {
            "kind_authorized": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        "structural_evidence": handoff.get("structural_evidence") or {
            "wall_authority": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        "thickness_evidence": handoff.get("thickness_evidence") or {
            "thickness_step_resolved_by_nearest": False,
            "wall_authority": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        "coverage_evidence": handoff.get("coverage_evidence") or {
            "silent_merge": False,
            "wall_authority": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        "finish_mark_typed_negatives": handoff.get("finish_mark_typed_negatives") or {
            "unique_plan_occurrence": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        "open_plan_section_evidence": handoff.get("open_plan_section_evidence") or {
            "implies_partition_wall": False,
            "splits_parent_room": False,
            "section_polygon_invented": False,
            "use_section_label_as_floor_polygon_target": False,
            "section_label_is_not_exclusive_room": True,
            "unique_floor_mark_bind_allowed": False,
            "tgt_in_floor_unique_bind_forbidden": True,
            "target_box_used_as_room_polygon": False,
            "use_floor_in_tgt_only": True,
            "min_parent_cover": 0.95,
            "min_box_cover": 0.15,
            "skip_half_cover_unique_bind": True,
            "section_boundary_ambiguous": True,
            "exclusive_hatch_for_one_section": False,
            "independent_section_quantity_allowed": False,
            "use_figured_box_as_room_polygon": False,
            "use_corroborated_figured_area_as_section": False,
            "drop_occurrence_after_skip": False,
            "title_strip_room_names": [],
            "title_strip_room_name_receipts": [],
            "label_rows": [],
            "unique_section_finish": False,
            "mutates_canonical_walls_openings_rooms": False,
            "wall_authority": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        "page_roles": list(raster_receipt.get("page_roles") or [])
        if isinstance(raster_receipt, Mapping) else [],
        "foreign_decoded_page_ids": list(
            raster_receipt.get("foreign_decoded_page_ids") or []
        ) if isinstance(raster_receipt, Mapping) else [],
        "measurement_authorized": False,
        "commercial_publishable": False,
        "physical_exterior_authenticated": False,
        "max_boundary_source_evidence_present": bool(
            handoff.get("max_boundary_source_evidence_present")
        ),
    }
