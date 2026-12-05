"""Frozen pre-paint-refactor extraction oracle, from 311e7fda.
Test-only copy of the old extractor. Ordinary parent enumeration and extended
clip association are deliberately separate, as in the original paint consumer.
Do not import the current extraction implementation here.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

from pb_vector_geometry_v130 import _num, _clip_scissor_by_seqno, _resolve_clip_proof_fields


def _extract_drawings_and_clip_table(page):
    return list(page.get_drawings() or []), _clip_scissor_by_seqno(page)


def _prechange_extract_native_page(pdf_page: Any) -> Dict[str, Any]:
    """Extract line primitives, text geometry and PDF layer hints from one page.

    Additive native-rectangle retention: in addition to the per-edge
    ``rect_edge`` segments produced historically (unchanged), native ``re``
    rectangle primitives are ALSO retained as closed ``rects`` with their
    full ``bbox``.  ``rects`` is ADDITIVE metadata — it does not alter the
    existing ``segments`` output contract, so B1 (which consumes
    ``segments``) is unaffected.

    Priority-1 additive provenance (does not change historical ``id`` values):
    ``path_index``, ``item_index``, optional ``edge_index``, explicit
    ``*_present`` flags, native page coordinates retained as fields already
    present, and ``clip`` / ``clip_present`` / ``clip_known`` from a separate
    extended drawings association keyed by ``seqno`` (never invents clip).

    Clip ternary (A1): ``clip_known=True, clip_present=False`` means the
    extended association matched the drawing ``seqno`` and no active clip
    exists. ``clip_known=False`` means association unavailable, seqno missing,
    or unmatched — never evidence of “unclipped”.

    Other graphic presence flags (A3 audit): PyMuPDF ``get_drawings()`` dicts
    always include ``color``, ``fill``, ``width``, ``dashes``, and ``layer``.
    Known absence is ``None`` (or ``""`` for layer); there is no separate
    upstream “field not supplied” state to preserve beyond the existing
    ``*_present`` flags. Clip is the exception because it depends on a
    fallible extended association pass.

    Non-finite native coordinates (A2) are skipped at emission — never
    coerced to zero and never claimed present.
    """
    segments: List[Dict[str, Any]] = []
    rects: List[Dict[str, Any]] = []   # ADDITIVE: closed native rectangles
    drawings, clip_table = _extract_drawings_and_clip_table(pdf_page)
    for draw_index, drawing in enumerate(drawings):
        width = _num(drawing.get("width"), 0.0) if isinstance(drawing, dict) else 0.0
        stroke = drawing.get("color") if isinstance(drawing, dict) else None
        fill = drawing.get("fill") if isinstance(drawing, dict) else None
        layer = str(drawing.get("layer") or drawing.get("oc") or "") if isinstance(drawing, dict) else ""
        dashes = str(drawing.get("dashes") or "") if isinstance(drawing, dict) else ""
        width_present = isinstance(drawing, dict) and "width" in drawing and drawing.get("width") is not None
        stroke_present = isinstance(drawing, dict) and "color" in drawing and stroke is not None
        fill_present = isinstance(drawing, dict) and "fill" in drawing and fill is not None
        layer_present = bool(str(layer).strip())
        dashes_present = bool(str(dashes).strip())
        seqno = drawing.get("seqno") if isinstance(drawing, dict) else None
        try:
            seq_key = int(seqno) if seqno is not None else None
        except (TypeError, ValueError):
            seq_key = None
        (
            clip_known,
            clip_present,
            clip,
            clip_shape_known,
            clip_exact_rect,
        ) = _resolve_clip_proof_fields(
            clip_table=clip_table, seq_key=seq_key
        )

        def _graphic_fields() -> Dict[str, Any]:
            return {
                "width": width,
                "width_present": width_present,
                "stroke": stroke,
                "stroke_present": stroke_present,
                "fill": fill,
                "fill_present": fill_present,
                "layer": layer,
                "layer_present": layer_present,
                "dashes": dashes,
                "dashes_present": dashes_present,
                "clip": list(clip) if clip is not None else None,
                "clip_present": clip_present,
                "clip_known": clip_known,
                "clip_shape_known": clip_shape_known,
                "clip_exact_rect": (
                    list(clip_exact_rect) if clip_exact_rect is not None else None
                ),
                "path_index": int(draw_index),
                "sequence_number": seq_key,
            }

        for item_index, item in enumerate(drawing.get("items", []) if isinstance(drawing, dict) else []):
            if not item:
                continue
            kind = str(item[0])
            if kind == "l" and len(item) >= 3:
                p1, p2 = item[1], item[2]
                try:
                    x1, y1, x2, y2 = float(p1.x), float(p1.y), float(p2.x), float(p2.y)
                except Exception:
                    try:
                        x1, y1, x2, y2 = float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1])
                    except Exception:
                        continue
                if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
                    continue
                if math.hypot(x2 - x1, y2 - y1) < 0.5:
                    continue
                payload = {
                    "id": f"d{draw_index}i{item_index}",
                    "kind": "line",
                    "x1": x1,
                    "y1": y1,
                    "x2": x2,
                    "y2": y2,
                    "item_index": int(item_index),
                    **_graphic_fields(),
                }
                segments.append(payload)
            elif kind == "re" and len(item) >= 2:
                rect = item[1]
                try:
                    x0, y0, x1, y1 = map(float, (rect.x0, rect.y0, rect.x1, rect.y1))
                except Exception:
                    continue
                if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
                    continue
                pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                # ADDITIVE: retain the closed native rectangle identity too.
                rects.append({
                    "kind": "rect",
                    "bbox": [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                    "item_index": int(item_index),
                    **_graphic_fields(),
                })
                for edge in range(4):
                    a, b = pts[edge], pts[(edge + 1) % 4]
                    segments.append({
                        "id": f"d{draw_index}i{item_index}e{edge}",
                        "kind": "rect_edge",
                        "x1": a[0],
                        "y1": a[1],
                        "x2": b[0],
                        "y2": b[1],
                        "item_index": int(item_index),
                        "edge_index": int(edge),
                        **_graphic_fields(),
                    })

    words = []
    for idx, word in enumerate(pdf_page.get_text("words") or []):
        if len(word) < 5:
            continue
        try:
            x0, y0, x1, y1 = map(float, word[:4])
        except Exception:
            continue
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
            continue
        text = str(word[4]).strip()
        if not text:
            continue

        block_no = line_no = word_no = None
        if len(word) >= 8:
            try:
                candidate = (int(word[5]), int(word[6]), int(word[7]))
                if min(candidate) >= 0:
                    block_no, line_no, word_no = candidate
            except (TypeError, ValueError):
                pass

        words.append(
            {
                "id": idx,
                "text": text,
                "bbox": [x0, y0, x1, y1],
                "block_no": block_no,
                "line_no": line_no,
                "word_no": word_no,
            }
        )

    return {
        "width": float(pdf_page.rect.width), "height": float(pdf_page.rect.height),
        "segments": segments, "words": words,
        "rects": rects,
        "segment_count": len(segments), "word_count": len(words),
        "rect_count": len(rects),
    }

